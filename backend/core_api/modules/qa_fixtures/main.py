"""R60: QA screen fixtures (docs/qa-screen-links.md). Test-only.

``POST /qa/fixtures/{name}`` makes exactly the data one app screen needs (fresh test accounts in the fixed-code
phone ranges, orders at a seeded demo kitchen) and returns a session and the app's test link;
``DELETE /qa/fixtures/{id}`` removes it; anything a fixture made is removed after two hours anyway.

The router is mounted only where APP_ENV is in ALLOWED_ENVS. Production (and staging, and any name this list doesn't
know) never has the routes: they answer 404 with or without a key. Every call needs ``X-QA-Fixture-Key`` equal to
settings.QA_FIXTURE_KEY (constant-time compare); an empty setting refuses everyone.
"""
import asyncio
import contextlib
import hmac
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from shared.config import PRODUCTION_NAMES, Settings, get_settings
from shared.db import AsyncSessionLocal, get_db

logger = structlog.get_logger(__name__)

# An allowlist: a new environment name gets no fixtures until someone adds it here on purpose.
ALLOWED_ENVS = frozenset({"qa", "local", "test", "development", "dev"})
CLEANUP_EVERY_SECONDS = 600


def enabled(settings: Settings) -> bool:
    env = settings.APP_ENV.strip().lower()
    return env in ALLOWED_ENVS and env not in PRODUCTION_NAMES


def require_key(x_qa_fixture_key: Annotated[str | None, Header()] = None) -> None:
    expected = get_settings().QA_FIXTURE_KEY
    given = x_qa_fixture_key or ""
    # compare_digest on bytes of any length; an empty expected key never matches (no key configured = closed).
    ok = hmac.compare_digest(given.encode(), expected.encode()) and bool(expected)
    if not ok:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail={"code": "QA_FIXTURE_KEY", "message": "Missing or wrong key"})
    # Belt and braces: a mounted router in an environment that isn't allowed refuses anyway.
    if not enabled(get_settings()):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Not Found")


router = APIRouter(prefix="/qa/fixtures", tags=["qa-fixtures (test only)"], dependencies=[Depends(require_key)],
                   include_in_schema=False)
DB = Annotated[AsyncSession, Depends(get_db, scope="function")]


class FixtureIn(BaseModel):
    market: Literal["us", "in"]


@router.get("")
async def list_fixtures() -> dict:
    from core_api.modules.qa_fixtures import service

    return {"fixtures": [{"name": n, "app": f.app, "screen": f.screen} for n, f in service.FIXTURES.items()]}


@router.post("/{name}", status_code=status.HTTP_201_CREATED)
async def create_fixture(name: str, data: FixtureIn, db: DB) -> dict:
    from core_api.modules.qa_fixtures import service

    if name not in service.FIXTURES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"code": "NO_FIXTURE", "message": f"No fixture {name!r}"})
    await service.cleanup_expired(db)
    try:
        out = await service.create(db, name, data.market)
    except service.FixtureError as e:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"code": "FIXTURE", "message": str(e)})
    await db.commit()
    return out


@router.delete("/{fixture_id}")
async def delete_fixture(fixture_id: str, db: DB) -> dict:
    from core_api.modules.qa_fixtures import service

    removed = await service.delete(db, fixture_id)
    if removed is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"code": "NO_FIXTURE", "message": "No such fixture"})
    await db.commit()
    return {"fixture_id": fixture_id, "removed": removed}


async def _cleanup_loop() -> None:
    from core_api.modules.qa_fixtures import service

    while True:
        await asyncio.sleep(CLEANUP_EVERY_SECONDS)
        try:
            async with AsyncSessionLocal() as db:
                await service.cleanup_expired(db)
                await db.commit()
        except Exception as e:  # noqa: BLE001 - try again next time
            logger.warning("qa_fixture_cleanup_failed", error=type(e).__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    task = asyncio.create_task(_cleanup_loop())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def register(app: FastAPI) -> None:
    if not enabled(get_settings()):
        return  # production, staging, anything unknown: no routes at all
    app.include_router(router)
    app.state.module_lifespans.append(_lifespan)
    logger.info("qa_fixtures_mounted", env=get_settings().APP_ENV)
