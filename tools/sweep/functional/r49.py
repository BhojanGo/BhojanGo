"""R49: the launch rehearsal's smaller fixes and the week so far, checked on the website and the admin console
(US and India where the market has it):

* /: the address box finds a street (the fake geocoder in dev and CI; OpenStreetMap's within its policy elsewhere),
  credits OpenStreetMap, and the pick carries the street and its postcode;
* /checkout: a new customer's street pick fills the street (and the US ZIP) and Pay enables;
* the restaurant page: veg / non-veg marks only in India (the US menu sends no is_veg at all);
* /partner: the GSTIN hint stays a hint until the field is left; the PAN is saved (India);
* /orders/{id}/track: a collected pickup says "Picked up. Enjoy your meal." and asks only about the food;
* admin /partners: who approves, where the admin can't (India: the seeded applicant);
* admin /markets: the Food permit switch (a state for the US, the country for India), put back after;
* admin /finance: "Week so far · Not final" with the API's sums.

Every account and order made here is deleted or put back afterwards."""
from __future__ import annotations

import json
import re
import time
from decimal import Decimal

from framework import MARKET, OTP, WEB, T, api, fn, forget, ok, token
from r48 import fresh_cart, fresh_token, pay_enabled
from web import menu_item, restaurant

# the phone field: "Mobile number" in India, "Phone number" in the US (packages/i18n/market-variants.json)
PHONE_FIELD = re.compile(r"^(Mobile|Phone) number$")

W, A = "web", "admin"
STREET = {"us": ("800 W Main St", "800 West Main Street", "83702"), "in": ("Road No 36", "Road Number 36", "500033")}


@fn(W, "/", "street-search", kind="form",
    action="Type a street with its number in the address box (US '800 W Main St', India 'Road No 36'); pick the street",
    expected="The street is offered in its delivery area ('800 West Main Street, Boise'), with '© OpenStreetMap contributors'; "
             "the address cookie keeps the street and postcode",
    verify="UI: the option, address-osm; API: GET /markets/areas?q= (kind street, postal_code); the bg_addr cookie")
def _(t: T) -> str:
    q, street, postal = STREET[t.user]
    p = t.open("/", who="anon")
    box = p.get_by_role("combobox", name="Delivery address").first
    box.fill(q)
    opt = p.get_by_role("option").filter(has_text=street).first
    opt.wait_for(timeout=15000)
    ok(p.get_by_test_id("address-osm").first.is_visible(), "no OpenStreetMap credit under street results")
    t.shot("before")
    hits = api("GET", f"/markets/areas?q={q.replace(' ', '%20')}")
    ok(hits and hits[0]["kind"] == "street" and hits[0]["street"] == street and hits[0]["postal_code"] == postal, f"API: {hits[:1]}")
    opt.click()
    p.wait_for_load_state("networkidle")
    raw = next((c["value"] for c in p.context.cookies() if c["name"] == "bg_addr"), "")
    from urllib.parse import unquote

    place = json.loads(unquote(raw)) if raw else {}
    ok(place.get("street") == street and place.get("postal_code") == postal, f"cookie: {place}")
    t.shot("after")
    return f"'{q}' -> {street}, {hits[0]['city_name']} ({postal}); OSM credited; the pick keeps street and postcode"


@fn(W, "/checkout", "street-fills-checkout", kind="form",
    action="A new customer opens checkout; 'Set your delivery address' -> the street search -> pick the street",
    expected="The street (and in the US the ZIP) are filled from the pick; Pay is enabled without typing them",
    verify="UI: the street and ZIP fields, Pay; API: the quote the page receives (postal_code in the US)")
def _(t: T) -> str:
    q, street, postal = STREET[t.user]
    fresh_cart(t)
    p = t.page
    p.goto(f"{WEB}/checkout", wait_until="networkidle")
    p.get_by_test_id("checkout-no-address").wait_for(timeout=15000)
    t.shot("before")
    p.get_by_test_id("checkout-no-address").get_by_role("button").click()
    dlg = p.get_by_role("dialog")
    dlg.locator("input").first.fill(q)
    dlg.get_by_role("option").filter(has_text=street).first.click(timeout=15000)
    p.wait_for_load_state("networkidle")
    filled = p.get_by_placeholder(re.compile("Flat, house")).input_value()
    ok(filled == street, f"street field: {filled!r}")
    if t.user == "us":
        ok(p.get_by_test_id("checkout-zip").input_value() == postal, "the ZIP wasn't filled from the street")
    ok(pay_enabled(p), "Pay isn't enabled with the street picked")
    t.shot("after")
    forget(token=fresh_token(t))
    return f"street '{street}'" + (f" and ZIP {postal}" if t.user == "us" else "") + " filled from the pick; Pay enabled"


@fn(W, "/{country}/{city}/{kitchen}", "veg-marks-by-market", kind="display",
    action="Open the market's restaurant page",
    expected="India: every dish has its veg / non-veg mark; US: no mark at all (the API sends no is_veg)",
    verify="UI: the marks (role img 'Veg' / 'Non-veg'); API: GET /restaurants/{id}/menu (is_veg present only in India)")
def _(t: T) -> str:
    p = t.open(f"{t.m['path']}/{t.m['rest']}")
    marks = p.get_by_role("img", name=re.compile(r"^(Veg|Non-veg)$")).count()
    menu = api("GET", f"/restaurants/{restaurant(t.user)['id']}/menu")
    items = [i for c in menu["categories"] for i in c["items"]]
    with_key = sum(1 for i in items if "is_veg" in i)
    t.shot("after")
    if t.user == "in":
        ok(marks > 0 and with_key == len(items), f"India: {marks} marks, {with_key}/{len(items)} dishes with is_veg")
        return f"{marks} marks on the page; is_veg on all {len(items)} dishes"
    ok(marks == 0 and with_key == 0, f"US: {marks} marks, {with_key} dishes with is_veg")
    return f"no marks on the page; no is_veg on any of {len(items)} dishes"


@fn(W, "/partner", "gstin-hint-and-pan", kind="form", users=("in",),
    action="A new restaurant signs up (Hyderabad); GST and bank: look at the GSTIN field, type a short GSTIN and leave "
           "the field; then a PAN, Save PAN",
    expected="Before typing: a grey hint ('15 characters, e.g. …'), no error; after leaving with a wrong one: the error; "
             "the PAN is saved",
    verify="UI: gstin-hint, gstin-error; API: GET /restaurants/{id}/application pan (account deleted afterwards)")
def _(t: T) -> str:
    p = t.open("/partner", who="anon")
    p.get_by_label("Restaurant name").fill("R49 GST Kitchen")
    p.get_by_label("Your name").fill("R49 Owner")
    city = p.get_by_label("City")
    city.select_option(label=next(o for o in city.locator("option").all_inner_texts() if "Hyderabad" in o))
    stamp = str(int(time.time()))
    p.get_by_role("textbox", name=PHONE_FIELD).fill("97" + stamp[-8:])
    email = f"r49.gst.{stamp}@example.com"
    p.get_by_label("Email").fill(email)
    p.get_by_label("Password", exact=True).fill("R49-partner-password-2026")
    p.get_by_role("checkbox").check()
    p.get_by_test_id("partner-submit").click()
    p.get_by_label("6-digit code").fill(OTP, timeout=20000)
    p.get_by_role("button", name=re.compile("^Create account and continue")).click()
    p.get_by_test_id("partner-application").wait_for(timeout=30000)
    p.get_by_role("button", name=re.compile("GST and bank")).first.click()
    gst = p.get_by_label("GSTIN", exact=True)
    gst.wait_for(timeout=15000)
    ok(p.get_by_test_id("gstin-hint").is_visible() and p.get_by_test_id("gstin-error").count() == 0, "an error before typing")
    t.shot("before")
    gst.fill("36AABC")
    ok(p.get_by_test_id("gstin-error").count() == 0, "an error while still typing")
    p.get_by_label("PAN", exact=True).click()  # leave the GSTIN field
    p.get_by_test_id("gstin-error").wait_for(timeout=5000)
    p.get_by_label("PAN", exact=True).fill("AABCU9603R")
    p.get_by_test_id("pan-form").get_by_role("button").click()
    p.wait_for_load_state("networkidle")
    p.wait_for_timeout(1500)
    t.shot("after")
    status, body = api("POST", "/auth/login", None, {"email": email, "password": "R49-partner-password-2026"}, raw=True)
    ok(status == 200, f"the new partner can't sign in ({status})")
    tok = body["access_token"]
    mine = api("GET", "/restaurants/mine", tok)
    app = api("GET", f"/restaurants/{mine[0]['id']}/application", tok)
    ok(app.get("pan") == "AABCU9603R", f"API pan {app.get('pan')}")
    forget(token=tok)
    return "hint before typing, error only after leaving the field; PAN AABCU9603R saved (account deleted afterwards)"


def pickup_collected(market: str) -> str:
    """A pickup order placed and paid over the API, accepted, ready and collected with its code."""
    m, tok = MARKET[market], token(market)
    rest, item = restaurant(market), menu_item(market, m["dish"])
    cart = [{"menu_item_id": item["id"], "quantity": 2}]
    q = api("POST", "/pricing/quote", tok, {"restaurant_id": rest["id"], "items": cart, "fulfillment": "pickup"})
    o = api("POST", "/orders", tok, {"restaurant_id": rest["id"], "items": cart, "quote_token": q["token"],
                                     "payment_method": m["method"], "fulfillment": "pickup"})
    init = api("POST", "/payments/initiate", tok, {"order_id": o["id"], "payment_method_type": m["method"]})
    api("POST", f"/payments/fake/{init['payment_intent_id']}/complete", tok, {"outcome": "succeeded"})
    for _ in range(30):
        if api("GET", f"/orders/{o['id']}", tok)["status"] == "placed":
            break
        time.sleep(1)
    partner = token(m["partner"])
    for st in ("accepted", "preparing", "ready"):
        api("PUT", f"/orders/{o['id']}/status", partner, {"status": st})
    code = api("GET", f"/orders/{o['id']}", tok).get("pickup_code")
    api("POST", f"/orders/{o['id']}/pickup", partner, {"code": code})
    return o["id"]


@fn(W, "/orders/{id}/track", "pickup-collected-wording", kind="display",
    action="A pickup order collected at the counter with its code; open its tracking page",
    expected="'Picked up. Enjoy your meal.' (not 'Delivered'), and the rating asks 'How was the food?' (nothing about a delivery)",
    verify="UI: the status line, the rating's question; API: GET /orders/{id} fulfillment pickup, status delivered")
def _(t: T) -> str:
    oid = pickup_collected(t.user)
    o = api("GET", f"/orders/{oid}", token(t.user))
    ok(o["fulfillment"] == "pickup" and o["status"] == "delivered", f"order {o['fulfillment']} {o['status']}")
    p = t.open(f"/orders/{oid}/track")

    def shown(text: str) -> bool:  # the page has a hidden copy of each line (two layouts)
        return any(x.is_visible() for x in p.get_by_text(text).all())

    for _ in range(40):
        if shown("Picked up. Enjoy your meal."):
            break
        p.wait_for_timeout(500)
    ok(shown("Picked up. Enjoy your meal."), "no 'Picked up. Enjoy your meal.'")
    ok(not shown("Delivered. Enjoy your meal."), "still says Delivered")
    ok(shown("How was the food?") and not shown("How were the food and the delivery?"), "the rating still asks about a delivery")
    t.shot("after")
    return f"pickup {oid[:8]}: 'Picked up. Enjoy your meal.'; rating 'How was the food?'"


@fn(A, "/partners", "who-approves", kind="display", users=("in",),
    action="As a viewer (no partners.edit), open Partners › Applications and the seeded applicant",
    expected="Where Approve would be: 'City ops for this city or the country manager approve this.'",
    verify="UI: who-approves; API: GET /user/admin/me (no partners.edit for the city)")
def _(t: T) -> str:
    p = t.open("/partners?tab=applications", who="viewer_in")
    p.get_by_role("button", name=re.compile("Kesar Kitchen")).first.click()
    p.get_by_test_id("who-approves").wait_for(timeout=15000)
    text = p.get_by_test_id("who-approves").inner_text()
    ok("country manager approve" in text, text)
    ok(p.get_by_role("button", name="Approve and go live").count() == 0, "a viewer sees Approve")
    t.shot("after")
    return f"'{text}' instead of Approve"


@fn(A, "/markets/{country}", "food-permit-switch", kind="form",
    action="As the country manager: US: Idaho's Food permit -> 'Not required', then back to 'Same as'; India: the "
           "country switch on, then off again",
    expected="Each change says it's saved; the API's settings change, and are put back",
    verify="UI: food-permit-switch; API: GET /user/markets (region / country settings.food_permit_required)")
def _(t: T) -> str:
    cc = "US" if t.user == "us" else "IN"
    cm = "cm_us" if t.user == "us" else "cm_in"
    p = t.open(f"/markets/{cc}", who=cm)
    box = p.get_by_test_id("food-permit-switch")
    box.wait_for(timeout=20000)
    box.scroll_into_view_if_needed()
    t.shot("before")

    def settings() -> dict:
        c = next(x for x in api("GET", "/markets", token(cm)) if x["code"] == cc)
        return {"country": c["settings"].get("food_permit_required"),
                **{r["code"]: (r.get("settings") or {}).get("food_permit_required") for r in c["regions"]}}

    before = settings()
    if t.user == "us":
        sel = box.get_by_test_id("food-permit-US-ID")
        sel.select_option("no")
        box.get_by_role("status").filter(has_text="saved").wait_for(timeout=10000)
        ok(settings()["US-ID"] is False, f"Idaho not saved: {settings()}")
        t.shot("after")
        sel.select_option("inherit")
        p.wait_for_timeout(1500)
        ok(settings()["US-ID"] is None, "Idaho not put back")
        return "Idaho: Not required saved (API false), then back to Same as the US (API none)"
    sw = box.get_by_test_id("food-permit-country")
    was = before["country"]
    sw.click()
    p.wait_for_timeout(1500)
    ok(bool(settings()["country"]) != bool(was), f"India's switch didn't change: {settings()}")
    t.shot("after")
    sw.click()
    p.wait_for_timeout(1500)
    ok(bool(settings()["country"]) == bool(was), "India not put back")
    return f"India's Food permit switched {'off' if was else 'on'} and back (API agrees each time)"


@fn(A, "/finance", "week-so-far", kind="display",
    action="As finance, open Finance for the country",
    expected="'Week so far' marked 'Not final', with each restaurant's and delivery partner's running amount; the totals "
             "are the API's sums",
    verify="UI: week-so-far, its totals; API: GET /finance/week-so-far (the payout run's own code)")
def _(t: T) -> str:
    cc = "US" if t.user == "us" else "IN"
    who = "finance_us" if t.user == "us" else "finance_in"
    p = t.open(f"/finance?scope={cc}", who=who)
    box = p.get_by_test_id("week-so-far")
    box.wait_for(timeout=20000)
    ok(box.get_by_test_id("week-so-far-not-final").is_visible(), "no 'Not final'")
    w = api("GET", f"/finance/week-so-far?country={cc}", token(who))
    for key, rows in (("restaurant_id", w["restaurants"]), ("rider_id", w["riders"])):
        want = sum((Decimal(r["to_pay"]) for r in rows), Decimal(0))
        shown = box.get_by_test_id(f"week-so-far-total-{key}").inner_text()
        got = Decimal(re.sub(r"[^\d.]", "", shown) or "0")
        ok(got == want.quantize(Decimal("0.01")), f"{key} total {shown} != {want}")
    t.shot("after")
    return (f"Week so far (not final): {len(w['restaurants'])} restaurants, {len(w['riders'])} partners; totals equal the API's "
            f"({w['week']['start']} to {w['week']['end']})")
