"""Orders module wiring.

Besides the routes, core_api runs the order timeout sweeper (P11): every few
seconds it cancels unpaid orders past their payment deadline and paid orders
the restaurant didn't accept in time (refunded). Rows are claimed with
SKIP LOCKED, so running it in every core_api replica is safe.
"""
import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI

from core_api.modules.orders.api.v1 import internal, messages, ops, orders

logger = structlog.get_logger(__name__)
SWEEP_SECONDS = 10
REFUND_SWEEP_SECONDS = 60


async def _sweep_forever() -> None:
    from core_api.modules.orders.service.order import OrderService
    from shared.db import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await OrderService(db).sweep()
                await db.commit()
        except Exception as e:  # noqa: BLE001 - keep sweeping
            logger.warning("order_sweep_failed", error=str(e))
        await asyncio.sleep(SWEEP_SECONDS)


async def _refunds_forever() -> None:
    """R72: the refunds safety net (payments/service/order_payments.py): paid orders cancelled with their
    money still held are refunded (with an ops alert); refunds still pending are checked at the provider."""
    from core_api.modules.payments.service import order_payments
    from shared.db import AsyncSessionLocal

    runs = 0
    while True:
        try:
            async with AsyncSessionLocal() as db:
                await order_payments.sweep_held_refunds(db)
                await db.commit()
            if runs % 5 == 0:  # every 5 minutes
                async with AsyncSessionLocal() as db:
                    await order_payments.check_pending_refunds(db)
                    await db.commit()
        except Exception as e:  # noqa: BLE001 - keep sweeping
            logger.warning("refund_sweep_failed", error=str(e))
        runs += 1
        await asyncio.sleep(REFUND_SWEEP_SECONDS)


async def _tablets_forever() -> None:
    """R49: stuck kitchen tablets (catalog/service/tablet_sweep.py): ops alerts while they're stuck."""
    from core_api.modules.catalog.service import tablet_sweep
    from shared.db import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await tablet_sweep.sweep(db)
                await db.commit()
        except Exception as e:  # noqa: BLE001 - keep sweeping
            logger.warning("tablet_sweep_failed", error=str(e))
        await asyncio.sleep(tablet_sweep.SWEEP_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    from shared.config import get_settings

    from core_api.modules.orders.service import kpi

    tasks = [] if get_settings().APP_ENV == "test" else [
        asyncio.create_task(_sweep_forever()),
        asyncio.create_task(_tablets_forever()),
        asyncio.create_task(_refunds_forever()),
        asyncio.create_task(kpi.refresh_forever()),  # P23: pilot KPIs on /metrics
    ]
    yield
    for task in tasks:
        task.cancel()


def register(app: FastAPI) -> None:
    app.state.module_lifespans.append(lifespan)
    app.include_router(orders.router, prefix="/api/v1")
    app.include_router(messages.router, prefix="/api/v1")
    app.include_router(internal.router, prefix="/api/v1")
    app.include_router(internal.review_router, prefix="/api/v1")
    app.include_router(internal.dispatch_router, prefix="/api/v1")
    app.include_router(ops.router, prefix="/api/v1")
