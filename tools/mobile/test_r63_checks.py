"""R63: the checks that let 'ORDE…', a half-cut heading and a clipped card pass in R62."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import capture_check as cc  # noqa: E402

PKG = "com.bhojango.rider"


def dump(title_top: int, title_bottom: int, extra: str = "") -> ET.Element:
    return ET.fromstring(f"""<hierarchy><node package="{PKG}" resource-id="android:id/content" bounds="[0,0][1080,1900]">
      <node package="{PKG}" scrollable="true" bounds="[0,300][1080,1100]">
        <node package="{PKG}" text="Enter the 6-digit code" resource-id="" bounds="[60,{title_top}][1000,{title_bottom}]"/>
        <node package="{PKG}" text="Sent to +1 208" resource-id="" bounds="[60,500][1000,600]"/>{extra}
      </node></node></hierarchy>""")


def test_a_heading_cut_by_the_top_of_its_scroller_in_every_capture_fails() -> None:
    f = cc.never_whole([dump(250, 380), dump(250, 380)], PKG)
    assert [x["rule"] for x in f] == ["cut-off"] and "6-digit" in f[0]["node"] and "top" in f[0]["detail"]


def test_text_seen_whole_in_any_capture_was_only_scrolled_past() -> None:
    assert cc.never_whole([dump(250, 380), dump(320, 450)], PKG) == []


def test_a_row_at_the_fold_seen_whole_after_a_scroll_passes_and_one_never_seen_whole_fails() -> None:
    fold = '<node package="%s" text="Not done yet" resource-id="" bounds="[60,1050][1000,1150]"/>' % PKG
    moved = '<node package="%s" text="Not done yet" resource-id="" bounds="[60,800][1000,900]"/>' % PKG
    assert cc.never_whole([dump(320, 450, fold), dump(320, 450, moved)], PKG) == []
    assert [x["node"] for x in cc.never_whole([dump(320, 450, fold)], PKG)] == ["Not done yet"]


def test_a_label_cut_to_an_ellipsis_fails_unless_its_screen_allows_that_testid() -> None:
    log = "I ReactNativeJS: [truncated] rail-orders | Orders\nI ReactNativeJS: [truncated] kitchen-name | Spice Route Kitchen\nnoise"
    f = cc.truncated(log, ("kitchen-name",))
    assert [(x["rule"], x["node"]) for x in f] == [("truncated", "rail-orders")]
    assert cc.truncated("I ReactNativeJS: [truncated]  | Pay with UPI", ()) [0]["node"] == "Pay with UPI"
