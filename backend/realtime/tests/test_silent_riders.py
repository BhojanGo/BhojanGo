"""R49 (the R48 rehearsal's S25): a delivery partner whose app sends no location for longer than their city's
limit (rider_offline_after_minutes, default 5) goes offline by itself: no more offers, an open offer goes to
the next partner, and the worker gets rider.set_offline to push "You've been set offline". A partner on a
delivery is never dropped. US (Boise, the default 5) and India (Hyderabad, set to 3)."""
import json
import time

import pytest

from app.services import dispatch
from tests.test_dispatch import ORDER, RIDER_MID, RIDER_NEAR, core, r  # noqa: F401

BOISE = (43.6150, -116.2023)
HYDERABAD = (17.4520, 78.3940)


@pytest.fixture
def events(monkeypatch):  # type: ignore[no-untyped-def]
    sent: list[tuple[str, dict]] = []

    async def publish_event(event_type: str, payload: dict) -> bool:
        sent.append((event_type, payload))
        return True

    from shared import notify

    monkeypatch.setattr(notify, "publish_event", publish_event)
    return sent


@pytest.fixture
def cities(core, monkeypatch):  # type: ignore[no-untyped-def]  # noqa: F811
    async def listed() -> list[dict]:
        return [{"code": "US-ID-BOI", "lat": 43.615, "lng": -116.2023},  # no setting: the default 5 minutes
                {"code": "IN-TG-HYD", "lat": 17.4486, "lng": 78.3908, "rider_offline_after_minutes": 3}]

    core.cities = listed
    monkeypatch.setattr(dispatch, "_silent_cities", (0.0, []))
    return core


async def silent_since(r, rider: str, at: tuple[float, float], seconds: float) -> None:  # type: ignore[no-untyped-def]
    """The rider's last fix was this long ago (its 60 s location key long gone)."""
    await r.set(dispatch.fix_at_key(rider), json.dumps({"at": time.time() - seconds, "lat": at[0], "lng": at[1]}))
    await r.delete(dispatch.loc_key(rider))


@pytest.mark.parametrize("market,at,limit", [("us", BOISE, 5), ("in", HYDERABAD, 3)])
async def test_a_silent_partner_goes_offline_after_the_city_s_limit(r, cities, events, market, at, limit) -> None:  # type: ignore[no-untyped-def]
    await dispatch.go_online(RIDER_NEAR, *at)
    await dispatch.go_online(RIDER_MID, *at)
    await silent_since(r, RIDER_NEAR, at, limit * 60 - 20)  # just under the limit
    await silent_since(r, RIDER_MID, at, limit * 60 + 20)  # just over it
    assert await dispatch.offline_silent() == 1
    assert (await dispatch.rider_state(RIDER_NEAR))["status"] == "available", f"{market}: under {limit} min stays online"
    assert (await dispatch.rider_state(RIDER_MID))["status"] == "offline", f"{market}: over {limit} min goes offline"
    assert not await r.sismember(dispatch.ONLINE, RIDER_MID) and await r.geopos(dispatch.GEO, RIDER_MID) == [None]
    assert events == [(dispatch.SET_OFFLINE_EVENT, {"rider_id": RIDER_MID, "minutes": limit})]


async def test_a_partner_who_keeps_sending_stays_online_and_gets_offers(r, cities, events) -> None:  # type: ignore[no-untyped-def]
    await dispatch.go_online(RIDER_NEAR, *HYDERABAD)
    await dispatch.update_location(RIDER_NEAR, *HYDERABAD)
    assert await dispatch.offline_silent() == 0 and events == []
    await dispatch.start_dispatch(ORDER)
    assert (await dispatch.rider_state(RIDER_NEAR))["status"] == "offered"


async def test_a_silent_partner_s_open_offer_goes_to_the_next_and_no_more_come(r, cities, events) -> None:  # type: ignore[no-untyped-def]
    await dispatch.go_online(RIDER_NEAR, *HYDERABAD)
    await dispatch.go_online(RIDER_MID, 17.4610, 78.3960)
    await dispatch.start_dispatch(ORDER)
    assert (await dispatch.rider_state(RIDER_NEAR))["status"] == "offered"
    await silent_since(r, RIDER_NEAR, HYDERABAD, 600)
    await dispatch.update_location(RIDER_MID, 17.4610, 78.3960)
    assert await dispatch.offline_silent() == 1
    assert (await dispatch.rider_state(RIDER_NEAR))["status"] == "offline"
    assert (await dispatch.rider_state(RIDER_MID))["status"] == "offered", "the offer moved on"


async def test_a_partner_on_a_delivery_is_never_dropped(r, cities, events) -> None:  # type: ignore[no-untyped-def]
    await dispatch.go_online(RIDER_NEAR, *HYDERABAD)
    await dispatch.start_dispatch(ORDER)
    await dispatch.accept(RIDER_NEAR, ORDER)
    await silent_since(r, RIDER_NEAR, HYDERABAD, 3600)
    assert await dispatch.offline_silent() == 0 and events == []
    assert (await dispatch.rider_state(RIDER_NEAR))["status"] == "busy"


async def test_without_the_city_list_the_default_holds(r, core, events, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    async def down() -> list[dict]:
        raise dispatch.CoreApiError(503, "down")

    core.cities = down
    monkeypatch.setattr(dispatch, "_silent_cities", (0.0, []))
    await dispatch.go_online(RIDER_NEAR, *HYDERABAD)
    await silent_since(r, RIDER_NEAR, HYDERABAD, 4 * 60)
    assert await dispatch.offline_silent() == 0, "4 min < the default 5 when the city list can't be read"
    await silent_since(r, RIDER_NEAR, HYDERABAD, 5 * 60 + 5)
    assert await dispatch.offline_silent() == 1
