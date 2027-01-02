"""The admin overview's numbers agree with each other (P21 review; R87): today's orders split into completed,
cancelled, refunded and in progress; GMV counts completed orders; "on time" is of delivered orders only and says
how many; the median delivery time comes only from completed orders, once there are at least five."""
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from core_api.modules.orders.api.v1.ops import _totals

NOW = datetime(2026, 11, 12, 14, 0, tzinfo=UTC)
START = NOW - timedelta(hours=10)


def order(status: str, minutes: float | None = None, late_by: float = 0, eta_from_now: float | None = None) -> SimpleNamespace:
    placed = NOW - timedelta(hours=2)
    eta = placed + timedelta(minutes=35)
    delivered = placed + timedelta(minutes=minutes) if minutes is not None else None
    if eta_from_now is not None:
        eta = NOW + timedelta(minutes=eta_from_now)
    return SimpleNamespace(id=uuid.uuid4(), status=status, created_at=placed, placed_at=placed, total="500.00",
                           actual_delivery_time=delivered, estimated_delivery_time=eta, driver_id=uuid.uuid4(),
                           actual_ready_at=None, updated_at=placed)


def test_median_needs_five_completed_orders() -> None:
    four = [order("delivered", m) for m in (20, 30, 40, 50)] + [order("preparing", eta_from_now=20)]
    assert _totals(four, {}, START, NOW).median_delivery_min is None
    five = four + [order("delivered", 25)]
    assert _totals(five, {}, START, NOW).median_delivery_min == 30.0  # cancelled or live orders never count


def test_on_time_is_of_delivered_orders_only_and_says_how_many() -> None:
    orders = [order("delivered", 30), order("delivered", 30), order("delivered", 50)]  # given 35 min: two on time, one late
    t = _totals(orders, {}, START, NOW)
    assert (t.on_time_pct, t.on_time_of) == (66.7, 3)
    # R87: an order still on its way, already late, shows in "late", not in on time (only delivered orders count)
    orders.append(order("picked_up", eta_from_now=-20))
    t = _totals(orders, {}, START, NOW)
    assert (t.on_time_pct, t.on_time_of, t.late) == (66.7, 3, 1)
    # a pickup order is collected, not delivered: never in on time
    collected = order("delivered", 60)
    collected.fulfillment = "pickup"
    assert _totals([*orders, collected], {}, START, NOW).on_time_of == 3


def test_orders_today_split_and_gmv_counts_completed_orders() -> None:
    done, refunded = order("delivered", 30), order("delivered", 30)
    orders = [done, refunded, order("cancelled"), order("preparing", eta_from_now=10)]
    t = _totals(orders, {refunded.id: True}, START, NOW)
    assert (t.today, t.completed_today, t.cancelled_today, t.refunded_today, t.in_progress_today) == (4, 2, 1, 1, 1)
    assert str(t.gmv_today) == "1000.00"  # the two completed orders; not the cancelled one nor the one cooking
    assert (t.completed_pct, t.refund_pct) == (66.7, 50.0)
