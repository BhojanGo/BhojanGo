"""R59E layout check: reads a uiautomator hierarchy (the XML `uiautomator dump` writes) and reports what a person would
call a broken screen. Pure Python (stdlib); used by r59e_run.py on every screenshot, and unit-tested on recorded dumps.

    python tools/mobile/layout_check.py dump.xml --width 1080 --height 1920 --dpi 480 [--end] [--allow-ellipsis id,id]

Rules (each finding is {"rule", "node", "bounds", "detail"}):
  covered      a text or tappable node is under a sticky element drawn on top of it (a bottom button bar, tab bar, banner,
               header, floating pill), by more than COVER_MIN of its area. Judged on the END-of-scroll dump (--end): at the
               top of a scroller the content under a bar is simply below the fold, but at its end nothing may be left
               under a bar (the bottom padding = the bar's height + 16 dp). On a screen that does not scroll it is judged as is.
  hidden       a text or tappable node is entirely under a sticky element (the rider's step 5 behind the button).
  clipped      a text node whose bounds run past the screen edge or past a non-scrolling parent's bounds.
  overlap      two text or tappable nodes (neither containing the other) that intersect by more than OVERLAP_MIN of the smaller.
  small-target a tappable node under 48 x 48 dp.
  ellipsis     text that ends in "..." or the ellipsis character, unless its resource-id is in the allow list (names on cards).
A "sticky element" is a node that is not inside a scroller and that has text, a description, is tappable or is a bar by
id (tab-bar, bottom-bar, bag-pill, banners), drawn after (on top of) the node it covers.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET

COVER_MIN = 0.10      # share of a node's area under a sticky element that counts as covered
OVERLAP_MIN = 0.15    # share of the smaller node's area two nodes may share
TARGET_DP = 47.5
BAR_IDS = re.compile(r"(^|[-_])(tab-bar|bottom-bar|sticky|bag-pill|banner|test-banner|offline-bar|rail|cta-bar)([-_]|$)", re.I)
ELLIPSIS = re.compile(r"(\.\.\.|\u2026)\s*$")
SYSTEM_PKGS = ("com.android.systemui",)
_B = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


def bounds(n: ET.Element):
    m = _B.match(n.get("bounds", ""))
    return tuple(map(int, m.groups())) if m else None


def area(b) -> int:
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def inter(a, b) -> int:
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def label(n: ET.Element) -> str:
    return (n.get("text") or n.get("content-desc") or n.get("resource-id") or n.get("class") or "?")[:60]


class Item:
    __slots__ = ("el", "b", "order", "parent", "in_scroller", "text", "tappable", "rid")

    def __init__(self, el, b, order, parent, in_scroller):
        self.el, self.b, self.order, self.parent, self.in_scroller = el, b, order, parent, in_scroller
        self.text = bool((el.get("text") or "").strip())
        self.tappable = el.get("clickable") == "true"
        self.rid = el.get("resource-id", "").split("/")[-1]


def flatten(root: ET.Element):
    """Every visible node, in draw order (document order: a later node is drawn over an earlier one), with its parent chain."""
    items: list[Item] = []
    parents: dict[ET.Element, ET.Element | None] = {}

    def walk(el, parent, in_scroller):
        parents[el] = parent
        b = bounds(el) if el.tag == "node" else None
        scroller = in_scroller or el.get("scrollable") == "true"
        if b is not None and area(b) > 0:
            items.append(Item(el, b, len(items), parent, in_scroller))
        for c in el:
            walk(c, el, scroller)

    walk(root, None, False)
    return items, parents


def _ancestors(el, parents):
    while el is not None:
        el = parents.get(el)
        if el is not None:
            yield el


def is_sticky(it: Item) -> bool:
    if it.in_scroller or it.el.get("package") in SYSTEM_PKGS:
        return False
    return it.text or it.tappable or bool(it.el.get("content-desc")) or bool(BAR_IDS.search(it.rid))


def check(root: ET.Element, width: int, height: int, dpi: int, *, end: bool = True, allow_ellipsis: set[str] | None = None,
          scrolls: bool | None = None) -> list[dict]:
    """Findings for one dump. `end` = the dump was taken with every scroller at its end (or the screen does not scroll)."""
    allow_ellipsis = allow_ellipsis or set()
    dp = lambda px: px * 160 / dpi  # noqa: E731
    items, parents = flatten(root)
    found: list[dict] = []
    seen = set()

    def add(rule, it, detail="", dedupe=None):
        key = (rule, dedupe or it.el.get("bounds"), label(it.el))
        if key in seen:
            return
        seen.add(key)
        found.append({"rule": rule, "node": label(it.el), "bounds": it.el.get("bounds"), "detail": detail})

    app = [i for i in items if i.el.get("package") not in SYSTEM_PKGS]
    content = [i for i in app if (i.text or i.tappable) and (i.b[3] > 0 and i.b[1] < height and i.b[2] > 0 and i.b[0] < width)]
    stickies = [i for i in app if is_sticky(i)]

    for t in content:
        # a leaf that is only a wrapper for its own children is judged through the children
        tanc = set(_ancestors(t.el, parents))
        if not t.text and any((c.get("text") or "").strip() for c in t.el.iter("node") if c is not t.el) and not t.tappable:
            continue
        ta = area(t.b)
        covered = 0
        by = None
        for s in stickies:
            if s.order <= t.order or s.el in tanc or t.el in set(_ancestors(s.el, parents)):
                continue
            if s.in_scroller or not (t.in_scroller or BAR_IDS.search(s.rid)):
                continue  # two things on the same layer are an "overlap", not a "cover"
            c = inter(t.b, s.b)
            if c > covered:
                covered, by = c, s
        if by is not None and ta and covered / ta > COVER_MIN and (end or not t.in_scroller):
            if covered / ta >= 0.98:
                if end:
                    add("hidden", t, f"entirely under {label(by.el)}")
            elif end:
                add("covered", t, f"{covered * 100 // ta}% under {label(by.el)}")

        # clipped: past the screen edge, or past a non-scrolling parent
        if t.text:
            if t.b[0] < -1 or t.b[2] > width + 1:
                add("clipped", t, "runs past the screen edge")
            par = t.parent
            if par is not None and par.tag == "node" and bounds(par) and par.get("scrollable") != "true" and not t.in_scroller:
                pb = bounds(par)
                if pb and area(pb) and (t.b[2] > pb[2] + 2 or t.b[3] > pb[3] + 2 or t.b[0] < pb[0] - 2) and par.get("package") not in SYSTEM_PKGS \
                        and area(pb) < width * height * 0.9:
                    add("clipped", t, "runs past its container")
            if ELLIPSIS.search(t.el.get("text", "")) and t.rid not in allow_ellipsis and t.el.get("content-desc", "") not in allow_ellipsis:
                add("ellipsis", t, "text ends in an ellipsis")

        if t.tappable and (dp(t.b[2] - t.b[0]) < TARGET_DP or dp(t.b[3] - t.b[1]) < TARGET_DP) and t.b[1] < height:
            add("small-target", t, f"{dp(t.b[2] - t.b[0]):.0f}x{dp(t.b[3] - t.b[1]):.0f} dp")

    # overlap: two leaves (text or tappable) that share area and neither contains the other
    leaves = [i for i in content if i.text or (i.tappable and not any((c.get("text") or "").strip() for c in i.el.iter("node") if c is not i.el))]
    for i, a in enumerate(leaves):
        aanc = set(_ancestors(a.el, parents))
        for b in leaves[i + 1:]:
            if b.el in aanc or a.el in set(_ancestors(b.el, parents)):
                continue
            ov = inter(a.b, b.b)
            small = min(area(a.b), area(b.b))
            if small and ov / small > OVERLAP_MIN and ov > 16:
                # a sticky over scrolling content is "covered"/"hidden", not "overlap"
                if (a.in_scroller != b.in_scroller):
                    continue
                add("overlap", a, f"with {label(b.el)}", dedupe=a.el.get("bounds") + b.el.get("bounds"))
    return found


def load(path: str) -> ET.Element:
    return ET.parse(path).getroot()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("dump")
    p.add_argument("--width", type=int, required=True)
    p.add_argument("--height", type=int, required=True)
    p.add_argument("--dpi", type=int, required=True)
    p.add_argument("--end", action="store_true")
    p.add_argument("--allow-ellipsis", default="")
    a = p.parse_args()
    f = check(load(a.dump), a.width, a.height, a.dpi, end=a.end, allow_ellipsis=set(filter(None, a.allow_ellipsis.split(","))))
    print(json.dumps(f, ensure_ascii=False, indent=1))
    sys.exit(1 if f else 0)


if __name__ == "__main__":
    main()
