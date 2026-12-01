"""Payout statements, pure (no database): what each restaurant and rider earned.

Restaurant, per delivered order (from its pricing snapshot):
    food + packaging - commission - card fee (R29) - offers the restaurant funded
    (+ tax the restaurant collects itself)
    - item refunds that were the restaurant's fault (wrong or missing item,
      quality): the item's food value less the commission it paid on it.
      Delivery-fault and goodwill refunds are the platform's; they're listed
      on the statement for information only.

Rider, per delivered order:
    base + per km/mi x distance + waiting pay, + tip
  R29 (fee model v2): the delivery fee is the partner's; where it is more than that guaranteed pay,
  the difference is added ("delivery_fee_extra"), so the partner gets max(delivery fee, guaranteed) + tip
  a later drop-off of a batch (item 2): no base; distance + waiting + the city's
  batch bonus, + tip
  and for the period a top-up to the hourly floor:
    floor x active hours - (base + distance + waiting)   if positive
  Engaged time = from accepting the offer to drop-off (driving to the
  restaurant and waiting there count), overlapping deliveries counted once.
  Tips never count towards the floor.
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from shared.money import format_money

CENT = Decimal("0.01")
ZERO = Decimal(0)


def m(v: Decimal) -> Decimal:
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


def D(v: object) -> Decimal:
    return Decimal(str(v)) if v is not None else ZERO


@dataclass
class OrderForPayout:
    order_id: str
    delivered_at: datetime
    restaurant_id: str
    rider_id: str | None
    lines: list[dict]  # bill lines from the snapshot
    split: dict  # snapshot split (restaurant, rider, detail...)
    distance: Decimal
    rider_rule: dict | None  # rider_pay base_distance_wait params used for this order
    started_at: datetime | None  # when the rider accepted the offer (pickup for older orders)
    wait_minutes: Decimal = ZERO
    refund_lines: list[dict] = field(default_factory=list)  # refunded items (P12), each with "reason" and "fault"
    batch_position: int | None = None  # item 2: 2+ = a later drop-off of a batch
    batch_bonus: Decimal | None = None
    card_fee: Decimal | None = None  # R29: the order's card fee (production: the actual one); None: the snapshot's


def restaurant_statement(orders: list[OrderForPayout], commission_tax_pct: Decimal = ZERO,
                         tds_pct: Decimal = ZERO) -> tuple[Decimal, dict, list[dict]]:
    """R16: ``commission_tax_pct`` (India 18% GST on our commission) and ``tds_pct`` (section 194-O, a
    percent of the kitchen's gross sales: food and packaging) come off the kitchen's payout; the
    platform owes both to the government (Reconciliation's tax owed, by type)."""
    lines: list[dict] = []
    totals = {k: ZERO for k in ("food", "packaging", "commission", "commission_tax", "tds", "card_fee",
                                "restaurant_funded_offers", "restaurant_tax", "refunds")}
    for o in orders:
        amt = lambda code: sum((D(ln["amount"]) for ln in o.lines if ln["code"] == code), ZERO)  # noqa: E731
        food, packaging = amt("food"), amt("packaging")
        detail = o.split.get("detail", {})
        commission = D(detail.get("commission"))
        card_fee = m(D(o.card_fee if o.card_fee is not None else detail.get("card_fee")))
        funded = D(detail.get("restaurant_funded_offers"))
        tax = D(detail.get("tax_collected_by_restaurant"))
        refund = ZERO
        theirs = [r for r in o.refund_lines if r.get("fault", "restaurant") == "restaurant"]
        if theirs and food > 0:
            keep = 1 - commission / food
            refund = m(sum((D(r["food"]) * keep for r in theirs), ZERO))
        refund_notes = [{"item": r.get("name", ""), "quantity": r.get("quantity", 1), "reason": r.get("reason", ""),
                         "fault": r.get("fault", "restaurant"),
                         "charged_to": "restaurant" if r.get("fault", "restaurant") == "restaurant" else "platform"}
                        for r in o.refund_lines]
        commission_tax = m(commission * D(commission_tax_pct) / 100)
        tds = m((food + packaging) * D(tds_pct) / 100)
        net = m(food + packaging - commission - commission_tax - tds - card_fee - funded + tax - refund)
        lines.append({"order_id": o.order_id, "delivered_at": o.delivered_at.isoformat(), "food": str(food),
                      "packaging": str(packaging), "commission": str(m(ZERO - commission)), "commission_tax": str(-commission_tax),
                      "tds": str(-tds), "card_fee": str(-card_fee), "restaurant_funded_offers": str(-funded),
                      "restaurant_tax": str(tax), "refunds": str(-refund), "refund_details": refund_notes,
                      "net": str(net)})
        for k, v in (("food", food), ("packaging", packaging), ("commission", commission), ("commission_tax", commission_tax),
                     ("tds", tds), ("card_fee", card_fee), ("restaurant_funded_offers", funded), ("restaurant_tax", tax), ("refunds", refund)):
            totals[k] += v
    total = m(sum((D(ln["net"]) for ln in lines), ZERO))
    summary = {"orders": len(orders), **{k: str(m(v)) for k, v in totals.items()}, "net": str(total),
               "commission_tax_percent": str(D(commission_tax_pct).normalize()), "tds_percent": str(D(tds_pct).normalize())}
    return total, summary, lines


def active_seconds(intervals: list[tuple[datetime, datetime]]) -> float:
    """Total time covered by the intervals; overlaps (batched orders) count once."""
    total, cur_start, cur_end = 0.0, None, None
    for start, end in sorted((s, e) for s, e in intervals if e > s):
        if cur_end is None or start > cur_end:
            if cur_end is not None:
                total += (cur_end - cur_start).total_seconds()  # type: ignore[operator]
            cur_start, cur_end = start, end
        else:
            cur_end = max(cur_end, end)
    if cur_end is not None:
        total += (cur_end - cur_start).total_seconds()  # type: ignore[operator]
    return total


def rider_statement(orders: list[OrderForPayout], floor_per_hour: Decimal | None) -> tuple[Decimal, dict, list[dict]]:
    lines: list[dict] = []
    earned = {"base": ZERO, "distance": ZERO, "waiting": ZERO, "delivery_fee_extra": ZERO, "delivery_fee": ZERO, "tips": ZERO}
    for o in orders:
        detail = o.split.get("detail", {})
        if detail.get("delivery_fee_to_partner") is not None and "rider_top_up" not in detail:
            # R30: the partner gets the order's delivery fee and the whole tip, nothing else (no base,
            # distance or waiting pay, no batch rate; nothing tops it up out of the platform fee).
            fee, tip = m(D(detail["delivery_fee_to_partner"])), m(D(detail.get("tip")))
            lines.append({"order_id": o.order_id, "delivered_at": o.delivered_at.isoformat(), "base": "0.00",
                          "distance": "0.00", "distance_units": str(o.distance), "waiting": "0.00", "tip": str(tip),
                          "delivery_fee": str(fee), "total": str(fee + tip)})
            earned["delivery_fee"] += fee
            earned["tips"] += tip
            continue
        p = o.rider_rule or {}
        later = bool(o.batch_position and o.batch_position >= 2)  # item 2: no base, the batch bonus instead
        base = m(ZERO) if later else m(D(p.get("base")))
        bonus = m(D(o.batch_bonus)) if later else m(ZERO)
        dist = m(D(p.get("per_unit")) * o.distance)
        wait = m(D(p.get("per_wait_minute")) * max(ZERO, o.wait_minutes - D(p.get("free_wait_minutes", 0))))
        tip = m(D(o.split.get("detail", {}).get("tip")))
        to_partner = o.split.get("detail", {}).get("delivery_fee_to_partner")  # R29: present on v2 orders
        extra = m(max(ZERO, D(to_partner) - (base + bonus + dist + wait))) if to_partner is not None else m(ZERO)
        lines.append({"order_id": o.order_id, "delivered_at": o.delivered_at.isoformat(), "base": str(base),
                      "distance": str(dist), "distance_units": str(o.distance), "waiting": str(wait), "tip": str(tip),
                      **({"batch_bonus": str(bonus), "batch_position": o.batch_position} if later else {}),
                      **({"delivery_fee": str(m(D(to_partner))), "delivery_fee_extra": str(extra)} if to_partner is not None else {}),
                      "total": str(base + bonus + dist + wait + extra + tip)})
        earned["base"] += base + bonus
        earned["distance"] += dist
        earned["waiting"] += wait
        earned["delivery_fee_extra"] += extra
        earned["tips"] += tip
    seconds = active_seconds([(o.started_at, o.delivered_at) for o in orders if o.started_at])
    hours = (Decimal(seconds) / 3600).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    pay = earned["base"] + earned["distance"] + earned["waiting"] + earned["delivery_fee_extra"] + earned["delivery_fee"]
    top_up = m(max(ZERO, (floor_per_hour or ZERO) * hours - pay)) if floor_per_hour else m(ZERO)
    total = m(pay + earned["tips"] + top_up)
    summary = {"deliveries": len(orders), **{k: str(m(v)) for k, v in earned.items()}, "active_hours": str(hours),
               "hourly_floor": str(floor_per_hour) if floor_per_hour else None, "floor_top_up": str(top_up),
               "per_active_hour": str(m(pay / hours)) if hours > 0 else None, "total": str(total)}
    return total, summary, lines


def _minor_str(v: Decimal) -> int:
    """Major units -> minor units (reports use minor units like payments)."""
    return int((m(v) * 100).to_integral_value())


# ── R23: a kitchen's week below zero is carried, never written off ─────────────
#
# A statement's amount is the week's net plus what earlier statements left below zero
# ("Carried from last week", <= 0). Below zero, nothing is paid and the whole balance moves
# to the payee's next statement; at zero nothing is paid and nothing moves; above zero the
# amount is paid (so next week's sales cover the balance first). The kitchen is never charged:
# from COLLECT_AFTER_WEEKS weeks below zero in a row, admin Finance lists it to collect from.
# Amounts here are minor units (ints), as on payout_statements.

COLLECT_AFTER_WEEKS = 4


@dataclass(frozen=True)
class Carry:
    """What a payee's earlier statements left below zero, brought into its next statement."""
    amount: int  # minor units, < 0
    weeks: int  # weeks below zero in a row so far
    since: date  # the Monday of the first of them
    statements: tuple[str, ...] = ()  # the statements it comes from


@dataclass(frozen=True)
class Balance:
    """A statement's amount with what it carries in, and where it leaves the payee."""
    net: int  # the week's own net, minor units
    carried_in: int  # <= 0
    amount: int  # net + carried_in: paid when above zero, carried again when below
    negative_weeks: int  # 0 unless amount < 0
    negative_since: date | None

    @property
    def to_pay(self) -> int:
        return max(self.amount, 0)

    @property
    def carried_forward(self) -> int:
        """What moves to the next statement (<= 0)."""
        return min(self.amount, 0)


def combine(carries: list[Carry]) -> Carry | None:
    """Several open balances (runs prepared out of order) brought in as one."""
    if not carries:
        return None
    return Carry(amount=sum(c.amount for c in carries), weeks=max(c.weeks for c in carries),
                 since=min(c.since for c in carries), statements=tuple(s for c in carries for s in c.statements))


# ── R24: what a statement below zero says ──────────────────────────────────────
#
# This week's own result W (amount - carried_in) and the balance B (amount) are said apart, and the
# amounts shown add up to |B|, the statement's total, never counting the carry twice:
#   W < 0:            "This week came to |W| below zero."
#   C < 0 (and W < 0): "Still |C| below zero from earlier weeks · carried to next week."
#   W >= 0, B < 0:     "Still |B| below zero from earlier weeks · carried to next week." (the week covered part)
#   W < 0, no carry:   the week line, then "Carried to next week."
# The same rule as the Kitchen app and admin (packages/ui/statement.js, belowZeroLines).

def below_zero_lines(amount: int, carried_in: int | None) -> list[tuple[str, int | None]]:
    """(kind, minor units below zero) for a statement's amount and carried_in: kind is "week",
    "earlier" or "carried" (no amount). Empty unless the amount is below zero."""
    if amount >= 0:
        return []
    c = min(carried_in or 0, 0)
    w = amount - c
    if w < 0:
        return [("week", -w), ("earlier", -c)] if c < 0 else [("week", -w), ("carried", None)]
    return [("earlier", -amount)]


BELOW_ZERO_TEXT = {"week": "This week came to {amount} below zero.",
                   "earlier": "Still {amount} below zero from earlier weeks · carried to next week.",
                   "carried": "Carried to next week."}
NEVER_FROM_BANK = "A week below zero pays nothing and carries to next week's statement; we never take it from your bank."


def below_zero_text(amount: int, carried_in: int | None, currency: str) -> list[str]:
    """The lines in English (the statement PDF), money formatted as everywhere else."""
    return [BELOW_ZERO_TEXT[kind].format(amount=format_money(Decimal(v) / 100, currency) if v is not None else "")
            for kind, v in below_zero_lines(amount, carried_in)]


def balance(net: int, carry: Carry | None, period_start: date) -> Balance:
    carried_in = carry.amount if carry else 0
    amount = net + carried_in
    if amount < 0:
        return Balance(net, carried_in, amount, (carry.weeks if carry else 0) + 1, carry.since if carry else period_start)
    return Balance(net, carried_in, amount, 0, None)


def settle(amount: int) -> str | None:
    """A statement with nothing to send: "carried" below zero (the balance moves to the next
    statement, never written off), "paid" at exactly zero. None: there is money to transfer."""
    if amount < 0:
        return "carried"
    if amount == 0:
        return "paid"
    return None


def to_collect(negative_weeks: int) -> bool:
    return negative_weeks >= COLLECT_AFTER_WEEKS


def major(minor: int) -> str:
    """Minor units -> "-12.34" (statement summaries and run totals are major-unit strings)."""
    return str(m(Decimal(minor) / 100))


# ── R27: what a statement's week says, the same in admin Finance and both apps ─
#
# One status, derived here only (GET /finance/statements/me and admin Finance's run both send it as
# ``shown_status`` with ``paid_on``). "On its way" only once a transfer exists and hasn't landed;
# a week still in a run waiting for approval says so, and a payee with no ready payout account is
# told that first (nothing can be paid until it is, and on QA a run isn't approved without it).
SHOWN_STATUSES = ("paid", "nothing_due", "carried", "on_its_way", "no_account", "onboarding", "waiting_approval",
                  "not_paid", "failed", "reversed")


def shown_status(status: str, run_status: str, amount: int, transfer_id: str | None,
                 setup_state: str | None) -> str:
    """The week's status as the payee and admin Finance read it.

    ``status``: the statement's (pending, paid, failed, no_account, onboarding, reversed, carried);
    ``run_status``: its run's (draft, approved, partially_paid, paid); ``setup_state``: the payee's
    payout set-up (service/connect.state: not_started, in_progress, action_needed, ready)."""
    if status == "paid":
        return "paid" if transfer_id else "nothing_due"  # a week of exactly zero is settled with no transfer
    if status in ("carried", "failed", "reversed"):
        return status
    if transfer_id:  # a transfer was made and hasn't been confirmed paid yet
        return "on_its_way"
    owed = amount > 0
    if status == "no_account" or (owed and setup_state in (None, "not_started")):
        return "no_account"
    if status == "onboarding" or (owed and setup_state != "ready"):
        return "onboarding"
    if run_status == "draft":
        return "waiting_approval"
    return "not_paid"


def paid_on(shown: str, transferred_at: datetime | None, tz: object | None = None) -> str | None:
    """The day the transfer was made (``tz``: the country's zone), for "Paid on <date>"."""
    if shown != "paid" or transferred_at is None:
        return None
    at = transferred_at.astimezone(tz) if tz is not None else transferred_at  # type: ignore[arg-type]
    return at.date().isoformat()


# R50: a restaurant's payout, line by line, the same on the tablet, admin Finance, "Week so far" and the weekly
# statement: Food sales − Card fees − Refunds − Held for disputes ± Carried from last week = the amount. The
# lines that are usually nought where we operate (commission, the tax on it, TDS, the restaurant's own offers,
# sales tax it collects) show only when they aren't. The lines always add up to the amount (tested).
BREAKDOWN_ALWAYS = ("food_sales", "card_fees", "refunds", "disputes", "carried_in")
DISPUTE_PART = {"dispute_hold": "disputes", "dispute_loss": "disputes_lost", "dispute_released": "disputes_released",
                "dispute_settled": "disputes_lost"}


def dispute_parts(dispute_lines: list[dict]) -> dict[str, int]:
    """Minor units per line: "disputes" (holds of open chargebacks, <= 0), "disputes_lost" (lost ones charged to the
    restaurant, <= 0), "disputes_released" (a hold given back when a chargeback closes, > 0)."""
    parts = {"disputes": 0, "disputes_lost": 0, "disputes_released": 0}
    for d in dispute_lines:
        parts[DISPUTE_PART.get(d.get("kind", ""), "disputes")] += int(d.get("amount") or 0)
    return parts


def breakdown(summary: dict, disputes: dict[str, int] | None = None, carried_in_minor: int = 0) -> list[dict]:
    """``summary``: restaurant_statement's (major-unit strings); ``disputes``: dispute_parts (minor units);
    ``carried_in_minor``: <= 0. Each line: {"code", "amount"} (major-unit string, signed as it counts toward the
    amount); the last line is "total"."""
    g = lambda k: D(summary.get(k))  # noqa: E731
    dp = disputes or {}
    rows = [("food_sales", g("food") + g("packaging")), ("commission", -g("commission")),
            ("commission_tax", -g("commission_tax")), ("tds", -g("tds")), ("card_fees", -g("card_fee")),
            ("offers", -g("restaurant_funded_offers")), ("tax_collected", g("restaurant_tax")), ("refunds", -g("refunds")),
            ("disputes", Decimal(dp.get("disputes", 0)) / 100), ("disputes_lost", Decimal(dp.get("disputes_lost", 0)) / 100),
            ("disputes_released", Decimal(dp.get("disputes_released", 0)) / 100),
            ("carried_in", Decimal(carried_in_minor) / 100)]
    lines = [{"code": c, "amount": str(m(v) + 0)} for c, v in rows if c in BREAKDOWN_ALWAYS or v != 0]
    lines.append({"code": "total", "amount": str(m(sum((v for _, v in rows), ZERO)) + 0)})
    return lines
