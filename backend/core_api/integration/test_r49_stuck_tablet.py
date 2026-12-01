"""R49 (the R48 rehearsal's B9) on Postgres and Redis: a kitchen whose tablet answers pings but has made no
good orders fetch for 60 s, while it's live and open, is paused for customers ("Restaurant temporarily
unavailable"), city ops get an Operations alert, and 2 good fetches bring it back (the alert resolves)."""
import os
import time

import pytest
from httpx import AsyncClient

from core_api.integration.test_kitchen_tablet import client  # noqa: F401 - the tablet is required here
from core_api.integration.test_orders_flow import login
from core_api.integration.test_partner import spice

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


async def alert(rid: str) -> str | None:
    from sqlalchemy import text

    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return (await db.execute(text("SELECT status || ' ' || coalesce(city, '') FROM ops_alerts WHERE fingerprint = :f"),
                                 {"f": f"tablet-stuck:{rid}"})).scalar()


async def sweep() -> dict:  # type: ignore[type-arg]
    from core_api.modules.catalog.service import tablet_sweep
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        out = await tablet_sweep.sweep(db)
        await db.commit()
    return out


async def test_a_stuck_tablet_pauses_the_kitchen_within_90_s_alerts_ops_and_2_fetches_resume_it(client: AsyncClient) -> None:  # noqa: F811
    from shared import kitchen_live as K
    from shared.redis import get_redis

    partner = await login(client, "partner.hyd@example.com")
    rid, _item = await spice(client)
    r = await get_redis()
    await r.delete(K.tablet_key(rid), K.sim_key(rid), K.gap_key(rid), K.fetch_key(rid), K.stuck_key(rid))

    # A healthy tablet: the board fetch is a heartbeat and a good fetch.
    assert (await client.get(f"/api/v1/orders/restaurant/{rid}", headers=partner, params={"limit": 5})).status_code == 200
    a = (await client.get(f"/api/v1/restaurants/{rid}/availability")).json()
    assert a["open_now"] is True and a["temporarily_unavailable"] is False, a

    # Stuck: its last good fetch 75 s ago, its socket answering every 25 s since (the R48 rehearsal's tablet).
    now = time.time()
    await r.delete(K.tablet_key(rid), K.fetch_key(rid))
    for ago in (75, 50, 25, 0):
        await K.beat(rid, "socket", r, now - ago)
    await K.fetched(rid, r, now - 75)
    a = (await client.get(f"/api/v1/restaurants/{rid}/availability")).json()
    assert a["open_now"] is False and a["reason_code"] == "tablet_not_fetching", a
    assert a["reason"] == "Restaurant temporarily unavailable" and a["temporarily_unavailable"] and a["not_taking_orders"], a
    assert (await sweep())["stuck"] >= 1
    assert await alert(rid) == "firing IN-TG-HYD", "city ops see it on Operations"

    # The tablet fetches again: once isn't enough, twice resumes it and the sweep resolves the alert.
    assert (await client.get(f"/api/v1/orders/restaurant/{rid}", headers=partner, params={"limit": 5})).status_code == 200
    assert (await client.get(f"/api/v1/restaurants/{rid}/availability")).json()["reason_code"] == "tablet_not_fetching"
    assert (await client.get(f"/api/v1/orders/restaurant/{rid}", headers=partner, params={"limit": 5})).status_code == 200
    a = (await client.get(f"/api/v1/restaurants/{rid}/availability")).json()
    assert a["open_now"] is True and a["temporarily_unavailable"] is False, a
    await sweep()
    assert (await alert(rid) or "").startswith("resolved")
