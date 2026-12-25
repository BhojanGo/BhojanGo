"""R64: App Store screenshots from the screen pipeline's iOS legs (docs/launch/app-store/screenshots.md).

    python3 tools/mobile/store_pick.py --root merged

Copies the default-text-size, US, English pictures of the listed screens from the iPhone 16 Pro Max (Apple's 6.9" slot,
1320 x 2868) and, for the restaurant app, the 13" iPad upright and sideways, to <root>/app-store/<app>/<slot>/NN-<screen>.png, and
lists what it found and what it did not in <root>/app-store/README.md. A picture with findings is still copied, and marked.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

SCREENS = {
    "customer": ["home", "restaurant", "item", "bag", "tracking-preparing", "orders"],
    "rider": ["drive", "drive-offer", "drive-on-delivery", "earnings"],
    "partner": ["orders", "orders-new", "menu", "payouts"],
}
SLOTS = {"iphone16pm": "iphone-6.9", "ipadp": "ipad-13", "ipad": "ipad-13-landscape"}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    a = p.parse_args()
    root = Path(a.root)
    out = root / "app-store"
    lines = ["# App Store screenshots (from this run)", "", "| app | slot | screen | file | note |", "|---|---|---|---|---|"]
    for app, screens in SCREENS.items():
        for dev, slot in SLOTS.items():
            if dev.startswith("ipad") and app != "partner":
                continue
            src = root / app / dev / "f1.0" / "after"
            summary = src / "summary_us_en.json"
            found = json.loads(summary.read_text(encoding="utf-8")).get("findings", {}) if summary.exists() else {}
            for i, sid in enumerate(screens, 1):
                png = src / f"{app}_{sid}_{dev}_f1.0_us_en.png"
                if not png.exists():
                    lines.append(f"| {app} | {slot} | {sid} | - | not captured |")
                    continue
                dest = out / app / slot / f"{i:02d}-{sid}.png"
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(png, dest)
                lines.append(f"| {app} | {slot} | {sid} | {dest.relative_to(out).as_posix()} | {'HAS FINDINGS' if sid in found else 'ok'} |")
    out.mkdir(parents=True, exist_ok=True)
    (out / "README.md").write_text("\n".join(lines) + "\n\nThe QA build shows a test banner: retake from a production build before upload.\n",
                                   encoding="utf-8")
    print(f"app-store pictures: {sum(1 for _ in out.rglob('*.png'))}")


if __name__ == "__main__":
    main()
