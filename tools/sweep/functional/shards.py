"""R65: split the website/admin functions over parallel shards (each on its own stack), and pick the affected ones.

    python shards.py plan                  # JSON for the workflow's matrix: {"matrix": [{"shard": "1/8"}, ...], "count": N, "why": ...}
    python shards.py count up|down         # how many functions this SHARD (i/N) runs in a phase (run.sh skips an empty phase)
Environment: SHARD=i/N (1-based; default: everything), AFFECTED=<affected.py JSON> (default: everything),
FILES=<file with the PR's changed files, one per line> (plan only: absent = the full suite), SHARDS=<max shards, default 16>.

A shard's unit is a page (app + route): its functions stay together, in registry order, on one stack. Units are balanced
by the seconds a previous run took (timings.json: "app route" -> up+down seconds; unknown pages get the median).
"""
from __future__ import annotations

import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

import affected as aff  # noqa: E402

TIMINGS = os.path.join(HERE, "timings.json")
SETUP_SECONDS = 25  # per shard: the paid orders the pages show (web.setup) and the stack's warm-up for the first page
TARGET_SECONDS = 200  # tests per shard in an affected run


def registry() -> list:
    import framework as fw  # noqa: E402
    import admin, apps, web, r43, r47, r48, r49, r50, r51, r55, tc3  # noqa: E401,F401  (they register their functions)
    return [f for f in fw.REGISTRY if f.run is not None]


# Pages whose functions need what another page's functions made, in the same run: they share a shard (and its order).
TOGETHER = {"admin /finance/statements/[id]": "admin /finance"}  # prepare-approve (/finance) makes the statements it opens


def unit(f) -> str:  # type: ignore[no-untyped-def]
    page = f"{f.app} {f.route}"
    return TOGETHER.get(page, page)


def select(fns: list, sel: dict | None) -> list:
    """The affected functions, widened to whole pages (units): a function may need what an earlier one on its page made
    (a statement the page's "prepare-approve" creates), so a page with one affected function runs in full."""
    if sel is None:
        return fns
    hit = {unit(f) for f in fns if aff.matches(sel, f.app, f.route, f.run.__module__)}
    return [f for f in fns if unit(f) in hit]


def weights(fns: list) -> dict[str, float]:
    known: dict[str, float] = {}
    for page, secs in (json.load(open(TIMINGS, encoding="utf-8")) if os.path.exists(TIMINGS) else {}).items():
        known[TOGETHER.get(page, page)] = known.get(TOGETHER.get(page, page), 0) + secs
    units = list(dict.fromkeys(unit(f) for f in fns))
    vals = sorted(known.values())
    fallback = vals[len(vals) // 2] if vals else 20.0
    return {u: float(known.get(u, fallback)) for u in units}


def assign(fns: list, n: int) -> list[list]:
    """Longest unit first onto the lightest shard; each shard's functions keep the registry's order."""
    w = weights(fns)
    bins: list[list[str]] = [[] for _ in range(n)]
    load = [0.0] * n
    for u in sorted(w, key=lambda u: (-w[u], u)):
        i = min(range(n), key=lambda i: (load[i], i))
        bins[i].append(u)
        load[i] += w[u]
    return [[f for f in fns if unit(f) in set(b)] for b in bins]


def shard_of(fns: list, spec: str) -> list:
    i, n = (int(x) for x in spec.split("/"))
    return assign(fns, n)[i - 1]


def env_selection() -> dict | None:
    raw = os.environ.get("AFFECTED", "")
    return json.loads(raw) if raw else None


def my_functions() -> list:
    fns = select(registry(), env_selection())
    spec = os.environ.get("SHARD", "")
    return shard_of(fns, spec) if spec else fns


def plan() -> dict:
    files = os.environ.get("FILES", "")
    sel = aff.classify(open(files, encoding="utf-8").read().split("\n")) if files else {"full": True, "why": "full suite"}
    fns = select(registry(), None if sel["full"] else sel)
    top = int(os.environ.get("SHARDS", "16"))
    if sel["full"]:
        n = top
    else:
        secs = sum(weights(fns).values())
        n = max(1, min(top, math.ceil((secs + SETUP_SECONDS) / TARGET_SECONDS))) if fns else 0
    n = min(n, len({unit(f) for f in fns})) if fns else 0
    return {"matrix": [{"shard": f"{i}/{n}"} for i in range(1, n + 1)], "count": n, "functions": len(fns),
            "affected": "" if sel["full"] else json.dumps(sel), "full": bool(sel["full"]), "why": sel["why"]}


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "count":
        want_down = sys.argv[2] == "down"
        print(sum(1 for f in my_functions() if f.down == want_down))
        return 0
    print(json.dumps(plan()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
