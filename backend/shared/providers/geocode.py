"""R49 (the R48 rehearsal's S2): street search for the address box, with no paid API.

``nominatim``: any Nominatim-compatible search (GET {url}/search?format=jsonv2&addressdetails=1). By default
OpenStreetMap's free one, used within its policy: one request a second at most across every core_api (a Redis
lock; a search that can't get it returns no streets and the areas still answer), every answer cached a day, an
application User-Agent, and "© OpenStreetMap contributors" shown with the results. A self-hosted Nominatim (or
Photon's Nominatim-compatible endpoint) is only NOMINATIM_URL.
``fake``: a few fixed streets in Boise and Hyderabad (make dev, CI).
``off``: no street search (the areas and cities only).

Results are filtered to points inside an open delivery zone by the caller (markets /areas)."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass

import structlog

from shared.config import get_settings

logger = structlog.get_logger(__name__)

USER_AGENT = "BhojanGo-address-search/1.0 (+https://bhojango.com)"
CACHE_SECONDS = 86400
LOCK_MS = 1000  # Nominatim's policy: at most one request a second


@dataclass(frozen=True)
class StreetHit:
    street: str  # "800 West Main Street" / "Road Number 36"
    postal_code: str | None
    place: str  # the town or neighbourhood the search engine names ("Boise", "Jubilee Hills")
    lat: float
    lng: float


def looks_like_street(q: str) -> bool:
    """Only a query that could be a street goes to the geocoder: a house number, or two words or more."""
    q = q.strip()
    return len(q) >= 4 and (any(c.isdigit() for c in q) or len(q.split()) >= 2)


class FakeGeocoder:
    name = "fake"
    STREETS = [
        StreetHit("West Main Street", "83702", "Boise", 43.6155, -116.2035),
        StreetHit("West Jefferson Street", "83702", "Boise", 43.6180, -116.2040),
        StreetHit("Road Number 36", "500033", "Jubilee Hills", 17.4310, 78.4072),
        StreetHit("Road Number 12", "500034", "Banjara Hills", 17.4140, 78.4370),
    ]

    ABBREV = {"w": "west", "e": "east", "st": "street", "rd": "road", "no": "number", "no.": "number"}

    async def search(self, q: str, countries: list[str]) -> list[StreetHit]:
        tokens = q.lower().replace(",", " ").split()
        number = next((t for t in tokens if t.isdigit()), None)
        words = [self.ABBREV.get(t, t) for t in tokens if not t.isdigit()]
        out = []
        for h in self.STREETS:
            hay = f"{h.street} {h.place}".lower()
            if not words or not all(w in hay for w in words):
                continue
            if number and any(c.isdigit() for c in h.street) and number not in h.street.split():
                continue  # "Road No. 36" isn't Road Number 12
            # "800 W Main St": the house number the visitor typed; "Road No. 36": the number is the road's own
            street = f"{number} {h.street}" if number and h.street[0].isalpha() and number not in h.street else h.street
            out.append(StreetHit(street, h.postal_code, h.place, h.lat, h.lng))
        return out


class NominatimGeocoder:
    name = "nominatim"

    def __init__(self, url: str, timeout: float) -> None:
        self.url, self.timeout = url.rstrip("/"), timeout

    async def search(self, q: str, countries: list[str]) -> list[StreetHit]:
        from shared.redis import get_redis

        r = await get_redis()
        key = "geocode:" + hashlib.sha256(f"{q.strip().lower()}|{','.join(sorted(countries))}".encode()).hexdigest()[:32]
        cached = await r.get(key)
        if cached is not None:
            return [StreetHit(**h) for h in json.loads(cached)]
        if not await r.set("geocode:lock", "1", nx=True, px=LOCK_MS):
            return []  # another search in this second: the areas answer alone
        import httpx

        try:
            async with httpx.AsyncClient(timeout=self.timeout, headers={"User-Agent": USER_AGENT}) as client:
                resp = await client.get(f"{self.url}/search", params={
                    "q": q, "format": "jsonv2", "addressdetails": 1, "limit": 8,
                    "countrycodes": ",".join(c.lower() for c in countries)})
            resp.raise_for_status()
            rows = resp.json()
        except Exception as e:  # noqa: BLE001 - street search is a nicety; the areas still answer
            logger.warning("geocode_failed", error=str(e))
            return []
        hits = []
        for row in rows if isinstance(rows, list) else []:
            a = row.get("address") or {}
            road = a.get("road") or a.get("pedestrian") or a.get("residential")
            if not road:
                continue
            street = f"{a['house_number']} {road}" if a.get("house_number") else road
            place = a.get("suburb") or a.get("neighbourhood") or a.get("city") or a.get("town") or a.get("village") or ""
            try:
                hits.append(StreetHit(street, a.get("postcode"), place, float(row["lat"]), float(row["lon"])))
            except (KeyError, ValueError, TypeError):
                continue
        await r.set(key, json.dumps([asdict(h) for h in hits]), ex=CACHE_SECONDS)
        return hits


class NoGeocoder:
    name = "off"

    async def search(self, q: str, countries: list[str]) -> list[StreetHit]:
        return []


def get_geocoder() -> FakeGeocoder | NominatimGeocoder | NoGeocoder:
    s = get_settings()
    p = s.providers
    kind = (p.GEOCODER_PROVIDER or "auto").strip().lower()
    if kind == "auto":
        kind = "fake" if s.APP_ENV.strip().lower() in {"development", "dev", "local", "test"} else "nominatim"
    if kind == "fake":
        return FakeGeocoder()
    if kind == "nominatim":
        return NominatimGeocoder(p.NOMINATIM_URL, p.GEOCODER_TIMEOUT_SECONDS)
    return NoGeocoder()
