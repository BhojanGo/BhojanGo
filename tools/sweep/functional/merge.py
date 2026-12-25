"""R65: put the shards' results together: one functional-up.json, functional-down.json, leftovers.json and the screenshots.

    python merge.py <OUT> <shard dir> [<shard dir> ...]      then: python index.py <OUT>

Also writes OUT/timings-new.json (seconds per "app route", the shape of timings.json) to refresh the balance from a full run.
Exit 1 if a shard dir has no results at all while the others do (a shard that died before writing).
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from collections import defaultdict


def load(p: str):  # type: ignore[no-untyped-def]
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def main() -> int:
    out, shard_dirs = sys.argv[1], sys.argv[2:]
    os.makedirs(out, exist_ok=True)
    rows: dict[str, list] = {"up": [], "down": []}
    left = {"found": [], "before": defaultdict(int), "after": defaultdict(int)}
    seen_left = False
    secs: dict[str, float] = defaultdict(float)
    empty = []
    for d in sorted(shard_dirs):
        got = False
        for phase in rows:
            r = load(os.path.join(d, f"functional-{phase}.json"))
            if r is not None:
                got = True
                rows[phase] += r
                for x in r:
                    secs[f'{x["app"]} {x["page"]}'] += x["seconds"]
        lf = load(os.path.join(d, "leftovers.json"))
        if lf:
            seen_left = got = True
            left["found"] += lf["found"]
            for k in ("before", "after"):
                for kind, n in lf[k].items():
                    left[k][kind] += n
        if not got:
            empty.append(d)
        for name in os.listdir(d) if os.path.isdir(d) else []:  # screenshots: <app>/*.png (the sessions hold sign-in tokens: not copied)
            src = os.path.join(d, name)
            if os.path.isdir(src) and name != "sessions":
                shutil.copytree(src, os.path.join(out, name), dirs_exist_ok=True)
    for phase, r in rows.items():
        json.dump(r, open(os.path.join(out, f"functional-{phase}.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    if seen_left:
        json.dump({k: (dict(v) if isinstance(v, defaultdict) else v) for k, v in left.items()},
                  open(os.path.join(out, "leftovers.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    json.dump({k: round(v) for k, v in sorted(secs.items())}, open(os.path.join(out, "timings-new.json"), "w", encoding="utf-8"), indent=0)
    print(f"merged {len(shard_dirs)} shards: {len(rows['up'])} up rows, {len(rows['down'])} down rows, {len(left['found'])} leftovers")
    if empty and len(empty) < len(shard_dirs):
        print("no results from:", ", ".join(empty))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
