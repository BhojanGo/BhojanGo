"""Spec 03 section 1: realtime refuses to start in QA, staging and production without DEPLOYMENT_COUNTRY."""
import pytest

from shared.config import ProductionConfigError, get_settings


@pytest.mark.parametrize("app_env", ["qa", "staging", "production"])
async def test_realtime_refuses_to_start_without_a_country(monkeypatch, app_env) -> None:  # type: ignore[no-untyped-def]
    from app.main import app, lifespan

    s = get_settings()
    monkeypatch.setattr(s, "APP_ENV", app_env)
    monkeypatch.setattr(s, "DEPLOYMENT_COUNTRY", "")
    with pytest.raises(ProductionConfigError, match="DEPLOYMENT_COUNTRY"):
        async with lifespan(app):
            pass


async def test_realtime_refuses_a_country_markets_json_does_not_know(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.main import app, lifespan

    s = get_settings()
    monkeypatch.setattr(s, "APP_ENV", "qa")
    monkeypatch.setattr(s, "DEPLOYMENT_COUNTRY", "GB")
    with pytest.raises(ProductionConfigError, match="not a country"):
        async with lifespan(app):
            pass
