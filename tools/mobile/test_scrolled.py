"""R61: the end-of-scroll walk's "did it move?" judgement.

A long menu scrolled a whole screen, but the only nodes the two dumps shared were the scroller node itself and the Back and
Save buttons floating over it. None of those move, so the walk judged "no movement" after one round and checked the middle of
the list as if it were the end (every row "under the navigation bar")."""
from __future__ import annotations

import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import r59e_run  # noqa: E402

PKG = "com.bhojango.app"


def dump(rows: list[tuple[str, int]]) -> ET.Element:
    kids = "".join(f'<node text="{t}" resource-id="" content-desc="" class="android.widget.TextView" package="{PKG}" '
                   f'bounds="[50,{y}][1000,{y + 100}]"/>' for t, y in rows)
    return ET.fromstring(
        f'<hierarchy><node class="android.widget.FrameLayout" package="{PKG}" bounds="[0,0][1080,2400]">'
        f'<node class="android.widget.ScrollView" scrollable="true" content-desc="Order status" package="{PKG}" bounds="[0,300][1080,2400]">'
        f'{kids}</node>'
        f'<node class="android.widget.Button" content-desc="Back" package="{PKG}" bounds="[40,320][160,440]"/>'
        f'</node></hierarchy>')


class Fake:
    pkg = PKG


def moved(a: ET.Element, b: ET.Element) -> bool:
    return r59e_run.Run.scrolled(Fake(), a, b)


class ScrolledTest(unittest.TestCase):
    def test_a_whole_screen_scroll_with_only_fixed_nodes_in_common_is_movement(self):
        top = dump([("Treasure Valley Tandoor", 900), ("Curries", 2250)])
        far = dump([("Chicken Biryani", 1100), ("Garlic Naan", 2000)])
        self.assertTrue(moved(top, far))

    def test_rows_that_shifted_are_movement(self):
        self.assertTrue(moved(dump([("A", 500), ("B", 900)]), dump([("A", 300), ("B", 700)])))

    def test_the_same_rows_in_the_same_place_are_the_end(self):
        self.assertFalse(moved(dump([("A", 500), ("B", 900)]), dump([("A", 500), ("B", 900)])))


if __name__ == "__main__":
    unittest.main()
