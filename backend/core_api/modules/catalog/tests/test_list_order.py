"""R87: the restaurant list's order: open, busy, pickup only, opening soon, closed, paused; a kitchen too far that
takes no pickup last. Nearest first within each group."""
from types import SimpleNamespace

from core_api.modules.catalog.api.v1.discover import list_order


def card(name: str, *, open_now: bool = True, deliverable: bool = True, pickup_only: bool = False, distance: float | None = 1.0,
         busy: bool = False, opening_soon: bool = False, paused: bool = False):
    return SimpleNamespace(name=name, open_now=open_now, deliverable=deliverable, pickup_only=pickup_only, distance=distance,
                           busy=busy, opening_soon=opening_soon, paused=paused)


def test_groups_then_distance() -> None:
    cards = [
        card("paused near", open_now=False, paused=True, distance=0.1),
        card("closed near", open_now=False, distance=0.2),
        card("too far, no pickup", deliverable=False, distance=9),
        card("coming soon", open_now=False, opening_soon=True, distance=3),
        card("busy near", busy=True, distance=0.3),
        card("pickup only", deliverable=False, pickup_only=True, distance=8),
        card("open far", distance=5),
        card("open near", distance=0.5),
        card("closed and too far, pickup", open_now=False, deliverable=False, pickup_only=True, distance=7),
    ]
    assert [c.name for c in sorted(cards, key=list_order)] == [
        "open near", "open far", "busy near", "pickup only", "coming soon", "closed near", "closed and too far, pickup",
        "paused near", "too far, no pickup"]


def test_busy_pickup_only_stays_with_pickup() -> None:
    cards = [card("busy pickup", deliverable=False, pickup_only=True, busy=True, distance=2), card("busy", busy=True, distance=4)]
    assert [c.name for c in sorted(cards, key=list_order)] == ["busy", "busy pickup"]


def test_city_page_without_an_address_is_open_first() -> None:
    cards = [card("b closed", open_now=False, distance=None), card("a open", distance=None), card("c open", distance=None)]
    assert [c.name for c in sorted(cards, key=list_order)] == ["a open", "c open", "b closed"]
