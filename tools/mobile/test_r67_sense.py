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
    waiting = tree(node("kitchens") + "</node>" + node("pane-empty") + "</node>")
    assert s.auto_selected(waiting, "customer", "home", "medium") == []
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
