"""R59E layout check: reads a uiautomator hierarchy (the XML `uiautomator dump` writes) and reports what a person would
call a broken screen. Pure Python (stdlib); used by r59e_run.py on every screenshot, and unit-tested on recorded dumps.

    python tools/mobile/layout_check.py dump.xml --width 1080 --height 1920 --dpi 480 [--mode top|end|static]

Rules (each finding is {"rule", "node", "bounds", "detail"}):
  covered      a text or tappable node is under a sticky element drawn on top of it, by more than COVER_MIN of its area.
               Footers (a bottom button bar, tab bar, floating pill: the sticky's centre is in the lower half) are judged on the
               END-of-scroll dump (mode "end": at the end nothing may be left under a bar, i.e. bottom padding = its height + 16 dp);
               headers and banners (upper half) on the TOP dump (mode "top": content must start below them). A screen that does not
               scroll is judged as is (mode "static", both).
  hidden       a text or tappable node is entirely under a sticky element (the rider's step 5 behind the button).
  clipped      a text node whose bounds run past the screen edge or past a non-scrolling parent's bounds, or whose box is
               squeezed to no height by a non-scrolling parent.
  overlap      two text or tappable nodes (neither containing the other) that intersect by more than OVERLAP_MIN of the smaller.
  small-target a tappable node under 48 x 48 dp.
  under-system-ui  (R59F) a tappable, or a sticky footer, whose area is under the system navigation bar or the open keyboard by more
               than COVER_MIN; the nav bar and the keyboard are sticky regions too. (Scrolling rows under the keyboard at the top
               of a scroller are fine: only the end of the scroll and non-scrolling nodes are judged.)
  input-covered (R59F) a text field (EditText) with a later-drawn text or tappable node over it (a floating tab bar above the
               keyboard over "What are you craving?").
  (An ellipsized one-liner cannot be seen here: the tree holds the whole string. Those are caught by the human review of the
   screenshot; allow_ellipsis in screens.json lists where one line with an ellipsis is the design.)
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
IME_RE = re.compile(r"inputmethod|\.keyboard|\.ime\b", re.I)  # the soft keyboard's own window (Gboard, AOSP latin)
_B = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


def bounds(n: ET.Element):
    m = _B.match(n.get("bounds", ""))
    return tuple(map(int, m.groups())) if m else None


def bounds_str(s: str):
    """R63: "[x0,y0][x1,y1]" as a box (a finding's bounds)."""
    m = re.match(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", s or "")
    return tuple(map(int, m.groups())) if m else (0, 0, 0, 0)


def area(b) -> int:
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def inter(a, b) -> int:
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def label(n: ET.Element) -> str:
    return (n.get("text") or n.get("content-desc") or n.get("resource-id") or n.get("class") or "?")[:60]


class Item:
    __slots__ = ("el", "b", "order", "parent", "in_scroller", "text", "tappable", "rid", "sb")

    def __init__(self, el, b, order, parent, in_scroller, sb=None):
        self.el, self.b, self.order, self.parent, self.in_scroller = el, b, order, parent, in_scroller
        self.sb = sb  # the bounds of the nearest scroller around it (a row cut by its edge is a scrolled-out row, not a small target)
        self.text = bool((el.get("text") or "").strip())
        self.tappable = el.get("clickable") == "true"
        self.rid = el.get("resource-id", "").split("/")[-1]


def flatten(root: ET.Element):
    """Every visible node, in draw order (document order: a later node is drawn over an earlier one), with its parent chain."""
    items: list[Item] = []
    parents: dict[ET.Element, ET.Element | None] = {}

    def walk(el, parent, in_scroller, sb):
        parents[el] = parent
        b = bounds(el) if el.tag == "node" else None
        scroller = in_scroller or el.get("scrollable") == "true"
        if b is not None and area(b) > 0:
            items.append(Item(el, b, len(items), parent, in_scroller, sb))
        nsb = b if (el.get("scrollable") == "true" and b is not None) else sb
        for c in el:
            walk(c, el, scroller, nsb)

    walk(root, None, False, None)
    return items, parents


def _ancestors(el, parents):
    while el is not None:
        el = parents.get(el)
        if el is not None:
            yield el


NAV_MAX_DP = 64  # the tallest system navigation bar there is (a tablet's taskbar); a taller frame is dumpsys reporting the physical display, not the resized one


def system_regions_from_dumpsys(window_dump: str, ime_dump: str, width: int, height: int, dpi: int | None = None):
    """[(name, bounds)] of the system navigation bar and the open soft keyboard. uiautomator's dump holds only the app's own window,
    so the harness reads them from `dumpsys window` and `dumpsys input_method` and passes them to check(regions=...).
    Android 11+: the visible InsetsSource frames (type=navigationBars, type=ime; the keyboard's own touchable region is taller than
    the keyboard on Android 15). Android 10: the NavigationBar window's frame, and mInputShown with the keyboard's touchable region."""
    out = []
    box = r"frame=\[(\d+),(\d+)\]\[(\d+),(\d+)\][^\n]*?visible=true"
    nav = re.search(r"type=navigationBars " + box, window_dump)
    if nav:
        l, t, r, b = map(int, nav.groups())
        if r - l >= width * 0.5 and b - t > 0:
            if b != height and b > 0:  # R61: after `wm size` dumpsys still reports the frame in the physical display's pixels (1080x2400 on a 1344x2992 Pixel 8 Pro): rescale to the screen as it is now
                nh = round((b - t) * height / b)
                l, r, t, b = 0, width, height - nh, height
            if dpi:  # R61: after `wm size`/`wm density` (Pixel 8 Pro, tablets) dumpsys can report a frame in the old display's pixels: clamp it
                t = max(t, b - round(NAV_MAX_DP * dpi / 160))
            out.append(("navigation bar", (l, t, r, b)))
    else:
        m = re.search(r"Window\{[0-9a-f]+ u0 NavigationBar\d*\}:\s*\n\s*Frames:[^\n]*\n\s*mFrame=\[(\d+),(\d+)\]\[(\d+),(\d+)\]", window_dump)
        if m:
            l, t, r, b = map(int, m.groups())
            if b - t < height * 0.2 and r - l >= width * 0.5 and b >= height - 2:
                out.append(("navigation bar", (l, t, r, b)))
    if re.search(r"mInputShown=true", ime_dump):
        ime = re.search(r"type=ime " + box, window_dump)
        k = re.search(r"touchableRegion=SkRegion\(\((\d+),(\d+),(\d+),(\d+)\)\)", ime_dump)
        if ime:
            l, t, r, b = map(int, ime.groups())
            out.append(("keyboard", (l, t, r, min(b, height))))
        elif k:
            l, t, r, b = map(int, k.groups())
            out.append(("keyboard", (l, t, r, min(b, height))))
    return out


MAP_CREDIT = re.compile(r"^\u00a9|OpenStreetMap|OpenMapTiles")


def is_sticky(it: Item) -> bool:
    if MAP_CREDIT.search(it.el.get("text") or ""):
        return False  # the map library's credit line sits in the map layer under a sheet: it covers nothing
    if it.in_scroller or it.el.get("package") in SYSTEM_PKGS or IME_RE.search(it.el.get("package", "")):
        return False
    return it.text or it.tappable or bool(it.el.get("content-desc")) or bool(BAR_IDS.search(it.rid))


def _shown(it):
    """An item's box cut to its nearest scroller (what the screen can show of it); None when nothing of it shows."""
    b = it.b
    if it.sb is None:
        return b
    c = (max(b[0], it.sb[0]), max(b[1], it.sb[1]), min(b[2], it.sb[2]), min(b[3], it.sb[3]))
    return c if c[2] > c[0] and c[3] > c[1] else None


def _sliver(b, dpi: int) -> bool:
    """R67: a row scrolled almost out of its scroller shows a sliver at the edge (2 px of the licence row at the end of the
    onboarding list, the next row a pixel over it by rounding): too little of it shows to overlap anything."""
    return min(b[2] - b[0], b[3] - b[1]) < 4 * dpi / 160


def check(root: ET.Element, width: int, height: int, dpi: int, *, mode: str = "static", allow_ellipsis: set[str] | None = None,
          must_show: list[str] | None = None, regions: list | None = None) -> list[dict]:
    """Findings for one dump. mode: "top" (a scroller at its start: headers and banners must not cover content), "end" (every scroller at
    its end: footers must not), "static" (the screen does not scroll: both)."""
    allow_ellipsis = allow_ellipsis or set()
    strip_logbox(root)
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

    # the app's own window (below the status bar, above the nav bar): a node cut by its edge is a scroller's partly visible row
    views = [bounds(n) for n in root.iter("node") if n.get("resource-id") == "android:id/content" and bounds(n)]
    v_top, v_bottom = (min(b[1] for b in views), max(b[3] for b in views)) if views else (0, height)
    app = [i for i in items if i.el.get("package") not in SYSTEM_PKGS and not IME_RE.search(i.el.get("package", ""))]
    regions = regions or []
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
            if not s.text and all(abs(x - y) <= 2 for x, y in zip(s.b, t.b)):
                continue  # R61: a wrapper with exactly the text's own box and no text of its own (the offline bar's live-region view) is the text's frame, not a cover
            if not s.text and t.sb is not None and s.b[0] <= t.sb[0] and s.b[1] <= t.sb[1] and s.b[2] >= t.sb[2] and s.b[3] >= t.sb[3]:
                continue  # R68: a card with no text of its own around the whole scroller is the scroller's frame (the rider's offer card on a tablet, listed after its list), not a cover
            # R66: only what the scroller shows of the row: a line scrolled past the scroller's foot is not under a footer drawn
            # below the scroller (the code screen's "Resend" line and its Verify bar, on the foldable at text 1.3)
            shown = _shown(t) if not s.in_scroller else t.b
            c = inter(shown, s.b) if shown else 0
            if c > covered:
                covered, by = c, s
        if by is not None and ta and covered / ta > COVER_MIN:
            footer = (by.b[1] + by.b[3]) / 2 > v_top + (v_bottom - v_top) / 2
            if mode == "static" or (mode == "end" and footer) or (mode == "top" and not footer):
                if covered / ta >= 0.98:
                    add("hidden", t, f"entirely under {label(by.el)}")
                else:
                    add("covered", t, f"{covered * 100 // ta}% under {label(by.el)}")

        # clipped: past the screen edge, or past a non-scrolling parent
        if t.text:
            if t.b[0] < -1 or t.b[2] > width + 1:
                add("clipped", t, "runs past the screen edge")
            par = t.parent
            # R63: inside a scroller too (a card in a scrolling page that cuts its own text at the bottom)
            if par is not None and par.tag == "node" and bounds(par) and par.get("scrollable") != "true":
                pb = bounds(par)
                # R66: a row that straddles its scroller's edge: uiautomator cuts the row's box at the edge but not its text's, so the
                # text looks past its row. That cut is the scroll edge (judged by the end-of-scroll and never-whole checks), not a clip.
                # R67: the same across a sideways scroller (a category chip cut at the chip row's right edge)
                at_edge = t.sb is not None and (t.b[3] > t.sb[3] + 2 or t.b[1] < t.sb[1] - 2 or pb[3] >= t.sb[3] - 2 or pb[1] <= t.sb[1] + 2
                                                or (t.b[2] > t.sb[2] + 2 and pb[2] >= t.sb[2] - 2) or (t.b[0] < t.sb[0] - 2 and pb[0] <= t.sb[0] + 2))
                if pb and area(pb) and (t.b[2] > pb[2] + 2 or t.b[3] > pb[3] + 2 or t.b[0] < pb[0] - 2) and par.get("package") not in SYSTEM_PKGS \
                        and area(pb) < width * height * 0.9 and not at_edge:
                    add("clipped", t, "runs past its container")

        inside_big_tap = any(a.get("clickable") == "true" and (bounds(a) is not None) and dp(bounds(a)[2] - bounds(a)[0]) >= TARGET_DP
                             and dp(bounds(a)[3] - bounds(a)[1]) >= TARGET_DP for a in _ancestors(t.el, parents))
        # a node that is only partly on screen (cut by the window's edge, a scroller's edge or a bar over it) shows less than its size
        whole = t.b[0] >= 0 and t.b[2] <= width and t.b[1] >= v_top and t.b[3] <= v_bottom and not any(
            s.order > t.order and not s.in_scroller and inter(t.b, s.b) > 0 and s.el not in tanc and t.el not in set(_ancestors(s.el, parents)) for s in stickies)
        # a chip peeking in at the edge of a scrolling row is only partly shown
        sc = next((bounds(a) for a in _ancestors(t.el, parents) if a.get("scrollable") == "true" and bounds(a)), None)
        if sc and (t.b[0] <= sc[0] + 2 or t.b[2] >= sc[2] - 2 or t.b[1] <= sc[1] + 2 or t.b[3] >= sc[3] - 2):
            whole = False
        if t.tappable and whole and not inside_big_tap and t.el.get("content-desc") not in IGNORE_SMALL and t.el.get("class") not in SYSTEM_CONTROLS \
                and (dp(t.b[2] - t.b[0]) < TARGET_DP or dp(t.b[3] - t.b[1]) < TARGET_DP):
            add("small-target", t, f"{dp(t.b[2] - t.b[0]):.0f}x{dp(t.b[3] - t.b[1]):.0f} dp")

    # under-system-ui: the navigation bar and the keyboard are sticky regions that nothing tappable may sit under
    for t in app:
        if not (t.tappable or t.text) or not regions:
            continue
        if t.in_scroller and mode == "top":
            continue  # a row of a scroller below the fold is under the keyboard by design; the end of the scroll is judged
        for name, rb in regions:
            ov = inter(t.b, rb)
            if area(t.b) and ov / area(t.b) > COVER_MIN and t.b[3] > t.b[1]:
                add("under-system-ui", t, f"{ov * 100 // area(t.b)}% under the {name}")
                break

    # input-covered: a text field with something drawn over it
    for t in app:
        if t.el.get("class") != "android.widget.EditText":
            continue
        if t.in_scroller and mode == "top":
            continue  # a field below the fold at the top of a scroller scrolls out from under the bar; the end of the scroll is judged
        for o in app:
            if o.order <= t.order or o.el in set(_ancestors(t.el, parents)) or t.el in set(_ancestors(o.el, parents)):
                continue
            if not (o.text or o.tappable or BAR_IDS.search(o.rid)):
                continue
            ob = o.b
            if o.sb is not None and not (t.sb is not None and t.sb == o.sb):
                # R66: a row of a list scrolled under its scroller's top edge reports its whole text box, above the list too: only what
                # the scroller shows can be drawn over a field outside it (the search field above a two-column list on a foldable)
                ob = (max(ob[0], o.sb[0]), max(ob[1], o.sb[1]), min(ob[2], o.sb[2]), min(ob[3], o.sb[3]))
                if ob[2] <= ob[0] or ob[3] <= ob[1]:
                    continue
            ov = inter(t.b, ob)
            if area(ob) and ov / area(ob) > 0.95:
                continue  # a control inside the field itself (the password field's Show button)
            if area(t.b) and ov / area(t.b) > COVER_MIN:
                add("input-covered", t, f"{ov * 100 // area(t.b)}% under {label(o.el)}")
                break

    # screens that name what the first view must show (rider onboarding: the current step) fail if it is missing or under a bar
    if mode in ("top", "static"):
        for pat in must_show or []:
            # "rid:<regex>" names a resource-id (language-proof: the words are the rider's language, the ids are not)
            hits = [i for i in content if re.search(pat[4:], i.rid)] if pat.startswith("rid:") else [i for i in content if i.text and re.search(pat, i.el.get("text") or "")]
            if not hits:
                found.append({"rule": "not-visible", "node": pat, "bounds": "", "detail": "not on the first view"})
                continue
            for t in hits:
                hidden = t.b[1] < v_top or t.b[3] > v_bottom or any(
                    s.order > t.order and not s.in_scroller and inter(t.b, s.b) > 0 and s.el not in set(_ancestors(t.el, parents)) and t.el not in set(_ancestors(s.el, parents)) for s in stickies)
                if hidden:
                    add("not-visible", t, "under a bar or cut off on the first view")

    # collapsed: text whose box has been squeezed to nothing (bottom above top) is cut off by its container
    for el in root.iter("node"):
        b = bounds(el)
        if b and (el.get("text") or "").strip() and b[3] < b[1] and b[2] > b[0] and v_top <= b[1] < v_bottom and el.get("package") not in SYSTEM_PKGS:
            if any(a.get("scrollable") == "true" for a in _ancestors(el, parents)):
                continue  # below or above the fold of a scroller: scrolled out, not cut
            add("clipped", Item(el, b, -1, None, False), "squeezed to no height (cut off by its container)")

    # overlap: two leaves (text or tappable) that share area and neither contains the other
    leaves = [i for i in content if i.text or (i.tappable and not any((c.get("text") or "").strip() for c in i.el.iter("node") if c is not i.el))]
    for i, a in enumerate(leaves):
        aanc = set(_ancestors(a.el, parents))
        for b in leaves[i + 1:]:
            if b.el in aanc or a.el in set(_ancestors(b.el, parents)):
                continue
            if (a.b[0] >= b.b[0] - 2 and a.b[1] >= b.b[1] - 2 and a.b[2] <= b.b[2] + 2 and a.b[3] <= b.b[3] + 2) or \
               (b.b[0] >= a.b[0] - 2 and b.b[1] >= a.b[1] - 2 and b.b[2] <= a.b[2] + 2 and b.b[3] <= a.b[3] + 2):
                continue  # one sits inside the other (a heart on a card's photo): nested by design
            # R66: what each shows: a row scrolled past its scroller's edge reports its whole text box (a card's rating "over" the row
            # above it at the end of a list); only the parts inside the scroller can overlap
            ab, bb = _shown(a), _shown(b)
            if ab is None or bb is None or _sliver(ab, dpi) or _sliver(bb, dpi):
                continue
            ov = inter(ab, bb)
            small = min(area(ab), area(bb))
            if small and ov / small >= 0.85 and max(area(ab), area(bb)) >= 3 * small:
                continue  # R60: a small control inside a much bigger box, its touch area a few pixels over the edge (Show in the password field)
            if small and ov / small > OVERLAP_MIN and ov > 16:
                # a sticky over scrolling content is "covered"/"hidden", not "overlap"
                if (a.in_scroller != b.in_scroller):
                    continue
                add("overlap", a, f"with {label(b.el)}", dedupe=a.el.get("bounds") + b.el.get("bounds"))
    # two tappables that share area and are not parent and child (a button sliding over a field), icon buttons on a card excepted
    taps = [i for i in content if i.tappable]
    for i, a in enumerate(taps):
        aanc = set(_ancestors(a.el, parents))
        for b in taps[i + 1:]:
            if b.el in aanc or a.el in set(_ancestors(b.el, parents)):
                continue
            small_b = a if area(a.b) <= area(b.b) else b
            if max(small_b.b[2] - small_b.b[0], small_b.b[3] - small_b.b[1]) <= 56 * dpi / 160:
                continue  # an icon-sized control on a card or photo
            if max(area(a.b), area(b.b)) > 0.4 * width * height:
                continue  # a map or a photo under the controls that float over it
            # R66: what each shows inside its scroller (a field scrolled up under the sign-in band reports its whole box)
            ab_, bb_ = _shown(a), _shown(b)
            if ab_ is None or bb_ is None or _sliver(ab_, dpi) or _sliver(bb_, dpi):
                continue
            ov, small = inter(ab_, bb_), min(area(a.b), area(b.b))
            if small and ov / small >= 0.85 and max(area(a.b), area(b.b)) >= 2 * small:
                continue  # R60: a button that lives inside a field (Show in the password field), at large text as tall as the field itself
            if small and ov / small > 0.3 and ov > 16 and a.in_scroller == b.in_scroller:
                add("overlap", a, f"with {label(b.el)}", dedupe=a.el.get("bounds") + b.el.get("bounds"))
    return found


LOGBOX = re.compile(r"^(\d+|!|\u26a0\ufe0f?|Warning|Error|Log)(,|:) ")
SYSTEM_CONTROLS = {"android.widget.Switch", "android.widget.CheckBox", "android.widget.RadioButton"}  # platform-sized
IGNORE_SMALL = {"The 6-digit code"}  # the one-time-code field: an invisible full-width input row behind the digit boxes


def must_show_for(app: str, screen: str) -> list[str]:
    """The texts screens.json says the first view of this screen must show."""
    import pathlib
    inv = json.loads((pathlib.Path(__file__).with_name("screens.json")).read_text(encoding="utf-8"))
    for sc in inv["apps"].get(app, {}).get("screens", []):
        if sc.get("id") == screen:
            return sc.get("must_show", [])
    return []


def strip_logbox(root: ET.Element) -> int:
    """A debug build draws React Native's LogBox toast over the app (a warning, e.g. a missing notification sound). It is not
    the app's screen: remove it (and what it covers) from the tree. Returns how many nodes were removed."""
    toast = None
    for n in root.iter("node"):
        if LOGBOX.match(n.get("content-desc", "") or n.get("text", "")):
            toast = bounds(n)
            break
    if not toast:
        return 0
    gone = 0
    for parent in list(root.iter()):
        for c in list(parent):
            b = bounds(c) if c.tag == "node" else None
            if b and b[0] >= toast[0] - 2 and b[2] <= toast[2] + 2 and b[1] >= toast[1] - 2 and b[3] <= toast[3] + 2:
                parent.remove(c)
                gone += 1
    return gone


def load(path: str) -> ET.Element:
    return ET.parse(path).getroot()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("dump")
    p.add_argument("--width", type=int, required=True)
    p.add_argument("--height", type=int, required=True)
    p.add_argument("--dpi", type=int, required=True)
    p.add_argument("--mode", choices=["top", "end", "static"], default="static")
    p.add_argument("--allow-ellipsis", default="")
    a = p.parse_args()
    f = check(load(a.dump), a.width, a.height, a.dpi, mode=a.mode, allow_ellipsis=set(filter(None, a.allow_ellipsis.split(","))))
    print(json.dumps(f, ensure_ascii=False, indent=1))
    sys.exit(1 if f else 0)


if __name__ == "__main__":
    main()
