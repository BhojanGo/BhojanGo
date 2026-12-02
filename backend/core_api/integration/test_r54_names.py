"""R54 (the r53 review: a phone sign-up was "BhojanGo customer" everywhere) on Postgres.

* A new phone account has no name ("", never a placeholder) and needs_name: the apps and the website ask
  "What should we call you?" after the code. Saving a name, or Skip, ends the question (on every device).
* An account from before R54 still holding the placeholder reads as no name everywhere (no stored row rewritten).
* The restaurant sees the customer as first name + last initial ("Priya S."), as the delivery partner does.
"""
import os

import pytest
from httpx import ASGITransport, AsyncClient

from core_api.integration.test_orders_flow import login, new_order
from core_api.integration.test_signup import new_number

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


async def test_a_new_phone_account_is_asked_its_name_once(client: AsyncClient) -> None:
    h = await new_number(client)
    me = (await client.get("/api/v1/users/me", headers=h)).json()
    assert (me["full_name"], me["needs_name"]) == ("", True), me
    stored = await _sql("SELECT full_name FROM users WHERE id = CAST(:u AS uuid)", u=me["id"])
    assert stored[0][0] == "", "a placeholder was stored"
    r = await client.patch("/api/v1/users/me", headers=h, json={"full_name": "Asha Rao"})
    assert r.status_code == 200 and (r.json()["full_name"], r.json()["needs_name"]) == ("Asha Rao", False), r.text
    assert (await client.delete("/api/v1/users/me", headers=h)).status_code == 200

    h = await new_number(client)
    r = await client.post("/api/v1/users/me/skip-name", headers=h)
    assert r.status_code == 200 and (r.json()["full_name"], r.json()["needs_name"]) == ("", False), r.text
    again = (await client.get("/api/v1/users/me", headers=h)).json()
    assert again["needs_name"] is False, "asked again after Skip"
    assert (await client.delete("/api/v1/users/me", headers=h)).status_code == 200


async def test_the_old_placeholder_reads_as_no_name_and_kitchens_see_first_name_and_initial(client: AsyncClient) -> None:
    cust = await login(client, "customer3.hyd@example.com")
    me = (await client.get("/api/v1/users/me", headers=cust)).json()
    before = me["full_name"]
    try:
        await _sql("UPDATE users SET full_name = 'BhojanGo customer' WHERE id = CAST(:u AS uuid)", u=me["id"])
        now = (await client.get("/api/v1/users/me", headers=cust)).json()
        assert now["full_name"] == "" and now["needs_name"] is True, now
        await _sql("UPDATE users SET full_name = 'Priya Sharma' WHERE id = CAST(:u AS uuid)", u=me["id"])
        order = await new_order(client, cust)
        init = await client.post("/api/v1/payments/initiate", headers=cust,
                                 json={"order_id": order["id"], "payment_method_type": "upi", "interactive": True})
        done = await client.post(init.json()["checkout"]["complete_path"], headers=cust, json={"outcome": "succeeded"})
        assert done.status_code == 200, done.text
        partner = await login(client, "partner.hyd@example.com")
        rest = order["restaurant_id"]
        board = (await client.get(f"/api/v1/orders/restaurant/{rest}", headers=partner, params={"limit": 50})).json()
        mine = next(o for o in board["items"] if o["id"] == order["id"])
        assert mine["customer"]["name"] == "Priya S.", mine["customer"]
    finally:
        await _sql("UPDATE users SET full_name = :n WHERE id = CAST(:u AS uuid)", n=before or "Customer Three", u=me["id"])
