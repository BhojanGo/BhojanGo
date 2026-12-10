"""Spec 03 section 6: the totals the deployments share, and admin's "All countries" view.

GET /internal/v1/totals answers a peer's signed request (PEER_TOTALS_SECRET) with numbers only, and 404 to anything
else. GET /api/v1/admin/all-countries/totals (finance and super admins) shows each country's own totals in its own
currency; a peer that doesn't answer within 5 s is "unavailable", never zeros.

    RUN_MIGRATED_DB_TESTS=1 uv run pytest core_api/integration/test_two_country_totals.py -v
"""
import json
import os
import time
from datetime import date, datetime, time as clock, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from core_api.integration.test_two_countries import OTHER, auth, client, env, scalar, serve  # noqa: F401 (fixture)
from shared import peer_auth

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)

ADMIN_PW = "BhojanGoAdmin1"
SECRET = "t" * 40  # a test key (only the two deployments ever hold the real one)
PATH = "/internal/v1/totals"
KEYS = {"orders_placed", "orders_delivered", "orders_cancelled", "order_value_minor", "refunds_minor",
        "kitchen_payouts_minor", "active_kitchens", "active_delivery_partners", "new_customers"}
TODAY = date.today()
PERIOD = [("from", (TODAY - timedelta(days=30)).isoformat()), ("to", (TODAY + timedelta(days=1)).isoformat())]


@pytest.fixture
def peers(monkeypatch):  # type: ignore[no-untyped-def]
    from shared.config import get_settings

    monkeypatch.setattr(get_settings(), "PEER_TOTALS_SECRET", SECRET)


async def signed(client: AsyncClient, params=PERIOD, *, ts: int | None = None, sign_params=None,  # type: ignore[no-untyped-def]
                 secret: str = SECRET):
    h = peer_auth.sign("GET", PATH, sign_params if sign_params is not None else params, ts=ts, secret=secret)
    return await client.get(PATH, params=params, headers=h)


# ── GET /internal/v1/totals ──────────────────────────────────────────────────

@pytest.mark.parametrize("own", ["US", "IN"])
async def test_a_signed_peer_gets_numbers_only(client: AsyncClient, monkeypatch, peers, own: str) -> None:
    serve(monkeypatch, own)
    r = await signed(client)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == KEYS  # the exact key set: nothing else ever crosses
    assert all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in body.values()), body
    text = r.text
    for leak in ("Hyderabad", "Boise", "@example.com", "+91", "+1", "IN-TG", "US-ID", "restaurant_id", "name"):
        assert leak not in text, leak


@pytest.mark.parametrize("own", ["US", "IN"])
async def test_the_numbers_are_the_countrys_own(client: AsyncClient, monkeypatch, peers, own: str) -> None:
    """Orders placed in the period, in the country's currency, counted on its own clock."""
    serve(monkeypatch, own)
    currency = {"US": "USD", "IN": "INR"}[own]
    tz = await scalar("SELECT timezone FROM countries WHERE code = :c", c=own)
    first, last = date.fromisoformat(PERIOD[0][1]), date.fromisoformat(PERIOD[1][1])
    start = datetime.combine(first, clock(0), ZoneInfo(tz))
    end = datetime.combine(last + timedelta(days=1), clock(0), ZoneInfo(tz))
    placed = await scalar("SELECT count(*) FROM orders WHERE currency = :cur AND placed_at >= :s AND placed_at < :e",
                          cur=currency, s=start, e=end)
    value = await scalar("SELECT coalesce(sum(total), 0) FROM orders WHERE currency = :cur AND placed_at >= :s "
                         "AND placed_at < :e AND status = 'delivered'", cur=currency, s=start, e=end)
    body = (await signed(client)).json()
    assert body["orders_placed"] == placed
    assert body["order_value_minor"] == int(value * 100)
    assert body["orders_delivered"] + body["orders_cancelled"] <= body["orders_placed"]


async def test_no_signature_is_404(client: AsyncClient, monkeypatch, peers) -> None:
    serve(monkeypatch, "US")
    r = await client.get(PATH, params=PERIOD)
    assert r.status_code == 404 and "orders" not in r.text


async def test_a_wrong_key_is_404(client: AsyncClient, monkeypatch, peers) -> None:
    serve(monkeypatch, "US")
    assert (await signed(client, secret="not-the-shared-key-0123456789abcdefgh")).status_code == 404


@pytest.mark.parametrize("skew", [-301, 301])
async def test_an_expired_signature_is_404(client: AsyncClient, monkeypatch, peers, skew: int) -> None:
    serve(monkeypatch, "US")
    assert (await signed(client, ts=int(time.time()) + skew)).status_code == 404


async def test_a_replay_with_a_changed_query_is_404(client: AsyncClient, monkeypatch, peers) -> None:
    serve(monkeypatch, "US")
    other = [("from", "2020-01-01"), PERIOD[1]]
    assert (await signed(client, params=other, sign_params=PERIOD)).status_code == 404
    assert (await signed(client, params=[*PERIOD, ("x", "1")], sign_params=PERIOD)).status_code == 404


async def test_user_tokens_never_open_it(client: AsyncClient, monkeypatch, peers) -> None:
    serve(monkeypatch, "US")
    for who, pw in (("admin@example.com", ADMIN_PW), ("finance.us@example.com", ADMIN_PW)):
        assert (await client.get(PATH, params=PERIOD, headers=await auth(client, who, pw))).status_code == 404


async def test_no_peer_secret_or_no_country_is_404(client: AsyncClient, monkeypatch) -> None:
    from shared.config import get_settings

    serve(monkeypatch, "US")
    monkeypatch.setattr(get_settings(), "PEER_TOTALS_SECRET", "")
    assert (await signed(client)).status_code == 404  # signed with a key this deployment doesn't hold
    monkeypatch.setattr(get_settings(), "PEER_TOTALS_SECRET", SECRET)
    serve(monkeypatch, None)  # a local stack serves every country: no single country's totals to give
    assert (await signed(client)).status_code == 404


# ── GET /api/v1/admin/all-countries/totals ──────────────────────────────────

ADMIN_PATH = "/api/v1/admin/all-countries/totals"
ADMIN_PARAMS = dict(PERIOD)


@pytest.mark.parametrize("who", ["admin@example.com", "finance.in@example.com", "finance.us@example.com"])
async def test_finance_and_super_admins_see_it(client: AsyncClient, monkeypatch, who: str) -> None:
    serve(monkeypatch, None)  # local: every open country in this database, each on its own row
    r = await client.get(ADMIN_PATH, params=ADMIN_PARAMS, headers=await auth(client, who, ADMIN_PW))
    assert r.status_code == 200, r.text
    rows = {row["country"]: row for row in r.json()["countries"]}
    assert set(rows) == {"US", "IN"}
    assert rows["US"]["currency"] == "USD" and rows["IN"]["currency"] == "INR"  # never added up or converted
    assert all(row["status"] == "ok" and set(row["totals"]) == KEYS for row in rows.values())
    assert set(r.json()) == {"from_date", "to_date", "countries"}  # no total across currencies


@pytest.mark.parametrize("who", ["cm.in@example.com", "cm.us@example.com", "ops.hyd@example.com",
                                 "support.boi@example.com", "viewer@example.com", "viewer.us@example.com"])
async def test_other_admins_are_refused(client: AsyncClient, who: str) -> None:
    r = await client.get(ADMIN_PATH, params=ADMIN_PARAMS, headers=await auth(client, who, ADMIN_PW))
    assert r.status_code == 403, r.text


@pytest.mark.parametrize("who", ["customer1.hyd@example.com", "partner.boi@example.com", "rider1.hyd@example.com"])
async def test_people_who_arent_admins_are_refused(client: AsyncClient, who: str) -> None:
    assert (await client.get(ADMIN_PATH, params=ADMIN_PARAMS, headers=await auth(client, who))).status_code == 403


async def test_signed_out_is_refused(client: AsyncClient) -> None:
    assert (await client.get(ADMIN_PATH, params=ADMIN_PARAMS)).status_code in (401, 403)


def peer_transport(monkeypatch, handler) -> list[httpx.Request]:  # type: ignore[no-untyped-def]
    """The peer deployment, answered by ``handler`` (no network)."""
    from core_api.modules.finance.api.v1 import totals

    seen: list[httpx.Request] = []
    real = httpx.AsyncClient

    def handle(request: httpx.Request):  # type: ignore[no-untyped-def]
        seen.append(request)
        return handler(request)

    def make(**kw):  # type: ignore[no-untyped-def]
        assert kw.get("timeout") == 5.0  # PEER_TIMEOUT_SECONDS
        return real(transport=httpx.MockTransport(handle), **kw)

    monkeypatch.setattr(totals.httpx, "AsyncClient", make)
    return seen


def one_country_with_a_peer(monkeypatch, own: str) -> None:  # type: ignore[no-untyped-def]
    from shared.config import get_settings

    serve(monkeypatch, own)
    monkeypatch.setattr(get_settings(), "PEER_TOTALS_SECRET", SECRET)
    monkeypatch.setattr(get_settings(), "PEER_COUNTRIES", [OTHER[own]])


ZEROS = {k: 0 for k in KEYS}


@pytest.mark.parametrize("own", ["US", "IN"])
async def test_the_peer_is_asked_signed_and_shown_in_its_own_currency(client: AsyncClient, monkeypatch, own: str) -> None:
    from shared import markets

    one_country_with_a_peer(monkeypatch, own)
    peer = OTHER[own]
    seen = peer_transport(monkeypatch, lambda req: httpx.Response(200, json={**ZEROS, "orders_placed": 7}))
    r = await client.get(ADMIN_PATH, params=ADMIN_PARAMS, headers=await auth(client, "admin@example.com", ADMIN_PW))
    assert r.status_code == 200, r.text
    rows = r.json()["countries"]
    assert [(x["country"], x["source"], x["status"]) for x in rows] == [(own, "own", "ok"), (peer, "peer", "ok")]
    assert rows[1]["currency"] == markets.site(peer, env())["currency"] and rows[1]["totals"]["orders_placed"] == 7
    [req] = seen
    assert str(req.url).startswith(markets.site(peer, env())["api"] + PATH)
    peer_auth_ok = req.headers[peer_auth.SIGNATURE_HEADER] == peer_auth.sign(
        "GET", PATH, list(req.url.params.multi_items()), ts=int(req.headers[peer_auth.TIMESTAMP_HEADER]),
        secret=SECRET)[peer_auth.SIGNATURE_HEADER]
    assert peer_auth_ok


@pytest.mark.parametrize("answer", ["down", "timeout", "refused", "extra field", "not json"])
async def test_a_peer_that_doesnt_answer_is_unavailable_never_zero(client: AsyncClient, monkeypatch, answer: str) -> None:
    one_country_with_a_peer(monkeypatch, "US")

    def handler(req: httpx.Request) -> httpx.Response:
        if answer == "down":
            raise httpx.ConnectError("connection refused", request=req)
        if answer == "timeout":
            raise httpx.ReadTimeout("5 s", request=req)
        if answer == "refused":
            return httpx.Response(404)
        if answer == "extra field":  # a peer must never send more than the numbers: refused, not shown
            return httpx.Response(200, json={**ZEROS, "kitchens": ["Spice Route Kitchen"]})
        return httpx.Response(200, text="<html>")

    peer_transport(monkeypatch, handler)
    r = await client.get(ADMIN_PATH, params=ADMIN_PARAMS, headers=await auth(client, "finance.us@example.com", ADMIN_PW))
    assert r.status_code == 200, r.text
    peer = r.json()["countries"][1]
    assert peer["country"] == "IN" and peer["status"] == "unavailable" and peer["totals"] is None
    assert "Spice Route" not in r.text


async def test_a_real_peer_round_trip(client: AsyncClient, monkeypatch) -> None:
    """The peer is this same code: its signature check accepts what the asking side signs."""
    from core_api.main import app

    one_country_with_a_peer(monkeypatch, "US")
    from core_api.modules.finance.api.v1 import totals

    real = httpx.AsyncClient
    monkeypatch.setattr(totals.httpx, "AsyncClient",
                        lambda **kw: real(transport=ASGITransport(app=app), base_url="http://peer", **kw))
    r = await client.get(ADMIN_PATH, params=ADMIN_PARAMS, headers=await auth(client, "admin@example.com", ADMIN_PW))
    peer = r.json()["countries"][1]
    assert peer["status"] == "ok" and set(peer["totals"]) == KEYS, r.text


def test_the_schema_is_closed() -> None:
    from pydantic import ValidationError

    from core_api.modules.finance.service.totals import CountryTotals

    assert set(CountryTotals.model_fields) == KEYS
    with pytest.raises(ValidationError):
        CountryTotals.model_validate({**ZEROS, "city": "Boise"})
    assert json.loads(CountryTotals(**ZEROS).model_dump_json()) == ZEROS
