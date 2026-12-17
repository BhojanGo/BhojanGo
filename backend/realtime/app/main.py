import time
from contextlib import asynccontextmanager
from typing import AsyncGenerator

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.v1 import batches, delivery, earnings, riders, websocket
from app.services import order_events
from shared.config import get_settings
from app.core.redis import close_redis, get_redis

logger = structlog.get_logger(__name__)
settings = get_settings()
_start_time = time.time()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("delivery_svc_starting")
    # Spec 03: QA, staging and production serve one country (DEPLOYMENT_COUNTRY).
    settings.check_deployment()
    await get_redis()
    tasks = [] if settings.APP_ENV == "test" else order_events.start()  # dispatch (P14)
    logger.info("delivery_svc_ready")
    yield
    order_events.stop()
    for t in tasks:
        t.cancel()
    await close_redis()
    logger.info("delivery_svc_stopped")


app = FastAPI(
    title="BhojanGo — Delivery Service",
    description="Real-time GPS tracking, WebSockets, and ETA calculation",
    version=settings.VERSION,
    lifespan=lifespan,
)

# Security pass: nosniff, CORP, no framing, no referrer on every API response.
from shared.middleware.security import SecurityHeadersMiddleware  # noqa: E402

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

Instrumentator(excluded_handlers=["/health", "/metrics"]).instrument(app).expose(app)

# P23: traces (OpenTelemetry → collector → Tempo) and the Sentry adapter (off).
from shared import observability  # noqa: E402

observability.setup(app, "realtime")
app.include_router(delivery.router, prefix="/api/v1")
app.include_router(earnings.router, prefix="/api/v1")
app.include_router(riders.router)  # /api/v1/riders, /api/v1/offers and /ws/rider
app.include_router(batches.router)  # /internal/dispatch/batches (the batch engine, signed)
app.include_router(websocket.router)  # WebSocket has no /api/v1 prefix


@app.get("/health", tags=["Health"])
async def health_check() -> dict:
    checks: dict[str, str] = {}
    try:
        redis = await get_redis()
        await redis.ping()
        checks["redis"] = "ok"
    except Exception:
        checks["redis"] = "error"

    return {
        "status": "healthy" if all(v == "ok" for v in checks.values()) else "degraded",
        "service": settings.SERVICE_NAME,
        "environment": settings.environment_name,  # tools/target_guard.py
        "test_database": settings.test_database,  # tools/target_guard.py: test runs write only to a test database
        "version": settings.VERSION,
        "uptime_seconds": round(time.time() - _start_time, 1),
        "checks": checks,
        "timestamp": __import__("datetime").datetime.utcnow().isoformat() + "Z",
    }


@app.get("/health/live", tags=["Health"])
async def liveness() -> dict:
    """Liveness probe — is the process alive?"""
    return {"status": "alive"}


@app.get("/health/ready", tags=["Health"])
async def readiness() -> JSONResponse:
    """Readiness probe — are all dependencies reachable?"""
    checks: dict[str, str] = {}

    try:
        redis = await get_redis()
        await redis.ping()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error: {e}"

    all_ok = all(v == "ok" for v in checks.values())
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={
            "status": "healthy" if all_ok else "unhealthy",
            "service": settings.SERVICE_NAME,
            "version": settings.VERSION,
            "checks": checks,
        },
    )
