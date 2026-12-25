"""R64: the focused field (and the submit button) wholly above the keyboard, or the screen fails."""
import xml.etree.ElementTree as ET

import capture_check as cc

KB = [("keyboard", (0, 1400, 1080, 2400))]


def tree(nodes: str) -> ET.Element:
    return ET.fromstring(f'<hierarchy><node class="android.widget.FrameLayout" package="p" bounds="[0,0][1080,2400]">'
                         f'<node class="android.widget.ScrollView" scrollable="true" package="p" bounds="[0,100][1080,2300]">{nodes}</node></node></hierarchy>')


CODE = ('<node class="android.view.ViewGroup" content-desc="The 6-digit code" package="p" bounds="[{t0}][{t1}]"/>'
        '<node class="android.widget.EditText" focused="true" content-desc="The 6-digit code" package="p" bounds="[40,300][41,301]"/>'
        '<node class="android.widget.Button" resource-id="verify" package="p" bounds="[{v0}][{v1}]"/>')


def test_r63_rider_code_boxes_under_the_keyboard_fail():
    root = tree(CODE.format(t0="40,1450", t1="1040,1600", v0="40,1650", v1="1040,1800"))
    found = cc.focused_visible(root, KB, 1080, 2400, 420, "p")
    assert [f["rule"] for f in found] == ["focused-hidden", "focused-hidden"]
    assert "under the keyboard" in found[0]["detail"] and "submit" in found[1]["detail"]


def test_boxes_and_verify_above_the_keyboard_pass():
    root = tree(CODE.format(t0="40,900", t1="1040,1050", v0="40,1100", v1="1040,1250"))
    assert cc.focused_visible(root, KB, 1080, 2400, 420, "p") == []


def test_field_cut_by_the_scroller_top_fails():
    root = tree('<node class="android.widget.EditText" focused="true" resource-id="phone" package="p" bounds="[40,100][1040,130]"/>')
    found = cc.focused_visible(root, KB, 1080, 2400, 420, "p")
    assert found and "scrolled out of view" in found[0]["detail"]


def test_keyboard_up_with_no_focused_field_on_screen_fails():
    root = tree('<node class="android.widget.TextView" text="Sign in" package="p" bounds="[40,200][1040,260]"/>')
    assert cc.focused_visible(root, KB, 1080, 2400, 420, "p")[0]["detail"].startswith("the keyboard is up")


def test_no_keyboard_no_finding():
    root = tree('<node class="android.widget.EditText" resource-id="phone" package="p" bounds="[40,2000][1040,2300]"/>')
    assert cc.focused_visible(root, [], 1080, 2400, 420, "p") == []
