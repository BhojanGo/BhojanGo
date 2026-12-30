"""R67: basic-sense checks on every captured screen (r59e_run.snap calls check()). Each returns findings like the other checks.

  auto-selected  (a) nothing is chosen that the customer didn't choose: a node marked selected must be navigation (a tab, the
                 rail, the menu's category tabs), a control's current option (sign-in way, delivery or pickup), a finished
                 tracking step or the saved delivery address. The customer's home on a medium or expanded window never opens
                 a kitchen's menu nobody tapped (kitchen-pane).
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
  one-column     R68: the customer's home on an expanded window shows its kitchens in a grid of 2-3 columns until one is tapped
                 (kitchen-grid-<n>), never one column with the rest of the window blank.
  pin-hidden     R68: on a phone, a map state (the offer, tracking, the drive screen) shows every expected pin inside the open map:
                 each pin's spot (map-pin-<name>, from packages/mobile-core/src/ui/map-pins.tsx) inside the map, inside the
                 window and not under the sheet, the offer card, the status pills or the map's credit, by their bounds. A state with the
                 sheet pulled up (*-open) covers the map on purpose.
  credit-hidden  R69: every map with tiles (it reports map-pin-*) shows its compact credit control (map-attribution, the "i" in
                 its corner) inside the map and the window, not under a card; any window class.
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
    if app == "customer" and screen in ("home", "home-kitchens") and cls != "compact":
        ids = {_rid(n) for n in root.iter("node")}
        if "kitchen-pane" in ids:
            out.append(_f("auto-selected", "kitchen-pane", "the home opened a restaurant's menu nobody tapped"))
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
        item = _box(n)
        for c in n.iter("node"):
            t, b = (c.get("text") or "").strip(), _box(c)
            # R80: a label that ends at its item's own edge is cut off (the keyboard over the side rail's last item, 8in tablet on
            # its side): half a line is no measure of a line, and made the whole labels above it read as two lines
            if t and b and not t.isdigit() and not (item and b[3] >= item[3]):
                heights[t] = b[3] - b[1]
    if len(heights) < 2:
        return []
    line = min(heights.values())
    if line <= 20:  # a label scrolled almost out of sight is no measure of a line
        return []
    return [_f("broken-label", t, f"a one-word label on {h / line:.1f} lines") for t, h in heights.items()
            if " " not in t and h > 1.5 * line][:3]


def one_column(root: ET.Element, app: str, screen: str, cls: str) -> list[dict]:
    if app != "customer" or screen not in ("home", "home-kitchens") or cls != "expanded":
        return []
    ids = [_rid(n) for n in root.iter("node")]
    cards = sum(1 for i in ids if i.startswith("kitchen-card-"))
    if "kitchens" in ids and cards >= 2 and not any(i.startswith("kitchen-grid-") for i in ids):
        return [_f("one-column", "kitchens", f"{cards} kitchens in one column across a wide window")]
    return []


MAP_IDS = ("route-map", "track-map", "live-map")
PIN = re.compile(r"^map-pin-([a-z]+)(-out)?$")
PIN_NAMES = {"kitchen", "home", "rider", "pickup", "dropoff", "me"}
COVERS = re.compile(r"^(offer-sheet|drive-panel|track-sheet|status-online|status-offline|today-total|map-attribution)$")


def pins_in_view(root: ET.Element, app: str, screen: str, W: int, H: int, cls: str) -> list[dict]:
    if cls != "compact" or screen.endswith("-open") or ((app, screen) not in MAPS and (app, screen) != ("rider", "drive")):
        return []
    nodes = list(root.iter("node"))
    maps = [b for n in nodes if _rid(n) in MAP_IDS and (b := _box(n))]
    if not maps:
        return []  # no map at all: map_state says so
    mb = maps[0]
    want = (MAPS.get((app, screen)) or set()) & PIN_NAMES
    covers = [(_rid(n), b) for n in nodes if COVERS.match(_rid(n)) and (b := _box(n))]
    seen: dict[str, tuple[int, int, bool]] = {}
    for n in nodes:
        m, b = PIN.match(_rid(n)), _box(n)
        if m and b and m.group(1) in PIN_NAMES:
            seen[m.group(1)] = ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2, bool(m.group(2)))
    out = [_f("pin-hidden", name, "the pin's spot is not reported (map-pin-*): the map never said what it shows") for name in sorted(want - set(seen))]
    for name, (x, y, off) in sorted(seen.items()):
        if want and name not in want:
            continue  # a pin this state doesn't promise (the partner far from an offer's stops)
        if off or not (mb[0] <= x <= mb[2] and mb[1] <= y <= mb[3]) or not (0 <= x <= W and 0 <= y <= H):
            out.append(_f("pin-hidden", name, "the pin is outside the map's view", f"[{x},{y}][{x},{y}]"))
            continue
        under = next((rid for rid, b in covers if b[0] <= x <= b[2] and b[1] <= y <= b[3]), None)
        if under:
            out.append(_f("pin-hidden", name, f"the pin is under {under}", f"[{x},{y}][{x},{y}]"))
    return out[:3]


def credit_shown(root: ET.Element, screen: str, W: int, H: int) -> list[dict]:
    """R69: a map with tiles (it reports its pins: map-pin-*) shows its credit control (map-attribution) inside the map and on the
    screen, not under a card. Pulled-up sheets (*-open) cover the map on purpose."""
    if screen.endswith("-open"):
        return []
    nodes = list(root.iter("node"))
    if not any(PIN.match(_rid(n)) for n in nodes):
        return []
    maps = [b for n in nodes if _rid(n) in MAP_IDS and (b := _box(n))]
    credit = next((b for n in nodes if _rid(n) == "map-attribution" and (b := _box(n))), None)
    if not maps:
        return []
    if not credit:
        return [_f("credit-hidden", "map-attribution", "the map shows no credit control")]
    mb, (x, y) = maps[0], ((credit[0] + credit[2]) // 2, (credit[1] + credit[3]) // 2)
    if not (mb[0] <= x <= mb[2] and mb[1] <= y <= mb[3]) or not (0 <= x <= W and 0 <= y <= H):
        return [_f("credit-hidden", "map-attribution", "the credit control is outside the map or the screen", f"[{x},{y}][{x},{y}]")]
    under = next((_rid(n) for n in nodes if COVERS.match(_rid(n)) and _rid(n) != "map-attribution" and (b := _box(n))
                  and b[0] <= x <= b[2] and b[1] <= y <= b[3]), None)
    if under:
        return [_f("credit-hidden", "map-attribution", f"the credit control is under {under}", f"[{x},{y}][{x},{y}]")]
    return []


def check(root: ET.Element, app: str, screen: str, W: int, H: int, dpi: int, pkg: str) -> list[dict]:
    cls = window_class(W, dpi)
    return (auto_selected(root, app, screen, cls) + map_state(root, app, screen) + dash_metric(root)
            + sparse_pane(root, screen, W, H, dpi, pkg) + broken_label(root) + one_column(root, app, screen, cls)
            + pins_in_view(root, app, screen, W, H, cls) + credit_shown(root, screen, W, H))
