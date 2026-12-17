import asyncio
import time
from contextlib import asynccontextmanager
from typing import AsyncGenerator

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.v1 import notifications
from shared import bus
from shared.config import get_settings
from shared.db import engine
from app.demo_sim import review as review_sim
from app.demo_sim import runner as demo_rider
from app.services import batching, retention
from app.services.outbox_relay import run_relay, stop_relay
from app.services.sqs_consumer import poll_sqs, stop_polling

logger = structlog.get_logger(__name__)
settings = get_settings()
_start_time = time.time()

_sqs_task: asyncio.Task | None = None

# What the worker needs in production, by the provider each channel uses. R19: email through
# Amazon SES; sign-in codes go through Twilio Verify in core_api (not the worker); order updates
# by push (Expo tokens: no Firebase or APNs keys on the worker), so SMS can be "off". A channel's
# keys are required only when its provider is chosen.
_REQUIRED_PROD_SETTINGS: dict[str, list[str]] = {
    "email:ses": ["SES_REGION", "SES_ACCESS_KEY_ID", "SES_SECRET_ACCESS_KEY", "EMAIL_FROM"],
    "email:sendgrid": ["SENDGRID_API_KEY"],
    "sms:live": ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER"],
    # Spec 03: the India deployment texts (its sign-in codes too) through MSG91 only.
    "sms:live:IN": ["MSG91_AUTH_KEY"],
}
_PROD_PROVIDERS = {"EMAIL_PROVIDER": ("ses", "sendgrid"), "PUSH_PROVIDER": ("live",), "SMS_PROVIDER": ("live", "off")}


def production_missing(s=settings) -> list[str]:  # type: ignore[no-untyped-def]
    """What's missing for production (empty when nothing is, or outside production)."""
    if not s.production_named:
        return []
    p = s.providers
    missing = [f"{name} (one of: {', '.join(ok)})" for name, ok in _PROD_PROVIDERS.items() if getattr(p, name) not in ok]
    sms = f"sms:{p.SMS_PROVIDER}:IN" if s.deployment_country == "IN" else f"sms:{p.SMS_PROVIDER}"
    for key in (f"email:{p.EMAIL_PROVIDER}", sms):
        missing += [n for n in _REQUIRED_PROD_SETTINGS.get(key, []) if not getattr(s.worker, n, "") and not getattr(p, n, "")]
    if not bus.configured():
        missing.append("SQS_QUEUE_URL_NOTIFICATION or EVENT_BUS=redis")
    # Spec 03 section 7: the deployment's own country's providers (no Twilio in India, no MSG91 in the US, SES in
    # the country's region).
    return missing + s.country_provider_problems()


def _validate_production_config() -> None:
    missing = production_missing()
    if missing:
        raise RuntimeError(
            "notification-svc is misconfigured for production; missing required settings: " + ", ".join(missing)
        )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    global _sqs_task
    logger.info("notification_svc_starting")
    # Spec 03: QA, staging and production serve one country (DEPLOYMENT_COUNTRY).
    settings.check_deployment()
    # Fail fast rather than silently mocking notification delivery in production.
    _validate_production_config()
    # Start SQS consumer and the outbox relay (P11) in the background
    _sqs_task = asyncio.create_task(poll_sqs())
    relay_task = None if settings.APP_ENV == "test" else asyncio.create_task(run_relay())
    # Task 43: the batch engine (shadow everywhere; live where a city turns it on)
    batch_task = None if settings.APP_ENV == "test" else asyncio.create_task(batching.run())
    # R8 F10: delete what the Privacy notices say we delete, when they say
    retention_task = None if settings.APP_ENV == "test" else asyncio.create_task(retention.run())
    # The demo rider (make dev and QA only: DEMO_RIDER_SIM=1; it checks and refuses production itself)
    demo_on, demo_status = demo_rider.settings_enabled()
    demo_task = asyncio.create_task(demo_rider.run()) if demo_on else None
    if not demo_on:
        logger.info("demo_rider_sim", status=demo_status)
    # R20: the review simulator (REVIEW_SIM=1, production too): app store review orders only
    review_on, review_status = review_sim.settings_enabled()
    review_task = asyncio.create_task(review_sim.run()) if review_on else None
    if not review_on:
        logger.info("review_sim", status=review_status)
    logger.info("notification_svc_ready")
    yield
    stop_polling()
    stop_relay()
    batching.stop()
    retention.stop()
    demo_rider.stop()
    review_sim.stop()
    for task in (_sqs_task, relay_task, batch_task, retention_task, demo_task, review_task):
        if task:
            task.cancel()
    await engine.dispose()
    logger.info("notification_svc_stopped")


app = FastAPI(
    title="BhojanGo — Notification Service",
    description="Push, SMS, and email notifications with SQS event consumer",
    version=settings.VERSION,
    lifespan=lifespan,
)

# Security pass: nosniff, CORP, no framing, no referrer on every API response.
from shared.middleware.security import SecurityHeadersMiddleware  # noqa: E402

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
Instrumentator(excluded_handlers=["/health", "/metrics"]).instrument(app).expose(app)

# P23: traces (OpenTelemetry → collector → Tempo) and the Sentry adapter (off).
from shared import observability  # noqa: E402

from shared.db import engine as _engine  # noqa: E402

observability.setup(app, "worker", sqlalchemy_engine=_engine)
app.include_router(notifications.router, prefix="/api/v1")


@app.get("/health", tags=["Health"])
async def health_check() -> dict:
    checks: dict[str, str] = {}
    try:
        async with engine.connect() as conn:
            await conn.execute(__import__("sqlalchemy").text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"
    checks["events_configured"] = "ok" if bus.configured() else "not_configured"
    return {
        "status": "healthy" if checks["database"] == "ok" else "degraded",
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
        async with engine.connect() as conn:
            await conn.execute(__import__("sqlalchemy").text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as e:
        checks["database"] = f"error: {e}"

    checks["events_configured"] = "ok" if bus.configured() else "not_configured"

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
