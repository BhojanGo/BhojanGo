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


@pytest.mark.parametrize("country,finance", [("US", "finance.us@example.com"), ("IN", "finance.in@example.com")])
async def test_r50_breakdown_adds_up_and_matches_the_db(client: AsyncClient, country: str, finance: str) -> None:  # noqa: F811
    """R50: Food sales − Card fees − Refunds − Held for disputes ± Carried from last week = Week so far; the dispute
    line is the restaurant's open chargeback holds in the database, and a weekly statement has the same lines."""
    fin = await login(client, finance, "BhojanGoAdmin1")
    week = (await client.get("/api/v1/finance/week-so-far", headers=fin, params={"country": country})).json()
    for row in week["restaurants"]:
        lines = {x["code"]: Decimal(x["amount"]) for x in row["breakdown"]}
        assert {"food_sales", "card_fees", "refunds", "disputes", "carried_in", "total"} <= set(lines), row["breakdown"]
        assert sum(v for k, v in lines.items() if k != "total") == lines["total"] == Decimal(row["amount"]), row
        assert Decimal(row["to_pay"]) == max(lines["total"], Decimal(0))
        assert lines["total"] - lines["disputes"] - lines["carried_in"] == Decimal(row["earned"]), row
        # what the next run does with each of its chargebacks, from payment_disputes (disputes.adjustment, in SQL)
        net = await scalar("SELECT coalesce(sum(CASE WHEN outcome IS NULL THEN (CASE WHEN hold_statement_id IS NULL AND held > 0 THEN -held ELSE 0 END) "
                     "WHEN settle_statement_id IS NULL THEN (CASE WHEN hold_statement_id IS NOT NULL THEN held ELSE 0 END) "
                     "- coalesce(restaurant_loss, 0) ELSE 0 END), 0) FROM payment_disputes WHERE restaurant_id = CAST(:r AS uuid)", r=row["restaurant_id"])
        got = lines["disputes"] + lines.get("disputes_lost", 0) + lines.get("disputes_released", 0)
        assert got == Decimal(net) / 100, (row["name"], got, net)
    run = await scalar("SELECT s.id::text FROM payout_statements s JOIN payout_runs r ON r.id = s.run_id "
                       "WHERE r.country = :c AND s.payee_type = 'restaurant' "
                       # a statement a payout run wrote: other tests leave hand-made ones (an amount, an empty summary),
                       # and which files share a database changes whenever a test file is added
                       "AND s.summary->>'orders' IS NOT NULL ORDER BY r.period_start DESC LIMIT 1", c=country)
    if run:
        got = (await client.get(f"/api/v1/finance/statements/{run}", headers=fin)).json()
        lines = {x["code"]: Decimal(x["amount"]) for x in got["breakdown"]}
        assert lines["total"] == Decimal(got["amount"]) / 100 and lines["carried_in"] == Decimal(got["carried_in"]) / 100
