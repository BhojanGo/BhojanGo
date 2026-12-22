"""R59: realtime's ETA waits at the restaurant for the prep time, also before the kitchen has accepted."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from core_api.modules.orders.api.v1.internal import minutes_until_ready

NOW = datetime(2026, 12, 21, 18, 0, tzinfo=UTC)


def order(status: str, accepted_ago_min: int | None = None, prep: int | None = 20):
    at = NOW - timedelta(minutes=accepted_ago_min) if accepted_ago_min is not None else None
    return SimpleNamespace(status=status, restaurant_accepted_at=at, estimated_prep_minutes=prep)


def test_not_accepted_yet_is_the_whole_prep_time():
    assert minutes_until_ready(order("placed"), NOW) == 20


def test_accepted_counts_down():
    assert minutes_until_ready(order("accepted", 5), NOW) == 15
    assert minutes_until_ready(order("preparing", 30), NOW) == 0


def test_ready_and_later_is_zero():
    for s in ("ready", "picked_up", "delivered"):
        assert minutes_until_ready(order(s, 1), NOW) == 0


def test_unknown_prep_is_none():
    assert minutes_until_ready(order("placed", prep=None), NOW) is None
