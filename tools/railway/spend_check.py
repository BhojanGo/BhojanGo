"""Railway spend warning: how close is the workspace to its hard spending limit? Read-only (GraphQL queries only;
it never changes a limit, a service or anything else). Stdlib only. Run daily by .github/workflows/qa-health.yml.

    RAILWAY_SPEND_TOKEN=... python tools/railway/spend_check.py --summary body.md --out result.json
    python tools/railway/spend_check.py --fixture tools/railway/fixtures/spend.json --simulate-spend 49 ...

Why: on 2026-11-29 the workspace reached its $50 hard limit and Railway stopped every project in it (QA and
the other products) for 7 hours. A hard limit stops everything, so the warning comes well before it.

What it reads (workspace token, `Authorization: Bearer`):
  * the billing period, the spend so far (`customer.currentUsage`) and the hard limit;
  * per-service usage this period and in the last 24 hours (`usage`), priced at Railway's list prices, for the
    top 5 services, BhojanGo QA's own services, and the projected end-of-period total:
        spend so far + (last 24 hours' cost) x (days left in the period).
    Service costs are estimates at list prices; Railway's own total (`currentUsage`) is the number the limit uses.

Levels: under 80% of the hard limit "ok"; from 80% "warn"; from 95% "urgent". The workflow opens, updates or
closes a GitHub issue labelled railway-spend from --out. Exit code: 0 ok, 1 warn, 2 urgent, 3 can't read.
--fixture replays recorded API answers (tests, and the simulated 80% / 95% runs); --simulate-spend replaces the
spend so far. Never prints the token.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

GQL = "https://backboard.railway.com/graphql/v2"
WORKSPACE = "fab02cdb-5050-4311-b331-cb7250168265"  # "Srinivas's Projects"
BHOJANGO, BHOJANGO_QA = "a478c3bb-05df-4b12-935a-905544c64362", "865f9c64-9286-4100-a3e7-e38a8f4e7007"
WARN, URGENT = 0.80, 0.95
TRIES, PAUSE = 3, 10
# list prices, dollars per unit-minute (usage values are unit-minutes) and per GB sent
MINUTES_A_MONTH = 30 * 24 * 60
PRICE = {"MEMORY_USAGE_GB": 10 / MINUTES_A_MONTH, "CPU_USAGE": 20 / MINUTES_A_MONTH,
         "DISK_USAGE_GB": 0.15 / MINUTES_A_MONTH, "BACKUP_USAGE_GB": 0.15 / MINUTES_A_MONTH, "NETWORK_TX_GB": 0.05}

Q_LIMIT = """query($w:String!){ workspace(workspaceId:$w){ name customer { currentUsage
  billingPeriod { start end } usageLimit { softLimit hardLimit isOverLimit } } } }"""
Q_NAMES = """query($w:String!){ projects(workspaceId:$w){ edges { node { id name
  environments { edges { node { id name } } } services { edges { node { id name } } } } } } }"""
Q_USAGE = """query($w:String!,$s:DateTime!,$e:DateTime!){ usage(workspaceId:$w, startDate:$s, endDate:$e,
  includeDeleted:true, measurements:[CPU_USAGE,MEMORY_USAGE_GB,NETWORK_TX_GB,DISK_USAGE_GB,BACKUP_USAGE_GB],
  groupBy:[PROJECT_ID,ENVIRONMENT_ID,SERVICE_ID]){ measurement value tags { projectId environmentId serviceId } } }"""


class Api:
    """Live GraphQL, or a fixture: {"limit": ..., "names": ..., "period_usage": ..., "day_usage": ..., "now": ...}."""

    def __init__(self, token: str | None, fixture: dict | None) -> None:
        self.token, self.fixture = token, fixture

    def q(self, key: str, query: str, var: dict) -> dict:
        if self.fixture is not None:
            return self.fixture[key]
        err = ""
        for i in range(TRIES):  # Railway's API sometimes answers "Problem processing request" once
            req = urllib.request.Request(GQL, json.dumps({"query": query, "variables": var}).encode(), headers={
                "Content-Type": "application/json", "Authorization": f"Bearer {self.token}",
                "User-Agent": "bhojango-spend-check/1"})
            with urllib.request.urlopen(req, timeout=60) as r:  # fixed https URL
                body = json.loads(r.read())
            if not body.get("errors"):
                return body["data"]
            err = str(body["errors"][0].get("message"))
            if i < TRIES - 1:
                time.sleep(PAUSE)
        raise RuntimeError(f"Railway API ({key}): {err}")


def cost(rows: list[dict]) -> dict[tuple[str, str, str], float]:
    out: dict[tuple[str, str, str], float] = {}
    for u in rows:
        t = u["tags"]
        k = (t.get("projectId") or "", t.get("environmentId") or "", t.get("serviceId") or "")
        out[k] = out.get(k, 0.0) + PRICE.get(u["measurement"], 0.0) * float(u["value"])
    return out


def iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def level(spend: float, hard: float) -> str:
    share = spend / hard
    return "urgent" if share >= URGENT else "warn" if share >= WARN else "ok"


def check(api: Api, simulate: float | None = None) -> dict:
    lim = api.q("limit", Q_LIMIT, {"w": WORKSPACE})["workspace"]
    c = lim["customer"]
    start = datetime.fromisoformat(c["billingPeriod"]["start"])
    end = datetime.fromisoformat(c["billingPeriod"]["end"])
    now = datetime.fromisoformat(api.fixture["now"]) if api.fixture is not None else datetime.now(UTC)
    hard = float((c.get("usageLimit") or {}).get("hardLimit") or 0)
    if not hard:
        raise RuntimeError("the workspace has no hard spending limit set")
    spend = float(simulate if simulate is not None else c["currentUsage"])

    names: dict[str, str] = {}
    for p in api.q("names", Q_NAMES, {"w": WORKSPACE})["projects"]["edges"]:
        p = p["node"]
        names[p["id"]] = p["name"]
        names.update({e["node"]["id"]: e["node"]["name"] for e in p["environments"]["edges"]})
        names.update({s["node"]["id"]: s["node"]["name"] for s in p["services"]["edges"]})
    period = cost(api.q("period_usage", Q_USAGE, {"w": WORKSPACE, "s": iso(start), "e": iso(now)})["usage"])
    day = cost(api.q("day_usage", Q_USAGE, {"w": WORKSPACE, "s": iso(now - timedelta(days=1)), "e": iso(now)})["usage"])
    days_left = max((end - now).total_seconds() / 86400, 0.0)
    per_day = sum(day.values())
    projected = spend + per_day * days_left

    def label(k: tuple[str, str, str]) -> str:
        p, e, s = (names.get(x, "(deleted)") if x else "-" for x in k)
        return f"{p} / {e} / {s}"

    top = sorted(period.items(), key=lambda kv: -kv[1])[:5]
    qa_rows: dict[str, list[float]] = {}  # by name: removed services (old qa-runner jobs) add up in one row
    for k, v in period.items():
        if k[0] == BHOJANGO and k[1] == BHOJANGO_QA and k[2]:
            row = qa_rows.setdefault(names.get(k[2], "(removed services)"), [0.0, 0.0])
            row[0] += v
            row[1] += day.get(k, 0.0) * 30
    qa = sorted(((n, v, m) for n, (v, m) in qa_rows.items()), key=lambda x: -x[1])
    return {
        "level": level(spend, hard), "simulated": simulate is not None, "workspace": lim["name"],
        "spend": round(spend, 2), "hard_limit": hard, "share": round(spend / hard, 4),
        "soft_limit": (c.get("usageLimit") or {}).get("softLimit"),
        "period": [iso(start), iso(end)], "now": iso(now), "days_left": round(days_left, 2),
        "last_24h": round(per_day, 2), "projected": round(projected, 2),
        "top5": [{"service": label(k), "cost": round(v, 2)} for k, v in top],
        "bhojango_qa": [{"service": n, "cost": round(v, 2), "month_rate": round(m, 2)} for n, v, m in qa],
    }


def markdown(r: dict) -> str:
    pct = f"{r['share'] * 100:.0f}%"
    head = {"ok": "under 80%", "warn": "**over 80%**", "urgent": "**URGENT: over 95%**"}[r["level"]]
    sim = " **(simulated: the spend figure is a test value, not Railway's)**" if r["simulated"] else ""
    over = r["projected"] >= r["hard_limit"]
    lines = [
        f"Railway spend is {head} of the hard limit{sim}.",
        "",
        "| | |", "|---|---|",
        f"| Spend this period | **${r['spend']:.2f}** ({pct} of the hard limit) |",
        f"| Hard limit | ${r['hard_limit']:.2f} (soft ${r['soft_limit']}) |",
        f"| Period | {r['period'][0][:10]} to {r['period'][1][:16].replace('T', ' ')} UTC, {r['days_left']:.1f} days left |",
        f"| Last 24 hours | ${r['last_24h']:.2f} |",
        (f"| Projected end of period | **${r['projected']:.2f}**"
         + (" — **over the hard limit: Railway would stop every project in the workspace**" if over else "") + " |"),
        "",
        "**Top 5 services this period** (estimated at list prices):", "",
        "| Project / environment / service | Cost so far |", "|---|---|",
        *(f"| {t['service']} | ${t['cost']:.2f} |" for t in r["top5"]),
        "",
        "**BhojanGo QA, per service** (this period; month rate from the last 24 hours):", "",
        "| Service | Cost so far | Month rate |", "|---|---|---|",
        *(f"| {q['service']} | ${q['cost']:.2f} | ${q['month_rate']:.2f} |" for q in r["bhojango_qa"]),
        (f"| **Total** | **${sum(q['cost'] for q in r['bhojango_qa']):.2f}** | "
         f"**${sum(q['month_rate'] for q in r['bhojango_qa']):.2f}** |"),
        "",
        "When the hard limit is reached Railway stops **every** project in the workspace (2026-11-29: 7 hours).",
        "Options: raise the hard limit in Railway (Workspace settings → Usage), or stop test services you don't need.",
        ("This check only reads; it never changes a limit or a service. "
         "Runbook: docs/runbooks/railway-deploy.md (Cost control)."),
        "",
        f"Checked {r['now'].replace('T', ' ').rstrip('Z')} UTC.",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", help="replay recorded API answers (JSON) instead of calling Railway")
    ap.add_argument("--simulate-spend", type=float, help="use this spend so far instead of Railway's (tests)")
    ap.add_argument("--summary", help="write the markdown report (the issue body) here")
    ap.add_argument("--out", help="write the result JSON here")
    a = ap.parse_args()
    fixture = json.loads(Path(a.fixture).read_text(encoding="utf-8")) if a.fixture else None
    token = os.environ.get("RAILWAY_SPEND_TOKEN")
    if fixture is None and not token:
        print("RAILWAY_SPEND_TOKEN is not set: can't read Railway's spend")
        return 3
    try:
        r = check(Api(token, fixture), a.simulate_spend)
    except Exception as e:  # noqa: BLE001  (network, auth, schema: reported, never a crash with the token in it)
        print(f"couldn't read Railway's spend: {type(e).__name__}: {str(e)[:200]}")
        return 3
    if a.summary:
        Path(a.summary).write_text(markdown(r), encoding="utf-8")
    if a.out:
        Path(a.out).write_text(json.dumps(r, indent=1), encoding="utf-8")
    print(f"{r['level'].upper()}  spend ${r['spend']:.2f} of ${r['hard_limit']:.2f} ({r['share'] * 100:.1f}%), "
          f"projected ${r['projected']:.2f}, {r['days_left']:.1f} days left" + (" (simulated)" if r["simulated"] else ""))
    return {"ok": 0, "warn": 1, "urgent": 2}[r["level"]]


if __name__ == "__main__":
    sys.exit(main())
