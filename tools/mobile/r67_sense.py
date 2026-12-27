"""R67: basic-sense checks on every captured screen (r59e_run.snap calls check()). Each returns findings like the other checks.

  auto-selected  (a) nothing is chosen that the customer didn't choose: a node marked selected must be navigation (a tab, the
                 rail, the menu's category tabs), a control's current option (sign-in way, delivery or pickup), a finished
                 tracking step or the saved delivery address. On the customer's home with two panes (medium and expanded) the
                 right pane is the "Pick a restaurant" state (pane-empty), never a kitchen opened for them (kitchen-pane).
  map            (b) the offer and tracking maps report what they drew (a test id "map-shows-<pins>-route-fit", see
                 packages/mobile-core/src/mapfit.ts): the expected pins laid out, a route line, every place in view.
  dash-metric    (c) no value shown as a bare dash ("–") where the fixture has the data. A day that hasn't come yet on the
                 earnings chart (bar-future-*) is not data.
  sparse-pane    (d) on an expanded window no pane's main content (a scroller at least a third of the window wide) holds fewer
                 than 2 items while more than half of it is left empty. An empty state on purpose (a screen named *-empty or
                 *-error-*, the home's pane-empty) is what it should be.
  broken-label   a one-word navigation label (a tab, the rail, the board's column tabs) broken over two lines ("Earni ngs",
                 "PAYOU TS") while its siblings stand on one: R67's own runs passed the layout checks with every rail label
                 at text 1.3 and 2.0 broken that way.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")

# (a) what may be marked selected without the user's tap: navigation, a control's current option, progress, a saved choice
# (the partner board's column tabs and the menu editor's category tabs are section tabs: one is always the one shown)
SELECTABLE = re.compile(r"^(tab-|rail-|nav-|menu-tab-|way-|how-|step-|language-|where-address-|segment|cuisine-|column-|category-)")
# (b) what each map must show: the pins (the map's own names), a route, everything in view
MAPS: dict[tuple[str, str], set[str]] = {
    ("rider", "drive-offer"): {"pickup", "dropoff", "route", "fit"},
    ("customer", "tracking-accepted"): {"kitchen", "rider", "route", "fit"},
    ("customer", "tracking-preparing"): {"kitchen", "rider", "route", "fit"},
    ("customer", "tracking-ready"): {"kitchen", "rider", "route", "fit"},
    ("customer", "tracking-picked-up"): {"rider", "home", "route", "fit"},
}
DASHES = {"–", "—", "-", "--", "–:–"}
NOT_DATA = re.compile(r"^bar-future-")
SPARSE_SHARE = 0.5  # more than this share of a pane left empty ...
SPARSE_ITEMS = 2  # ... with fewer than this many items in it


def _box(n: ET.Element):
    m = BOUNDS.match(n.get("bounds", ""))
    return tuple(int(x) for x in m.groups()) if m else None


def _rid(n: ET.Element) -> str:
    return (n.get("resource-id") or "").split("/")[-1]


def _f(rule: str, node: str, detail: str, bounds=None) -> dict:
    return {"rule": rule, "node": node, "bounds": bounds, "detail": detail}


def window_class(W: int, dpi: int) -> str:
    w = W * 160 / dpi
    return "expanded" if w >= 840 else "medium" if w >= 600 else "compact"


def auto_selected(root: ET.Element, app: str, screen: str, cls: str) -> list[dict]:
    out: list[dict] = []
    parents = {c: p for p in root.iter() for c in p}

    def allowed(n: ET.Element) -> bool:
        while n is not None:  # a selected tab's own icon and label inherit its state
            if SELECTABLE.match(_rid(n)):
                return True
            n = parents.get(n)
        return False

    for n in root.iter("node"):
        if n.get("selected") == "true" and not allowed(n):
            label = n.get("text") or n.get("content-desc") or _rid(n) or n.get("class", "")
            out.append(_f("auto-selected", label[:60], "marked chosen though the user chose nothing on this screen", n.get("bounds")))
    if app == "customer" and screen == "home" and cls != "compact":
        ids = {_rid(n) for n in root.iter("node")}
        if "kitchen-pane" in ids:
            out.append(_f("auto-selected", "kitchen-pane", "the home opened a restaurant's menu nobody tapped"))
        elif "pane-empty" not in ids and "kitchens" in ids:
            out.append(_f("auto-selected", "pane-empty", "two panes but no 'Pick a restaurant' state on the right"))
    # an outer node and its children are one finding
    seen, uniq = set(), []
    for f in out:
        if f["node"] not in seen:
            seen.add(f["node"])
            uniq.append(f)
    return uniq[:3]


def map_state(root: ET.Element, app: str, screen: str) -> list[dict]:
    want = MAPS.get((app, screen))
    if not want:
        return []
    ids = [_rid(n) for n in root.iter("node") if _rid(n).startswith("map-shows")]
    if not ids:
        return [_f("map", screen, "no map report (map-shows-*): the map did not render")]
    got = set(ids[0].split("-")[2:])
    lost = sorted(want - got)
    return [_f("map", ids[0], "the map is missing: " + ", ".join(lost))] if lost else []


def dash_metric(root: ET.Element) -> list[dict]:
    out = []
    for n in root.iter("node"):
        t = (n.get("text") or "").strip()
        if t in DASHES and not NOT_DATA.match(_rid(n)):
            out.append(_f("dash-metric", _rid(n) or t, "a value shown as a dash where the data exists", n.get("bounds")))
    return out[:3]


def _items(scroller: ET.Element) -> list[ET.Element]:
    kids = [c for c in scroller if c.tag == "node"]
    while len(kids) == 1 and len([c for c in kids[0] if c.tag == "node"]) > 0:  # a ScrollView's one content container
        kids = [c for c in kids[0] if c.tag == "node"]
    return kids


def sparse_pane(root: ET.Element, screen: str, W: int, H: int, dpi: int, pkg: str) -> list[dict]:
    if window_class(W, dpi) != "expanded" or re.search(r"(-empty|-error-)", screen):
        return []
    dp = dpi / 160
    out = []
    for n in root.iter("node"):
        if n.get("scrollable") != "true" or n.get("package") != pkg or n.get("class", "").endswith("HorizontalScrollView"):
            continue
        b = _box(n)
        if not b or (b[2] - b[0]) < W / 3 or (b[3] - b[1]) < 200 * dp:
            continue
        items = [c for c in _items(n) if (bb := _box(c)) and (bb[3] - bb[1]) >= 24 * dp and (bb[2] - bb[0]) >= 48 * dp]
        if not items or any(_rid(d).endswith("empty") for d in n.iter("node")):  # an empty state on purpose (cart-empty, pane-empty)
            continue
        bottom = max(_box(c)[3] for c in items)
        empty = (b[3] - min(bottom, b[3])) / max(1, b[3] - b[1])
        if len(items) < SPARSE_ITEMS and empty > SPARSE_SHARE:
            out.append(_f("sparse-pane", _rid(n) or "scroller", f"{len(items)} item in a pane {round(empty * 100)}% empty", n.get("bounds")))
    return out[:2]


NAV_LABEL = re.compile(r"^(tab-|rail-|column-)")


def broken_label(root: ET.Element) -> list[dict]:
    """A one-word label at least 1.5 times as tall as the shortest label of its kind on the screen: its word was broken."""
    heights: dict[str, int] = {}
    for n in root.iter("node"):
        if not NAV_LABEL.match(_rid(n)):
            continue
        for c in n.iter("node"):
            t, b = (c.get("text") or "").strip(), _box(c)
            if t and b and not t.isdigit():
                heights[t] = b[3] - b[1]
    if len(heights) < 2:
        return []
    line = min(heights.values())
    if line <= 20:  # a label scrolled almost out of sight is no measure of a line
        return []
    return [_f("broken-label", t, f"a one-word label on {h / line:.1f} lines") for t, h in heights.items()
            if " " not in t and h > 1.5 * line][:3]


def check(root: ET.Element, app: str, screen: str, W: int, H: int, dpi: int, pkg: str) -> list[dict]:
    cls = window_class(W, dpi)
    return (auto_selected(root, app, screen, cls) + map_state(root, app, screen) + dash_metric(root)
            + sparse_pane(root, screen, W, H, dpi, pkg) + broken_label(root))
