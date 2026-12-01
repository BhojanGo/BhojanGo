"""R49 (the R48 rehearsal's S15): admin Finance and the restaurant's tablet show this week's running amounts,
worked out by the payout run's own code ("Week so far · not final"). Checked against the run's preview for the
same week, US and India, for finance and for the restaurant itself (and nobody else's restaurant)."""
import os
from decimal import Decimal

import pytest
from httpx import AsyncClient

from core_api.integration.test_orders_flow import client, login  # noqa: F401
from core_api.integration.test_r37_offer_budget import scalar

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


@pytest.mark.parametrize("country,finance,owner", [("US", "finance.us@example.com", "partner.boi@example.com"),
                                                   ("IN", "finance.in@example.com", "partner.hyd@example.com")])
async def test_week_so_far_matches_the_run_s_own_preview(client: AsyncClient, country: str, finance: str, owner: str) -> None:  # noqa: F811
    fin = await login(client, finance, "BhojanGoAdmin1")
    r = await client.get("/api/v1/finance/week-so-far", headers=fin, params={"country": country})
    assert r.status_code == 200, r.text
    week = r.json()
    assert week["final"] is False and week["country"] == country and week["week"]["start"] < week["week"]["end"]
    for row in week["restaurants"]:
        p = (await client.get(f"/api/v1/finance/payout-preview/restaurants/{row['restaurant_id']}", headers=fin,
                              params={"country": country, **week["week"]})).json()
        assert Decimal(row["earned"]) == Decimal(p["total"]), (row, p["total"])
        assert Decimal(row["to_pay"]) == Decimal(max(p["amount"], 0)) / 100, (row, p["amount"])
    for row in week["riders"]:
        assert Decimal(row["to_pay"]) >= 0 and row["orders"] >= 1

    me = await login(client, owner)
    rid = await scalar("SELECT r.id::text FROM restaurants r JOIN users u ON u.id = r.owner_id WHERE u.email = :e ORDER BY r.name LIMIT 1", e=owner)
    mine = await client.get(f"/api/v1/restaurants/{rid}/week-so-far", headers=me)
    assert mine.status_code == 200, mine.text
    m = mine.json()
    assert m["final"] is False and m["week"] == week["week"] and m["restaurant_id"] == rid
    row = next((x for x in week["restaurants"] if x["restaurant_id"] == rid), None)
    if row is not None:
        assert (m["earned"], m["to_pay"]) == (row["earned"], row["to_pay"]), "the tablet shows what finance sees"
