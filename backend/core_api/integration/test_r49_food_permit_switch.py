"""R49 (the R48 rehearsal's S13): admin Markets' "Food permit" switch: set for a country, a state overriding it
either way (None: same as the country). A Boise restaurant follows Idaho's setting, else the US's."""
import os
import uuid

import pytest
from httpx import AsyncClient

from core_api.integration.test_orders_flow import client, login  # noqa: F401
from core_api.integration.test_r37_offer_budget import scalar

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


async def needed(rid: str) -> bool:
    from core_api.modules.catalog.service import permits
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return await permits.required(db, "US", uuid.UUID(rid))


async def test_the_country_switch_and_a_state_override(client: AsyncClient) -> None:  # noqa: F811
    cm = await login(client, "cm.us@example.com", "BhojanGoAdmin1")
    rid = await scalar("SELECT id::text FROM restaurants WHERE country = 'US' AND city = 'Boise' AND deleted_at IS NULL ORDER BY name LIMIT 1")
    region = await scalar("SELECT r.code FROM regions r JOIN cities c ON c.region_id = r.id WHERE c.code = 'US-ID-BOI'")
    raw = await scalar("SELECT settings->>'food_permit_required' FROM countries WHERE code = 'US'")
    before = None if raw is None else raw == "true"
    try:
        async def country(v: object) -> None:
            r = await client.patch("/api/v1/markets/countries/US", headers=cm, json={"settings": {"food_permit_required": v}})
            assert r.status_code == 200, r.text

        async def state(v: object) -> None:
            r = await client.patch(f"/api/v1/markets/regions/{region}", headers=cm, json={"settings": {"food_permit_required": v}})
            assert r.status_code == 200, r.text

        await country(True)
        await state(None)
        assert await needed(rid), "the US asks; Idaho is the same as the US"
        await state(False)
        assert not await needed(rid), "Idaho doesn't, though the US does"
        await country(False)
        await state(True)
        assert await needed(rid), "Idaho does, though the US doesn't"
        bad = await client.patch(f"/api/v1/markets/regions/{region}", headers=cm, json={"settings": {"food_permit_required": "yes"}})
        assert 400 <= bad.status_code < 500 and bad.json()["detail"]["code"] == "MARKET_RULE", bad.text
    finally:
        await client.patch(f"/api/v1/markets/regions/{region}", headers=cm, json={"settings": {"food_permit_required": None}})
        await client.patch("/api/v1/markets/countries/US", headers=cm, json={"settings": {"food_permit_required": before}})
