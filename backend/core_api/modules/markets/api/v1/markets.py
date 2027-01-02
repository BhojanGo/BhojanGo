"""Markets API: admins set up countries, states, cities and zones; apps ask
whether an address is served (``/markets/locate``).

Permissions (shared/authz.py), always at the scope of the record:
  read           markets.view
  add a country  markets.edit everywhere ("*": super admin)
  add a state    markets.edit on the country
  add a city     markets.edit on the state
  change a city or its zones   markets.edit on the city
  pause/resume a zone          zones.pause on the city (city ops too)
"""
import uuid
from typing import Annotated

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.modules.identity.api.dependencies import AdminContext, require_permission
from core_api.modules.markets.schemas import (
    CityCreate,
    CityDetail,
    CityOut,
    CityUpdate,
    CountryCreate,
    CountryOut,
    CountrySummary,
    CountryUpdate,
    Demand,
    LocateResult,
    RegionCreate,
    RegionOut,
    RegionUpdate,
    ZoneCreate,
    ZoneOut,
    ZonePause,
    ZoneUpdate,
)
from core_api.modules.markets.service.countries import ensure_own_country
from core_api.modules.markets.service.markets import Conflict, MarketService, NotFound
from core_api.modules.markets.service.rules import MarketRuleError
from shared import authz
from shared.auth import optional_viewer
from shared.db import get_db

router = APIRouter(prefix="/markets", tags=["Markets"])

DB = Annotated[AsyncSession, Depends(get_db, scope="function")]
Viewer = Annotated[AdminContext, Depends(require_permission("markets.view"))]
Editor = Annotated[AdminContext, Depends(require_permission("markets.edit"))]
Pauser = Annotated[AdminContext, Depends(require_permission("zones.pause"))]
# Whoever is looking at a public route, if signed in (R19: review accounts see their review-only city).
Looker = Annotated[uuid.UUID | None, Depends(optional_viewer)]


async def _run(coro):  # type: ignore[no-untyped-def]
    """Map service errors to HTTP responses."""
    try:
        return await coro
    except NotFound as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": str(e)})
    except Conflict as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"code": "ALREADY_EXISTS", "message": str(e)})
    except MarketRuleError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"code": "MARKET_RULE", "message": str(e)})


# ── Public ────────────────────────────────────────────────────────────────────

@router.get("/locate", response_model=LocateResult)
async def locate(db: DB, viewer: Looker, lat: float = Query(ge=-90, le=90), lng: float = Query(ge=-180, le=180)) -> LocateResult:
    """Is this point served? Returns the zone, city and country, or why not
    (the app's "not in your area" screen). A review-only city (R19) is served only
    for its review accounts; for anyone else it isn't there."""
    from core_api.modules.markets.service import review

    hidden = await review.hidden_for(db, viewer)
    return await MarketService(db).locate(lat, lng, hide=hidden.codes)


# ── Overview ──────────────────────────────────────────────────────────────────

class PublicCity(BaseModel):
    code: str
    name: str
    slug: str
    region: str
    country: str
    currency: str
    lat: float
    lng: float
    restaurants: int
    # R49: minutes without a location before a delivery partner here is set offline (city, else country, else 5)
    rider_offline_after_minutes: int = 5


@router.get("/cities", response_model=list[PublicCity])
async def public_cities(db: DB) -> list[PublicCity]:
    """Cities where BhojanGo delivers (live or beta), for the web's city pages (P20). Public."""
    from sqlalchemy import func, select

    from core_api.modules.catalog.models.restaurant import Restaurant
    from core_api.modules.markets.models import City, Country, Region

    rows = (await db.execute(
        select(City, Region, Country).join(Region, Region.id == City.region_id).join(Country, Country.id == City.country_id)
        .where(City.status.in_(("live", "beta"))).order_by(Country.code, City.name))).all()
    counts = dict((await db.execute(select(Restaurant.city, func.count(Restaurant.id)).where(
        Restaurant.status == "active", Restaurant.is_active.is_(True), Restaurant.deleted_at.is_(None),
        Restaurant.is_test.is_(False)).group_by(Restaurant.city))).all())  # R87: test restaurants aren't counted
    from core_api.modules.markets.service.review import is_review_only

    from core_api.modules.markets.service.rules import RIDER_OFFLINE_AFTER, RIDER_OFFLINE_DEFAULT

    def silent(*levels: dict | None) -> int:
        for s in levels:
            v = (s or {}).get(RIDER_OFFLINE_AFTER)
            if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 60:
                return v
        return RIDER_OFFLINE_DEFAULT

    return [PublicCity(code=c.code, name=c.name, slug=c.name.lower().replace(" ", "-"), region=r.name, country=k.code,
                       currency=k.currency, lat=c.center_lat, lng=c.center_lng, restaurants=counts.get(c.name, 0),
                       rider_offline_after_minutes=silent(c.settings, r.settings, k.settings))
            for c, r, k in rows if not is_review_only(c.settings)]  # R19: never the store reviewers' city


@router.get("/waitlist/demand", response_model=Demand)
async def waitlist_demand(admin: Viewer, db: DB) -> Demand:
    """"Notify me" sign-ups per city (coming-soon cities and unserved addresses), and
    the cities visitors typed that Markets doesn't have yet."""
    return await MarketService(db).demand(authz.scopes_with(admin.assignments, "markets.view"))


@router.get("", response_model=list[CountrySummary])
async def overview(admin: Viewer, db: DB) -> list[CountrySummary]:
    """All countries -> states -> cities you can see, with launch checklists."""
    return await MarketService(db).overview(authz.scopes_with(admin.assignments, "markets.view"))


# ── Countries ─────────────────────────────────────────────────────────────────

@router.post("/countries", response_model=CountryOut, status_code=status.HTTP_201_CREATED)
async def create_country(data: CountryCreate, admin: Editor, db: DB) -> CountryOut:
    admin.require("markets.edit", authz.GLOBAL)
    ensure_own_country(data.code)  # spec 03: another country -> 409 wrong_country (each lives in its own deployment)
    return await _run(MarketService(db).create_country(data))


@router.patch("/countries/{code}", response_model=CountryOut)
async def update_country(code: str, data: CountryUpdate, admin: Editor, db: DB) -> CountryOut:
    admin.require("markets.edit", code)
    ensure_own_country(code)  # spec 03: publishing (or editing) another country -> 409 wrong_country
    return await _run(MarketService(db).update_country(code, data))


# ── States ────────────────────────────────────────────────────────────────────

@router.post("/countries/{code}/regions", response_model=RegionOut, status_code=status.HTTP_201_CREATED)
async def create_region(code: str, data: RegionCreate, admin: Editor, db: DB) -> RegionOut:
    admin.require("markets.edit", code)
    ensure_own_country(code)
    return await _run(MarketService(db).create_region(code, data))


@router.patch("/regions/{code}", response_model=RegionOut)
async def update_region(code: str, data: RegionUpdate, admin: Editor, db: DB) -> RegionOut:
    admin.require("markets.edit", code)
    ensure_own_country(code)
    return await _run(MarketService(db).update_region(code, data))


# ── Cities ────────────────────────────────────────────────────────────────────

@router.post("/regions/{code}/cities", response_model=CityOut, status_code=status.HTTP_201_CREATED)
async def create_city(code: str, data: CityCreate, admin: Editor, db: DB) -> CityOut:
    admin.require("markets.edit", code)
    ensure_own_country(code)  # the state's code: IN-TG
    ensure_own_country(data.code)
    return await _run(MarketService(db).create_city(code, data))


@router.get("/cities/{code}", response_model=CityDetail)
async def city_detail(code: str, admin: Viewer, db: DB) -> CityDetail:
    admin.require("markets.view", code)
    return await _run(MarketService(db).city_detail(code))


@router.patch("/cities/{code}", response_model=CityOut)
async def update_city(code: str, data: CityUpdate, admin: Editor, db: DB) -> CityOut:
    admin.require("markets.edit", code)
    ensure_own_country(code)
    return await _run(MarketService(db).update_city(code, data))


# ── Zones ─────────────────────────────────────────────────────────────────────

@router.post("/cities/{code}/zones", response_model=ZoneOut, status_code=status.HTTP_201_CREATED)
async def create_zone(code: str, data: ZoneCreate, admin: Editor, db: DB) -> ZoneOut:
    admin.require("markets.edit", code)
    ensure_own_country(code)  # the city's code
    return await _run(MarketService(db).create_zone(code, data))


async def _zone_scope(db: AsyncSession, zone_id: uuid.UUID) -> str:
    return await _run(MarketService(db).zone_city_code(zone_id))


@router.patch("/zones/{zone_id}", response_model=ZoneOut)
async def update_zone(zone_id: uuid.UUID, data: ZoneUpdate, admin: Editor, db: DB) -> ZoneOut:
    city = await _zone_scope(db, zone_id)
    admin.require("markets.edit", city)
    ensure_own_country(city)
    return await _run(MarketService(db).update_zone(zone_id, data))


@router.post("/zones/{zone_id}/pause", response_model=ZoneOut)
async def pause_zone(zone_id: uuid.UUID, data: ZonePause, admin: Pauser, db: DB) -> ZoneOut:
    """Close a zone for a while (rain, event, too few riders), with a reason."""
    admin.require("zones.pause", await _zone_scope(db, zone_id))
    return await _run(MarketService(db).pause_zone(zone_id, data))


@router.post("/zones/{zone_id}/resume", response_model=ZoneOut)
async def resume_zone(zone_id: uuid.UUID, admin: Pauser, db: DB) -> ZoneOut:
    admin.require("zones.pause", await _zone_scope(db, zone_id))
    return await _run(MarketService(db).resume_zone(zone_id))
