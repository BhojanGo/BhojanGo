"""Spec 03 section 3: config/markets.json, where each country lives. The apps read it at build time, the website and
admin at start-up, core-api for the ``site`` of a wrong_country answer and for its peers."""
import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from shared import markets

ROOT = Path(__file__).resolve().parents[5]
CONFIG = ROOT / "config" / "markets.json"
DOMAIN = {"US": "bhojango.com", "IN": "in.bhojango.com"}
ADDRESSES = ("web", "admin", "api", "realtime")
LOCAL_PORTS = {"web": 3000, "admin": 3001, "api": 8001, "realtime": 8004}  # infra/docker/compose.yaml


def data() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def test_config_markets_json_is_the_only_copy_and_the_images_take_it_as_a_build_context() -> None:
    """The backend images are built from backend/, so config/ comes in as the named context "config"."""
    assert not (ROOT / "backend" / "shared" / "markets.json").exists(), "no second copy next to shared/markets.py"
    assert markets._file() == CONFIG
    for svc in ("core_api", "realtime", "worker"):
        dockerfile = (ROOT / "backend" / svc / "Dockerfile").read_text(encoding="utf-8")
        assert "COPY --from=config markets.json config/markets.json" in dockerfile, svc


def test_every_environment_has_both_countries_and_every_field() -> None:
    d = data()
    assert set(d) == {"qa", "production", "local"}
    for env, entries in d.items():
        assert set(entries) == {"US", "IN"}, env
        for code, entry in entries.items():
            assert set(entry) == set(markets.ENTRY_FIELDS), (env, code)
            assert entry["currency"] == {"US": "USD", "IN": "INR"}[code]
            assert entry["phone_code"] == {"US": "+1", "IN": "+91"}[code]


@pytest.mark.parametrize("env", ["qa", "production"])
def test_hosted_addresses_are_https_on_the_countrys_own_domain(env: str) -> None:
    for code, entry in data()[env].items():
        for key in ADDRESSES:
            url = urlsplit(entry[key])
            assert url.scheme == "https", (env, code, key)
            host = url.hostname or ""
            assert host == DOMAIN[code] or host.endswith("." + DOMAIN[code]), (env, code, key, host)
            assert not url.path.strip("/") and url.port is None, (env, code, key)


@pytest.mark.parametrize("env", ["qa", "production"])
def test_us_and_india_hosts_never_repeat(env: str) -> None:
    hosts = [urlsplit(e[k]).hostname for e in data()[env].values() for k in ADDRESSES]
    assert len(hosts) == len(set(hosts)), hosts


def test_production_hosts() -> None:
    d = data()["production"]
    for code, domain in (("US", "bhojango.com"), ("IN", "in.bhojango.com")):
        assert [d[code][k] for k in ADDRESSES] == [f"https://{domain}"] + [f"https://{p}.{domain}" for p in ("admin", "api", "rt")]


def test_local_is_the_compose_ports_for_both() -> None:
    for entry in data()["local"].values():
        for key, port in LOCAL_PORTS.items():
            assert entry[key] == f"http://localhost:{port}"


@pytest.mark.parametrize(("app_env", "production_named", "env"), [
    ("production", True, "production"), ("qa", False, "qa"), ("QA", False, "qa"), ("test", False, "local"),
    ("development", False, "local"), ("local", False, "local"), ("staging", False, "local")])
def test_environment_for_app_env(app_env: str, production_named: bool, env: str) -> None:
    assert markets.environment(app_env, production_named) == env


@pytest.mark.parametrize(("phone", "country"), [
    ("+12085550101", "US"), ("+919000010101", "IN"), ("+919876543210", "IN"),
    ("+14165550123", None),  # Canada shares +1 but isn't the US
    ("+447700900123", None), ("not a number", None), (None, None)])
def test_country_of_phone(phone: str | None, country: str | None) -> None:
    assert markets.country_of_phone(phone, "local") == country
