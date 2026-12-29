"""The PDF receipt for a paid order (GET /orders/{id}/receipt.pdf).

India: a "Tax invoice" with the kitchen's FSSAI licence (and GSTIN when it has
one) and every GST line with its rate. US: a "Receipt" with the same bill and
the sales tax. The bill lines are the order's pricing snapshot, the same ones
GET /pricing/orders/{id}/bill shows, so the PDF never disagrees with the app.

Fonts: Noto Sans (Latin, ₹, $) with Noto Sans Devanagari, Telugu, Tamil,
Kannada and Bengali as fallbacks, embedded from ../fonts (SIL Open Font
License, ../fonts/OFL.txt; from github.com/notofonts). Text is shaped with
HarfBuzz (uharfbuzz), so a customer or kitchen named "శ్రీనివాస్" or "प्रिया"
prints in its own script, and amounts read "₹617.39" / "$31.42".
"""
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from shared import design_tokens as T
from shared.money import format_money, paid_after_refunds

TIMEZONE = {"IN": "Asia/Kolkata", "US": "UTC"}
WHO_FUNDS = {"restaurant": "the restaurant", "platform": "BhojanGo"}
WHO_COLLECTS = {"restaurant": "the restaurant", "platform": "BhojanGo"}


def country_of(market_city: str | None, currency: str) -> str:
    """The country from the order's city code (IN-TG-HYD); old orders without one: from the currency."""
    if market_city and len(market_city) >= 2 and market_city[:2].isalpha():
        return market_city[:2].upper()
    return "IN" if currency == "INR" else "US"


def invoice_number(order_id: uuid.UUID, created_at: datetime, country: str) -> str:
    """BG-IN-202611-1A2B3C4D: the same for an order every time it's downloaded.
    The month is the order's month in India time (GST invoices are dated locally)."""
    local = created_at.astimezone(ZoneInfo(TIMEZONE.get(country, "UTC")))
    return f"BG-{country}-{local:%Y%m}-{order_id.hex[:8].upper()}"


FONTS_DIR = Path(__file__).resolve().parent.parent / "fonts"
BASE_FONT = "NotoSans"
# Scripts after Latin, in the order fpdf2 tries them for a character Noto Sans lacks.
FALLBACK_FONTS = ("NotoSansDevanagari", "NotoSansTelugu", "NotoSansTamil", "NotoSansKannada", "NotoSansBengali")


def money(amount: Decimal | float | str, currency: str) -> str:
    """₹1,24,050.00 (Indian grouping) or $1,240.50; a currency without a symbol: "AED 12.00".
    The one backend formatter (shared.money), so the PDF reads like the app."""
    return format_money(amount, currency)  # R37: exact paise, so every line adds up to the total charged


def receipt_date(at: datetime, country: str) -> str:
    """R28: the date as the receipt's country writes it: "Nov 21, 2026" in the US, "21 Nov 2026" in
    India (and elsewhere). The US receipt said "21 Nov 2026"."""
    if country == "US":
        return f"{at:%b} {at.day}, {at.year}"
    return f"{at.day} {at:%b} {at.year}"


def _pct(rate: str | None) -> str:
    if not rate:
        return ""
    d = Decimal(rate).normalize()
    return f"{d:f}%"


ZERO_CENT = Decimal("0.005")


def shown_lines(lines: list[dict]) -> list[dict]:
    """The bill lines a receipt prints: a line of 0 ("Ada sales tax @ 0% on $0.00", a free fee) is
    left out, as on the app's and the website's fair bill (packages/ui/bill.js shownLines, R12); a
    tax included in prices only when it is more than 0. The total still counts every line.

    R27: R12 hid these on the screens only; the PDF had its own row builder and printed them."""
    out = []
    for ln in lines:
        if ln.get("code") == "tax_included":
            if abs(Decimal(str((ln.get("detail") or {}).get("included") or "0"))) >= ZERO_CENT:
                out.append(ln)
        elif abs(Decimal(str(ln.get("amount") or "0"))) >= ZERO_CENT:
            out.append(ln)
    return out


# R27: why money came back, as the receipt says it (the apps say it in the customer's language).
REFUND_WORDS = {"missing_item": "missing item", "wrong_item": "wrong item", "quality": "food quality",
                "damaged_in_transit": "spilled or damaged", "late": "very late", "rider_issue": "delivery problem",
                "goodwill": "goodwill", "full": "full refund", "cancelled": "order cancelled", "other": "refund"}


def refund_rows(refunds: list[dict], currency: str, cancelled: bool = False) -> list[tuple[str, str]]:
    """Each refund as (label, amount): "Refunded $4.51 · missing item (Butter Croissant)", "−$4.51".
    A whole-order refund on a cancelled order says "order cancelled"."""
    rows = []
    for r in refunds:
        amount = Decimal(str(r.get("amount") or "0"))
        code = r.get("reason") or "other"
        if code == "full" and cancelled:
            code = "cancelled"
        why = REFUND_WORDS.get(code, REFUND_WORDS["other"])
        items = ", ".join(r.get("items") or [])
        rows.append((f"Refunded {money(amount, currency)} · {why}" + (f" ({items})" if items else ""), money(-amount, currency)))
    return rows


# R38: who gets each line, said under its label (the bill has two columns: label, amount).
TO_PARTNER = "100% to your delivery partner"
WHO_GETS = {"food": "Restaurant", "packaging": "Restaurant", "delivery_fee": "BhojanGo", "platform_fee": "BhojanGo",
            "service_fee": "BhojanGo", "small_order_fee": "BhojanGo", "surge": "BhojanGo", "late_night_fee": "BhojanGo",
            "tax": "Government", "tax_included": "Government", "tip": TO_PARTNER}


def who_gets(line: dict, lines: list[dict]) -> str:
    """The small text under a line's label: "Restaurant", "100% to your delivery partner", "BhojanGo",
    "Government"; an offer says who pays for it. R29: with a platform fee, the delivery fee is the partner's."""
    code = line.get("code")
    if code == "promotion":
        return f"Paid by {WHO_FUNDS.get(str(line.get('funded_by')), 'BhojanGo')}"
    if code == "delivery_fee" and any(ln.get("code") == "platform_fee" for ln in lines):
        return TO_PARTNER
    return WHO_GETS.get(str(code), "BhojanGo")


def bill_rows(lines: list[dict], currency: str) -> list[tuple[str, str, str]]:
    """Each fair-bill line as (label, who gets it, amount): taxes say their rate and what they were
    charged on; who collects a tax is said under it. Lines of 0 aren't printed."""
    from shared.texts import bill_line_label

    rows: list[tuple[str, str, str]] = []
    for ln in shown_lines(lines):
        code, amount = ln.get("code"), Decimal(str(ln.get("amount") or "0"))
        label = bill_line_label(code, str(ln.get("label") or ""))
        detail = ln.get("detail") or {}
        who = who_gets(ln, lines)
        if code == "tax":
            parts = [label]
            if detail.get("rate_percent"):
                parts.append(f"@ {_pct(detail['rate_percent'])}")
            if detail.get("base"):
                parts.append(f"on {money(detail['base'], currency)}")
            collector = WHO_COLLECTS.get(str(detail.get("collected_by")))
            rows.append((" ".join(parts), f"{who} (collected by {collector})" if collector else who, money(amount, currency)))
        elif code == "tax_included":
            rate = f" @ {_pct(detail.get('rate_percent'))}" if detail.get("rate_percent") else ""
            rows.append((f"{label}{rate}: {money(detail.get('included', '0'), currency)}", who, "included"))
        elif code == "tip":  # every tip, also on orders priced before Round 8 ("Tip for your rider")
            rows.append(("Tip for your delivery partner", who, money(amount, currency)))
        else:
            rows.append((label, who, money(amount, currency)))
    return rows


def fallback_lines(subtotal: Decimal, delivery_fee: Decimal, discount: Decimal, taxes: Decimal, tip: Decimal) -> list[dict]:
    """Orders from before itemised bills (no pricing snapshot): the order's totals."""
    lines = [{"code": "food", "label": "Food", "amount": str(subtotal)}]
    if discount:
        lines.append({"code": "promotion", "label": "Discount", "amount": str(-abs(discount))})
    if delivery_fee:
        lines.append({"code": "delivery_fee", "label": "Delivery and other fees", "amount": str(delivery_fee)})
    if taxes:
        lines.append({"code": "tax", "label": "Taxes", "amount": str(taxes)})
    if tip:
        lines.append({"code": "tip", "label": "Tip for your delivery partner", "amount": str(tip)})
    return lines


@dataclass
class Receipt:
    country: str
    invoice_no: str
    issued_at: datetime
    order_code: str
    currency: str
    total: Decimal
    kitchen: dict
    customer_name: str
    delivery_address: dict
    items: list[dict]
    lines: list[dict]
    payment_method: str = ""
    # The order's city time zone (Markets); the date is printed in it.
    time_zone: str | None = None
    # Who operates BhojanGo in the country (R15: Markets setting "legal"; only the filled-in fields).
    operator: dict = field(default_factory=dict)
    # R27: refunds on the order (payments lookup order_refunds), and whether it was cancelled.
    refunds: list[dict] = field(default_factory=list)
    cancelled: bool = False

    @property
    def title(self) -> str:
        return "Tax invoice" if self.country == "IN" else "Receipt"


def _address_lines(a: dict) -> list[str]:
    street = ", ".join(x for x in (a.get("street"), a.get("area"), a.get("landmark")) if x)
    place = " ".join(x for x in (a.get("city"), a.get("state"), a.get("zip") or a.get("postal_code")) if x)
    return [x for x in (street, place, a.get("country")) if x]


def _fonts(pdf) -> None:  # type: ignore[no-untyped-def]
    """Noto Sans and the Indic Noto fonts, regular and bold, shaped by HarfBuzz."""
    for family in (BASE_FONT, *FALLBACK_FONTS):
        pdf.add_font(family, "", FONTS_DIR / f"{family}-Regular.ttf")
        pdf.add_font(family, "B", FONTS_DIR / f"{family}-Bold.ttf")
    pdf.set_fallback_fonts(list(FALLBACK_FONTS), exact_match=False)
    pdf.set_text_shaping(True)


def render(r: Receipt) -> bytes:
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos

    pdf = FPDF(format="A4" if r.country == "IN" else "Letter")
    _fonts(pdf)
    pdf.set_title(f"{r.title} {r.invoice_no}")
    pdf.set_author("BhojanGo")
    pdf.set_creation_date(r.issued_at)
    pdf.set_auto_page_break(auto=True, margin=T.PDF["margin"])
    pdf.add_page()
    width = pdf.w - pdf.l_margin - pdf.r_margin
    nl = {"new_x": XPos.LMARGIN, "new_y": YPos.NEXT}

    def font(style: str, size: float) -> None:
        # Always (re)select: a line set with a fallback font is wrapped in q/Q, which
        # restores the PDF's font without fpdf2 noticing; re-selecting writes Tf again.
        pdf.font_family = ""
        pdf.set_font(BASE_FONT, style, size)

    def text(s: str, size: float = T.PDF["size"]["body"], style: str = "", h: float = T.PDF["line"]["body"], align: str = "L") -> None:
        font(style, size)
        pdf.multi_cell(width, h, s, align=align, **nl)  # type: ignore[arg-type]

    def row(label: str, amount: str, style: str = "", size: float = T.PDF["size"]["body"]) -> None:
        font(style, size)
        y = pdf.get_y()
        pdf.multi_cell(width - T.PDF["amountColumn"], T.PDF["line"]["row"], label, new_x=XPos.RIGHT, new_y=YPos.TOP)
        bottom = pdf.get_y()
        pdf.set_xy(pdf.l_margin + width - T.PDF["amountColumn"], y)
        pdf.cell(T.PDF["amountColumn"], T.PDF["line"]["row"], amount, align="R", **nl)  # type: ignore[arg-type]
        pdf.set_y(max(bottom, y + T.PDF["line"]["row"], pdf.get_y()))

    def rule() -> None:
        pdf.ln(1)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + width, pdf.get_y())
        pdf.ln(2)

    text("BhojanGo", T.PDF["size"]["brand"], "B", T.PDF["line"]["brand"])
    text(r.title, T.PDF["size"]["title"], "B", T.PDF["line"]["title"])
    tz = ZoneInfo(r.time_zone or TIMEZONE.get(r.country, "UTC"))
    text(f"{'Invoice' if r.country == 'IN' else 'Receipt'} number: {r.invoice_no}")
    text(f"Date: {receipt_date(r.issued_at.astimezone(tz), r.country)}    Order: {r.order_code}")
    if r.payment_method:
        text(f"Paid by: {r.payment_method.replace('_', ' ')}")
    rule()

    k = r.kitchen
    text("Sold by", T.PDF["size"]["body"], "B")
    text(k.get("name", ""))
    for line in _address_lines(k.get("address") or {}):
        text(line)
    if r.country == "IN":
        text(f"FSSAI licence no.: {k.get('fssai') or 'not on file'}")
        if k.get("gstin"):
            text(f"GSTIN: {k['gstin']}")
    pdf.ln(2)
    text("Billed to", T.PDF["size"]["body"], "B")
    text(r.customer_name)
    for line in _address_lines(r.delivery_address):
        text(line)
    rule()

    row("Item", "Amount", "B")
    for it in r.items:
        qty = int(it.get("quantity", 1))
        unit = Decimal(str(it.get("unit_price", it.get("price", 0))))
        opts = ", ".join(str(o) for o in it.get("options") or [])
        name = f"{qty} x {it.get('name', 'Item')}" + (f" ({opts})" if opts else "")
        row(f"{name}  @ {money(unit, r.currency)}", money(unit * qty, r.currency))
    rule()

    for label, who, amount in bill_rows(r.lines, r.currency):  # R38: two columns; who gets it under the label
        row(label, amount)
        font("", 8)
        pdf.set_text_color(90, 100, 104)
        pdf.multi_cell(width - T.PDF["amountColumn"], 4, who, **nl)  # type: ignore[arg-type]
        pdf.set_text_color(0, 0, 0)
    rule()
    row("Total", money(r.total, r.currency), "B", T.PDF["size"]["total"])
    if r.refunds:  # R27: what came back, and what was paid after it
        for label, amount in refund_rows(r.refunds, r.currency, r.cancelled):
            row(label, amount)
        row("Total paid", money(paid_after_refunds(r.total, r.refunds)[1], r.currency), "B", T.PDF["size"]["total"])
    pdf.ln(4)
    op = r.operator or {}
    if op.get("name"):  # R15: the platform's legal entity, from Markets
        text(f"BhojanGo is operated by {op['name']}" + (f", {op['address']}" if op.get("address") else "") + ".", 8)
        ids = [f"GSTIN: {op['gstin']}" if op.get("gstin") else "", f"CIN: {op['cin']}" if op.get("cin") else ""]
        if any(ids):
            text("    ".join(i for i in ids if i), 8)
        if op.get("support_email") or op.get("support_phone"):
            text("Help: " + " · ".join(v for v in (op.get("support_email"), op.get("support_phone")) if v), 8)
    text(f"All amounts in {r.currency}.", 8)
    if r.country == "IN":
        text("This is a computer-generated invoice and needs no signature.", 8)
    return bytes(pdf.output())
