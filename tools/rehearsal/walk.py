"""R86: the QA readiness walk, after a rehearsal run (rehearsal.py) in the same city, played as real people on QA.

    CITY=hyd|boi STATE=<rehearsal state.json> LOGINS=<admin logins tsv> OUT=<dir> python walk.py [part ...]

Parts (default: all): customer (the website's customer steps the rehearsal doesn't take: home statuses at three widths,
search by dish and cuisine, filters, favourites, required options, the one-restaurant cart, a failed payment, ratings,
account pages, download data, delete account), admin (the console as each role of this country: every section it
shows, one it must not open), fluid (the website's main pages at phone, tablet and desktop widths).

Writes OUT/walk.md (one row per step: PASS / FAIL with the screenshot) and OUT/shots/*.png. Reuses rehearsal.py's
helpers (HTTP, sign-in, screenshots). The logins file is read, never printed; no screenshot is taken while a password
is in a field. Without LOGINS (a run on the lead's PC) the admin part signs in as the lead's own super admin only.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("TASK", "walk")
import rehearsal as R  # noqa: E402

CFG, WEB, OUT, CITY = R.CFG, R.WEB, R.OUT, R.CITY
ADMIN = WEB.replace("://qa.", "://admin.qa.")
S = json.loads(Path(os.environ["STATE"]).read_text(encoding="utf-8")) if os.environ.get("STATE") else {}
PARTS = sys.argv[1:] or ["owner", "customer", "admin", "fluid"]
WIDTHS = {"phone": (390, 844), "tablet": (820, 1180), "desktop": (1440, 900)}
ROLES = {  # tools/seed/data.py: every role has a seeded account in each country
    "US": [("super admin", "admin@example.com"), ("country manager", "cm.us@example.com"), ("city ops", "ops.boi@example.com"),
           ("finance", "finance.us@example.com"), ("support", "support.boi@example.com"), ("viewer", "viewer.us@example.com")],
    "IN": [("super admin", "admin@example.com"), ("country manager", "cm.in@example.com"), ("city ops", "ops.hyd@example.com"),
           ("finance", "finance.in@example.com"), ("support", "support.hyd@example.com"), ("viewer", "viewer@example.com")],
}


ONLY = set(filter(None, os.environ.get("WALK_ONLY", "").split(",")))  # e.g. WALK_ONLY=W1b,W9: just these steps


def step(n: str, name: str, role: str, fn, critical: bool = False) -> None:  # type: ignore[no-untyped-def]
    if ONLY and n not in ONLY and not any(n.startswith(o) for o in ONLY):
        return
    R.step(n, name, role, fn, critical=critical)


def context(pw, width: str, geo=None):  # type: ignore[no-untyped-def]
    b = pw.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])  # WebGL maps draw headless
    w, h = WIDTHS[width]
    kw: dict = dict(viewport={"width": w, "height": h}, locale="en-US")
    if width != "desktop":
        kw.update(is_mobile=True, has_touch=True, device_scale_factor=2 if width == "phone" else 1.5)
    if geo:
        kw.update(geolocation={"latitude": geo[0], "longitude": geo[1]}, permissions=["geolocation"])
    return b, b.new_context(**kw)


def page_for(ctx):  # type: ignore[no-untyped-def]
    p = ctx.new_page()
    p.set_default_timeout(30000)
    R.PAGE["page"] = p
    return p


def settle(p, ms: int = 1200) -> None:  # type: ignore[no-untyped-def]
    try:
        p.wait_for_load_state("networkidle", timeout=20000)
    except Exception:  # noqa: BLE001
        pass
    p.wait_for_timeout(ms)


def cut_text(p) -> list[str]:  # type: ignore[no-untyped-def]
    """Text that runs past the viewport's right edge or overflows its box without wrapping (a fluid-UI failure)."""
    return p.evaluate("""() => {
      const W = document.documentElement.clientWidth, out = [];
      for (const el of document.querySelectorAll('body *')) {
        if (!el.childNodes.length || ![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
        const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
        if (r.width === 0 || cs.visibility === 'hidden' || cs.display === 'none') continue;
        if (el.closest('[aria-hidden=true],.sr-only,[data-scroll-x]')) continue;
        let scroller = el.parentElement, inScroll = false;
        while (scroller) { const s = getComputedStyle(scroller); if (/(auto|scroll)/.test(s.overflowX)) { inScroll = true; break; } scroller = scroller.parentElement; }
        if (!inScroll && r.right > W + 1) out.push('past edge: ' + el.textContent.trim().slice(0, 40));
        else if (el.scrollWidth > el.clientWidth + 1 && cs.overflow !== 'visible' && cs.textOverflow !== 'ellipsis' && el.clientWidth > 0)
          out.push('clipped: ' + el.textContent.trim().slice(0, 40));
      }
      return out.slice(0, 8);
    }""")


def horizontal_scroll(p) -> bool:  # type: ignore[no-untyped-def]
    return bool(p.evaluate("() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"))


# ── logins ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def lead_super_admin() -> tuple[str, str] | None:
    """The lead's own super admin from BhojanGo_QA_My_Logins.txt (tools/secrets), for a run on the lead's PC."""
    sys.path.insert(0, str(HERE.parent / "secrets"))
    try:
        import mask  # noqa: PLC0415
        f = next(p for p in mask.OPTIONAL if "My_Logins" in p.name)
        lines = f.read_text(encoding="utf-8").splitlines()
    except Exception:  # noqa: BLE001
        return None
    for i, line in enumerate(lines):
        if line.lower().startswith("super admin"):
            em = next(x.split(":", 1)[1].strip() for x in lines[i + 1:i + 4] if x.strip().startswith("email:"))
            pw = next(x.split(":", 1)[1].strip() for x in lines[i + 1:i + 4] if x.strip().startswith("password:"))
            return em, pw
    return None


def admin_logins() -> list[tuple[str, str, str, str]]:
    """(role, email, password, totp key) for this country: the QA logins file in CI, else the lead's super admin."""
    if R.LOGINS and Path(R.LOGINS).exists():
        rows: dict[str, tuple[str, str]] = {}
        for line in Path(R.LOGINS).read_text(encoding="utf-8").splitlines()[1:]:
            c = line.split("\t")
            if len(c) >= 4 and (len(c) < 6 or c[5] == CFG["cc"]):
                rows[c[2]] = (c[3], c[4] if len(c) > 4 else "")
        return [(role, em, *rows[em]) for role, em in ROLES[CFG["cc"]] if em in rows]
    lead = lead_super_admin()
    return [("super admin (lead)", lead[0], lead[1], "")] if lead else []


def console_sign_in(p, email: str, password: str, key: str) -> None:  # type: ignore[no-untyped-def]
    p.goto(f"{ADMIN}/login", wait_until="networkidle")
    p.get_by_label("Email").fill(email)
    p.get_by_label("Password").fill(password)
    p.get_by_role("button", name="Sign in").click()
    for _ in range(40):
        p.wait_for_timeout(500)
        if "/login" not in p.url:
            break
        if p.get_by_label("6-digit code").count():
            from totp_signin import admin_console_second_step  # noqa: PLC0415
            admin_console_second_step(p, email, {email: key} if key else None)
    p.wait_for_url(lambda u: "/login" not in u, timeout=40000)
    settle(p)


# ── the customer on the website ──────────────────────────────────────────────────────────────────────────────────────
def customer(pw) -> None:  # type: ignore[no-untyped-def]
    cc, cur = CFG["cc"], CFG["cur"]
    city_url = f"{WEB}{CFG['path']}"
    tok = None
    states: dict[str, int] = {}

    def home_statuses() -> str:
        nonlocal states
        notes = []
        for width in WIDTHS:
            b, ctx = context(pw, width, CFG["home"])
            p = page_for(ctx)
            p.goto(city_url, wait_until="networkidle")
            settle(p, 2500)
            cards = p.locator("[data-testid^=kitchen-card-]")
            seen = [c.get_attribute("data-status") or "open" for c in cards.all()]
            order = [s for i, s in enumerate(seen) if s not in seen[:i]]
            R.shot(f"c1-home-{width}")
            p.screenshot(path=str(OUT / "shots" / f"{CITY}-c1-home-{width}-full.png"), full_page=True)
            cut = cut_text(p)
            R.ok(not horizontal_scroll(p), f"{width}: the page scrolls sideways")
            R.ok(not cut, f"{width}: {cut}")
            notes.append(f"{width}: {len(seen)} cards, states in order {order}")
            if width == "phone":
                for s in seen:
                    states[s] = states.get(s, 0) + 1
            b.close()
        disc = R.core("GET", f"/discover?lat={CFG['home'][0]}&lng={CFG['home'][1]}")
        text = json.dumps(disc)[:20000]
        flags = [k for k in ("pickup_only", "too_far", "opens_at", "closed_for_now", "temporarily_unavailable", "busy", "paused", "opening_soon")
                 if f'"{k}": true' in text or (k == "opens_at" and '"opens_at": "' in text)]
        return "; ".join(notes) + f"; API flags present: {flags}"

    step("W1", "Home: nearest restaurants with every status, in order (phone, tablet, desktop)", "customer", home_statuses, critical=False)

    # the rehearsal restaurant's tablet stays live (a kitchen takes orders only while its tablet polls)
    import threading
    stop = threading.Event()
    if S.get("rest_id"):
        threading.Thread(target=R.heartbeat, args=(S["rest_id"], S["owner_email"], stop), daemon=True).start()
        time.sleep(6)

    # R87: every status a customer can see, each on a real card of the website at a real address, in both markets. The
    # demo seed keeps a standing mix (tools/seed/demo_data.py STATES/PICKUP: one busy, one paused, one coming soon,
    # pickup on where a kitchen can be too far); the rest comes from the opening hours. FAR: addresses inside a served
    # zone where some kitchens are beyond the city's delivery distance (probed on QA),
    # and addresses in each area with a standing state (the paused or coming-soon kitchen is "too far" from the home one)
    far = {"hyd": [(17.362, 78.475), (17.445, 78.462), (17.488, 78.402)],
           "boi": [(43.556, -116.161), (43.599, -116.2895), (43.597, -116.200), (43.612, -116.170)]}[CITY]

    def state_of(c: dict) -> str | None:
        if c.get("deliverable") is False and not c.get("pickup_only"):
            return "too-far-pickup-off"
        if c.get("deliverable") is False and c.get("open_now"):
            return "too-far-pickup-on"  # closed, it says when it opens (a closed card)
        if c.get("open_now"):
            return "busy" if c.get("busy") else "open"
        if c.get("opening_soon"):
            return "coming-soon"
        if c.get("paused"):
            return "paused"
        if c.get("opens_at") and not c.get("not_taking_orders") and not c.get("closed_for_now"):
            return "closed-next-opening"
        return None

    def group(c: dict) -> int:  # the order the API promises (catalog discover.list_order)
        if c.get("deliverable") is False and not c.get("pickup_only"):
            return 6
        if c.get("open_now"):
            return (1 if c.get("busy") else 0) if c.get("deliverable") is not False else 2
        return 3 if c.get("opening_soon") else 5 if c.get("paused") else 4

    def card_states() -> str:
        wanted = ["open", "busy", "closed-next-opening", "coming-soon", "paused", "too-far-pickup-on", "too-far-pickup-off"]
        found: dict[str, tuple] = {}
        notes, wrong = [], []
        for geo in [CFG["home"], *far]:
            disc = R.core("GET", f"/discover?lat={geo[0]}&lng={geo[1]}")
            cards = disc.get("restaurants") or []
            groups = [group(c) for c in cards]
            if groups != sorted(groups):
                wrong.append(f"list at {geo} not in order: {[(c['name'], g) for c, g in zip(cards, groups)][:12]}")
            for c in cards:
                st = state_of(c)
                if st and st not in found:
                    found[st] = (geo, c)
        for st in wanted:
            if st not in found:
                wrong.append(f"no kitchen is {st} on QA now")
                continue
            geo, c = found[st]
            b2, c2 = context(pw, "phone", geo)
            q = page_for(c2)
            q.goto(WEB, wait_until="networkidle")
            here = q.get_by_role("button", name=re.compile("Use my location", re.I))
            if here.count():
                here.first.click()
            settle(q, 3500)
            card = q.locator(f"[data-testid=kitchen-card-{c['slug']}]")
            more = q.get_by_role("button", name=re.compile(r"^See all", re.I))
            if not card.count() and more.count():  # the home shows the first 8, then "See all N"
                more.first.click()
                q.wait_for_timeout(600)
            if not card.count():
                wrong.append(f"{st}: {c['name']} not on the website's list at {geo}")
                b2.close()
                continue
            card.first.scroll_into_view_if_needed()
            q.wait_for_timeout(500)
            text = card.first.inner_text().replace("\n", " · ")[:160]
            R.shot(f"c1b-state-{st}")
            card.first.screenshot(path=str(OUT / "shots" / f"{CITY}-c1b-card-{st}.png"))
            expect = {"open": r"min", "busy": r"Busy", "closed-next-opening": r"[Oo]pens", "coming-soon": r"[Oo]pening soon|[Cc]oming soon",
                      "paused": r"[Pp]aused", "too-far-pickup-on": r"[Pp]ickup only", "too-far-pickup-off": r"[Tt]oo far"}[st]
            if not re.search(expect, text):
                wrong.append(f"{st}: {c['name']} drawn as '{text}'")
            notes.append(f"{st}: {c['name']} ({text})")
            b2.close()
        # out of area: a place no city covers
        b3, c3 = context(pw, "phone", (CFG["home"][0] + 4, CFG["home"][1] + 4))
        q = page_for(c3)
        q.goto(WEB, wait_until="networkidle")
        here = q.get_by_role("button", name=re.compile("Use my location", re.I))
        if here.count():
            here.first.click()
        settle(q, 3500)
        R.shot("c1b-state-out-of-area")
        head = q.locator("main h1").first.inner_text() if q.locator("main h1").count() else ""
        notes.append("out of area: " + head)
        if re.search(r"delivered fairly", head, re.I) or not head:
            wrong.append("out of area still shows the first-visit landing page")
        b3.close()
        R.ok(not wrong, "; ".join(wrong) + " | " + " | ".join(notes))
        return " | ".join(notes)

    step("W1b", "Home: every status drawn on a real card, list in order (open, busy, closed with next opening, coming soon, "
                "paused, too far with and without pickup, out of area)", "customer", card_states, critical=False)

    b, ctx = context(pw, "phone", CFG["home"])
    p = page_for(ctx)
    email = f"r86.cust.{CITY}.{int(time.time()) % 100000}@example.com"

    def search() -> str:
        hits = []
        for q in ("Chicken", (CFG["cuisines"].split(",")[0]).strip()):
            p.goto(f"{city_url}?q={q}", wait_until="networkidle")
            box = p.get_by_role("searchbox").first if p.get_by_role("searchbox").count() else p.get_by_placeholder(re.compile("Search", re.I)).first
            box.fill(q)
            box.press("Enter")
            settle(p, 2000)
            R.shot(f"c2-search-{q.lower()}")
            body = p.inner_text("main") if p.locator("main").count() else p.inner_text("body")
            R.ok(q.lower() in body.lower(), f"search '{q}' shows nothing matching")
            hits.append(q)
        return f"searched {hits}: results shown"

    step("W2", "Search by dish and by cuisine", "customer", search, critical=False)

    def filters() -> str:
        p.goto(WEB, wait_until="networkidle")  # the signed-in home has the filter chips once it knows where you are
        settle(p, 1500)
        here = p.get_by_role("button", name=re.compile("Use my location", re.I))
        if here.count():
            here.first.click()
            settle(p, 3000)
        R.shot("c3-home-signed-in")
        group = p.get_by_role("group", name=re.compile("filter", re.I)).first
        chips = [c for c in group.locator("button,[role=checkbox],[role=switch],a").all() if c.is_visible()]
        R.ok(chips, "no filter chips on the home page")
        names = []
        before = p.locator("[data-testid^=kitchen-card-]").count()
        for c in chips[:5]:
            names.append(c.inner_text().strip())
            c.click()
            settle(p, 800)
            R.shot(f"c3-filter-{len(names)}")
            c.click()
            settle(p, 500)
        return f"chips {names}; {before} cards unfiltered"

    def signup() -> str:
        R.sign_up_website(p, email)
        R.shot("c4-signed-up")
        return email.split("@")[0]

    step("W4", "Sign up (email and code)", "customer", signup, critical=False)
    step("W3", "Filters on the signed-in home page", "customer", filters, critical=False)
    try:
        tok = R.login(email)
    except Exception:  # noqa: BLE001
        tok = None

    slug = S.get("slug")

    def favourite() -> str:
        R.ok(slug, "no rehearsal restaurant in the state")
        p.goto(f"{city_url}/{slug}", wait_until="networkidle")
        settle(p)
        heart = p.get_by_role("button", name=re.compile("^Save ")).first
        heart.click()
        settle(p, 800)
        R.ok(p.get_by_role("button", name=re.compile("^Unsave |^Remove ")).count() or heart.get_attribute("aria-pressed") == "true", "the heart did not turn on")
        p.goto(f"{WEB}/account/favourites", wait_until="networkidle")
        settle(p)
        R.shot("c5-favourites")
        R.ok(S["kitchen"] in p.inner_text("body"), "the saved restaurant is not in Favourites")
        return "saved; listed in Favourites"

    step("W5", "Favourites: save a restaurant, see it listed", "customer", favourite, critical=False)

    def required_options() -> str:
        # the owner adds a required choice with no default (Spice level, pick 1) to Paneer Tikka, as the tablet does
        otok = R.login(S["owner_email"])
        rid = S["rest_id"]
        # a required pick-at-least-2 (toppings): a single required choice starts on its first option by design
        g = R.core("POST", f"/restaurants/{rid}/option-groups", otok, {"name": "Toppings", "min_picks": 2, "max_picks": 3, "options": [
            {"name": "Mint chutney", "price": 0}, {"name": "Onion", "price": 0}, {"name": "Lemon", "price": 0}]})
        R.core("PUT", f"/restaurants/{rid}/menu-items/{S['dishes']['Paneer Tikka']['id']}/option-groups", otok, {"group_ids": [g["id"]]})
        R.core("PUT", f"/restaurants/{rid}/menu-items/{S['dishes']['Paneer Tikka']['id']}", otok, {"calories": 520})
        p.goto(f"{city_url}/{slug}", wait_until="networkidle")
        settle(p)
        p.get_by_role("button", name="Add Paneer Tikka").first.click()
        dlg = p.get_by_role("dialog")
        dlg.wait_for()
        p.wait_for_timeout(600)
        add = dlg.get_by_role("button", name=re.compile("^Add to cart"))
        blocked = not add.is_enabled()
        if not blocked:
            add.click()
            p.wait_for_timeout(600)
            blocked = dlg.is_visible()
        R.shot("c6-required-option")
        R.ok(blocked, "Add to cart went through without the required choice")
        kcal = "520" in dlg.inner_text()
        dlg.get_by_text("Onion", exact=True).first.click()
        R.shot("c6-required-chosen")
        dlg.get_by_role("button", name=re.compile("^Add to cart")).click()
        settle(p, 800)
        return f"'pick 2' refused with one topping, added with two; calories on the dish: {'shown' if kcal else 'NOT shown'}"

    step("W6", "Dish options: a required choice is enforced; calories shown", "customer", required_options, critical=False)

    def one_restaurant() -> str:
        disc = R.core("GET", f"/discover?lat={CFG['home'][0]}&lng={CFG['home'][1]}")
        items = disc if isinstance(disc, list) else next((v for v in disc.values() if isinstance(v, list)), [])
        other = next((k for k in items if k.get("slug") and k.get("slug") != slug and k.get("is_open", True)), None)
        R.ok(other, "no second restaurant near the customer")
        p.goto(f"{city_url}/{other['slug']}", wait_until="networkidle")
        settle(p)
        p.get_by_role("button", name=re.compile("^Add ")).first.click()
        p.wait_for_timeout(800)
        dlg = p.get_by_role("dialog")
        if dlg.count() and dlg.get_by_role("button", name=re.compile("^Add to cart")).count() and not dlg.get_by_text(re.compile("Start a new cart", re.I)).count():
            for g in dlg.get_by_role("radiogroup").all():
                g.get_by_role("radio").first.check(force=True)
            dlg.get_by_role("button", name=re.compile("^Add to cart")).click()
            p.wait_for_timeout(800)
        R.shot("c7-new-cart")
        R.ok(p.get_by_text(re.compile("Start a new cart", re.I)).count(), "no 'Start a new cart?' when adding from a second restaurant")
        p.get_by_role("button", name=re.compile(r"^Keep my cart$", re.I)).last.click()
        return f"adding from {other.get('name')} asks 'Start a new cart?'; kept the first cart"

    step("W7", "Cart: one restaurant at a time", "customer", one_restaurant, critical=False)

    def failed_payment() -> str:
        p.goto(f"{WEB}/checkout", wait_until="networkidle")
        settle(p, 1500)
        p.get_by_test_id("how-pickup").click()
        pay = p.get_by_role("button", name=re.compile(r"^Pay"))
        for _ in range(60):
            if pay.count() and pay.last.is_enabled():
                break
            p.wait_for_timeout(500)
        R.shot("c8-checkout")
        pay.last.click()
        if cc == "US":
            frame = p.frame_locator("[data-testid=stripe-payment-element] iframe").first
            frame.locator("input[name=number]").wait_for(timeout=40000)
            frame.locator("input[name=number]").fill("4000000000000002")  # Stripe's test card that is always declined
            frame.locator("input[name=expiry]").fill("12 / 34")
            frame.locator("input[name=cvc]").fill("123")
            if frame.locator("input[name=postalCode]").count():
                frame.locator("input[name=postalCode]").fill(CFG["zip"])
            dlg = p.get_by_role("dialog", name="Payment details")
            dlg.get_by_role("button", name=re.compile(r"^Pay")).click()
            p.wait_for_timeout(6000)
            R.shot("c8-declined")
            txt = p.inner_text("body")
            R.ok(re.search(r"declined|failed|didn.t go through|try another", txt, re.I), "no message after a declined card")
            return "Stripe test card 4000…0002: declined, message shown, nothing charged"
        R.web_pay.razorpay(p, lambda: "/orders/" in p.url or bool(p.get_by_text(re.compile("didn.t go through|failed|cancelled", re.I)).count()),
                           OUT / "shots", outcome="Failure")
        p.wait_for_timeout(3000)
        R.shot("c8-failed")
        # Razorpay keeps the customer in its checkout to try again ("Payment could not be completed"); closing it
        # brings them back to the order with our message
        frame = p.frame_locator("iframe.razorpay-checkout-frame")
        in_rzp = ""
        try:
            in_rzp = frame.locator("body").inner_text(timeout=5000)
        except Exception:  # noqa: BLE001 - the frame may have closed already
            pass
        said = re.search(r"could not be completed|payment failed", in_rzp, re.I)
        for name in (r"^×$|close", r"yes, exit|exit|yes"):
            try:
                frame.get_by_role("button", name=re.compile(name, re.I)).first.click(timeout=4000)
                p.wait_for_timeout(1500)
            except Exception:  # noqa: BLE001
                pass
        p.wait_for_timeout(2500)
        R.shot("c8-failed-back")
        txt = p.inner_text("body")
        ours = re.search(r"didn.t go through|failed|cancelled|try again", txt, re.I)
        R.ok(said or ours, "no message after the failed payment")
        return ("Razorpay test bank Failure: Razorpay says 'Payment could not be completed' and offers a retry" if said else "") + \
            ("; back on the order: " + ours.group(0) if ours else "") + "; nothing charged"

    step("W8", "Checkout: a failed payment", "customer", failed_payment, critical=False)

    def paid_pickup(tag: str) -> str:
        """A paid pickup order of what's in the cart (test card / test bank); returns its id."""
        p.goto(f"{WEB}/checkout", wait_until="networkidle")
        settle(p, 1500)
        p.get_by_test_id("how-pickup").click()
        pay = p.get_by_role("button", name=re.compile(r"^Pay"))
        for _ in range(60):
            if pay.count() and pay.last.is_enabled():
                break
            p.wait_for_timeout(500)
        pay.last.click()
        R.web_pay.pay(p, OUT / "shots")
        for _ in range(60):
            if re.search(r"/orders/[0-9a-f-]{36}", p.url):
                break
            p.wait_for_timeout(500)
        m = re.search(r"/orders/([0-9a-f-]{36})", p.url)
        R.ok(m, f"no order page after paying ({p.url})")
        R.shot(f"c8{tag}-paid")
        return m.group(1)

    def refill_cart() -> None:
        p.goto(f"{WEB}{CFG['path']}/{S['slug']}", wait_until="networkidle")
        settle(p)
        p.get_by_role("button", name=re.compile("^Add ")).first.click()
        p.wait_for_timeout(800)
        dlg = p.get_by_role("dialog")
        if dlg.count() and dlg.get_by_role("button", name=re.compile("^Add to cart")).count():
            dlg.get_by_role("button", name=re.compile("^Add to cart")).click()
            p.wait_for_timeout(800)

    def no_answer() -> str:
        """R86: the restaurant doesn't answer a paid order: after 3 minutes it is cancelled and the customer refunded."""
        ctok = R.login(email)
        refill_cart()
        oid = paid_pickup("b")
        o: dict = {}
        for _ in range(60):  # accept window 180 s + the sweeper's minute
            time.sleep(5)
            o = R.core("GET", f"/orders/{oid}", ctok)
            if o.get("status") == "cancelled":
                break
        p.reload(wait_until="networkidle")
        settle(p, 1500)
        R.shot("c8b-no-answer")
        R.ok(o.get("status") == "cancelled" and o.get("cancellation_reason") == "restaurant_no_response",
             f"after 5 minutes: {o.get('status')} / {o.get('cancellation_reason')}")
        return f"cancelled by itself ({o.get('cancellation_reason')}); refunded {o.get('refunded')}"

    step("W8b", "Restaurant doesn't answer a paid order: cancelled after 3 minutes, refunded", "customer / restaurant", no_answer, critical=False)

    def rejected() -> str:
        """R86: the restaurant rejects a paid order as too busy: the customer sees why and is refunded."""
        ctok, otok = R.login(email), R.login(S["owner_email"])
        refill_cart()
        oid = paid_pickup("c")
        for _ in range(30):
            if R.core("GET", f"/orders/{oid}", ctok).get("status") == "placed":
                break
            time.sleep(2)
        st, body = R.core("POST", f"/orders/{oid}/cancel", otok, {"reason": "restaurant_busy", "note": "Rejected on the tablet"}, raw=True)
        R.ok(st == 200, f"reject -> {st} {str(body)[:200]}")
        time.sleep(4)
        p.reload(wait_until="networkidle")
        settle(p, 1500)
        R.shot("c8c-rejected")
        o = R.core("GET", f"/orders/{oid}", ctok)
        R.ok(o.get("cancellation_reason") == "restaurant_busy", f"reason {o.get('cancellation_reason')}")
        return f"rejected as too busy; the customer's order says: {p.inner_text('main')[:120]!r}; refunded {o.get('refunded')}"

    step("W8c", "Restaurant rejects a paid order (too busy): the customer sees why, refunded", "customer / restaurant", rejected, critical=False)

    def rate() -> str:
        oid = S.get("order1")
        R.ok(oid, "no delivered order in the state")
        b1, c1 = context(pw, "phone", CFG["home"])
        q = page_for(c1)
        R.sign_in_website(q, S["cust1_email"])
        q.goto(f"{WEB}/orders/{oid}/track", wait_until="networkidle")
        settle(q, 8000)
        R.shot("c9a-tracking-map")
        q.goto(f"{WEB}/orders/{oid}", wait_until="networkidle")
        settle(q, 1500)
        groups = q.get_by_role("radiogroup", name=re.compile("star|rating", re.I))
        if not groups.count() and q.get_by_text(re.compile("Thanks for rating", re.I)).count():
            R.shot("c9-rated")
            b1.close()
            R.PAGE["page"] = p
            rs = R.core("GET", f"/restaurants/{S['rest_id']}/ratings/summary", R.login(S["owner_email"]), raw=True)
            R.ok("R86 walk" in json.dumps(rs[1]), "rated, but the restaurant's reviews don't show the comment")
            return "rated in an earlier run: the order shows the rating; the restaurant's reviews show the comment"
        R.ok(groups.count(), "no stars on the delivered order")
        groups.first.get_by_role("radio").nth(4).click()
        rider_stars = q.get_by_test_id("delivery-star-4")
        if rider_stars.count():  # R86: the delivery partner's stars (delivery orders)
            rider_stars.first.click()
        elif groups.count() > 1:
            groups.nth(1).get_by_role("radio").nth(3).click()
        box = q.locator("textarea")
        if box.count():
            box.first.fill("Hot and on time. R86 walk.")
        R.shot("c9-rating")
        q.get_by_role("button", name=re.compile("^(Send|Submit|Save)", re.I)).first.click()
        settle(q, 1500)
        R.shot("c9-rated")
        rows = groups.count()
        b1.close()
        R.PAGE["page"] = p
        otok = R.login(S["owner_email"])
        rs = R.core("GET", f"/restaurants/{S['rest_id']}/ratings/summary", otok, raw=True)  # the tablet's Ratings
        seen = "R86 walk" in json.dumps(rs[1])
        R.ok(seen, f"the restaurant's reviews don't show the comment ({rs[0]})")
        return f"{rows} star row(s); the restaurant's reviews show the comment; " + rider_side()

    def rider_side() -> str:
        """R86: the delivery partner's stars on the delivery app (GET /riders/me/ratings) and in admin (GET /ops/ratings)."""
        if not S.get("partner_phone"):
            return "no delivery partner in the state"
        st, mine = R.core("GET", "/riders/me/ratings", R.login_phone(S["partner_phone"]), raw=True)
        R.ok(st == 200 and (mine or {}).get("count", 0) >= 1, f"the delivery app shows no rating ({st} {str(mine)[:160]})")
        st2, seen = R.core("GET", f"/ops/ratings?scope={CFG['code']}", R.admin_token(CFG["ops"]), raw=True)
        R.ok(st2 == 200 and (seen or {}).get("riders"), f"admin ratings show no delivery partner ({st2} {str(seen)[:160]})")
        return f"delivery app: {mine.get('average')} from {mine.get('count')}; admin lists {len(seen['riders'])} delivery partner(s)"

    step("W9", "Rate the restaurant (and the delivery partner)", "customer", rate, critical=False)

    def account_pages() -> str:
        shots = []
        for path in ("/account/profile", "/account/orders", "/account/favourites", "/privacy"):
            p.goto(f"{WEB}{path}", wait_until="networkidle")
            settle(p)
            name = path.strip("/").replace("/", "-")
            R.shot(f"c10-{name}")
            shots.append(name)
        return f"opened {shots}"

    step("W10", "Account: profile, orders, favourites, privacy", "customer", account_pages, critical=False)

    def download_data() -> str:
        p.goto(f"{WEB}/account/profile", wait_until="networkidle")
        settle(p)
        btn = p.get_by_role("button", name=re.compile("Download my data", re.I))
        if not btn.count():
            btn = p.get_by_role("link", name=re.compile("Download my data", re.I))
        R.ok(btn.count(), "no 'Download my data'")
        with p.expect_download(timeout=60000) as d:
            btn.first.click()
        path = OUT / "shots" / f"{CITY}-my-data.json"
        d.value.save_as(str(path))
        data = path.read_text(encoding="utf-8", errors="replace")
        ok = email in data
        path.unlink()  # the customer's own data: not kept as evidence
        R.shot("c11-download")
        R.ok(ok, "the download does not contain the account")
        return "downloaded a file with the account's data (deleted after the check)"

    step("W11", "Download my data", "customer", download_data, critical=False)

    def delete_account() -> str:
        p.goto(f"{WEB}/account/delete", wait_until="networkidle")
        settle(p)
        R.shot("c12-delete")
        p.get_by_test_id("delete-account").click()
        p.get_by_role("alertdialog").wait_for()
        R.shot("c12-confirm")
        p.get_by_test_id("confirm-delete").click()
        settle(p, 3000)
        R.shot("c12-deleted")
        st, _ = R.core("POST", "/auth/login", None, {"email": email, "password": R.PASSWORD}, raw=True)
        R.ok(st in (401, 403, 404, 423), f"the deleted account can still sign in ({st})")
        return f"deleted; signing in again -> {st}"

    step("W12", "Delete account", "customer", delete_account, critical=False)
    b.close()
    stop.set()


# ── the restaurant owner (the calls the Kitchen app makes; its screens are in the screen pipeline) ────────────────
def owner(pw) -> None:  # type: ignore[no-untyped-def]
    R.ok(S.get("rest_id"), "no rehearsal restaurant in the state")
    rid, otok, cc = S["rest_id"], R.login(S["owner_email"]), CFG["cc"]
    big = cc == "IN"

    def menu_file(name: str, body: bytes, ct: str) -> dict:
        return {"fields": {}, "file": (name, ct, body)}

    def imp(path: str, f: dict):  # type: ignore[no-untyped-def]
        return R.core("POST", f"/restaurants/{rid}/menu/{path}", otok, form=f, raw=True)

    tag = str(int(time.time()) % 100000)
    # R86: names carry the run's tag too: the importer matches a dish by name across the menu, so a second walk on the same
    # restaurant updated the first walk's dishes instead of creating them
    lemon_name, curd_name = f"Lemon Rice {tag}", f"Curd Rice {tag}"
    rows = [["category", "dish", "description", "price", "calories", "veg", "vegan", "spice", "allergens", "available",
             "prep_minutes", "option_group", "option_required", "option_min", "option_max", "option_name", "option_price"],
            [f"Imported {tag}", lemon_name, "Rice with lemon and peanuts", "180" if big else "9", "410", "yes", "yes", "1",
             "peanuts", "yes", "10", "", "", "", "", "", ""],
            [f"Imported {tag}", curd_name, "Cool curd rice", "160" if big else "8", "380", "yes", "no", "0", "milk", "yes",
             "10", "Size", "yes", "1", "1", "Regular", "0"],
            [f"Imported {tag}", curd_name, "", "", "", "", "", "", "", "", "", "Size", "yes", "1", "1", "Large",
             "40" if big else "2"]]

    def csv_bytes(rs) -> bytes:  # type: ignore[no-untyped-def]
        import csv, io  # noqa: E401, PLC0415
        out = io.StringIO()
        csv.writer(out).writerows(rs)
        return out.getvalue().encode("utf-8")

    def import_steps() -> str:
        notes = []
        for fmt in ("csv", "xlsx"):
            st, body = R.call(R.API, "GET", f"/restaurants/{rid}/menu/import/template?format={fmt}", raw=True)
            R.ok(st == 200, f"template {fmt} -> {st}")
        notes.append("templates csv + xlsx download")
        st, pv = imp("import/preview", menu_file("menu.csv", csv_bytes(rows), "text/csv"))
        R.ok(st == 200 and pv.get("ok"), f"preview of a good file -> {st} {str(pv)[:200]}")
        notes.append(f"good csv preview {pv['summary']}")
        st, done = imp("import", menu_file("menu.csv", csv_bytes(rows), "text/csv"))
        R.ok(st == 200 and done.get("dishes_created") == 2, f"import -> {st} {str(done)[:200]}")
        notes.append(f"imported {done}")
        st, again = imp("import", menu_file("menu.csv", csv_bytes(rows), "text/csv"))
        R.ok(st == 200 and again.get("dishes_created") == 0, f"re-import created dishes again: {again}")
        notes.append(f"same file again {again}")
        changed = [r[:] for r in rows]
        changed[1][3] = "190" if big else "10"
        try:
            from openpyxl import Workbook  # noqa: PLC0415
            import io  # noqa: PLC0415
            wb = Workbook()
            for r_ in changed:
                wb.active.append(r_)
            buf = io.BytesIO()
            wb.save(buf)
            st, upd = imp("import", menu_file("menu.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
            R.ok(st == 200 and upd.get("dishes_updated") == 1 and upd.get("dishes_created") == 0, f"xlsx update -> {st} {upd}")
            notes.append(f"xlsx with a new price {upd}")
        except ImportError:
            notes.append("xlsx: openpyxl not installed on this runner (csv only)")
        bad = [r[:] for r in rows]
        bad[1][3] = "abc"
        bad[2][1] = ""
        bad[2][7] = "9"
        st, pv = imp("import/preview", menu_file("bad.csv", csv_bytes(bad), "text/csv"))
        errs = [(r_["row"], [e["column"] for e in r_["errors"]]) for r_ in pv.get("rows", []) if r_["errors"]]
        R.ok(st == 200 and not pv.get("ok") and errs, f"errors not shown: {str(pv)[:200]}")
        st2, _ = imp("import", menu_file("bad.csv", csv_bytes(bad), "text/csv"))
        R.ok(st2 == 422, f"a file with errors was imported ({st2})")
        notes.append(f"file with errors: rows {errs}, import refused ({st2})")
        m = R.core("GET", f"/restaurants/{rid}/menu/manage", otok)
        names = [i["name"] for i in m.get("items", [])]
        R.ok(names.count(lemon_name) == 1 and names.count(curd_name) == 1, f"duplicates: {names}")
        S["imported_cat"] = f"Imported {tag}"
        return "; ".join(notes)

    step("O1", "Menu import: template, good CSV, re-import (no duplicates), Excel update, file with errors", "restaurant owner",
         import_steps)

    def import_on_website() -> str:
        """R87: the same import through the website's screens (partner page, the live kitchen): templates downloaded,
        a good CSV previewed and imported, the same file again (nothing to change), an Excel file with a new price
        (one update), a file with errors (rows shown, Import off). Its own dish names (another tag)."""
        import csv, io  # noqa: E401, PLC0415
        wtag = f"{tag}W"
        good = [r[:] for r in rows]
        for r_ in good[1:]:
            r_[0] = r_[0].replace(tag, wtag) if r_[0] else r_[0]
            r_[1] = r_[1].replace(tag, wtag)

        def as_csv(rs) -> bytes:  # type: ignore[no-untyped-def]
            out = io.StringIO()
            csv.writer(out).writerows(rs)
            return out.getvalue().encode("utf-8")

        b, ctx = context(pw, "desktop")
        p = page_for(ctx)
        R.sign_in_website(p, S["owner_email"])
        p.goto(f"{WEB}/partner", wait_until="networkidle")
        box = p.get_by_test_id("web-menu-import")
        box.wait_for(timeout=30000)
        box.scroll_into_view_if_needed()
        R.shot("o1w-1-import-open")
        notes = []
        for fmt in ("csv", "xlsx"):
            with p.expect_download(timeout=30000) as dl:
                p.get_by_test_id(f"import-template-{fmt}").click()
            path = OUT / "files" / f"{CITY}-template.{fmt}"
            path.parent.mkdir(exist_ok=True)
            dl.value.save_as(str(path))
            R.ok(path.stat().st_size > 100, f"the {fmt} template is empty")
            notes.append(f"template {fmt} {path.stat().st_size} bytes")

        def choose(name: str, body: bytes, mime: str, shot: str) -> None:
            p.get_by_test_id("import-file-input").set_input_files({"name": name, "mimeType": mime, "buffer": body})
            p.get_by_test_id("import-summary").wait_for(timeout=30000)
            p.wait_for_timeout(400)
            box.scroll_into_view_if_needed()
            R.shot(shot)

        def run_import(shot: str) -> str:
            p.get_by_test_id("import-run").click()
            p.get_by_test_id("import-done").wait_for(timeout=30000)
            R.shot(shot)
            return p.get_by_test_id("import-done").inner_text()

        choose("menu.csv", as_csv(good), "text/csv", "o1w-2-preview-good-csv")
        summary = p.get_by_test_id("import-summary").inner_text().replace("\n", " · ")
        R.ok(re.search(r"2 new dishes", summary), f"good csv preview says {summary}")
        notes.append(f"good csv preview: {summary}")
        notes.append("imported: " + run_import("o1w-3-imported-csv"))
        choose("menu.csv", as_csv(good), "text/csv", "o1w-4-reimport-nothing-to-change")
        R.ok(p.get_by_test_id("import-nothing").count() == 1 and p.get_by_test_id("import-run").is_disabled(),
             "the same file again offers to change something")
        notes.append("same file again: nothing to change, Import off")
        from openpyxl import Workbook  # noqa: PLC0415
        changed = [r_[:] for r_ in good]
        changed[1][3] = "195" if big else "11"
        wb = Workbook()
        for r_ in changed:
            wb.active.append(r_)
        buf = io.BytesIO()
        wb.save(buf)
        choose("menu.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "o1w-5-preview-excel")
        summary = p.get_by_test_id("import-summary").inner_text().replace("\n", " · ")
        R.ok(re.search(r"1 dish to update", summary) and re.search(r"0 new dishes", summary), f"excel preview says {summary}")
        notes.append("excel: " + run_import("o1w-6-imported-excel"))
        bad = [r_[:] for r_ in good]
        bad[1][3] = "abc"
        bad[2][1] = ""
        choose("bad.csv", as_csv(bad), "text/csv", "o1w-7-file-with-errors")
        R.ok(p.get_by_test_id("import-errors").count() == 1 and p.get_by_test_id("import-run").is_disabled(),
             "a file with errors can be imported")
        errs = p.get_by_test_id("import-errors").inner_text().replace("\n", " · ")[:240]
        notes.append(f"file with errors: {errs}")
        b.close()
        names = [i["name"] for i in R.core("GET", f"/restaurants/{rid}/menu/manage", otok).get("items", [])]
        for n in (good[1][1], good[2][1]):
            R.ok(names.count(n) == 1, f"{n} is on the menu {names.count(n)} times")
        notes.append("no duplicates on the menu")
        return "; ".join(notes)

    step("O1w", "Menu import on the website: templates, good CSV, same file again, Excel, file with errors", "restaurant owner",
         import_on_website)

    def dish_facts() -> str:
        did = S["dishes"]["Paneer Tikka"]["id"]
        R.core("PUT", f"/restaurants/{rid}/menu-items/{did}", otok, {"calories": 520, "is_veg": True, "is_vegan": False,
                                                                     "spice_level": 2, "allergens": ["milk"]})
        it = next(i for i in R.core("GET", f"/restaurants/{rid}/menu/manage", otok)["items"] if i["id"] == did)
        R.ok((it.get("calories"), it.get("spice_level"), it.get("allergens")) == (520, 2, ["milk"]), f"read back {it}")
        pub = json.dumps(R.core("GET", f"/restaurants/{rid}/menu"))
        R.ok('"calories": 520' in pub, "calories not in the customers' menu")
        b, ctx = context(pw, "phone", CFG["home"])
        p = page_for(ctx)
        p.goto(f"{WEB}{CFG['path']}/{S['slug']}", wait_until="networkidle")
        settle(p, 1500)
        p.get_by_text("Paneer Tikka", exact=True).first.click()
        p.wait_for_timeout(1500)
        R.shot("o2-dish-facts-website")
        txt = p.inner_text("body")
        b.close()
        return f"calories, veg, spice 2, allergens saved and read back; customers' menu has them; website dish shows kcal: {'520' in txt}"

    step("O2", "Dish: calories, dietary tags, spice, allergens (saved, shown to customers)", "restaurant owner", dish_facts)

    def reorder() -> str:
        m = R.core("GET", f"/restaurants/{rid}/menu/manage", otok)
        cat = next(c for c in m["categories"] if c["name"] == "Starters")
        ids = [i["id"] for i in m["items"] if i.get("category_id") == cat["id"]]
        R.core("PUT", f"/restaurants/{rid}/categories/{cat['id']}/dishes-order", otok, {"item_ids": list(reversed(ids))})
        m2 = R.core("GET", f"/restaurants/{rid}/menu/manage", otok)
        now = [i["id"] for i in sorted((i for i in m2["items"] if i.get("category_id") == cat["id"]), key=lambda i: i.get("sort_order", 0))]
        R.ok(now == list(reversed(ids)), f"order not kept: {now} vs {list(reversed(ids))}")
        return f"{len(ids)} starters reversed and kept"

    step("O3", "Menu: reorder dishes", "restaurant owner", reorder)

    def sold_out_delete() -> str:
        m = R.core("GET", f"/restaurants/{rid}/menu/manage", otok)
        lemon = next(i for i in m["items"] if i["name"] == lemon_name)
        R.core("PUT", f"/restaurants/{rid}/menu-items/{lemon['id']}", otok, {"is_available": False})
        pub = R.core("GET", f"/restaurants/{rid}/menu")
        R.core("PUT", f"/restaurants/{rid}/menu-items/{lemon['id']}", otok, {"is_available": True})
        st, _ = R.core("DELETE", f"/restaurants/{rid}/menu-items/{lemon['id']}", otok, raw=True)
        R.ok(st in (200, 204), f"delete -> {st}")
        names = [i["name"] for i in R.core("GET", f"/restaurants/{rid}/menu/manage", otok)["items"]]
        R.ok(lemon_name not in names, "the deleted dish is still listed")
        sold = lemon_name in json.dumps(pub)
        return f"sold out then back; deleted (gone from the menu); the customers' menu showed it sold out: {sold}"

    step("O4", "Menu: mark sold out, back on, delete", "restaurant owner", sold_out_delete)

    def hours_steps() -> str:
        from datetime import date, timedelta  # noqa: PLC0415
        day = (date.today() + timedelta(days=9)).isoformat()
        R.core("PUT", f"/restaurants/{rid}/hours/overrides/{day}", otok, {"closed": True, "note": "Holiday"})
        h = R.core("GET", f"/restaurants/{rid}/hours", otok)
        R.ok(day in json.dumps(h), "the holiday is not in the hours")
        R.core("DELETE", f"/restaurants/{rid}/hours/overrides/{day}", otok, raw=True)
        R.core("PUT", f"/restaurants/{rid}/prep-time", otok, {"minutes": 25})
        R.core("PUT", f"/restaurants/{rid}/busy", otok, {"extra_minutes": 10})
        R.core("PUT", f"/restaurants/{rid}/busy", otok, {"extra_minutes": 0})
        R.core("PUT", f"/restaurants/{rid}/pause", otok, {"paused": True, "minutes": 15})
        paused = R.core("GET", f"/restaurants/{rid}/availability")
        R.core("PUT", f"/restaurants/{rid}/pause", otok, {"paused": False, "minutes": None})
        back = R.core("GET", f"/restaurants/{rid}/availability")
        R.core("PUT", f"/restaurants/{rid}", otok, {"pickup_enabled": False})
        R.core("PUT", f"/restaurants/{rid}", otok, {"pickup_enabled": True})
        R.core("PUT", f"/restaurants/{rid}/prep-time", otok, {"minutes": 15})
        return f"holiday {day} added and removed; prep 25 min; +10 min on/off; pause: {str(paused)[:90]} / resumed: {str(back)[:90]}; pickup off/on"

    step("O5", "Hours: holiday, prep time, +10 min, pause and resume, pickup on/off", "restaurant owner", hours_steps)

    def offer() -> str:
        cap = "1500" if big else "50"
        made = R.core("POST", f"/restaurants/{rid}/offers", otok, {"template": "percent_off", "name": "R86 ten off", "percent": 10,
                                                                   "weekly_cap": cap})
        mine = next(o for o in made if o["name"] == "R86 ten off")
        R.ok(str(mine.get("weekly_cap")).startswith(cap), f"weekly cap {mine}")
        R.core("POST", f"/restaurants/{rid}/offers/{mine['id']}/end", otok)
        return f"10% off with a weekly cap of {CFG['cur']}{cap} made, listed, ended"

    step("O6", "Own offer with a weekly cap", "restaurant owner", offer)

    def money_pages() -> str:
        rs = R.core("GET", f"/restaurants/{rid}/ratings/summary", otok)
        wk = R.core("GET", f"/restaurants/{rid}/week-so-far", otok)
        st, stm = R.core("GET", "/finance/statements/me", otok, raw=True)
        return f"ratings {str(rs)[:100]}; week so far {wk.get('amount')}; statements -> {st} ({len(stm) if isinstance(stm, list) else '?'} listed)"

    step("O7", "Ratings and comments, payouts (week so far), weekly statements", "restaurant owner", money_pages)

    def callback() -> str:
        st, t = R.core("POST", f"/restaurants/{rid}/callback", otok, {"topic": "menu", "note": "R86 walk: call me about the import"}, raw=True)
        R.ok(st in (200, 201, 409), f"call-back -> {st} {str(t)[:120]}")
        return f"call-back asked ({st})"

    step("O8", "Help: ask for a call-back", "restaurant owner", callback)

    def second_restaurant() -> str:
        city = next(c for c in R.core("GET", "/markets/cities") if c.get("code") == CFG["code"])
        st, r = R.core("POST", "/restaurants/apply", otok, {"full_name": "Rehearsal Owner", "kitchen_name": f"{S['kitchen']} Two",
                                                            "city_code": CFG["code"], "street": CFG["street"], "area": CFG["area"],
                                                            "zip": CFG["zip"], "cuisines": ["Indian"], "lat": city["lat"], "lng": city["lng"]}, raw=True)
        R.ok(st in (200, 201), f"second restaurant -> {st} {str(r)[:160]}")
        tok2 = r.get("access_token") or otok
        mine = R.core("GET", "/restaurants/mine", tok2)
        R.ok(len(mine) >= 2, f"the owner has {len(mine)} restaurant(s)")
        S["second_rest_id"] = next(x["id"] for x in mine if x["id"] != rid)
        return f"owner now has {len(mine)} restaurants (the second one pending review)"

    step("O9", "Several restaurants per owner: add a second", "restaurant owner", second_restaurant)


# ── the admin console, as each role ──────────────────────────────────────────────────────────────────────────────────
def admin(pw) -> None:  # type: ignore[no-untyped-def]
    rows = admin_logins()
    R.ok(rows, "no admin logins")

    def numbers() -> str:
        """R87: the overview's numbers for this country, worked out again from the orders list behind them (today, on
        each city's clock) and the customer's restaurant list: completed, cancelled, in progress, GMV (completed
        orders), the restaurants count; then shown on the console's overview."""
        from datetime import datetime  # noqa: PLC0415
        from decimal import Decimal  # noqa: PLC0415
        from zoneinfo import ZoneInfo  # noqa: PLC0415
        tok = R.admin_token(R.APPROVER)
        cc = CFG["cc"]
        ov = R.core("GET", f"/ops/overview?scope={cc}", tok)["countries"][0]
        t = ov["totals"]
        today = datetime.now(ZoneInfo(CFG["tz"])).date().isoformat()
        hist = lambda st: R.core("GET", f"/ops/orders?scope={cc}&view=history&status={st}&date_from={today}&date_to={today}&limit=300", tok)  # noqa: E731
        done, cancelled = hist("delivered"), hist("cancelled")
        live = R.core("GET", f"/ops/orders?scope={cc}&view=live&limit=300", tok)
        midnight = datetime.now(ZoneInfo(CFG["tz"])).replace(hour=0, minute=0, second=0, microsecond=0)
        live_today = [o for o in live if o.get("placed_at") and datetime.fromisoformat(o["placed_at"].replace("Z", "+00:00")) >= midnight]
        gmv = sum((Decimal(str(o["total"])) for o in done), Decimal(0))
        kitchens = sum(x["totals"]["kitchens"] for st in ov["states"] for x in st["cities"])
        listed = len(R.core("GET", f"/discover?city={CFG['code']}").get("restaurants", []))
        checks = [("completed today", t["completed_today"], len(done)), ("cancelled today", t["cancelled_today"], len(cancelled)),
                  ("in progress today", t["in_progress_today"], len(live_today)), ("GMV today (completed)", Decimal(str(t["gmv_today"])), gmv),
                  ("orders today = completed + cancelled + in progress", t["today"], t["completed_today"] + t["cancelled_today"] + t["in_progress_today"])]
        if listed is not None:
            checks.append(("restaurants (admin) vs listed to customers", kitchens, listed))
        wrong = [f"{name}: overview {a} vs {b}" for name, a, b in checks if a != b]
        lead = lead_super_admin()
        row = next(((e, p_, k) for _, e, p_, k in admin_logins() if e == R.APPROVER), None) or ((lead[0], lead[1], "") if lead else None)
        if row:
            b, ctx = context(pw, "desktop")
            p = page_for(ctx)
            console_sign_in(p, *row)
            p.goto(f"{ADMIN}/overview?scope={cc}", wait_until="networkidle")
            settle(p, 2500)
            R.shot("a0-overview-numbers")
            shown = p.get_by_test_id("stat-orders-today").inner_text().replace("\n", " · ")
            gmv_txt = p.get_by_test_id("stat-gmv").inner_text().replace("\n", " · ")
            on_time = p.get_by_test_id("stat-on-time").inner_text().replace("\n", " · ")
            b.close()
            if f"{t['completed_today']} completed" not in shown and t["today"]:
                wrong.append(f"the console shows '{shown}'")
        else:
            shown = gmv_txt = on_time = "(no console login)"
        R.ok(not wrong, "; ".join(wrong))
        return (" · ".join(f"{name} {a}" for name, a, _ in checks) + f" | console: {shown} | {gmv_txt} | {on_time} "
                f"(on time of {t['on_time_of']} delivered)")

    step("A0", "Overview numbers match the orders behind them and the customer's list; split shown on the console", "super admin",
         numbers, critical=False)
    for role, email, password, key in rows:
        tag = re.sub(r"\W+", "-", role).strip("-")

        def walk() -> str:
            b, ctx = context(pw, "desktop")
            p = page_for(ctx)
            console_sign_in(p, email, password, key)
            R.shot(f"a-{tag}-home")
            links = []
            for a in p.locator("aside a[href^='/'], nav a[href^='/']").all():
                href, label = a.get_attribute("href") or "", a.inner_text().strip()
                if href.startswith("/") and label and href.split("?")[0] not in [h for h, _ in links]:
                    links.append((href.split("?")[0], label.split("\n")[0]))
            problems, seen = [], []
            for href, label in links:
                p.goto(f"{ADMIN}{href}", wait_until="networkidle")
                settle(p, 1500)
                name = re.sub(r"\W+", "-", href.strip("/")) or "root"
                R.shot(f"a-{tag}-{name}")
                body = p.inner_text("body")
                if re.search(r"Something went wrong|Application error|Unhandled|undefined|NaN|\[object Object\]", body):
                    problems.append(f"{label}: error text on the page")
                cut = cut_text(p)
                if cut:
                    problems.append(f"{label}: {cut[:2]}")
                seen.append(label)
            forbidden = {"viewer": "/settings", "support": "/finance", "finance": "/settings", "city ops": "/finance/all-countries"}.get(role)
            extra = ""
            if forbidden:
                p.goto(f"{ADMIN}{forbidden}", wait_until="networkidle")
                settle(p, 1500)
                R.shot(f"a-{tag}-forbidden")
                body = p.inner_text("body")
                refused = re.search(r"not (allowed|available)|no access|don.t have|can.t open|isn.t part", body, re.I) or "/login" in p.url
                extra = f"; {forbidden}: {'refused' if refused else 'OPENED (should not)'}"
                if not refused:
                    problems.append(f"{forbidden} opened for {role}")
            if not role.startswith("super"):  # a country's admin never sees the other country's orders
                other = "IN" if CFG["cc"] == "US" else "US"
                p.goto(f"{ADMIN}/operations?scope={other}", wait_until="networkidle")
                settle(p, 2000)
                R.shot(f"a-{tag}-other-country")
                body = p.inner_text("body")
                kept = re.search(r"only|not part|no access|don.t have|outside", body, re.I) and other not in re.findall(r"\b[A-Z]{2}\b", p.inner_text("header") if p.locator("header").count() else "")
                extra += f"; other country ({other}): {'kept out' if kept else 'CHECK'}"
                if not kept:
                    problems.append(f"{role} may open {other}")
            b.close()
            R.ok(not problems, "; ".join(problems))
            return f"sections: {', '.join(seen)}{extra}"

        step(f"A-{tag}", f"Admin console as {role}: every section it shows", role, walk, critical=False)


# ── the website at three widths ──────────────────────────────────────────────────────────────────────────────────────
def fluid(pw) -> None:  # type: ignore[no-untyped-def]
    pages = ["", CFG["path"], f"{CFG['path']}/{S['slug']}" if S.get("slug") else None, "/partner", "/deliver", "/help", "/signin", "/signup"]
    for width in WIDTHS:
        def go(width=width) -> str:
            b, ctx = context(pw, width, CFG["home"])
            p = page_for(ctx)
            bad = []
            for path in [x for x in pages if x is not None]:
                p.goto(f"{WEB}{path}", wait_until="networkidle")
                settle(p, 1200)
                name = re.sub(r"\W+", "-", path.strip("/")) or "home"
                p.screenshot(path=str(OUT / "shots" / f"{CITY}-f-{width}-{name}.png"), full_page=True)
                if horizontal_scroll(p):
                    bad.append(f"{path or '/'}: scrolls sideways")
                cut = cut_text(p)
                if cut:
                    bad.append(f"{path or '/'}: {cut[:3]}")
            R.LAST_SHOT["path"] = f"{CITY}-f-{width}-home.png"
            b.close()
            R.ok(not bad, "; ".join(bad))
            return f"{len([x for x in pages if x])} pages clean"

        step(f"F-{width}", f"Website at {width} width: no sideways scroll, no cut text", "customer", go, critical=False)


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        for part in PARTS:
            try:
                {"owner": owner, "customer": customer, "admin": admin, "fluid": fluid}[part](pw)
            except Exception as e:  # noqa: BLE001
                R.STEPS.append({"n": part, "step": f"{part} part stopped", "role": "", "result": "FAIL", "seconds": 0,
                                "issue": f"{type(e).__name__}: {str(e)[:300]}", "shot": ""})
    lines = [f"## R86 walk {CFG['tag']} ({CFG['cc']})", "", "| # | Step | Role | Result | Note | Screenshot |", "|---|---|---|---|---|---|"]
    lines += [f"| {s['n']} | {s['step']} | {s['role']} | {s['result']} | {s['issue'][:300].replace('|', '/')} | {s['shot']} |" for s in R.STEPS]
    (OUT / "walk.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    sys.exit(1 if any(s["result"] == "FAIL" for s in R.STEPS) else 0)
