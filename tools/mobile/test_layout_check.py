"""Unit tests for layout_check.py and market_wording.py. Run: python -m unittest tools/mobile/test_layout_check.py

The dumps in fixtures/ are uiautomator dumps recorded from the running apps (the rider's onboarding screen before and
after the R59E fix, on the 360x640 phone at text 1.0; text and phone numbers are QA seed data); the small ones below are
built by hand to pin one rule each.
"""
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import layout_check as lc  # noqa: E402
import market_wording as mw  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
W, H, DPI = 1080, 1920, 480  # 360x640 dp


def node(b, text="", rid="", clickable=False, scrollable=False, desc="", pkg="com.bhojango.rider", kids=""):
    x1, y1, x2, y2 = b
    return (f'<node text="{text}" resource-id="{rid}" content-desc="{desc}" clickable="{str(clickable).lower()}" '
            f'scrollable="{str(scrollable).lower()}" package="{pkg}" bounds="[{x1},{y1}][{x2},{y2}]">{kids}</node>')


def tree(*kids):
    return ET.fromstring(f'<hierarchy>{node((0, 0, W, H), kids="".join(kids))}</hierarchy>')


def rules(findings):
    return sorted({f["rule"] for f in findings})


class Layout(unittest.TestCase):
    def test_a_chip_cut_at_a_sideways_scrollers_edge_is_not_clipped(self):
        # R67: the third category chip straddles the chip row's right edge: its button is cut there, its text is not
        chip = node((800, 1021, 900, 1163), desc="", clickable=True, kids=node((800, 1033, 1000, 1149), "Snacks · 4"))
        row = node((100, 1013, 900, 1170), scrollable=True, kids=node((100, 1021, 760, 1163), "Bakery · 4", clickable=True) + chip)
        self.assertNotIn("clipped", rules(lc.check(tree(row), W, H, DPI, mode="static")))
        # a chip whose text runs past its own button inside the row (not at the edge) is still clipped
        chip = node((500, 1021, 600, 1163), desc="", clickable=True, kids=node((500, 1033, 700, 1149), "Snacks · 4"))
        row = node((100, 1013, 900, 1170), scrollable=True, kids=chip)
        self.assertIn("clipped", rules(lc.check(tree(row), W, H, DPI, mode="static")))

    def test_a_row_scrolled_to_a_sliver_does_not_overlap_the_next(self):
        # R67: at the end of a list the row above shows 2 px at the scroller's top, the next row starts a pixel inside it
        rows = node((0, 187, W, 189), desc="Driver's license, Verified", clickable=True) + node((0, 188, W, 344), desc="Payout account, Set up", clickable=True)
        scroller = node((0, 187, W, 1400), scrollable=True, kids=rows)
        self.assertNotIn("overlap", rules(lc.check(tree(scroller), W, H, DPI, mode="end")))
        # a real overlap of two rows still counts
        rows = node((0, 200, W, 400), desc="Driver's license, Verified", clickable=True) + node((0, 300, W, 500), desc="Payout account, Set up", clickable=True)
        self.assertIn("overlap", rules(lc.check(tree(node((0, 187, W, 1400), scrollable=True, kids=rows)), W, H, DPI, mode="end")))

    def test_sticky_button_over_the_end_of_a_list_is_covered_and_hides_the_last_step(self):
        scroller = node((0, 100, W, H), scrollable=True, kids=node((0, 600, W, 800), "Vehicle insurance", clickable=True)
                        + node((0, 1700, W, 1900), "Background check"))
        bar = node((0, 1650, W, H), "Upload insurance", clickable=True)
        f = lc.check(tree(scroller, bar), W, H, DPI, mode="end")
        self.assertIn("hidden", rules(f))
        self.assertTrue(any(x["node"] == "Background check" for x in f))

    def test_a_partly_covered_step_is_covered(self):
        scroller = node((0, 100, W, H), scrollable=True, kids=node((0, 1500, W, 1800), "Step four", clickable=True))
        bar = node((0, 1700, W, H), "Upload insurance", clickable=True)
        f = lc.check(tree(scroller, bar), W, H, DPI, mode="end")
        self.assertEqual(rules(f), ["covered"])

    def test_content_ending_above_the_bar_is_clean_and_the_top_state_may_run_under_it(self):
        scroller = node((0, 100, W, H), scrollable=True, kids=node((0, 1300, W, 1500), "Step five"))
        bar = node((0, 1650, W, H), "Upload insurance", clickable=True)
        self.assertEqual(lc.check(tree(scroller, bar), W, H, DPI, mode="end"), [])
        below = node((0, 100, W, H), scrollable=True, kids=node((0, 1700, W, 1900), "Step six"))
        self.assertEqual(lc.check(tree(below, bar), W, H, DPI, mode="top"), [])  # below the fold at the top of the scroller

    def test_show_button_a_few_pixels_over_the_password_field_edge_is_not_an_overlap(self):
        field = node((53, 1334, 1028, 1481), "Password", clickable=True)
        show = node((900, 1370, 1030, 1490), "Show", clickable=True)  # its touch box runs 9 px under the field's border
        self.assertNotIn("overlap", rules(lc.check(tree(field, show), W, H, DPI, mode="static")))

    def test_two_labels_of_similar_size_that_share_a_corner_still_overlap(self):
        a = node((100, 500, 600, 600), "Delivery fee")
        b = node((400, 540, 900, 640), "Tip")
        self.assertIn("overlap", rules(lc.check(tree(a, b), W, H, DPI, mode="static")))

    def test_tab_bar_covers_the_last_card(self):
        scroller = node((0, 0, W, H), scrollable=True, kids=node((40, 1700, W - 40, 1900), "Last kitchen", clickable=True))
        bar = node((0, 1750, W, H), rid="tab-bar", clickable=False, kids=node((0, 1750, 360, H), "Home", clickable=True))
        self.assertIn("covered", rules(lc.check(tree(scroller, bar), W, H, DPI, mode="end")))

    def test_text_past_the_screen_edge_is_clipped(self):
        self.assertEqual(rules(lc.check(tree(node((100, 300, W + 80, 400), "A long heading that runs off")), W, H, DPI)), ["clipped"])

    def test_text_taller_than_its_box_is_clipped(self):
        box = node((40, 300, 600, 400), kids=node((40, 300, 600, 520), "Two lines in a one line box"))
        self.assertIn("clipped", rules(lc.check(tree(box), W, H, DPI)))

    def test_two_texts_on_top_of_each_other_overlap(self):
        f = lc.check(tree(node((40, 300, 600, 400), "Price"), node((300, 320, 800, 420), "Name")), W, H, DPI)
        self.assertEqual(rules(f), ["overlap"])

    def test_a_row_of_separate_texts_is_clean(self):
        self.assertEqual(lc.check(tree(node((40, 300, 500, 400), "Name"), node((520, 300, 900, 400), "Price")), W, H, DPI), [])

    def test_small_targets(self):
        f = lc.check(tree(node((40, 300, 140, 400), "x", clickable=True)), W, H, DPI)  # 33 dp
        self.assertEqual(rules(f), ["small-target"])
        self.assertEqual(lc.check(tree(node((40, 300, 200, 460), "ok", clickable=True)), W, H, DPI), [])  # 53 dp

    def test_a_header_over_the_first_row_is_covered_at_the_top_only(self):
        scroller = node((0, 0, W, H), scrollable=True, kids=node((0, 100, W, 300), "First row", clickable=True))
        header = node((0, 0, W, 220), "Page title")
        self.assertEqual(rules(lc.check(tree(scroller, header), W, H, DPI, mode="top")), ["covered"])
        self.assertEqual(lc.check(tree(scroller, header), W, H, DPI, mode="end"), [])

    def test_a_heart_on_a_card_photo_is_nested_not_an_overlap(self):
        card = node((40, 300, W - 40, 900), "Bench Fried Chicken", clickable=True)
        heart = node((W - 220, 320, W - 60, 480), "Save Bench Fried Chicken", clickable=True)
        self.assertEqual(lc.check(tree(card, heart), W, H, DPI), [])

    def test_the_hidden_code_field_and_system_switches_are_not_small_targets(self):
        t = tree(node((60, 693, 1020, 729), desc="The 6-digit code", clickable=True))
        self.assertEqual(lc.check(t, W, H, DPI), [])

    def test_a_react_native_logbox_toast_is_not_the_apps_screen(self):
        toast = node((30, 1559, 1050, 1701), desc="!, expo-notifications: Custom sound", clickable=True, kids=node((200, 1600, 900, 1660), "expo-notifications: Custom sound"))
        scroller = node((0, 0, W, H), scrollable=True, kids=node((0, 1500, W, 1650), "A row"))
        self.assertEqual(lc.check(tree(scroller, toast), W, H, DPI, mode="end"), [])

    def test_a_logbox_toast_with_a_count_prefix_is_not_the_apps_screen(self):
        toast = node((30, 1559, 1050, 1701), desc="2, expo-notifications: Custom sound", clickable=True, kids=node((200, 1600, 900, 1660), "expo-notifications: Custom sound"))
        scroller = node((0, 0, W, H), scrollable=True, kids=node((0, 1500, W, 1650), "A row"))
        self.assertEqual(lc.check(tree(scroller, toast), W, H, DPI, mode="end"), [])

    def test_recorded_code_screen_with_the_button_over_the_digit_boxes_overlaps(self):
        f = lc.check(lc.load(str(FIX / "rider_code_button_over_boxes.xml")), W, H, DPI, mode="static")
        self.assertIn("overlap", {x["rule"] for x in f})

    def test_system_ui_is_ignored(self):
        bar = node((0, 1800, W, H), "12:00", pkg="com.android.systemui", clickable=True)
        self.assertEqual(lc.check(tree(node((0, 1700, W, 1900), "Last row"), bar), W, H, DPI), [])

    def test_recorded_onboarding_before_fails_and_after_passes(self):
        # the first view on the small phone (text 1.0): before, the sticky button hid the current step; after, it is above the button
        self.assertTrue(lc.must_show_for("rider", "onboarding"))
        show = ["Vehicle insurance", "Needed now"]  # the recorded dumps are of the state where the insurance step was the current one
        for name, expect in (("rider_onboarding_before_top.xml", True), ("rider_onboarding_after_top.xml", False)):
            p = FIX / name
            if not p.exists():
                self.skipTest(f"{name} not recorded yet")
            f = [x for x in lc.check(lc.load(str(p)), W, H, DPI, mode="top", must_show=show) if x["rule"] == "not-visible"]
            self.assertEqual(bool(f), expect, f"{name}: {f}")


class MustShowById(unittest.TestCase):
    def test_a_resource_id_pattern_is_found_in_any_language_and_fails_when_under_the_bar(self):
        row = node((60, 400, W - 60, 600), rid="step-licence", clickable=True, desc="\u0932\u093e\u0907\u0938\u0947\u0902\u0938")
        self.assertEqual([f["rule"] for f in lc.check(tree(row), W, H, DPI, mode="top", must_show=["rid:^step-licence$"])], [])
        bar = node((0, 300, W, 700), "Upload", clickable=True)
        self.assertIn("not-visible", [f["rule"] for f in lc.check(tree(row, bar), W, H, DPI, mode="top", must_show=["rid:^step-licence$"])])
        # R61: the button's own label (a child drawn after it) is not "a bar over it"
        cta = node((53, 1500, W - 53, 1668), rid="checklist-next", clickable=True, kids=node((200, 1540, 800, 1620), "Upload license"))
        self.assertEqual([f["rule"] for f in lc.check(tree(cta), W, H, DPI, mode="top", must_show=["rid:^checklist-next$"])], [])
        self.assertIn("not-visible", [f["rule"] for f in lc.check(tree(), W, H, DPI, mode="top", must_show=["rid:^step-licence$"])])


class SystemUi(unittest.TestCase):
    NAV = [("navigation bar", (0, 1776, W, H))]
    KEYS = [("keyboard", (0, 1100, W, 1776))]

    def test_a_sticky_button_over_the_navigation_bar_fails(self):
        btn = node((60, 1700, W - 60, 1850), "Upload insurance", clickable=True)
        self.assertEqual(rules(lc.check(tree(btn), W, H, DPI, regions=self.NAV)), ["under-system-ui"])
        self.assertEqual(rules(lc.check(tree(btn), W, H, DPI)), [])  # without the region there is nothing to judge

    def test_footer_text_under_the_navigation_bar_fails(self):
        self.assertEqual(rules(lc.check(tree(node((60, 1790, W - 60, 1900), "We review it within a day")), W, H, DPI, regions=self.NAV)), ["under-system-ui"])

    def test_a_button_above_the_navigation_bar_is_clean(self):
        self.assertEqual(lc.check(tree(node((60, 1540, W - 60, 1700), "Upload insurance", clickable=True)), W, H, DPI, regions=self.NAV), [])

    def test_the_keyboard_is_a_sticky_region_the_end_of_a_scroller_is_judged_not_its_top(self):
        row = node((40, 1300, W - 40, 1500), "Last row", clickable=True)
        sc = node((0, 0, W, H), scrollable=True, kids=row)
        self.assertEqual(lc.check(tree(sc), W, H, DPI, mode="top", regions=self.KEYS), [])
        self.assertIn("under-system-ui", rules(lc.check(tree(sc), W, H, DPI, mode="end", regions=self.KEYS)))

    def test_a_tab_bar_over_the_search_field_is_input_covered(self):
        field = '<node class="android.widget.EditText" text="What are you craving?" resource-id="search-input" clickable="true" scrollable="false" package="com.bhojango.app" content-desc="" bounds="[60,1200][1020,1350]" />'
        bar = node((100, 1230, 980, 1400), rid="tab-bar", kids=node((100, 1230, 300, 1400), "Home", clickable=True))
        self.assertIn("input-covered", rules(lc.check(tree(field, bar), W, H, DPI)))

    def test_android_11_plus_reads_the_visible_inset_sources(self):
        win = ("InsetsSource id=3 type=ime frame=[0,1630][1080,2400] visibleFrame=[0,1630][1080,2400] visible=true flags= sideHint=NONE\n"
               "InsetsSource id=1 type=navigationBars frame=[0,2274][1080,2400] visibleFrame=[0,2274][1080,2400] visible=true flags=\n")
        got = dict(lc.system_regions_from_dumpsys(win, "mInputShown=true\n touchableRegion=SkRegion((0,1381,1080,2138))", 1080, 2400))
        self.assertEqual(got["keyboard"], (0, 1630, 1080, 2400))
        self.assertEqual(got["navigation bar"], (0, 2274, 1080, 2400))
        hidden = win.replace("type=ime frame=[0,1630][1080,2400] visibleFrame=[0,1630][1080,2400] visible=true", "type=ime frame=[0,0][0,0] visibleFrame=[0,2274][1080,2400] visible=false")
        self.assertNotIn("keyboard", dict(lc.system_regions_from_dumpsys(hidden, "mInputShown=false", 1080, 2400)))

    def test_a_wrapper_with_the_texts_own_box_is_not_a_cover(self):
        # R61: the offline bar's live-region view has exactly its text's box: customer-pro "hidden: entirely under offline-bar"
        text = node((0, 306, W, 418), "You're offline")
        bar_after = node((0, 306, W, 418), rid="offline-bar")
        self.assertEqual(rules(lc.check(tree(text, bar_after), W, H, DPI)), [])
        other = node((0, 300, W, 430), "Banner", rid="banner")
        self.assertIn("hidden", rules(lc.check(tree(text, other), W, H, DPI)))

    def test_a_card_around_the_whole_scroller_is_its_frame_not_a_cover(self):
        # R68: the rider's offer card (content-desc, no text) listed after its own scroller on a tablet: "entirely under New delivery offer"
        lst = node((100, 300, 900, 1200), scrollable=True, kids=node((100, 320, 900, 400), "$6.50"))
        card = node((60, 260, 940, 1500), desc="New delivery offer")
        self.assertEqual(rules(lc.check(tree(lst, card), W, H, DPI, mode="end")), [])
        sheet = node((0, 900, W, H), desc="Cart")  # a sheet over part of the list still covers it
        lst2 = node((100, 300, 900, 1200), scrollable=True, kids=node((100, 1000, 900, 1100), "Dosa"))
        self.assertIn("hidden", rules(lc.check(tree(lst2, sheet), W, H, DPI, mode="end")))

    def test_a_frame_in_the_physical_displays_pixels_is_rescaled_after_wm_size(self):
        # R61: Pixel 8 Pro (wm size 1344x2992) still reported the 1080x2400 frame [0,2274][1080,2400]: every footer looked under the nav bar
        win = "InsetsSource id=1 type=navigationBars frame=[0,2274][1080,2400] visibleFrame=[0,2274][1080,2400] visible=true flags=\n"
        got = dict(lc.system_regions_from_dumpsys(win, "mInputShown=false", 1344, 2992, 489))
        self.assertEqual(got["navigation bar"], (0, 2992 - round(126 * 2992 / 2400), 1344, 2992))
        ok = "InsetsSource id=1 type=navigationBars frame=[0,2845][1344,2992] visibleFrame=[0,2845][1344,2992] visible=true flags=\n"
        self.assertEqual(dict(lc.system_regions_from_dumpsys(ok, "mInputShown=false", 1344, 2992, 489))["navigation bar"], (0, 2845, 1344, 2992))

    def test_parsing_the_windows_dumpsys(self):
        win = "  Window #1 Window{6d98d50 u0 NavigationBar0}:\n    Frames: containing=[0,1776][1080,1920] parent=[0,1776][1080,1920]\n    mFrame=[0,1776][1080,1920] last=[0,1776][1080,1920]\n"
        ime = "mInputShown=true\n touchableRegion=SkRegion((0,1089,1080,1704))"
        got = dict(lc.system_regions_from_dumpsys(win, ime, W, H))
        self.assertEqual(got["navigation bar"], (0, 1776, W, H))
        self.assertEqual(got["keyboard"], (0, 1089, W, 1704))
        self.assertEqual(dict(lc.system_regions_from_dumpsys(win, "mInputShown=false", W, H)).keys(), {"navigation bar"})


class Wording(unittest.TestCase):
    def test_us_terms(self):
        bad = mw.check_texts(["Driving licence", "Upload licence", "Postal code", "Mobile number", "Rs 250", "2.1 km"], "us", "en")
        self.assertEqual({b["text"] for b in bad}, {"Driving licence", "Upload licence", "Postal code", "Mobile number", "Rs 250", "2.1 km"})
        self.assertEqual(mw.check_texts(["Driver's license", "Upload license", "ZIP code", "Phone number", "$14.50", "2.1 mi"], "us", "en"), [])

    def test_india_terms(self):
        bad = mw.check_texts(["Driver's license", "Upload license", "ZIP code", "Cell phone", "$5.00", "1.2 miles", "Boise Bowl"], "in", "en")
        self.assertEqual(len({b["text"] for b in bad}), 7)
        self.assertEqual(mw.check_texts(["Driving licence", "Upload licence", "PIN code", "Mobile number", "\u20b9250", "2.1 km"], "in", "en"), [])

    def test_india_says_pin_code_not_postal_code(self):
        self.assertEqual(len(mw.check_texts(["Postal code"], "in", "en")), 1)
        self.assertEqual(mw.check_texts(["PIN code", "State"], "in", "en"), [])
        self.assertEqual(mw.check_texts(["ZIP code"], "us", "en"), [])

    def test_raw_server_strings_fail_in_any_language_and_market(self):
        for market, lang in (("in", "mr"), ("us", "en"), ("in", "en"), ("us", "es")):
            for raw in ("Not authenticated", "Internal Server Error", "Network request failed", "HTTP 502", "undefined"):
                self.assertEqual([f["rule"] for f in mw.check_texts([raw], market, lang)], ["raw-server-string"], (market, lang, raw))
        self.assertEqual(mw.check_texts(["We couldn't load this. Retry in a moment."], "us", "en"), [])

    def test_other_languages(self):
        self.assertEqual(len(mw.check_texts(["Número de móvil"], "us", "es")), 1)
        self.assertEqual(mw.check_texts(["Número de celular", "Licencia de conducir"], "us", "es"), [])
        self.assertEqual(len(mw.check_texts(["ZIP 500033", "$5"], "in", "te")), 2)

    def test_the_app_catalog_follows_the_table(self):
        """The real strings: every market-variant key in @bhojango/i18n reads right for its market."""
        import json
        root = Path(__file__).resolve().parents[2] / "packages" / "i18n"
        variants = json.loads((root / "market-variants.json").read_text(encoding="utf-8"))["US"]["en"]
        self.assertEqual(mw.check_texts(list(variants.values()), "us", "en"), [])
        en = json.loads((root / "messages" / "en.json").read_text(encoding="utf-8"))
        indian = [en["rider"]["checklist"]["steps"]["licence"], en["rider"]["checklist"]["cta_licence"], en["account"]["addresses"]["postal_code"]]
        self.assertEqual(mw.check_texts(indian, "in", "en"), [])


if __name__ == "__main__":
    unittest.main()


class Capture(unittest.TestCase):
    import capture_check as cc

    def test_a_screen_that_is_not_what_its_name_says_fails(self):
        offline = {"id": "home-error-offline", "expect": ["^load-error$"], "forbid": ["^kitchen$"]}
        plain_home = tree(node((0, 100, W, 400), rid="home", pkg="com.bhojango.app"))
        self.assertEqual(rules(self.cc.validity(plain_home, offline, "us", "en", True)), ["wrong-screen"])
        error = tree(node((0, 100, W, 400), rid="load-error", pkg="com.bhojango.app"))
        self.assertEqual(self.cc.validity(error, offline, "us", "en", True), [])
        restaurant = tree(node((0, 100, W, 400), rid="kitchen", pkg="com.bhojango.app"))
        self.assertEqual(len(self.cc.validity(restaurant, offline, "us", "en", True)), 2)

    def test_signed_out_and_unavailable_screens_are_not_signed_in_captures(self):
        self.assertEqual(rules(self.cc.validity(tree(node((0, 0, W, 300), rid="sign-in-screen")), {"id": "account"}, "in", "en", True)), ["wrong-screen"])
        self.assertEqual(self.cc.validity(tree(node((0, 0, W, 300), rid="sign-in-screen")), {"id": "signin"}, "in", "en", False), [])
        gone = tree(node((0, 0, W, 300), "Restaurants aren't available right now"))
        self.assertEqual(rules(self.cc.validity(gone, {"id": "home"}, "in", "en", True)), ["wrong-screen"])
        self.assertEqual(self.cc.validity(gone, {"id": "out-of-area"}, "in", "en", True), [])

    def test_the_language_in_the_name_is_the_language_shown(self):
        marathi = tree(node((0, 0, W, 300), "\u0928\u092e\u0938\u094d\u0915\u093e\u0930"))
        self.assertEqual(rules(self.cc.validity(marathi, {"id": "home"}, "in", "en", True)), ["wrong-language"])
        self.assertEqual(self.cc.validity(marathi, {"id": "home"}, "in", "mr", True), [])
        english = tree(node((0, 0, W, 300), "Hello"))
        self.assertEqual(rules(self.cc.validity(english, {"id": "home"}, "in", "te", True)), ["wrong-language"])
        picker = tree(node((0, 0, W, 300), "\u0c24\u0c46\u0c32\u0c41\u0c17\u0c41", rid="language-te"))
        self.assertEqual(self.cc.validity(picker, {"id": "account-language"}, "in", "en", True), [])

    def test_a_cut_heading_is_a_clipped_glyph(self):
        from PIL import Image, ImageDraw
        import tempfile, os
        img = Image.new("RGB", (1000, 800), "white")
        ImageDraw.Draw(img).rectangle((40, 50, 60, 100), fill="black")  # a stem that runs to the bottom of its box, then stops dead
        path = os.path.join(tempfile.mkdtemp(), "x.png")
        img.save(path)
        root = tree(node((0, 0, 400, 100), "Heading", pkg="p"))
        self.assertEqual([f["rule"] for f in self.cc.glyph_clip(path, root)], ["clipped-glyph"])
        ImageDraw.Draw(img).rectangle((40, 50, 60, 100), fill="white")
        ImageDraw.Draw(img).rectangle((40, 40, 60, 85), fill="black")  # the same stem ending inside its box
        img.save(path)
        self.assertEqual(self.cc.glyph_clip(path, root), [])


class GlyphClipFalsePositives(unittest.TestCase):
    """R61: edges that are not cut glyphs: a pill's border, the banner above, the nav bar's handle."""

    def setUp(self):
        import capture_check as cc
        self.cc = cc

    def _png(self, draw):
        from PIL import Image, ImageDraw
        import tempfile, os
        img = Image.new("RGB", (1000, 800), "white")
        draw(ImageDraw.Draw(img))
        path = os.path.join(tempfile.mkdtemp(), "x.png")
        img.save(path)
        return path

    def test_a_border_line_on_the_edge_of_the_box_is_not_a_glyph(self):
        path = self._png(lambda d: d.rectangle((0, 98, 399, 100), fill="black"))  # an underline / pill border along the bottom row
        self.assertEqual(self.cc.glyph_clip(path, tree(node((0, 0, 400, 100), "An order", pkg="p"))), [])

    def test_a_pill_on_a_coloured_screen_is_not_a_glyph(self):
        """A pill's box is the text's box: its rounded corners show the screen behind (teal), its edge a pale border."""
        def draw(d):
            d.rectangle((0, 0, 399, 99), fill=(11, 94, 107))  # the screen behind
            d.rounded_rectangle((0, 0, 399, 99), radius=50, fill="white", outline=(225, 225, 225), width=2)
            d.rectangle((150, 30, 175, 70), fill=(17, 24, 39))  # the label, well inside
        path = self._png(draw)
        self.assertEqual(self.cc.glyph_clip(path, tree(node((0, 0, 400, 100), "EN", pkg="p"))), [])

    def test_light_text_on_a_dark_pill_with_a_light_page_behind_the_corners_is_not_a_glyph(self):
        def draw(d):
            d.rounded_rectangle((0, 0, 399, 99), radius=50, fill=(11, 94, 107))  # white page behind the corners
            d.rectangle((150, 30, 175, 70), fill="white")
        self.assertEqual(self.cc.glyph_clip(self._png(draw), tree(node((0, 0, 400, 100), "Add to cart", pkg="p"))), [])

    def test_a_row_scrolled_half_under_the_top_of_its_scroller_is_not_a_glyph(self):
        path = self._png(lambda d: d.rectangle((40, 100, 60, 130), fill="black"))  # a stem that starts on the scroller's top edge
        row = node((0, 100, 400, 160), "Heading", pkg="p")
        root = tree(node((0, 100, 1000, 800), scrollable=True, pkg="p", kids=row))
        self.assertEqual(self.cc.glyph_clip(path, root), [])

    def test_the_baseline_on_the_bottom_edge_is_not_a_cut_descender_when_the_text_has_none(self):
        path = self._png(lambda d: d.rectangle((40, 50, 60, 100), fill="black"))
        self.assertEqual(self.cc.glyph_clip(path, tree(node((0, 0, 400, 100), "4", pkg="p"))), [])
        self.assertEqual(len(self.cc.glyph_clip(path, tree(node((0, 0, 400, 100), "Typography", pkg="p")))), 1)

    def test_the_navigation_bar_handle_over_the_bottom_of_the_box_is_not_a_glyph(self):
        path = self._png(lambda d: d.rectangle((40, 50, 60, 100), fill="black"))
        root = tree(node((0, 0, 400, 100), "Accepted", pkg="p"))
        self.assertEqual(len(self.cc.glyph_clip(path, root)), 1)
        self.assertEqual(self.cc.glyph_clip(path, root, regions=[("navigation bar", (0, 90, 1000, 800))]), [])


class SignInMarketTest(unittest.TestCase):
    """R59G: the signed-out India sign-in form must show +91, the US one +1 (it showed US +1 in India)."""

    @staticmethod
    def _form(code: str):
        import xml.etree.ElementTree as ET
        return ET.fromstring(f'<hierarchy><node resource-id="com.bhojango.app:id/phone-country-X" text="{code}" content-desc="" bounds="[0,0,10,10]"/></hierarchy>')

    def test_india_form_with_us_code_is_flagged(self):
        import capture_check as cc
        found = cc.validity(self._form("US +1"), {"id": "signin-form", "pre_login": True}, "in", "en", signed_in=False)
        self.assertIn("wrong-market", [f["rule"] for f in found])

    def test_matching_codes_pass(self):
        import capture_check as cc
        self.assertNotIn("wrong-market", [f["rule"] for f in cc.validity(self._form("IN +91"), {"id": "signin-form"}, "in", "en", signed_in=False)])
        self.assertNotIn("wrong-market", [f["rule"] for f in cc.validity(self._form("US +1"), {"id": "signin-form"}, "us", "en", signed_in=False)])
        self.assertIn("wrong-market", [f["rule"] for f in cc.validity(self._form("IN +91"), {"id": "signin-form"}, "us", "en", signed_in=False)])


class OtherMarketTest(unittest.TestCase):
    """R60: a leg fails when a screen shows the other market's country name, currency or payment methods."""

    @staticmethod
    def _screen(*texts: str):
        return ET.fromstring("<hierarchy>" + "".join(f'<node resource-id="" text="{t}" content-desc="" bounds="[0,0,10,10]"/>' for t in texts) + "</hierarchy>")

    def rules(self, market, *texts, sid="account-payments"):
        import capture_check as cc
        return [f["rule"] for f in cc.validity(self._screen(*texts), {"id": sid}, market, "en", signed_in=True)]

    def test_india_leg_showing_the_us_is_flagged(self):
        for t in ("Ways to pay in United States", "Language \u00b7 United States", "Apple Pay", "Total $12.50", "ZIP code"):
            self.assertIn("wrong-market", self.rules("in", t), t)

    def test_us_leg_showing_india_is_flagged(self):
        for t in ("Ways to pay in India", "Total \u20b9250", "UPI", "Paytm", "Rs. 250"):
            self.assertIn("wrong-market", self.rules("us", t), t)

    def test_spanish_words_that_look_like_the_other_market_are_not_leaks(self):
        self.assertNotIn("wrong-market", self.rules("us", "Comida india", "Cocina india"))
        import r58_matrix as m
        self.assertIsNone(m.PLACEHOLDER.search("Todo lo que ganas esta semana"))
        self.assertIsNotNone(m.PLACEHOLDER.search("TODO: write this"))

    def test_own_market_passes(self):
        self.assertNotIn("wrong-market", self.rules("in", "Ways to pay in India", "UPI", "Total \u20b9250"))
        self.assertNotIn("wrong-market", self.rules("us", "Ways to pay in United States", "Card", "Apple Pay", "Total $12.50"))

    def test_opposite_leg_must_show_its_own_market(self):
        """R61: an India account on a US-set phone shows rupees, UPI, India and Hyderabad somewhere; a US one dollars, cards, Boise."""
        import capture_check as cc
        self.assertEqual(cc.own_market_missing("customer", "in", ["Total \u20b9250", "UPI", "Language \u00b7 India", "Hyderabad"]), [])
        self.assertEqual(cc.own_market_missing("customer", "in", ["Sign in", "US +1"]), ["rupee", "UPI", "India", "Hyderabad"])
        self.assertEqual(cc.own_market_missing("customer", "us", ["Total $12.50", "Add a card", "Boise, ID"]), [])
        self.assertEqual(cc.own_market_missing("customer", "us", ["Total $12.50", "Apple Pay"]), ["Boise"])
        self.assertEqual(cc.own_market_missing("partner", "in", ["\u20b9 1,200 paid", "Hyderabad"]), [])
        self.assertEqual(cc.own_market_missing("rider", "us", ["Earned $40", "United States"]), [])

    def test_market_lists_are_exempt(self):
        self.assertNotIn("wrong-market", self.rules("in", "United States", sid="where"))

    def test_map_credit_is_not_a_clipped_glyph(self):
        import capture_check as cc
        self.assertTrue(cc.MAP_CREDIT.search("\u00a9 OpenStreetMap contributors \u00b7 OpenMapTiles"))


class OppositeLegsTest(unittest.TestCase):
    def test_opposite_legs_one_per_app_and_market(self):
        """R61: every app gets the phone-set-to-the-other-market legs, with its own screens."""
        import r60_matrix as rm
        legs = rm.legs(["customer", "rider", "partner"], ["pixel7"], ["1.0"], ["us", "in"], "en", 1, opposite=True)
        opp = [l for l in legs if l["opposite"] == "1"]
        self.assertEqual(sorted((l["app"], l["market"]) for l in opp),
                         [(a, m) for a in ("customer", "partner", "rider") for m in ("in", "us")])
        self.assertTrue(all(l["screens"] == rm.OPPOSITE_SCREENS[l["app"]] for l in opp))
        self.assertTrue(all(l["device"] == "pixel7opp" and l["screens"] != "-" for l in opp))
        self.assertEqual(len({l["name"] for l in legs}), len(legs))  # names are the artifact names: no two the same
        self.assertTrue(all(l["opposite"] == "0" for l in legs if l not in opp))


class ThinMatrixTest(unittest.TestCase):
    def test_thin_keeps_pixel7_whole_and_gives_other_devices_the_extremes_in_one_market(self):
        import r60_matrix as rm
        args = (["customer", "partner"], ["small", "pixel7", "pro", "tab", "tabp"], ["1.0", "1.3", "2.0"], ["us", "in"], "en")
        full, thin = rm.legs(*args), rm.legs(*args, thin=True)
        self.assertLess(len(thin), len(full) * 0.6)
        p7 = lambda ls: sorted((l["app"], l["market"], l["fonts"]) for l in ls if l["device"] == "pixel7")  # noqa: E731
        self.assertEqual(p7(thin), p7(full))
        for l in thin:
            if l["device"] != "pixel7":
                self.assertIn(l["fonts"], ("1.0", "2.0"))
        pairs = {(l["app"], l["device"]): set() for l in thin if l["device"] != "pixel7"}
        for l in thin:
            if l["device"] != "pixel7":
                pairs[(l["app"], l["device"])].add(l["market"])
        self.assertTrue(all(len(m) == 1 for m in pairs.values()))
        self.assertEqual({next(iter(m)) for m in pairs.values()}, {"us", "in"})
        self.assertEqual(len({l["name"] for l in thin}), len(thin))


class NativeLanguageNameTest(unittest.TestCase):
    def test_a_language_list_naming_hindi_in_hindi_is_not_a_language_leak(self):
        import capture_check as cc
        root = ET.fromstring('<hierarchy><node resource-id="" text="\u0939\u093f\u0928\u094d\u0926\u0940" content-desc="" bounds="[0,0,10,10]"/></hierarchy>')
        self.assertNotIn("wrong-language", [f["rule"] for f in cc.validity(root, {"id": "account"}, "in", "en", signed_in=True)])
        root = ET.fromstring('<hierarchy><node resource-id="" text="\u0928\u092e\u0938\u094d\u0924\u0947 QA" content-desc="" bounds="[0,0,10,10]"/></hierarchy>')
        self.assertIn("wrong-language", [f["rule"] for f in cc.validity(root, {"id": "account"}, "in", "en", signed_in=True)])


class FieldActionTest(unittest.TestCase):
    def test_show_button_as_tall_as_the_field_at_large_text_is_inside_it(self):
        field = node((53, 1334, 1028, 1481), "Password", clickable=True)
        show = node((820, 1334, 1028, 1481), "Show", clickable=True)
        self.assertNotIn("overlap", [f["rule"] for f in lc.check(tree(field, show), W, H, DPI, mode="static")])

    def test_two_buttons_sliding_over_each_other_still_overlap(self):
        a = node((100, 500, 700, 650), "Accept", clickable=True)
        b = node((400, 520, 1000, 670), "Decline", clickable=True)
        self.assertIn("overlap", [f["rule"] for f in lc.check(tree(a, b), W, H, DPI, mode="static")])


class MapCreditTest(unittest.TestCase):
    def test_the_map_credit_under_a_sheet_does_not_cover_the_sheet_rows(self):
        scroller = node((0, 100, W, H), scrollable=True, kids=node((100, 1000, W - 100, 1060), "Waiting for delivery partner"))
        credit = node((0, 900, W, 1100), "\u00a9 OpenStreetMap contributors \u00b7 OpenMapTiles")
        self.assertEqual([f for f in lc.check(tree(scroller, credit), W, H, DPI, mode="end") if f["rule"] in ("covered", "hidden")], [])
