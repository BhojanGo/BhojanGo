"""R51 on Postgres, US and India: who bears a chargeback, and no double refunds.

* The restaurant bears a lost chargeback only when the order was delivered AND the reason is the food's quality
  (product_unacceptable): the food amount. "Not received", fraud and every other reason, and any order that wasn't
  delivered (here: never accepted, then cancelled for no response): BhojanGo bears it all, the restaurant 0.
  Its share is held while open only when it could bear it. Every combination: delivered / not × food quality,
  not received, fraud × won / lost. The next payout's line and the reconciliation's chargebacks name the right party.
* "Not received" on a delivered order: the delivery proof (the PIN handover time, the delivery partner's GPS at
  drop-off) is attached on its own.
* No refund (cancellation, admin, problem report, bulk) on a charge with an open or lost dispute; the order says
  so (payment_in_dispute). A cancelled order whose dispute is won is refunded then, once.
* A refund that went out before the dispute is attached as evidence and submitted at once."""
import json
import os
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient

from core_api.integration.test_orders_flow import assign, get, login, move, sweep, user_id

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)
ADMIN = "BhojanGoAdmin1"
MK = {
    "US": {"rest": "Boise Bowl Co.", "dish": "Teriyaki Chicken Bowl", "cust": "customer2.boi@example.com",
           "partner": "partner.boi@example.com", "rider": "rider1.boi@example.com", "finance": "finance.us@example.com",
           "support": "support.boi@example.com", "method": "card", "to": {"lat": 43.6150, "lng": -116.2023},
           "addr": {"street": "1 Main St", "city": "Boise", "state": "ID", "zip": "83702", "country": "US"}},
    "IN": {"rest": "Spice Route Kitchen", "dish": "Veg Dum Biryani", "cust": "customer2.hyd@example.com",
           "partner": "partner.hyd@example.com", "rider": "rider1.hyd@example.com", "finance": "finance.in@example.com",
           "support": "support.hyd@example.com", "method": "upi", "to": {"lat": 17.4483, "lng": 78.3915},
           "addr": {"street": "Flat 302", "city": "Hyderabad", "state": "Telangana", "zip": "500081", "country": "IN"}},
}
IN_DISPUTE = "This payment is in a dispute with the bank"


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


async def dispute_event(client: AsyncClient, kind: str, dispute: dict) -> dict:
    from core_api.modules.payments.service.gateways import FAKE_SIGNATURE_HEADER, sign_fake

    body = json.dumps({"id": f"evt_fake_{uuid.uuid4().hex[:16]}", "type": f"dispute.{kind}", "dispute": dispute}).encode()
    r = await client.post("/api/v1/payments/fake/webhook", content=body, headers={FAKE_SIGNATURE_HEADER: sign_fake(body)})
    assert r.status_code == 200, r.text
    return r.json()


async def paid_order(client: AsyncClient, cc: str) -> tuple[dict, dict, str, int]:
    """A paid order (2 of the dish), placed and waiting for the restaurant."""
    m = MK[cc]
    cust = await login(client, m["cust"])
    rest = next(r for r in (await client.get("/api/v1/restaurants", params={"limit": 100})).json()["items"] if r["name"] == m["rest"])
    menu = (await client.get(f"/api/v1/restaurants/{rest['id']}/menu")).json()
    item = next(i for c in menu["categories"] for i in c["items"] if i["name"] == m["dish"])
    cart = [{"menu_item_id": item["id"], "quantity": 2}]
    q = await client.post("/api/v1/pricing/quote", headers=cust, json={"restaurant_id": rest["id"], "items": cart, "deliver_to": m["to"]})
    assert q.status_code == 200, q.text
    r = await client.post("/api/v1/orders", headers={**cust, "X-Idempotency-Key": str(uuid.uuid4())}, json={
        "restaurant_id": rest["id"], "items": cart, "payment_method": m["method"], "quote_token": q.json()["token"],
        "delivery_address": m["addr"]})
    assert r.status_code == 201, r.text
    order = r.json()
    init = await client.post("/api/v1/payments/initiate", headers=cust, json={"order_id": order["id"], "payment_method_type": m["method"]})
    assert init.status_code == 201, init.text
    done = await client.post(f"/api/v1/payments/fake/{init.json()['payment_intent_id']}/complete", headers=cust, json={"outcome": "succeeded"})
    assert done.status_code == 200, done.text
    (pi, amount), = await _sql("SELECT provider_payment_id, amount FROM payment_intents WHERE order_id = CAST(:o AS uuid) "
                               "AND status = 'succeeded'", o=order["id"])
    return order, cust, pi, amount


async def deliver(client: AsyncClient, cc: str, order: dict, cust: dict, gps: dict | None = None) -> None:
    """Accepted, cooked, picked up; handed over with the customer's PIN. ``gps``: the partner's last fix (realtime's key)."""
    from shared.redis import get_redis

    m = MK[cc]
    partner, rider = await login(client, m["partner"]), await login(client, m["rider"])
    for s in ("accepted", "preparing", "ready"):
        assert (await move(client, partner, order["id"], s)).status_code == 200
    await assign(client, order["id"], rider)
    assert (await move(client, rider, order["id"], "picked_up")).status_code == 200
    if gps:
        await (await get_redis()).set(f"rider_fix:{user_id(rider)}", json.dumps({**gps, "at": datetime.now(UTC).isoformat()}), ex=3600)
    pin = (await get(client, cust, order["id"]))["pin"]
    r = await move(client, rider, order["id"], "delivered", proof={"method": "pin", "pin": pin})
    assert r.status_code == 200, r.text


_finance_sign_ins: dict[str, dict] = {}


async def finance_of(client: AsyncClient, cc: str) -> dict:
    """The market's finance admin, signed in once per run: a second step code is never accepted twice, so each
    sign-in after the third in 30 seconds waits for the clock (these cases made a 10-minute file of waiting)."""
    if cc not in _finance_sign_ins:
        _finance_sign_ins[cc] = await login(client, MK[cc]["finance"], ADMIN)
    return _finance_sign_ins[cc]


async def the_dispute(client: AsyncClient, finance: dict, cc: str, dp: str) -> dict:
    items = (await client.get("/api/v1/finance/disputes", headers=finance, params={"country": cc})).json()
    return next(x for x in items if x["provider_dispute_id"] == dp)


async def refunds_of(order_id: str) -> list[tuple]:
    return await _sql("SELECT amount, status, reason FROM refunds WHERE order_id = CAST(:o AS uuid) ORDER BY created_at", o=order_id)


@pytest.mark.parametrize("outcome", ["won", "lost"])
@pytest.mark.parametrize("reason", ["product_unacceptable", "product_not_received", "fraudulent"])
@pytest.mark.parametrize("delivered", [True, False])
@pytest.mark.parametrize("cc", ["US", "IN"])
async def test_r51_who_bears_a_chargeback(client: AsyncClient, cc: str, delivered: bool, reason: str, outcome: str) -> None:
    order, cust, pi, amount = await paid_order(client, cc)
    if delivered:
        await deliver(client, cc, order, cust, gps={"lat": MK[cc]["to"]["lat"] + 0.0001, "lng": MK[cc]["to"]["lng"]})
    dp = f"dp_r51_{uuid.uuid4().hex[:12]}"
    await dispute_event(client, "created", {"id": dp, "amount": amount, "currency": "usd" if cc == "US" else "inr",
                                            "reason": reason, "status": "needs_response", "payment_intent": pi})
    finance = await finance_of(client, cc)
    d = await the_dispute(client, finance, cc, dp)
    theirs = delivered and reason == "product_unacceptable"
    (payout, card_fee, food), = await _sql("SELECT restaurant_payout, card_fee, subtotal FROM orders WHERE id = CAST(:o AS uuid)", o=order["id"])
    share = int(Decimal(payout) * 100) - int(Decimal(card_fee) * 100)
    assert d["held"] == (min(share, amount) if theirs else 0) and d["next_payout"] == -d["held"], d
    auto = [e for e in d["evidence"] if e.get("auto") == "delivery"]
    if delivered and reason == "product_not_received":  # the delivery proof, on its own
        assert len(auto) == 1 and "4-digit delivery PIN" in auto[0]["note"] and "GPS at drop-off" in auto[0]["note"], d["evidence"]
        assert "m from the delivery address" in auto[0]["note"]
    else:
        assert auto == []
    if not delivered:
        # The restaurant never answers: cancelled for no response. The bank is deciding, so no refund goes out.
        await sweep(minutes=4)
        o = await get(client, cust, order["id"])
        assert (o["status"], o["cancellation_reason"]) == ("cancelled", "restaurant_no_response")
        assert o["payment_in_dispute"] is True and await refunds_of(order["id"]) == []
    await dispute_event(client, "closed", {"id": dp, "status": outcome})
    d = await the_dispute(client, finance, cc, dp)
    food_minor = int(Decimal(food) * 100)
    if outcome == "lost":
        want = ("restaurant", min(food_minor, amount), amount - min(food_minor, amount)) if theirs else ("platform", 0, amount)
        assert (d["loss_bearer"], d["restaurant_loss"], d["platform_loss"]) == want, d
        assert d["next_payout"] == -d["restaurant_loss"]  # never held (closed before a run): the loss is the whole line
    else:
        assert d["restaurant_loss"] == 0 and d["next_payout"] == 0
    if not delivered:  # won: the money stayed with us, so the customer is refunded now; lost: the bank paid them
        refunds = await refunds_of(order["id"])
        assert (len(refunds) == 1 and refunds[0][0] == amount and refunds[0][2] == "cancelled_dispute_won") if outcome == "won" else refunds == []
        assert (await get(client, cust, order["id"]))["payment_in_dispute"] is (outcome == "lost")
    # Reconciliation names the same party, this week
    week = (await client.get("/api/v1/finance/week-so-far", headers=finance, params={"country": cc})).json()["week"]
    rec = (await client.get("/api/v1/finance/reconciliation", headers=finance,
                            params={"country": cc, "start": week["start"], "end": week["end"]})).json()
    line = next(x for x in rec["chargebacks"]["items"] if x["order_id"] == order["id"])
    assert (line["outcome"], line["delivered"], line["restaurant_loss"]) == (outcome, delivered, d["restaurant_loss"])
    assert line["bears"] == (("restaurant" if theirs else "platform") if outcome == "lost" else None)


@pytest.mark.parametrize("cc", ["US", "IN"])
async def test_r51_no_refund_on_a_disputed_charge(client: AsyncClient, cc: str) -> None:
    from core_api.modules.payments.service import refunds as R
    from shared.db import AsyncSessionLocal

    order, cust, pi, amount = await paid_order(client, cc)
    await deliver(client, cc, order, cust)
    dp = f"dp_r51_{uuid.uuid4().hex[:12]}"
    await dispute_event(client, "created", {"id": dp, "amount": amount, "currency": "usd" if cc == "US" else "inr",
                                            "reason": "fraudulent", "status": "needs_response", "payment_intent": pi})
    item = order["items"][0]["menu_item_id"]
    support = await login(client, MK[cc]["support"], ADMIN)
    url = f"/api/v1/payments/orders/{order['id']}/refunds"
    r = await client.post(url, headers=support, json={"items": [{"menu_item_id": item, "quantity": 1}], "reason": "missing_item"})
    assert r.status_code == 409 and IN_DISPUTE in r.text, r.text  # admin, by item
    r = await client.post(f"/api/v1/orders/{order['id']}/problems", headers=cust,
                          json={"items": [{"menu_item_id": item, "quantity": 1}], "reason": "missing_item"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "IN_DISPUTE", r.text  # the customer's problem report
    async with AsyncSessionLocal() as db:  # bulk (incidents) and in full (cancellation) go through these
        with pytest.raises(R.RefundError, match=IN_DISPUTE):
            await R.refund_amount(db, order_id=uuid.UUID(order["id"]), minor=100, reason="incident", actor_id=uuid.UUID(user_id(support)))
        from core_api.modules.payments.service.order_payments import refund_in_full

        with pytest.raises(R.RefundError, match=IN_DISPUTE):
            await refund_in_full(db, uuid.UUID(order["id"]), "incident")
        await db.rollback()
    assert await refunds_of(order["id"]) == []
    assert (await get(client, cust, order["id"]))["payment_in_dispute"] is True
    await dispute_event(client, "closed", {"id": dp, "status": "lost"})  # lost: the bank gave it back; still none from us
    r = await client.post(url, headers=support, json={"items": [{"menu_item_id": item, "quantity": 1}], "reason": "missing_item"})
    assert r.status_code == 409 and IN_DISPUTE in r.text
    assert await refunds_of(order["id"]) == []


@pytest.mark.parametrize("cc", ["US", "IN"])
async def test_r51_won_dispute_lets_refunds_through(client: AsyncClient, cc: str) -> None:
    order, cust, pi, amount = await paid_order(client, cc)
    await deliver(client, cc, order, cust)
    dp = f"dp_r51_{uuid.uuid4().hex[:12]}"
    await dispute_event(client, "created", {"id": dp, "amount": amount, "currency": "usd" if cc == "US" else "inr",
                                            "reason": "general", "status": "needs_response", "payment_intent": pi})
    await dispute_event(client, "closed", {"id": dp, "status": "won"})
    support = await login(client, MK[cc]["support"], ADMIN)
    r = await client.post(f"/api/v1/payments/orders/{order['id']}/refunds", headers=support,
                          json={"items": [{"menu_item_id": order["items"][0]["menu_item_id"], "quantity": 1}], "reason": "missing_item"})
    assert r.status_code == 201, r.text
    assert (await get(client, cust, order["id"]))["payment_in_dispute"] is False


@pytest.mark.parametrize("cc", ["US", "IN"])
async def test_r51_a_refund_before_the_dispute_is_sent_as_evidence(client: AsyncClient, cc: str) -> None:
    order, cust, pi, amount = await paid_order(client, cc)
    await deliver(client, cc, order, cust)
    support = await login(client, MK[cc]["support"], ADMIN)
    r = await client.post(f"/api/v1/payments/orders/{order['id']}/refunds", headers=support,
                          json={"items": [{"menu_item_id": order["items"][0]["menu_item_id"], "quantity": 1}], "reason": "missing_item"})
    assert r.status_code == 201, r.text
    refunded = r.json()["amount"]
    dp = f"dp_r51_{uuid.uuid4().hex[:12]}"
    await dispute_event(client, "created", {"id": dp, "amount": amount, "currency": "usd" if cc == "US" else "inr",
                                            "reason": "credit_not_processed", "status": "needs_response", "payment_intent": pi})
    finance = await finance_of(client, cc)
    d = await the_dispute(client, finance, cc, dp)
    (ev,) = [e for e in d["evidence"] if e.get("auto") == "refund"]
    assert "already refunded before this dispute was opened" in ev["note"], ev
    from shared.money import format_money

    assert format_money(Decimal(refunded) / 100, "USD" if cc == "US" else "INR") in ev["note"]
    assert d["evidence_submitted_at"] and d["status"] == "under_review"  # submitted on its own
    assert (await client.post(f"/api/v1/finance/disputes/{d['id']}/submit", headers=finance)).status_code == 409  # once
