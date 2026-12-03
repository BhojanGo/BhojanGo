"""R55: the r54 review's list, checked on the website and the admin console (US and India).

* Tracking steps follow the real status (delivery: Placed → Accepted → Preparing → Waiting for delivery partner →
  Picked up → On the way → Delivered; pickup: Placed → Accepted → Preparing → Ready for pickup → Picked up), driven
  through every status over the API; "Picked up" is never done before the partner confirms; no "Finding a delivery
  partner" line.
* A cancelled order: "Cancelled", why, the refund; no progress bar, no map.
* The tracking map frames the restaurant and the address from the first paint (never the whole world).
* Checkout's tips: the city's choices with its default preselected, before an address is set and after.
* Report a problem during a dispute: explains it and "Chat with support" opens a support ticket about the order.
* Text sizes at 1280 and 1440 px: website body text ≥ 15 px and every other text ≥ 14 px (uppercase tags ≥ 12 px);
  admin ≥ 14 px everywhere.
* Admin Promotions loads its offer budgets at "All markets" (root cause: it asked for country=ALL, 422); no
  "Confirm with CA" tag.
"""
from __future__ import annotations

import re
import time
import uuid

from framework import MARKET, T, api, fn, ok, sql, token

A, W = "admin", "web"
TR = "/orders/[id]/track"
CC = {"us": "US", "in": "IN"}
CITY = {"us": "US-ID-BOI", "in": "IN-TG-HYD"}

# the current step for each status (packages/ui trackingSteps)
DELIVERY = ["placed", "accepted", "preparing", "waiting_partner", "picked_up", "on_the_way", "delivered"]
PICKUP = ["placed", "accepted", "preparing", "ready_pickup", "collected"]
NOW = {"placed": "placed", "accepted": "accepted", "preparing": "preparing", "ready": "waiting_partner", "picked_up": "on_the_way"}
NOW_PICKUP = {"placed": "placed", "accepted": "accepted", "preparing": "preparing", "ready": "ready_pickup"}


def _states(p, which: str) -> dict[str, str]:  # type: ignore[no-untyped-def]
    steps = p.get_by_test_id(which).locator("li")
    return {steps.nth(i).get_attribute("data-testid").removeprefix("step-"): steps.nth(i).get_attribute("data-state")
            for i in range(steps.count())}


def _wait_current(p, which: str, keys: list[str], current: str | None) -> dict[str, str]:  # type: ignore[no-untyped-def]
    """Wait (live, no reload) until `current` is the current step; every step before it done, every one after to come."""
    want = {k: ("done" if current is None or keys.index(k) < keys.index(current) else "current" if k == current else "todo")
            for k in keys}
    got: dict[str, str] = {}
    for _ in range(40):
        got = _states(p, which)
        if got == want:
            return got
        time.sleep(0.5)
    ok(False, f"steps {got} (want {want})")
    return got


def _short(states: dict[str, str]) -> str:
    return " ".join(f"{k}:{v[0]}" for k, v in states.items())


@fn(W, TR, "r55-steps-delivery", kind="display",
    action="Watch a delivery order's tracking while it goes through every status (placed, accepted, preparing, ready, "
           "a partner assigned, picked up, delivered)",
    expected="Seven steps; the current one is the order's real status (ready = 'Waiting for delivery partner'; "
             "picked up = 'Picked up' done and 'On the way' current); 'Picked up' is never done before the partner "
             "confirms; no 'Finding a delivery partner' line",
    verify="UI: delivery-steps li data-state; API: GET /orders/{id} status after each step")
def _(t: T) -> str:
    from web import paid_order, rt, uid
    m, cust = t.m, token(t.user)
    oid = paid_order(t.user)
    p = t.open(f"/orders/{oid}/track")
    partner, rider = token(m["partner"]), token(m["rider"])
    ops = token("ops_boi" if t.user == "us" else "ops_hyd")
    seen = []
    for st in ("placed", "accepted", "preparing", "ready", "assigned", "picked_up", "delivered"):
        if st in ("accepted", "preparing", "ready"):
            api("PUT", f"/orders/{oid}/status", partner, {"status": st})
        elif st == "assigned":
            rt("POST", "/delivery/assign", ops, {"order_id": oid, "driver_id": uid(rider)})
        elif st == "picked_up":
            api("PUT", f"/orders/{oid}/status", rider, {"status": "picked_up"})
        elif st == "delivered":
            api("PUT", f"/orders/{oid}/status", rider, {"status": "delivered",
                                                        "proof": {"method": "pin", "pin": api("GET", f"/orders/{oid}", cust)["pin"]}})
        real = api("GET", f"/orders/{oid}", cust)["status"]
        ok(real == ("ready" if st == "assigned" else st), f"API status {real} after {st}")
        got = _wait_current(p, "delivery-steps", DELIVERY, None if real == "delivered" else NOW[real])
        if real != "picked_up" and real != "delivered":
            ok(got["picked_up"] == "todo", f"'Picked up' is {got['picked_up']} at {real}")
        ok(p.get_by_text("Finding a delivery partner").count() == 0, f"'Finding a delivery partner' at {real}")
        if st in ("ready", "picked_up"):
            t.shot(st)
        seen.append(f"{st}→{_short(got)}")
    return "; ".join(seen)


@fn(W, TR, "r55-steps-pickup", kind="display",
    action="Watch a pickup order's tracking through placed, accepted, preparing, ready and collected (the code at the counter)",
    expected="Five steps: Placed, Accepted, Preparing, Ready for pickup, Picked up; the current one is the real status; "
             "no delivery steps",
    verify="UI: pickup-steps li data-state; API: GET /orders/{id} status")
def _(t: T) -> str:
    from web import menu_item, restaurant
    m, cust, partner = t.m, token(t.user), token(t.m["partner"])
    rest, item = restaurant(t.user), menu_item(t.user, m["dish"])
    cart = [{"menu_item_id": item["id"], "quantity": 2}]
    q = api("POST", "/pricing/quote", cust, {"restaurant_id": rest["id"], "items": cart, "fulfillment": "pickup"})
    o = api("POST", "/orders", cust, {"restaurant_id": rest["id"], "items": cart, "payment_method": m["method"], "quote_token": q["token"]},
            headers={"X-Idempotency-Key": str(uuid.uuid4())})
    init = api("POST", "/payments/initiate", cust, {"order_id": o["id"], "payment_method_type": m["method"]})
    api("POST", f"/payments/fake/{init['payment_intent_id']}/complete", cust, {"outcome": "succeeded"})
    for _ in range(30):
        if api("GET", f"/orders/{o['id']}", cust)["status"] == "placed":
            break
        time.sleep(1)
    p = t.open(f"/orders/{o['id']}/track")
    ok(p.get_by_test_id("delivery-steps").count() == 0, "delivery steps on a pickup order")
    seen = []
    for st in ("placed", "accepted", "preparing", "ready", "collected"):
        if st in ("accepted", "preparing", "ready"):
            api("PUT", f"/orders/{o['id']}/status", partner, {"status": st})
        elif st == "collected":
            api("POST", f"/orders/{o['id']}/pickup", partner, {"code": api("GET", f"/orders/{o['id']}", cust)["pickup_code"]})
        real = api("GET", f"/orders/{o['id']}", cust)["status"]
        ok(real == ("delivered" if st == "collected" else st), f"API status {real} after {st}")
        if st == "collected":
            p.reload(wait_until="networkidle")
        got = _wait_current(p, "pickup-steps", PICKUP, None if real == "delivered" else NOW_PICKUP[real])
        if st == "ready":
            t.shot("ready")
        seen.append(f"{st}→{_short(got)}")
    return "; ".join(seen)


@fn(W, TR, "r55-cancelled", kind="display", action="Open a paid order the customer cancelled",
    expected="'Cancelled', why ('You cancelled this order.'), and the refund line; no progress bar, no steps, no map",
    verify="UI: cancelled-card, cancel-reason, refund-line; no progressbar or map; API: status cancelled, "
           "cancellation_reason customer_cancelled")
def _(t: T) -> str:
    from web import paid_order
    cust = token(t.user)
    oid = paid_order(t.user)
    api("POST", f"/orders/{oid}/cancel", cust, {"reason": "customer_cancelled"})
    o = api("GET", f"/orders/{oid}", cust)
    ok(o["status"] == "cancelled" and o["cancellation_reason"] == "customer_cancelled", f"{o['status']} {o['cancellation_reason']}")
    p = t.open(f"/orders/{oid}/track")
    card = p.get_by_test_id("cancelled-card")
    card.wait_for(timeout=20000)
    ok(card.get_by_test_id("eta").inner_text().strip() == "Cancelled", card.inner_text())
    reason = p.get_by_test_id("cancel-reason").inner_text().strip()
    ok(reason == "You cancelled this order.", reason)
    refund = p.get_by_test_id("refund-line").inner_text().strip()
    ok(re.search(r"refund|refunded", refund, re.I), refund)
    ok(p.get_by_role("progressbar").count() == 0, "a progress bar on a cancelled order")
    ok(p.get_by_test_id("delivery-steps").count() == 0, "steps on a cancelled order")
    ok(p.locator(".maplibregl-map").count() == 0, "a map on a cancelled order")
    t.shot("cancelled")
    return f"Cancelled · {reason} · {refund}"


@fn(W, TR, "r55-map-fits", kind="display", action="Open tracking right after paying (no delivery partner yet)",
    expected="The map shows the restaurant and the delivery address, apart and both in view (never the whole world)",
    verify="UI: the two markers' positions in the map box")
def _(t: T) -> str:
    from web import paid_order
    oid = paid_order(t.user)
    p = t.open(f"/orders/{oid}/track")
    p.locator(".maplibregl-marker").nth(1).wait_for(timeout=20000)
    p.wait_for_timeout(1500)
    box = p.locator(".maplibregl-map").first.bounding_box()
    pts = [p.locator(".maplibregl-marker").nth(i).bounding_box() for i in range(2)]
    centres = [(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2) for b in pts]
    inside = all(box["x"] <= x <= box["x"] + box["width"] and box["y"] <= y <= box["y"] + box["height"] for x, y in centres)
    apart = ((centres[0][0] - centres[1][0]) ** 2 + (centres[0][1] - centres[1][1]) ** 2) ** 0.5
    ok(inside, f"a marker outside the map: {centres} in {box}")
    ok(apart > 60, f"the markers are {apart:.0f} px apart: zoomed out too far")
    t.shot("fitted")
    return f"restaurant and address both in view, {apart:.0f} px apart"


def _tips(p) -> tuple[list[str], str | None]:  # type: ignore[no-untyped-def]
    group = p.get_by_role("radiogroup", name="Tip your delivery partner")
    group.wait_for(timeout=20000)
    p.wait_for_timeout(1500)
    radios = group.get_by_role("radio")
    labels = [radios.nth(i).inner_text().strip() for i in range(radios.count())]
    on = next((radios.nth(i).inner_text().strip() for i in range(radios.count()) if radios.nth(i).get_attribute("aria-checked") == "true"), None)
    return labels, on


@fn(W, "/checkout", "r55-tips-same", kind="display",
    action="Open checkout with a cart before any address is set (a new customer), then as a customer with an address",
    expected="The same tip choices both times (No tip, the city's three amounts, Other) with the city's default "
             "preselected: Boise $2/$3/$5 ($3), Hyderabad ₹10/₹20/₹30 (₹20)",
    verify="UI: the tip radios; API: GET /pricing/tips?restaurant_id (the city's rule)")
def _(t: T) -> str:
    from web import restaurant
    o = __import__("web").orders(t)
    ok(o.get("cart"), "no cart")
    rest = restaurant(t.user)
    rule = api("GET", f"/pricing/tips?restaurant_id={rest['id']}")
    out = {}
    for who in ("fresh", t.user):
        p = t.open("/", who=who)
        p.evaluate("cart => localStorage.setItem('bhojango-bag', JSON.stringify({state: cart, version: 0}))", o["cart"])
        p = t.open("/checkout", who=who)
        out[who] = _tips(p)
        t.shot("no-address" if who == "fresh" else "with-address")
    (before, on0), (after, on1) = out["fresh"], out[t.user]
    ok(before == after, f"before an address {before}, after {after}")
    ok(on0 == on1 and on0 is not None, f"preselected {on0!r} vs {on1!r}")
    amounts = [float(a) for a in rule["amounts"]]
    shown = [float(re.sub(r"[^\d.]", "", x)) for x in before if re.search(r"\d", x)]
    ok(shown == amounts, f"shown {shown}, the city's rule {amounts}")
    ok(float(re.sub(r"[^\d.]", "", on0)) == amounts[rule["default_index"]], f"preselected {on0}, rule default {amounts[rule['default_index']]}")
    return f"{' | '.join(before)} (preselected {on0}) before and after an address"


@fn(W, "/account/orders/[id]/report", "r55-dispute-chat", kind="form",
    action="Open Report a problem on a delivered order whose payment the bank is disputing; Chat with support; send a message",
    expected="It explains the dispute (the bank decides, no refund or report meanwhile) and offers Chat with support; "
             "the message reaches support as a ticket about this order",
    verify="UI: report-in-dispute, chat-support, support-sent; DB: a support ticket (kind message) for the order")
def _(t: T) -> str:
    from r51 import chargeback, deliver, paid
    oid, init = paid(t.user)
    cust = token(t.user)
    deliver(t.user, oid, cust)
    chargeback(init, "product_unacceptable")
    for _ in range(20):
        if api("GET", f"/orders/{oid}", cust).get("payment_in_dispute"):
            break
        time.sleep(1)
    p = t.open(f"/account/orders/{oid}/report")
    box = p.get_by_test_id("report-in-dispute")
    box.wait_for(timeout=20000)
    ok("dispute" in box.inner_text().lower(), box.inner_text())
    t.shot("dispute")
    p.get_by_test_id("chat-support").click()
    note = f"R55 check: my bank is looking at order {oid[:8]}; the food never came."
    p.get_by_role("textbox", name=re.compile("Your message to support")).fill(note)
    p.get_by_test_id("support-send").click()
    p.get_by_test_id("support-sent").wait_for(timeout=20000)
    t.shot("sent")
    rows = sql("SELECT kind, topic, status FROM support_tickets WHERE order_id = %s AND kind = 'message'", oid)
    ok(len(rows) == 1 and rows[0][1] == "payments-refunds", f"tickets {rows}")
    return f"explained; ticket {rows[0]} for the order"


# ── text sizes (1280 and 1440 px) ────────────────────────────────────────────────────────────────────────────────────

SIZES_JS = """() => {
  const out = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) {
    const n = w.currentNode, s = n.textContent.trim();
    if (!s) continue;
    const el = n.parentElement;
    if (!el || el.closest('script,style,noscript,[aria-hidden=true],.maplibregl-ctrl,.sr-only')) continue;
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    if (r.width <= 1 || r.height <= 1 || cs.visibility === 'hidden' || cs.display === 'none' || +cs.opacity === 0) continue;
    out.push({ t: s.slice(0, 40), px: parseFloat(cs.fontSize), upper: cs.textTransform === 'uppercase', body: !!el.closest('.text-body') && !el.closest('.text-small,.text-caption,.text-label') });
  }
  return out;
}"""


def _sizes(p) -> list[dict]:  # type: ignore[no-untyped-def]
    p.wait_for_timeout(800)
    return p.evaluate(SIZES_JS)


@fn(W, "*", "r55-text-size", kind="display",
    action="Measure every visible text on the home, city, restaurant, checkout, tracking, orders and help pages at 1280 and 1440 px",
    expected="Body text at least 15 px; every other text (prices, bill lines, descriptions) at least 14 px; only "
             "uppercase tags may be 12 px",
    verify="UI: computed font sizes of every visible text node")
def _(t: T) -> str:
    from web import paid_order, restaurant
    rest = restaurant(t.user)
    oid = paid_order(t.user)
    city = "/us/boise" if t.user == "us" else "/in/hyderabad"
    pages = ["/", city, f"{city}/{rest['slug']}", f"/orders/{oid}/track", "/account/orders", "/help"]
    worst = {}
    for width in (1280, 1440):
        for path in pages:
            p = t.open(path, width=width)
            for x in _sizes(p):
                limit = 12 if x["upper"] else 15 if x["body"] else 14
                ok(x["px"] >= limit - 0.05, f"{path} at {width}: {x['t']!r} is {x['px']} px (min {limit})")
                k = "body" if x["body"] else "tag" if x["upper"] else "other"
                worst[k] = min(worst.get(k, 99), x["px"])
        if width == 1280:
            t.shot("restaurant-1280")
    return f"smallest at 1280/1440: body {worst.get('body')} px, other {worst.get('other')} px, uppercase tags {worst.get('tag')} px"


@fn(A, "*", "r55-admin-text-size", kind="display", users=("cm_us", "cm_in"),
    action="Measure every visible text on Overview, Operations, Partners, Pricing & Rules, Finance and Settings at 1280 and 1440 px",
    expected="No text under 14 px (tags and table headings included)",
    verify="UI: computed font sizes of every visible text node")
def _(t: T) -> str:
    worst = 99.0
    for width in (1280, 1440):
        for path in ("/overview", "/operations", "/partners", "/pricing", "/pricing?tab=promotion", "/finance", "/settings"):
            p = t.open(path, width=width)
            for x in _sizes(p):
                ok(x["px"] >= 14 - 0.05, f"{path} at {width}: {x['t']!r} is {x['px']} px")
                worst = min(worst, x["px"])
    t.shot("pricing-1440")
    return f"smallest text {worst} px"


@fn(A, "/pricing", "r55-promotions-all-markets", kind="display", users=("cm_us", "cm_in", "super"),
    action="Open Pricing & Rules → Promotions at All markets (the default scope)",
    expected="The offer budgets load (one table per country the admin sees), never 'The offer budgets didn't load' "
             "with the API up; no request asks for country=ALL",
    verify="UI: the budget tables; network: every /rules/offers/budgets answer 200")
def _(t: T) -> str:
    asked: list[tuple[int, str]] = []
    p = t.open("/overview")
    p.on("response", lambda r: asked.append((r.status, r.url.split("/api/")[-1])) if "offers/budgets" in r.url else None)
    p = t.open("/pricing?scope=*&tab=promotion")
    p.wait_for_timeout(2500)
    ok(p.get_by_text("The offer budgets didn't load").count() == 0, "'didn't load' with the API up")
    tables = p.get_by_role("region", name="BhojanGo offer budgets")
    want = 2 if t.user == "super" else 1
    ok(tables.count() == want, f"{tables.count()} budget tables, want {want}")
    ok(asked and all(s == 200 for s, _ in asked) and not any("ALL" in u for _, u in asked), f"budget calls {asked}")
    t.shot("all-markets")
    return f"{tables.count()} table(s); calls {sorted({u for _, u in asked})}"


@fn(A, "/pricing", "r55-no-ca-tag", kind="display", users=("super",),
    action="Open India's tax and business rules (GST on food, GST on commission, TDS)",
    expected="The rules are listed with their values; no internal 'Confirm with CA' tag (the to-do lives in "
             "docs/launch/india-readiness.md and the rule's ca_confirmed flag)",
    verify="UI: the rules list; API: the rules still carry ca_confirmed false")
def _(t: T) -> str:
    seen = []
    for tab in ("tax", "business"):
        p = t.open(f"/pricing?scope=IN&tab={tab}")
        p.get_by_role("region", name="Rules").wait_for(timeout=15000)
        ok(p.get_by_text(re.compile("confirm with ca", re.I)).count() == 0, f"'Confirm with CA' on {tab}")
        seen.append(tab)
    t.shot("tax")
    flagged = sql("SELECT count(*) FROM rules WHERE scope_id = 'IN' AND status = 'published' AND params->>'ca_confirmed' = 'false'")[0][0]
    ok(flagged >= 1, "no rule still waiting on a CA (the data flag)")
    return f"no tag on {', '.join(seen)}; {flagged} rules still flagged in the data"
