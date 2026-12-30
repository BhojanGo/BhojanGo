"""Play-store screenshots from the store flows' raw captures (.github/workflows/app-screens.yml, suite=store).

Cuts the top band (status bar + the yellow "Test site" banner, which paints the status-bar area too) and fits each
capture to a size Play accepts:
  phone      exactly 1080 x 1920 (9:16): the phone renders at 1080 x PHONE_RENDER_HEIGHT, so what is left under the
             cut band is the app at that viewport; the few spare rows at the bottom (system bar ground, or the empty
             space under a full-screen takeover) go only if each is blank, never content; nothing is scaled
  tablet-*   an exact 9:16 or 16:9 canvas, padded with the screen's own edge colour; nothing is cut or scaled
Captures without the banner (full-screen modals, such as the new-order takeover) lose the status bar only.

    python tools/mobile/store_crop.py <out dir> <app> <phone|tablet-7in|tablet-10in> <status bar px>

Reads <out>/store/<app>/<device>/raw/<key>.png and writes <out>/store/<app>/<device>/NN-<key>.png in SHOTS' order.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

BANNERS = ((0xE8, 0xA9, 0x3C), (0x1B, 0x2C, 0x2F))  # packages/ui/tokens.js: color.kesarBright, dark.raised
TOLERANCE = 6
BAND_LIMIT = 0.15  # the band is never taller than this share of the screen
MAX_SIDE = 3840
PHONE = (1080, 1920)
PHONE_RENDER_HEIGHT = 2117  # tools/mobile/store-screens.sh: 1920 + status bar and banner (197 px at 420 dpi), no spare row
BLANK_SHARE = 0.9  # a row is blank when this share of its pixels is one colour (the system bar's handle is ~10 %)

# app -> device -> the captures that make its set, in listing order
SHOTS: dict[str, dict[str, list[str]]] = {
    "customer": {
        "phone": ["home-us", "menu-in", "options-in", "bill-in", "bill-us", "tracking-in"],
        "tablet-7in": ["home-us", "menu-in", "bill-us", "tracking-in"],  # R80: 600 dp opens the menu full width
        "tablet-10in": ["home-us", "menu-in", "bill-us"],
    },
    "partner": {
        "phone": ["new-order-in", "board-in", "ready-in", "menu-us", "payouts-us"],
        "tablet-7in": ["new-order-in", "board-in", "menu-us", "payouts-us"],  # R80: the new-order card fits on its side
        "tablet-10in": ["new-order-in", "board-in", "payouts-us"],
    },
    "rider": {
        "phone": ["online-in", "offer-in", "pickup-in", "dropoff-in", "earnings-us"],
        "tablet-7in": ["online-in", "offer-in", "earnings-us"],
        "tablet-10in": ["online-in", "offer-in", "earnings-us"],
    },
}


def _near(a: tuple, b: tuple) -> bool:
    return all(abs(x - y) <= TOLERANCE for x, y in zip(a[:3], b[:3]))


def band_height(img: Image.Image) -> int:
    """Height of the banner band: rows from the top whose pixels at both edges (x=2, x=w-3) keep the banner's colour.
    0: no banner on this capture."""
    img = img.convert("RGB")
    w, h = img.size
    px = img.load()
    for colour in BANNERS:
        y = 0
        while y < h and _near(px[2, y], colour) and _near(px[w - 3, y], colour):
            y += 1
        if y:
            if y > h * BAND_LIMIT:
                raise ValueError(f"banner-coloured band of {y} px on a {w}x{h} capture")
            return min(h - 1, y + 2)  # and the antialiased row or two under it
    return 0


def _pad(img: Image.Image, width: int, height: int) -> Image.Image:
    """img centred on a width x height canvas, each margin in the colour of the edge it continues."""
    w, h = img.size
    left, top = (width - w) // 2, (height - h) // 2
    px = img.load()
    canvas = Image.new("RGB", (width, height), px[2, h - 1])
    if top:
        canvas.paste(px[2, 0], (0, 0, width, top))
    if left:
        canvas.paste(px[0, h // 2], (0, top, left, top + h))
        canvas.paste(px[w - 1, h // 2], (left + w, top, width, top + h))
    canvas.paste(img, (left, top))
    return canvas


def _ground(img: Image.Image, y: int) -> tuple:
    """The colour most of row y has."""
    return max(img.crop((0, y, img.width, y + 1)).getcolors(img.width) or [(0, (0, 0, 0))])[1]


def _blank(img: Image.Image, y: int, ground: tuple) -> bool:
    """Row y is the ground colour (the last kept row's), bar a small mark such as the system bar's handle."""
    row = img.crop((0, y, img.width, y + 1)).getcolors(img.width) or []
    return sum(n for n, c in row if _near(c, ground)) >= BLANK_SHARE * img.width


def fit(img: Image.Image, device: str) -> Image.Image:
    img = img.convert("RGB")
    w, h = img.size
    if device == "phone":
        if (w, h) == PHONE:
            return img
        if w != PHONE[0] or h < PHONE[1]:
            raise ValueError(f"phone capture {w}x{h} after the cut: render at {PHONE[0]} x {PHONE_RENDER_HEIGHT}")
        ground = _ground(img, PHONE[1] - 1)
        bad = [y for y in range(PHONE[1], h) if not _blank(img, y, ground)]
        if bad:
            raise ValueError(f"phone capture {w}x{h}: rows {bad[0]}..{bad[-1]} under 1920 hold content (would be cut)")
        return img.crop((0, 0, *PHONE))
    a, b = (9, 16) if h >= w else (16, 9)
    k = max(-(-w // a), -(-h // b))
    out = _pad(img, a * k, b * k)
    if max(out.size) > MAX_SIDE:
        scale = MAX_SIDE // max(a, b)
        out = out.resize((a * scale, b * scale), Image.LANCZOS)
    if device == "tablet-10in" and min(out.size) < 1080:
        raise ValueError(f"10-inch screenshot {out.size} has a side under 1080 px")
    return out


def size_problem(w: int, h: int, device: str = "") -> str | None:
    """None when Play takes a w x h screenshot: exactly 9:16 or 16:9, each side 320..3840 px (10-inch: at least 1080)."""
    if w * 16 != h * 9 and w * 9 != h * 16:
        return f"{w}x{h} is not exactly 9:16 or 16:9"
    if min(w, h) < 320 or max(w, h) > MAX_SIDE:
        return f"{w}x{h} has a side outside 320..{MAX_SIDE} px"
    if device == "tablet-10in" and min(w, h) < 1080:
        return f"{w}x{h}: a 10-inch screenshot needs both sides at least 1080 px"
    return None


def process(raw: Image.Image, device: str, status_bar: int) -> Image.Image:
    cut = max(band_height(raw), status_bar)
    return fit(raw.crop((0, cut, raw.width, raw.height)), device)


def main(out: str, app: str, device: str, status_bar: str) -> int:
    base = Path(out) / "store" / app / device
    missing = []
    for n, key in enumerate(SHOTS[app][device], 1):
        source = base / "raw" / f"{key}.png"
        if not source.exists():
            missing.append(key)
            continue
        try:
            with Image.open(source) as raw:
                band = band_height(raw)
                shot = process(raw, device, int(status_bar))
            problem = size_problem(*shot.size, device)
            if problem:
                raise ValueError(problem)
        except ValueError as e:
            print(f"FAIL {app}/{device}/{key}: {e}")
            missing.append(key)
            continue
        shot.save(base / f"{n:02d}-{key}.png", optimize=True)
        print(f"{app}/{device}/{n:02d}-{key}.png {shot.width}x{shot.height} (top cut {max(band, int(status_bar))} px, "
              f"{'banner' if band else 'no banner'})")
    if missing:
        print(f"MISSING OR REFUSED {app}/{device}: {', '.join(missing)}")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:5]))
