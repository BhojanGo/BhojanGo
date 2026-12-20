"""R57: check every statement of a payout run to the cent/paisa, from the run's statements.json (rehearsal.py payout).

    python tools/rehearsal/check_statements.py <statements.json> [<state.json>]

Each restaurant line must add up (food + packaging - commission - commission tax - TDS - card fee - offers + tax
collected - refunds = net), the lines must add up to the summary, the summary and the breakdown to the amount paid,
and commission tax / TDS must be the stated percent of their base. Each partner line is its delivery fee + tip (plus
base, distance, waiting, batch bonus and extra on older pay rules), and the lines add up to the total paid. With the
rehearsal's state.json the rehearsal restaurant and partner are named, so their statements can be read against the
bills. Exit 1 on any mismatch.
"""
from __future__ import annotations

import json
import sys
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal(0)
D = lambda v: Decimal(str(v)) if v not in (None, "") else ZERO  # noqa: E731
m = lambda v: v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)  # noqa: E731
R_FIELDS = ("food", "packaging", "commission", "commission_tax", "tds", "card_fee", "restaurant_funded_offers",
            "restaurant_tax", "refunds")
SIGN = {"food": 1, "packaging": 1, "restaurant_tax": 1}  # the rest are stored negative on lines, positive in the summary


def check_restaurant(s: dict, bad: list[str]) -> str:
    sm, lines, who = s["summary"] or {}, s.get("lines") or [], s["payee_name"]
    sums = {k: ZERO for k in R_FIELDS}
    for ln in lines:
        parts = {k: D(ln.get(k)) for k in R_FIELDS}
        if m(sum(parts.values(), ZERO)) != D(ln["net"]):
            bad.append(f"{who} order {ln['order_id']}: lines {parts} add to {sum(parts.values())}, net says {ln['net']}")
        food = parts["food"] + parts["packaging"]
        if m(-parts["commission"] * D(sm.get("commission_tax_percent")) / 100) != -parts["commission_tax"]:
            bad.append(f"{who} order {ln['order_id']}: commission tax {parts['commission_tax']} is not "
                       f"{sm.get('commission_tax_percent')}% of {parts['commission']}")
        if m(food * D(sm.get("tds_percent")) / 100) != -parts["tds"]:
            bad.append(f"{who} order {ln['order_id']}: TDS {parts['tds']} is not {sm.get('tds_percent')}% of {food}")
        for k in R_FIELDS:
            sums[k] += parts[k] * SIGN.get(k, -1)
    for k in R_FIELDS:
        if m(sums[k]) != D(sm.get(k)):
            bad.append(f"{who}: {k} lines add to {m(sums[k])}, summary says {sm.get(k)}")
    net = m(sum((D(ln["net"]) for ln in lines), ZERO))
    if net != D(sm.get("net")):
        bad.append(f"{who}: lines' net {net}, summary net {sm.get('net')}")
    total = next((D(b["amount"]) for b in s.get("breakdown") or [] if b["code"] == "total"), None)
    paid = Decimal(s["amount"]) / 100
    if total is None or total != paid:
        bad.append(f"{who}: breakdown total {total}, amount paid {paid}")
    other = paid - net  # disputes and last week's carry, both in the breakdown
    if other != m(sum((D(b["amount"]) for b in s.get("breakdown") or []
                       if b["code"] in ("disputes", "disputes_lost", "disputes_released", "carried_in")), ZERO)):
        bad.append(f"{who}: paid {paid} - net {net} = {other} is not the disputes + carried lines")
    return (f"{who}: {len(lines)} orders, food {sm.get('food')}, commission {sm.get('commission')}, card fee "
            f"{sm.get('card_fee')}, refunds {sm.get('refunds')}, net {sm.get('net')}, paid {paid} {s['currency']}")


def check_rider(s: dict, bad: list[str]) -> str:
    sm, lines, who = s["summary"] or {}, s.get("lines") or [], s["payee_name"]
    parts = ("base", "batch_bonus", "distance", "waiting", "delivery_fee_extra", "tip")
    fee_tip = tips = ZERO
    for ln in lines:
        if "delivery_fee_extra" not in ln and D(ln.get("delivery_fee")):  # R30: the delivery fee + the whole tip
            want = D(ln.get("delivery_fee")) + D(ln.get("tip"))
        else:
            want = sum((D(ln.get(k)) for k in parts), ZERO)
        if want != D(ln["total"]):
            bad.append(f"{who} order {ln['order_id']}: parts add to {want}, total says {ln['total']}")
        fee_tip += D(ln["total"])
        tips += D(ln.get("tip"))
    if m(tips) != D(sm.get("tips")):
        bad.append(f"{who}: tips lines {tips}, summary {sm.get('tips')}")
    if m(fee_tip + D(sm.get("floor_top_up"))) != D(sm.get("total")):
        bad.append(f"{who}: lines {fee_tip} + top-up {sm.get('floor_top_up')} is not the total {sm.get('total')}")
    paid = Decimal(s["amount"]) / 100
    if paid != D(sm.get("total")) + Decimal(s.get("carried_in") or 0) / 100:
        bad.append(f"{who}: paid {paid}, summary total {sm.get('total')}, carried {s.get('carried_in')}")
    return f"{who}: {len(lines)} deliveries, tips {sm.get('tips')}, top-up {sm.get('floor_top_up')}, paid {paid} {s['currency']}"


def main() -> int:
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    state = json.load(open(sys.argv[2], encoding="utf-8")) if len(sys.argv) > 2 else {}
    mine = {str(state.get("rest_id", "")), str(state.get("partner_user", ""))} - {""}
    run, bad = data["run"], []
    print(f"run {run.get('id')} {run.get('country')} {run.get('period_start')}..{run.get('period_end')} status {run.get('status')}")
    for s in data["statements"]:
        line = (check_restaurant if s["payee_type"] == "restaurant" else check_rider)(s, bad)
        tag = " <- rehearsal" if s["payee_id"] in mine else ""
        print(f"  {s['payee_type']:10} {line} [{s['status']}]{tag}")
    paid = sum(Decimal(s["amount"]) for s in data["statements"]) / 100
    print(f"{len(data['statements'])} statements, {paid} paid in all; {len(bad)} mismatches")
    for b in bad:
        print("  MISMATCH", b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
