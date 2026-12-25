"""R60: contact sheets and the list of every screen with its check result, from the legs' output.

    python tools/mobile/r60_report.py --root <merged legs root> [--out screens.md]
Root layout (r59e_run.py): <app>/<device>/f<scale>/after/{summary_<market>_<lang>.json, <name>.png, <name>.findings.json}.
Writes <root>/sheets/ (r59e_sheets.py) and screens.md: one line per screen per leg, OK or the findings. Exit 1 on any finding
or missing screen (so the merged job can show the verdict); the totals are the last lines of screens.md.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent


def short(f: dict) -> str:
    parts = []
    for kind in ("layout", "wording", "capture", "audit"):
        for x in f.get(kind, []):
            parts.append(f"{kind}:{x.get('rule', '?')} {str(x.get('node') or x.get('text') or x.get('term') or '')[:40]}".strip())
    return "; ".join(parts[:6]) + (f" (+{len(parts) - 6} more)" if len(parts) > 6 else "")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    p.add_argument("--out", default=None)
    a = p.parse_args()
    root = Path(a.root)
    lines = ["# R60 screens", "", "| app | device | text | market | lang | screen | result |", "|---|---|---|---|---|---|---|"]
    ok = bad = miss = 0
    per_app: dict[str, set] = {}
    # R64: Android and iOS in one run: screens OK and with findings per platform and app, legs (one summary each) passed per platform
    tally: dict[tuple, list] = {}
    legs: dict[str, list] = {}
    for sj in sorted(root.glob("*/*/f*/after/summary_*.json")):
        app, dev, font = sj.parts[-5], sj.parts[-4], sj.parts[-3]
        market, lang = sj.stem.split("_")[1:3]
        s = json.loads(sj.read_text(encoding="utf-8"))
        plat = "iOS" if dev.startswith(("iphone", "ipad")) else "Android"
        t = tally.setdefault((plat, app), [0, 0, 0])
        before = (ok, bad, miss)
        for sid in sorted(s.get("captured", {})):
            f = s.get("findings", {}).get(sid)
            if f:
                bad += 1
                res = "FINDINGS: " + short(f)
            else:
                ok += 1
                res = "OK"
            per_app.setdefault(app, set()).add(sid)
            lines.append(f"| {app} | {dev} | {font[1:]} | {market} | {lang} | {sid} | {res} |")
        for sid, f in sorted(s.get("findings", {}).items()):  # R61: leg-wide findings (the own-market check of an opposite-device leg)
            if sid not in s.get("captured", {}):
                bad += 1
                lines.append(f"| {app} | {dev} | {font[1:]} | {market} | {lang} | (leg) {sid.lstrip('_')} | FINDINGS: {short(f)} |")
        for sid, why in sorted(s.get("missing", {}).items()):
            if why.startswith("optional, fixture unavailable"):  # not an app finding, but never silent
                lines.append(f"| {app} | {dev} | {font[1:]} | {market} | {lang} | {sid} | NOT RUN: {why[10:110]} |")
                continue
            if why.startswith("optional"):
                continue
            miss += 1
            lines.append(f"| {app} | {dev} | {font[1:]} | {market} | {lang} | {sid} | MISSING: {why[:80]} |")
        if s.get("skipped"):
            lines.append(f"| {app} | {dev} | {font[1:]} | {market} | {lang} | (all) | SKIPPED: {s['skipped']} |")
        t[0] += ok - before[0]
        t[1] += bad - before[1]
        t[2] += miss - before[2]
        legs.setdefault(plat, [0, 0])[0 if (bad, miss) == before[1:] and not s.get("skipped") else 1] += 1
    start = len(lines)
    lines += ["", "| platform | app | screens OK | with findings | missing |", "|---|---|---|---|---|"]
    lines += [f"| {p} | {a} | {v[0]} | {v[1]} | {v[2]} |" for (p, a), v in sorted(tally.items())]
    lines += ["", "Legs passed: " + "; ".join(f"{p} {v[0]} of {v[0] + v[1]}" for p, v in sorted(legs.items()))]
    lines += ["", f"Screens OK: {ok}; with findings: {bad}; missing: {miss}",
              "Distinct screens per app: " + ", ".join(f"{k} {len(v)}" for k, v in sorted(per_app.items()))]
    out = Path(a.out) if a.out else root / "screens.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, str(HERE / "r59e_sheets.py"), "--root", str(root), "--phase", "after"], check=False)
    print("\n".join(lines[start:]))  # the per-platform table, the legs passed and the totals (the job summary)
    sys.exit(1 if (bad or miss) else 0)


if __name__ == "__main__":
    main()
