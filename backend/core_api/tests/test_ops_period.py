"""R86: past orders and reports default to today on the visible cities' own clock, not the UTC date."""
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import patch

from core_api.modules.orders.api.v1 import ops


def _city(tz: str) -> tuple[SimpleNamespace, SimpleNamespace, SimpleNamespace]:
    return SimpleNamespace(timezone=tz), SimpleNamespace(timezone=None), SimpleNamespace(timezone="UTC")


class _Clock(datetime):
    @classmethod
    def now(cls, tz=None):  # type: ignore[no-untyped-def, override]
        return datetime(2027, 1, 1, 20, 0, tzinfo=UTC)  # 01:30 on 2 Jan in India, noon on 1 Jan in Boise


def test_after_a_citys_midnight_its_today_is_included() -> None:
    with patch.object(ops, "datetime", _Clock):
        assert ops._period(None, None, [_city("Asia/Kolkata")]) == (date(2026, 12, 27), date(2027, 1, 2))
        assert ops._period(None, None, [_city("America/Boise")]) == (date(2026, 12, 26), date(2027, 1, 1))
        # both countries in scope: the day furthest ahead, so no city's today is cut off
        assert ops._period(None, None, [_city("America/Boise"), _city("Asia/Kolkata")])[1] == date(2027, 1, 2)
        # no cities (or none visible): the UTC date as before
        assert ops._period(None, None, [])[1] == date(2027, 1, 1)


def test_chosen_days_are_kept() -> None:
    assert ops._period(date(2026, 12, 1), date(2026, 12, 3), [_city("Asia/Kolkata")]) == (date(2026, 12, 1), date(2026, 12, 3))
