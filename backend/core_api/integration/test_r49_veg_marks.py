"""R49 (the R48 rehearsal's S5): veg / non-veg marks only where the market uses them (FSSAI: India). A US
menu sends no is_veg at all (not even null), on the customers' menu and the tablet's; India's keeps them."""
import os

import pytest
from httpx import AsyncClient

from core_api.integration.test_orders_flow import client, login  # noqa: F401
from core_api.integration.test_r37_offer_budget import scalar

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


def dishes(menu: dict) -> list[dict]:
    return [i for c in menu["categories"] for i in c["items"]] + list(menu.get("uncategorized_items") or [])


@pytest.mark.parametrize("country,marks", [("US", False), ("IN", True)])
async def test_veg_marks_only_where_the_market_uses_them(client: AsyncClient, country: str, marks: bool) -> None:  # noqa: F811
    rid = await scalar("""SELECT r.id::text FROM restaurants r JOIN menu_items m ON m.restaurant_id = r.id
                          WHERE r.country = :c AND r.status = 'active' AND r.deleted_at IS NULL AND m.deleted_at IS NULL
                          ORDER BY r.name LIMIT 1""", c=country)
    menu = (await client.get(f"/api/v1/restaurants/{rid}/menu")).json()
    items = dishes(menu)
    assert items, menu
    if marks:
        assert all(isinstance(i["is_veg"], bool) for i in items), "India: every dish says veg or non-veg"
    else:
        assert all("is_veg" not in i for i in items), "US: no veg / non-veg value is sent at all"
