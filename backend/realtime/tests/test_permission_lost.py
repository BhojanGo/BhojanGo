"""R59: a delivery partner whose phone lost location permission goes offline on the server at once (the rider app
calls /riders/me/offline when it starts, or comes to the front, without permission): they are no longer shown online
and no offer goes to them, even when a stray late fix arrives afterwards. Without the call, the server alone still
never offers to a rider whose position is stale (test_dispatch)."""
from app.api.v1 import riders
from app.services import dispatch
from shared.auth import CurrentUser
from tests.test_dispatch import ORDER, RIDER_MID, RIDER_NEAR, core, r, three_riders  # noqa: F401


async def test_offline_call_removes_the_partner_and_no_offer_goes_to_them(r, core) -> None:  # type: ignore[no-untyped-def]
    await three_riders()
    # RIDER_NEAR (the nearest) restarts the app without location permission: the app says offline
    state = await riders.offline(CurrentUser(RIDER_NEAR, "driver", "IN"))
    assert state["status"] == "offline"
    assert not await r.sismember(dispatch.ONLINE, RIDER_NEAR)
    assert await r.geopos(dispatch.GEO, RIDER_NEAR) == [None]
    me = await riders.me(CurrentUser(RIDER_NEAR, "driver", "IN"))
    assert me["state"]["status"] == "offline" and me["offer"] is None
    # a late fix from the old background task does not bring them back
    await dispatch.update_location(RIDER_NEAR, 17.4520, 78.3940)
    assert not await r.sismember(dispatch.ONLINE, RIDER_NEAR) and await r.geopos(dispatch.GEO, RIDER_NEAR) == [None]
    # the order goes to the next partner, never to the one without permission
    assert await dispatch.start_dispatch(ORDER) == RIDER_MID
    assert await dispatch.current_offer(RIDER_NEAR) is None


async def test_an_offer_open_when_permission_is_lost_goes_to_the_next_partner(r, core) -> None:  # type: ignore[no-untyped-def]
    await three_riders()
    assert await dispatch.start_dispatch(ORDER) == RIDER_NEAR
    await riders.offline(CurrentUser(RIDER_NEAR, "driver", "IN"))
    assert (await dispatch.rider_state(RIDER_MID))["status"] == "offered"
    assert (await dispatch.rider_state(RIDER_NEAR))["status"] == "offline"


async def test_the_location_answer_carries_an_open_offer_for_the_phone_s_notification(r, core) -> None:  # type: ignore[no-untyped-def]
    """R59: with the app in the background or closed, the phone's location service raises the offer notification itself."""
    from app.api.v1 import delivery
    from app.schemas.delivery import DriverLocationUpdateRequest

    await three_riders()
    fix = DriverLocationUpdateRequest(lat=17.4520, lng=78.3940)
    before = await delivery.update_driver_location(fix, CurrentUser(RIDER_NEAR, "driver", "IN"))
    assert before.offer_order_id is None
    assert await dispatch.start_dispatch(ORDER) == RIDER_NEAR
    near = await delivery.update_driver_location(fix, CurrentUser(RIDER_NEAR, "driver", "IN"))
    assert near.offer_order_id == ORDER and near.offer_expires_in == 30
    mid = await delivery.update_driver_location(fix, CurrentUser(RIDER_MID, "driver", "IN"))
    assert mid.offer_order_id is None, "only the partner the offer is for"
