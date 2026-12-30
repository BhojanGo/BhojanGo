"""Unit tests for store_crop.py on synthetic captures. Run: python -m unittest tools/mobile/test_store_crop.py (Pillow)."""
import re
import sys
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent))
import store_crop as sc  # noqa: E402

PAGE = (250, 248, 244)


def capture(w=1080, h=2280, band=170, colour=sc.BANNERS[0]):
    img = Image.new("RGB", (w, h), PAGE)
    d = ImageDraw.Draw(img)
    if band:
        d.rectangle((0, 0, w - 1, band - 1), fill=colour)
        d.rectangle((40, 10, 200, 50), fill=(0, 0, 0))  # clock, inset from the edges
        d.rectangle((200, band - 60, w - 200, band - 20), fill=(20, 40, 40))  # the banner's words
    return img


class Band(unittest.TestCase):
    def test_light_and_dark_banners(self):
        for colour in sc.BANNERS:
            self.assertEqual(sc.band_height(capture(colour=colour)), 172)

    def test_no_banner(self):
        self.assertEqual(sc.band_height(capture(band=0)), 0)

    def test_a_banner_coloured_screen_is_refused(self):
        with self.assertRaises(ValueError):
            sc.band_height(capture(band=900))

    def test_colours_are_the_design_tokens(self):
        tokens = (Path(__file__).parents[2] / "packages/ui/tokens.js").read_text(encoding="utf-8")
        for name, colour in (("kesarBright", sc.BANNERS[0]), ("raised", sc.BANNERS[1])):
            self.assertIn("#%02X%02X%02X" % colour, re.findall(rf'\b{name}: "(#\w+)"', tokens))


class Sizes(unittest.TestCase):
    def test_phone_is_exactly_9_16_at_its_viewport(self):
        out = sc.process(capture(h=sc.PHONE_RENDER_HEIGHT, band=195), "phone", 63)  # 195 painted + 2 antialiased = the 197 px cut
        self.assertEqual(out.size, sc.PHONE)
        self.assertNotIn(sc.BANNERS[0], [c for _, c in out.getcolors(1 << 16)])

    def test_takeover_loses_only_blank_rows_at_the_bottom(self):
        img = capture(h=sc.PHONE_RENDER_HEIGHT, band=0)
        ImageDraw.Draw(img).rectangle((490, 2090, 590, 2100), fill=(30, 30, 30))  # the system bar's handle
        self.assertEqual(sc.process(img, "phone", 63).size, sc.PHONE)

    def test_phone_content_under_1920_is_refused_not_cut(self):
        img = capture(h=sc.PHONE_RENDER_HEIGHT, band=0)
        ImageDraw.Draw(img).rectangle((0, 1990, 1079, 2040), fill=(11, 93, 102))  # a button low on the screen
        with self.assertRaises(ValueError):
            sc.process(img, "phone", 63)

    def test_phone_never_scaled(self):
        for w, h in ((1080, 1800), (1440, 2560)):
            with self.assertRaises(ValueError):
                sc.fit(capture(w, h, band=0), "phone")

    def test_tablets_get_exact_ratios(self):
        for w, h, device, ratio in ((1200, 1750, "tablet-7in", 9 / 16), (2560, 1420, "tablet-10in", 16 / 9),
                                    (1600, 2380, "tablet-10in", 9 / 16), (1920, 1040, "tablet-7in", 16 / 9)):
            out = sc.fit(capture(w, h, band=0), device)
            self.assertEqual(out.width / out.height, ratio)
            self.assertTrue(out.width >= w and out.height >= h and max(out.size) <= 3840)


if __name__ == "__main__":
    unittest.main()


class PlaySizes(unittest.TestCase):
    def test_rule(self):
        for w, h in ((1080, 1920), (1920, 1080), (1206, 2144), (2576, 1449), (360, 640)):
            self.assertIsNone(sc.size_problem(w, h), (w, h))
        for w, h in ((1080, 2083), (1200, 1695), (180, 320), (2160, 3841)):
            self.assertIsNotNone(sc.size_problem(w, h), (w, h))
        self.assertIsNotNone(sc.size_problem(720, 1280, "tablet-10in"))

    def test_checker_on_a_folder(self):
        import tempfile
        import store_size_check as chk
        with tempfile.TemporaryDirectory() as d:
            for name, size in (("phone/01.png", (1080, 1920)), ("tablet-7in/01.png", (1206, 2144)),
                               ("phone/raw/x.png", (1080, 2120))):
                f = Path(d) / name
                f.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", size).save(f)
            self.assertEqual(chk.main([d]), 0)
            Image.new("RGB", (1080, 2083)).save(Path(d) / "phone/02.png")
            self.assertEqual(chk.main([d]), 1)
