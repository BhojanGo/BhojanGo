"""R59F capture checks that look at more than the layout: is the capture what its name says, and are glyphs cut off?

    validity(root, screen, market, lang, signed_in)  ->  findings  (rule "wrong-screen" / "wrong-language")
    glyph_clip(png_path, root)                        ->  findings  (rule "clipped-glyph")

validity(): a screen in screens.json may carry
    "expect": [regex, ...]   every one must match a resource-id, text or content-desc on the screen (what proves it is this screen)
    "forbid": [regex, ...]   none may match (what proves it is NOT another screen: a restaurant page instead of the error state)
plus the checks that hold for every signed-in screen: not the sign-in screen, not "aren't available right now" (an expired session
or a market with no kitchens: unless the screen is the out-of-area one), and the language: an English or Spanish screen shows no
Indic script outside the language picker, a Telugu / Hindi / Marathi... screen shows its script.

glyph_clip(): a text node whose ink touches the first or last pixel row of its own box is cut by its container (a heading whose line
box is shorter than its glyphs: "6-digit" read "6-diait"). The uiautomator tree cannot show that (the box is simply short).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import layout_check as lc  # R63: bounds and area

SCRIPTS = {"te": "\u0c00-\u0c7f", "hi": "\u0900-\u097f", "mr": "\u0900-\u097f", "ta": "\u0b80-\u0bff", "kn": "\u0c80-\u0cff", "bn": "\u0980-\u09ff"}
INDIC = re.compile("[\u0900-\u0dff]")
SIGNED_OUT = re.compile(r"^(sign-in-screen|phone|way-phone|split-band|sign-in-title)$")
UNAVAILABLE = re.compile(r"aren.t available right now|isn.t available (right now|in your area)|not available in your area|no restaurants (are )?(open|available)", re.I)
MAP_CREDIT = re.compile(r"^\u00a9|OpenStreetMap|OpenMapTiles")
NATIVE_NAMES = {"\u0c24\u0c46\u0c32\u0c41\u0c17\u0c41", "\u0939\u093f\u0928\u094d\u0926\u0940", "\u0ba4\u0bae\u0bbf\u0bb4\u0bcd", "\u092e\u0930\u093e\u0920\u0940", "\u0c95\u0ca8\u0ccd\u0ca8\u0ca1", "\u09ac\u09be\u0982\u09b2\u09be"}  # a language's own name, as every language list shows it
LANGUAGE_UI = re.compile(r"^language-")
DESCENDER = re.compile(r"[gjpqyQ,;()$\u00a7\u00b5\u0900-\u0dff]")  # a Latin letter that hangs below the baseline, or an Indic script (its marks hang below)
_B = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


def _strings(root: ET.Element):
    for n in root.iter("node"):
        yield n, n.get("resource-id", "").split("/")[-1], (n.get("text") or "").strip(), (n.get("content-desc") or "").strip()


# R60: what only the other market shows. A US capture never shows India's country name, rupee or UPI; an India one never the
# United States, dollars or Apple Pay. (Screens that list markets by design are exempt.)
OTHER_MARKET = {
    "us": re.compile(r"(?<!comida )(?<!cocina )\bIndia\b|\u20b9|\bINR\b|\bRs\.?\s?\d|\bUPI\b|\bPaytm\b|\bPhonePe\b|\bRuPay\b|\bNet ?banking\b", re.I),
    "in": re.compile(r"\bUnited States\b|\bUSA\b|\bU\.S\.|(?<![\w])\$\s?\d|\bUSD\b|\bApple Pay\b|\bZIP\b", re.I),
}
MARKET_LISTS = {"where", "out-of-area"}

# R61: what the account's own market must show somewhere across an opposite-device leg (a phone set to the other market):
# proof the app follows the account, not the phone. Per app, only what its opposite-leg screens show (r60_matrix.py OPPOSITE_SCREENS).
OWN_MARKET = {
    ("customer", "in"): {"rupee": r"\u20b9", "UPI": r"\bUPI\b", "India": r"\bIndia\b", "Hyderabad": r"\bHyderabad\b"},
    ("customer", "us"): {"dollar": r"(?<![\w])\$\s?\d", "card or Apple Pay": r"\bcards?\b|\bApple Pay\b", "Boise": r"\bBoise\b"},
    ("rider", "in"): {"rupee": r"\u20b9", "India": r"\bIndia\b"},
    ("rider", "us"): {"dollar": r"(?<![\w])\$\s?\d", "United States": r"\bUnited States\b"},
    ("partner", "in"): {"rupee": r"\u20b9", "Hyderabad": r"\bHyderabad\b"},
    ("partner", "us"): {"dollar": r"(?<![\w])\$\s?\d", "Boise": r"\bBoise\b"},
}


def own_market_missing(app: str, market: str, texts: list[str]) -> list[str]:
    """R61: the own-market terms (OWN_MARKET) that no screen of the leg showed."""
    terms = OWN_MARKET.get((app, market), {})
    return [label for label, rx in terms.items() if not any(re.search(rx, t, re.I) for t in texts)]


def market_leaks(root: ET.Element, screen: dict, market: str) -> list[dict]:
    """"wrong-market": a screen of the {market} leg showing the other market's country name, currency or payment methods."""
    if screen["id"] in MARKET_LISTS or screen.get("pre_login") or market not in OTHER_MARKET:
        return []
    rx, out, seen = OTHER_MARKET[market], [], set()
    for _n, _rid, text, desc in _strings(root):
        for t in (text, desc):
            m = rx.search(t) if t else None
            if m and t not in seen:
                seen.add(t)
                out.append({"rule": "wrong-market", "node": t[:60], "bounds": None, "detail": f"the {market.upper()} leg shows {m.group(0)!r}: the other market's country, currency or payment method"})
    return out


def validity(root: ET.Element, screen: dict, market: str, lang: str, signed_in: bool) -> list[dict]:
    found: list[dict] = []
    nodes = list(_strings(root))
    hay = [s for _n, rid, text, desc in nodes for s in (rid, text, desc) if s]

    def has(rx: str) -> bool:
        r = re.compile(rx, re.I)
        return any(r.search(s) for s in hay)

    def add(rule: str, detail: str):
        found.append({"rule": rule, "node": screen["id"], "bounds": None, "detail": detail})

    for rx in screen.get("expect", []):
        if not has(rx):
            add("wrong-screen", f"expected /{rx}/ on the screen named {screen['id']!r}: it is some other screen")
    for rx in screen.get("forbid", []):
        if has(rx):
            add("wrong-screen", f"/{rx}/ is on the screen named {screen['id']!r}: it is some other screen or state")
    if screen["id"] == "signin-form":  # R59G: a signed-out phone in the market being captured starts on that market's phone code
        rx = r"\+91" if market == "in" else r"\+1\b"
        if not has(rx):
            add("wrong-market", f"the {market.upper()} sign-in form does not show the market's phone code (/{rx}/): GPS, SIM, locale did not decide it")
    found += market_leaks(root, screen, market)
    if signed_in and any(SIGNED_OUT.match(rid) for _n, rid, _t, _d in nodes):
        add("wrong-screen", "the sign-in screen, not a signed-in one (session ended)")
    if signed_in and screen["id"] not in ("out-of-area", "where", "home-error-offline") and any(UNAVAILABLE.search(t) for _n, _r, t, d in nodes for t in (t, d) if t):
        add("wrong-screen", "\"not available right now\": the session expired or the market has no kitchens, not the screen that was meant")
    texts = [(rid, t or d) for _n, rid, t, d in nodes if (t or d)]
    if lang in SCRIPTS:
        rx = re.compile(f"[{SCRIPTS[lang]}]")
        if texts and not any(rx.search(t) for _rid, t in texts):
            add("wrong-language", f"the capture is named _{lang} but shows no {lang} text")
    elif "language" not in screen["id"]:
        leak = [t for rid, t in texts if INDIC.search(t) and not LANGUAGE_UI.match(rid) and not rid.startswith("language") and t.strip() not in NATIVE_NAMES]
        if leak:
            add("wrong-language", f"the capture is named _{lang} but shows Indic script: {leak[0][:40]!r}")
    return found


def glyph_clip(png_path, root: ET.Element, *, pkg: str | None = None, min_ink: int = 3, regions=None) -> list[dict]:
    from PIL import Image  # Pillow, as r58_matrix

    im = Image.open(png_path).convert("RGB")
    W, H = im.size
    px = im.load()
    out, seen = [], set()
    # a row of a scroller cut by the scroller's own edge is a row scrolled half out of view, not a clipped glyph
    cut_by_edge: set = set()

    def mark(el, sb):
        b = _B.match(el.get("bounds", ""))
        nsb = tuple(map(int, b.groups())) if (b and el.get("scrollable") == "true") else sb
        if sb is not None and b:
            x0, y0, x1, y1 = map(int, b.groups())
            if y1 >= sb[3] - 1 or y0 <= sb[1] + 1 or x0 <= sb[0] + 1 or x1 >= sb[2] - 1:
                cut_by_edge.add(el)
        for c in el:
            mark(c, nsb)

    mark(root, None)
    # R66: a row scrolled under a fixed bar (a Save footer drawn over the form's foot) shows the bar's pixels, not its own: the bar's
    # "Save" ink on the row's last pixel row was judged a cut "City" (pixel 7 at text 2.0). Fixed bars: app nodes outside every scroller,
    # a band of the screen, not an ancestor of the row.
    parent = {c: p_ for p_ in root.iter() for c in p_}
    in_scroller: set = set()

    def under(el, inside):
        if inside:
            in_scroller.add(el)
        for c in el:
            under(c, inside or el.get("scrollable") == "true")

    under(root, False)
    bars = []
    for el in root.iter("node"):
        b = _B.match(el.get("bounds", ""))
        if el in in_scroller or not b or el.get("scrollable") == "true" or (pkg and el.get("package") != pkg):
            continue
        bx = tuple(map(int, b.groups()))
        if 0 < (bx[2] - bx[0]) * (bx[3] - bx[1]) < W * H * 0.3 and any(c.get("clickable") == "true" or c is el for c in el.iter("node")):
            bars.append((el, bx))

    def covered(n, bx):
        anc = set()
        p_ = parent.get(n)
        while p_ is not None:
            anc.add(p_)
            p_ = parent.get(p_)
        return n in in_scroller and any(el not in anc and el is not n and min(bx[3], b_[3]) > max(bx[1], b_[1]) and min(bx[2], b_[2]) > max(bx[0], b_[0])
                                        for el, b_ in bars)

    for n in root.iter("node"):
        if n in cut_by_edge:
            continue
        text = (n.get("text") or "").strip()
        m = _B.match(n.get("bounds", ""))
        if not text or not m or (pkg and n.get("package") != pkg):
            continue
        if MAP_CREDIT.search(text):
            continue  # the map's own credit line is drawn by the map library, small, over tiles: not the app's text
        x0, y0, x1, y1 = map(int, m.groups())
        if covered(n, (x0, y0, x1, y1)):
            continue
        x0, x1, y0, y1 = max(0, x0), min(W, x1), max(0, y0), min(H, y1)
        if x1 - x0 < 16 or y1 - y0 < 14 or (x1 - x0) * (y1 - y0) > W * H * 0.25 or n.get("class") == "android.widget.EditText":
            continue
        if n.get("clickable") == "true" and (n.get("resource-id") or n.get("content-desc")):
            continue  # a button's own box (border and fill); its label is judged as the child text node
        # the background: the commonest colour on the box's own border
        border = [px[x, y0] for x in range(x0, x1, 3)] + [px[x, y1 - 1] for x in range(x0, x1, 3)] + [px[x0, y] for y in range(y0, y1, 3)] + [px[x1 - 1, y] for y in range(y0, y1, 3)]
        bg = max(set(border), key=border.count)
        if border.count(bg) < len(border) * 0.5:
            continue  # text on a photo or a gradient: not judged

        if any(min(y1, rb[3]) > max(y0, rb[1]) and min(x1, rb[2]) > max(x0, rb[0]) for _name, rb in (regions or [])):
            continue  # R61: the navigation bar's handle is drawn over the bottom of the box: system UI, not a cut glyph

        # R61: the text's own colour: the commonest colour of the middle band that is unlike the band's background. Ink on an edge
        # row is a pixel of THAT colour: a pill's border, its rounded corners (the screen behind them) and a banner edge are not.
        mid = [px[x, y] for y in range(y0 + (y1 - y0) * 35 // 100, max(y0 + (y1 - y0) * 65 // 100, y0 + 1)) for x in range(x0, x1)]
        mbg = max(set(mid[::3]), key=mid[::3].count)
        marks_ = [c for c in mid if max(abs(c[i] - mbg[i]) for i in range(3)) > 90]
        if not marks_:
            continue
        tc = max(set(marks_[::2]), key=marks_[::2].count)

        ymid = (y0 + y1) // 2
        near = lambda c: max(abs(c[i] - tc[i]) for i in range(3)) <= 60  # noqa: E731

        def row(y: int):
            """(ink pixels, longest run) of the box's row y: ink = the text's colour. A run that starts at a side of the box where the
            middle of the box is NOT the text's colour is the screen behind a rounded corner (a white page round a teal pill, white text)."""
            n = run = best = 0
            start = x0
            for x in range(x0, x1 + 1):
                if x < x1 and near(px[x, y]):
                    if run == 0:
                        start = x
                    run += 1
                    continue
                if run:
                    corner = (start == x0 and not near(px[x0, ymid])) or (x == x1 and not near(px[x1 - 1, ymid]))
                    if not corner:
                        n += run
                        best = max(best, run)
                run = 0
            return n, best

        def ink(y: int) -> int:
            return row(y)[0]

        total = sum(ink(y) for y in range(y0, y1, 2))
        if total > (x1 - x0) * (y1 - y0) / 2 * 0.6:
            continue  # a filled shape, not text
        for where, y in (("bottom", y1 - 1), ("top", y0)):
            if where == "bottom" and not DESCENDER.search(text):
                continue  # R61: "4", "Ready", "EN" have nothing below the baseline to cut: ink on the last row is the baseline sitting on the box's edge
            k, longest = row(y)
            if longest >= 0.45 * (y1 - y0):
                continue  # R61: one long unbroken run is a border or an underline (a pill, a selected tab), not the stems and arcs of a cut glyph
            if min_ink <= k <= (x1 - x0) * 0.5 and (n.get("bounds"), where) not in seen:  # a full-width line is a border, not a glyph
                seen.add((n.get("bounds"), where))
                out.append({"rule": "clipped-glyph", "node": text[:60], "bounds": n.get("bounds"),
                            "detail": f"ink on the {where} pixel row of its own box: its {'descenders' if where == 'bottom' else 'ascenders'} are cut off"})
    return out


# ── R62: the checkout bill, read from every dump of the scroll (at 2.0 on a small phone no one screen holds it) ──
FEE_CODES = {"platform_fee", "service_fee", "customer_fee", "min_platform_fee", "late_night_fee"}
TAX_CODES = {"tax", "gst_food", "gst_fees"}
_MONEY = re.compile(r"([-−]?)\s*[₹$]\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)")


def money_value(text: str):
    """The last amount in a bill cell ("₹30.00 ₹0.00": a struck price, then the one paid), as a Decimal; None if none."""
    from decimal import Decimal
    found = _MONEY.findall(text or "")
    if not found:
        return None
    sign, digits = found[-1]
    v = Decimal(digits.replace(",", ""))
    return -v if sign else v


def _rid(n: ET.Element) -> str:
    return (n.get("resource-id") or "").split("/")[-1]


def bill_rows(roots) -> tuple[dict, object]:
    """{line code: amount} and the total, from the FairBill's test ids (bill-label-<code>, then its bill-amount; bill-total).

    Read in document order, not by nesting: UiAutomator lists a row's label and amount after the bill-line node (often a
    leaf), not inside it, so each label takes the next amount. One code can have several lines (India: "GST on food" and
    "GST on fees" are both `tax`): a line is its code and label text, so the same line seen in two dumps counts once and
    two lines of one code are added up."""
    lines, total = {}, None
    for root in roots:
        key = None
        for n in root.iter("node"):
            r = _rid(n)
            if r.startswith("bill-label-"):
                key = (r[len("bill-label-"):], (n.get("text") or n.get("content-desc") or "").strip())
            elif r == "bill-amount" and key:
                amount = money_value(n.get("text") or n.get("content-desc") or "")
                if amount is not None:
                    lines[key] = amount
                key = None
            elif r == "bill-total":
                v = money_value(n.get("text") or n.get("content-desc") or "")
                if v is not None:
                    total = v
    rows: dict = {}
    for (code, _label), amount in lines.items():
        rows[code] = rows.get(code, 0) + amount
    return rows, total


def bill_check(roots, screen_id: str) -> list[dict]:
    """The full bill (food, delivery, a platform fee, tax or GST, tip) and its lines adding up to the total exactly."""
    rows, total = bill_rows(roots)
    out = []

    def add(detail):
        out.append({"rule": "bill", "node": screen_id, "bounds": None, "detail": detail})

    need = [("food", {"food"}), ("delivery", {"delivery_fee"}), ("platform fee", FEE_CODES), ("tax/GST", TAX_CODES), ("tip", {"tip"})]
    missing = [name for name, codes in need if not codes & rows.keys()]
    if missing:
        add(f"the bill lacks {', '.join(missing)} (lines seen: {', '.join(sorted(rows)) or 'none'})")
    if total is None:
        add("no bill total seen")
    elif rows and sum(rows.values()) != total:
        add(f"the lines add up to {sum(rows.values())}, the total says {total}")
    return out


def settled_check(root: ET.Element, screen: dict, pkg: str | None) -> list[dict]:
    """R62: never a capture of a spinner or a disabled button the screen is about (checkout: the bill loaded, Pay enabled)."""
    out = []
    if screen.get("no_spinner"):
        if any(n.get("class") == "android.widget.ProgressBar" and (pkg is None or n.get("package") == pkg) for n in root.iter("node")):
            out.append({"rule": "still-loading", "node": screen["id"], "bounds": None, "detail": "a spinner is on screen: captured before it loaded"})
    for rx in screen.get("enabled", []):
        pat = re.compile(rx)
        hits = [n for n in root.iter("node") if pat.search(_rid(n))]
        if not hits:
            out.append({"rule": "still-loading", "node": screen["id"], "bounds": None, "detail": f"no /{rx}/ on screen"})
        elif all(n.get("enabled") == "false" for n in hits):
            out.append({"rule": "still-loading", "node": screen["id"], "bounds": None, "detail": f"/{rx}/ is disabled"})
    return out


# ── R63: what the picture shows but the tree hides ───────────────────────────────────────────────────────────────────────────
TRUNC = re.compile(r"\[truncated\] ([^|]*?) \| (.*)$")


def truncated(log: str, allow=()) -> list[dict]:
    """A label, button, tab or nav item cut to "ORDE…". The tree holds the whole string, so the app says so itself (the shared
    Text, outside production: "[truncated] <testID> | <text>"). Long free text passes longText and never reports; a testID in
    the screen's allow_ellipsis (names on cards) is allowed too."""
    out, seen = [], set()
    for ln in log.splitlines():
        m_ = TRUNC.search(ln)
        if not m_:
            continue
        rid, text = m_.group(1).strip(), m_.group(2).strip()
        if (rid, text) in seen or (rid and any(re.search(a, rid) for a in allow)):
            continue
        seen.add((rid, text))
        out.append({"rule": "truncated", "node": rid or text, "bounds": None, "detail": f"ends in an ellipsis: {text[:60]}"})
    return out


def _vertical_box(el, parents, window):
    """The part of the screen this node can show in: the app window cut by every vertically scrolling ancestor."""
    top, bottom = window
    a = parents.get(el)
    while a is not None:
        b = lc.bounds(a)
        if a.get("scrollable") == "true" and b and (b[3] - b[1]) > 0:
            top, bottom = max(top, b[1]), min(bottom, b[3])
        a = parents.get(a)
    return top, bottom


def never_whole(dumps: list, pkg: str | None) -> list[dict]:
    """Text partly outside what can show it (a heading half under the top of its scroller, "Not done yet" cut by a card's
    scrolling edge) in every capture of the screen: the top, every scroll step and the end. Text seen whole in any one of
    them was only scrolled past. Only the vertical cut is judged (a chip row scrolls sideways by design)."""
    part, whole = {}, set()
    for root in dumps:
        parents = {c: p for p in root.iter() for c in p}
        views = [lc.bounds(n) for n in root.iter("node") if n.get("resource-id") == "android:id/content" and lc.bounds(n)]
        window = (min(b[1] for b in views), max(b[3] for b in views)) if views else (0, 10 ** 6)
        for n in root.iter("node"):
            text = (n.get("text") or "").strip()
            b = lc.bounds(n)
            if not text or not b or (pkg and n.get("package") != pkg) or b[3] - b[1] < 8 or b[2] - b[0] < 8:
                continue
            key = (n.get("resource-id") or "", text)
            top, bottom = _vertical_box(n, parents, window)
            if b[3] <= top + 2 or b[1] >= bottom - 2:
                continue  # wholly out of view: scrolled away, not cut
            if b[1] >= top - 2 and b[3] <= bottom + 2:
                whole.add(key)
            else:
                part.setdefault(key, {"bounds": n.get("bounds"), "cut": "top" if b[1] < top - 2 else "bottom"})
    return [{"rule": "cut-off", "node": t[:60], "bounds": v["bounds"], "detail": f"never seen whole: cut at the {v['cut']} in every capture"}
            for (rid, t), v in part.items() if (rid, t) not in whole]


# ── R64: a focused text field is fully visible above the keyboard ──
# R63's report said the rider code boxes showed at 2.0 on a small phone; they sat under the keyboard and no check looked.
# The rule: when a field has focus (the keyboard is up), the field, and the screen's submit button when it has one, are wholly
# on the screen above the keyboard. A code screen's real field is a 1x1 hidden input behind six boxes: the boxes (the visible
# node with the same label) are judged instead.
SUBMIT_IDS = ("verify", "send-code")
# the visible stand-in of a hidden field (the six boxes over the code screens' hidden input, which Android's dump leaves out)
PROXY_IDS = ("code-boxes",)


def _keyboard_top(regions, height: int) -> int:
    tops = [b[1] for name, b in (regions or []) if name == "keyboard"]
    return min(tops) if tops else height


def _shown_for(field: ET.Element, root: ET.Element, dpi: int | None) -> ET.Element:
    """The node the person sees for a focused field: itself, or for a tiny hidden input the visible node with its label."""
    b = lc.bounds(field)
    tiny = 4 * (dpi or 160) / 160
    if b and (b[2] - b[0]) > tiny and (b[3] - b[1]) > tiny:
        return field
    label = field.get("content-desc") or ""
    same = [n for n in root.iter("node") if n is not field and label and n.get("content-desc") == label and lc.bounds(n)]
    same = [n for n in same if (lambda q: (q[2] - q[0]) > tiny and (q[3] - q[1]) > tiny)(lc.bounds(n))]
    return max(same, key=lambda n: (lambda q: (q[2] - q[0]) * (q[3] - q[1]))(lc.bounds(n))) if same else field


def focused_visible(root: ET.Element, regions, width: int, height: int, dpi: int | None = None, pkg: str | None = None,
                    natural: dict | None = None) -> list[dict]:
    """`natural`: a field's whole height (px) by its id or label, seen before it was tapped: a field touching its scroller's edge is
    cut only when it shows less than that (Android scrolls a focused field exactly to the edge); unknown: less than 40 dp."""
    kb = _keyboard_top(regions, height)
    if kb >= height:
        return []  # no keyboard: no field is being typed in
    parents = {c: p for p in root.iter() for c in p}
    out = []
    fields = [n for n in root.iter("node") if n.get("focused") == "true" and "EditText" in (n.get("class") or "")
              and (pkg is None or n.get("package") == pkg)]
    if not fields:
        fields = [n for n in root.iter("node") if _rid(n) in PROXY_IDS and (pkg is None or n.get("package") == pkg)]
    if not fields:  # the keyboard is up for a field that is not on the screen at all (scrolled away: the dump leaves it out)
        return [{"rule": "focused-hidden", "node": "field", "bounds": None, "detail": "the keyboard is up and no focused field shows"}]
    for f in fields:
        shown = _shown_for(f, root, dpi)
        b = lc.bounds(shown)
        name = _rid(f) or f.get("content-desc") or "field"
        if not b or b[2] <= b[0] or b[3] <= b[1]:
            out.append({"rule": "focused-hidden", "node": name, "bounds": None, "detail": "the focused field is not on the screen"})
            continue
        top, bottom = _vertical_box(shown, parents, (0, height))
        # the dump clips a node to its scroller: a field touching the scroller's edge and shorter than it is whole is cut by it
        whole = (natural or {}).get(_rid(shown) or shown.get("content-desc") or "") or 40 * (dpi or 160) / 160
        cut = (b[1] <= top or b[3] >= bottom) and (b[3] - b[1]) < whole - 2
        if b[3] > kb or b[1] < 0 or cut:
            where = "under the keyboard" if b[3] > kb else "scrolled out of view"
            out.append({"rule": "focused-hidden", "node": name, "bounds": shown.get("bounds"),
                        "detail": f"the focused field is {where} (field ends at {b[3]}, keyboard starts at {kb})"})
    if fields:  # the button that sends what was typed shows with it (the sign-in and code screens)
        subs = [n for n in root.iter("node") if _rid(n) in SUBMIT_IDS and lc.bounds(n)]
        if subs and not any(lc.bounds(n)[3] <= kb and lc.bounds(n)[1] >= 0 for n in subs):
            n = subs[0]
            out.append({"rule": "focused-hidden", "node": _rid(n), "bounds": n.get("bounds"),
                        "detail": f"the submit button is under the keyboard (ends at {lc.bounds(n)[3]}, keyboard starts at {kb})"})
    return out


# ── R64: iOS wording ──
ANDROID_WORDS = re.compile(r"\bGoogle Pay\b|\bPlay Store\b|\bGoogle Play\b|\bAndroid\b", re.I)
WALLET_SCREENS = {"account-payments"}


def ios_wording(root: ET.Element, screen: str, market: str) -> list[dict]:
    """On an iPhone or iPad: no Android words; on the ways-to-pay list Apple Pay shows in the US market and not in India."""
    out = []
    texts = [(t or d) for _n, _r, t, d in _strings(root)]
    for t in texts:
        if t and ANDROID_WORDS.search(t):
            out.append({"rule": "ios-wording", "node": t[:60], "bounds": None, "detail": "Android wording on iOS"})
    if screen in WALLET_SCREENS:
        has = any("Apple Pay" in (t or "") for t in texts)
        if market == "us" and not has:
            out.append({"rule": "apple-pay", "node": screen, "bounds": None, "detail": "Apple Pay missing on the US ways to pay"})
        if market != "us" and has:
            out.append({"rule": "apple-pay", "node": screen, "bounds": None, "detail": "Apple Pay shown outside the US"})
    return out
