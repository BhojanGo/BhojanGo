"""R50: a restaurant's payout line by line (statements.breakdown): the same lines on "Week so far" and on the
weekly statement, always adding up to the amount."""
from decimal import Decimal

from core_api.modules.finance.service.statements import breakdown, dispute_parts


def _sum(lines: list[dict]) -> Decimal:
    return sum((Decimal(x["amount"]) for x in lines if x["code"] != "total"), Decimal(0))


def test_us_week_with_a_dispute_hold_explains_the_gap() -> None:
    # the R49 tablet: $82.91 earned, $53.91 shown; the $29.00 is a chargeback hold
    summary = {"food": "84.00", "packaging": "1.50", "commission": "0", "card_fee": "2.59", "refunds": "0.00", "restaurant_tax": "0"}
    lines = breakdown(summary, {"disputes": -2900}, 0)
    assert [x["code"] for x in lines] == ["food_sales", "card_fees", "refunds", "disputes", "carried_in", "total"]
    by = {x["code"]: x["amount"] for x in lines}
    assert by == {"food_sales": "85.50", "card_fees": "-2.59", "refunds": "0.00", "disputes": "-29.00",
                  "carried_in": "0.00", "total": "53.91"}
    assert _sum(lines) == Decimal(by["total"])


def test_india_lines_show_only_when_not_nought_and_carry_in() -> None:
    summary = {"food": "500.00", "packaging": "20.00", "commission": "0", "commission_tax": "0", "tds": "0.52",
               "card_fee": "10.40", "restaurant_funded_offers": "50.00", "restaurant_tax": "26.00", "refunds": "100.00"}
    lines = breakdown(summary, {"disputes_released": 1500}, -12345)
    codes = [x["code"] for x in lines]
    assert codes == ["food_sales", "tds", "card_fees", "offers", "tax_collected", "refunds", "disputes", "disputes_released",
                     "carried_in", "total"]
    assert _sum(lines) == Decimal(lines[-1]["amount"]) == Decimal("520") - Decimal("0.52") - Decimal("10.40") - 50 + 26 - 100 + 15 - Decimal("123.45")


def test_empty_week() -> None:
    lines = breakdown({})
    assert all(x["amount"] == "0.00" for x in lines) and lines[-1]["code"] == "total"


def test_dispute_parts_keep_holds_losses_and_releases_apart() -> None:
    parts = dispute_parts([{"kind": "dispute_hold", "amount": -2900}, {"kind": "dispute_loss", "amount": -1500},
                           {"kind": "dispute_released", "amount": 700}, {"kind": "dispute_settled", "amount": 0}])
    assert parts == {"disputes": -2900, "disputes_lost": -1500, "disputes_released": 700}
    lines = {x["code"]: x["amount"] for x in breakdown({"food": "100"}, parts)}
    assert (lines["disputes"], lines["disputes_lost"], lines["disputes_released"], lines["total"]) == ("-29.00", "-15.00", "7.00", "63.00")
