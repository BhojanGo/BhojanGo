"""Unit tests for r67_sense.py (R67 basic-sense checks). Run: python -m pytest -q tools/mobile/test_r67_sense.py"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r67_sense as s  # noqa: E402

PKG = "com.bhojango.app"
TAB = (2560, 1600, 320)  # an 11" tablet on its side: expanded
PHONE = (1080, 2400, 420)


def tree(body: str) -> ET.Element:
    return ET.fromstring(f'<hierarchy><node package="{PKG}" bounds="[0,0][2560,1600]">{body}</node></hierarchy>')


def node(rid="", text="", bounds="[0,0][10,10]", **kw) -> str:
    extra = " ".join(f'{k}="{v}"' for k, v in kw.items())
    return f'<node resource-id="{rid}" text="{text}" package="{PKG}" bounds="{bounds}" {extra}>'


def rules(found):
    return [f["rule"] for f in found]


def test_navigation_and_progress_may_be_selected():
    r = tree(node("tab-home", selected="true") + node("", "Home", selected="true") + "</node></node>"
             + node("step-placed", selected="true") + "</node>" + node("where-address-0", selected="true") + "</node>")
    assert s.auto_selected(r, "customer", "orders", "expanded") == []


def test_a_card_chosen_for_the_user_is_flagged():
    r = tree(node("", "Banjara Dosa Co.", selected="true") + "</node>")
    assert rules(s.auto_selected(r, "customer", "home", "compact")) == ["auto-selected"]


def test_home_with_panes_never_opens_a_restaurant():
    opened = tree(node("kitchens") + "</node>" + node("kitchen-pane") + "</node>")
    assert rules(s.auto_selected(opened, "customer", "home", "expanded")) == ["auto-selected"]
    grid = tree(node("kitchens") + "</node>")
    assert s.auto_selected(grid, "customer", "home", "medium") == []
    assert s.auto_selected(opened, "customer", "home", "compact") == []  # a phone has no panes


def test_maps_report_pins_route_and_fit():
    good = tree(node("map-shows-dropoff-pickup-route-fit") + "</node>")
    assert s.map_state(good, "rider", "drive-offer") == []
    no_route = tree(node("map-shows-dropoff-pickup-fit") + "</node>")
    assert "route" in s.map_state(no_route, "rider", "drive-offer")[0]["detail"]
    after = tree(node("map-shows-home-kitchen-route-fit") + "</node>")
    assert "rider" in s.map_state(after, "customer", "tracking-picked-up")[0]["detail"]
    assert rules(s.map_state(tree(""), "customer", "tracking-ready")) == ["map"]
    assert s.map_state(tree(""), "customer", "orders") == []  # no map expected


def test_a_dash_is_not_a_value_unless_the_day_has_not_come():
    assert rules(s.dash_metric(tree(node("offer-time", "–") + "</node>"))) == ["dash-metric"]
    assert s.dash_metric(tree(node("bar-future-2026-12-27", "–") + "</node>")) == []
    assert s.dash_metric(tree(node("offer-time", "12 min") + "</node>")) == []


def scroller(items: int, bottom: int, extra="") -> str:
    kids = "".join(node(f"row{i}", "x", f"[0,{100 + i * 150}][1200,{100 + (i + 1) * 150 if i + 1 < items else bottom}]") + "</node>" for i in range(items))
    return node("list", bounds="[0,0][1200,1600]", scrollable="true") + node(bounds="[0,0][1200,1600]") + kids + extra + "</node></node>"


def test_an_expanded_pane_with_one_item_and_empty_space_is_sparse():
    assert rules(s.sparse_pane(tree(scroller(1, 300)), "restaurant", *TAB, PKG)) == ["sparse-pane"]
    assert s.sparse_pane(tree(scroller(4, 1500)), "restaurant", *TAB, PKG) == []
    assert s.sparse_pane(tree(scroller(1, 300)), "restaurant", *PHONE, PKG) == []  # not expanded
    assert s.sparse_pane(tree(scroller(1, 300)), "orders-empty", *TAB, PKG) == []  # an empty screen on purpose
    assert s.sparse_pane(tree(scroller(1, 300, node("cart-empty") + "</node>")), "restaurant", *TAB, PKG) == []


def test_broken_label_flags_a_one_word_tab_on_two_lines():
    def rail(earn_h):
        return (node("tab-drive", bounds="[0,100][200,200]") + node(text="Drive", bounds="[20,150][180,190]") + "</node></node>"
                + node("tab-earnings", bounds="[0,300][200,500]") + node(text="Earnings", bounds=f"[20,350][180,{350 + earn_h}]") + "</node></node>"
                + node("tab-account", bounds="[0,600][200,800]") + node(text="Account", bounds="[20,650][180,690]") + "</node></node>")
    assert "broken-label" in rules(s.broken_label(tree(rail(80))))  # "Earni / ngs": two lines
    assert s.broken_label(tree(rail(40))) == []  # all on one line
    # a two-word label on two lines is wrapping, not breaking
    two = node("column-ready", bounds="[0,0][200,200]") + node(text="Ready for pickup", bounds="[0,0][200,120]") + "</node></node>" \
        + node("column-new", bounds="[200,0][400,200]") + node(text="New", bounds="[200,0][400,60]") + "</node></node>"
    assert s.broken_label(tree(two)) == []
    # R80: the keyboard cuts the rail's last item: its half-height label (ending at the item's edge) is no measure of a line
    cut = (node("tab-home", bounds="[9,162][196,299]") + node(text="Home", bounds="[52,228][153,279]") + "</node></node>"
           + node("tab-search", bounds="[9,318][196,455]") + node(text="Search", bounds="[42,384][162,435]") + "</node></node>"
           + node("tab-orders", bounds="[9,474][196,565]") + node(text="Orders", bounds="[44,540][161,565]") + "</node></node>")
    assert s.broken_label(tree(cut)) == []


def test_wide_home_uses_a_grid():
    cards = node("kitchen-card-a") + "</node>" + node("kitchen-card-b") + "</node>"
    one = tree(node("kitchens") + cards + "</node>")
    assert rules(s.one_column(one, "customer", "home", "expanded")) == ["one-column"]
    grid = tree(node("kitchens") + node("kitchen-grid-3") + cards + "</node></node>")
    assert s.one_column(grid, "customer", "home", "expanded") == []
    assert s.one_column(one, "customer", "home", "compact") == []  # a phone: one column


def _phone(body: str) -> ET.Element:
    return ET.fromstring(f'<hierarchy><node package="{PKG}" bounds="[0,0][1080,2400]">{body}</node></hierarchy>')


def test_pins_must_be_in_the_open_map_on_a_phone():
    W, H = 1080, 2400
    base = node("route-map", bounds="[0,270][1080,2399]") + "</node>" + node("offer-sheet", bounds="[26,1400][1054,2316]") + "</node>"
    good = _phone(base + node("map-pin-pickup", bounds="[400,700][402,702]") + "</node>" + node("map-pin-dropoff", bounds="[700,1200][702,1202]") + "</node>")
    assert s.pins_in_view(good, "rider", "drive-offer", W, H, "compact") == []
    under = _phone(base + node("map-pin-pickup", bounds="[400,700][402,702]") + "</node>" + node("map-pin-dropoff", bounds="[700,1800][702,1802]") + "</node>")
    found = s.pins_in_view(under, "rider", "drive-offer", W, H, "compact")
    assert rules(found) == ["pin-hidden"] and "offer-sheet" in found[0]["detail"]
    out = _phone(base + node("map-pin-pickup-out", bounds="[400,270][402,272]") + "</node>" + node("map-pin-dropoff", bounds="[700,1200][702,1202]") + "</node>")
    assert "outside" in s.pins_in_view(out, "rider", "drive-offer", W, H, "compact")[0]["detail"]
    missing = _phone(base + node("map-pin-pickup", bounds="[400,700][402,702]") + "</node>")
    assert "dropoff" in s.pins_in_view(missing, "rider", "drive-offer", W, H, "compact")[0]["node"]
    credit = _phone(base + node("map-attribution", bounds="[300,650][1050,760]") + "</node>" + node("map-pin-pickup", bounds="[400,700][402,702]") + "</node>" + node("map-pin-dropoff", bounds="[700,1200][702,1202]") + "</node>")
    assert "map-attribution" in s.pins_in_view(credit, "rider", "drive-offer", W, H, "compact")[0]["detail"]
    assert s.pins_in_view(under, "rider", "drive-offer", W, H, "expanded") == []  # a tablet: the pane is beside the map
    assert s.pins_in_view(under, "customer", "tracking-picked-up-open", W, H, "compact") == []  # pulled up on purpose


def test_a_tiled_map_shows_its_credit_control_on_screen():
    W, H = 1080, 2400
    base = node("route-map", bounds="[0,270][1080,2399]") + "</node>" + node("offer-sheet", bounds="[26,1400][1054,2316]") + "</node>" + node("map-pin-pickup", bounds="[400,700][402,702]") + "</node>"
    good = _phone(base + node("map-attribution", bounds="[936,1256][1080,1400]") + "</node>")
    assert s.credit_shown(good, "drive-offer", W, H) == []
    assert "no credit" in s.credit_shown(_phone(base), "drive-offer", W, H)[0]["detail"]
    under = _phone(base + node("map-attribution", bounds="[936,1900][1080,2044]") + "</node>")
    assert "offer-sheet" in s.credit_shown(under, "drive-offer", W, H)[0]["detail"]
    off = _phone(base + node("map-attribution", bounds="[1100,1256][1244,1400]") + "</node>")
    assert "outside" in s.credit_shown(off, "drive-offer", W, H)[0]["detail"]
    assert s.credit_shown(_phone(base), "tracking-picked-up-open", W, H) == []
    no_tiles = _phone(node("route-map", bounds="[0,270][1080,2399]") + "</node>")
    assert s.credit_shown(no_tiles, "drive-offer", W, H) == []
