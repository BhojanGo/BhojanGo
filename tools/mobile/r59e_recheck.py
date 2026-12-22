"""Re-run the layout and wording checks on the saved dumps (the .xml next to each PNG) after the checker changed.

    python tools/mobile/r59e_recheck.py [--root <screens root>] [--dpi-of device=dpi ...]
Rewrites each <name>.findings.json from <name>.xml (+ <name>.end.xml for the end of the scroll). The screen size and
density come from the dump itself (the content window) and the device name (small 480 dpi, pixel7 420, pro 489, tab 320).
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import layout_check as lc  # noqa: E402
import market_wording as mw  # noqa: E402

DEVICE = {"small": (1080, 1920, 480), "pixel7": (1080, 2400, 420), "pro": (1344, 2992, 489), "tab": (2560, 1600, 320)}
ROOT = Path(r"C:\Users\srini\OneDrive\Documents\BhojanGo\Claude outputs\review\r59\screens")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", default=str(ROOT))
    a = p.parse_args()
    n = bad = 0
    for x in sorted(Path(a.root).glob("*/*/f*/*/*.xml")):
        if x.name.endswith(".end.xml"):
            continue
        app, device = x.parts[-5], x.parts[-4]
        W, H, dpi = DEVICE[device]
        name = x.stem
        parts = name.split("_")
        market, lang = parts[-2], parts[-1]
        root = ET.parse(x).getroot()
        end_p = x.with_name(name + ".end.xml")
        end_root = ET.parse(end_p).getroot() if end_p.exists() else None
        # the saved dump is rotated for the tablet: the window size is whatever the dump says
        top = [lc.bounds(c) for c in root.iter("node") if lc.bounds(c)]
        if top:
            W, H = max(b[2] for b in top), max(b[3] for b in top)
        layout = lc.check(root, W, H, dpi, mode="static" if end_root is None else "top", must_show=lc.must_show_for(app, name.split("_")[1]))
        wording = mw.check(root, market, lang)
        if end_root is not None:
            end = lc.check(end_root, W, H, dpi, mode="end")
            layout += [dict(f, where="end of scroll") for f in end if not any(g["rule"] == f["rule"] and g["node"] == f["node"] for g in layout)]
            wording += [w for w in mw.check(end_root, market, lang) if w not in wording]
        f = x.with_name(name + ".findings.json")
        old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        out = {"layout": layout, "wording": wording, "audit": old.get("audit", [])}
        f.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        n += 1
        bad += bool(layout or wording or out["audit"])
    print(f"rechecked {n} screens, {bad} with findings")


if __name__ == "__main__":
    main()
