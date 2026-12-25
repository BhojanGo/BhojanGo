"""R64: the iOS page source becomes the tree the checkers read (ios_matrix.convert), and the iOS leg plan."""
import json
import os

os.environ.setdefault("IOS_BUNDLE", "com.bhojango.rider")
os.environ.setdefault("IOS_DEVICE", json.dumps({"scale": 2, "top": 20, "bottom": 0, "w": 375, "h": 667}))

import capture_check as cc  # noqa: E402
import ios_matrix as im  # noqa: E402
import r60_matrix as rm  # noqa: E402

SRC = """<?xml version="1.0" encoding="UTF-8"?><AppiumAUT>
<XCUIElementTypeApplication type="XCUIElementTypeApplication" name="Rider" label="Rider" enabled="true" visible="true" x="0" y="0" width="375" height="667">
 <XCUIElementTypeWindow type="XCUIElementTypeWindow" enabled="true" visible="true" x="0" y="0" width="375" height="667">
  <XCUIElementTypeScrollView type="XCUIElementTypeScrollView" enabled="true" visible="true" x="0" y="60" width="375" height="300">
   <XCUIElementTypeStaticText type="XCUIElementTypeStaticText" name="Enter the code" label="Enter the code" enabled="true" visible="true" x="20" y="70" width="300" height="40"/>
   <XCUIElementTypeOther type="XCUIElementTypeOther" name="The 6-digit code" label="The 6-digit code" enabled="true" visible="true" x="20" y="330" width="335" height="70"/>
   <XCUIElementTypeTextField type="XCUIElementTypeTextField" name="code" label="The 6-digit code" value="" enabled="true" visible="false" x="20" y="330" width="1" height="1"/>
   <XCUIElementTypeButton type="XCUIElementTypeButton" name="verify" label="Verify" enabled="true" visible="true" x="20" y="420" width="335" height="56"/>
  </XCUIElementTypeScrollView>
 </XCUIElementTypeWindow>
 <XCUIElementTypeKeyboard type="XCUIElementTypeKeyboard" enabled="true" visible="true" x="0" y="376" width="375" height="291"/>
</XCUIElementTypeApplication></AppiumAUT>"""


def test_convert_maps_ids_text_fields_bounds_and_the_keyboard():
    root, kb = im.convert(SRC, active=(20, 330, 21, 331))
    assert kb == (0, 376, 375, 667)
    n = {x.get("resource-id") or x.get("text"): x for x in root.iter("node")}
    assert n["Enter the code"].get("class") == "android.widget.TextView" and n["Enter the code"].get("bounds") == "[40,140][640,220]"
    code = n["code"]
    assert code.get("class") == "android.widget.EditText" and code.get("focused") == "true"
    # clipped to the scroll view (60..360 pt), like Android's dump: the boxes show only their top 30 pt
    boxes = next(x for x in root.iter("node") if x.get("content-desc") == "The 6-digit code" and x.get("class") != "android.widget.EditText")
    assert boxes.get("bounds") == "[40,660][710,720]"
    assert "verify" not in n  # wholly below the scroll view: not on the screen
    assert root.find(".//node[@scrollable='true']") is not None


def test_the_r63_case_fails_on_ios_too():
    root, kb = im.convert(SRC, active=(20, 330, 21, 331))
    regions = [("keyboard", tuple(im._px(v) for v in kb))]
    found = cc.focused_visible(root, regions, 750, 1334, 320, "com.bhojango.rider")
    assert found and found[0]["rule"] == "focused-hidden"


def test_a_button_label_is_its_text_too():
    src = SRC.replace('y="420"', 'y="200"')
    root, _ = im.convert(src)
    btn = next(x for x in root.iter("node") if x.get("resource-id") == "verify")
    assert btn.get("clickable") == "true" and btn.get("content-desc") == "Verify"
    assert [c.get("text") for c in btn] == ["Verify"]


def test_ios_plan_covers_every_device_text_size_market_and_language():
    legs = rm.ios_legs(["customer", "rider", "partner"], ["1.0", "1.3", "2.0"], ["us", "in"], "all")
    assert len(legs) == 3 * 3 * 3 * 2 + 2 * 3 * 2 + 1 + 3 * 4
    assert {lg["device"] for lg in legs if lg["app"] == "partner"} >= {"ipad", "ipadp"}
    assert not any(lg["device"].startswith("ipad") for lg in legs if lg["app"] == "rider")
    jobs = rm.ios_pack(legs, 8)
    assert sum(len(j["legs"]) for j in jobs) == len(legs)
    assert sorted(j["app"] for j in jobs if j["checks"]) == ["customer", "partner", "rider"]


def test_ios_wording():
    import xml.etree.ElementTree as ET
    root = ET.fromstring('<hierarchy><node text="Google Pay" bounds="[0,0][10,10]"/></hierarchy>')
    assert cc.ios_wording(root, "account-payments", "us")[0]["rule"] == "ios-wording"
    assert any(f["rule"] == "apple-pay" for f in cc.ios_wording(root, "account-payments", "us"))


def test_stopping_android_chrome_never_stops_our_app(monkeypatch):
    calls = []
    monkeypatch.setattr(im, "simctl", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setenv("IOS_UDID", "U")
    im.sh("U", "am force-stop com.android.chrome")
    assert calls == []
    im.sh("U", f"am force-stop {im.BUNDLE}")
    assert calls and calls[0][0] == "terminate"


def test_split_legs_balances_two_simulators():
    import ios_job
    legs = [{"fonts": "1.0", "screens": "-", "name": f"l{i}"} for i in range(5)] + [{"fonts": "1.0", "screens": "home", "name": "short"}]
    groups = ios_job.split_legs(legs, 2)
    assert len(groups) == 2
    assert sorted(i for g in groups for i, _ in g) == list(range(6))  # every leg once, its index kept (fixture phone numbers)
    assert abs(len(groups[0]) - len(groups[1])) <= 2
    assert ios_job.split_legs(legs[:1], 2) == [[(0, legs[0])]]  # one leg: one simulator


def test_keyboard_bar_is_not_app_content():
    import ios_matrix as m
    src = ('<XCUIElementTypeApplication type="XCUIElementTypeApplication" x="0" y="0" width="393" height="852">'
           '<XCUIElementTypeWindow type="XCUIElementTypeWindow" x="0" y="0" width="393" height="852">'
           '<XCUIElementTypeTextField type="XCUIElementTypeTextField" name="phone" label="" value="" x="20" y="300" width="353" height="44" visible="true"/>'
           '</XCUIElementTypeWindow>'
           '<XCUIElementTypeWindow type="XCUIElementTypeWindow" x="0" y="0" width="393" height="852">'
           '<XCUIElementTypeKeyboard type="XCUIElementTypeKeyboard" x="0" y="561" width="393" height="222" visible="true"/>'
           '<XCUIElementTypeButton type="XCUIElementTypeButton" name="dictation" label="Dictate" x="316" y="783" width="69" height="69" visible="true"/>'
           '</XCUIElementTypeWindow></XCUIElementTypeApplication>')
    root, kb = m.convert(src)
    ids = {n.get("resource-id") for n in root.iter("node")}
    assert "phone" in ids and "dictation" not in ids
    assert kb == (0, 561, 393, 783)


def test_button_under_keyboard_stays_in_tree():
    import ios_matrix as m
    src = ('<XCUIElementTypeApplication type="XCUIElementTypeApplication" x="0" y="0" width="393" height="852">'
           '<XCUIElementTypeWindow type="XCUIElementTypeWindow" x="0" y="0" width="393" height="852">'
           '<XCUIElementTypeTextField type="XCUIElementTypeTextField" name="phone" label="" value="" x="20" y="460" width="353" height="44" visible="true"/>'
           '<XCUIElementTypeButton type="XCUIElementTypeButton" name="send-code" label="Send code" x="20" y="520" width="353" height="56" visible="false"/>'
           '</XCUIElementTypeWindow>'
           '<XCUIElementTypeWindow type="XCUIElementTypeWindow" x="0" y="0" width="393" height="852">'
           '<XCUIElementTypeKeyboard type="XCUIElementTypeKeyboard" x="0" y="545" width="393" height="238" visible="true"/>'
           '</XCUIElementTypeWindow></XCUIElementTypeApplication>')
    root, kb = m.convert(src)
    assert "send-code" in {n.get("resource-id") for n in root.iter("node")}
