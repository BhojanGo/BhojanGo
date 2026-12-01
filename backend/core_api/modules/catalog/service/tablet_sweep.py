"""R49 (the R48 rehearsal's B9): stuck kitchen tablets (shared/kitchen_live.py).

A tablet whose socket answers pings but whose order fetches fail sees no orders. After STUCK_SECONDS
without a good fetch the kitchen is paused for customers ("Restaurant temporarily unavailable": catalog
availability). This sweep, every SWEEP_SECONDS in core_api, notices stuck tablets even when no customer
is looking, and keeps one Operations alert (admin Operations, the city's ops) per kitchen that is stuck
while it would otherwise be open. The alert resolves when the tablet resumes (RESUME_FETCHES good fetches)
or when the kitchen closes for another reason."""
from __future__ import annotations

import uuid

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)

SWEEP_SECONDS = 15
FINGERPRINT = "tablet-stuck:"
NAME = "Tablet not fetching orders"


async def sweep(db: AsyncSession, r=None) -> dict[str, int]:  # type: ignore[no-untyped-def]
    from core_api.modules.catalog.models.restaurant import Restaurant
    from core_api.modules.catalog.service.menu import availability
    from core_api.modules.support.models import OpsAlert
    from core_api.modules.support.service.alerts import raise_alert, resolve_alert
    from shared import kitchen_live as K

    stuck_open: set[str] = set()
    for rid in await K.tablets(r):
        t = await K.status(rid, r)  # marks the kitchen stuck when it's due
        if not t.stuck:
            continue
        try:
            rest = await db.get(Restaurant, uuid.UUID(rid))
        except ValueError:
            continue
        if rest is None:
            continue
        a = await availability(db, rest.id)
        if a.reason_code != "tablet_not_fetching":
            continue  # closed, paused or not live anyway: nothing more to tell ops
        stuck_open.add(rid)
        since = await K.stuck_since(rid, r)
        when = f" since {since.strftime('%H:%M')} UTC" if since else ""
        await raise_alert(
            db, f"{FINGERPRINT}{rid}", NAME,
            f"{rest.name}: its tablet is connected but can't fetch orders{when}. New orders are paused "
            f"(\"Restaurant temporarily unavailable\") until it fetches again; call the restaurant to restart the app.",
            city=a.city_code)
    firing = (await db.execute(select(OpsAlert.fingerprint).where(
        OpsAlert.fingerprint.like(f"{FINGERPRINT}%"), OpsAlert.status == "firing"))).scalars().all()
    resolved = 0
    for fp in firing:
        if fp[len(FINGERPRINT):] not in stuck_open:
            await resolve_alert(db, fp)
            resolved += 1
    if stuck_open or resolved:
        logger.info("tablet_sweep", stuck=len(stuck_open), resolved=resolved)
    return {"stuck": len(stuck_open), "resolved": resolved}
