"""P11 order flow end to end on Postgres: happy path, each timeout, late
payment, cancel window, who may move an order, outbox and its relay."""
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from core_api.modules.identity.tests.signin import cached_headers, login_response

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


async def login(client: AsyncClient, email: str, pw: str = "BhojanGo123") -> dict:
    if pw != "BhojanGo123":  # an admin (second step): signed in once, see cached_headers
        return await cached_headers(client, email, pw)
    r = await login_response(client, email, pw)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def new_order(client: AsyncClient, h: dict) -> dict:
    rest = next(r for r in (await client.get("/api/v1/restaurants", params={"limit": 50})).json()["items"]
                if r["name"] == "Spice Route Kitchen")
    menu = (await client.get(f"/api/v1/restaurants/{rest['id']}/menu")).json()
    item = next(i for c in menu["categories"] for i in c["items"] if i["name"] == "Veg Dum Biryani")
    cart = [{"menu_item_id": item["id"], "quantity": 2}]
    q = await client.post("/api/v1/pricing/quote", headers=h, json={"restaurant_id": rest["id"], "items": cart,
                                                                    "deliver_to": {"lat": 17.4483, "lng": 78.3915}})
    assert q.status_code == 200, q.text
    r = await client.post("/api/v1/orders", headers={**h, "X-Idempotency-Key": str(uuid.uuid4())}, json={
        "restaurant_id": rest["id"], "items": cart, "payment_method": "upi", "quote_token": q.json()["token"],
        "delivery_address": {"street": "Flat 302", "city": "Hyderabad", "state": "Telangana", "zip": "500081", "country": "IN"}})
    assert r.status_code == 201, r.text
    return r.json()


def user_id(h: dict) -> str:
    import base64
    import json

    part = h["Authorization"].split()[1].split(".")[1]
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))["sub"]


async def assign(client: AsyncClient, order_id: str, rider: dict, *, sign: bool = True):  # type: ignore[no-untyped-def]
    """What realtime does when a rider accepts an offer (P14): a signed internal call."""
    import json

    from shared import internal_auth

    path = f"/api/v1/internal/orders/{order_id}/assign-rider"
    body = json.dumps({"rider_id": user_id(rider)}).encode()
    headers = {"content-type": "application/json", **(internal_auth.sign("POST", path, body) if sign else {})}
    return await client.post(path, content=body, headers=headers)


async def pay(client: AsyncClient, h: dict, order: dict, outcome: str = "succeeded") -> dict:
    r = await client.post("/api/v1/payments/initiate", headers=h, json={"order_id": order["id"], "payment_method_type": "upi"})
    assert r.status_code == 201, r.text
    intent = r.json()
    r = await client.post(f"/api/v1/payments/fake/{intent['payment_intent_id']}/complete", headers=h, json={"outcome": outcome})
    assert r.status_code == 200, r.text
    return intent


async def get(client: AsyncClient, h: dict, order_id: str) -> dict:
    r = await client.get(f"/api/v1/orders/{order_id}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c63000100000500010d0a2db40000000049454e44ae426082")


async def upload(client: AsyncClient, h: dict, purpose: str = "delivery_proof"):  # type: ignore[no-untyped-def]
    return await client.post("/api/v1/uploads", headers=h, data={"purpose": purpose},
                              files={"file": ("door.png", PNG, "image/png")})


async def move(client: AsyncClient, h: dict, order_id: str, new: str, proof: dict | None = None):  # type: ignore[no-untyped-def]
    """Move an order on. A rider delivering sends a photo of the door (P18) unless a proof is given."""
    body: dict = {"status": new}
    if new == "delivered" and proof is None:
        r = await upload(client, h)
        if r.status_code == 201:
            proof = {"method": "photo", "photo_key": r.json()["key"]}
    if proof:
        body["proof"] = proof
    return await client.put(f"/api/v1/orders/{order_id}/status", headers=h, json=body)


async def sweep(minutes: float) -> dict:
    from core_api.modules.orders.service.order import OrderService
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        counts = await OrderService(db).sweep(now=datetime.now(UTC) + timedelta(minutes=minutes))
        await db.commit()
    return counts


async def outbox_types(order_id: str) -> list[str]:
    from sqlalchemy import select

    from shared.db import AsyncSessionLocal
    from shared.outbox import OutboxEvent

    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(OutboxEvent).where(OutboxEvent.aggregate_id == order_id)
                                 .order_by(OutboxEvent.created_at))).scalars().all()
    return [r.event_type for r in rows]


async def payment(order_id: str) -> dict:
    from sqlalchemy import select

    from core_api.modules.payments.models.payment import PaymentIntent
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(PaymentIntent).where(PaymentIntent.order_id == uuid.UUID(order_id))
                                 .order_by(PaymentIntent.created_at))).scalars().all()
    return {"status": rows[-1].status, "amount": rows[-1].amount, "refunded": rows[-1].refunded_amount} if rows else {}


async def test_happy_path(client: AsyncClient) -> None:
    cust = await login(client, "customer1.hyd@example.com")
    order = await new_order(client, cust)
    assert order["status"] == "pending_payment" and order["market_city"] == "IN-TG-HYD"
    assert order["time_zone"] == "Asia/Kolkata"  # every time on the order is shown in the city's zone
    due = datetime.fromisoformat(order["payment_due_at"])
    assert timedelta(minutes=9) < due - datetime.now(UTC) <= timedelta(minutes=10)

    # The amount comes from the order; a wrong one is refused.
    r = await client.post("/api/v1/payments/initiate", headers=cust,
                          json={"order_id": order["id"], "payment_method_type": "upi", "amount": 100, "currency": "INR"})
    assert r.status_code == 409 and "AMOUNT_MISMATCH" in r.text
    intent = await pay(client, cust, order)
    assert intent["amount"] == int(Decimal(str(order["total"])) * 100) and intent["provider"] == "fake"

    o = await get(client, cust, order["id"])
    assert o["status"] == "placed" and o["placed_at"] and o["accept_due_at"] and o["time_zone"] == "Asia/Kolkata"
    mine = (await client.get("/api/v1/orders", headers=cust)).json()["items"]
    assert next(x for x in mine if x["id"] == order["id"])["time_zone"] == "Asia/Kolkata"
    assert timedelta(seconds=170) < datetime.fromisoformat(o["accept_due_at"]) - datetime.now(UTC) <= timedelta(seconds=180)

    partner = await login(client, "partner.hyd@example.com")
    other_partner = await login(client, "partner.boi@example.com")
    assert (await move(client, other_partner, order["id"], "accepted")).status_code == 404
    assert (await move(client, cust, order["id"], "accepted")).status_code == 403
    for s in ("accepted", "preparing", "almost_ready", "ready"):
        r = await move(client, partner, order["id"], s)
        assert r.status_code == 200 and r.json()["status"] == s, r.text
        assert r.json()["time_zone"] == "Asia/Kolkata"

    rider, rider2 = await login(client, "rider1.hyd@example.com"), await login(client, "rider2.hyd@example.com")
    assert (await move(client, partner, order["id"], "picked_up")).status_code == 403
    # Riders are assigned by dispatch (P14), never by claiming an order at pickup.
    assert (await move(client, rider, order["id"], "picked_up")).status_code == 404
    assert (await assign(client, order["id"], rider, sign=False)).status_code == 401
    r = await assign(client, order["id"], rider)
    assert r.status_code == 200 and r.json()["driver_id"] == user_id(rider), r.text
    assert r.json()["pickup"] and r.json()["dropoff"] == [17.4483, 78.3915]
    assert (await assign(client, order["id"], rider)).status_code == 200  # idempotent
    assert (await assign(client, order["id"], rider2)).status_code == 409
    assert (await move(client, rider2, order["id"], "picked_up")).status_code == 404
    r = await move(client, rider, order["id"], "picked_up")
    assert r.status_code == 200 and r.json()["driver_id"] == user_id(rider)
    assert (await move(client, rider2, order["id"], "delivered")).status_code == 404  # not their order
    r = await move(client, rider, order["id"], "delivered")
    assert r.json()["status"] == "delivered" and r.json()["actual_delivery_time"] and r.json()["time_zone"] == "Asia/Kolkata"

    assert await outbox_types(order["id"]) == [
        "order.created", "payment.succeeded", "order.placed",
        "order.status_changed", "order.status_changed", "order.status_changed", "order.status_changed",
        "driver.assigned", "order.status_changed", "order.status_changed",
    ]
    # Who can see it.
    assert (await client.get(f"/api/v1/orders/{order['id']}", headers=other_partner)).status_code == 404
    assert (await client.get(f"/api/v1/orders/{order['id']}", headers=await login(client, "customer2.hyd@example.com"))).status_code == 404
    assert (await client.get(f"/api/v1/orders/{order['id']}", headers=await login(client, "ops.hyd@example.com", "BhojanGoAdmin1"))).status_code == 200
    assert (await client.get(f"/api/v1/orders/{order['id']}", headers=await login(client, "ops.boi@example.com", "BhojanGoAdmin1"))).status_code == 404


async def test_unpaid_order_cancels_after_ten_minutes(client: AsyncClient) -> None:
    cust = await login(client, "customer2.hyd@example.com")
    order = await new_order(client, cust)
    assert (await sweep(minutes=9))["payment_timeout"] == 0 or (await get(client, cust, order["id"]))["status"] == "pending_payment"
    assert (await get(client, cust, order["id"]))["status"] == "pending_payment"
    await sweep(minutes=11)
    o = await get(client, cust, order["id"])
    assert (o["status"], o["cancellation_reason"], o["cancelled_by"]) == ("cancelled", "payment_timeout", "system")
    r = await client.post("/api/v1/payments/initiate", headers=cust, json={"order_id": order["id"], "payment_method_type": "upi"})
    assert r.status_code == 409 and "ORDER_NOT_PAYABLE" in r.text


async def test_payment_arriving_after_the_timeout_is_refunded(client: AsyncClient) -> None:
    cust = await login(client, "customer3.hyd@example.com")
    order = await new_order(client, cust)
    r = await client.post("/api/v1/payments/initiate", headers=cust, json={"order_id": order["id"], "payment_method_type": "upi"})
    intent = r.json()
    await sweep(minutes=11)  # the customer took too long in the payment app
    assert (await get(client, cust, order["id"]))["status"] == "cancelled"
    r = await client.post(f"/api/v1/payments/fake/{intent['payment_intent_id']}/complete", headers=cust, json={"outcome": "succeeded"})
    assert r.status_code == 200
    assert (await get(client, cust, order["id"]))["status"] == "cancelled"
    p = await payment(order["id"])
    assert p["status"] == "refunded" and p["refunded"] == p["amount"]
    assert {"order.payment_after_cancel", "payment.refunded"} <= set(await outbox_types(order["id"]))


async def test_restaurant_that_does_not_accept_in_three_minutes(client: AsyncClient) -> None:
    cust = await login(client, "customer4.hyd@example.com")
    order = await new_order(client, cust)
    await pay(client, cust, order)
    await sweep(minutes=2)
    assert (await get(client, cust, order["id"]))["status"] == "placed"
    await sweep(minutes=4)
    o = await get(client, cust, order["id"])
    assert (o["status"], o["cancellation_reason"]) == ("cancelled", "restaurant_no_response")
    p = await payment(order["id"])
    assert p["status"] == "refunded" and p["refunded"] == p["amount"]
    # Too late for the restaurant now.
    assert (await move(client, await login(client, "partner.hyd@example.com"), order["id"], "accepted")).status_code == 409


async def test_failed_payment_keeps_the_order_waiting(client: AsyncClient) -> None:
    cust = await login(client, "customer5.hyd@example.com")
    order = await new_order(client, cust)
    await pay(client, cust, order, outcome="failed")
    assert (await get(client, cust, order["id"]))["status"] == "pending_payment"
    await pay(client, cust, order)  # the retry is a new payment attempt
    assert (await get(client, cust, order["id"]))["status"] == "placed"


async def test_customer_cancel_rules(client: AsyncClient) -> None:
    cust = await login(client, "customer1.hyd@example.com")
    partner = await login(client, "partner.hyd@example.com")

    placed = await new_order(client, cust)
    await pay(client, cust, placed)
    r = await client.post(f"/api/v1/orders/{placed['id']}/cancel", headers=cust, json={"reason": "customer_cancelled"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert (await payment(placed["id"]))["status"] == "refunded"

    accepted = await new_order(client, cust)
    await pay(client, cust, accepted)
    await move(client, partner, accepted["id"], "accepted")
    from sqlalchemy import update

    from core_api.modules.orders.models.order import Order
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:  # placed 5 minutes ago: past the 2-minute window
        await db.execute(update(Order).where(Order.id == uuid.UUID(accepted["id"]))
                         .values(placed_at=datetime.now(UTC) - timedelta(minutes=5)))
        await db.commit()
    r = await client.post(f"/api/v1/orders/{accepted['id']}/cancel", headers=cust, json={"reason": "customer_cancelled"})
    assert r.status_code == 409 and "CANCEL_WINDOW_PASSED" in r.text
    r = await client.post(f"/api/v1/orders/{accepted['id']}/cancel", headers=partner, json={"reason": "item_unavailable"})
    assert r.status_code == 200 and r.json()["cancelled_by"] == "restaurant"


async def test_customer_sees_when_they_may_cancel_and_what_comes_back(client: AsyncClient) -> None:
    """R8: GET /orders/{id} tells the customer (only) whether they may cancel now and what
    comes back; the button follows it, and a cancel that lost the race gets a clear 409."""
    cust = await login(client, "customer1.hyd@example.com")
    partner = await login(client, "partner.hyd@example.com")

    order = await new_order(client, cust)
    unpaid = (await get(client, cust, order["id"]))["customer_cancel"]
    assert unpaid == {"until": None, "refund": 0.0, "refund_to": order["payment_method"]}  # nothing charged yet
    await pay(client, cust, order)
    placed = await get(client, cust, order["id"])
    assert placed["customer_cancel"]["refund"] == placed["total"] and placed["customer_cancel"]["until"] is None
    # The kitchen and anyone else never see it.
    r = await client.get(f"/api/v1/orders/{order['id']}", headers=partner)
    assert r.status_code == 200 and r.json()["customer_cancel"] is None

    await move(client, partner, order["id"], "accepted")
    accepted = await get(client, cust, order["id"])
    until = datetime.fromisoformat(accepted["customer_cancel"]["until"])
    assert until == datetime.fromisoformat(accepted["placed_at"]) + timedelta(minutes=2)

    from sqlalchemy import update

    from core_api.modules.orders.models.order import Order
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:  # the window passes while the page is open
        await db.execute(update(Order).where(Order.id == uuid.UUID(order["id"]))
                         .values(placed_at=datetime.now(UTC) - timedelta(minutes=5)))
        await db.commit()
    assert (await get(client, cust, order["id"]))["customer_cancel"] is None
    r = await client.post(f"/api/v1/orders/{order['id']}/cancel", headers=cust, json={"reason": "customer_cancelled"})
    assert r.status_code == 409 and "CANCEL_WINDOW_PASSED" in r.text

    again = await new_order(client, cust)
    await pay(client, cust, again)
    r = await client.post(f"/api/v1/orders/{again['id']}/cancel", headers=cust, json={"reason": "customer_cancelled"})
    assert r.status_code == 200
    done = await get(client, cust, again["id"])
    assert done["status"] == "cancelled" and done["customer_cancel"] is None
    assert done["refunded"] == done["total"]  # the refund line on the tracking page


async def test_outbox_relay_publishes_each_event_once() -> None:
    from worker.app.services.outbox_relay import relay_once

    sent: list[dict] = []
    while await relay_once(publish=lambda row: sent.append(row.envelope)):
        pass
    assert sent and all({"event_id", "event_type", "payload", "timestamp"} <= set(e) for e in sent)
    assert any(e["event_type"] == "order.placed" for e in sent)
    assert await relay_once(publish=lambda row: sent.append(row.envelope)) == 0


async def test_a_failing_refund_does_not_block_other_timeouts(client: AsyncClient, monkeypatch) -> None:
    """The provider is down for one refund: that order is still cancelled (refund
    flagged for finance), and the sweep carries on with the others."""
    from core_api.modules.payments.service import gateways

    cust = await login(client, "customer3.hyd@example.com")
    stuck, unpaid = await new_order(client, cust), await new_order(client, cust)
    await pay(client, cust, stuck)

    async def provider_down(self, *a, **k):  # type: ignore[no-untyped-def]
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(gateways.FakeGateway, "refund", provider_down)
    counts = await sweep(minutes=11)
    assert counts["restaurant_no_response"] >= 1 and counts["payment_timeout"] >= 1
    assert (await get(client, cust, stuck["id"]))["status"] == "cancelled"
    assert (await get(client, cust, unpaid["id"]))["status"] == "cancelled"
    assert "payment.refund_failed" in await outbox_types(stuck["id"])
    assert (await payment(stuck["id"]))["status"] == "succeeded"  # money not yet returned: finance follows up
