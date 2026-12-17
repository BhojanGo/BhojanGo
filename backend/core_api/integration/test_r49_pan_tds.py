"""R49 (the R48 rehearsal's S23/S24): India's PAN in the application, and TDS under section 194-O prepared but
off until the accountant confirms. With the setting off: no TDS. On (0.1%): a kitchen with a PAN pays 0.1%, one
without pays the configured higher rate (5%); a "no PAN" rate alone never switches TDS on. Shown on statements
(tds_percent, the TDS line)."""
import os
import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient

from core_api.integration.test_orders_flow import client, login  # noqa: F401
from core_api.integration.test_r37_offer_budget import scalar
from core_api.integration.test_web_v3 import sql

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


async def test_the_pan_is_saved_checked_and_india_only(client: AsyncClient) -> None:  # noqa: F811
    hyd = await login(client, "partner.hyd@example.com")
    rid = await scalar("SELECT r.id::text FROM restaurants r JOIN users u ON u.id = r.owner_id WHERE u.email = 'partner.hyd@example.com' ORDER BY r.name LIMIT 1")
    before = await scalar("SELECT pan FROM restaurants WHERE id = :r", r=uuid.UUID(rid))
    try:
        assert (await client.put(f"/api/v1/restaurants/{rid}/pan", headers=hyd, json={"pan": "AABCU960"})).status_code == 422
        r = await client.put(f"/api/v1/restaurants/{rid}/pan", headers=hyd, json={"pan": "AABCU9603R"})
        assert r.status_code == 200 and r.json()["pan"] == "AABCU9603R", r.text
        assert (await client.get(f"/api/v1/restaurants/{rid}/application", headers=hyd)).json()["pan"] == "AABCU9603R"
        boi = await login(client, "partner.boi@example.com")
        us = await scalar("SELECT r.id::text FROM restaurants r JOIN users u ON u.id = r.owner_id WHERE u.email = 'partner.boi@example.com' ORDER BY r.name LIMIT 1")
        assert (await client.put(f"/api/v1/restaurants/{us}/pan", headers=boi, json={"pan": "AABCU9603R"})).status_code == 422
    finally:
        await sql("UPDATE restaurants SET pan = :p WHERE id = :r", p=before, r=uuid.UUID(rid))


@pytest.mark.parametrize("rule,pan,expected", [
    (None, None, Decimal("0")),                                                             # off (as shipped)
    ({"rate_percent": "0", "no_pan_rate_percent": "5"}, None, Decimal("0")),                 # still off: 0% base
    ({"rate_percent": "0.1"}, None, Decimal("0.1")),                                         # on, no higher rate set
    ({"rate_percent": "0.1", "no_pan_rate_percent": "5"}, "AABCU9603R", Decimal("0.1")),     # on, with a PAN
    ({"rate_percent": "0.1", "no_pan_rate_percent": "5"}, None, Decimal("5")),               # on, no PAN: 206AA
])
async def test_tds_on_and_off_with_and_without_a_pan(monkeypatch, rule, pan, expected) -> None:  # type: ignore[no-untyped-def]
    from core_api.modules.finance.service import payouts
    from core_api.modules.finance.service import statements as S
    from shared.db import AsyncSessionLocal

    rid = await scalar("SELECT r.id::text FROM restaurants r JOIN users u ON u.id = r.owner_id WHERE u.email = 'partner.hyd@example.com' ORDER BY r.name LIMIT 1")
    before = await scalar("SELECT pan FROM restaurants WHERE id = :r", r=uuid.UUID(rid))
    real = payouts._rule

    async def rule_for(db, scope, slot):  # type: ignore[no-untyped-def]
        return rule if slot == "business:payout_tds" else await real(db, scope, slot)

    monkeypatch.setattr(payouts, "_rule", rule_for)
    await sql("UPDATE restaurants SET pan = :p WHERE id = :r", p=pan, r=uuid.UUID(rid))
    try:
        async with AsyncSessionLocal() as db:
            _, tds = await payouts.kitchen_tax_rates(db, "IN-TG-HYD", rid)
        assert tds == expected
        from datetime import UTC, datetime

        order = S.OrderForPayout(order_id=str(uuid.uuid4()), delivered_at=datetime.now(UTC), restaurant_id=rid, rider_id=None,
                                 lines=[{"code": "food", "amount": "1000.00"}], split={"restaurant": "1000.00"},
                                 distance=Decimal("2"), rider_rule=None, started_at=None, card_fee=Decimal("0"))
        _, summary, _ = S.restaurant_statement([order], Decimal("18"), tds)
        assert Decimal(summary["tds_percent"]) == expected, summary
        assert Decimal(summary["tds"]) == (Decimal("1000") * expected / 100).quantize(Decimal("0.01")), summary  # on the statement
    finally:
        await sql("UPDATE restaurants SET pan = :p WHERE id = :r", p=before, r=uuid.UUID(rid))
