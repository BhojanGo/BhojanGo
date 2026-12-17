"""Spec 03 section 6: totals across the deployments (one per country), and nothing else.

GET /internal/v1/totals?from=&to=
    This deployment's own country's totals (finance.service.totals.CountryTotals: numbers only). Signed by the
    asking deployment with PEER_TOTALS_SECRET (shared/peer_auth.py); without a valid signature, or on a
    deployment with no DEPLOYMENT_COUNTRY or no PEER_TOTALS_SECRET, the answer is 404, as if it weren't there.

GET /api/v1/admin/all-countries/totals?from=&to=
    Admin's "All countries" view (finance.all_countries: finance and super admins). One row per country: its own
    totals, then each of PEER_COUNTRIES' (their `api` in config/markets.json), asked with a 5 s limit. A peer that
    doesn't answer properly is "unavailable" with no numbers, never zeros. Every row keeps its own currency:
    nothing is added up across countries or converted.
"""
import asyncio
from datetime import UTC, date, datetime
from typing import Annotated, Literal

import httpx
import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.modules.finance.service.totals import CountryTotals, PeriodError, check_period, country_totals
from core_api.modules.identity.api.dependencies import AdminContext, require_permission
from shared import markets, peer_auth
from shared.config import get_settings
from shared.db import get_db

logger = structlog.get_logger(__name__)

internal_router = APIRouter(prefix="/internal/v1", tags=["Internal"])
admin_router = APIRouter(prefix="/admin/all-countries", tags=["Finance"])

DB = Annotated[AsyncSession, Depends(get_db, scope="function")]
TOTALS_PATH = "/internal/v1/totals"
From = Annotated[date, Query(alias="from", description="First day, on the deployment's own clock")]
To = Annotated[date, Query(alias="to", description="Last day (included)")]


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail="Not Found")


def _period(first: date, last: date) -> None:
    try:
        check_period(first, last)
    except PeriodError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"code": "PERIOD", "message": str(e)})


@internal_router.get("/totals", response_model=CountryTotals, include_in_schema=False)
async def peer_totals(request: Request, db: DB, first: From, last: To) -> CountryTotals:
    own = get_settings().deployment_country
    try:
        peer_auth.verify(request.method, request.url.path, request.query_params.multi_items(),
                         request.headers.get(peer_auth.TIMESTAMP_HEADER), request.headers.get(peer_auth.SIGNATURE_HEADER))
    except peer_auth.PeerAuthError as e:
        logger.info("peer_totals_refused", reason=str(e))
        raise _not_found()
    if own is None:
        raise _not_found()
    _period(first, last)
    return await country_totals(db, own, first, last)


class CountryRow(BaseModel):
    country: str
    name: str
    currency: str
    source: Literal["own", "peer"]
    status: Literal["ok", "unavailable"]
    fetched_at: datetime
    totals: CountryTotals | None = None  # None when unavailable: never shown as zeros


class AllCountriesTotals(BaseModel):
    from_date: date
    to_date: date
    countries: list[CountryRow]


async def _ask_peer(code: str, entry: dict, first: date, last: date) -> CountryRow:
    s = get_settings()
    params = [("from", first.isoformat()), ("to", last.isoformat())]
    row = {"country": code, "name": entry["name"], "currency": entry["currency"], "source": "peer"}
    try:
        headers = peer_auth.sign("GET", TOTALS_PATH, params)
        async with httpx.AsyncClient(timeout=s.PEER_TIMEOUT_SECONDS) as client:
            r = await client.get(entry["api"].rstrip("/") + TOTALS_PATH, params=params, headers=headers)
        r.raise_for_status()
        totals = CountryTotals.model_validate(r.json())  # closed: a peer sending anything else is refused
    except Exception as e:  # noqa: BLE001 - down, slow, refused or malformed: unavailable, never zero
        logger.warning("peer_totals_unavailable", country=code, error=type(e).__name__)
        return CountryRow(**row, status="unavailable", fetched_at=datetime.now(UTC))
    return CountryRow(**row, status="ok", fetched_at=datetime.now(UTC), totals=totals)


async def _own_rows(db: AsyncSession, first: date, last: date) -> list[CountryRow]:
    """The deployment's own country; on a local stack (no DEPLOYMENT_COUNTRY) every open country in the table."""
    from core_api.modules.markets.models import Country

    own = get_settings().deployment_country
    q = select(Country).order_by(Country.code)
    q = q.where(Country.code == own) if own else q.where(Country.status != "draft")
    rows = []
    for c in (await db.execute(q)).scalars():
        totals = await country_totals(db, c.code, first, last)
        rows.append(CountryRow(country=c.code, name=c.name, currency=c.currency, source="own", status="ok",
                               fetched_at=datetime.now(UTC), totals=totals))
    return rows


@admin_router.get("/totals", response_model=AllCountriesTotals)
async def all_countries_totals(
    admin: Annotated[AdminContext, Depends(require_permission("finance.all_countries"))],
    db: DB, first: From, last: To,
) -> AllCountriesTotals:
    _period(first, last)
    s = get_settings()
    rows = await _own_rows(db, first, last)
    have = {r.country for r in rows}
    env = markets.environment(s.APP_ENV, s.production_named)
    peers = [c.strip().upper() for c in s.PEER_COUNTRIES if c.strip() and c.strip().upper() not in have]
    asks = [_ask_peer(c, entry, first, last) for c in peers if (entry := markets.site(c, env))]
    rows += await asyncio.gather(*asks)
    return AllCountriesTotals(from_date=first, to_date=last, countries=rows)
