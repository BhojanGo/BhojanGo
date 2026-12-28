"""R54 (the r53 review: on the website a declined test payment ended up paid, 3 tries of 3) on Postgres.

Root cause: the local fake gateway "paid" on its own FAKE_PAYMENT_AUTO_COMPLETE_SECONDS (2 s in compose) after the
payment started, whatever the customer then clicked in the website's test window, and a fake payment could go from
failed to succeeded. Declining within 2 s: "payment failed", then the gateway's own "succeeded" a moment later
placed the order. Declining later: the order was already paid, and the Decline was ignored as a late failure.

Every path, for the fake gateway and for Stripe and Razorpay (their APIs mocked; CI holds no keys; the real Stripe
test mode runs in tools/stripe_e2e):
* decline: never paid, whatever arrives after (the fake's own auto-complete is ignored once the customer chose);
* decline, then retry with a good card: a new attempt, paid once, one order;
* timeout: no answer from the gateway; the order waits, then the unpaid timeout cancels it; a payment arriving after
  that is refunded in full;
* double click on Pay: two initiates at once give one payment; two completes give one result (the second is told
  the payment is already settled);
* two attempts that both succeed (Stripe's retry on an old attempt, Razorpay's): the second charge is refunded at
  once and the order stays as the first placed it.
"""
import asyncio
import hashlib
import hmac
import json
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from core_api.integration.test_orders_flow import login, new_order, sweep
from core_api.integration.test_stripe_webhooks import hook, stripe_mock  # noqa: F401 (a fixture)

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


@pytest.fixture
async def client():
    from core_api.main import app
    from shared.db import engine
    from shared.redis import close_redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await close_redis()
    await engine.dispose()


async def _sql(q: str, **p):  # type: ignore[no-untyped-def]
    from sqlalchemy import text

    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        res = await db.execute(text(q), p)
        rows = res.all() if res.returns_rows else []
        await db.commit()
        return rows


async def fake_event(client: AsyncClient, provider_payment_id: str, outcome: str, *, auto: bool = False) -> dict:
    """The fake gateway's signed webhook; auto=True is the gateway's own auto-complete."""
    from core_api.modules.payments.service.gateways import FAKE_SIGNATURE_HEADER, fake_webhook_body, sign_fake

    body = fake_webhook_body(provider_payment_id, outcome, auto=auto)
    r = await client.post("/api/v1/payments/fake/webhook", content=body, headers={FAKE_SIGNATURE_HEADER: sign_fake(body)})
    assert r.status_code == 200, r.text
    return r.json()


async def status(client: AsyncClient, cust: dict, order_id: str) -> dict:
    return (await client.get(f"/api/v1/payments/orders/{order_id}/status", headers=cust)).json()


async def intents(order_id: str) -> list[tuple[str, str]]:
    return [(p, s) for p, s in await _sql("SELECT provider_payment_id, status FROM payment_intents WHERE order_id = CAST(:o AS uuid) "
                                            "ORDER BY created_at", o=order_id)]


async def initiate(client: AsyncClient, cust: dict, order_id: str, **extra) -> dict:  # type: ignore[no-untyped-def]
    r = await client.post("/api/v1/payments/initiate", headers=cust, json={"order_id": order_id, "payment_method_type": "upi", **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def test_fake_decline_is_never_paid_whatever_arrives_after(client: AsyncClient) -> None:
    """The r53 bug, both ways it showed: Decline, then the gateway's own "succeeded" (2 s later) must not pay it."""
    cust = await login(client, "customer4.hyd@example.com")
    order = await new_order(client, cust)
    init = await initiate(client, cust, order["id"], interactive=True)  # the website's test window
    (pid, st), = await intents(order["id"])
    assert st == "pending"
    r = await client.post(init["checkout"]["complete_path"], headers=cust, json={"outcome": "failed"})
    assert r.status_code == 200 and r.json()["outcome"] == "failed", r.text
    # what the old auto-complete did 2 s after the window opened: now ignored (a fake payment settles once)
    assert (await fake_event(client, pid, "succeeded", auto=True)).get("ignored") == "already_settled"
    # and a manual "succeeded" on the same attempt too (a second click on a stale window)
    r = await client.post(init["checkout"]["complete_path"], headers=cust, json={"outcome": "succeeded"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PAYMENT_SETTLED", r.text
    s = await status(client, cust, order["id"])
    assert (s["payment_status"], s["order_status"], s["can_retry"]) == ("failed", "pending_payment", True), s
    assert (await client.get(f"/api/v1/orders/{order['id']}", headers=cust)).json()["status"] == "pending_payment"


async def test_fake_interactive_payment_waits_for_the_customer(client: AsyncClient, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """With auto-complete on (compose: 2 s), an interactive payment schedules nothing; an API caller's still does."""
    from core_api.modules.payments.service import gateways
    from shared.config import get_settings

    scheduled: list[tuple[str, str]] = []

    async def record(pid: str, outcome: str, delay: float) -> None:
        scheduled.append((pid, outcome))

    monkeypatch.setattr(get_settings().providers, "FAKE_PAYMENT_AUTO_COMPLETE_SECONDS", 2.0)
    monkeypatch.setattr(gateways, "_deliver_fake_webhook_later", record)
    cust = await login(client, "customer4.hyd@example.com")
    order = await new_order(client, cust)
    await initiate(client, cust, order["id"], interactive=True)
    await asyncio.sleep(0)
    assert scheduled == [], "an interactive (website window) payment completed on its own"
    other = await new_order(client, cust)
    await initiate(client, cust, other["id"])
    await asyncio.sleep(0)
    assert len(scheduled) == 1 and scheduled[0][1] == "succeeded"


async def test_decline_then_retry_with_a_good_card_pays_once(client: AsyncClient) -> None:
    cust = await login(client, "customer4.hyd@example.com")
    order = await new_order(client, cust)
    first = await initiate(client, cust, order["id"], interactive=True)
    assert (await client.post(first["checkout"]["complete_path"], headers=cust, json={"outcome": "failed"})).status_code == 200
    second = await initiate(client, cust, order["id"], interactive=True)
    assert second["payment_intent_id"] != first["payment_intent_id"], "a retry after a decline is a new attempt"
    assert (await client.post(second["checkout"]["complete_path"], headers=cust, json={"outcome": "succeeded"})).status_code == 200
    s = await status(client, cust, order["id"])
    assert (s["payment_status"], s["order_status"], s["attempts"]) == ("succeeded", "placed", 2), s
    assert [st for _, st in await intents(order["id"])] == ["failed", "succeeded"]
    # the first attempt's auto-complete arriving late changes nothing
    assert (await fake_event(client, (await intents(order["id"]))[0][0], "succeeded", auto=True)).get("ignored") == "already_settled"
    assert [st for _, st in await intents(order["id"])] == ["failed", "succeeded"]


async def test_double_click_on_pay_makes_one_payment(client: AsyncClient) -> None:
    cust = await login(client, "customer4.hyd@example.com")
    order = await new_order(client, cust)
    a, b = await asyncio.gather(initiate(client, cust, order["id"], interactive=True), initiate(client, cust, order["id"], interactive=True))
    assert a["payment_intent_id"] == b["payment_intent_id"], "two payments for one order"
    path = a["checkout"]["complete_path"]
    r1, r2 = await asyncio.gather(client.post(path, headers=cust, json={"outcome": "succeeded"}),
                                  client.post(path, headers=cust, json={"outcome": "succeeded"}))
    assert sorted([r1.status_code, r2.status_code]) == [200, 409], (r1.text, r2.text)
    assert [st for _, st in await intents(order["id"])] == ["succeeded"]
    assert (await status(client, cust, order["id"]))["order_status"] == "placed"


async def test_timeout_then_a_late_payment_is_refunded(client: AsyncClient) -> None:
    """No answer from the gateway: the order waits (pending), the unpaid timeout cancels it, and a payment that
    arrives after that goes back in full (never a paid, cancelled order)."""
    cust = await login(client, "customer4.hyd@example.com")
    order = await new_order(client, cust)
    await initiate(client, cust, order["id"], interactive=True)
    s = await status(client, cust, order["id"])
    assert (s["payment_status"], s["order_status"]) == ("pending", "pending_payment"), s
    await sweep(60)  # an hour later: the unpaid order times out
    assert (await client.get(f"/api/v1/orders/{order['id']}", headers=cust)).json()["status"] == "cancelled"
    (pid, _), = await intents(order["id"])
    await fake_event(client, pid, "succeeded")
    (_, st), = await intents(order["id"])
    assert st == "refunded", st
    rows = await _sql("SELECT reason FROM refunds WHERE order_id = CAST(:o AS uuid)", o=order["id"])
    assert [r for (r,) in rows] == ["paid_after_cancel"]


async def test_stripe_second_success_on_an_old_attempt_is_refunded(client: AsyncClient, stripe_mock) -> None:  # noqa: F811
    """Stripe: attempt 1 declined, attempt 2 paid, then attempt 1 paid too (the customer retried in an old Payment
    Element): that second charge is refunded at once; the order is placed once, by attempt 2."""
    cust = await login(client, "customer5.hyd@example.com")
    order = await new_order(client, cust)
    r = await client.post("/api/v1/payments/initiate", headers=cust, json={"order_id": order["id"], "payment_method_type": "card"})
    pi1 = r.json()["checkout"]["payment_intent_client_secret"].split("_secret_")[0]
    await hook(client, {"id": f"evt_{uuid.uuid4().hex}", "type": "payment_intent.payment_failed", "data": {"object": {
        "id": pi1, "last_payment_error": {"message": "Your card was declined."}}}})
    r = await client.post("/api/v1/payments/initiate", headers=cust, json={"order_id": order["id"], "payment_method_type": "card"})
    pi2 = r.json()["checkout"]["payment_intent_client_secret"].split("_secret_")[0]
    await hook(client, {"id": f"evt_{uuid.uuid4().hex}", "type": "payment_intent.succeeded", "data": {"object": {"id": pi2}}})
    r = await hook(client, {"id": f"evt_{uuid.uuid4().hex}", "type": "payment_intent.succeeded", "data": {"object": {"id": pi1}}})
    assert r.json().get("refunded") == "duplicate_payment", r.text
    assert dict(await intents(order["id"])) == {pi1: "refunded", pi2: "succeeded"}
    assert len(stripe_mock["refund"]) == 1 and stripe_mock["refund"][0]["payment_intent"] == pi1
    s = await status(client, cust, order["id"])
    assert (s["payment_status"], s["order_status"]) == ("succeeded", "placed"), s
    placed = await _sql("SELECT count(*) FROM outbox_events WHERE aggregate_id = :o AND event_type = 'order.placed'",
                        o=order["id"])
    assert placed[0][0] == 1


@pytest.fixture
def razorpay_mock(monkeypatch):  # type: ignore[no-untyped-def]
    """Razorpay's API replaced (CI holds no keys); its webhooks signed with a test secret."""
    from core_api.modules.payments.api.v1 import payments as api
    from core_api.modules.payments.service import gateways, razorpay_svc
    from shared.config import get_settings

    refunds: list[tuple[str, int | None]] = []

    async def create_order(amount, currency, order_id, idempotency_key):  # type: ignore[no-untyped-def]
        oid = f"order_{uuid.uuid4().hex[:14]}"
        return {"razorpay_order_id": oid, "provider_payment_id": oid}

    async def create_refund(payment_id, amount=None, idempotency_key=None):  # type: ignore[no-untyped-def]
        refunds.append((payment_id, amount))
        return {"refund_id": f"rfnd_{uuid.uuid4().hex[:10]}", "status": "processed"}

    monkeypatch.setattr(razorpay_svc, "create_order", create_order)
    monkeypatch.setattr(razorpay_svc, "create_refund", create_refund)
    monkeypatch.setattr(api, "get_gateway", lambda country: gateways.RazorpayGateway())
    monkeypatch.setattr(get_settings().payments, "RAZORPAY_WEBHOOK_SECRET", "whsec_r54_ci")
    monkeypatch.setattr(get_settings().payments, "RAZORPAY_KEY_ID", "rzp_test_ci")
    return refunds


async def rzp(client: AsyncClient, event: str, order_id: str, payment_id: str, **entity) -> dict:  # type: ignore[no-untyped-def]
    body = json.dumps({"event": event, "payload": {"payment": {"entity": {"id": payment_id, "order_id": order_id, **entity}}}}).encode()
    sig = hmac.new(b"whsec_r54_ci", body, hashlib.sha256).hexdigest()
    r = await client.post("/api/v1/payments/razorpay/webhook", content=body, headers={"x-razorpay-signature": sig})
    assert r.status_code == 200, r.text
    return r.json()


async def test_razorpay_failure_then_retry_and_a_duplicate(client: AsyncClient, razorpay_mock) -> None:  # type: ignore[no-untyped-def]
    """Razorpay test mode's failure: payment.failed keeps the order payable with the bank's words (never a code);
    a retry inside the same Checkout (a new payment on the same Razorpay order) pays it once; a second Razorpay order
    paid for the same BhojanGo order is refunded at once."""
    cust = await login(client, "customer5.hyd@example.com")
    order = await new_order(client, cust)
    r = await client.post("/api/v1/payments/initiate", headers=cust, json={"order_id": order["id"], "payment_method_type": "upi"})
    rz1 = r.json()["checkout"]["order_id"]
    await rzp(client, "payment.failed", rz1, "pay_fail1", error_description="Payment failed because the bank declined it")
    s = await status(client, cust, order["id"])
    assert (s["payment_status"], s["order_status"], s["can_retry"]) == ("failed", "pending_payment", True), s
    assert s["failure_reason"] == "Payment failed because the bank declined it", s
    # Razorpay lets the customer retry inside its sheet: a new payment captured on the same Razorpay order
    await rzp(client, "payment.captured", rz1, "pay_ok1", method="upi", fee=300)
    s = await status(client, cust, order["id"])
    assert (s["payment_status"], s["order_status"]) == ("succeeded", "placed"), s
    # a second attempt (made before the first's retry was captured) also captured: refunded, order unchanged
    await _sql("UPDATE payment_intents SET status = 'failed' WHERE order_id = CAST(:o AS uuid)", o=order["id"])
    await _sql("UPDATE orders SET status = 'pending_payment' WHERE id = CAST(:o AS uuid)", o=order["id"])
    r = await client.post("/api/v1/payments/initiate", headers=cust, json={"order_id": order["id"], "payment_method_type": "upi"})
    rz2 = r.json()["checkout"]["order_id"]
    await _sql("UPDATE payment_intents SET status = 'succeeded' WHERE provider_payment_id = :p", p=rz1)
    await _sql("UPDATE orders SET status = 'placed' WHERE id = CAST(:o AS uuid)", o=order["id"])
    out = await rzp(client, "payment.captured", rz2, "pay_dup2", method="upi")
    assert out.get("refunded") == "duplicate_payment", out
    assert razorpay_mock == [("pay_dup2", (await _sql("SELECT amount FROM payment_intents WHERE provider_payment_id = :p", p=rz2))[0][0])]
    assert dict(await intents(order["id"])) == {rz1: "succeeded", rz2: "refunded"}


async def test_needs_attention_never_flags_a_pickup_for_a_delivery_partner(client: AsyncClient) -> None:
    """R54 item 10: a pickup order that's ready isn't "waiting for a delivery partner" (a delivery order is)."""
    from core_api.integration.test_orders_flow import move

    ops = await login(client, "ops.hyd@example.com", "BhojanGoAdmin1")
    cust = await login(client, "customer4.hyd@example.com")
    partner = await login(client, "partner.hyd@example.com")
    made = {}
    for how in ("pickup", "delivery"):
        order = await new_order(client, cust)
        if how == "pickup":
            await _sql("UPDATE orders SET fulfillment = 'pickup' WHERE id = CAST(:o AS uuid)", o=order["id"])
        init = await initiate(client, cust, order["id"], interactive=True)
        assert (await client.post(init["checkout"]["complete_path"], headers=cust, json={"outcome": "succeeded"})).status_code == 200
        for to in ("accepted", "preparing", "ready"):
            await move(client, partner, order["id"], to)
        await _sql("UPDATE orders SET actual_ready_at = now() - interval '20 minutes' WHERE id = CAST(:o AS uuid)", o=order["id"])
        made[how] = "#" + order["id"].replace("-", "")[:6].upper()
    rows = (await client.get("/api/v1/ops/orders", headers=ops, params={"view": "attention", "limit": 200})).json()
    flags = {r["code"]: r["flags"] for r in rows}
    assert "waiting_for_rider" in flags.get(made["delivery"], []), flags.get(made["delivery"])
    assert "waiting_for_rider" not in flags.get(made["pickup"], []), flags.get(made["pickup"])
