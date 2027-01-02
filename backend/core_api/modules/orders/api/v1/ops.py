"""Operations for the admin console (P21): the overview of every country, state
and city you can see, and the orders list behind Operations and Support.

Everything is cut to the caller's scopes: a city admin sees their city, a
country manager their country, a super admin everything. Money stays in each
country's currency; "today" is each city's local day.
"""
import statistics
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.modules.identity.api.dependencies import AdminContext, require_permission
from shared import authz
from shared.db import get_db

router = APIRouter(prefix="/ops", tags=["Operations"])
DB = Annotated[AsyncSession, Depends(get_db, scope="function")]
Viewer = Annotated[AdminContext, Depends(require_permission("orders.view"))]

ACTIVE = ("placed", "accepted", "preparing", "almost_ready", "ready", "picked_up")
WAITING_FOR_RIDER = ("almost_ready", "ready")
LATE_AFTER = timedelta(minutes=5)
MIN_FOR_MEDIAN = 5  # fewer completed deliveries than this: no median ("—")
RIDER_WAIT_ALERT = timedelta(minutes=5)


class OpsTotals(BaseModel):
    live: int = 0
    today: int = 0  # placed today (the city's local day): in progress + completed + cancelled
    # R87: today's orders split so an operator can read them: completed (delivered or collected), cancelled, refunded
    # (completed with a refund: part of completed) and still in progress
    completed_today: int = 0
    cancelled_today: int = 0
    refunded_today: int = 0
    in_progress_today: int = 0
    gmv_today: Decimal = Decimal(0)  # R87: completed orders only (what customers paid, before refunds)
    median_delivery_min: float | None = None
    on_time_pct: float | None = None  # R87: of today's delivered orders that had a promised time (on_time_of)
    on_time_of: int = 0
    completed_pct: float | None = None
    refund_pct: float | None = None
    waiting_for_rider: int = 0
    late: int = 0
    kitchens: int = 0


class OpsCity(BaseModel):
    code: str
    name: str
    status: str
    timezone: str
    totals: OpsTotals


class OpsState(BaseModel):
    code: str
    name: str
    totals: OpsTotals
    cities: list[OpsCity]


class OpsAction(BaseModel):
    kind: Literal["rule_approval", "kitchen_application", "rider_documents", "waiting_for_rider", "late_orders"]
    label: str
    detail: str
    count: int
    scope: str
    urgent: bool = False


class OpsCountry(BaseModel):
    code: str
    name: str
    currency: str
    timezone: str
    tax: str
    payments: str
    compliance: str = ""
    totals: OpsTotals
    states: list[OpsState]
    needs_action: list[OpsAction]


TAX_REGIMES = {"gst": "GST", "us_sales_tax": "Sales tax (Stripe Tax)"}


def country_facts(k) -> dict[str, str]:
    """R80: what the overview says about a country's tax, payments and compliance, from its Markets record (tax_regime,
    payment_providers, settings), never from its code: a new country shows its own setup."""
    st = k.settings or {}
    rules = [label for key, label in (("fssai_required", "FSSAI licence required for every restaurant"),
                                      ("food_permit_required", "Food permit required for every restaurant"),
                                      ("sms_dlt_required", "DLT-registered SMS")) if st.get(key)]
    return {"tax": TAX_REGIMES.get(k.tax_regime, k.tax_regime or "Not set"),
            "payments": ", ".join(p[:1].upper() + p[1:] for p in (k.payment_providers or [])) or "Not set",
            "compliance": " · ".join(rules) or "No extra rules"}


class OpsOverview(BaseModel):
    scope: str
    generated_at: datetime
    countries: list[OpsCountry]


async def _visible_cities(db: AsyncSession, admin: AdminContext, scope: str, permission: str = "orders.view"):  # type: ignore[no-untyped-def]
    """(city, region, country) rows under ``scope`` that the admin may see."""
    from core_api.modules.markets.models import City, Country, Region

    rows = (await db.execute(select(City, Region, Country).join(Region, Region.id == City.region_id)
                             .join(Country, Country.id == City.country_id).order_by(Country.code, Region.name, City.name))).all()
    out = [(c, r, k) for c, r, k in rows if authz.covers(scope, c.code) and admin.can(permission, c.code)]
    if not out and not any(admin.can(permission, x) for x in (scope,)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": f"You can't see {scope}"})
    return out


def _tz(city, region, country) -> ZoneInfo:  # type: ignore[no-untyped-def]
    return ZoneInfo(city.timezone or region.timezone or country.timezone)


def _totals(orders: list, refunds: dict, start_utc: datetime, now: datetime) -> OpsTotals:  # type: ignore[type-arg]
    t = OpsTotals()
    today = [o for o in orders if o.created_at >= start_utc and o.status != "pending_payment"]
    t.live = sum(1 for o in orders if o.status in ACTIVE)
    t.today = len(today)
    done = [o for o in today if o.status == "delivered"]
    t.completed_today = len(done)
    t.cancelled_today = sum(1 for o in today if o.status == "cancelled")
    t.refunded_today = sum(1 for o in done if refunds.get(o.id))
    t.in_progress_today = t.today - t.completed_today - t.cancelled_today
    # R87: GMV is what customers paid for completed orders (a cancelled or unfinished order isn't sales yet)
    t.gmv_today = sum((Decimal(o.total) for o in done), Decimal(0))
    delivered = [o for o in done if o.actual_delivery_time and o.placed_at]
    # Median delivery time: completed orders only, and only once there are enough of them.
    if len(delivered) >= MIN_FOR_MEDIAN:
        t.median_delivery_min = round(statistics.median((o.actual_delivery_time - o.placed_at).total_seconds() / 60 for o in delivered), 1)
    # R87: on time = delivered orders that arrived within 5 min of the time the customer was given, out of the
    # delivered orders that had one (on_time_of says how many; pickups aren't delivered). Orders still on their way
    # are in "late", not here.
    timed = [o for o in delivered if o.estimated_delivery_time and getattr(o, "fulfillment", None) != "pickup"]
    t.on_time_of = len(timed)
    if timed:
        on_time = sum(1 for o in timed if o.actual_delivery_time <= o.estimated_delivery_time + LATE_AFTER)
        t.on_time_pct = round(100 * on_time / len(timed), 1)
    if done:
        t.refund_pct = round(100 * t.refunded_today / len(done), 1)
    finished = t.completed_today + t.cancelled_today
    if finished:
        t.completed_pct = round(100 * t.completed_today / finished, 1)
    t.waiting_for_rider = sum(1 for o in orders if o.status in WAITING_FOR_RIDER and o.driver_id is None and o.fulfillment != "pickup")
    t.late = sum(1 for o in orders if o.status in ACTIVE and o.estimated_delivery_time and now > o.estimated_delivery_time + LATE_AFTER)
    return t


def _sum(parts: list[OpsTotals], orders: list, refunds: dict, start: datetime, now: datetime) -> OpsTotals:  # type: ignore[type-arg]
    t = _totals(orders, refunds, start, now)
    t.kitchens = sum(p.kitchens for p in parts)
    return t


@router.get("/overview", response_model=OpsOverview)
async def overview(admin: Viewer, db: DB, scope: str = Query("*", pattern=r"^(\*|[A-Z]{2}(-[A-Z0-9]{1,3}(-[A-Z0-9]{2,5})?)?)$")) -> OpsOverview:
    """Live orders, today's orders and money, delivery times and what needs
    someone's attention, for each country, state and city in ``scope``."""
    from core_api.modules.catalog.models.restaurant import Restaurant
    from core_api.modules.identity.models.rider import RiderDocument
    from core_api.modules.identity.models.user import User
    from core_api.modules.orders.models.order import Order
    from core_api.modules.payments.models.payment import Refund
    from core_api.modules.rules.models import Rule

    now = datetime.now(UTC)
    cities = await _visible_cities(db, admin, scope)
    codes = [c.code for c, _, _ in cities]
    orders = (await db.execute(select(Order).where(Order.market_city.in_(codes), Order.created_at >= now - timedelta(hours=40)))
              ).scalars().all() if codes else []
    ids = [o.id for o in orders]
    refunds = {r for (r,) in (await db.execute(select(Refund.order_id).where(Refund.order_id.in_(ids))))} if ids else set()
    rmap = {i: True for i in refunds}
    kitchens: dict[str, int] = defaultdict(int)
    for name, n in (await db.execute(select(Restaurant.city, Restaurant.id).where(
            Restaurant.status == "active", Restaurant.deleted_at.is_(None), Restaurant.is_test.is_(False)))).all():
        kitchens[name] += 1  # R87: test restaurants aren't counted
    by_city: dict[str, list] = defaultdict(list)  # type: ignore[type-arg]
    for o in orders:
        by_city[o.market_city].append(o)

    countries: dict[str, dict] = {}
    for c, r, k in cities:
        tz = _tz(c, r, k)
        start = datetime.combine(now.astimezone(tz).date(), datetime.min.time(), tzinfo=tz).astimezone(UTC)
        ct = _totals(by_city[c.code], rmap, start, now)
        ct.kitchens = kitchens.get(c.name, 0)
        entry = countries.setdefault(k.code, {"k": k, "start": start, "states": {}})
        st = entry["states"].setdefault(r.code, {"r": r, "cities": [], "orders": []})
        st["cities"].append(OpsCity(code=c.code, name=c.name, status=c.status, timezone=str(tz), totals=ct))
        st["orders"] += by_city[c.code]

    out: list[OpsCountry] = []
    for code, e in countries.items():
        k = e["k"]
        states = []
        all_orders: list = []  # type: ignore[type-arg]
        for st in e["states"].values():
            states.append(OpsState(code=st["r"].code, name=st["r"].name, cities=st["cities"],
                                   totals=_sum([x.totals for x in st["cities"]], st["orders"], rmap, e["start"], now)))
            all_orders += st["orders"]
        totals = _sum([s.totals for s in states], all_orders, rmap, e["start"], now)
        visible = [cc.code for s in states for cc in s.cities]

        actions: list[OpsAction] = []
        if admin.can("rules.approve", code) or any(admin.can("rules.approve", x) for x in visible):
            pending = (await db.execute(select(Rule).where(Rule.status == "pending_approval"))).scalars().all()
            mine = [x for x in pending if (x.market_scope or "*") != "*" and authz.covers(scope if scope != "*" else code, x.market_scope)
                    and admin.can("rules.approve", x.market_scope)]
            if mine:
                actions.append(OpsAction(kind="rule_approval", count=len(mine), scope=code,
                                      label=f"{len(mine)} rule{'s' if len(mine) > 1 else ''} waiting for approval",
                                      detail=", ".join(sorted({f"{x.name or x.template} · {x.market_scope}" for x in mine}))[:200]))
        apps = (await db.execute(select(Restaurant).where(Restaurant.status == "pending_approval", Restaurant.country == code,
                                                          Restaurant.deleted_at.is_(None)))).scalars().all()
        city_by_name = {cc.name: cc.code for s in states for cc in s.cities}
        apps = [a for a in apps if a.city in city_by_name and admin.can("partners.edit", city_by_name[a.city])]
        if apps:
            actions.append(OpsAction(kind="kitchen_application", count=len(apps), scope=code,
                                  label=f"{len(apps)} restaurant{'s' if len(apps) > 1 else ''} applying to join",
                                  detail=", ".join(f"{a.name} · {a.city}" for a in apps)[:200]))
        if admin.can("riders.edit", code):
            docs = (await db.execute(select(RiderDocument).join(User, User.id == RiderDocument.rider_id).where(
                RiderDocument.status == "submitted", User.country == code))).scalars().all()
            if docs:
                actions.append(OpsAction(kind="rider_documents", count=len(docs), scope=code,
                                      label=f"{len(docs)} delivery partner document{'s' if len(docs) > 1 else ''} to check",
                                      detail="Licences, insurance and background checks waiting for review"))
        waiting = [o for o in all_orders if o.status in WAITING_FOR_RIDER and o.driver_id is None and o.fulfillment != "pickup"
                   and (o.actual_ready_at or o.updated_at) and now - (o.actual_ready_at or o.updated_at) > RIDER_WAIT_ALERT]
        if waiting:
            actions.append(OpsAction(kind="waiting_for_rider", count=len(waiting), scope=code, urgent=True,
                                  label=f"{len(waiting)} order{'s' if len(waiting) > 1 else ''} waiting for a delivery partner",
                                  detail=", ".join(sorted({o.market_city for o in waiting}))))
        if totals.late:
            actions.append(OpsAction(kind="late_orders", count=totals.late, scope=code, urgent=True,
                                  label=f"{totals.late} order{'s' if totals.late > 1 else ''} running late",
                                  detail="Past the time the customer was given"))
        out.append(OpsCountry(code=code, name=k.name, currency=k.currency, timezone=k.timezone, **country_facts(k),
                              totals=totals, states=states, needs_action=actions))
    return OpsOverview(scope=scope, generated_at=now, countries=out)


# ── the orders list (Operations, Support) ────────────────────────────────────

class OpsOrder(BaseModel):
    id: str
    code: str
    status: str
    restaurant_name: str
    market_city: str | None
    customer: str
    rider: str | None
    total: Decimal
    currency: str
    placed_at: datetime | None
    estimated_delivery_time: datetime | None
    minutes_late: int | None
    waiting_for_rider_min: int | None
    flags: list[str]
    pickup: list[float] | None = None
    # R86: why a cancelled order was cancelled (cancellation_reason), for the past-orders list
    cancel_reason: str | None = None
    # R27: the order's city zone (IANA): admin shows its times on that clock, with the zone, not the viewer's.
    time_zone: str | None = None


def search_terms(q: str) -> tuple[str, bool, bool]:
    """How a search box entry is read: (term, by order code, by phone).

    An order code is the first hex digits of its id (#A9D1F0), and some codes are
    all digits (#418292), so a number of 6+ digits is tried both as the end of a
    customer's phone and as a code. A leading # means a code only."""
    raw = q.strip()
    term = raw.lstrip("#").lower().replace("-", "")
    if raw.startswith("#"):
        return term, True, False
    if term.isdigit() and len(term) >= 6:
        return term, len(term) <= 32, True
    return term, True, False


class RoutingShare(BaseModel):
    """R32: placed orders in the last `hours` by how the delivery distance was measured."""

    hours: int
    road: int
    fallback: int
    straight_line: int
    pickup: int
    road_pct: float | None
    fallback_pct: float | None
    alert_pct: float


@router.get("/routing", response_model=RoutingShare)
async def routing(admin: Viewer, db: DB) -> dict:
    """R32: the dashboard tile: % of the last 24 hours' orders priced by road distance (OSRM) vs the fallback
    (straight-line x road factor, used when OSRM didn't answer). Pickup orders have no distance."""
    from core_api.modules.pricing.service.routing_stats import routing_share

    return await routing_share(db)


MAX_PERIOD_DAYS = 92


def _period(date_from: date | None, date_to: date | None, visible: list | None = None) -> tuple[date, date]:  # type: ignore[type-arg]
    """The chosen local days, both included (default: the last 7), at most about three months.

    R86: the default end is today on the clock of the visible city that is furthest ahead, not the UTC date: from a
    city's midnight until UTC's (00:00-05:30 in India) that day's orders were left out of past orders and reports."""
    now = datetime.now(UTC)
    end = date_to or max((now.astimezone(_tz(c, r, k)).date() for c, r, k in visible or []), default=now.date())
    start = date_from or end - timedelta(days=6)
    if start > end or (end - start).days >= MAX_PERIOD_DAYS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={
            "code": "PERIOD", "message": f"Pick a start before the end, at most {MAX_PERIOD_DAYS} days"})
    return start, end


def _in_local_days(visible: list, start: date, end: date, column=None):  # type: ignore[no-untyped-def, type-arg]
    """Orders of the visible cities placed between ``start`` and ``end`` (both included) on each city's clock."""
    from sqlalchemy import and_, or_

    from core_api.modules.orders.models.order import Order

    column = Order.created_at if column is None else column
    by_zone: dict[ZoneInfo, list[str]] = defaultdict(list)
    for c, r, k in visible:
        by_zone[_tz(c, r, k)].append(c.code)
    midnight = datetime.min.time()
    return or_(*[and_(Order.market_city.in_(codes), column >= datetime.combine(start, midnight, tzinfo=tz),
                      column < datetime.combine(end + timedelta(days=1), midnight, tzinfo=tz))
                 for tz, codes in by_zone.items()])


@router.get("/orders", response_model=list[OpsOrder])
async def orders(admin: Viewer, db: DB, scope: str = Query("*", pattern=r"^(\*|[A-Z]{2}(-[A-Z0-9]{1,3}(-[A-Z0-9]{2,5})?)?)$"),
                 view: Literal["live", "attention", "today", "search", "history"] = "live", q: str | None = Query(None, max_length=40),
                 date_from: date | None = None, date_to: date | None = None,
                 order_status: Literal["all", "delivered", "cancelled"] = Query("all", alias="status"),
                 limit: int = Query(100, ge=1, le=300)) -> list[OpsOrder]:
    """Orders in your scope: live ones, the ones that need attention (late,
    waiting for a rider, kitchen not answering), today's, or a search by order
    code (#A9D1) or the customer's phone."""
    from core_api.modules.identity.models.user import User
    from core_api.modules.orders.models.order import Order

    now = datetime.now(UTC)
    visible = await _visible_cities(db, admin, scope)
    codes = [c.code for c, _, _ in visible]
    zones = {c.code: _tz(c, r, k).key for c, r, k in visible}
    if not codes:
        return []
    stmt = select(Order).where(Order.market_city.in_(codes))
    if view == "search":
        if not q:
            return []
        from sqlalchemy import String, cast, func, or_

        term, by_code, by_phone = search_terms(q)
        match = []
        if by_code:
            match.append(func.replace(cast(Order.id, String), "-", "").like(f"{term}%"))
        if by_phone:
            users = [u for (u,) in (await db.execute(select(User.id).where(User.phone.like(f"%{term}")))).all()]
            if users:
                match.append(Order.customer_id.in_(users))
        stmt = stmt.where(or_(*match)) if match else stmt.where(Order.id == uuid.UUID(int=0))
        stmt = stmt.order_by(Order.created_at.desc()).limit(limit)
    elif view == "history":  # R86: past orders by local day (each city's own clock), newest first
        start, end = _period(date_from, date_to, visible)
        stmt = stmt.where(_in_local_days(visible, start, end), Order.status != "pending_payment")
        stmt = stmt.where(Order.status == order_status) if order_status != "all" else stmt.where(Order.status.notin_(ACTIVE))
        stmt = stmt.order_by(Order.created_at.desc()).limit(limit)
    elif view == "today":
        stmt = stmt.where(Order.created_at >= now - timedelta(hours=24), Order.status != "pending_payment").order_by(Order.created_at.desc()).limit(limit)
    else:
        stmt = stmt.where(Order.status.in_(ACTIVE)).order_by(Order.created_at).limit(500)
    rows = (await db.execute(stmt)).scalars().all()
    names: dict[uuid.UUID, str] = {}
    ids = {o.customer_id for o in rows} | {o.driver_id for o in rows if o.driver_id}
    if ids:
        for u in (await db.execute(select(User).where(User.id.in_(ids)))).scalars():
            from core_api.modules.identity.service.names import real_name

            parts = real_name(u.full_name).split()
            names[u.id] = f"{parts[0]} {parts[-1][0]}." if len(parts) > 1 else (parts[0] if parts else "")
    out = []
    for o in rows:
        flags = []
        late = int((now - o.estimated_delivery_time).total_seconds() // 60) if o.status in ACTIVE and o.estimated_delivery_time and now > o.estimated_delivery_time else None
        if late is not None and late >= 5:
            flags.append("late")
        waiting = None
        # R54 (the r53 review): a pickup order never gets a delivery partner (the customer collects it), so it's never
        # "waiting for a delivery partner"; ops chased pickup orders that were fine
        if o.status in WAITING_FOR_RIDER and o.driver_id is None and o.fulfillment != "pickup":
            waiting = int((now - (o.actual_ready_at or o.updated_at)).total_seconds() // 60)
            flags.append("waiting_for_rider")
        if o.status == "placed" and o.accept_due_at and now > o.accept_due_at - timedelta(seconds=60):
            flags.append("kitchen_not_answering")
        if view == "attention" and not flags:
            continue
        out.append(OpsOrder(id=str(o.id), code="#" + o.id.hex[:6].upper(), status=o.status, restaurant_name=o.restaurant_name,
                            market_city=o.market_city, customer=names.get(o.customer_id, "Customer"),
                            rider=names.get(o.driver_id) if o.driver_id else None, total=Decimal(o.total), currency=o.currency,
                            placed_at=o.placed_at, estimated_delivery_time=o.estimated_delivery_time, minutes_late=late,
                            waiting_for_rider_min=waiting, flags=flags, cancel_reason=o.cancellation_reason, time_zone=zones.get(o.market_city or ""),
                            pickup=[o.pickup_lat, o.pickup_lng] if o.pickup_lat is not None else None))
    return out[:limit]


# ── R86: reports, ratings and restaurant-funded offers (read only) ───────────

Scope = Annotated[str, Query(pattern=r"^(\*|[A-Z]{2}(-[A-Z0-9]{1,3}(-[A-Z0-9]{2,5})?)?)$")]


class ReportRow(BaseModel):
    date: date
    country: str
    currency: str
    orders: int = 0  # placed (paid), whatever happened next
    delivered: int = 0
    cancelled: int = 0
    gross: Decimal = Decimal(0)  # totals of orders not cancelled, as the overview's "money today"
    refunds: Decimal = Decimal(0)  # refunds sent that day
    payouts: Decimal | None = None  # transfers sent that day; None: your role doesn't see payouts here


class Report(BaseModel):
    date_from: date
    date_to: date
    rows: list[ReportRow]


Reporter = Annotated[AdminContext, Depends(require_permission("reports.view"))]


@router.get("/reports", response_model=Report)
async def reports(admin: Reporter, db: DB, scope: Scope = "*", date_from: date | None = None, date_to: date | None = None,
                  format: Literal["json", "csv"] = "json"):  # type: ignore[no-untyped-def]
    """Orders, gross, refunds and payouts per day and country, inside your scope, on each city's clock."""
    from core_api.modules.finance.models import PayoutRun, PayoutStatement
    from core_api.modules.orders.models.order import Order
    from core_api.modules.payments.models.payment import Refund

    visible = await _visible_cities(db, admin, scope, "reports.view")
    start, end = _period(date_from, date_to, visible)
    rows: dict[tuple[date, str], ReportRow] = {}
    city_of = {c.code: (k, _tz(c, r, k)) for c, r, k in visible}
    countries = {k.code: k for _, _, k in visible}

    def row(day: date, k) -> ReportRow:  # type: ignore[no-untyped-def]
        got = rows.get((day, k.code))
        if got is None:
            got = rows[(day, k.code)] = ReportRow(date=day, country=k.code, currency=k.currency,
                                                  payouts=Decimal(0) if admin.can("finance.view", k.code) else None)
        return got

    if visible:
        for o in (await db.execute(select(Order).where(_in_local_days(visible, start, end),
                                                       Order.status != "pending_payment"))).scalars():
            k, tz = city_of[o.market_city]
            r = row(o.created_at.astimezone(tz).date(), k)
            r.orders += 1
            r.delivered += o.status == "delivered"
            r.cancelled += o.status == "cancelled"
            if o.status != "cancelled":
                r.gross += Decimal(o.total)
        refunded = (await db.execute(select(Refund.amount, Refund.created_at, Order.market_city)
                                     .join(Order, Order.id == Refund.order_id)
                                     .where(_in_local_days(visible, start, end, Refund.created_at),
                                            Refund.status == "succeeded"))).all()
        for amount, at, city in refunded:
            k, tz = city_of[city]
            row(at.astimezone(tz).date(), k).refunds += Decimal(amount) / 100
        # Payouts: restaurants in your cities; delivery partners work across a country, so theirs show only for a whole one.
        from core_api.modules.catalog.models.restaurant import Restaurant

        names = {c.name for c, _, _ in visible}
        mine = {i for (i,) in await db.execute(select(Restaurant.id).where(Restaurant.city.in_(names)))}
        paid = (await db.execute(select(PayoutStatement, PayoutRun.country).join(PayoutRun, PayoutRun.id == PayoutStatement.run_id)
                                 .where(PayoutStatement.status == "paid", PayoutStatement.transferred_at.is_not(None),
                                        PayoutStatement.transferred_at >= datetime.combine(start - timedelta(days=1), datetime.min.time(), tzinfo=UTC),
                                        PayoutStatement.transferred_at < datetime.combine(end + timedelta(days=2), datetime.min.time(), tzinfo=UTC)))).all()
        for st, code in paid:
            k = countries.get(code)
            if k is None or not admin.can("finance.view", code):
                continue
            if not (st.payee_type == "restaurant" and st.payee_id in mine) and not (st.payee_type == "rider" and scope in ("*", code)):
                continue
            day = st.transferred_at.astimezone(ZoneInfo(k.timezone)).date()
            if start <= day <= end:
                r = row(day, k)
                r.payouts = (r.payouts or Decimal(0)) + Decimal(st.amount) / 100
    out = [rows[key] for key in sorted(rows, key=lambda x: (x[1], x[0]))]
    if format == "csv":
        import csv
        import io

        from fastapi.responses import PlainTextResponse

        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["date", "country", "currency", "orders", "delivered", "cancelled", "gross", "refunds", "payouts"])
        for r in out:
            w.writerow([r.date.isoformat(), r.country, r.currency, r.orders, r.delivered, r.cancelled, f"{r.gross:.2f}",
                        f"{r.refunds:.2f}", "" if r.payouts is None else f"{r.payouts:.2f}"])
        return PlainTextResponse(buf.getvalue(), media_type="text/csv",
                                 headers={"Content-Disposition": f"attachment; filename=report-{start}-{end}.csv"})
    return Report(date_from=start, date_to=end, rows=out)


class RatingComment(BaseModel):
    stars: int
    comment: str
    created_at: datetime


class RatedRow(BaseModel):
    id: str
    name: str
    where: str
    average: float
    count: int
    recent: list[RatingComment]


class RatingsOut(BaseModel):
    restaurants: list[RatedRow]
    riders: list[RatedRow]


@router.get("/ratings", response_model=RatingsOut)
async def ratings(admin: Annotated[AdminContext, Depends(require_permission("partners.view"))], db: DB,
                  scope: Scope = "*") -> RatingsOut:
    """What customers gave each restaurant and delivery partner in your scope, lowest first, with the latest comments."""
    from core_api.modules.catalog.models.restaurant import Restaurant
    from core_api.modules.catalog.models.review import Review
    from core_api.modules.identity.models.user import User
    from core_api.modules.identity.service.names import real_name
    from core_api.modules.orders.models.order import Order

    visible = await _visible_cities(db, admin, scope, "partners.view")
    codes = [c.code for c, _, _ in visible]
    if not codes:
        return RatingsOut(restaurants=[], riders=[])
    found = (await db.execute(select(Review, Order.driver_id, Order.market_city).join(Order, Order.id == Review.order_id)
                              .where(Order.market_city.in_(codes)).order_by(Review.created_at.desc()))).all()
    by_kitchen: dict[uuid.UUID, list] = defaultdict(list)  # type: ignore[type-arg]
    by_rider: dict[uuid.UUID, list] = defaultdict(list)  # type: ignore[type-arg]
    where: dict[uuid.UUID, str] = {}
    city_name = {c.code: c.name for c, _, _ in visible}
    for review, driver, city in found:
        by_kitchen[review.restaurant_id].append((review.rating, review))
        where[review.restaurant_id] = city_name[city]
        if driver and review.delivery_rating is not None:
            by_rider[driver].append((review.delivery_rating, review))
            where[driver] = city_name[city]
    names = {r.id: r.name for r in (await db.execute(select(Restaurant).where(Restaurant.id.in_(by_kitchen)))).scalars()} if by_kitchen else {}
    if by_rider:
        for u in (await db.execute(select(User).where(User.id.in_(by_rider)))).scalars():
            parts = real_name(u.full_name).split()
            names[u.id] = f"{parts[0]} {parts[-1][0]}." if len(parts) > 1 else (parts[0] if parts else "")

    def rows(grouped: dict) -> list[RatedRow]:  # type: ignore[type-arg]
        out = [RatedRow(id=str(key), name=names.get(key) or "", where=where[key],
                        average=round(sum(s for s, _ in items) / len(items), 1), count=len(items),
                        recent=[RatingComment(stars=int(round(s)), comment=x.comment, created_at=x.created_at)
                                for s, x in items if x.comment][:3]) for key, items in grouped.items()]
        return sorted(out, key=lambda x: (x.average, x.name))

    return RatingsOut(restaurants=rows(by_kitchen), riders=rows(by_rider))


class RestaurantOffer(BaseModel):
    restaurant_id: str
    restaurant_name: str
    city: str
    currency: str
    name: str
    template: str
    params: dict
    live: bool
    paused: bool
    weekly_cap: Decimal | None
    used_this_week: Decimal
    orders_this_week: int


@router.get("/offers", response_model=list[RestaurantOffer])
async def restaurant_offers(admin: Annotated[AdminContext, Depends(require_permission("rules.view"))], db: DB,
                            scope: Scope = "*") -> list[RestaurantOffer]:
    """The offers restaurants pay for themselves, in your scope: their weekly cap and what this week used. Read only."""
    from core_api.modules.catalog.models.restaurant import Restaurant
    from core_api.modules.pricing.models import PromotionSpendWeek
    from core_api.modules.pricing.service.quotes import week_of
    from core_api.modules.rules.models import Rule

    now = datetime.now(UTC)
    visible = await _visible_cities(db, admin, scope, "rules.view")
    zones = {c.name: _tz(c, r, k) for c, r, k in visible}
    rules = (await db.execute(select(Rule).where(Rule.family == "promotion", Rule.scope_level == "restaurant",
                                                 Rule.status == "published").order_by(Rule.created_at.desc()))).scalars().all()
    rules = [x for x in rules if x.params.get("funded_by") == "restaurant" and (x.effective_to is None or x.effective_to > now)]
    ids = {uuid.UUID(x.scope_id) for x in rules}
    kitchens = {str(k.id): k for k in (await db.execute(select(Restaurant).where(
        Restaurant.id.in_(ids), Restaurant.city.in_(zones), Restaurant.deleted_at.is_(None)))).scalars()} if ids else {}
    out = []
    for x in rules:
        k = kitchens.get(x.scope_id)
        if k is None:
            continue
        week = week_of(now.astimezone(zones[k.city]))
        spend = (await db.execute(select(PromotionSpendWeek).where(PromotionSpendWeek.week_start == week,
                                                                   PromotionSpendWeek.rule_key == x.rule_key))).scalars().first()
        cap = Decimal(str(x.params["weekly_cap"])) if x.params.get("weekly_cap") is not None else None
        used = Decimal(spend.spent) if spend else Decimal(0)
        out.append(RestaurantOffer(restaurant_id=str(k.id), restaurant_name=k.name, city=k.city, currency=k.currency,
                                   name=x.name or x.template, template=x.template, params=x.params,
                                   live=x.paused_at is None and x.effective_from <= now and (cap is None or used < cap),
                                   paused=x.paused_at is not None, weekly_cap=cap, used_this_week=used,
                                   orders_this_week=spend.orders if spend else 0))
    return out
