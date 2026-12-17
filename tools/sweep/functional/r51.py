"""R51: chargebacks under the decided rule, and no double refunds (US and India).

* /finance Chargebacks: five chargebacks on the customer's own orders, made here:
    A  delivered, food quality, lost      -> the restaurant bears the food (held while open)
    A2 delivered, food quality, won       -> nobody loses anything (held while open, then nothing)
    B  delivered, "not received", lost    -> BhojanGo bears it all; the delivery proof is attached on its own
    C  never accepted (the customer cancelled), food quality, lost -> BhojanGo bears it all; no refund went out
    D  delivered, fraud, lost             -> BhojanGo bears it all
  Each row's words are checked against the API (held, bearer, losses) and the database, and the bearer against an
  independent working of the rule from the order (status, food). Reconciliation names the same party.
* A refund that went out before the dispute: attached as evidence and sent to the bank on its own.
* No refund on a disputed charge: admin's refund panel, the website's tracking and Report a problem say "This payment
  is in a dispute with the bank"; the APIs refuse; no refund row is written.
Disputes come in through the local fake provider's signed webhook, shaped as Stripe's."""
from __future__ import annotations

import re
import time
import uuid
from decimal import Decimal

from framework import MARKET, T, api, fn, ok, sql, token

A, W = "admin", "web"
CC = {"us": "US", "in": "IN"}
FIN = {"us": "finance_us", "in": "finance_in"}
SUPPORT = {"us": "support_boi", "in": "support_hyd"}
CITY = {"us": "US-ID-BOI", "in": "IN-TG-HYD"}
IN_DISPUTE = "This payment is in a dispute with the bank"
_made: dict[str, dict] = {}


def paid(market: str) -> tuple[str, dict]:
    """A paid order of the customer's (2 of the dish), placed: (order id, payment init)."""
    from web import menu_item, restaurant
    m = MARKET[market]
    cust = token(market)
    rest = restaurant(market)
    items = [{"menu_item_id": menu_item(market, m["dish"])["id"], "quantity": 2}]
    q = api("POST", "/pricing/quote", cust, {"restaurant_id": rest["id"], "items": items, "deliver_to": m["to"]})
    o = api("POST", "/orders", cust, {"restaurant_id": rest["id"], "items": items, "payment_method": m["method"],
                                      "quote_token": q["token"], "delivery_address": m["addr"]})
    init = api("POST", "/payments/initiate", cust, {"order_id": o["id"], "payment_method_type": m["method"]})
    api("POST", f"/payments/fake/{init['payment_intent_id']}/complete", cust, {"outcome": "succeeded"})
    return o["id"], init


def deliver(market: str, oid: str, cust: str) -> None:
    """Accepted, cooked, picked up; the delivery partner's GPS is at the door; handed over with the customer's PIN."""
    from web import rt, uid
    m = MARKET[market]
    partner, rider = token(m["partner"]), token(m["rider"])
    for st in ("accepted", "preparing", "ready"):
        api("PUT", f"/orders/{oid}/status", partner, {"status": st})
    rt("POST", "/delivery/assign", token("ops_boi" if market == "us" else "ops_hyd"), {"order_id": oid, "driver_id": uid(rider)})
    api("PUT", f"/orders/{oid}/status", rider, {"status": "picked_up"})
    rt("POST", "/delivery/driver/location", rider, {"lat": m["to"]["lat"] + 0.0001, "lng": m["to"]["lng"], "accuracy": 8})
    pin = api("GET", f"/orders/{oid}", cust)["pin"]
    api("PUT", f"/orders/{oid}/status", rider, {"status": "delivered", "proof": {"method": "pin", "pin": pin}})


def chargeback(init: dict, reason: str) -> dict:
    from admin import webhook
    d = {"id": f"dp_r51_{uuid.uuid4().hex[:12]}", "amount": init["amount"], "currency": init["currency"].lower(), "reason": reason,
         "status": "needs_response", "payment_intent": init["client_secret"].split("_secret_")[0], "due_by": int(time.time()) + 7 * 86400}
    webhook("dispute.created", d)
    return d


def made(market: str) -> dict:
    """The five chargebacks (once per market): {label: {"order", "d", "delivered", "reason", "outcome"}}."""
    if market in _made:
        return _made[market]
    cust = token(market)
    plan = {"A": (True, "product_unacceptable", "lost"), "A2": (True, "product_unacceptable", "won"),
            "B": (True, "product_not_received", "lost"), "C": (False, "product_unacceptable", "lost"),
            "D": (True, "fraudulent", "lost")}
    out = {}
    for label, (delivered, reason, outcome) in plan.items():
        oid, init = paid(market)
        if delivered:
            deliver(market, oid, cust)
        d = chargeback(init, reason)
        if not delivered:  # never accepted: the customer cancels while the bank is deciding
            api("POST", f"/orders/{oid}/cancel", cust, {"reason": "customer_cancelled"})
        out[label] = {"order": oid, "d": d, "delivered": delivered, "reason": reason, "outcome": outcome}
    _made[market] = out
    return out


def the_rule(oid: str, reason: str, amount: int) -> tuple[str, int, int]:
    """R51 worked out here, not by the app: (bearer, restaurant's part, BhojanGo's part) of a lost chargeback."""
    status, food = sql("SELECT status, subtotal FROM orders WHERE id = %s::uuid", oid)[0]
    if status == "delivered" and reason == "product_unacceptable":
        theirs = min(int(Decimal(food) * 100), amount)
        return "restaurant", theirs, amount - theirs
    return "platform", 0, amount


def disputes(cc: str, who: str) -> dict[str, dict]:
    ds = api("GET", f"/finance/disputes?country={cc}", token(who))
    return {x["provider_dispute_id"]: x for x in (ds.get("items", ds) if isinstance(ds, dict) else ds)}


def cash(minor: int, cc: str) -> str:
    v = Decimal(minor) / 100
    if cc == "US":
        return f"${v:,.2f}"
    whole, frac = f"{v:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        tail = head[-2:] + "," + tail
        head = head[:-2]
    return "₹" + (f"{head},{tail}" if head else tail) + "." + frac


@fn(A, "/finance", "chargeback-who-bears", kind="number",
    action="Five chargebacks arrive (delivered food quality ×2, delivered not received, never-accepted food quality, "
           "delivered fraud); open Finance > Chargebacks; the bank rules (one food-quality one won, the rest lost)",
    expected="While open only the two delivered food-quality ones hold the restaurant's share; after: the lost delivered "
             "food-quality one is the restaurant's food, every other loss is BhojanGo's whole amount, the won one costs "
             "nothing; each row's words = the API = the database = the rule worked out from the order",
    verify="UI: dispute-row/dispute-state; API: GET /finance/disputes (held, loss_bearer, restaurant_loss, platform_loss); "
           "DB: payment_disputes + orders (status, subtotal)")
def _(t: T) -> str:
    cc, fin = CC[t.user], FIN[t.user]
    mine = made(t.user)
    p = t.open(f"/finance?scope={cc}", who=fin)
    box = p.get_by_role("region", name="Chargebacks")
    box.wait_for(timeout=20000)
    ds = disputes(cc, fin)
    bad = []

    def state(label: str) -> str:
        return box.get_by_test_id("dispute-row").filter(has_text=f"#{mine[label]['order'][:8].upper()}").get_by_test_id(
            "dispute-state").inner_text()

    for label, x in mine.items():
        d = ds[x["d"]["id"]]
        (held,), = sql("SELECT held FROM payment_disputes WHERE provider_dispute_id = %s", x["d"]["id"])
        want = d["held"] > 0
        if (x["delivered"] and x["reason"] == "product_unacceptable") != want or held != d["held"]:
            bad.append(f"{label}: held API {d['held']} DB {held}")
        words = state(label)
        if want and cash(d["held"], cc) not in words:
            bad.append(f"{label}: {words!r} lacks the hold {cash(d['held'], cc)}")
        if not want and "BhojanGo bears it" not in words:
            bad.append(f"{label}: {words!r} (nothing should be held)")
    t.shot("before")
    from admin import webhook
    for label, x in mine.items():
        webhook("dispute.closed", {**x["d"], "status": x["outcome"]})
    p.reload(wait_until="networkidle")
    box.wait_for(timeout=20000)
    ds = disputes(cc, fin)
    said = []
    for label, x in mine.items():
        d = ds[x["d"]["id"]]
        (bearer, rl, pl), = sql("SELECT loss_bearer, restaurant_loss, platform_loss FROM payment_disputes WHERE provider_dispute_id = %s",
                                x["d"]["id"])
        words = state(label)
        if x["outcome"] == "won":
            if (d["restaurant_loss"], d["platform_loss"], rl, pl) != (0, 0, 0, 0) or "Won" not in words:
                bad.append(f"{label}: won but {words!r} / {d['restaurant_loss']}/{d['platform_loss']}")
            said.append(f"{label} won: nothing lost")
            continue
        rule = the_rule(x["order"], x["reason"], d["amount"])
        if (d["loss_bearer"], d["restaurant_loss"], d["platform_loss"]) != rule or (bearer, rl, pl) != rule:
            bad.append(f"{label}: API {d['loss_bearer']}/{d['restaurant_loss']}/{d['platform_loss']} DB {bearer}/{rl}/{pl} rule {rule}")
        if rule[0] == "restaurant" and not (cash(rule[1], cc) in words and cash(rule[2], cc) in words and "restaurant bears" in words):
            bad.append(f"{label}: {words!r} lacks the restaurant's {cash(rule[1], cc)}")
        if rule[0] == "platform" and not (f"BhojanGo bears {cash(rule[2], cc)}" in words):
            bad.append(f"{label}: {words!r} lacks 'BhojanGo bears {cash(rule[2], cc)}'")
        said.append(f"{label} ({'delivered' if x['delivered'] else 'never accepted'}, {x['reason']}): "
                    f"{rule[0]} {cash(rule[1], cc)} / BhojanGo {cash(rule[2], cc)}")
    ok(not bad, "; ".join(bad[:6]))
    box.get_by_test_id("dispute-row").filter(has_text=f"#{mine['A']['order'][:8].upper()}").scroll_into_view_if_needed()
    t.shot("after")
    return "; ".join(said)


@fn(A, "/finance", "chargeback-delivery-proof", kind="display",
    action="Open the evidence of the delivered 'not received' chargeback",
    expected="The delivery proof is there on its own: when it was handed over with the customer's PIN, the delivery "
             "partner's GPS at drop-off and how far from the address; the order that was never accepted has none",
    verify="UI: dispute-evidence, evidence-auto-delivery; API: GET /finance/disputes/{id} evidence (auto); DB: orders.delivery_proof (at, gps)")
def _(t: T) -> str:
    cc, fin = CC[t.user], FIN[t.user]
    mine = made(t.user)
    ds = disputes(cc, fin)
    b, c = ds[mine["B"]["d"]["id"]], ds[mine["C"]["d"]["id"]]
    (proof,), = sql("SELECT delivery_proof FROM orders WHERE id = %s::uuid", mine["B"]["order"])
    ok(proof.get("method") == "pin" and proof.get("gps"), f"no PIN/GPS proof kept: {proof}")
    auto = [e for e in b["evidence"] if e.get("auto") == "delivery"]
    ok(len(auto) == 1, f"delivery evidence: {b['evidence']}")
    note = auto[0]["note"]
    ok(f"{proof['gps']['lat']:.5f}, {proof['gps']['lng']:.5f}" in note and "4-digit delivery PIN" in note, note)
    ok(not [e for e in c["evidence"] if e.get("auto")], f"never accepted has auto evidence: {c['evidence']}")
    p = t.open(f"/finance?scope={cc}", who=fin)
    box = p.get_by_role("region", name="Chargebacks")
    row = box.get_by_test_id("dispute-row").filter(has_text=f"#{mine['B']['order'][:8].upper()}")
    row.wait_for(timeout=20000)
    t.shot("before")
    row.get_by_role("button", name="Evidence").click()
    ev = box.get_by_test_id("evidence-auto-delivery")
    ev.wait_for(timeout=15000)
    shown = ev.inner_text()
    ok("Delivery proof (added automatically)" in shown and note[:60] in shown, shown[:200])
    t.shot("after")
    m = re.search(r"(\d+) m from the delivery address", note)
    return f"auto: PIN handover at {proof['at'][:16]}, GPS {proof['gps']['lat']:.5f},{proof['gps']['lng']:.5f} ({m.group(1) if m else '?'} m); never-accepted: none"


def _recon_check(cc: str, fin: str, mine: dict, start: str, end: str) -> tuple[dict, list[str]]:
    """The reconciliation's chargebacks for a week against the database: each of the five on the right party, and
    the week's totals = the sum of the database's losses for disputes decided in it (payout zone)."""
    rec = api("GET", f"/finance/reconciliation?country={cc}&start={start}&end={end}", token(fin))["chargebacks"]
    by = {x["order_id"]: x for x in rec["items"]}
    bad = []
    for label, x in mine.items():
        it = by.get(x["order"])
        if it is None:
            bad.append(f"{label} missing from {start}")
            continue
        (bearer, rl), = sql("SELECT loss_bearer, restaurant_loss FROM payment_disputes WHERE provider_dispute_id = %s", x["d"]["id"])
        if (it["bears"] or None) != (bearer if x["outcome"] == "lost" else None) or it["restaurant_loss"] != rl:
            bad.append(f"{label}: recon {it['bears']}/{it['restaurant_loss']} DB {bearer}/{rl}")
    tz = "America/Boise" if cc == "US" else "Asia/Kolkata"
    db_r, db_b = sql("SELECT coalesce(sum(restaurant_loss), 0), coalesce(sum(platform_loss), 0) FROM payment_disputes "
                     "WHERE country = %s AND outcome = 'lost' AND closed_at >= (%s::date::timestamp AT TIME ZONE %s) "
                     "AND closed_at < (%s::date::timestamp AT TIME ZONE %s)", cc, start, tz, end, tz)[0]
    if (rec["restaurant_bears"], rec["bhojango_bears"]) != (db_r, db_b):
        bad.append(f"{start}: API {rec['restaurant_bears']}/{rec['bhojango_bears']} DB {db_r}/{db_b}")
    return rec, bad


@fn(A, "/finance", "recon-chargebacks", kind="number",
    action="Finance reconciliation after the five chargebacks: this week's (API), then, with the five decided a week "
           "earlier, last week's as Finance shows it (the page shows completed weeks)",
    expected="Chargebacks: lost N (restaurants bear X, BhojanGo bears Y), won, still open; X and Y the API's and the sum of the "
             "database's losses for the week; each of the five on the right party",
    verify="UI: recon-chargebacks, recon-cb-restaurant, recon-cb-bhojango; API: GET /finance/reconciliation chargebacks; "
           "DB: payment_disputes closed in the week")
def _(t: T) -> str:
    cc, fin = CC[t.user], FIN[t.user]
    mine = made(t.user)
    from admin import webhook
    for x in mine.values():  # decided by chargeback-who-bears; a second close is ignored (each event applies once)
        webhook("dispute.closed", {**x["d"], "status": x["outcome"]})
    wk = api("GET", f"/finance/week-so-far?country={cc}", token(fin))["week"]
    _, bad = _recon_check(cc, fin, mine, wk["start"], wk["end"])
    # Finance shows completed weeks only: the five as if the bank had decided them 7 days earlier (this test
    # database only), so last week's reconciliation carries them
    ids = [x["d"]["id"] for x in mine.values()]
    sql("UPDATE payment_disputes SET closed_at = closed_at - interval '7 days', opened_at = opened_at - interval '7 days' "
        "WHERE provider_dispute_id = ANY(%s) AND closed_at >= (%s::date::timestamp AT TIME ZONE %s)", ids, wk["start"],
        "America/Boise" if cc == "US" else "Asia/Kolkata")
    last = api("GET", f"/finance/payout-weeks?country={cc}", token(fin))["weeks"][0]
    rec, more = _recon_check(cc, fin, mine, last["start"], last["end"])
    bad += more
    p = t.open(f"/finance?scope={cc}", who=fin)
    ok(p.get_by_test_id("payout-week").input_value() == last["start"], "Finance isn't on last week")
    line = p.get_by_test_id("recon-chargebacks")
    line.wait_for(timeout=20000)
    shown_r, shown_b = p.get_by_test_id("recon-cb-restaurant").inner_text(), p.get_by_test_id("recon-cb-bhojango").inner_text()
    if shown_r != cash(rec["restaurant_bears"], cc) or shown_b != cash(rec["bhojango_bears"], cc):
        bad.append(f"shown {shown_r}/{shown_b}, API {rec['restaurant_bears']}/{rec['bhojango_bears']}")
    ok(not bad, "; ".join(bad[:6]))
    line.scroll_into_view_if_needed()
    t.shot("after")
    return (f"this week (API) and last week (shown): {rec['lost']} lost: restaurants {shown_r}, BhojanGo {shown_b} "
            f"(= API = DB); {rec['won']} won, {rec['open']} open; each of the five on the right party")


@fn(A, "/finance", "refund-then-dispute", kind="form",
    action="Support refunds one dish on a delivered order; then the customer's bank opens a chargeback",
    expected="The refund is attached as evidence on its own ('Refund (added automatically)', with the amount) and sent to "
             "the bank at once ('Sent to the bank on …')",
    verify="UI: evidence-auto-refund, 'Sent to the bank'; API: GET /finance/disputes (evidence, evidence_submitted_at, status); "
           "DB: refunds (amount)")
def _(t: T) -> str:
    cc, fin = CC[t.user], FIN[t.user]
    cust = token(t.user)
    oid, init = paid(t.user)
    deliver(t.user, oid, cust)
    o = api("GET", f"/orders/{oid}", cust)
    r = api("POST", f"/payments/orders/{oid}/refunds", token(SUPPORT[t.user]),
            {"items": [{"menu_item_id": o["items"][0]["menu_item_id"], "quantity": 1}], "reason": "missing_item"})
    (db_amount,), = sql("SELECT amount FROM refunds WHERE order_id = %s::uuid", oid)
    ok(db_amount == r["amount"], f"refund API {r['amount']} DB {db_amount}")
    p = t.open(f"/finance?scope={cc}", who=fin)
    p.get_by_role("region", name="Chargebacks").wait_for(timeout=20000)
    t.shot("before")
    d = chargeback(init, "credit_not_processed")
    x = disputes(cc, fin)[d["id"]]
    ok(x["evidence_submitted_at"] and x["status"] == "under_review", f"not sent: {x['status']} {x['evidence_submitted_at']}")
    note = next((e["note"] for e in x["evidence"] if e.get("auto") == "refund"), "")
    ok(cash(db_amount, cc) in note, f"{cash(db_amount, cc)} not in {note!r}")
    p.reload(wait_until="networkidle")
    box = p.get_by_role("region", name="Chargebacks")
    row = box.get_by_test_id("dispute-row").filter(has_text=f"#{oid[:8].upper()}")
    row.wait_for(timeout=20000)
    row.get_by_role("button", name="Evidence").click()
    ev = box.get_by_test_id("evidence-auto-refund")
    ev.wait_for(timeout=15000)
    ok("Refund (added automatically)" in ev.inner_text(), ev.inner_text()[:160])
    ok(box.get_by_text(re.compile(r"Sent to the bank on")).count(), "no 'Sent to the bank'")
    t.shot("after")
    return f"refund {cash(db_amount, cc)} (API = DB) attached and sent on its own; status {x['status']}"


@fn(A, "/operations", "refund-in-dispute", kind="error",
    action="Support opens a delivered order whose payment has an open chargeback, to refund a dish",
    expected="'This payment is in a dispute with the bank. No refund can be sent'; no refund form; the API refuses with the "
             "same words; no refund is written",
    verify="UI: refund-in-dispute; API: POST /payments/orders/{id}/refunds -> 409; DB: refunds (none)")
def _(t: T) -> str:
    cust, sup = token(t.user), SUPPORT[t.user]
    oid, init = paid(t.user)
    deliver(t.user, oid, cust)
    p = t.open(f"/operations?scope={CITY[t.user]}&tab=support&order={oid}", who=sup)
    p.get_by_role("button", name="Refund to original payment").wait_for(timeout=20000)
    t.shot("before")
    chargeback(init, "fraudulent")
    p.reload(wait_until="networkidle")
    msg = p.get_by_test_id("refund-in-dispute")
    msg.wait_for(timeout=20000)
    ok(IN_DISPUTE in msg.inner_text(), msg.inner_text())
    ok(p.get_by_role("button", name="Refund to original payment").count() == 0, "the refund button is still there")
    o = api("GET", f"/orders/{oid}", cust)
    st, body = api("POST", f"/payments/orders/{oid}/refunds", token(sup),
                   {"items": [{"menu_item_id": o["items"][0]["menu_item_id"], "quantity": 1}], "reason": "missing_item"}, raw=True)
    ok(st == 409 and IN_DISPUTE in str(body), f"API {st} {str(body)[:120]}")
    ok(sql("SELECT count(*) FROM refunds WHERE order_id = %s::uuid", oid)[0][0] == 0, "a refund was written")
    t.shot("after")
    return f"'{msg.inner_text()[:60]}…'; API {st}; no refund row"


@fn(W, "/orders/[id]/track", "refund-in-dispute", kind="error",
    action="The customer cancels an order the restaurant hadn't accepted while their bank is deciding a chargeback on it",
    expected="The order says 'This payment is in a dispute with the bank…' instead of a refund line; no refund goes out",
    verify="UI: refund-line; API: GET /orders/{id} payment_in_dispute, status cancelled; DB: refunds (none), payment_intents (not refunded)")
def _(t: T) -> str:
    cust = token(t.user)
    oid, init = paid(t.user)
    p = t.open(f"/orders/{oid}/track")
    t.shot("before")
    chargeback(init, "product_unacceptable")
    api("POST", f"/orders/{oid}/cancel", cust, {"reason": "customer_cancelled"})
    p.reload(wait_until="networkidle")
    line = p.get_by_test_id("refund-line")
    line.wait_for(timeout=20000)
    o = api("GET", f"/orders/{oid}", cust)
    ok(o["status"] == "cancelled" and o["payment_in_dispute"] is True, f"{o['status']} {o.get('payment_in_dispute')}")
    ok(IN_DISPUTE in line.inner_text(), line.inner_text())
    (n,), = sql("SELECT count(*) FROM refunds WHERE order_id = %s::uuid", oid)
    (st, refunded), = sql("SELECT status, coalesce(refunded_amount, 0) FROM payment_intents WHERE order_id = %s::uuid "
                          "AND status <> 'failed' ORDER BY created_at DESC LIMIT 1", oid)
    ok(n == 0 and refunded == 0, f"refunds {n}, intent {st} refunded {refunded}")
    t.shot("after")
    return f"cancelled; '{line.inner_text()[:70]}…'; refunds 0, payment {st}"


@fn(W, "/account/orders/[id]/report", "in-dispute", kind="error",
    action="The customer opens Report a problem on a delivered order whose payment is in a chargeback",
    expected="'This payment is in a dispute with the bank…' instead of the form; the API refuses a report (IN_DISPUTE); "
             "no refund, no ticket",
    verify="UI: report-in-dispute; API: POST /orders/{id}/problems -> 409 IN_DISPUTE; DB: refunds, support_tickets (none)")
def _(t: T) -> str:
    cust = token(t.user)
    oid, init = paid(t.user)
    deliver(t.user, oid, cust)
    p = t.open(f"/account/orders/{oid}/report")
    p.get_by_role("heading", name="Report a problem", level=1).wait_for(timeout=20000)
    t.shot("before")
    chargeback(init, "general")
    p.reload(wait_until="networkidle")
    msg = p.get_by_test_id("report-in-dispute")
    msg.wait_for(timeout=20000)
    ok(IN_DISPUTE in msg.inner_text(), msg.inner_text())
    o = api("GET", f"/orders/{oid}", cust)
    st, body = api("POST", f"/orders/{oid}/problems", cust,
                   {"items": [{"menu_item_id": o["items"][0]["menu_item_id"], "quantity": 1}], "reason": "missing_item"}, raw=True)
    ok(st == 409 and "IN_DISPUTE" in str(body), f"API {st} {str(body)[:120]}")
    (r,), = sql("SELECT count(*) FROM refunds WHERE order_id = %s::uuid", oid)
    (tk,), = sql("SELECT count(*) FROM support_tickets WHERE order_id = %s::uuid", oid)
    ok(r == 0 and tk == 0, f"refunds {r}, tickets {tk}")
    t.shot("after")
    return f"'{msg.inner_text()[:60]}…'; API {st} IN_DISPUTE; no refund, no ticket"
