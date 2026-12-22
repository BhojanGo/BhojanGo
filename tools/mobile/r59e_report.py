"""R59E: a table of what a run captured and found, from the findings JSON next to each PNG and each run's summary.

    python tools/mobile/r59e_report.py [--root <screens root>] [--phase before|after] [--detail]
Prints, per app / device / font scale / phase: screens captured, screens with findings, findings by rule, and the missing screens.
"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

ROOT = Path(r"C:\Users\srini\OneDrive\Documents\BhojanGo\Claude outputs\review\r59\screens")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--phase")
    p.add_argument("--detail", action="store_true")
    a = p.parse_args()
    rows = collections.OrderedDict()
    for d in sorted(Path(a.root).glob("*/*/f*/*")):
        if not d.is_dir() or d.parts[-5] == "sheets" or (a.phase and d.name != a.phase):
            continue
        key = (d.parts[-4], d.parts[-3], d.parts[-2], d.name)
        pngs = [f for f in d.glob("*.png") if not f.name.endswith(".end.png")]
        rules, bad = collections.Counter(), []
        for f in d.glob("*.findings.json"):
            j = json.loads(f.read_text(encoding="utf-8"))
            n = 0
            for k in ("layout", "wording", "audit"):
                for x in j.get(k, []):
                    rules[x["rule"]] += 1
                    n += 1
            if n:
                bad.append(f.name.replace(".findings.json", ""))
        missing = {}
        for s in d.glob("summary_*.json"):
            missing.update(json.loads(s.read_text(encoding="utf-8")).get("missing", {}))
        rows[key] = (len(pngs), len(bad), rules, missing, bad)
    tot = collections.Counter()
    for (app, dev, font, ph), (n, nb, rules, missing, bad) in rows.items():
        print(f"{app:9} {dev:7} {font:5} {ph:7} screens={n:3} with-findings={nb:3} " + " ".join(f"{k}={v}" for k, v in sorted(rules.items())) +
              (f"  MISSING: {', '.join(sorted(missing))}" if missing else ""))
        if a.detail:
            for b in bad:
                print("    ", b)
        tot[(app, ph)] += n
    print({f"{k[0]}/{k[1]}": v for k, v in tot.items()})


if __name__ == "__main__":
    main()
