"""R49: street search (shared/providers/geocode.py): what goes to the geocoder, the Nominatim answer read into
streets with postcodes, one request a second at most, and a day's cache."""
import fakeredis
import pytest

from shared.providers import geocode as G


def test_only_street_like_queries_go_to_the_geocoder() -> None:
    assert G.looks_like_street("800 W Main St") and G.looks_like_street("Road No 36") and G.looks_like_street("main street")
    assert not G.looks_like_street("Downtown") and not G.looks_like_street("Bo") and not G.looks_like_street("Madhapur")


@pytest.fixture
def r(monkeypatch):  # type: ignore[no-untyped-def]
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    async def get() -> fakeredis.aioredis.FakeRedis:
        return client

    import shared.redis

    monkeypatch.setattr(shared.redis, "get_redis", get)
    return client


class Stub:
    calls: list[dict] = []

    def __init__(self, *a, **kw) -> None:  # type: ignore[no-untyped-def]
        self.headers = kw.get("headers") or {}

    async def __aenter__(self):  # type: ignore[no-untyped-def]
        return self

    async def __aexit__(self, *a) -> None:  # type: ignore[no-untyped-def]
        return None

    async def get(self, url, params=None):  # type: ignore[no-untyped-def]
        Stub.calls.append({"url": url, "params": params, "ua": self.headers.get("User-Agent")})
        import httpx

        return httpx.Response(200, request=httpx.Request("GET", url), json=[
            {"lat": "43.6155", "lon": "-116.2035", "address": {"house_number": "800", "road": "West Main Street", "city": "Boise", "postcode": "83702"}},
            {"lat": "43.6", "lon": "-116.2", "address": {"city": "Boise"}},  # no road: not a street
        ])


async def test_nominatim_answers_become_streets_once_a_second_and_cached(r, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import httpx

    Stub.calls = []
    monkeypatch.setattr(httpx, "AsyncClient", Stub)
    g = G.NominatimGeocoder("https://nominatim.example", 3)
    hits = await g.search("800 W Main St", ["US"])
    assert [(h.street, h.postal_code, h.place) for h in hits] == [("800 West Main Street", "83702", "Boise")]
    call = Stub.calls[0]
    assert call["url"] == "https://nominatim.example/search" and call["params"]["countrycodes"] == "us"
    assert call["params"]["format"] == "jsonv2" and "BhojanGo" in call["ua"]
    assert await g.search("800 W Main St", ["US"]) == hits and len(Stub.calls) == 1, "the same search: from the cache"
    assert await g.search("900 W Main St", ["US"]) == [] and len(Stub.calls) == 1, "a second search in the same second waits its turn"
    await r.delete("geocode:lock")
    assert await g.search("900 W Main St", ["US"]) and len(Stub.calls) == 2
