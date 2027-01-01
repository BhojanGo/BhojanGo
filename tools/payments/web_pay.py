"""Paying on the website's checkout with the real gateways in TEST mode (Playwright, sync API).

After the customer clicks Pay, the site opens one of:
- "Pay (test mode)"     the fake gateway (no keys): Approve.
- "Payment details"     Stripe's Payment Element: Stripe's test card 4242 4242 4242 4242, then "Pay <amount>".
- Razorpay Checkout     its iframe: Razorpay's domestic test card, then its test bank's Success.
pay(page) does whichever opened. Used by tools/rehearsal and tools/payments/qa_real_payments.py.
"""
from __future__ import annotations

import re
from pathlib import Path

# the Razorpay domestic Visa test card (test mode only; any future expiry, any CVV)
RZP_CARD = ("4100280000001007", "1234", "123")
RZP_TEST_MOBILE = "9000000999"  # a test-mode contact number (not a real person's)
STRIPE_CARD = ("4242424242424242", "12 / 34", "123", "83702")


def _shot(page, shots: Path | None, name: str) -> None:  # type: ignore[no-untyped-def]
    if shots is not None:
        shots.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shots / f"{name}.png"))


def _fill(frame, selectors: list[str], value: str) -> bool:  # type: ignore[no-untyped-def]
    for sel in selectors:
        loc = frame.locator(sel)
        if loc.count() and loc.first.is_visible():
            loc.first.click()
            loc.first.fill("")
            loc.first.press_sequentially(value, delay=40)  # typed: the checkout formats and checks as keys arrive
            return True
    return False


def razorpay(page, done, shots: Path | None = None, outcome: str = "Success") -> None:  # type: ignore[no-untyped-def]
    """Pay in Razorpay Checkout with its domestic test card; ``done()`` says when the page got its answer.
    (UPI on desktop is a QR code only, so the card is what a test run can complete.) Razorpay's test bank
    then asks for an OTP or opens a page with Success / Failure: whichever comes, it presses ``outcome``."""
    frame = page.frame_locator("iframe.razorpay-checkout-frame")
    page.wait_for_timeout(4000)
    _shot(page, shots, "rzp-1-opened")
    # R86: Checkout asks for a mobile number first when the customer has none on file (an email-only account)
    mobile = frame.locator("input[type=tel], input[name=contact], input[placeholder*='Mobile' i]")
    if mobile.count() and mobile.first.is_visible() and not mobile.first.input_value():
        mobile.first.fill(RZP_TEST_MOBILE)
        _shot(page, shots, "rzp-1b-contact")
        frame.get_by_role("button", name="Continue", exact=True).first.click()
        page.wait_for_timeout(2500)
    frame.get_by_text("Cards", exact=True).first.click()
    page.wait_for_timeout(1500)
    number, exp, cvv = RZP_CARD
    ok = _fill(frame, ["input[autocomplete='cc-number']", "input[name='card.number']", "input[placeholder*='Card Number' i]"], number)
    _fill(frame, ["input[autocomplete='cc-exp']", "input[name='card.expiry']", "input[placeholder*='MM' i]"], exp)
    _fill(frame, ["input[autocomplete='cc-csc']", "input[name='card.cvv']", "input[placeholder*='CVV' i]"], cvv)
    _fill(frame, ["input[autocomplete='cc-name']", "input[name='card.name']", "input[placeholder*='name' i]"], "Payment Proof")
    _shot(page, shots, "rzp-2-card")
    if not ok:
        raise AssertionError("Razorpay Checkout: no card number field (see the rzp-* screenshots)")
    page.wait_for_timeout(800)
    cont = frame.get_by_role("button", name="Continue", exact=True)
    (cont.first if cont.count() else frame.get_by_role("button", name=re.compile(r"^pay ", re.IGNORECASE)).first).click()
    for i in range(40):
        page.wait_for_timeout(2000)
        if done():
            return
        if i % 3 == 0:
            _shot(page, shots, f"rzp-3-after-{i}")
            for k, other in enumerate(page.context.pages[1:]):
                print(f"razorpay pop-up {k}: {other.url[:80]}", flush=True)
                if shots is not None:
                    other.screenshot(path=str(shots / f"rzp-5-popup{k}-{i}.png"))
            if i == 0:
                print("razorpay frame buttons:", [b.inner_text()[:30] for b in frame.get_by_role("button").all()[:30]], flush=True)
        for other in page.context.pages[1:]:  # the test bank's page, when it opens as a pop-up
            btn = other.get_by_role("button", name=outcome)
            if btn.count():
                if shots is not None:
                    other.screenshot(path=str(shots / f"rzp-4-bank-{i}.png"))
                btn.first.click()
        for label in ("Maybe later", "Skip", "Skip saving card"):
            t = frame.get_by_text(label, exact=True)
            if t.count() and t.first.is_visible():
                t.first.click()
        if _fill(frame, ["input[autocomplete='one-time-code']", "input[name='otp']", "input[placeholder*='OTP' i]"], "123456"):
            frame.get_by_role("button", name=re.compile(r"submit|continue|verify|pay", re.IGNORECASE)).last.click()
        btn = frame.get_by_role("button", name=outcome)  # the test bank inside the checkout frame
        if btn.count() and btn.first.is_visible():
            btn.first.click()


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
