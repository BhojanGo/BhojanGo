"""R39 item 4: chargebacks without a database: who bears a lost dispute, what the next payout run does,
and the Stripe event shape (charge.dispute.*)."""
import asyncio
import json
import uuid
from types import SimpleNamespace

import pytest

from core_api.modules.payments.service import disputes as D
from core_api.modules.payments.service import stripe_svc


def dispute(**kw):  # type: ignore[no-untyped-def]
    base = {"id": uuid.uuid4(), "order_id": uuid.uuid4(), "reason": "fraudulent", "held": 1500, "outcome": None,
            "hold_statement_id": None, "settle_statement_id": None, "restaurant_loss": 0}
    return SimpleNamespace(**{**base, **kw})


@pytest.mark.parametrize("status,outcome", [("needs_response", None), ("under_review", None), ("warning_needs_response", None),
                                            ("won", "won"), ("lost", "lost"), ("warning_closed", "won"), ("charge_refunded", "won")])
def test_outcome(status: str, outcome: str | None) -> None:
    assert D.outcome_of(status) == outcome


REASONS = ("product_unacceptable", "product_not_received", "fraudulent", "duplicate", "general", "unrecognized",
           "credit_not_processed", "subscription_canceled", "incorrect_account_details", "insufficient_funds")


@pytest.mark.parametrize("currency,amount,food,share", [("USD", 3731, 2900, 2624), ("INR", 60654, 48000, 41800)])
@pytest.mark.parametrize("delivered", [True, False])
@pytest.mark.parametrize("reason", REASONS)
@pytest.mark.parametrize("outcome", ["won", "lost"])
def test_r51_who_bears_it(currency: str, amount: int, food: int, share: int, delivered: bool, reason: str, outcome: str) -> None:
    """R51, every combination (US and India amounts): the restaurant bears a lost chargeback only for the food's
    quality on an order it delivered (the food); everything else, and anything not delivered, is BhojanGo's.
    Its share is held while open only when it could bear it; a won dispute costs nobody anything."""
    theirs = reason == "product_unacceptable" and delivered
    held = D.hold_for(reason, share, amount, delivered)
    assert held == (share if theirs else 0)
    assert D.restaurant_bears(reason, delivered) is theirs
    if outcome == "lost":
        bearer, restaurant, platform = D.split_loss(reason, amount, food, delivered)
        assert (bearer, restaurant, platform) == (("restaurant", food, amount - food) if theirs else ("platform", 0, amount))
        assert restaurant + platform == amount
        loss = restaurant
    else:
        loss = 0
    # what the payout runs do with it: held while open (if any), then the loss net of the hold
    d = dispute(reason=reason, held=held, outcome=None)
    a = D.adjustment(d)
    assert (a.amount if a else 0) == -held
    if a:
        D.mark_applied([a], uuid.uuid4())
    d.outcome, d.restaurant_loss = outcome, loss
    b = D.adjustment(d)
    assert (a.amount if a else 0) + (b.amount if b else 0) == -loss  # over both runs the restaurant pays exactly its loss


def test_r51_never_more_than_disputed() -> None:
    assert D.split_loss("product_unacceptable", 1000, 2200, True) == ("restaurant", 1000, 0)
    assert D.hold_for("product_unacceptable", 3000, 2599, True) == 2599


def test_r51_delivery_evidence() -> None:
    from datetime import UTC, datetime

    order = SimpleNamespace(id=uuid.UUID("46a8e3b6-0000-4000-8000-000000000000"), delivery_lat=43.6150, delivery_lng=-116.2023,
                            actual_delivery_time=datetime(2026, 12, 1, 19, 0, tzinfo=UTC), delivery_proof={
                                "method": "pin", "at": "2026-12-01T19:00:05+00:00",
                                "gps": {"lat": 43.61510, "lng": -116.20240, "at": "2026-12-01T18:59:40+00:00"}})
    (e,) = D.delivery_evidence(order)
    assert e["auto"] == "delivery"
    assert "Order 46A8E3B6 was delivered on 01 Dec 2026 19:00 UTC" in e["note"] and "4-digit delivery PIN" in e["note"]
    assert "GPS at drop-off: 43.61510, -116.20240 at 01 Dec 2026 18:59 UTC, 14 m from the delivery address" in e["note"]
    photo = SimpleNamespace(**{**vars(order), "delivery_proof": {"method": "photo", "photo_key": "delivery_proof/u/p.png",
                                                                 "at": "2026-12-01T19:00:05+00:00"}})
    note, pic = D.delivery_evidence(photo)
    assert "photo of the order at the customer's door" in note["note"] and "GPS" not in note["note"]
    assert pic["key"] == "delivery_proof/u/p.png" and pic["content_type"] == "image/png" and pic["name"] == "delivery-photo.png"


def test_the_next_payout_run() -> None:
    st = uuid.uuid4()
    assert (a := D.adjustment(dispute())) and (a.kind, a.amount) == ("dispute_hold", -1500)  # open: hold
    assert D.adjustment(dispute(hold_statement_id=st)) is None  # held already
    assert D.adjustment(dispute(held=0)) is None  # nothing of the restaurant's to hold
    won = dispute(outcome="won", hold_statement_id=st)
    assert (a := D.adjustment(won)) and (a.kind, a.amount) == ("dispute_released", 1500)
    assert D.adjustment(dispute(outcome="won")) is None  # won before any run held it: nothing to do
    lost_food = dispute(outcome="lost", hold_statement_id=st, restaurant_loss=2200)
    assert (a := D.adjustment(lost_food)) and (a.kind, a.amount) == ("dispute_loss", -700)  # 1500 held, 2200 owed
    lost_fraud = dispute(outcome="lost", hold_statement_id=st, restaurant_loss=0)
    assert (a := D.adjustment(lost_fraud)) and (a.kind, a.amount) == ("dispute_released", 1500)  # BhojanGo bears it
    never_held = dispute(outcome="lost", restaurant_loss=2200)
    assert (a := D.adjustment(never_held)) and (a.kind, a.amount) == ("dispute_loss", -2200)
    D.mark_applied([a], st)
    assert never_held.settle_statement_id == st and never_held.hold_statement_id == st and D.adjustment(never_held) is None
    assert D.adjustment(dispute(outcome="lost", hold_statement_id=st, settle_statement_id=st, restaurant_loss=5)) is None


def test_stripe_dispute_events_are_read(monkeypatch) -> None:
    monkeypatch.setattr(stripe_svc.stripe.Webhook, "construct_event", lambda *a, **k: None)
    for kind in ("created", "updated", "closed"):
        body = json.dumps({"id": f"evt_{kind}", "type": f"charge.dispute.{kind}", "data": {"object": {
            "id": "dp_1", "object": "dispute", "amount": 2599, "currency": "usd", "reason": "fraudulent", "status": "needs_response",
            "payment_intent": "pi_1", "charge": "ch_1", "created": 1700000000,
            "evidence_details": {"due_by": 1700900000}}}}).encode()
        ev = asyncio.run(stripe_svc.process_webhook(body, "sig"))
        assert ev["kind"] == "dispute" and ev["event_id"] == f"evt_{kind}"
        assert ev["dispute"] == {"id": "dp_1", "amount": 2599, "currency": "usd", "reason": "fraudulent", "status": "needs_response",
                                 "payment_intent": "pi_1", "charge": "ch_1", "created": 1700000000, "due_by": 1700900000}
    assert {"charge.dispute.created", "charge.dispute.updated", "charge.dispute.closed"} <= set(stripe_svc.WEBHOOK_EVENTS)
