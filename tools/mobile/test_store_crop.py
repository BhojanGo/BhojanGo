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
    def test_phone_loses_the_band_and_nothing_else(self):
        out = sc.process(capture(), "phone", 63)
        self.assertEqual(out.size, (1080, 2280 - 172))
        self.assertNotIn(sc.BANNERS[0], [c for _, c in out.getcolors(1 << 16)])

    def test_status_bar_cut_without_a_banner(self):
        self.assertEqual(sc.process(capture(band=0), "phone", 63).size, (1080, 2160))  # 2217 tall: scaled to 2:1, sides padded

    def test_phone_taller_than_two_to_one_is_padded_not_cut(self):
        self.assertEqual(sc.fit(capture(h=2400, band=0), "phone").size, (1080, 2160))

    def test_tablets_get_exact_ratios(self):
        for w, h, device, ratio in ((1200, 1750, "tablet-7in", 9 / 16), (2560, 1420, "tablet-10in", 16 / 9),
                                    (1600, 2380, "tablet-10in", 9 / 16), (1920, 1040, "tablet-7in", 16 / 9)):
            out = sc.fit(capture(w, h, band=0), device)
            self.assertEqual(out.width / out.height, ratio)
            self.assertTrue(out.width >= w and out.height >= h and max(out.size) <= 3840)


if __name__ == "__main__":
    unittest.main()
