"""R48: admin's offer budgets count each place's month on that place's clock.

Spend is booked in the ordering city's month (pricing/service/quotes.py). The list worked out "this month" on the
country's clock for every row, so for a few hours each month (the US is on New York time, Boise two hours behind) a
Boise budget showed the new month's $0 while Boise's orders were still spending November's. CI caught it at
2026-12-01 06:06 UTC (R38 "3 orders, 1 cancelled: $6.00 of $10.00 spent")."""
import os
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient

from core_api.integration.test_orders_flow import client, login  # noqa: F401
from core_api.integration.test_web_v3 import sql

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)

BOISE = "US-ID-BOI"


class _At(datetime):
    """1 December 06:06 UTC: December in New York (the US's clock), still 30 November in Boise."""

    @classmethod
    def now(cls, tz=None):  # type: ignore[no-untyped-def, override]
        t = datetime(2026, 12, 1, 6, 6, tzinfo=UTC)
        return t.astimezone(tz) if tz else t


async def test_a_boise_row_counts_boise_s_month_at_the_turn_of_the_month(client: AsyncClient, monkeypatch) -> None:  # noqa: F811
    from core_api.modules.rules.api.v1 import offers

    maker = await login(client, "cm.us@example.com", "BhojanGoAdmin1")
    await sql("DELETE FROM platform_offer_spend WHERE pool = 'city:US-ID-BOI'")
    try:
        put = await client.put(f"/api/v1/rules/offers/budgets/city/{BOISE}", headers=maker, json={"monthly": "10"})
        assert put.status_code == 200, put.text
        # Boise's November: $6.00 over 2 orders (spent on Boise's clock, as quotes.py books it)
        await sql("INSERT INTO platform_offer_spend (pool, month, currency, spent, orders, alerted) "
                  "VALUES ('city:US-ID-BOI', DATE '2026-11-01', 'USD', 6.00, 2, 0)")
        monkeypatch.setattr(offers, "datetime", _At)
        r = await client.get("/api/v1/rules/offers/budgets", headers=maker, params={"country": "US"})
        assert r.status_code == 200, r.text
        row = next(x for x in r.json()["rows"] if x["code"] == BOISE)
        assert (float(row["spent"]), row["orders"], float(row["left"])) == (6.0, 2, 4.0), row
    finally:
        await sql("DELETE FROM platform_offer_spend WHERE pool = 'city:US-ID-BOI'")
        await client.put(f"/api/v1/rules/offers/budgets/city/{BOISE}", headers=maker, json={"monthly": None})
