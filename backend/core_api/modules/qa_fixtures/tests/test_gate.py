"""R60: the QA fixture endpoint exists only in test environments and only answers the right key (no database)."""
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from core_api.modules.qa_fixtures import main as qa
from core_api.modules.qa_fixtures import service
from types import SimpleNamespace

from shared.config import get_settings

KEY = "k" * 40


def _app(env: str) -> FastAPI:
    app = FastAPI()
    app.state.module_lifespans = []
    settings = get_settings()
    old = settings.APP_ENV
    settings.APP_ENV = env
    try:
        qa.register(app)
    finally:
        settings.APP_ENV = old
    return app


@pytest.fixture
def key(monkeypatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "QA_FIXTURE_KEY", KEY)
    return KEY


@pytest.mark.parametrize("env", ["production", "prod", "PRODUCTION", "staging", "preview", ""])
async def test_not_mounted_outside_test_environments(env: str, key: str) -> None:
    app = _app(env)
    assert not [r for r in app.routes if getattr(r, "path", "").startswith("/qa")]
    assert app.state.module_lifespans == []
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        for method, path in (("GET", "/qa/fixtures"), ("POST", "/qa/fixtures/customer-signed-in"),
                             ("DELETE", "/qa/fixtures/" + "a" * 32)):
            r = await c.request(method, path, headers={"X-QA-Fixture-Key": key}, json={"market": "us"})
            assert r.status_code == 404, (env, method, path)


@pytest.mark.parametrize("env", ["qa", "local", "test", "development", "dev"])
async def test_mounted_in_test_environments(env: str, key: str) -> None:
    app = _app(env)
    assert len(app.state.module_lifespans) == 1  # the expiry loop
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/qa/fixtures")).status_code == 401  # there, and closed without the key


def test_enabled_is_an_allowlist() -> None:
    for env, want in (("qa", True), ("QA ", True), ("local", True), ("production", False), ("prod", False),
                      ("staging", False), ("qa-prod", False), ("", False)):
        assert qa.enabled(SimpleNamespace(APP_ENV=env)) is want, env  # type: ignore[arg-type]


@pytest.mark.parametrize("given", [None, "", "wrong", KEY + "x", KEY[:-1], KEY.upper()])
async def test_wrong_or_missing_key_is_401(given: str | None, key: str) -> None:
    app = _app("qa")
    headers = {} if given is None else {"X-QA-Fixture-Key": given}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/qa/fixtures", headers=headers)).status_code == 401
        assert (await c.post("/qa/fixtures/customer-signed-in", headers=headers, json={"market": "us"})).status_code == 401
        assert (await c.delete("/qa/fixtures/" + "a" * 32, headers=headers)).status_code == 401


async def test_no_key_configured_refuses_everyone(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "QA_FIXTURE_KEY", "")
    app = _app("qa")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/qa/fixtures", headers={"X-QA-Fixture-Key": ""})).status_code == 401
        assert (await c.get("/qa/fixtures")).status_code == 401


async def test_right_key_lists_the_contract_fixtures(key: str) -> None:
    app = _app("qa")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/qa/fixtures", headers={"X-QA-Fixture-Key": key})
    assert r.status_code == 200
    names = {f["name"] for f in r.json()["fixtures"]}
    contract = {"cart-with-items", "checkout", "order-placed", "order-accepted", "order-preparing", "order-ready",
                "order-picked-up", "order-delivered", "order-cancelled", "payment-failed", "restaurant-closed",
                "empty-orders", "rider-online-with-offer", "rider-on-delivery", "partner-apply", "partner-applying", "partner-new-order",
                "partner-board", "partner-menu", "customer-signed-in", "rider-signed-in", "partner-signed-in",
                *(f"rider-onboarding-step-{n}" for n in range(1, 6))}
    assert names == contract


def test_fixture_screens_exist_in_screens_json() -> None:
    """The link's default screen is an entry of tools/mobile/screens.json for that app (the pipeline's inventory)."""
    import json
    from pathlib import Path

    path = next(p / "tools" / "mobile" / "screens.json" for p in Path(__file__).resolve().parents
                if (p / "tools" / "mobile" / "screens.json").is_file())
    apps = json.loads(path.read_text(encoding="utf-8"))["apps"]
    for name, f in service.FIXTURES.items():
        ids = {s["id"]: s for s in apps[f.app]["screens"]}
        assert f.screen in ids, (name, f.screen)


async def test_unknown_fixture_and_bad_body(key: str) -> None:
    app = _app("qa")
    h = {"X-QA-Fixture-Key": key}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.post("/qa/fixtures/no-such", headers=h, json={"market": "us"})).status_code == 404
        assert (await c.post("/qa/fixtures/customer-signed-in", headers=h, json={"market": "uk"})).status_code == 422
