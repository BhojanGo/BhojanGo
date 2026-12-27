"""core_api — deployable 1. One FastAPI app for identity, catalog, orders and
payments (previously user-svc, restaurant-svc, order-svc and payment-svc).

Every module keeps the URL prefixes it had as a separate service. Each module's
old main.py is now a ``register(app)`` function that adds its routers and any
module-specific middleware, error style or startup/shutdown hook.

Run: ``uvicorn core_api.main:app --port 8001`` from backend/.
"""
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from core_api import errors, health, road_route
from core_api.modules.catalog.main import register as register_catalog
from core_api.modules.content.main import register as register_content
from core_api.modules.finance.main import register as register_finance
from core_api.modules.identity.main import register as register_identity
from core_api.modules.legal.main import register as register_legal
from core_api.modules.markets.main import register as register_markets
from core_api.modules.pricing.main import register as register_pricing
from core_api.modules.rules.main import register as register_rules
from core_api.modules.orders.main import register as register_orders
from core_api.modules.payments.main import register as register_payments
from core_api.modules.support.main import register as register_support
from core_api.modules.incidents.main import register as register_incidents
from core_api.modules.qa_fixtures.main import register as register_qa_fixtures
from shared.config import get_settings
from shared.db import engine
from shared.logging import configure_logging
from shared.middleware.correlation import CorrelationMiddleware
from shared.middleware.logging import RequestLoggingMiddleware
from shared.redis import close_redis, get_redis

configure_logging()
logger = structlog.get_logger(__name__)
# R22: cheaper route lookups (FastAPI's included routers, the Prometheus labels).
from core_api import routing_speed  # noqa: E402

routing_speed.install()
settings = get_settings()

MODULES = [
    register_identity,
    register_markets,
    register_rules,
    register_pricing,
    register_finance,
    register_catalog,
    register_orders,
    register_payments,
    register_support,
    register_incidents,
    register_legal,
    register_content,
    register_qa_fixtures,  # R60: test environments only (it mounts nothing in production)
]


async def _check_one_country() -> None:
    """Spec 03 section 1: with DEPLOYMENT_COUNTRY set, a non-draft country other than ours in the countries
    table means another country's data is here: refuse to start."""
    from core_api.modules.markets.service.countries import foreign_open_countries
    from shared.config import ProductionConfigError
    from shared.db import AsyncSessionLocal

    if settings.deployment_country is None:
        return
    async with AsyncSessionLocal() as db:
        foreign = await foreign_open_countries(db)
    if foreign:
        raise ProductionConfigError(
            f"refusing to start: DEPLOYMENT_COUNTRY={settings.deployment_country} but the countries table has "
            f"{', '.join(foreign)} open (not draft): this deployment serves one country")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("core_api_starting", env=settings.APP_ENV, version=settings.VERSION)
    # Production: public https addresses, the two-step key, a way to send sign-in codes (R19).
    settings.check_core_api_production()
    # Spec 03: QA, staging and production serve one country, and the database holds no other open one.
    settings.check_deployment()
    await _check_one_country()
    # Warm up Redis connection
    await get_redis()
    # R32: is road routing (OSRM) answering? Logged; if not, prices use straight-line x ROAD_FACTOR.
    import asyncio

    from shared.providers.routing import check_routing

    try:
        await asyncio.wait_for(asyncio.to_thread(check_routing), timeout=10)
    except Exception as e:  # noqa: BLE001 - never block start-up on routing
        logger.warning("routing_health", status="unknown", error=type(e).__name__)
    async with AsyncExitStack() as stack:
        for module_lifespan in app.state.module_lifespans:
            await stack.enter_async_context(module_lifespan(app))
        logger.info("core_api_ready")
        yield
    await close_redis()
    await engine.dispose()
    logger.info("core_api_stopped")


app = FastAPI(
    title="BhojanGo — Core API",
    description="Identity, catalog, orders and payments for BhojanGo",
    version=settings.VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)
# Modules append async context managers (app) -> lifespan for startup/shutdown work.
app.state.module_lifespans = []

for register in MODULES:
    register(app)

# ── Shared middleware (last added runs first) ─────────────────────────────────
# R22 (S8): the website's and the console's sessions in httpOnly cookies, not in the page.
from shared.session import SessionCookieMiddleware  # noqa: E402

app.add_middleware(SessionCookieMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Security pass: nosniff, CORP, no framing, no referrer on every API response.
from shared.middleware.security import SecurityHeadersMiddleware  # noqa: E402

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestLoggingMiddleware)
# Outermost, so X-Request-ID echoes the caller's id (or a new one) on every route.
app.add_middleware(CorrelationMiddleware)

# ── Prometheus metrics ────────────────────────────────────────────────────────
Instrumentator(
    should_group_status_codes=True,
    excluded_handlers=["/health", "/metrics"],
).instrument(app).expose(app)

# P23: traces (OpenTelemetry → collector → Tempo) and the Sentry adapter (off).
from shared import observability  # noqa: E402

from shared.db import engine as _engine  # noqa: E402

observability.setup(app, "core-api", sqlalchemy_engine=_engine)

errors.install(app)
app.include_router(health.router)
app.include_router(road_route.router)  # R68: the apps' map route from our own OSRM
