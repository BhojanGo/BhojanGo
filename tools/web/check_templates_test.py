"""R79: the copy rule of check_templates.py. Run: python -m unittest tools/web/check_templates_test.py"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check_templates as ct  # noqa: E402


def flagged(text: str) -> list[str]:
    return [what for what, rule in ct.copy_rules() for _ in rule.finditer(ct.FONT.sub("", text))]


class CopyRule(unittest.TestCase):
    def test_places_in_any_script(self):
        for text in ("Now delivering in Boise", "Order in Hyderabad", "BhojanGo en Estados Unidos", "हैदराबाद में",
                     "హైదరాబాద్‌లో", "the USA"):
            self.assertIn("a place", flagged(text), text)

    def test_language_names(self):
        for text in ("Use the app in English, Hindi or Telugu", "en español", "తెలుగు", "हिन्दी में"):
            self.assertIn("a language name", flagged(text), text)

    def test_payment_names(self):
        for text in ("Pay with UPI", "Processed by Stripe", "Razorpay checkout", "Google Pay on your phone"):
            self.assertIn("a payment method or provider", flagged(text), text)

    def test_neutral_copy_and_cuisines_pass(self):
        for text in ("Local restaurants, delivered fairly.", "Indian and Mexican food", "Pay in the app through a trusted payment partner.",
                     "Available in your language.", "font-family:'Noto Sans Telugu'"):
            self.assertEqual(flagged(text), [], text)

    def test_allowed_keys(self):
        self.assertTrue(ct._allowed("checkout.method_upi"))
        self.assertTrue(ct._allowed("country_names.in"))
        self.assertFalse(ct._allowed("checkouts.x"))
        self.assertFalse(ct._allowed("home.hero_body"))

    def test_listing_files_are_checked(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "listing.txt").write_text("Delivering in Boise, Idaho.\nPay with UPI.\n", encoding="utf-8")
            found, _ = ct.copy_problems(Path(d))
            self.assertEqual(sum("listing.txt" in f for f in found), 3)

    def test_the_repo_is_clean(self):
        found, checked = ct.copy_problems()
        self.assertEqual(found, [])
        self.assertGreater(checked, 50)


if __name__ == "__main__":
    unittest.main()
