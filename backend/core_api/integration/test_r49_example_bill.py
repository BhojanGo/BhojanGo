"""R49 (the R48 rehearsal's S3): the "real bill" on Add your restaurant and the city pages is priced now with
today's live rules (a recent order's cart, or a typical one), never an old order's bill. Checked: the example is
exactly what the engine prices today for the same food, distance and tip, US and India."""
import os
from datetime import UTC, datetime, time
from decimal import Decimal

import pytest
from httpx import AsyncClient

from core_api.integration.test_orders_flow import client  # noqa: F401

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


@pytest.mark.parametrize("city", ["US-ID-BOI", "IN-TG-HYD"])
async def test_the_example_bill_is_today_s_engine_price(client: AsyncClient, city: str) -> None:  # noqa: F811
    from core_api.modules.pricing.schemas import SimCart, SimulateRequest
    from core_api.modules.pricing.service.quotes import QuoteService, city_chain
    from shared.db import AsyncSessionLocal
    from shared.redis import get_redis

    await (await get_redis()).delete(f"pricing:example:v4:{city}:")
    b = (await client.get("/api/v1/pricing/example", params={"city": city})).json()
    assert b["source"] in ("order", "typical"), b
    a = b["assumptions"]
    async with AsyncSessionLocal() as db:
        _, _, _, tz = await city_chain(db, city)
        local = datetime.combine(datetime.now(UTC).astimezone(tz).date(), time(20, 0))
        out = await QuoteService(db).simulate(SimulateRequest(
            city=city, cart=SimCart(food_subtotal=Decimal(a["food"])), distance=Decimal(a["distance"]), local_time=local,
            tip=Decimal(a["tip"]), restaurant_tier="B"))
    today = {ln.code: f"{ln.amount:.2f}" for ln in out.live.lines}
    shown = {ln["code"]: f"{Decimal(str(ln['amount'])):.2f}" for ln in b["lines"]}
    assert shown == today, (shown, today)
    assert f"{Decimal(b['total']):.2f}" == f"{out.live.total:.2f}"
