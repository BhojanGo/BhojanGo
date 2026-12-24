"""R60: the QA seed endpoint's fixtures, for the screen pipeline.

    QA_FIXTURE_KEY=... python tools/mobile/qa_fixtures.py create <market> <name> [--log file]   -> JSON of the fixture
    QA_FIXTURE_KEY=... python tools/mobile/qa_fixtures.py cleanup <log file>                    -> DELETE every fixture in the log
    QA_FIXTURE_KEY=... python tools/mobile/qa_fixtures.py names <market>                        -> the fixture names the endpoint lists
Contract: POST {core}/qa/fixtures/{name} (header X-QA-Fixture-Key, body {"market": "us"|"in"}) returns
{fixture_id, app, access_token, refresh_token, link, ids}; DELETE {core}/qa/fixtures/{fixture_id}. The key is never printed.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

_LOG_LOCK = threading.Lock()  # R61: the screen walk makes fixtures from several threads at once
CORE = {"us": "https://api.qa.bhojango.com", "in": "https://api.qa.in.bhojango.com"}


def _req(method: str, url: str, body: dict | None = None):
    key = os.environ["QA_FIXTURE_KEY"]
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={"X-QA-Fixture-Key": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=60) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else {}


def create(market: str, name: str, log: str | None = None) -> dict:
    fx = _req("POST", f"{CORE[market]}/qa/fixtures/{urllib.parse.quote(name)}", {"market": market})
    if log:  # the cleanup step reads this, so a leg that dies still deletes what it made
        with _LOG_LOCK, open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"market": market, "fixture_id": fx["fixture_id"]}) + "\n")
    return fx


def delete(market: str, fixture_id: str) -> None:
    """R61: one fixture, right after its screen (404: already gone, fine)."""
    try:
        _req("DELETE", f"{CORE[market]}/qa/fixtures/{fixture_id}")
    except urllib.error.HTTPError as ex:
        if ex.code != 404:
            raise


def cleanup(log: str) -> int:
    bad = 0
    if not os.path.exists(log):
        return 0
    for line in open(log, encoding="utf-8"):
        if not line.strip():
            continue
        e = json.loads(line)
        try:
            _req("DELETE", f"{CORE[e['market']]}/qa/fixtures/{e['fixture_id']}")
        except urllib.error.HTTPError as ex:
            if ex.code != 404:  # already gone is fine
                bad += 1
                print("could not delete a fixture:", ex.code, file=sys.stderr)
    return bad


def main() -> None:
    cmd = sys.argv[1]
    if cmd == "create":
        log = sys.argv[sys.argv.index("--log") + 1] if "--log" in sys.argv else None
        print(json.dumps(create(sys.argv[2], sys.argv[3], log)))
    elif cmd == "cleanup":
        sys.exit(1 if cleanup(sys.argv[2]) else 0)
    elif cmd == "names":
        print(json.dumps(_req("GET", f"{CORE[sys.argv[2]]}/qa/fixtures")))


if __name__ == "__main__":
    main()
