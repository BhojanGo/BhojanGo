"""Spec 03 (docs/specs/03-two-country.md): one country per deployment.

Section 2: with DEPLOYMENT_COUNTRY set, every route that would bring another country's data in answers 409
{"code": "wrong_country", "country": <the other>, "site": <its config/markets.json entry>}. Each guard runs with
DEPLOYMENT_COUNTRY=US and again with IN; unset (make dev, CI: every country) the same requests aren't refused.
Section 1: core-api refuses to start when the countries table has another open country.

    RUN_MIGRATED_DB_TESTS=1 uv run pytest core_api/integration/test_two_countries.py -v
"""
import os
import random
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import pytest
from httpx import ASGITransport, AsyncClient

from core_api.modules.identity.tests.signin import login_response
from shared import markets

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)

ADMIN_PW = "BhojanGoAdmin1"
PASSWORD = "BhojanGo123" * 2  # a new account's password (12+ characters)
OTHER = {"US": "IN", "IN": "US"}
CITY = {"US": "US-ID-BOI", "IN": "IN-TG-HYD"}
REGION = {"US": "US-ID", "IN": "IN-TG"}
CUSTOMER = {"US": "customer1.boi@example.com", "IN": "customer1.hyd@example.com"}
PARTNER = {"US": "partner.boi@example.com", "IN": "partner.hyd@example.com"}
WHERE = {"US": {"lat": 43.6290, "lng": -116.2070}, "IN": {"lat": 17.4483, "lng": 78.3915}}


def phone(country: str) -> str:
    """A fresh number of the country (the seed's fixed-code prefixes, so no SMS is ever needed)."""
    n = random.randint(0, 99)
    return f"+12085550{300 + n}" if country == "US" else f"+91900000{3000 + n}"


@pytest.fixture
async def client():  # type: ignore[no-untyped-def]
    from core_api.main import app
    from shared.db import engine
    from shared.redis import close_redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await close_redis()
    await engine.dispose()


def serve(monkeypatch, country: str | None) -> None:  # type: ignore[no-untyped-def]
    from shared.config import get_settings

    monkeypatch.setattr(get_settings(), "DEPLOYMENT_COUNTRY", country or "")


_tokens: dict[str, dict] = {}  # access tokens last 15 minutes: one sign-in per account for the whole file


async def auth(client: AsyncClient, email: str, password: str = "BhojanGo123") -> dict:
    if email not in _tokens:
        r = await login_response(client, email, password)
        assert r.status_code == 200, r.text
        body = r.json()
        _tokens[email] = {"Authorization": f"Bearer {body['access_token']}"}
    return _tokens[email]


def user_id(h: dict) -> str:
    from core_api.integration.test_orders_flow import user_id as uid

    return uid(h)


async def scalar(sql: str, **params):  # type: ignore[no-untyped-def]
    from sqlalchemy import text

    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return (await db.execute(text(sql), params)).scalar()


def env() -> str:
    """markets.json's environment for this run's APP_ENV ("local" in CI and make dev)."""
    from shared.config import get_settings

    s = get_settings()
    return markets.environment(s.APP_ENV, s.production_named)


def assert_wrong_country(r, country: str) -> None:  # type: ignore[no-untyped-def]
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["code"] == "wrong_country" and body["country"] == country, body
    assert body["site"] == markets.site(country, env()), body
    assert set(body["site"]) == set(markets.ENTRY_FIELDS)
    assert body["detail"]["code"] == "wrong_country"


def not_wrong_country(r) -> None:  # type: ignore[no-untyped-def]
    code = r.json().get("code") if r.headers.get("content-type", "").startswith("application/json") else None
    assert code != "wrong_country", r.text


# ── the guards: each sends another country's data ────────────────────────────
# (own, other) -> the response. ``unset_safe``: also sent with no DEPLOYMENT_COUNTRY, where it must not be refused
# as wrong_country (the rest would change seeded accounts or markets if they went through).

@dataclass
class Guard:
    send: Callable[[AsyncClient, str, str], Awaitable]
    unset_safe: bool = False


async def _send_otp_country(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/auth/send-otp", json={"phone": phone(other), "country": other})


async def _send_otp_phone(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    """The app's country is ours but the number is the other country's."""
    return await c.post("/api/v1/auth/send-otp", json={"phone": phone(other), "country": own})


async def _verify_otp(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/auth/verify-otp", json={"phone": phone(other), "otp": "000000"})


async def _phone_sign_in(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/auth/phone", json={"phone": phone(other), "otp": "000000", "country": other})


async def _reset_password(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/auth/reset-password",
                        json={"phone": phone(other), "otp": "000000", "new_password": PASSWORD})


async def _email_sign_up(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/auth/email/sign-up", json={
        "email": f"tc-{uuid.uuid4().hex[:8]}@example.com", "password": PASSWORD, "country": other})


async def _social_sign_up(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/auth/social-login", json={"provider": "google", "token": "t" * 20, "country": other})


async def _kitchen_apply(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/kitchens/apply", json={
        "kitchen_name": "Two Country Kitchen", "city_code": CITY[other], "full_name": "Tc Owner", "phone": phone(other),
        "email": f"tc-k-{uuid.uuid4().hex[:8]}@example.com", "password": PASSWORD, "accept_terms": True})


async def _rider_apply(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/riders/apply", headers=await auth(c, CUSTOMER[own]), json={
        "full_name": "Tc Rider", "city_code": CITY[other], "date_of_birth": "1995-06-15", "vehicle": "scooter"})


async def _restaurant_apply(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/restaurants/apply", headers=await auth(c, CUSTOMER[own]), json={
        "full_name": "Tc Owner", "kitchen_name": "Tc Kitchen", "city_code": CITY[other]})


async def _link_phone(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/me/phone", headers=await auth(c, CUSTOMER[own]),
                        json={"phone": phone(other), "country": own})


async def _grant_role(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    """An invitation: a role in the other country's market."""
    target = user_id(await auth(c, CUSTOMER[own]))
    return await c.post("/api/v1/admin/role-assignments", headers=await auth(c, "admin@example.com", ADMIN_PW),
                        json={"user_id": target, "role": "viewer", "scope": other})


async def _create_country(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/markets/countries", headers=await auth(c, "admin@example.com", ADMIN_PW), json={
        "code": other, "name": "Elsewhere", "currency": "USD" if other == "US" else "INR", "locales": ["en-US"],
        "timezone": "UTC", "phone_code": "+1" if other == "US" else "+91", "payment_providers": ["stripe"],
        "tax_regime": "us_sales_tax"})


async def _publish_country(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.patch(f"/api/v1/markets/countries/{other}", headers=await auth(c, "admin@example.com", ADMIN_PW),
                         json={"status": "live"})


async def _create_region(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post(f"/api/v1/markets/countries/{other}/regions",
                        headers=await auth(c, "admin@example.com", ADMIN_PW), json={"code": f"{other}-ZQ", "name": "Zq"})


async def _update_region(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.patch(f"/api/v1/markets/regions/{REGION[other]}",
                         headers=await auth(c, "admin@example.com", ADMIN_PW), json={"status": "live"})


async def _create_city(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post(f"/api/v1/markets/regions/{REGION[other]}/cities",
                        headers=await auth(c, "admin@example.com", ADMIN_PW),
                        json={"code": f"{REGION[other]}-ZQ", "name": "Zqville", "center_lat": 10, "center_lng": 10})


async def _update_city(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.patch(f"/api/v1/markets/cities/{CITY[other]}", headers=await auth(c, "admin@example.com", ADMIN_PW),
                         json={"status": "live"})


def _box(lat: float, lng: float, d: float = 0.001) -> dict:
    ring = [[lng - d, lat - d], [lng + d, lat - d], [lng + d, lat + d], [lng - d, lat + d], [lng - d, lat - d]]
    return {"type": "Polygon", "coordinates": [ring]}


async def _create_zone(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    w = WHERE[other]
    return await c.post(f"/api/v1/markets/cities/{CITY[other]}/zones", headers=await auth(c, "admin@example.com", ADMIN_PW),
                        json={"name": "Tc zone", "polygon": _box(w["lat"], w["lng"])})


async def _update_zone(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    zone = await scalar("SELECT z.id FROM zones z JOIN cities c ON c.id = z.city_id WHERE c.code = :c LIMIT 1",
                        c=CITY[other])
    return await c.patch(f"/api/v1/markets/zones/{zone}", headers=await auth(c, "admin@example.com", ADMIN_PW),
                         json={"color": "#123456"})


async def _create_restaurant(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    us = other == "US"
    address = {"street": "1 Tc Rd", "city": "Boise" if us else "Hyderabad", "state": "Idaho" if us else "Telangana",
               "zip": "83702" if us else "500081", "country": other}
    return await c.post("/api/v1/restaurants", headers=await auth(c, PARTNER[own]), json={
        "name": "Tc Kitchen", "cuisine_types": ["Indian"], "currency": "USD" if us else "INR", "country": other,
        "city": address["city"], "address": address, "location": WHERE[other], "delivery_time_min": 20,
        "delivery_time_max": 40, "minimum_order_amount": 0, "delivery_fee": 0})


async def _kitchen_and_item(country: str) -> tuple[str, str]:
    rid = await scalar("SELECT id FROM restaurants WHERE country = :c AND status = 'active' ORDER BY name LIMIT 1",
                       c=country)
    item = await scalar("SELECT id FROM menu_items WHERE restaurant_id = :r ORDER BY name LIMIT 1", r=rid)
    return str(rid), str(item)


async def _quote(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    rid, item = await _kitchen_and_item(other)
    return await c.post("/api/v1/pricing/quote", headers=await auth(c, CUSTOMER[other]), json={
        "restaurant_id": rid, "items": [{"menu_item_id": item, "quantity": 1}], "deliver_to": WHERE[other]})


async def _order(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    rid, item = await _kitchen_and_item(other)
    address = {"street": "1 Tc Rd", "city": "x", "state": "x", "zip": "83702" if other == "US" else "500081",
               "country": other}
    return await c.post("/api/v1/orders", headers={**await auth(c, CUSTOMER[other]), "X-Idempotency-Key": str(uuid.uuid4())},
                        json={"restaurant_id": rid, "items": [{"menu_item_id": item, "quantity": 1}],
                              "payment_method": "card", "quote_token": "not-a-real-quote-token-0123456789", "delivery_address": address})


async def _waitlist_city(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/markets/waitlist", json={
        "email": f"tc-w-{uuid.uuid4().hex[:8]}@example.com", "city_code": CITY[other], "consent": True})


async def _waitlist_phone(c: AsyncClient, own: str, other: str):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/markets/waitlist", json={"phone": phone(other), "lat": WHERE[own]["lat"],
                                                          "lng": WHERE[own]["lng"], "consent": True})


GUARDS: dict[str, Guard] = {
    "send phone code (country)": Guard(_send_otp_country, unset_safe=True),
    "send phone code (number)": Guard(_send_otp_phone, unset_safe=True),
    "check phone code": Guard(_verify_otp, unset_safe=True),
    "phone sign-in / sign-up": Guard(_phone_sign_in, unset_safe=True),
    "reset password by phone": Guard(_reset_password, unset_safe=True),
    "email sign-up": Guard(_email_sign_up, unset_safe=True),
    "social sign-up": Guard(_social_sign_up),
    "kitchen application (website)": Guard(_kitchen_apply, unset_safe=True),
    "kitchen application (signed in)": Guard(_restaurant_apply),
    "delivery partner application": Guard(_rider_apply),
    "link a phone number": Guard(_link_phone, unset_safe=True),
    "notify me (city)": Guard(_waitlist_city),
    "notify me (phone number)": Guard(_waitlist_phone),
    "invitation (admin role)": Guard(_grant_role),
    "create country": Guard(_create_country),
    "publish country": Guard(_publish_country),
    "create state": Guard(_create_region),
    "change state": Guard(_update_region),
    "create city": Guard(_create_city),
    "change city": Guard(_update_city),
    "create zone": Guard(_create_zone),
    "change zone": Guard(_update_zone),
    "create restaurant": Guard(_create_restaurant),
    "quote": Guard(_quote, unset_safe=True),
    "order": Guard(_order, unset_safe=True),
}


@pytest.fixture
def no_social_provider_call(monkeypatch):  # type: ignore[no-untyped-def]
    """Google's token check, answered locally: a new Google account."""
    from core_api.modules.identity.service import oidc

    async def verify(provider: str, token: str, audiences: list[str]) -> oidc.Identity:
        return oidc.Identity(subject=f"tc-{uuid.uuid4().hex}", email=None, email_verified=False, name="Tc Person")

    monkeypatch.setattr(oidc, "verify", verify)


@pytest.mark.parametrize("own", ["US", "IN"])
@pytest.mark.parametrize("guard", list(GUARDS))
async def test_another_countrys_data_is_refused(client: AsyncClient, monkeypatch, no_social_provider_call,
                                                guard: str, own: str) -> None:
    other = OTHER[own]
    await auth(client, CUSTOMER[own]), await auth(client, CUSTOMER[other])  # sign in before serving one country
    serve(monkeypatch, own)
    assert_wrong_country(await GUARDS[guard].send(client, own, other), other)


@pytest.mark.parametrize("country", ["US", "IN"])
@pytest.mark.parametrize("guard", [g for g, x in GUARDS.items() if x.unset_safe])
async def test_unset_serves_every_country(client: AsyncClient, monkeypatch, no_social_provider_call,
                                          guard: str, country: str) -> None:
    """make dev, the tests and CI: no DEPLOYMENT_COUNTRY, both demo countries in one database."""
    serve(monkeypatch, None)
    not_wrong_country(await GUARDS[guard].send(client, OTHER[country], country))


@pytest.mark.parametrize("own", ["US", "IN"])
async def test_own_country_goes_through(client: AsyncClient, monkeypatch, own: str) -> None:
    """The same requests for the deployment's own country aren't refused."""
    serve(monkeypatch, own)
    for send in (_send_otp_country, _email_sign_up, _kitchen_apply, _quote):
        not_wrong_country(await send(client, OTHER[own], own))


@pytest.mark.parametrize("own", ["US", "IN"])
async def test_social_sign_up_without_a_country_is_the_deployments(client: AsyncClient, monkeypatch,
                                                                   no_social_provider_call, own: str) -> None:
    serve(monkeypatch, own)
    r = await client.post("/api/v1/auth/social-login", json={"provider": "google", "token": "t" * 20})
    assert r.status_code == 200, r.text
    me = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.json()["country"] == own


@pytest.mark.parametrize("own", ["US", "IN"])
async def test_paying_for_another_countrys_order_is_refused(client: AsyncClient, monkeypatch, own: str) -> None:
    """Unreachable once sign-up is guarded (spec 03: tested anyway): an order of the other country, placed while
    the database served both, can't be paid on this deployment."""
    from core_api.integration.conftest import open_all_day

    other = OTHER[own]
    serve(monkeypatch, None)
    await open_all_day()
    cust = await auth(client, CUSTOMER[other])
    if other == "IN":
        from core_api.integration.test_orders_flow import new_order

        order = await new_order(client, cust)
    else:
        order = await _boise_order(client, cust)
    serve(monkeypatch, own)
    r = await client.post("/api/v1/payments/initiate", headers=cust, json={"order_id": order["id"],
                                                                         "payment_method_type": "card"})
    assert_wrong_country(r, other)


async def _boise_order(client: AsyncClient, cust: dict) -> dict:
    rest = next(r for r in (await client.get("/api/v1/restaurants", params={"limit": 50})).json()["items"]
                if r["name"] == "Boise Bowl Co.")
    menu = (await client.get(f"/api/v1/restaurants/{rest['id']}/menu")).json()
    item = next(i for c in menu["categories"] for i in c["items"] if i["name"] == "Crispy Tofu Bowl")
    cart = [{"menu_item_id": item["id"], "quantity": 2}]
    q = await client.post("/api/v1/pricing/quote", headers=cust, json={"restaurant_id": rest["id"], "items": cart,
                                                                       "deliver_to": WHERE["US"]})
    assert q.status_code == 200, q.text
    r = await client.post("/api/v1/orders", headers={**cust, "X-Idempotency-Key": str(uuid.uuid4())}, json={
        "restaurant_id": rest["id"], "items": cart, "payment_method": "card", "quote_token": q.json()["token"],
        "delivery_address": {"street": "1510 N 13th St", "city": "Boise", "state": "ID", "zip": "83702", "country": "US"}})
    assert r.status_code == 201, r.text
    return r.json()


# ── section 1: the start-up check against the countries table ───────────────

@pytest.mark.parametrize("own", ["US", "IN"])
async def test_core_api_refuses_to_start_with_another_open_country(monkeypatch, own: str) -> None:
    """The CI database has both countries open: either deployment would refuse to start on it."""
    from core_api import main
    from shared.config import ProductionConfigError
    from shared.db import engine

    serve(monkeypatch, own)
    try:
        with pytest.raises(ProductionConfigError, match=f"has {OTHER[own]} open"):
            await main._check_one_country()
    finally:
        await engine.dispose()


async def test_unset_starts_with_both_countries(monkeypatch) -> None:
    from core_api import main
    from shared.db import engine

    serve(monkeypatch, None)
    try:
        await main._check_one_country()
    finally:
        await engine.dispose()


async def test_a_draft_other_country_is_fine(monkeypatch) -> None:
    """Only countries that aren't drafts count: a draft row holds nobody's data yet."""
    from core_api.modules.markets.service.countries import foreign_open_countries
    from shared.db import AsyncSessionLocal

    serve(monkeypatch, "US")
    from sqlalchemy import text

    async with AsyncSessionLocal() as db:
        assert await foreign_open_countries(db) == ["IN"]
        await db.execute(text("UPDATE countries SET status = 'draft' WHERE code = 'IN'"))
        try:
            assert await foreign_open_countries(db) == []
        finally:
            await db.rollback()  # never committed: the other tests keep India open
