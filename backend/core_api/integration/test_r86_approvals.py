"""R86: the application's "ask for a fix" loop and the messages it queues, the delivery partner's rating, the reject
reason, past orders, reports, ratings, restaurant-funded offers and the discover card states."""
import os
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from core_api.integration.test_orders_flow import assign, client, login, move, new_order, pay  # noqa: F401
from core_api.integration.test_signup import new_number

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


async def events(event_type: str, key: str, value: str) -> list[dict]:
    from shared.db import AsyncSessionLocal
    from shared.outbox import OutboxEvent

    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(OutboxEvent).where(OutboxEvent.event_type == event_type)
                                 .order_by(OutboxEvent.created_at))).scalars().all()
    return [r.envelope["payload"] for r in rows if r.envelope["payload"].get(key) == value]


async def apply(client: AsyncClient, name: str) -> tuple[dict, str]:  # noqa: F811
    h = await new_number(client)
    r = await client.post("/api/v1/restaurants/apply", headers=h, json={
        "full_name": "R86 Owner", "kitchen_name": name, "city_code": "IN-TG-HYD", "street": "Plot 9, Road 12",
        "area": "Banjara Hills", "zip": "500034", "lat": 17.4126, "lng": 78.4400, "cuisines": ["Kerala"]})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()["restaurant_id"]


async def test_ask_for_a_fix_then_send_again_then_approve(client: AsyncClient) -> None:  # noqa: F811
    owner, rid = await apply(client, "R86 Fix Kitchen")
    ops = await login(client, "ops.hyd@example.com", "BhojanGoAdmin1")
    url = f"/api/v1/restaurants/{rid}"
    assert (await client.post(f"{url}/resubmit", headers=owner)).status_code == 409, "nothing was asked for"
    assert (await client.post(f"{url}/request-changes", headers=ops, json={"note": " "})).status_code == 422
    r = await client.post(f"{url}/request-changes", headers=ops, json={"note": "The licence photo is blurred"})
    assert r.status_code == 200 and r.json()["status"] == "changes_requested", r.text
    a = (await client.get(f"{url}/application", headers=owner)).json()
    assert a["status"] == "changes_requested" and a["review_note"] == "The licence photo is blurred", a
    assert [h["action"] for h in a["review_history"]] == ["changes_requested"]
    # the owner can still fix the details, and the admins still see it in their queue
    assert (await client.put(f"{url}/business", headers=owner, json={
        "street": "Plot 10", "area": "Banjara Hills", "zip": "500034", "cuisines": ["Kerala"]})).status_code == 200
    assert rid in [k["id"] for k in (await client.get("/api/v1/restaurants/admin/pending", headers=ops)).json()]
    assert (await client.post(f"{url}/approve", headers=ops)).status_code == 400, "approve works from pending only"
    r = await client.post(f"{url}/resubmit", headers=owner)
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    assert (await client.get(f"{url}/application", headers=owner)).json()["review_note"] is None
    assert (await client.post(f"{url}/approve", headers=ops)).status_code == 200
    sent = await events("restaurant.reviewed", "restaurant_id", rid)
    assert [(e["decision"], e["note"]) for e in sent] == [("changes_requested", "The licence photo is blurred"), ("approved", "")]
    assert all(e["owner_id"] for e in sent)


async def test_turned_down_with_the_reason_shown(client: AsyncClient) -> None:  # noqa: F811
    owner, rid = await apply(client, "R86 No Kitchen")
    ops = await login(client, "ops.hyd@example.com", "BhojanGoAdmin1")
    r = await client.post(f"/api/v1/restaurants/{rid}/reject", headers=ops, params={"reason": "Not a food business"})
    assert r.status_code == 200 and r.json()["status"] == "suspended", r.text
    a = (await client.get(f"/api/v1/restaurants/{rid}/application", headers=owner)).json()
    assert a["status"] == "suspended" and a["review_note"] == "Not a food business"
    assert (await events("restaurant.reviewed", "restaurant_id", rid))[-1]["decision"] == "rejected"


async def test_reject_reason_past_orders_reports_and_ratings(client: AsyncClient) -> None:  # noqa: F811
    customer = await login(client, "customer1.hyd@example.com")
    partner = await login(client, "partner.hyd@example.com")
    rider = await login(client, "rider1.hyd@example.com")
    ops = await login(client, "ops.hyd@example.com", "BhojanGoAdmin1")
    busy = await new_order(client, customer)
    await pay(client, customer, busy)
    r = await client.post(f"/api/v1/orders/{busy['id']}/cancel", headers=partner, json={"reason": "restaurant_busy"})
    assert r.status_code == 200 and r.json()["cancellation_reason"] == "restaurant_busy", r.text

    order = await new_order(client, customer)
    await pay(client, customer, order)
    await move(client, partner, order["id"], "accepted")
    assert (await assign(client, order["id"], rider)).status_code == 200
    for s in ("preparing", "almost_ready", "ready"):
        await move(client, partner, order["id"], s)
    await move(client, rider, order["id"], "picked_up")
    await move(client, rider, order["id"], "delivered")
    r = await client.post(f"/api/v1/orders/{order['id']}/rating", headers=customer,
                          json={"stars": 4, "delivery_stars": 5, "comment": "R86 hot and on time"})
    assert r.status_code == 201 and r.json()["delivery_stars"] == 5, r.text
    # a later change without the delivery stars keeps them
    r = await client.post(f"/api/v1/orders/{order['id']}/rating", headers=customer, json={"stars": 5, "comment": "R86 hot and on time"})
    assert r.json()["delivery_stars"] == 5 and r.json()["stars"] == 5, r.text
    mine = (await client.get("/api/v1/riders/me/ratings", headers=rider)).json()
    assert mine["count"] >= 1 and mine["average"] and any(c["comment"] == "R86 hot and on time" for c in mine["recent"]), mine
    seen = (await client.get("/api/v1/ops/ratings", headers=ops, params={"scope": "IN-TG-HYD"})).json()
    assert any(x["name"] == "Spice Route Kitchen" for x in seen["restaurants"]) and seen["riders"], seen

    past = await client.get("/api/v1/ops/orders", headers=ops, params={"scope": "IN-TG-HYD", "view": "history", "status": "cancelled", "limit": 300})
    assert past.status_code == 200, past.text
    got = {o["id"]: o for o in past.json()}
    assert got[busy["id"]]["cancel_reason"] == "restaurant_busy" and order["id"] not in got
    done = (await client.get("/api/v1/ops/orders", headers=ops, params={"scope": "IN-TG-HYD", "view": "history", "status": "delivered", "limit": 300})).json()
    assert order["id"] in [o["id"] for o in done]
    old = await client.get("/api/v1/ops/orders", headers=ops, params={
        "scope": "IN-TG-HYD", "view": "history", "date_from": "2020-01-01", "date_to": "2020-01-07"})
    assert old.json() == []
    assert (await client.get("/api/v1/ops/orders", headers=ops, params={
        "view": "history", "date_from": "2026-01-02", "date_to": "2026-01-01"})).status_code == 422

    today = datetime.now(UTC).date()
    q = {"scope": "IN-TG-HYD", "date_from": str(today - timedelta(days=2)), "date_to": str(today + timedelta(days=1))}
    rep = (await client.get("/api/v1/ops/reports", headers=ops, params=q)).json()
    assert sum(x["orders"] for x in rep["rows"]) >= 2 and sum(x["cancelled"] for x in rep["rows"]) >= 1, rep
    assert float(sum(float(x["gross"]) for x in rep["rows"])) > 0 and all(x["currency"] == "INR" for x in rep["rows"])
    assert all(x["payouts"] is None for x in rep["rows"]), "city ops doesn't see payouts"
    fin = await login(client, "finance.in@example.com", "BhojanGoAdmin1")
    rep = (await client.get("/api/v1/ops/reports", headers=fin, params={**q, "scope": "IN"})).json()
    assert rep["rows"] and all(x["payouts"] is not None for x in rep["rows"])
    csv_ = await client.get("/api/v1/ops/reports", headers=fin, params={**q, "scope": "IN", "format": "csv"})
    assert csv_.text.startswith("date,country,currency,orders") and "attachment" in csv_.headers["content-disposition"]


async def test_restaurant_offers_are_listed(client: AsyncClient) -> None:  # noqa: F811
    partner = await login(client, "partner.hyd@example.com")
    mine = (await client.get("/api/v1/restaurants/mine", headers=partner)).json()[0]
    r = await client.post(f"/api/v1/restaurants/{mine['id']}/offers", headers=partner, json={
        "template": "free_delivery", "name": "R86 free delivery", "weekly_cap": "500"})
    assert r.status_code == 201, r.text
    ops = await login(client, "ops.hyd@example.com", "BhojanGoAdmin1")
    rows = (await client.get("/api/v1/ops/offers", headers=ops, params={"scope": "IN-TG-HYD"})).json()
    got = next(x for x in rows if x["name"] == "R86 free delivery")
    assert got["weekly_cap"] == "500" and got["used_this_week"] == "0" and got["live"] and got["currency"] == "INR", got
    offer_id = r.json()[0]["id"]
    assert (await client.post(f"/api/v1/restaurants/{mine['id']}/offers/{offer_id}/end", headers=partner)).status_code == 200


async def test_card_states_keep_the_order(client: AsyncClient) -> None:  # noqa: F811
    from core_api.modules.catalog.api.v1 import discover
    from core_api.modules.catalog.models.restaurant import Restaurant
    from shared.db import AsyncSessionLocal

    async def cards() -> dict:
        discover._facts.clear()
        body = (await client.get("/api/v1/discover", params={"lat": 17.4483, "lng": 78.3915})).json()
        return {c["name"]: c for c in body["restaurants"]}

    async def change(**values):  # type: ignore[no-untyped-def]
        async with AsyncSessionLocal() as db:
            r = (await db.execute(select(Restaurant).where(Restaurant.name == "Spice Route Kitchen"))).scalar_one()
            before = {k: getattr(r, k) for k in values}
            for k, v in values.items():
                setattr(r, k, v)
            await db.commit()
        return before

    now = datetime.now(UTC)
    base = (await cards())["Spice Route Kitchen"]
    assert base["open_now"] and not (base["busy"] or base["paused"] or base["opening_soon"])
    before = await change(busy_extra_minutes=10, busy_until=now + timedelta(hours=1))
    c = (await cards())["Spice Route Kitchen"]
    assert c["busy"] and c["eta_min"] == base["eta_min"] + 10 and c["eta_max"] == base["eta_max"] + 10, c
    await change(**before)
    before = await change(is_open=False, paused_until=now + timedelta(hours=1))
    c = (await cards())["Spice Route Kitchen"]
    assert c["paused"] and not c["open_now"] and not c["busy"], c
    await change(**before)
    # approved, its first opening still ahead (a live_since in the future)
    before = await change(live_since=now + timedelta(days=2), is_open=False, paused_until=None)
    c = (await cards())["Spice Route Kitchen"]
    assert c["opening_soon"] and not c["open_now"], c
    everyone = list((await cards()).values())
    keys = [discover.list_order(discover.Card(**x)) for x in everyone]
    assert keys == sorted(keys), "open first, then pickup only, closed, out of area"
    await change(**before)
