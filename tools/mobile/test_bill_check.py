"""R62: the checkout capture's bill check: every line present and the lines adding up to the total exactly."""
from __future__ import annotations

import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import capture_check as cc  # noqa: E402


def dump(lines: list[tuple[str, str]], total: str | None) -> ET.Element:
    # As UiAutomator writes it (R62 run 51564048398): the bill-line node is a leaf, its label and amount come after it.
    rows = "".join(f'<node resource-id="com.x:id/bill-line"/><node resource-id="bill-label-{c}" text="{c}"/>'
                   f'<node resource-id="bill-payee" text="Restaurant"/><node resource-id="bill-amount" text="{a}"/>' for c, a in lines)
    tot = f'<node resource-id="bill-total" text="{total}"/>' if total else ""
    return ET.fromstring(f"<hierarchy><node>{rows}{tot}</node></hierarchy>")


IN = [("food", "₹1,120.00"), ("delivery_fee", "₹30.00"), ("platform_fee", "₹5.00"), ("gst_food", "₹56.00"), ("tip", "₹20.00")]


class BillCheckTest(unittest.TestCase):
    def test_two_lines_of_one_code_are_added_and_a_line_seen_twice_counts_once(self):
        # India's bill: "GST on food" and "GST on fees" are both `tax` (R62 run 51585424195 dropped one: 346.08 against 359.08)
        def gst(lines):
            rows = "".join(f'<node resource-id="bill-label-{c}" text="{t}"/><node resource-id="bill-amount" text="{a}"/>' for c, t, a in lines)
            return ET.fromstring(f"<hierarchy><node>{rows}</node></hierarchy>")
        top = gst([("food", "Food", "₹260.00"), ("delivery_fee", "Delivery", "₹30.00"), ("platform_fee", "Platform fee", "₹26.00"),
                   ("tax", "GST on food", "₹13.00")])
        end = gst([("tax", "GST on food", "₹13.00"), ("tax", "GST on fees", "₹10.08"), ("tip", "Tip", "₹20.00")])
        total = ET.fromstring('<hierarchy><node resource-id="bill-total" text="₹359.08"/></hierarchy>')
        self.assertEqual(cc.bill_check([top, end, total], "bag"), [])

    def test_a_full_bill_that_adds_up_passes(self):
        self.assertEqual(cc.bill_check([dump(IN, "₹1,231.00")], "checkout"), [])

    def test_rows_split_over_two_dumps_are_joined(self):
        self.assertEqual(cc.bill_check([dump(IN[:2], None), dump(IN[2:], "₹1,231.00")], "checkout"), [])

    def test_a_paisa_off_is_caught(self):
        f = cc.bill_check([dump(IN, "₹1,231.01")], "checkout")
        self.assertEqual([x["rule"] for x in f], ["bill"])

    def test_a_missing_tip_line_is_caught(self):
        f = cc.bill_check([dump(IN[:-1], "₹1,211.00")], "checkout")
        self.assertIn("tip", f[0]["detail"])

    def test_a_struck_free_delivery_counts_the_paid_amount_and_a_promotion_is_negative(self):
        us = [("food", "$20.00"), ("delivery_fee", "$2.99 $0.00"), ("service_fee", "$1.50"), ("tax", "$1.60"), ("tip", "$3.00"),
              ("promotion", "−$2.00")]
        self.assertEqual(cc.bill_check([dump(us, "$24.10")], "checkout"), [])


if __name__ == "__main__":
    unittest.main()
