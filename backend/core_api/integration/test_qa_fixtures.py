"""R60 on Postgres + Redis: every QA screen fixture makes its rows, signs someone in, and DELETE (or the 2-hour
expiry) removes every row it made; a seed partner's account stays and only the fixture's session is revoked."""
import os
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)
KEY = "integration-" + "k" * 30
H = {"X-QA-Fixture-Key": KEY}
# Rows a fixture may make (the counts must come back exactly after DELETE).
TABLES = ("users", "orders", "addresses", "rider_profiles", "rider_documents", "payout_accounts", "restaurants")


@pytest.fixture
async def client(monkeypatch):  # type: ignore[no-untyped-def]
    from core_api.modules.qa_fixtures.main import router
    from shared.config import get_settings
    from shared.db import engine
    from shared.redis import close_redis

    monkeypatch.setattr(get_settings(), "QA_FIXTURE_KEY", KEY)
    app = FastAPI()
    app.include_router(router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await close_redis()
    await engine.dispose()


@pytest.fixture
async def api():  # type: ignore[no-untyped-def]
    """The real API, to use the session a fixture hands out."""
    from core_api.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def counts() -> dict[str, int]:
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        out = {t: (await db.execute(text(f"SELECT count(*) FROM {t}"))).scalar_one() for t in TABLES}  # noqa: S608
        out["closed"] = (await db.execute(text("SELECT count(*) FROM restaurants WHERE NOT is_open"))).scalar_one()
        return out


async def exists(table: str, ident: str) -> bool:
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return (await db.execute(text(f"SELECT 1 FROM {table} WHERE id = CAST(:i AS uuid)"), {"i": ident})).first() is not None  # noqa: S608


async def make(client: AsyncClient, name: str, market: str) -> dict:
    r = await client.post(f"/qa/fixtures/{name}", headers=H, json={"market": market})
    assert r.status_code == 201, (name, market, r.text)
    return r.json()


ALL = ["customer-signed-in", "cart-with-items", "checkout", "empty-orders", "restaurant-closed", "payment-failed",
       "order-placed", "order-accepted", "order-preparing", "order-ready", "order-picked-up", "order-delivered",
       "order-cancelled", *(f"rider-onboarding-step-{n}" for n in range(1, 6)), "rider-signed-in",
       "rider-online-with-offer", "rider-on-delivery", "partner-apply", "partner-applying", "partner-signed-in",
       "partner-new-order", "partner-board", "partner-menu"]


@pytest.mark.parametrize("market", ["in", "us"])
async def test_every_fixture_then_delete_removes_every_row(client: AsyncClient, api: AsyncClient, market: str) -> None:
    listed = (await client.get("/qa/fixtures", headers=H)).json()["fixtures"]
    assert sorted(f["name"] for f in listed) == sorted(ALL)
    kitchens: dict[str, str] = {}
    for name in ALL:
        before = await counts()
        out = await make(client, name, market)
        scheme = {"customer": "bhojango", "rider": "bhojango-rider", "partner": "bhojango-partner"}[out["app"]]
        link = urlsplit(out["link"])
        q = {k: v[0] for k, v in parse_qs(link.query).items()}
        assert (link.scheme, link.netloc, link.path) == (scheme, "qa", "/open"), out["link"]
        assert q["screen"] == out["screen"] and q["token"] == out["access_token"] and q["refresh"] == out["refresh_token"]
        assert q["net"] == "online" and q["country"] == market.upper()
        me = await api.get("/api/v1/users/me", headers={"Authorization": f"Bearer {out['access_token']}"})
        assert me.status_code == 200, (name, me.text)
        assert me.json()["country"] == market.upper()
        if "order_id" in out["ids"]:
            assert await exists("orders", out["ids"]["order_id"])
            assert q["id"] == out["ids"]["order_id"] or name == "restaurant-closed"
        if name.startswith("order-") or name == "payment-failed":
            o = await api.get(f"/api/v1/orders/{out['ids']['order_id']}",
                                 headers={"Authorization": f"Bearer {out['access_token']}"})
            assert o.status_code == 200, (name, o.text)
        if name in ("cart-with-items", "checkout"):
            assert q["restaurant"] == out["ids"]["restaurant_id"] and q["items"]
        if name == "restaurant-closed":
            assert (await counts())["closed"] == before["closed"] + 1
        if name == "partner-applying":  # R61: the applicant's own kitchen, pending approval, and its application answers
            r = await api.get(f"/api/v1/restaurants/{out['ids']['restaurant_id']}/application",
                              headers={"Authorization": f"Bearer {out['access_token']}"})
            assert r.status_code == 200, r.text
            mine = await api.get("/api/v1/restaurants/mine", headers={"Authorization": f"Bearer {out['access_token']}"})
            assert [k["id"] for k in mine.json()] == [out["ids"]["restaurant_id"]], mine.text
        if name in ("partner-signed-in", "partner-menu", "partner-new-order", "partner-board"):  # R61: the link names the kitchen the app runs
            assert q["restaurant"] == out["ids"]["restaurant_id"]
            kitchens[name] = q["restaurant"]
        assert (await counts()) != before or name.startswith("partner-") and name not in ("partner-new-order", "partner-board")

        d = await client.delete(f"/qa/fixtures/{out['fixture_id']}", headers=H)
        assert d.status_code == 200, (name, d.text)
        assert await counts() == before, name
        if name in ("partner-signed-in", "partner-menu", "partner-new-order", "partner-board"):
            assert await exists("users", out["ids"]["user_id"])  # the seed partner stays
        else:
            assert not await exists("users", out["ids"]["user_id"])
        refreshed = await api.post("/api/v1/auth/refresh", json={"refresh_token": out["refresh_token"]})
        assert refreshed.status_code == 401, (name, refreshed.status_code)
        assert (await client.delete(f"/qa/fixtures/{out['fixture_id']}", headers=H)).status_code == 404
    # R61: a new order never lands in the kitchen the other partner screens run (it covered menu, payouts and help)
    assert kitchens["partner-signed-in"] == kitchens["partner-menu"] != kitchens["partner-new-order"]


async def test_expiry_removes_fixtures_even_without_their_record(client: AsyncClient) -> None:
    from core_api.modules.qa_fixtures import service
    from shared.db import AsyncSessionLocal
    from shared.redis import get_redis

    before = await counts()
    kept = await make(client, "order-preparing", "in")
    lost = await make(client, "rider-onboarding-step-3", "in")
    closed = await make(client, "restaurant-closed", "in")  # its kitchen must open again on expiry
    assert (await counts())["closed"] == before["closed"] + 1
    await (await get_redis()).delete(service.record_key(lost["fixture_id"]))  # Redis lost it: Postgres still knows
    async with AsyncSessionLocal() as db:
        assert (await service.cleanup_expired(db))["users"] == 0  # nothing is old yet
        await db.commit()
    assert await exists("orders", kept["ids"]["order_id"])
    async with AsyncSessionLocal() as db:
        done = await service.cleanup_expired(db, now=datetime.now(UTC) + timedelta(hours=2, minutes=1))
        await db.commit()
    assert done["records"] >= 1 and done["users"] >= 1
    assert await counts() == before
    assert not await exists("orders", kept["ids"]["order_id"])
    assert (await client.delete(f"/qa/fixtures/{closed['fixture_id']}", headers=H)).status_code == 404  # already gone


async def test_fixture_orders_are_never_dispatched_or_swept(client: AsyncClient) -> None:
    """No order a fixture makes is in what realtime dispatches or what the timeout sweeper cancels."""
    from shared.db import AsyncSessionLocal

    made = [await make(client, n, "in") for n in ("order-placed", "order-preparing", "order-ready",
                                                  "rider-online-with-offer", "payment-failed", "partner-new-order",
                                                  "partner-board")]
    ids = [m["ids"]["order_id"] for m in made]
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(text(
            "SELECT id FROM orders WHERE id = ANY(CAST(:ids AS uuid[])) AND ("
            " (status IN ('almost_ready', 'ready') AND driver_id IS NULL AND pickup_lat IS NOT NULL)"
            " OR (status IN ('accepted', 'preparing', 'almost_ready', 'ready') AND driver_id IS NULL AND market_city IS NOT NULL"
            " AND pickup_lat IS NOT NULL))"), {"ids": ids})).all()
        assert rows == []
        # R80: the real deadlines (a tablet on the same demo kitchen showed "149:45 to accept" with the old 2.5 h one) ...
        left = (await db.execute(text(
            "SELECT status, EXTRACT(EPOCH FROM (COALESCE(accept_due_at, payment_due_at) - now())) FROM orders"
            " WHERE id = ANY(CAST(:ids AS uuid[])) AND status IN ('placed', 'pending_payment')"), {"ids": ids})).all()
        # (lower bounds leave a slow CI a minute to build the six fixtures; the old deadline was 9000 s)
        assert left and all((110 if st == "placed" else 530) <= secs <= (181 if st == "placed" else 601) for st, secs in left)
    # ... and the timeout sweeper leaves them alone even once those deadlines are past.
    from core_api.modules.orders.service.order import OrderService

    q = text("SELECT CAST(id AS text), status FROM orders WHERE id = ANY(CAST(:ids AS uuid[]))")
    async with AsyncSessionLocal() as db:
        before = dict((await db.execute(q, {"ids": ids})).all())
        await OrderService(db).sweep(now=datetime.now(UTC) + timedelta(minutes=11))
        await db.commit()
        assert dict((await db.execute(q, {"ids": ids})).all()) == before
    for m in made:
        assert (await client.delete(f"/qa/fixtures/{m['fixture_id']}", headers=H)).status_code == 200


async def test_wrong_country_deployment_refuses(client: AsyncClient, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from shared.config import get_settings

    monkeypatch.setattr(get_settings(), "DEPLOYMENT_COUNTRY", "IN")
    r = await client.post("/qa/fixtures/customer-signed-in", headers=H, json={"market": "us"})
    assert r.status_code == 409


@pytest.mark.parametrize("market", ["in", "us"])
async def test_demo_kitchens_are_open_around_the_clock_on_qa(client: AsyncClient, market: str) -> None:
    """R62: a fixture leaves every demo kitchen of its country open 24 h every day, no closed day around today and its city
    delivering around the clock, so the screens never meet a kitchen closed by the clock (03:00 in Hyderabad is open too)."""
    from core_api.modules.catalog.service import menu
    from core_api.modules.qa_fixtures import service
    from shared.db import AsyncSessionLocal

    made = await make(client, "cart-with-items", market)
    m = service.MARKETS[market]
    async with AsyncSessionLocal() as db:
        ids = [r[0] for r in (await db.execute(text(
            "SELECT r.id FROM restaurants r JOIN users u ON u.id = r.owner_id WHERE r.country = :c AND r.is_active "
            "AND r.deleted_at IS NULL AND u.phone LIKE :p AND u.email NOT LIKE 'qa-fixture-%'"),
            {"c": m["country"], "p": m["seed"][0] + "%"})).all()]
        assert ids
        assert (await db.execute(text("SELECT count(*) FROM store_hours WHERE restaurant_id = ANY(:i) "
                                      "AND NOT (opens = '00:00' AND closes = '00:00')"), {"i": ids})).scalar() == 0
        assert (await db.execute(text("SELECT count(*) FROM store_hour_overrides WHERE restaurant_id = ANY(:i) AND closed "
                                      "AND day BETWEEN current_date - 1 AND current_date + 2"), {"i": ids})).scalar() == 0
        rid = uuid.UUID(made["ids"]["restaurant_id"])
        for hour in (3, 15):  # the small hours and the afternoon
            at = datetime.now(UTC).replace(hour=hour, minute=0)
            av = await menu.availability(db, rid, now=at)
            assert av.open_now, (hour, av.reason)
    # A partner screen ran this kitchen as its tablet 10 minutes ago and closed: the kitchen must stay live (the simulator's).
    import json as _json
    import time as _time

    from shared import kitchen_live

    r = await kitchen_live.redis_client()
    await r.set(kitchen_live.tablet_key(rid), _json.dumps({"at": _time.time() - 600, "via": "socket", "since": _time.time() - 900}))
    again = await make(client, "cart-with-items", market)
    t = await kitchen_live.status(rid)
    assert t.live and t.by_simulator, t
    for f in (made, again):
        assert (await client.delete(f"/qa/fixtures/{f['fixture_id']}", headers=H)).status_code == 200


@pytest.mark.parametrize("market", ["in", "us"])
async def test_partner_screens_never_run_the_customers_kitchen(client: AsyncClient, market: str) -> None:
    """R62: the partner app runs its fixture's kitchen as a tablet, and a tablet that ran a kitchen and closed leaves it "Not
    taking orders right now". So partner-new-order and the other partner screens each run a kitchen the customer screens
    (cart, checkout, dish) never order from."""
    cart = await make(client, "cart-with-items", market)
    new_order = await make(client, "partner-new-order", market)
    signed_in = await make(client, "partner-signed-in", market)
    try:
        customers = cart["ids"]["restaurant_id"]
        assert new_order["ids"]["restaurant_id"] != customers
        assert signed_in["ids"]["restaurant_id"] != customers
    finally:
        for f in (cart, new_order, signed_in):
            await client.delete(f"/qa/fixtures/{f['fixture_id']}", headers=H)
