"""Where each country lives (docs/specs/03-two-country.md, section 3).

``config/markets.json`` (repo root) is the one file the apps, the website, admin and core-api read, and there is no
other copy. The backend images are built from backend/, so they get it as a named build context
(``--build-context config=../config``; the Dockerfiles ``COPY --from=config`` it to /srv/config/markets.json, where
the search below finds it).

    environment ("qa", "production", "local") -> country ("US", "IN") -> {name, phone_code, currency,
                                                                        web, admin, api, realtime}

core-api uses it for the ``site`` in a ``wrong_country`` answer (section 2) and for the peers whose totals the
admin "All countries" view asks for (section 6).
"""
import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY_FIELDS = ("name", "phone_code", "currency", "web", "admin", "api", "realtime")


def _file() -> Path:
    """config/markets.json: the repo's on a checkout, /srv/config/markets.json in an image."""
    for parent in HERE.parents:
        candidate = parent / "config" / "markets.json"
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("config/markets.json not found above shared/ (images: build with --build-context config=../config)")


@lru_cache
def load() -> dict[str, dict[str, dict[str, str]]]:
    return json.loads(_file().read_text(encoding="utf-8"))


def environment(app_env: str, production_named: bool = False) -> str:
    """The markets.json environment for an APP_ENV: production names -> "production", "qa" -> "qa",
    everything else (local, test, development, e2e) -> "local"."""
    if production_named:
        return "production"
    env = (app_env or "").strip().lower()
    return env if env in load() and env != "production" else "local"


def entries(env: str) -> dict[str, dict[str, str]]:
    return load().get(env, {})


def countries() -> frozenset[str]:
    """Every country any environment knows (the values DEPLOYMENT_COUNTRY may take)."""
    return frozenset(code for env in load().values() for code in env)


def site(code: str, env: str) -> dict[str, str] | None:
    """That country's entry for this environment, or None when the file has none."""
    entry = entries(env).get(code.upper())
    return dict(entry) if entry else None


def country_of_phone(phone: str | None, env: str) -> str | None:
    """The markets.json country a phone number (E.164) belongs to, by libphonenumber's region: +1 208... is
    US, +91 98... is IN, a Canadian +1 number is neither (None: no deployment of ours is its country)."""
    import phonenumbers

    try:
        region = phonenumbers.region_code_for_number(phonenumbers.parse(phone or "", None))
    except phonenumbers.NumberParseException:
        return None
    return region if region in entries(env) else None
