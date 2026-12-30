"""Fails when a store screenshot isn't a size Google Play takes: exactly 9:16 or 16:9, each side 320..3840 px
(a 10-inch tablet shot, in a folder named tablet-10in: both sides at least 1080). Raw captures (raw/) are skipped.

    python tools/mobile/store_size_check.py <file or folder> [...]

Prints one line per screenshot and exits 1 if any fails (or none was found). The store pipeline runs it on its
output (.github/workflows/app-screens.yml, suite=store); run it on a listing folder before an upload.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from store_crop import size_problem  # noqa: E402

DEVICES = ("phone", "tablet-7in", "tablet-10in")  # the screenshot folders, in the pipeline and in a listing


def shots(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for p in map(Path, paths):
        if p.is_file():
            found.append(p)
            continue
        found += [f for f in p.rglob("*.png") if f.parent.name in DEVICES and "raw" not in f.parts]
    return sorted(set(found))


def main(paths: list[str]) -> int:
    files = shots(paths)
    if not files:
        print("FAIL no screenshots found")
        return 1
    bad = 0
    for f in files:
        with Image.open(f) as im:
            w, h = im.size
        device = "tablet-10in" if "tablet-10in" in f.parts else ""
        problem = size_problem(w, h, device)
        ratio = "9:16" if w * 16 == h * 9 else "16:9" if w * 9 == h * 16 else "-"
        print(f"{'FAIL' if problem else 'OK  '} {w}x{h} {ratio:>4}  {f}" + (f"  ({problem})" if problem else ""))
        bad += bool(problem)
    print(f"{len(files) - bad} of {len(files)} screenshots OK")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["."]))
