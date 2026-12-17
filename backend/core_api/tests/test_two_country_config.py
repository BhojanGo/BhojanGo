"""Spec 03: a deployment serves one country (section 1), with that country's providers (section 7), and asks its
peers for totals with a signature only they share (section 6)."""
import time

import pytest

from core_api.tests.test_production_guard import LIVE, core, make
from shared import peer_auth
from shared.config import ProductionConfigError


# ── section 1: DEPLOYMENT_COUNTRY ────────────────────────────────────────────

@pytest.mark.parametrize("names", [{"APP_ENV": "qa"}, {"APP_ENV": "staging"}, {"APP_ENV": "production", **LIVE},
                                   {"APP_ENV": "development", "RAILWAY_ENVIRONMENT_NAME": "qa"}])
def test_qa_staging_and_production_refuse_to_start_without_a_country(monkeypatch, names) -> None:  # type: ignore[no-untyped-def]
    s = make(monkeypatch, **names)
    with pytest.raises(ProductionConfigError, match="DEPLOYMENT_COUNTRY is not set"):
        s.check_deployment()


@pytest.mark.parametrize("app_env", ["local", "test", "development", "e2e"])
def test_local_stacks_and_tests_may_serve_every_country(monkeypatch, app_env) -> None:  # type: ignore[no-untyped-def]
    s = make(monkeypatch, APP_ENV=app_env)
    assert s.deployment_country is None and s.deployment_problems() == []
    s.check_deployment()


@pytest.mark.parametrize("country", ["US", "IN", "in"])
def test_qa_with_its_country_starts(monkeypatch, country) -> None:  # type: ignore[no-untyped-def]
    s = make(monkeypatch, APP_ENV="qa", DEPLOYMENT_COUNTRY=country)
    assert s.deployment_country == country.upper()
    s.check_deployment()


@pytest.mark.parametrize(("env", "says"), [
    ({"DEPLOYMENT_COUNTRY": "GB"}, "not a country in config/markets.json"),
    ({"DEPLOYMENT_COUNTRY": "US", "PEER_COUNTRIES": '["US"]'}, "own country"),
    ({"DEPLOYMENT_COUNTRY": "US", "PEER_COUNTRIES": '["GB"]'}, "PEER_COUNTRIES has countries"),
])
def test_bad_country_settings_refuse_to_start(monkeypatch, env, says) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ProductionConfigError, match=says):
        make(monkeypatch, APP_ENV="qa", **env).check_deployment()


# ── section 7: each country's providers ──────────────────────────────────────

def test_us_production_with_twilio_verify_starts(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    assert core(monkeypatch, DEPLOYMENT_COUNTRY="US").core_api_production_problems() == []


IN_OK = {"DEPLOYMENT_COUNTRY": "IN", "OTP_PROVIDER": "local", "SMS_PROVIDER": "live", "MSG91_AUTH_KEY": "k"}


def test_india_production_with_our_codes_by_msg91_starts(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    assert core(monkeypatch, **IN_OK).core_api_production_problems() == []


@pytest.mark.parametrize(("env", "says"), [
    ({**IN_OK, "OTP_PROVIDER": "twilio_verify"}, "OTP_PROVIDER='twilio_verify' in India"),
    ({**IN_OK, "SMS_PROVIDER": "twilio"}, "SMS_PROVIDER='twilio' in India"),
    ({"DEPLOYMENT_COUNTRY": "US", "MSG91_AUTH_KEY": "k"}, "MSG91 is India's"),
    ({"DEPLOYMENT_COUNTRY": "US", "MSG91_TEMPLATE_IDS": '{"otp": "1"}'}, "MSG91 is India's"),
    ({"DEPLOYMENT_COUNTRY": "US", "EMAIL_PROVIDER": "ses", "SES_REGION": "ap-south-1"}, "from us-west-2"),
    ({"DEPLOYMENT_COUNTRY": "US", "EMAIL_PROVIDER": "ses", "SES_REGION": ""}, "from us-west-2"),
    ({**IN_OK, "EMAIL_PROVIDER": "ses", "SES_REGION": "us-west-2"}, "from ap-south-1"),
])
def test_production_refuses_another_countrys_providers(monkeypatch, env, says) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ProductionConfigError, match=says):
        core(monkeypatch, **env).check_core_api_production()


@pytest.mark.parametrize(("country", "region"), [("US", "us-west-2"), ("IN", "ap-south-1")])
def test_ses_in_the_countrys_own_region_starts(monkeypatch, country, region) -> None:  # type: ignore[no-untyped-def]
    env = IN_OK if country == "IN" else {"DEPLOYMENT_COUNTRY": "US"}
    assert core(monkeypatch, **env, EMAIL_PROVIDER="ses", SES_REGION=region).core_api_production_problems() == []


def test_provider_checks_are_production_only(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    s = make(monkeypatch, APP_ENV="qa", DEPLOYMENT_COUNTRY="IN", OTP_PROVIDER="twilio_verify", SES_REGION="us-west-2")
    assert s.country_provider_problems() == []


def test_peer_secret_must_be_its_own_long_key(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ProductionConfigError, match="PEER_TOTALS_SECRET"):
        core(monkeypatch, DEPLOYMENT_COUNTRY="US", PEER_TOTALS_SECRET="short").check_core_api_production()
    same = "x" * 40
    with pytest.raises(ProductionConfigError, match="PEER_TOTALS_SECRET"):
        core(monkeypatch, DEPLOYMENT_COUNTRY="US", PEER_TOTALS_SECRET=same,
             INTERNAL_SERVICE_SECRET=same).check_core_api_production()
    core(monkeypatch, DEPLOYMENT_COUNTRY="US", PEER_TOTALS_SECRET="p" * 40).check_core_api_production()


# ── section 6: the peers' signature ──────────────────────────────────────────

SECRET = "t" * 40  # a test key
PATH = "/internal/v1/totals"
QUERY = [("from", "2026-11-01"), ("to", "2026-11-07")]


@pytest.fixture
def secret(monkeypatch):  # type: ignore[no-untyped-def]
    from shared.config import get_settings

    monkeypatch.setattr(get_settings(), "PEER_TOTALS_SECRET", SECRET)
    return SECRET


def test_a_signed_request_verifies_whatever_the_query_order(secret) -> None:  # type: ignore[no-untyped-def]
    h = peer_auth.sign("GET", PATH, QUERY)
    peer_auth.verify("GET", PATH, list(reversed(QUERY)), h[peer_auth.TIMESTAMP_HEADER], h[peer_auth.SIGNATURE_HEADER])


@pytest.mark.parametrize(("method", "path", "query", "says"), [
    ("GET", PATH, [("from", "2026-01-01"), ("to", "2026-11-07")], "bad signature"),  # replayed with another period
    ("GET", PATH, [*QUERY, ("extra", "1")], "bad signature"),
    ("POST", PATH, QUERY, "bad signature"),
    ("GET", "/internal/v1/other", QUERY, "bad signature"),
])
def test_anything_changed_breaks_the_signature(secret, method, path, query, says) -> None:  # type: ignore[no-untyped-def]
    h = peer_auth.sign("GET", PATH, QUERY)
    with pytest.raises(peer_auth.PeerAuthError, match=says):
        peer_auth.verify(method, path, query, h[peer_auth.TIMESTAMP_HEADER], h[peer_auth.SIGNATURE_HEADER])


@pytest.mark.parametrize("skew", [-301, 301])
def test_a_timestamp_more_than_300_seconds_off_is_refused(secret, skew) -> None:  # type: ignore[no-untyped-def]
    h = peer_auth.sign("GET", PATH, QUERY, ts=int(time.time()) + skew)
    with pytest.raises(peer_auth.PeerAuthError, match="stale"):
        peer_auth.verify("GET", PATH, QUERY, h[peer_auth.TIMESTAMP_HEADER], h[peer_auth.SIGNATURE_HEADER])


def test_another_key_or_no_signature_is_refused(secret) -> None:  # type: ignore[no-untyped-def]
    h = peer_auth.sign("GET", PATH, QUERY, secret="someone-elses-key-0123456789abcdef")
    with pytest.raises(peer_auth.PeerAuthError, match="bad signature"):
        peer_auth.verify("GET", PATH, QUERY, h[peer_auth.TIMESTAMP_HEADER], h[peer_auth.SIGNATURE_HEADER])
    with pytest.raises(peer_auth.PeerAuthError, match="missing"):
        peer_auth.verify("GET", PATH, QUERY, None, None)


def test_no_secret_means_no_peers(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from shared.config import get_settings

    monkeypatch.setattr(get_settings(), "PEER_TOTALS_SECRET", "")
    with pytest.raises(peer_auth.PeerAuthError):
        peer_auth.verify("GET", PATH, QUERY, str(int(time.time())), "0" * 64)
    with pytest.raises(peer_auth.PeerAuthError):
        peer_auth.sign("GET", PATH, QUERY)
