"""R72: Razorpay refunds. Its refund.processed / refund.failed webhooks give a refund's final status, and a
refund is made once per idempotency key (Razorpay has no key of its own for refunds: ours goes in the notes)."""
import hashlib
import hmac
import json

import pytest

from core_api.modules.payments.service import razorpay_svc


def signed(monkeypatch, body: dict) -> tuple[bytes, str]:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(razorpay_svc.settings.payments, "RAZORPAY_WEBHOOK_SECRET", "whsec_unit")
    raw = json.dumps(body).encode()
    return raw, hmac.new(b"whsec_unit", raw, hashlib.sha256).hexdigest()


def refund_event(event: str, status: str) -> dict:
    return {"event": event, "payload": {"refund": {"entity": {
        "id": "rfnd_1", "amount": 37100, "currency": "INR", "payment_id": "pay_1", "status": status}}}}


@pytest.mark.parametrize(("event", "status"), [("refund.processed", "processed"), ("refund.failed", "failed")])
async def test_refund_events_are_read(monkeypatch, event: str, status: str) -> None:
    out = await razorpay_svc.process_webhook(*signed(monkeypatch, refund_event(event, status)))
    assert out["kind"] == "refund" and out["event_id"] == f"rfnd_1:{event}"
    assert out["refunds"] == [{"refund_id": "rfnd_1", "status": status, "amount": 37100, "provider_payment_id": "pay_1"}]


async def test_a_bad_signature_is_refused(monkeypatch) -> None:
    raw, _ = signed(monkeypatch, refund_event("refund.processed", "processed"))
    with pytest.raises(ValueError):
        await razorpay_svc.process_webhook(raw, "0" * 64)


class FakePayments:
    def __init__(self, made: list[dict]) -> None:
        self.made = made
        self.created: list[dict] = []

    def fetch_multiple_refund(self, payment_id: str, data: dict) -> dict:
        return {"items": self.made}

    def refund(self, payment_id: str, data: dict) -> dict:
        self.created.append(data)
        return {"id": "rfnd_new", "status": "pending", "amount": data.get("amount")}


def client_with(monkeypatch, made: list[dict]) -> FakePayments:  # type: ignore[no-untyped-def]
    payments = FakePayments(made)
    monkeypatch.setattr(razorpay_svc, "get_client", lambda: type("C", (), {"payment": payments})())
    return payments


async def test_a_refund_already_made_with_the_key_is_returned_not_made_again(monkeypatch) -> None:
    p = client_with(monkeypatch, [{"id": "rfnd_old", "status": "processed", "amount": 37100,
                                   "notes": {"idempotency_key": "refund-in-full:abc"}}])
    r = await razorpay_svc.create_refund("pay_1", 37100, "refund-in-full:abc")
    assert r == {"refund_id": "rfnd_old", "status": "processed", "amount": 37100} and p.created == []


async def test_a_new_key_makes_a_refund_with_the_key_in_its_notes(monkeypatch) -> None:
    p = client_with(monkeypatch, [{"id": "rfnd_old", "status": "failed", "amount": 37100,
                                   "notes": {"idempotency_key": "refund-in-full:abc"}}])
    r = await razorpay_svc.create_refund("pay_1", 37100, "refund-in-full:abc:1")
    assert r["refund_id"] == "rfnd_new"
    assert p.created == [{"amount": 37100, "notes": {"idempotency_key": "refund-in-full:abc:1"}}]
