"""R55 (the r54 review): checkout's tip choices are the same before and after an address is set, website and app.

Before an address there's no quote, so the clients ask GET /pricing/tips?restaurant_id= for the restaurant's city's
``tip_presets`` rule: Boise $2/$3/$5 and Hyderabad ₹10/₹20/₹30, each with the city's preselected default; the same as the
city page's pricing and the quote carry. Public (no sign-in), 404 for an unknown restaurant.
"""
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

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


async def _first(client: AsyncClient, city: str) -> str:
    items = (await client.get("/api/v1/restaurants", params={"limit": 100})).json()["items"]
    return next(r["id"] for r in items if r["city"] == city)


@pytest.mark.parametrize(("city", "page", "amounts"), [("Boise", "us/boise", [2, 3, 5]), ("Hyderabad", "in/hyderabad", [10, 20, 30])])
async def test_tips_before_an_address_are_the_citys(client: AsyncClient, city: str, page: str, amounts: list[int]) -> None:
    rid = await _first(client, city)
    r = await client.get("/api/v1/pricing/tips", params={"restaurant_id": rid})  # no sign-in
    assert r.status_code == 200, r.text
    tips = r.json()
    assert [float(a) for a in tips["amounts"]] == amounts
    city_page = (await client.get(f"/api/v1/markets/cities/{page}")).json()["pricing"]["tip_presets"]
    assert [float(a) for a in city_page["amounts"]] == amounts and tips["default_index"] == city_page["default_index"]
    assert tips["default_index"] is not None  # the city's suggested tip is preselected


async def test_unknown_restaurant_is_404(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/pricing/tips", params={"restaurant_id": str(uuid.uuid4())})).status_code == 404
