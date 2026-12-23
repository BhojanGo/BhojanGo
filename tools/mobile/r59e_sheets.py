"""R59E contact sheets: real captures tiled, at most 12 per sheet, each file name printed under its thumbnail.

    python tools/mobile/r59e_sheets.py [--root <screens root>] [--per 12] [--app customer] [--phase before]
Reads <root>/<app>/<device>/f<scale>/<phase>/*.png (not *.end.png) and writes
<root>/sheets/<app>_<device>_f<scale>_<phase>.png (or ..._<phase>_2.png, _3.png when there are more than 12).
A thumbnail whose screen has findings gets a red border. Nothing is composed but the tiling.
"""
from __future__ import annotations

import argparse
import json
import math
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__import__("os").environ.get("R60_ROOT", r"C:\Users\srini\OneDrive\Documents\BhojanGo\Claude outputs\review\r60\screens"))


def sheet(files: list[Path], out: Path) -> None:
    cols = 6 if len(files) > 6 else len(files)
    rows = math.ceil(len(files) / cols)
    th = 620
    tiles = []
    for p in files:
        im = Image.open(p).convert("RGB")
        w = int(im.width * th / im.height)
        tiles.append((p, im.resize((w, th))))
    cw = max(512 if any(t.width > t.height for _, t in tiles) else 0, max(t.width for _, t in tiles)) + 16
    label_h = 64
    img = Image.new("RGB", (cols * cw, rows * (th + label_h + 8)), "white")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 13)
    except OSError:
        font = ImageFont.load_default()
    for i, (p, t) in enumerate(tiles):
        x, y = (i % cols) * cw + 8, (i // cols) * (th + label_h + 8)
        f = p.with_suffix(".findings.json")
        bad = False
        if f.exists():
            j = json.loads(f.read_text(encoding="utf-8"))
            bad = any(j.get(k) for k in ("layout", "wording", "audit", "capture"))
        img.paste(t, (x, y))
        if bad:
            d.rectangle([x - 2, y - 2, x + t.width + 1, y + t.height + 1], outline="red", width=3)
        for k, line in enumerate(textwrap.wrap(p.stem, max(10, int(cw / 7.2)))[:4]):
            d.text((x, y + th + 4 + k * 15), line, fill="black", font=font)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--per", type=int, default=12)
    p.add_argument("--app")
    p.add_argument("--phase")
    a = p.parse_args()
    root = Path(a.root)
    made = []
    for d in sorted(root.glob("*/*/f*/*")):
        if not d.is_dir() or d.parts[-5] == "sheets":
            continue
        app, device, font, phase = d.parts[-4], d.parts[-3], d.parts[-2], d.parts[-1]
        if (a.app and app != a.app) or (a.phase and phase != a.phase):
            continue
        files = sorted(f for f in d.glob("*.png") if not f.name.endswith(".end.png"))
        if not files:
            continue
        chunks = [files[i:i + a.per] for i in range(0, len(files), a.per)]
        for n, chunk in enumerate(chunks, 1):
            out = root / "sheets" / f"{app}_{device}_{font}_{phase}{'' if n == 1 else f'_{n}'}.png"
            sheet(chunk, out)
            made.append(out.name)
    print(len(made), "sheets")


if __name__ == "__main__":
    main()
