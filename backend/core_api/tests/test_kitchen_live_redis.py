"""R27: kitchen tablet heartbeats must be written where core_api reads them. realtime writes the
socket heartbeats, core_api the poll ones and reads them all for every quote, the worker writes the
demo simulator's. realtime's REDIS_URL is another Redis database (/3), so it sets
KITCHEN_LIVE_REDIS_URL to core_api's; this checks every stack the services run on resolves one
place for shared/kitchen_live.py (compose: make dev, CI, e2e; the AWS task definitions set
the same variables per service). Before, realtime's socket heartbeats went to db 3 and counted for nothing."""
from pathlib import Path

import yaml

from shared import kitchen_live
from shared.config import get_settings

ROOT = Path(__file__).resolve().parents[3]


def heartbeat_url(env: dict) -> str:
    """What shared/kitchen_live.redis_url() resolves for a service with these variables."""
    return env.get("KITCHEN_LIVE_REDIS_URL") or env["REDIS_URL"]


def test_compose_services_share_the_heartbeat_database() -> None:
    services = yaml.safe_load((ROOT / "infra/docker/compose.yaml").read_text(encoding="utf-8"))["services"]
    urls = {name: heartbeat_url(services[name]["environment"]) for name in ("core-api", "realtime", "worker")}
    assert len(set(urls.values())) == 1, urls
    assert urls["core-api"] == services["core-api"]["environment"]["REDIS_URL"], "core_api reads its own REDIS_URL"


def test_a_service_on_another_database_uses_the_heartbeat_url(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    s = get_settings()
    monkeypatch.setattr(s, "REDIS_URL", "redis://redis:6379/3")
    monkeypatch.setattr(s, "KITCHEN_LIVE_REDIS_URL", "redis://redis:6379/0")
    assert kitchen_live.redis_url() == "redis://redis:6379/0"
    monkeypatch.setattr(s, "KITCHEN_LIVE_REDIS_URL", "")
    assert kitchen_live.redis_url() == "redis://redis:6379/3"
