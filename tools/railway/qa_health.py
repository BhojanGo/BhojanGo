"""QA health check: is QA up and serving? Read-only, public endpoints only (plus the backup bucket's
latest.json when given). Stdlib only, so it runs anywhere (the daily GitHub workflow qa-health.yml, or by hand).

    python tools/railway/qa_health.py [--backup-latest latest.json] [--summary out.md]

Checks (each retried 3 times, 20 s apart, so a blip isn't an alarm):
  core-api   /health: healthy, environment qa, database ok, redis ok
  realtime   /health: healthy, redis ok
  website    /, /us/boise, /in/hyderabad answer 200
  admin      /login answers 200
  data       the public API lists restaurants in Boise and in Hyderabad (an empty or wiped database fails)
  backup     the newest hourly pg_dump (db-backup cron service) is under 2 hours old (only with --backup-latest)

The worker and OSRM have no public address; core-api's health covers the database and Redis they use.
Prints one line per check and a markdown table (--summary); exit 0 when all pass, 1 otherwise.
Never prints a secret: it holds none.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime

API = "https://api.qa.bhojango.com"
RT = "https://rt.qa.bhojango.com"
WEB = "https://qa.bhojango.com"
ADMIN = "https://admin.qa.bhojango.com"
TRIES, PAUSE = 3, 20
BACKUP_MAX_AGE_H = 2


def get(url: str) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "bhojango-qa-health/1"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (fixed https URLs)
            return r.status, r.read(400_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(2000).decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001  (DNS, TLS, timeout: all mean "down")
        return 0, f"{type(e).__name__}: {e}"


def health(base: str, needs: tuple[str, ...]) -> Callable[[], str]:
    def check() -> str:
        code, body = get(f"{base}/health")
        if code != 200:
            raise AssertionError(f"HTTP {code}: {body[:120]}")
        h = json.loads(body)
        bad = [k for k in needs if (h.get("checks") or {}).get(k) != "ok"]
        if h.get("status") != "healthy" or h.get("environment") != "qa" or bad:
            raise AssertionError(f"status {h.get('status')}, environment {h.get('environment')}, not ok: {bad}")
        return f"healthy, {', '.join(f'{k} ok' for k in needs)}, up {int(h.get('uptime_seconds', 0)) // 3600} h"
    return check


def page(url: str) -> Callable[[], str]:
    def check() -> str:
        code, body = get(url)
        if code != 200:
            raise AssertionError(f"HTTP {code}: {body[:120]}")
        return "200"
    return check


def data() -> str:
    code, body = get(f"{API}/api/v1/restaurants?limit=100")
    if code != 200:
        raise AssertionError(f"HTTP {code}: {body[:120]}")
    cities = [r.get("city") for r in json.loads(body).get("items", [])]
    n = {c: cities.count(c) for c in ("Boise", "Hyderabad")}
    if not all(n.values()):
        raise AssertionError(f"restaurants listed: {n}")
    return f"restaurants: Boise {n['Boise']}, Hyderabad {n['Hyderabad']}"


def backup(path: str) -> Callable[[], str]:
    def check() -> str:
        try:
            latest = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise AssertionError(f"couldn't read the bucket's latest.json ({e})") from e
        taken = datetime.strptime(latest["taken_at"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        age = (datetime.now(UTC) - taken).total_seconds() / 3600
        if age > BACKUP_MAX_AGE_H:
            raise AssertionError(f"newest dump is {age:.1f} h old ({latest['taken_at']}): the hourly job stopped")
        return f"newest dump {latest['taken_at']} ({age:.1f} h old, {int(latest['bytes']) // 1024} KB, {latest['tables']} tables)"
    return check


def run(name: str, fn: Callable[[], str]) -> tuple[str, bool, str]:
    err = ""
    for i in range(TRIES):
        try:
            return name, True, fn()
        except Exception as e:  # noqa: BLE001
            err = str(e)[:200]
            if i < TRIES - 1:
                time.sleep(PAUSE)
    return name, False, err


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backup-latest", help="the backup bucket's qa/latest.json, downloaded")
    ap.add_argument("--summary", help="write a markdown table here")
    a = ap.parse_args()
    checks: list[tuple[str, Callable[[], str]]] = [
        ("core-api", health(API, ("database", "redis"))),
        ("realtime", health(RT, ("redis",))),
        ("website /", page(f"{WEB}/")),
        ("website /us/boise", page(f"{WEB}/us/boise")),
        ("website /in/hyderabad", page(f"{WEB}/in/hyderabad")),
        ("admin /login", page(f"{ADMIN}/login")),
        ("data", data),
    ]
    if a.backup_latest:
        checks.append(("backup", backup(a.backup_latest)))
    results = [run(n, f) for n, f in checks]
    for n, ok, msg in results:
        print(f"{'PASS' if ok else 'FAIL'}  {n:22s} {msg}", flush=True)
    failed = [n for n, ok, _ in results if not ok]
    when = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    if a.summary:
        rows = "\n".join(f"| {n} | {'PASS' if ok else '**FAIL**'} | {msg.replace('|', '/')} |" for n, ok, msg in results)
        head = f"QA health {when}: " + (f"**{len(failed)} failed** ({', '.join(failed)})" if failed else "all passed")
        with open(a.summary, "w", encoding="utf-8") as f:
            f.write(f"{head}\n\n| Check | Result | Detail |\n|---|---|---|\n{rows}\n")
    print(f"{len(results) - len(failed)}/{len(results)} passed ({when})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
