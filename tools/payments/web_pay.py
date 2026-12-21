"""Paying on the website's checkout with the real gateways in TEST mode (Playwright, sync API).

After the customer clicks Pay, the site opens one of:
- "Pay (test mode)"     the fake gateway (no keys): Approve.
- "Payment details"     Stripe's Payment Element: Stripe's test card 4242 4242 4242 4242, then "Pay <amount>".
- Razorpay Checkout     its iframe: Razorpay's test UPI id success@razorpay (succeeds on its own in test mode).
pay(page) does whichever opened. Used by tools/rehearsal and tools/payments/qa_real_payments.py.
"""
from __future__ import annotations

import re
from pathlib import Path

TEST_VPA = "success@razorpay"
STRIPE_CARD = ("4242424242424242", "12 / 34", "123", "83702")


def _shot(page, shots: Path | None, name: str) -> None:  # type: ignore[no-untyped-def]
    if shots is not None:
        shots.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shots / f"{name}.png"))


def razorpay(page, done, shots: Path | None = None) -> None:  # type: ignore[no-untyped-def]
    """Fill Razorpay Checkout's UPI id and pay; ``done()`` says when the page got its answer."""
    frame = page.frame_locator("iframe.razorpay-checkout-frame")
    page.wait_for_timeout(5000)
    _shot(page, shots, "rzp-1-opened")
    for attempt in range(8):
        if done():
            return
        vpa = frame.locator("input[name=vpa], input[placeholder*='UPI' i], input[placeholder*='@' i], input[aria-label*='UPI' i]")
        if vpa.count() and vpa.first.is_visible():
            vpa.first.fill(TEST_VPA)
            _shot(page, shots, f"rzp-2-vpa-{attempt}")
            btn = frame.get_by_role("button", name=re.compile(r"verify|pay", re.IGNORECASE))
            (btn.last if btn.count() else frame.locator("button[type=submit]").first).click()
            return
        for label in ("UPI ID", "Enter UPI ID", "Add UPI ID", "UPI"):
            t = frame.get_by_text(label, exact=False)
            if t.count() and t.first.is_visible():
                t.first.click()
                break
        page.wait_for_timeout(1500)
        _shot(page, shots, f"rzp-1-step-{attempt}")
    raise AssertionError("Razorpay Checkout: no UPI id field found (see the rzp-* screenshots)")


def stripe(page, shots: Path | None = None) -> None:  # type: ignore[no-untyped-def]
    dlg = page.get_by_role("dialog", name="Payment details")
    frame = page.frame_locator("[data-testid=stripe-payment-element] iframe").first
    frame.locator("input[name=number]").wait_for(timeout=40000)
    number, exp, cvc, postal = STRIPE_CARD
    frame.locator("input[name=number]").fill(number)
    frame.locator("input[name=expiry]").fill(exp)
    frame.locator("input[name=cvc]").fill(cvc)
    if frame.locator("input[name=postalCode]").count():
        frame.locator("input[name=postalCode]").fill(postal)
    _shot(page, shots, "stripe-filled")
    btn = dlg.get_by_role("button", name=re.compile(r"^Pay"))
    for _ in range(40):
        if btn.is_enabled():
            break
        page.wait_for_timeout(500)
    btn.click()


def pay(page, shots: Path | None = None) -> str:  # type: ignore[no-untyped-def]
    """After Pay was clicked on /checkout: finish whichever checkout opened. Returns fake | stripe | razorpay."""
    fake = page.get_by_role("dialog", name="Pay (test mode)")
    card = page.get_by_role("dialog", name="Payment details")
    rzp = page.locator("iframe.razorpay-checkout-frame")
    for _ in range(60):
        if fake.count():
            fake.get_by_role("button", name=re.compile("^Approve")).click()
            return "fake"
        if card.count():
            stripe(page, shots)
            return "stripe"
        if rzp.count() and rzp.first.is_visible():
            razorpay(page, lambda: "/orders/" in page.url, shots)
            return "razorpay"
        page.wait_for_timeout(500)
    raise AssertionError("no checkout opened after Pay (fake, Stripe or Razorpay)")
