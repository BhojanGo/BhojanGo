"""R49 (the R48 rehearsal's S7): the tablet's "customers couldn't order from … to …" counts only time when they
could have ordered: after the restaurant went live, inside its opening hours and the city's delivery hours."""
import uuid
from datetime import UTC, datetime, time
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from core_api.modules.catalog.service import hours as H
from core_api.modules.catalog.service import menu

BOISE = ZoneInfo("America/Boise")
WEEK = [H.Range(d, time(11, 0), time(22, 0)) for d in range(7)]  # 11:00-22:00 every day


@pytest.fixture
def market(monkeypatch):  # type: ignore[no-untyped-def]
    async def restaurant_market(db, r):  # type: ignore[no-untyped-def]
        return "US-ID-BOI", BOISE, {"open": "08:00", "close": "23:00"}, False

    async def _hours(db, rid):  # type: ignore[no-untyped-def]
        return WEEK, {}

    monkeypatch.setattr(menu, "restaurant_market", restaurant_market)
    monkeypatch.setattr(menu, "_hours", _hours)


def at(h: int, m: int = 0) -> datetime:
    return datetime(2026, 12, 2, h, m, tzinfo=BOISE).astimezone(UTC)


def kitchen(live_since: datetime | None = None, status: str = "active") -> SimpleNamespace:
    return SimpleNamespace(id=uuid.uuid4(), status=status, is_active=True, live_since=live_since)


async def test_a_gap_before_go_live_is_not_shown(market) -> None:  # type: ignore[no-untyped-def]
    # R48 Boise: "couldn't order from 10:42 to 10:59" before it was approved (11:05)
    assert await menu.orderable_span(None, kitchen(live_since=at(11, 5)), at(10, 42), at(10, 59)) is None  # type: ignore[arg-type]


async def test_a_gap_while_closed_is_not_shown_and_a_partly_open_one_is_clipped(market) -> None:  # type: ignore[no-untyped-def]
    k = kitchen()
    assert await menu.orderable_span(None, k, at(7, 0), at(10, 30)) is None, "before opening"  # type: ignore[arg-type]
    span = await menu.orderable_span(None, k, at(10, 30), at(11, 20))  # type: ignore[arg-type]
    assert span == (at(11, 0), at(11, 20)), "from the opening on"
    span = await menu.orderable_span(None, k, at(21, 50), at(23, 30))  # type: ignore[arg-type]
    assert span == (at(21, 50), at(22, 0)), "until the closing"


async def test_after_go_live_inside_hours_the_whole_gap_shows(market) -> None:  # type: ignore[no-untyped-def]
    k = kitchen(live_since=at(9, 0))
    assert await menu.orderable_span(None, k, at(12, 0), at(12, 17)) == (at(12, 0), at(12, 17))  # type: ignore[arg-type]
    assert await menu.orderable_span(None, kitchen(status="pending_approval"), at(12, 0), at(12, 17)) is None  # type: ignore[arg-type]
