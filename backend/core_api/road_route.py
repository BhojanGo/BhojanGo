"""R68: the apps' map route from this environment's own road server.

The rider's offer map and the customer's tracking map draw the route along the roads (packages/mobile-core
src/roads.ts). They used OSRM's free public demo, which throttles many devices on one address (the screen
pipeline's emulators got straight lines in Boise). Now they ask the API they already talk to: this answers the
same OSRM request from the environment's own OSRM (QA: Boise and Hyderabad; production: its own country's
roads), so a customer's address never leaves our servers. Only a two-point driving route with the GeoJSON
line is passed on; with no OSRM (ROUTING_PROVIDER=straight_line) or when it can't answer, 503 and the app
keeps its straight line.
"""
from __future__ import annotations

import re

import httpx
import structlog
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from slowapi import Limiter

from shared.client_ip import client_ip
from shared.config import get_settings

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["Routing"])
limiter = Limiter(key_func=client_ip)

_NUM = r"-?\d{1,3}(?:\.\d{1,7})?"
_COORDS = re.compile(rf"^({_NUM}),({_NUM});({_NUM}),({_NUM})$")
TIMEOUT_S = 3.0


def parse_coords(coords: str) -> tuple[float, float, float, float] | None:
    """lng,lat;lng,lat as OSRM writes them, each inside the world; None for anything else."""
    m = _COORDS.match(coords)
    if not m:
        return None
    lng1, lat1, lng2, lat2 = (float(x) for x in m.groups())
    if not all(-180 <= g <= 180 for g in (lng1, lng2)) or not all(-90 <= t <= 90 for t in (lat1, lat2)):
        return None
    return lng1, lat1, lng2, lat2


def slim(body: dict) -> dict:
    """Only what the apps read: the first route's line, duration and distance."""
    r = (body.get("routes") or [{}])[0]
    return {"code": body.get("code"), "routes": [{"geometry": r.get("geometry"), "duration": r.get("duration"),
                                                  "distance": r.get("distance")}]}


@router.get("/route/v1/driving/{coords}", include_in_schema=False)
@limiter.limit("120/minute")
async def road_route(request: Request, coords: str) -> JSONResponse:
    pts = parse_coords(coords)
    if pts is None:
        raise HTTPException(status_code=400, detail="Two points, as lng,lat;lng,lat.")
    s = get_settings().providers
    if s.ROUTING_PROVIDER != "osrm":
        raise HTTPException(status_code=503, detail="No road server here.")
    lng1, lat1, lng2, lat2 = pts
    url = f"{s.OSRM_URL.rstrip('/')}/route/v1/driving/{lng1},{lat1};{lng2},{lat2}"
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            r = await client.get(url, params={"overview": "full", "geometries": "geojson"})
        body = r.json()
    except Exception as e:  # noqa: BLE001 - the app keeps its straight line
        logger.warning("road_route_failed", reason=type(e).__name__)
        raise HTTPException(status_code=503, detail="The road server didn't answer.") from None
    if body.get("code") != "Ok" or not body.get("routes"):
        raise HTTPException(status_code=404, detail="No road route between these points.")
    return JSONResponse(slim(body), headers={"Cache-Control": "public, max-age=300"})
