"""R68: the apps' map route comes from our own OSRM, passed on only as a two-point driving route."""
import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from core_api import road_route

BOISE = "-116.20000,43.61000;-116.25000,43.60000"


def test_parse_coords_takes_two_points_only() -> None:
    assert road_route.parse_coords(BOISE) == (-116.2, 43.61, -116.25, 43.6)
    for bad in ("", "1,2", "1,2;3,4;5,6", "200,1;1,1", "1,95;1,1", "1,2;3,4?x", "a,b;c,d", "../table/v1"):
        assert road_route.parse_coords(bad) is None, bad


async def _get(path: str):  # type: ignore[no-untyped-def]
    from core_api.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        return await c.get(path)


async def test_no_road_server_is_503(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(road_route.get_settings().providers, "ROUTING_PROVIDER", "straight_line")
    r = await _get(f"/route/v1/driving/{BOISE}")
    assert r.status_code == 503


async def test_bad_points_are_400() -> None:
    assert (await _get("/route/v1/driving/1,2;3,400")).status_code == 400


async def test_passes_on_only_the_line(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(road_route.get_settings().providers, "ROUTING_PROVIDER", "osrm")
    seen: dict = {}

    def answer(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        line = {"type": "LineString", "coordinates": [[-116.2, 43.61], [-116.22, 43.605], [-116.25, 43.6]]}
        return httpx.Response(200, json={"code": "Ok", "waypoints": [{"name": "Main St"}],
                                         "routes": [{"geometry": line, "duration": 420.0, "distance": 5100.0,
                                                     "legs": [{"steps": []}]}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(road_route.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(answer), **kw))
    r = await _get(f"/route/v1/driving/{BOISE}?overview=false&steps=true")
    assert r.status_code == 200
    body = r.json()
    assert body["routes"][0]["duration"] == 420.0 and len(body["routes"][0]["geometry"]["coordinates"]) == 3
    assert "waypoints" not in body and "legs" not in body["routes"][0]
    assert "overview=full" in seen["url"] and "geometries=geojson" in seen["url"] and "steps" not in seen["url"]
