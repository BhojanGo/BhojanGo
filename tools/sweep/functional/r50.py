"""R50: a restaurant's payout line by line, checked on the admin console (US and India):

* /finance "Week so far": each restaurant's "How it adds up": Food sales, − Card fees, − Refunds, − Held for
  disputes, ± Carried from last week, = Week so far. Every line shown is the API's (GET /finance/week-so-far
  breakdown); the lines add up; and food sales, card fees, refunds, dispute holds and the carried balance are the
  database's (orders, their pricing snapshots, refunds, payment_disputes, payout_statements).
* /finance/statements/{id}: the same lines on a weekly statement (GET /finance/statements/{id} breakdown).

Read-only: nothing is made or changed."""
from __future__ import annotations

from decimal import Decimal

from framework import T, api, fn, ok, sql, token

A = "admin"
CC = {"us": "US", "in": "IN"}
FIN = {"us": "finance_us", "in": "finance_in"}
ZONE = {"US": "America/Boise", "IN": "Asia/Kolkata"}
LABEL = {"food_sales": "Food sales", "card_fees": "Card fees", "refunds": "Refunds", "disputes": "Held for disputes", "disputes_lost": "Disputes lost",
         "disputes_released": "Released from disputes",
         "carried_in": "Carried from last week", "commission": "Commission", "commission_tax": "Tax on commission",
         "tds": "Tax deducted at source (TDS)", "offers": "Restaurant's offers", "tax_collected": "Tax the restaurant collects"}
CENT = Decimal("0.01")


def shown_amount(text: str) -> Decimal:
    neg = text.strip().startswith(("−", "-"))
    v = Decimal("".join(ch for ch in text if ch.isdigit() or ch == ".") or "0")
    return -v if neg else v


def check_lines(box, lines: list[dict], total: str) -> list[str]:  # noqa: ANN001
    """Every API line is shown with its label and amount; nothing else is; the lines add up to the total."""
    bad = []
    rows = box.locator('[data-testid^="breakdown-line-"]')
    ok(rows.count() == len(lines), f"{rows.count()} lines shown, the API has {len(lines)}")
    for ln in lines:
        row = box.get_by_test_id(f"breakdown-line-{ln['code']}")
        label = total if ln["code"] == "total" else LABEL[ln["code"]]
        if label not in row.inner_text():
            bad.append(f"{ln['code']}: label {row.inner_text()!r} lacks {label!r}")
        got = shown_amount(box.get_by_test_id(f"breakdown-amount-{ln['code']}").inner_text())
        if got != Decimal(ln["amount"]):
            bad.append(f"{ln['code']}: shown {got} != API {ln['amount']}")
    parts = sum((Decimal(x["amount"]) for x in lines if x["code"] != "total"), Decimal(0))
    if parts != Decimal(lines[-1]["amount"]):
        bad.append(f"the lines add up to {parts}, the total is {lines[-1]['amount']}")
    return bad


def from_db(cc: str, rid: str, start: str, end: str) -> dict[str, Decimal]:
    """The week's food sales, card fees and refunds (restaurant's fault) from its delivered orders, its open dispute
    holds, and the balance it carries in, straight from the database (the payout code isn't asked)."""
    tz = ZONE[cc]
    orders = ("SELECT o.id FROM orders o JOIN order_pricing_snapshots s ON s.order_id = o.id WHERE o.restaurant_id = %s::uuid "
              "AND o.status = 'delivered' AND o.actual_delivery_time >= (%s::timestamp AT TIME ZONE %s) "
              "AND o.actual_delivery_time < (%s::timestamp AT TIME ZONE %s) AND coalesce(s.context->>'review', 'false') <> 'true'")
    args = (rid, start, tz, end, tz)
    food = sql("SELECT coalesce(sum((ln->>'amount')::numeric), 0) FROM order_pricing_snapshots s, jsonb_array_elements(s.lines) ln "
               f"WHERE s.order_id IN ({orders}) AND ln->>'code' IN ('food', 'packaging')", *args)[0][0]
    card = sql(f"SELECT coalesce(sum(card_fee), 0) FROM orders WHERE id IN ({orders})", *args)[0][0]
    refunds = sql("SELECT coalesce(sum((ln->>'food')::numeric), 0) FROM refunds r, jsonb_array_elements(r.lines) ln "
                  f"WHERE r.order_id IN ({orders}) AND r.kind = 'items' AND coalesce(r.fault, 'restaurant') = 'restaurant' "
                  "AND ln ? 'menu_item_id'", *args)[0][0]
    # what the next run does with each chargeback (payments.service.disputes.adjustment, in SQL): an open one not yet
    # held: - held; a closed one not yet settled: the hold back (if it was taken) - the restaurant's loss
    disputes = sql("SELECT coalesce(sum(CASE WHEN outcome IS NULL THEN (CASE WHEN hold_statement_id IS NULL AND held > 0 THEN -held "
                   "ELSE 0 END) WHEN settle_statement_id IS NULL THEN (CASE WHEN hold_statement_id IS NOT NULL THEN held ELSE 0 END) "
                   "- coalesce(restaurant_loss, 0) ELSE 0 END), 0) FROM payment_disputes WHERE restaurant_id = %s::uuid", rid)[0][0]
    carried = sql("SELECT coalesce(sum(st.amount), 0) FROM payout_statements st JOIN payout_runs r ON r.id = st.run_id "
                  "WHERE st.payee_type = 'restaurant' AND st.payee_id = %s::uuid AND st.amount < 0 AND st.carried_to IS NULL "
                  "AND r.period_end <= %s::date", rid, start)[0][0]
    n = sql(f"SELECT count(*) FROM ({orders}) x", *args)[0][0]
    return {"orders": Decimal(n), "food_sales": Decimal(food), "card_fees": -Decimal(card), "refunds": -Decimal(refunds),
            "disputes": Decimal(disputes) / 100, "carried_in": Decimal(carried) / 100}


@fn(A, "/finance", "week-so-far-breakdown", kind="number",
    action="As finance, open Finance; open each restaurant's 'How it adds up' under Week so far",
    expected="Food sales, − Card fees, − Refunds, − Held for disputes, ± Carried from last week, = Week so far (lines "
             "that are nought where we operate, like commission, only when not nought); every amount the API's and the "
             "database's; the lines add up to the amount; to pay is it, or 0 below zero",
    verify="UI: breakdown-{restaurant}; API: GET /finance/week-so-far breakdown; DB: orders + pricing snapshots (food, "
           "card fee), refunds, payment_disputes (holds, losses, releases), payout_statements (carried)")
def _(t: T) -> str:
    cc, who = CC[t.user], FIN[t.user]
    p = t.open(f"/finance?scope={cc}", who=who)
    box = p.get_by_test_id("week-so-far")
    box.wait_for(timeout=20000)
    w = api("GET", f"/finance/week-so-far?country={cc}", token(who))
    ok(w["restaurants"], "no restaurant has a week so far (the run's orders come first)")
    t.shot("before")
    bad, said = [], []
    for r in w["restaurants"]:
        rid, lines = r["restaurant_id"], r["breakdown"]
        row = box.get_by_test_id("week-so-far-row").filter(has=p.get_by_test_id(f"breakdown-{rid}"))
        row.get_by_test_id("week-so-far-details").locator("summary").click()
        bad += [f"{r['name']}: {x}" for x in check_lines(row.get_by_test_id(f"breakdown-{rid}"), lines, "Week so far")]
        by = {x["code"]: Decimal(x["amount"]) for x in lines}
        if Decimal(r["to_pay"]) != max(by["total"], Decimal(0)):
            bad.append(f"{r['name']}: to pay {r['to_pay']} != max(total {by['total']}, 0)")
        db = from_db(cc, rid, w["week"]["start"], w["week"]["end"])
        by["disputes"] = by["disputes"] + by.get("disputes_lost", 0) + by.get("disputes_released", 0)
        for k in ("food_sales", "card_fees", "refunds", "disputes", "carried_in"):
            if by[k].quantize(CENT) != db[k].quantize(CENT):
                bad.append(f"{r['name']}: {k} API {by[k]} != DB {db[k]}")
        if db["orders"] != r["orders"]:
            bad.append(f"{r['name']}: {r['orders']} orders, the DB {db['orders']}")
        said.append(f"{r['name']}: " + " ".join(f"{x['code']} {x['amount']}" for x in lines))
    ok(not bad, "; ".join(bad[:6]))
    t.shot("after")
    return f"{len(w['restaurants'])} restaurants, each line = API = DB and adds up: " + " | ".join(said)


@fn(A, "/finance/statements/[id]", "statement-breakdown", kind="number", action="Open a restaurant's weekly statement",
    expected="'How the payout adds up': the same lines as Week so far (Food sales … Carried from last week = This week's "
             "payout), each the API's; the total is the statement's amount",
    verify="UI: breakdown-statement; API: GET /finance/statements/{id} (breakdown, amount, carried_in)")
def _(t: T) -> str:
    from admin import a_statement

    cc, who = CC[t.user], FIN[t.user]
    sid = a_statement(cc, who)
    ok(sid, "no restaurant statement (prepare-approve makes one)")
    s = api("GET", f"/finance/statements/{sid}", token(who))
    p = t.open(f"/finance/statements/{sid}", who=who)
    box = p.get_by_test_id("breakdown-statement")
    box.wait_for(timeout=20000)
    bad = check_lines(box, s["breakdown"], "This week's payout")
    by = {x["code"]: Decimal(x["amount"]) for x in s["breakdown"]}
    if by["total"] != Decimal(s["amount"]) / 100:
        bad.append(f"total {by['total']} != the statement's amount {s['amount']}")
    if by["carried_in"] != Decimal(s.get("carried_in") or 0) / 100:
        bad.append(f"carried {by['carried_in']} != the statement's {s.get('carried_in')}")
    ok(not bad, "; ".join(bad[:6]))
    box.scroll_into_view_if_needed()
    t.shot("after")
    return f"{s['payee_name']}: " + " ".join(f"{x['code']} {x['amount']}" for x in s["breakdown"]) + " = the statement's amount"
