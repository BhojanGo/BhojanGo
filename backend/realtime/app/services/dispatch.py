"""Dispatch and live tracking (P14). All state is in Redis, so several realtime
instances can share it; contested steps use atomic Redis operations.

Riders
  online riders are in the GEO set ``riders:geo``; their last fix is
  ``driver:{id}:location`` (expires after DRIVER_LOCATION_TTL, so a rider whose
  app stopped sending GPS is never offered anything); ``rider:{id}:state``
  holds available | offered | busy and the order.

Offers
  When an order is almost ready (or ready), it is offered to the nearest
  available rider within DISPATCH_RADIUS_KM of the restaurant, for the
  dispatch_offer_timeout rule (30 s). A pass or a timeout re-offers it to the
  next nearest rider who hasn't declined it. With nobody free it is retried
  every DISPATCH_RETRY_SECONDS. An accept assigns the rider in core_api.

Fairness (pilot dress rehearsal): orders waiting for a rider are served
  oldest first. ``dispatch:waiting`` holds when each one started looking; the
  moment a rider is free (online, a delivery done, an offer passed or timed
  out) the oldest waiting orders are offered first, and retries run oldest
  first. Before, each order retried on its own 15 s timer, so a newer order
  often got the next free rider while an older one kept waiting.

Tracking
  Customers (and the assigned rider, and admins for the city) subscribe to
  ``tracking:{order}``: rider assigned, location + ETA, status changes. The last
  200 positions are kept for the map (``trail:{order}``, 24 h).

Batching (task 43)
  The batch engine runs in the worker (app/batching/engine.py, a port of the
  TypeScript engine) and posts what it finds to /internal/dispatch/batches.
  Shadow mode (every city): suggestions are only stored
  (``shadow:batch_suggestions``) and logged. Live, where the city's
  ``business:batching`` rule says so (off by default): a new order is held for
  BATCH_HOLD_SECONDS before it's offered alone, so the engine can pair it; a
  pair is offered to one rider as one offer showing both drop-offs and the
  total pay; accepting assigns both, and the rider stays busy until both are
  delivered (``rider:{id}:state`` ``batch``: the orders left, in drop-off
  order). A pass or a timeout sends both back to solo dispatch.

Pools (make dev and QA only; a no-op in production)
  An order is offered only to riders of its own pool (``same_pool``). Real riders
  and orders have no pool, so for them nothing changes. The demo rider
  simulator (worker app/demo_sim) has riders of its own: users.dispatch_pool
  "demo_sim", which only the demo seed writes; core_api's /internal/riders/{id}/ready
  says so and going online keeps it in ``rider:{id}:pool``. The simulator marks
  each order it drives (``dispatch:{order}:pool``, /internal/dispatch/pool-orders)
  before the kitchen makes it almost ready. So simulator orders go only to
  simulator riders, simulator riders never get anyone else's order, and the
  demo riders people test with by hand (and Maestro) never get simulator orders.
"""
import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog

from app.core.redis import get_redis, kitchen_channel, order_tracking_channel
from app.services.core_api import CoreApiError, core_api
from app.services.eta import distance_left_eta
from shared.config import get_settings
from shared.providers.routing import get_routing_provider, haversine_km  # noqa: F401  (riders.py uses dispatch.haversine_km)

logger = structlog.get_logger(__name__)

GEO = "riders:geo"
ONLINE = "riders:online"
OFFER_EXPIRY = "offers:expiry"
RETRY = "dispatch:retry"
ACTIVE = "dispatch:active"
WAITING = "dispatch:waiting"  # order -> when it started looking for a rider (oldest first)
HOLD = "dispatch:hold"  # order -> until when it waits for a batch partner (live batching cities)
WAITING_SCAN = 50  # how many waiting orders a free rider is matched against
SHADOW = "shadow:batch_suggestions"
TRAIL_KEEP = 200
DAY = 86400
MILE_KM = 1.609344


def _s() -> Any:
    return get_settings().realtime


def loc_key(rider: str) -> str:
    return f"driver:{rider}:location"


def state_key(rider: str) -> str:
    return f"rider:{rider}:state"


def offer_key(order: str) -> str:
    return f"offer:{order}"


def info_key(order: str) -> str:
    return f"dispatch:{order}"


def declined_key(order: str) -> str:
    """R28: who passed on this order or let its offer time out, and when (rider -> time, a sorted set).
    It was a set kept for a day: a partner who missed one offer was never offered that order again."""
    return f"dispatch:{order}:passed"


def late_key(order: str) -> str:
    """R28: set once the order's no-partner alert was raised (business:no_partner_alert)."""
    return f"dispatch:{order}:late"


EXCLUSION_MAX_SECONDS = 120  # R28: a pass keeps a partner off that order at most this long


async def excluded(order: str, info: dict | None) -> set[str]:
    """The partners not offered this order right now: those who passed or let it time out within the
    city's business:dispatch_offer_exclusion seconds (that order only; other orders at once)."""
    seconds = int((info or {}).get("offer_exclusion_seconds", EXCLUSION_MAX_SECONDS))
    seconds = max(0, min(EXCLUSION_MAX_SECONDS, seconds))
    if not seconds:
        return set()
    r = await get_redis()
    return set(await r.zrangebyscore(declined_key(order), _now() - seconds, "+inf"))


def rider_pool_key(rider: str) -> str:
    return f"rider:{rider}:pool"


def order_pool_key(order: str) -> str:
    return f"dispatch:{order}:pool"


POOLS = frozenset({"demo_sim"})  # the only pool there is: the demo rider simulator's


def same_pool(rider_pool: str | None, order_pool: str | None) -> bool:
    """May this rider be offered this order? Only within one pool: a pool's orders go
    to its riders only, and an order with no pool (every real one) only to riders with
    no pool (every real rider, and the demo riders people test with)."""
    return (rider_pool or None) == (order_pool or None)


async def mark_order_pool(order: str, pool: str) -> None:
    """The demo simulator's order (POST /internal/dispatch/pool-orders): only its riders get it."""
    if pool not in POOLS:
        raise ValueError(f"no such pool: {pool}")
    await (await get_redis()).set(order_pool_key(order), pool, ex=2 * DAY)


async def order_pool(order: str) -> str | None:
    return await (await get_redis()).get(order_pool_key(order)) or None


async def rider_pool(rider: str) -> str | None:
    return await (await get_redis()).get(rider_pool_key(rider)) or None


def in_batch_offer_key(order: str) -> str:
    """Set while the order is part of another order's (the lead's) batch offer."""
    return f"dispatch:{order}:batch_offer"


def rider_channel(rider: str) -> str:
    return f"rider:{rider}:events"


def _now() -> float:
    return time.time()


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat()


async def _publish(channel: str, kind: str, payload: dict) -> None:
    r = await get_redis()
    await r.publish(channel, json.dumps({"type": kind, "payload": payload, "timestamp": datetime.now(UTC).isoformat()},
                                        default=str))


# ── riders ────────────────────────────────────────────────────────────────────

async def rider_state(rider: str) -> dict:
    r = await get_redis()
    state = await r.hgetall(state_key(rider)) or {"status": "offline"}
    if "batch" in state:  # the orders still to deliver on a batch, in drop-off order
        state = {**state, "batch": [o for o in state["batch"].split(",") if o]}
    return state


async def batch_of(rider: str) -> list[str]:
    raw = await (await get_redis()).hget(state_key(rider), "batch")
    return [o for o in (raw or "").split(",") if o]


async def _engaged(rider: str, on: bool) -> None:
    """Engaged time for the hourly floor runs from accepting an offer to drop-off."""
    from app.services import shifts

    try:
        await shifts.set_activity(rider, shifts.ACTIVE if on else shifts.AVAILABLE, _now())
    except LookupError:  # no shift (went online before shifts were tracked)
        pass


async def free_if_stale(rider: str) -> bool:
    """A rider left busy with an order that is over or gone (its delivered event was
    lost, or the database was rebuilt under realtime's Redis, as a QA reset does) can
    never be offered anything again, nor go offline. Ask core_api: if the order is
    delivered, cancelled, someone else's or no longer there, the rider is free.
    True if they were freed. A rider mid-batch is left alone."""
    r = await get_redis()
    state = await r.hgetall(state_key(rider))
    order = state.get("order_id")
    if state.get("status") != "busy" or not order or state.get("batch"):
        return False
    try:
        info = await order_info(order, refresh=True)
    except CoreApiError:
        return False  # can't tell now: leave it as it is
    if info is not None and info.get("status") not in ("delivered", "cancelled") and info.get("driver_id") == rider:
        return False
    await r.hset(state_key(rider), mapping={"status": "available", "order_id": ""})
    await _engaged(rider, False)
    logger.warning("rider_freed_from_stale_order", rider_id=rider, order_id=order,
                   order_status=info.get("status") if info else "gone")
    return True


async def go_online(rider: str, lat: float, lng: float, pool: str | None = None) -> dict:
    """``pool``: the rider's dispatch pool as core_api says (None for every real rider)."""
    from app.services import shifts

    await free_if_stale(rider)
    r = await get_redis()
    if pool:
        await r.set(rider_pool_key(rider), pool)
    else:
        await r.delete(rider_pool_key(rider))
    if not await r.exists(f"driver:{rider}:shift"):
        await shifts.start_shift(rider, _now())
    await r.sadd(ONLINE, rider)
    state = await r.hgetall(state_key(rider))
    if state.get("status") not in ("offered", "busy"):
        await r.hset(state_key(rider), mapping={"status": "available", "order_id": ""})
    await update_location(rider, lat, lng)
    await offer_waiting()
    return await rider_state(rider)


async def go_offline(rider: str) -> dict:
    await free_if_stale(rider)
    r = await get_redis()
    state = await r.hgetall(state_key(rider))
    if state.get("status") == "busy":
        raise ValueError("Finish your delivery before going offline")
    if state.get("status") == "offered" and state.get("order_id"):
        await decline(rider, state["order_id"], "went_offline")
    await r.srem(ONLINE, rider)
    await r.zrem(GEO, rider)
    await r.hset(state_key(rider), mapping={"status": "offline", "order_id": ""})
    from app.services import shifts

    await shifts.end_shift(rider, _now())
    return await rider_state(rider)


async def _share_fix(rider: str, lat: float, lng: float) -> None:
    """R51: the last fix also in core_api's Redis database (shared.kitchen_live.redis_client: KITCHEN_LIVE_REDIS_URL),
    where core_api reads it when the order is marked delivered: the delivery partner's position at the drop-off,
    kept with the proof as chargeback evidence. An hour is plenty; never fails a fix."""
    try:
        from shared.kitchen_live import redis_client

        fix = json.dumps({"at": datetime.now(UTC).isoformat(), "lat": lat, "lng": lng})
        await (await redis_client()).set(f"rider_fix:{rider}", fix, ex=3600)
    except Exception as e:  # noqa: BLE001
        logger.warning("rider_fix_share_failed", rider=rider, error=type(e).__name__)


async def update_location(rider: str, lat: float, lng: float, extra: dict | None = None) -> dict:
    """Store a GPS fix. If the rider is on an order, the customer sees it move."""
    r = await get_redis()
    fix = {"driver_id": rider, "lat": lat, "lng": lng, "timestamp": datetime.now(UTC).isoformat(), **(extra or {})}
    await r.set(loc_key(rider), json.dumps(fix), ex=_s().DRIVER_LOCATION_TTL)
    # R49: when (and where) the last fix came, kept longer than the fix itself (silent riders go offline)
    await r.set(fix_at_key(rider), json.dumps({"at": _now(), "lat": lat, "lng": lng}), ex=DAY)
    await _share_fix(rider, lat, lng)
    if await r.sismember(ONLINE, rider):
        await r.geoadd(GEO, (lng, lat, rider))
    state = await r.hgetall(state_key(rider))
    order = state.get("order_id") if state.get("status") == "busy" else None
    if order:
        # Refreshed from core_api now and then, so a missed or late order event can't leave
        # the ETA on an old status for long (the cached copy is otherwise kept for a day).
        info = await order_info(order, max_age=INFO_MAX_AGE_ON_FIX)
        eta = eta_for(info, (lat, lng)) if info else None
        await r.lpush(f"trail:{order}", json.dumps([lat, lng, fix["timestamp"]]))
        await r.ltrim(f"trail:{order}", 0, TRAIL_KEEP - 1)
        await r.expire(f"trail:{order}", DAY)
        await _publish(order_tracking_channel(order), "location_update", {**fix, "order_id": order, "eta": eta})
        await almost_there(order, info, (lat, lng), eta)
    return {**fix, "order_id": order}


ALMOST_THERE_EVENT = "driver.almost_there"


def almost_there_key(order: str) -> str:
    return f"almost_there:{order}"


def is_almost_there(info: dict | None, at: tuple[float, float]) -> bool:
    """The rider has the food (picked up) and is within ALMOST_THERE_METERS of the door."""
    if not info or info.get("status") != "picked_up" or not info.get("dropoff"):
        return False
    return haversine_km(at, tuple(info["dropoff"])) * 1000 <= _s().ALMOST_THERE_METERS  # type: ignore[arg-type]


async def almost_there(order: str, info: dict | None, at: tuple[float, float], eta: dict | None) -> bool:
    """Once per order (a Redis key, so every instance agrees): tell the tracker over
    the order's channel ("almost_there") and the worker, which messages the customer."""
    if not is_almost_there(info, at):
        return False
    r = await get_redis()
    if not await r.set(almost_there_key(order), "1", nx=True, ex=DAY):
        return False
    assert info is not None
    payload = {"order_id": order, "driver_id": info.get("driver_id"), "customer_id": info.get("customer_id"),
               "market_city": info.get("market_city"),
               "distance_m": round(haversine_km(at, tuple(info["dropoff"])) * 1000),  # type: ignore[arg-type]
               "eta_minutes": eta["to_customer_minutes"] if eta else None}
    await _publish(order_tracking_channel(order), "almost_there", payload)
    from shared import notify

    await notify.publish_event(ALMOST_THERE_EVENT, payload)
    return True


# ── R49 (the R48 rehearsal's S25): a rider with no location for a while goes offline ─────────────────

SILENT_DEFAULT_MINUTES = 5
SILENT_SWEEP_SECONDS = 30
SET_OFFLINE_EVENT = "rider.set_offline"
OFFER_EVENT = "rider.offer"  # R59: the worker pushes it, so an app in the background or closed still hears it
_silent_cities: tuple[float, list[tuple[float, float, int]]] = (0.0, [])
_last_silent_sweep = 0.0


def fix_at_key(rider: str) -> str:
    return f"rider:{rider}:fix_at"


async def silent_limits(now: float | None = None) -> list[tuple[float, float, int]]:
    """Each city's centre and its rider_offline_after_minutes (core_api public GET /markets/cities), kept 5 minutes."""
    global _silent_cities
    now = now or _now()
    if _silent_cities[1] and now - _silent_cities[0] < 300:
        return _silent_cities[1]
    try:
        cities = await core_api.cities()
    except Exception as e:  # noqa: BLE001 - the default holds until core_api answers
        logger.warning("silent_limits_unavailable", error=str(e))
        return _silent_cities[1]
    _silent_cities = (now, [(float(c["lat"]), float(c["lng"]), int(c.get("rider_offline_after_minutes") or SILENT_DEFAULT_MINUTES))
                            for c in cities if c.get("lat") is not None and c.get("lng") is not None])
    return _silent_cities[1]


def silent_minutes(at: tuple[float, float] | None, limits: list[tuple[float, float, int]]) -> int:
    """The limit of the city nearest the rider's last fix (within 150 km), else the default."""
    if not at or not limits:
        return SILENT_DEFAULT_MINUTES
    dist, minutes = min((haversine_km(at, (lat, lng)), m) for lat, lng, m in limits)
    return minutes if dist <= 150 else SILENT_DEFAULT_MINUTES


async def offline_silent(now: float | None = None) -> int:
    """Online riders with no location fix for longer than their city's limit go offline (their open offer
    goes to the next rider), and the worker pushes "You've been set offline". A rider on a delivery is left
    alone. Returns how many were set offline."""
    from shared import notify

    now = now or _now()
    r = await get_redis()
    limits = await silent_limits(now)
    done = 0
    for rider in await r.smembers(ONLINE):
        raw = await r.get(fix_at_key(rider))
        try:
            fix = json.loads(raw) if raw else {}
            at, where = float(fix.get("at", 0)), (float(fix["lat"]), float(fix["lng"])) if "lat" in fix else None
        except (ValueError, TypeError, KeyError):
            at, where = 0.0, None
        if not raw and await r.exists(loc_key(rider)):
            continue  # a fix within the last minute from before fix_at existed (just deployed)
        minutes = silent_minutes(where, limits)
        if now - at <= minutes * 60:
            continue
        if await r.hget(state_key(rider), "status") == "busy":
            continue  # mid-delivery: never dropped here
        if not await r.set(f"rider:{rider}:silent_lock", "1", nx=True, ex=SILENT_SWEEP_SECONDS * 2):
            continue  # another instance has it
        try:
            await go_offline(rider)
        except ValueError:
            continue
        await notify.publish_event(SET_OFFLINE_EVENT, {"rider_id": rider, "minutes": minutes})
        logger.info("rider_set_offline_silent", rider_id=rider, minutes=minutes, silent_seconds=round(now - at))
        done += 1
    return done


async def last_fix(rider: str) -> dict | None:
    r = await get_redis()
    raw = await r.get(loc_key(rider))
    return json.loads(raw) if raw else None


# ── orders ────────────────────────────────────────────────────────────────────

async def order_info(order: str, refresh: bool = False, max_age: float | None = None) -> dict | None:
    """The order as dispatch sees it, from the cache unless ``refresh`` or the cached
    copy is older than ``max_age`` seconds (P24: a burst of trackers opening at once
    shouldn't each make a call to core_api)."""
    r = await get_redis()
    raw = None if refresh else await r.get(info_key(order))
    if raw:
        cached = json.loads(raw)
        if max_age is None or time.time() - float(cached.get("_at", 0)) <= max_age:
            return cached
    try:
        info = await core_api.dispatch_info(order)
    except CoreApiError as e:
        if e.status == 404:
            return None
        raise
    await _save_info(info)
    return info


# An order only moves forward: placed -> ... -> picked_up -> delivered (or cancelled).
STATUS_RANK = {"pending_payment": 0, "placed": 1, "accepted": 2, "preparing": 3, "almost_ready": 4, "ready": 5,
               "picked_up": 6, "delivered": 7, "cancelled": 7}
INFO_MAX_AGE_ON_FIX = 60  # seconds


def _rank(status: str | None) -> int:
    return STATUS_RANK.get(status or "", -1)


async def _save_info(info: dict) -> None:
    """Cache the order as dispatch sees it. Its status never goes backwards: a core_api
    read that started before a status change, or an order event retried after newer
    ones (the bus redelivers unacknowledged entries), would otherwise put an old status
    back, and the ETA would wait at the kitchen for food that was picked up long ago."""
    r = await get_redis()
    raw = await r.get(info_key(info["order_id"]))
    if raw:
        cached = json.loads(raw)
        if _rank(cached.get("status")) > _rank(info.get("status")):
            info = {**info, "status": cached["status"], "ready_at": cached.get("ready_at"),
                    "driver_id": info.get("driver_id") or cached.get("driver_id")}
    if info.get("ready_in_minutes") is not None and info.get("ready_at") is None:
        # core_api says "ready in N minutes" as of now; keep it as a time, so the ETA's prep
        # wait shrinks as time passes (the cached copy is re-saved on every order event).
        info = {**info, "ready_at": _now() + float(info["ready_in_minutes"]) * 60}
    await r.set(info_key(info["order_id"]), json.dumps({**info, "_at": time.time()}), ex=DAY)


def prep_left_minutes(info: dict) -> float:
    """Minutes until the kitchen has the food ready (0 once it's ready or picked up, or unknown)."""
    if info.get("status") in ("ready", "picked_up", "delivered"):
        return 0.0
    if info.get("ready_at") is not None:
        return max(0.0, (float(info["ready_at"]) - _now()) / 60)
    if info.get("ready_in_minutes") is not None:
        return max(0.0, float(info["ready_in_minutes"]))
    return 0.0


def eta_for(info: dict, rider_at: tuple[float, float] | None) -> dict | None:
    """The live ETA from the distance left (app/services/eta.py): rider -> home after
    pickup; rider -> kitchen (or the prep time left, if longer) -> home before it.
    Also the distance left, in the order's unit, for "N km left"."""
    if not info or not info.get("dropoff") or rider_at is None:
        return None
    return distance_left_eta(
        rider_at, tuple(info["pickup"]) if info.get("pickup") else None, tuple(info["dropoff"]),  # type: ignore[arg-type]
        picked_up=info.get("status") in ("picked_up", "delivered"), prep_left_minutes=prep_left_minutes(info),
        distance_unit=info.get("distance_unit") or "km", now=_now(), routing=get_routing_provider())


async def start_dispatch(order: str, info: dict | None = None) -> str | None:
    info = info or await order_info(order, refresh=True)
    if not info or info.get("driver_id") or not info.get("pickup"):
        return None
    if info.get("fulfillment") == "pickup":  # R32: the customer collects it: no delivery partner
        return None
    await _save_info(info)
    r = await get_redis()
    if not await r.sadd(ACTIVE, order):  # already dispatching (duplicate event)
        return None
    await r.zadd(WAITING, {order: _now()}, nx=True)
    await _publish(order_tracking_channel(order), "searching_rider", {"order_id": order})
    if info.get("batching_live"):  # give the batch engine a moment to find it a partner
        until = _now() + _s().BATCH_HOLD_SECONDS
        await r.zadd(HOLD, {order: until})
        await r.zadd(RETRY, {order: until})
        return None
    return await offer_next(order)


async def _claim_rider(order: str, pickup: list, declined: set, timeout: int) -> tuple[str, float] | None:
    """The nearest free rider within DISPATCH_RADIUS_KM who hasn't declined and is in
    the order's pool (same_pool), claimed atomically."""
    r = await get_redis()
    lat, lng = pickup
    pool = await order_pool(order)
    near = await r.geosearch(GEO, longitude=lng, latitude=lat, radius=_s().DISPATCH_RADIUS_KM, unit="km",
                             sort="ASC", count=25, withdist=True)
    for rider, dist_km in near:
        if rider in declined or not await r.sismember(ONLINE, rider):
            continue
        if not same_pool(await rider_pool(rider), pool):
            continue
        if not await r.exists(loc_key(rider)):
            continue  # no GPS for a while: the app is probably closed
        # Claim the rider atomically: only one order can offer to them at a time.
        if not await r.set(f"rider:{rider}:offer_lock", order, nx=True, ex=timeout + 5):
            continue
        if await r.hget(state_key(rider), "status") != "available":
            await r.delete(f"rider:{rider}:offer_lock")
            continue
        return rider, float(dist_km)
    return None


async def _push_offer(offer: dict) -> None:
    """Hand the offer to the worker as a push (the websocket only reaches an open app). Never blocks the offer."""
    from shared import notify

    try:
        await notify.publish_event(OFFER_EVENT, {"rider_id": offer["rider_id"], "order_id": offer["order_id"],
                                                 "restaurant": offer.get("restaurant_name"), "expires_in": offer.get("expires_in")})
    except Exception:  # noqa: BLE001 - a push is a nicety; the offer stands without it
        logger.warning("rider_offer_push_failed", order_id=offer.get("order_id"), exc_info=True)


async def offer_next(order: str) -> str | None:
    """Offer the order to the nearest free rider who hasn't declined it."""
    r = await get_redis()
    info = await order_info(order)
    if not info or info.get("driver_id") or not await r.sismember(ACTIVE, order):
        return None
    if await r.exists(in_batch_offer_key(order)):
        return None  # offered as part of a batch right now
    held = await r.zscore(HOLD, order)
    if held is not None and held > _now():
        await r.zadd(RETRY, {order: held})  # waiting for a batch partner a little longer
        return None
    declined = await excluded(order, info)
    timeout = int(info.get("offer_timeout_seconds") or 30)
    claimed = await _claim_rider(order, info["pickup"], declined, timeout)
    if claimed:
        rider, dist_km = claimed
        expires = _now() + timeout
        fix = await last_fix(rider)
        eta = eta_for(info, (fix["lat"], fix["lng"])) if fix else None
        offer = {"order_id": order, "rider_id": rider, "expires_at": _iso(expires), "expires_in": timeout,
                 "distance_km": round(float(dist_km), 2), "restaurant_name": info.get("restaurant_name"),
                 "pickup": info["pickup"], "dropoff": info.get("dropoff"), "eta": eta,
                 # P18: what the offer card shows
                 **{k: info.get(k) for k in ("code", "currency", "rider_pay", "tip", "items_count", "bags",
                                             "ready_in_minutes", "drop_area", "distance_unit")},
                 "trip_km": _trip_km(info)}
        await r.set(offer_key(order), json.dumps(offer), ex=timeout + 5)
        await r.hset(state_key(rider), mapping={"status": "offered", "order_id": order})
        await r.zadd(OFFER_EXPIRY, {order: expires})
        await _publish(rider_channel(rider), "offer", offer)
        await _push_offer(offer)
        logger.info("rider_offered", order_id=order, rider_id=rider, distance_km=round(float(dist_km), 2), timeout=timeout)
        return rider
    await r.zadd(RETRY, {order: _now() + _s().DISPATCH_RETRY_SECONDS})
    logger.info("no_rider_available", order_id=order, declined=len(declined))
    return None


# ── batches (task 43) ─────────────────────────────────────────────────────────

def _money_sum(values: list) -> str | None:
    from decimal import Decimal

    if any(v is None for v in values):
        return None
    return str(sum((Decimal(str(v)) for v in values), Decimal("0")))


async def offer_batch(orders: list[str], meta: dict | None = None) -> str | None:
    """Offer several orders to one rider as one offer (live batching).

    ``orders`` are in drop-off order (the engine's route); the first is the lead:
    the offer is stored under it. Every order must be unassigned, not on an
    offer, in the same city, with live batching on there. At least one must be
    looking for a rider already; the others may still be cooking at the same
    kitchen ("early": the rider collects them together), and go back to
    waiting for their own turn if the batch is turned down."""
    meta = meta or {}
    r = await get_redis()
    if len(orders) < 2 or len(set(orders)) != len(orders):
        return None
    infos, early = [], []
    for o in orders:
        info = await order_info(o, max_age=10)
        if (not info or info.get("driver_id") or not info.get("pickup") or not info.get("batching_live")
                or await r.zscore(OFFER_EXPIRY, o) is not None or await r.exists(in_batch_offer_key(o))):
            return None
        if not await r.sismember(ACTIVE, o):
            if info.get("status") not in ("accepted", "preparing"):
                return None
            early.append(o)
        infos.append(info)
    if len(early) == len(orders) or len({i.get("market_city") for i in infos}) != 1:
        return None
    if early and len({i.get("restaurant_id") for i in infos}) != 1:
        return None  # an order still cooking can only join a pickup at its own kitchen
    if len({await order_pool(o) for o in orders}) != 1:
        return None  # never a simulator order with anyone else's (same_pool)
    lead, lead_info = orders[0], infos[0]
    declined: set = set()
    for o, i in zip(orders, infos, strict=True):
        declined |= await excluded(o, i)
    timeout = int(lead_info.get("offer_timeout_seconds") or 30)
    claimed = await _claim_rider(lead, lead_info["pickup"], declined, timeout)
    if not claimed:
        return None
    rider, dist_km = claimed
    for o in early:  # now part of dispatch, without an offer of their own
        await r.sadd(ACTIVE, o)
        await r.zadd(WAITING, {o: _now()}, nx=True)
    expires = _now() + timeout
    fix = await last_fix(rider)
    # Item 2: the first drop-off pays as usual; later ones at the batch rate (no base, + the batch bonus).
    stops = [{"order_id": i["order_id"], "code": i.get("code"), "restaurant_name": i.get("restaurant_name"),
              "pickup": i.get("pickup"), "dropoff": i.get("dropoff"), "drop_area": i.get("drop_area"),
              "rider_pay": i.get("rider_pay") if n == 0 else (i.get("rider_pay_batched") or i.get("rider_pay")),
              "batch_rate": n > 0, "tip": i.get("tip"), "bags": i.get("bags"),
              "items_count": i.get("items_count"), "trip_km": _trip_km(i)} for n, i in enumerate(infos)]
    offer = {"order_id": lead, "rider_id": rider, "expires_at": _iso(expires), "expires_in": timeout,
             "distance_km": round(dist_km, 2), "restaurant_name": lead_info.get("restaurant_name"),
             "pickup": lead_info["pickup"], "dropoff": lead_info.get("dropoff"),
             "eta": eta_for(lead_info, (fix["lat"], fix["lng"])) if fix else None,
             **{k: lead_info.get(k) for k in ("code", "currency", "ready_in_minutes", "distance_unit")},
             # What the rider decides on: every drop-off and the total pay.
             "batch": stops, "rider_pay": _money_sum([s["rider_pay"] for s in stops]),
             "tip": _money_sum([i.get("tip") or 0 for i in infos]), "bags": sum(int(i.get("bags") or 1) for i in infos),
             "items_count": sum(int(i.get("items_count") or 0) for i in infos),
             "drop_area": " · ".join(str(i.get("drop_area") or "drop-off") for i in infos),
             "trip_km": meta.get("total_distance_km") or sum(x["trip_km"] or 0 for x in stops),
             "batch_minutes": meta.get("total_time_min"), "early": early}
    await r.set(offer_key(lead), json.dumps(offer), ex=timeout + 5)
    for o in orders[1:]:
        await r.set(in_batch_offer_key(o), lead, ex=timeout + 5)
    for o in orders:
        await r.zrem(HOLD, o)
        await r.zrem(RETRY, o)
    await r.hset(state_key(rider), mapping={"status": "offered", "order_id": lead})
    await r.zadd(OFFER_EXPIRY, {lead: expires})
    await _publish(rider_channel(rider), "offer", offer)
    await _push_offer(offer)
    logger.info("batch_offered", orders=orders, rider_id=rider, rider_pay=offer["rider_pay"], score=meta.get("score"))
    return rider


async def record_shadow(suggestion: dict) -> None:
    """What the engine would have batched (every city; nothing is offered)."""
    r = await get_redis()
    await r.lpush(SHADOW, json.dumps({**suggestion, "mode": "shadow", "at": datetime.now(UTC).isoformat()}))
    await r.ltrim(SHADOW, 0, 499)
    logger.info("batch_shadow_suggestion", **{k: suggestion.get(k) for k in ("orders", "score", "savings_percent", "city")})


async def offer_waiting() -> int:
    """A rider is free: offer the oldest waiting orders first. Each order still
    goes to its nearest free rider; this decides which orders go first.
    Stops as soon as nobody is free. Returns how many offers were made."""
    r = await get_redis()
    made = 0
    for order in await r.zrange(WAITING, 0, WAITING_SCAN - 1):
        if not await _anyone_free(r):
            break
        if await r.zscore(OFFER_EXPIRY, order) is not None:
            continue  # already offered to someone
        if await offer_next(order):
            await r.zrem(RETRY, order)
            made += 1
    return made


async def _anyone_free(r) -> bool:  # type: ignore[no-untyped-def]
    for rider in await r.smembers(ONLINE):
        if await r.hget(state_key(rider), "status") == "available" and await r.exists(loc_key(rider)):
            return True
    return False


def _trip_km(info: dict) -> float | None:
    """Pickup to drop-off, by the routing provider (road distance)."""
    if not info.get("pickup") or not info.get("dropoff"):
        return None
    return round(get_routing_provider().leg(tuple(info["pickup"]), tuple(info["dropoff"])).distance_km, 2)  # type: ignore[arg-type]


async def current_offer(rider: str) -> dict | None:
    r = await get_redis()
    state = await r.hgetall(state_key(rider))
    if state.get("status") != "offered":
        return None
    raw = await r.get(offer_key(state["order_id"]))
    offer = json.loads(raw) if raw else None
    return offer if offer and offer["rider_id"] == rider else None


class NotYourOffer(LookupError):
    """No offer of this order is open for this rider (another rider's, or none)."""


async def accept(rider: str, order: str) -> dict:
    r = await get_redis()
    raw = await r.get(offer_key(order))
    offer = json.loads(raw) if raw else None
    if not offer or offer["rider_id"] != rider:
        raise NotYourOffer("This offer has expired or went to another delivery partner")
    if not await r.zrem(OFFER_EXPIRY, order):  # the timeout got there first
        raise LookupError("This offer has expired")
    batch_ids = [b["order_id"] for b in offer.get("batch") or []]
    batch_id = str(uuid.uuid4()) if len(batch_ids) > 1 else None
    try:
        info = await core_api.assign_rider(order, rider, batch_id, 1) if batch_id else await core_api.assign_rider(order, rider)
    except CoreApiError as e:
        await _clear_offer(rider, order)
        await _finish(order)
        for o in [b["order_id"] for b in offer.get("batch") or []][1:]:  # the rest go back to solo dispatch
            await r.delete(in_batch_offer_key(o))
            await offer_next(o)
        raise LookupError(e.args[0] if e.args else "The order is no longer available")
    await _save_info(info)
    await r.delete(offer_key(order), f"rider:{rider}:offer_lock")
    carrying = [order]
    for position, other in enumerate(batch_ids[1:], start=2):
        await r.delete(in_batch_offer_key(other))
        try:
            other_info = await core_api.assign_rider(other, rider, batch_id, position)
        except CoreApiError as e:  # cancelled meanwhile: the rider just has one fewer
            logger.warning("batch_order_not_assigned", order_id=other, rider_id=rider, error=str(e))
            await _finish(other)
            continue
        await _save_info(other_info)
        carrying.append(other)
    for o in carrying:
        await _finish(o)  # off every dispatch list; R28: a raised no-partner alert is resolved
    state = {"status": "busy", "order_id": order}
    if len(carrying) > 1:
        state["batch"] = ",".join(carrying)
    await r.hset(state_key(rider), mapping=state)
    await _engaged(rider, True)
    for o in carrying[1:]:
        await _publish(order_tracking_channel(o), "rider_assigned", {"order_id": o, "rider_id": rider, "location": await last_fix(rider)})
    fix = await last_fix(rider)
    eta = eta_for(info, (fix["lat"], fix["lng"])) if fix else None
    await _publish(order_tracking_channel(order), "rider_assigned", {"order_id": order, "rider_id": rider, "eta": eta,
                                                                    "location": fix})
    logger.info("rider_accepted", order_id=order, rider_id=rider, batch=carrying if len(carrying) > 1 else None)
    return {"order_id": order, "status": "assigned", "eta": eta, "pickup": info.get("pickup"), "dropoff": info.get("dropoff"),
            "batch": carrying if len(carrying) > 1 else None}


async def decline(rider: str, order: str, reason: str = "passed") -> str | None:
    """A pass, a timeout or going offline: next rider."""
    r = await get_redis()
    raw = await r.get(offer_key(order))
    offer = json.loads(raw) if raw else None
    if not offer or offer["rider_id"] != rider:
        return None
    await r.zrem(OFFER_EXPIRY, order)
    orders = [b["order_id"] for b in offer.get("batch") or []] or [order]
    for o in orders:
        await r.zadd(declined_key(o), {rider: _now()})
        await r.expire(declined_key(o), DAY)  # only tidies up: the exclusion itself is the city's seconds
        await r.delete(in_batch_offer_key(o))
        await r.zrem(HOLD, o)  # a batch that was turned down goes out alone now
    await _clear_offer(rider, order)
    logger.info("offer_declined", order_id=order, rider_id=rider, reason=reason, batch=orders if len(orders) > 1 else None)
    await _publish(rider_channel(rider), "offer_withdrawn", {"order_id": order, "reason": reason})
    await _release_early(offer)
    nxt = await offer_next(order)
    for o in orders[1:]:
        if o not in (offer.get("early") or []):
            await offer_next(o)
    await offer_waiting()  # the rider who passed is free again: the oldest waiting order first
    return nxt


async def _release_early(offer: dict) -> None:
    """Orders that joined a batch offer while still cooking wait for their own turn again."""
    r = await get_redis()
    for o in offer.get("early") or []:
        await r.srem(ACTIVE, o)
        await r.zrem(WAITING, o)
        await r.zrem(RETRY, o)
        await r.delete(in_batch_offer_key(o))
        info = await order_info(o, refresh=True)
        if info and info.get("status") in DISPATCH_STATES and not info.get("driver_id"):
            await start_dispatch(o, info)  # it became almost ready while the batch offer was open


async def _clear_offer(rider: str, order: str) -> None:
    r = await get_redis()
    await r.delete(offer_key(order), f"rider:{rider}:offer_lock")
    state = await r.hgetall(state_key(rider))
    if state.get("order_id") == order and state.get("status") == "offered":
        await r.hset(state_key(rider), mapping={"status": "available", "order_id": ""})


async def _finish(order: str) -> None:
    r = await get_redis()
    await r.srem(ACTIVE, order)
    await r.zrem(RETRY, order)
    await r.zrem(OFFER_EXPIRY, order)
    await r.zrem(WAITING, order)
    await r.zrem(HOLD, order)
    if await r.delete(late_key(order)):  # R28: a partner accepted, or the order ended: the alert is over
        try:
            await core_api.no_partner(order, firing=False)
        except CoreApiError as e:
            logger.warning("no_partner_resolve_failed", order_id=order, error=str(e))


def late_eta(info: dict, minutes: int) -> dict | None:
    """R28: the honest new arrival time for an order still without a partner: from the kitchen to the
    customer as if a partner were there now (or once the food is ready), plus the city's minutes again
    to find one. None without a drop-off."""
    if not info.get("pickup"):
        return None
    eta = eta_for(info, (float(info["pickup"][0]), float(info["pickup"][1])))
    if not eta:
        return None
    later = datetime.fromisoformat(eta["arrives_at"]) + timedelta(minutes=minutes)
    return {**eta, "to_customer_minutes": eta["to_customer_minutes"] + minutes, "arrives_at": later.isoformat()}


async def alert_late(now: float | None = None) -> int:
    """R28: orders still without a partner business:no_partner_alert minutes after they started looking:
    admin Operations gets an alert (core_api, the order's city) and the customer is told, with a later
    arrival time (``partner_search_slow`` on the tracking channel). Once per order."""
    now = now or _now()
    r = await get_redis()
    raised = 0
    for order, started in await r.zrange(WAITING, 0, -1, withscores=True):
        if await r.exists(late_key(order)):
            continue
        info = await order_info(order)
        if not info or info.get("driver_id"):
            continue
        minutes = int(info.get("no_partner_alert_minutes") or 8)
        waited = (now - float(started)) / 60
        if waited < minutes or not await r.set(late_key(order), "1", nx=True, ex=DAY):
            continue
        eta = late_eta(info, minutes)
        try:
            await core_api.no_partner(order, firing=True, waited_minutes=int(waited), eta=eta["arrives_at"] if eta else None)
        except CoreApiError as e:
            logger.warning("no_partner_alert_failed", order_id=order, error=str(e))
        await _publish(order_tracking_channel(order), "partner_search_slow",
                       {"order_id": order, "waited_minutes": int(waited), "eta": eta})
        logger.warning("order_without_partner", order_id=order, waited_minutes=int(waited))
        raised += 1
    return raised


async def _lapse_without_record(order: str) -> None:
    """R59: an offer's record (kept timeout+5 s) can vanish before the sweep reaches it (a slow or
    restarted ticker). Free whoever is still marked offered on the order and put the order back in
    line; before this the rider stayed 'offered' and the order was never retried."""
    r = await get_redis()
    for rider in await r.smembers(ONLINE):
        state = await r.hgetall(state_key(rider))
        if state.get("status") == "offered" and state.get("order_id") == order:
            await r.zadd(declined_key(order), {rider: _now()})
            await _clear_offer(rider, order)
            await _publish(rider_channel(rider), "offer_withdrawn", {"order_id": order, "reason": "timeout"})
    await r.delete(in_batch_offer_key(order))
    await offer_next(order)
    await offer_waiting()


async def tick(now: float | None = None) -> dict[str, int]:
    """Expire offers past their window and retry orders waiting for a rider.
    ZREM decides which instance handles each one."""
    now = now or _now()
    r = await get_redis()
    counts = {"expired": 0, "retried": 0, "late": 0}
    for order in await r.zrangebyscore(OFFER_EXPIRY, 0, now):
        raw = await r.get(offer_key(order))
        offer = json.loads(raw) if raw else None
        if offer and await r.zrem(OFFER_EXPIRY, order):  # this instance handles it
            await decline(offer["rider_id"], order, "timeout")
            counts["expired"] += 1
        elif not offer and await r.zrem(OFFER_EXPIRY, order):
            await _lapse_without_record(order)  # R59: the offer record's TTL beat the sweep
            counts["expired"] += 1
    due = await r.zrangebyscore(RETRY, 0, now)
    if due:  # oldest waiting first, not in the order their retry timers came up
        started = await r.zmscore(WAITING, due)
        due = [o for _, o in sorted(zip([x if x is not None else now for x in started], due))]
    for order in due:
        if await r.zrem(RETRY, order):
            await offer_next(order)
            counts["retried"] += 1
    counts["late"] = await alert_late(now)
    global _last_silent_sweep
    if now - _last_silent_sweep >= SILENT_SWEEP_SECONDS:  # R49
        _last_silent_sweep = now
        silent = await offline_silent(now)
        if silent:
            counts["set_offline"] = silent
    return counts


RECONCILE_SECONDS = 60
RECONCILE_LOCK = "dispatch:reconcile_lock"
_last_reconcile = 0.0


async def reconcile(now: float | None = None, force: bool = False) -> int:
    """Pick up every order core_api says needs a delivery partner (delivery, paid, almost ready or ready, no
    partner, not cancelled) that dispatch isn't working on. Dispatch state lives in Redis and starts from an order
    event, so a restart that lost Redis (QA's isn't persistent), or a lost event, used to strand an order for good.
    Runs at startup and then every RECONCILE_SECONDS; the lock keeps several instances from doing it together.
    Returns how many orders it put back into dispatch."""
    global _last_reconcile
    now = now or _now()
    if not force and now - _last_reconcile < RECONCILE_SECONDS:
        return 0
    _last_reconcile = now
    r = await get_redis()
    if not await r.set(RECONCILE_LOCK, "1", nx=True, ex=RECONCILE_SECONDS - 5):
        return 0
    done = 0
    for order in await core_api.orders_needing_rider():
        if await r.exists(offer_key(order), in_batch_offer_key(order)):
            continue  # an offer is out
        if await r.sismember(ACTIVE, order):
            # Dispatching, but with nothing out and nothing scheduled (its retry entry was lost): schedule one.
            if await r.zscore(RETRY, order) is None and await r.zscore(HOLD, order) is None:
                await r.zadd(RETRY, {order: now})
                logger.warning("dispatch_reconcile_rescheduled", order_id=order)
                done += 1
            continue
        try:
            await start_dispatch(order)
        except Exception as e:  # noqa: BLE001 - one bad order must not block the rest
            logger.error("dispatch_reconcile_failed", order_id=order, error=str(e))
            continue
        logger.warning("dispatch_reconcile_started", order_id=order)
        done += 1
    return done


async def _republish_eta(order: str) -> None:
    """A status change moves the ETA (picked up: no more kitchen leg or prep wait), so the
    tracking page gets it now from the rider's last fix instead of at the next one: the
    order event can reach us after the rider's latest fix (the bus is asynchronous)."""
    r = await get_redis()
    raw = await r.get(info_key(order))
    info = json.loads(raw) if raw else None
    if not info or not info.get("driver_id") or info.get("status") in ("delivered", "cancelled"):
        return
    fix = await last_fix(info["driver_id"])
    eta = eta_for(info, (fix["lat"], fix["lng"])) if fix else None
    if eta:
        await _publish(order_tracking_channel(order), "eta_update", {"order_id": order, "status": info.get("status"), "eta": eta})


# ── order events (from SQS) ───────────────────────────────────────────────────

DISPATCH_STATES = ("almost_ready", "ready")
# R27: order events a kitchen's board shows (a new paid order, every change, a rider on it).
KITCHEN_EVENTS = frozenset({"order.placed", "order.status_changed", "order.cancelled", "driver.assigned"})


async def on_order_event(event: dict) -> None:
    kind = event.get("event_type", "")
    if kind in (ALMOST_THERE_EVENT, SET_OFFLINE_EVENT):  # our own, for the worker (it reaches us on the shared stream)
        return
    p = event.get("payload", {})
    order = p.get("order_id")
    if not order:
        return
    r = await get_redis()
    status = p.get("new_status") or p.get("status")
    if await r.exists(info_key(order)):  # keep the cached info current
        info = json.loads(await r.get(info_key(order)))
        info.update(status=status or info.get("status"), driver_id=p.get("driver_id") or info.get("driver_id"))
        await _save_info(info)
    if (kind == "order.status_changed" and status in DISPATCH_STATES and not p.get("driver_id")
            and p.get("fulfillment", "delivery") != "pickup"
            and not await r.exists(in_batch_offer_key(order))):
        await start_dispatch(order)
    if kind in KITCHEN_EVENTS and p.get("restaurant_id"):
        # R27: the kitchen's tablet refreshes its board on each of these (/ws/kitchen/{id}).
        await _publish(kitchen_channel(p["restaurant_id"]), "order_changed", {
            "order_id": order, "status": status, "event": kind})
    if kind in ("order.status_changed", "order.cancelled", "driver.assigned"):
        await _publish(order_tracking_channel(order), "status_change", {"order_id": order, "status": status,
                                                                        "driver_id": p.get("driver_id")})
        await _republish_eta(order)
    if kind == "order.cancelled" or status in ("delivered", "cancelled"):
        lead = await r.get(in_batch_offer_key(order))
        raw = await r.get(offer_key(lead or order))
        if raw:  # it was on an open offer (alone or in a batch): withdraw it, the rest go out alone
            offer = json.loads(raw)
            await r.zrem(OFFER_EXPIRY, lead or order)
            await _clear_offer(offer["rider_id"], lead or order)
            await _publish(rider_channel(offer["rider_id"]), "offer_withdrawn", {"order_id": lead or order, "reason": "cancelled"})
            await _release_early(offer)
            for o in [b["order_id"] for b in offer.get("batch") or []]:
                await r.delete(in_batch_offer_key(o))
                if o != order and o not in (offer.get("early") or []):
                    await r.zrem(HOLD, o)
                    await offer_next(o)
        await _finish(order)
        rider = p.get("driver_id")
        if rider:
            state = await r.hgetall(state_key(rider))
            left = [o for o in (state.get("batch") or "").split(",") if o and o != order]
            if state.get("order_id") == order or order in (state.get("batch") or "").split(","):
                if left:  # on to the next drop-off of the batch
                    nxt = state["order_id"] if state.get("order_id") in left else left[0]
                    await r.hset(state_key(rider), mapping={"status": "busy", "order_id": nxt, "batch": ",".join(left)})
                else:
                    await r.hset(state_key(rider), mapping={"status": "available", "order_id": ""})
                    await r.hdel(state_key(rider), "batch")
                    await _engaged(rider, False)
                    await offer_waiting()


# ── the dispatch map (P21) ───────────────────────────────────────────────────

async def riders_near(lat: float, lng: float, radius_km: float = 30) -> list[dict]:
    """Online riders around a point with their state and last fix."""
    r = await get_redis()
    near = await r.geosearch(GEO, longitude=lng, latitude=lat, radius=radius_km, unit="km", sort="ASC", count=500, withdist=True)
    out = []
    for rider, dist in near:
        if not await r.sismember(ONLINE, rider):
            continue
        fix = await last_fix(rider)
        if not fix:
            continue  # GPS gone quiet: not offered anything, not shown
        state = await r.hgetall(state_key(rider))
        out.append({"rider_id": rider, "lat": fix["lat"], "lng": fix["lng"], "at": fix["timestamp"], "km": round(float(dist), 2),
                    "status": state.get("status", "available"), "order_id": state.get("order_id") or None})
    return out


# ── SOS ───────────────────────────────────────────────────────────────────────

SOS_OPEN = "sos:open"
SOS_CHANNEL = "ops:sos"
EMERGENCY = {"IN": "112", "US": "911"}


async def raise_sos(rider: str, country: str, lat: float | None, lng: float | None, note: str | None) -> dict:
    """Store the alert (kept 7 days) and tell the ops consoles listening on ops:sos."""
    import uuid

    r = await get_redis()
    state = await r.hgetall(state_key(rider))
    order = state.get("order_id") or None
    fix = await last_fix(rider)
    if lat is None and fix:
        lat, lng = fix["lat"], fix["lng"]
    info = await order_info(order) if order else None
    alert = {"id": str(uuid.uuid4()), "rider_id": rider, "country": country, "order_id": order,
             "market_city": (info or {}).get("market_city"), "lat": lat, "lng": lng, "note": note,
             "at": datetime.now(UTC).isoformat()}
    await r.set(f"sos:{alert['id']}", json.dumps(alert), ex=7 * DAY)
    await r.zadd(SOS_OPEN, {alert["id"]: _now()})
    await _publish(SOS_CHANNEL, "sos", alert)
    logger.warning("rider_sos", **{k: v for k, v in alert.items() if k != "note"})
    return {**alert, "emergency_number": EMERGENCY.get(country, "112")}


async def open_sos(limit: int = 100) -> list[dict]:
    r = await get_redis()
    out = []
    for sid in await r.zrevrange(SOS_OPEN, 0, limit - 1):
        raw = await r.get(f"sos:{sid}")
        if raw:
            out.append(json.loads(raw))
        else:
            await r.zrem(SOS_OPEN, sid)
    return out


# ── shadow batching ───────────────────────────────────────────────────────────

async def shadow_suggestions(limit: int = 50) -> list[dict]:
    r = await get_redis()
    return [json.loads(x) for x in await r.lrange(SHADOW, 0, limit - 1)]


def within_window(ts_iso: str, seconds: int) -> bool:
    return datetime.fromisoformat(ts_iso) > datetime.now(UTC) - timedelta(seconds=seconds)
