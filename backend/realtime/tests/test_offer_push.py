"""R59: every offer also goes to the worker as rider.offer, which pushes it, so a delivery partner whose app is in
the background or closed still hears it. A failing push never stops the offer."""
from app.services import dispatch
from tests.test_dispatch import ORDER, RIDER_MID, RIDER_NEAR, core, r, three_riders  # noqa: F401

REAL_PUSH = dispatch._push_offer  # the r fixture stubs it for the other dispatch tests


async def test_an_offer_is_also_pushed(r, core, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    sent: list[tuple[str, dict]] = []

    async def publish_event(event_type: str, payload: dict) -> bool:
        sent.append((event_type, payload))
        return True

    from shared import notify

    monkeypatch.setattr(notify, "publish_event", publish_event)
    monkeypatch.setattr(dispatch, "_push_offer", REAL_PUSH)
    await three_riders()
    assert await dispatch.start_dispatch(ORDER) == RIDER_NEAR
    assert ("rider.offer", {"rider_id": RIDER_NEAR, "order_id": ORDER, "restaurant": "Spice Route", "expires_in": 30}) in sent
    sent.clear()
    assert await dispatch.decline(RIDER_NEAR, ORDER, "passed") == RIDER_MID
    assert [p["rider_id"] for e, p in sent if e == "rider.offer"] == [RIDER_MID]


async def test_a_failing_push_never_stops_the_offer(r, core, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    async def broken(event_type: str, payload: dict) -> bool:
        raise ConnectionError("worker queue down")

    from shared import notify

    monkeypatch.setattr(notify, "publish_event", broken)
    monkeypatch.setattr(dispatch, "_push_offer", REAL_PUSH)
    await three_riders()
    assert await dispatch.start_dispatch(ORDER) == RIDER_NEAR
    assert (await dispatch.current_offer(RIDER_NEAR))["order_id"] == ORDER
