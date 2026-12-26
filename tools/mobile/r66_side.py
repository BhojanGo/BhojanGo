"""R66 side-by-side sheets: per app and screen, small phone | Pixel 8 Pro | tablet, drawn at one scale (1 px per dp) so the
difference in size and layout shows at a glance.

    python tools/mobile/r66_side.py --root <merged legs root> [--font 1.0] [--devices small,pro,tab]
Reads <root>/<app>/<device>/f<font>/after/<app>_<screen>_<device>_f<font>_<market>_<lang>.png (English; the first market found)
and writes <root>/side/<app>_<screen>.png. A screen missing on a device gets an empty panel saying so. A panel whose screen had
findings is framed red. Nothing is composed but the tiling.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DPI = {"small": 480, "pixel7": 420, "pro": 489, "fold": 420, "foldl": 420, "tab8": 280, "tab8l": 280, "tab": 320, "tabp": 320}
LABEL = {"small": "small phone 360 dp", "pixel7": "Pixel 7", "pro": "Pixel 8 Pro", "fold": "foldable", "foldl": "foldable, on its side",
         "tab8": '8" tablet', "tab8l": '8" tablet, on its side', "tab": '11" tablet, on its side', "tabp": '11" tablet'}


def font(size: int):
    for f in ("DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    p.add_argument("--font", default="1.0")
    p.add_argument("--devices", default="small,pro,tab")
    a = p.parse_args()
    root = Path(a.root)
    devs = a.devices.split(",")
    pat = re.compile(rf"^(?P<app>[a-z]+)_(?P<screen>.+)_(?P<dev>[a-z0-9]+)_f{re.escape(a.font)}_(?P<market>us|in)_en\.png$")
    shots: dict[tuple, dict] = {}
    for png in root.glob(f"*/*/f{a.font}/after/*.png"):
        m = pat.match(png.name)
        if not m or m["dev"] not in devs or png.parts[-4] != m["dev"]:
            continue
        shots.setdefault((m["app"], m["screen"]), {}).setdefault(m["dev"], png)
    out = root / "side"
    out.mkdir(parents=True, exist_ok=True)
    head, pad = 56, 24
    big, small = font(28), font(20)
    n = 0
    for (app, screen), by in sorted(shots.items()):
        panels = []
        for dev in devs:
            png = by.get(dev)
            if png is None:
                panels.append((dev, None, False))
                continue
            im = Image.open(png).convert("RGB")
            k = 160 / DPI.get(dev, 420)  # 1 px per dp
            im = im.resize((round(im.width * k), round(im.height * k)))
            f = png.parent / (png.stem + ".findings.json")
            bad = False
            if f.exists():
                d = json.loads(f.read_text(encoding="utf-8"))
                bad = any(d.get(x) for x in ("layout", "wording", "capture", "audit"))
            panels.append((dev, im, bad))
        hmax = max((im.height for _d, im, _b in panels if im), default=400)
        width = sum((im.width if im else 360) for _d, im, _b in panels) + pad * (len(panels) + 1)
        sheet = Image.new("RGB", (width, hmax + head * 2 + pad), "white")
        dr = ImageDraw.Draw(sheet)
        dr.text((pad, 12), f"{app} · {screen} · text {a.font}", fill="black", font=big)
        x = pad
        for dev, im, bad in panels:
            w = im.width if im else 360
            dr.text((x, head + 4), LABEL.get(dev, dev), fill="black", font=small)
            y = head * 2
            if im:
                sheet.paste(im, (x, y))
                dr.rectangle((x - 2, y - 2, x + im.width + 1, y + im.height + 1), outline="red" if bad else "#9aa", width=3 if bad else 1)
            else:
                dr.rectangle((x, y, x + w, y + 200), outline="#ccc")
                dr.text((x + 12, y + 90), "not captured on this device", fill="#666", font=small)
            x += w + pad
        sheet.save(out / f"{app}_{screen}.png", optimize=True)
        n += 1
    print(f"side-by-side sheets: {n} in {out}")


if __name__ == "__main__":
    main()
