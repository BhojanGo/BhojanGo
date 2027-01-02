"""R60: what each QA screen fixture makes, and how it is removed (docs/qa-screen-links.md). Test-only (main.py).

Where the data lives, so a fixture never touches a real person:
  * people: NEW accounts made per fixture, marked twice: e-mail ``qa-fixture-<id>-<n>@example.com`` (the sweep's key)
    and a phone in the fixed-code test ranges (+1 208 555 04xx-05xx, +91 90000 4xxxx); name "QA Fixture ...".
    Fixture delivery partners are in dispatch pool ``qa_fixture``, so realtime never offers them a real order.
  * kitchens: the seeded demo kitchens (owner's phone in the seed ranges). The partner fixtures sign in as that
    seed owner (a test account); only the fixture's own refresh family is revoked afterwards.
  * orders: always for a fixture customer, written straight to the table (no outbox event, so nobody is notified;
    no payment, so nothing is charged or refunded). Past "placed" a fixture delivery partner is assigned, so
    dispatch never pages a rider; the offer order has no pickup point, so realtime never dispatches it.
    Deadlines are past the 2-hour expiry, so the timeout sweeper never cancels (and notifies) for one.
  * restaurant-closed pauses the LAST demo kitchen (the others use the first) with paused_until, so it reopens by
    itself even if nothing cleans up.
Removal: DELETE uses the fixture's record (Redis); every POST and a 10-minute loop also remove any fixture account
older than EXPIRY (found by its e-mail marker in Postgres, so a lost Redis record still gets cleaned) and the
orders of fixture customers.
"""
import json
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import structlog
from sqlalchemy import delete as sa_delete
from sqlalchemy import and_, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.modules.catalog.models.menu import MenuItem
from core_api.modules.catalog.models.restaurant import Restaurant
from core_api.modules.identity.models.address import Address
from core_api.modules.identity.models.rider import RiderDocument, RiderProfile
from core_api.modules.identity.models.user import User
from core_api.modules.identity.service.redis_keys import refresh_families_key, refresh_family_key
from core_api.modules.identity.service.security import decode_token
from core_api.modules.identity.service.sessions import issue_tokens, revoke_all_sessions
from core_api.modules.orders.models.order import Order
from core_api.modules.orders.service.order import DEFAULT_ACCEPT_SECONDS, DEFAULT_UNPAID_MINUTES, FIXTURE_EMAIL_LIKE
from core_api.modules.orders.service.pin import delivery_pin
from shared.config import get_settings
from shared.redis import get_redis

logger = structlog.get_logger(__name__)

EXPIRY = timedelta(hours=2)
EMAIL_PREFIX = "qa-fixture-"
DEMO_PARTNER = "partner.demo."  # R87: the demo seed's partner (tools/seed/demo_data.py DEMO[key]["partner"])
EMAIL_DOMAIN = "example.com"  # settings.OTP_FIXED_CODE_EMAIL_DOMAINS: a test domain
assert FIXTURE_EMAIL_LIKE == f"{EMAIL_PREFIX}%@{EMAIL_DOMAIN}"  # the timeout sweeper knows fixture customers by it
POOL = "qa_fixture"
RECORD_TTL = int(timedelta(hours=3).total_seconds())
INDEX = "qa_fixtures:index"  # zset fixture_id -> created (unix seconds)
CLOSED = "qa_fixtures:closed"  # set of fixture ids that hold the closed kitchen paused
CLOSED_KITCHEN = "qa_fixtures:closed_kitchen"  # the kitchen they hold (id)

MARKETS = {
    "us": {"country": "US", "currency": "USD", "locale": "en-US", "prefix": "+12085550", "seed": ("+12085550",),
           "range": (400, 599), "digits": 3},
    "in": {"country": "IN", "currency": "INR", "locale": "en-IN", "prefix": "+91900004", "seed": ("+9190000",),
           "range": (0, 9999), "digits": 4},
}
SCHEMES = {"customer": "bhojango", "rider": "bhojango-rider", "partner": "bhojango-partner"}
ORDER_STATUSES = ("pending_payment", "placed", "accepted", "preparing", "ready", "picked_up", "delivered", "cancelled")


class FixtureError(Exception):
    """The fixture can't be made here (no demo kitchen, wrong country, ...): 409."""


@dataclass(frozen=True)
class Fixture:
    app: str
    screen: str  # the default screen id in the link (tools/mobile/screens.json)
    kind: str
    arg: Any = None


FIXTURES: dict[str, Fixture] = {
    "customer-signed-in": Fixture("customer", "home", "customer"),
    "cart-with-items": Fixture("customer", "bag", "cart"),
    "checkout": Fixture("customer", "checkout", "cart"),
    "empty-orders": Fixture("customer", "orders-empty", "customer"),
    "restaurant-closed": Fixture("customer", "restaurant-closed", "closed"),
    "payment-failed": Fixture("customer", "payment-failed", "order", "pending_payment"),
    "order-placed": Fixture("customer", "tracking-placed", "order", "placed"),
    "order-accepted": Fixture("customer", "tracking-accepted", "order", "accepted"),
    "order-preparing": Fixture("customer", "tracking-preparing", "order", "preparing"),
    "order-ready": Fixture("customer", "tracking-ready", "order", "ready"),
    "order-picked-up": Fixture("customer", "tracking-picked-up", "order", "picked_up"),
    "order-delivered": Fixture("customer", "tracking-delivered", "order", "delivered"),
    "order-cancelled": Fixture("customer", "tracking-cancelled", "order", "cancelled"),
    **{f"rider-onboarding-step-{n}": Fixture("rider", f"onboarding-step-{n}", "applicant", n) for n in range(1, 6)},
    "rider-signed-in": Fixture("rider", "drive", "rider"),
    "rider-online-with-offer": Fixture("rider", "drive-offer", "offer"),
    "rider-on-delivery": Fixture("rider", "drive-on-delivery", "delivery"),
    "partner-apply": Fixture("partner", "apply", "applicant_partner"),
    # R61: a partner mid-application (a kitchen pending approval of their own): the application screen's state
    "partner-applying": Fixture("partner", "apply", "applying_partner"),
    "partner-signed-in": Fixture("partner", "orders", "partner"),
    "partner-new-order": Fixture("partner", "orders-new", "partner_order"),
    # R83: the board with work on it (two orders cooking, one ready waiting for a delivery partner): the 7" tablet's columns
    "partner-board": Fixture("partner", "orders-board", "partner_board"),
    "partner-menu": Fixture("partner", "menu", "partner"),
}


def record_key(fixture_id: str) -> str:
    return f"qa_fixture:{fixture_id}"


def _now() -> datetime:
    return datetime.now(UTC)


class Builder:
    """Makes one fixture's rows and remembers them in ``rec`` (stored in Redis for DELETE)."""

    def __init__(self, db: AsyncSession, name: str, market: str) -> None:
        self.db = db
        self.m = MARKETS[market]
        self.fid = uuid.uuid4().hex
        self._opened = False
        self._pinned: set[uuid.UUID] = set()  # R62: kitchens this builder held on the simulator (kitchen())
        self.rec: dict[str, Any] = {"fixture_id": self.fid, "name": name, "market": market, "users": [],
                                    "orders": [], "families": [], "closed": None, "offer": None,
                                    "created_at": _now().isoformat()}
        self.ids: dict[str, str] = {}
        self.params: dict[str, str] = {}

    # ── people ────────────────────────────────────────────────────────────
    async def _free_phone(self) -> str:
        lo, hi = self.m["range"]
        for _ in range(40):
            phone = f"{self.m['prefix']}{secrets.randbelow(hi - lo + 1) + lo:0{self.m['digits']}d}"
            if (await self.db.execute(select(User.id).where(User.phone == phone))).first() is None:
                return phone
        raise FixtureError("no free test phone number in the fixture range (too many live fixtures)")

    async def person(self, role: str, first: str) -> User:
        n = len(self.rec["users"]) + 1
        user = User(email=f"{EMAIL_PREFIX}{self.fid[:16]}-{n}@{EMAIL_DOMAIN}", phone=await self._free_phone(),
                    full_name=f"QA Fixture {first}", role=role, is_active=True, is_verified=True,
                    is_phone_verified=True, country=self.m["country"], preferred_currency=self.m["currency"],
                    preferred_locale=self.m["locale"], dispatch_pool=POOL if role == "driver" else None)
        self.db.add(user)
        await self.db.flush()
        self.rec["users"].append(str(user.id))
        return user

    async def address(self, user: User, kitchen: Restaurant) -> Address:
        a = kitchen.address or {}
        addr = Address(user_id=user.id, label="Home", street="QA Fixture, 1 Test Street", city=a.get("city", ""),
                       state=a.get("state", ""), postal_code=a.get("zip", "") or a.get("postal_code", ""),
                       country=self.m["country"], lat=(kitchen.lat or 0) + ADDRESS_OFFSET, lng=(kitchen.lng or 0) + ADDRESS_OFFSET,
                       is_default=True)
        self.db.add(addr)
        await self.db.flush()
        return addr

    # ── kitchens ──────────────────────────────────────────────────────────
    async def kitchens(self) -> list[Restaurant]:
        """The seeded kitchens of this country the screens use: owned by a seed account (phone in the seed ranges). R87: the
        test partner's kitchens (the base seed's), not the demo partner's: those keep their real opening hours, so a
        customer on QA sees open, closed and opening-later restaurants as in a real city (always_open would run them
        around the clock)."""
        rows = (await self.db.execute(
            select(Restaurant).join(User, User.id == Restaurant.owner_id)
            .where(Restaurant.country == self.m["country"], Restaurant.status == "active",
                   Restaurant.is_active.is_(True), Restaurant.deleted_at.is_(None), Restaurant.is_test.is_(False),
                   User.phone.startswith(self.m["seed"][0]),
                   or_(User.email.is_(None), and_(User.email.not_like(f"{EMAIL_PREFIX}%"), User.email.not_like(f"{DEMO_PARTNER}%"))))
            .order_by(Restaurant.slug))).scalars().all()
        if len(rows) < 2:
            raise FixtureError(f"needs two seeded demo restaurants in {self.m['country']} (run the QA seed)")
        if not self._opened:
            await always_open(self.db, list(rows))
            self._opened = True
        return list(rows)

    async def closed_kitchen(self) -> Restaurant:
        """The kitchen restaurant-closed holds paused: the one already held, else the last open demo kitchen."""
        r = await get_redis()
        held = await r.get(CLOSED_KITCHEN)
        rows = await self.kitchens()
        k = next((x for x in rows if str(x.id) == held), None) or next((x for x in reversed(rows) if x.is_open), None)
        if k is None or k.id == (await self.kitchen()).id:
            raise FixtureError(f"needs two open seeded demo restaurants in {self.m['country']}")
        await r.set(CLOSED_KITCHEN, str(k.id), ex=int(EXPIRY.total_seconds()))
        return k

    async def kitchen(self) -> Restaurant:
        """The kitchen every other fixture uses: the first open demo kitchen that restaurant-closed doesn't hold."""
        held = await (await get_redis()).get(CLOSED_KITCHEN)
        k = next((x for x in await self.kitchens() if x.is_open and str(x.id) != held), None)
        if k is None:
            raise FixtureError(f"no open seeded demo restaurant in {self.m['country']}")
        if k.id not in self._pinned:  # R62: a partner tablet of another leg never takes it off the simulator (kitchen_live.pin_key)
            from shared import kitchen_live

            await kitchen_live.pin_to_simulator(k.id, int(EXPIRY.total_seconds()), await kitchen_live.redis_client())
            await kitchen_live.sim_beat([str(k.id)], await kitchen_live.redis_client())
            self._pinned.add(k.id)
        return k

    async def quiet_kitchen(self) -> Restaurant:
        """R61: the kitchen the partner screens run: an open demo kitchen no fixture order goes to (orders go to ``kitchen()``,
        restaurant-closed holds another), so a pending order of another run never covers the menu, payouts or help screens."""
        held = await (await get_redis()).get(CLOSED_KITCHEN)
        busy = (await self.kitchen()).id
        k = next((x for x in await self.kitchens() if x.is_open and str(x.id) != held and x.id != busy), None)
        return k or await self.kitchen()

    async def order_kitchen(self) -> Restaurant:
        """R62: the kitchen partner-new-order runs as its tablet: neither the customers' (``kitchen()``: a tablet that ran it and
        then closed left it "Not taking orders right now" on the customer's bag) nor the quiet one the other partner screens run.
        Fewer demo kitchens than that: the customers' one, as before."""
        held = await (await get_redis()).get(CLOSED_KITCHEN)
        taken = {(await self.kitchen()).id, (await self.quiet_kitchen()).id}
        k = next((x for x in await self.kitchens() if x.is_open and str(x.id) != held and x.id not in taken), None)
        return k or await self.kitchen()

    async def applying_kitchen(self, owner: User) -> Restaurant:
        """R61: a kitchen of this fixture account, pending approval, in the demo kitchen's city (removed with the account)."""
        from core_api.modules.catalog.service.applications import open_kitchen
        from core_api.modules.markets.models import City, Country, Region

        demo = await self.kitchen()
        row = (await self.db.execute(select(City, Region, Country).join(Region, Region.id == City.region_id)
                                     .join(Country, Country.id == City.country_id)
                                     .where(City.name == demo.city, Country.code == self.m["country"]).limit(1))).first()
        if row is None:
            raise FixtureError(f"no city row for the demo restaurant in {self.m['country']}")
        return await open_kitchen(self.db, owner.id, "QA Fixture Restaurant", row[0], row[1], row[2])

    async def items(self, kitchen: Restaurant, n: int = 2, reach_minimum: bool = False) -> list[MenuItem]:
        """``n`` dishes in menu order; with ``reach_minimum`` (R62: the bag and checkout), more until they reach the kitchen's
        minimum order, so Pay is enabled and the capture shows the whole bill (two dishes at Rs 120 sat under a Rs 149 minimum)."""
        rows = list((await self.db.execute(
            select(MenuItem).where(MenuItem.restaurant_id == kitchen.id, MenuItem.is_available.is_(True))
            .order_by(MenuItem.sort_order, MenuItem.name).limit(50))).scalars().all())
        if not rows:
            raise FixtureError(f"demo restaurant {kitchen.slug} has no available dishes")
        picked = rows[:n]
        if reach_minimum:
            minimum = Decimal(kitchen.minimum_order_amount or 0)
            for d in sorted(rows[n:], key=lambda x: Decimal(x.price), reverse=True):
                if sum((Decimal(x.price) for x in picked), Decimal(0)) >= minimum:
                    break
                picked.append(d)
            if sum((Decimal(x.price) for x in picked), Decimal(0)) < minimum:
                raise FixtureError(f"demo restaurant {kitchen.slug}: its dishes never reach its minimum order")
        return picked

    # ── orders ────────────────────────────────────────────────────────────
    async def city(self, kitchen: Restaurant) -> str | None:
        """The kitchen's city code (IN-TG-HYD), as a quote sets orders.market_city."""
        from core_api.modules.markets.models import City

        return (await self.db.execute(select(City.code).where(City.name.ilike(kitchen.city or "")).limit(1))).scalar()

    async def order(self, customer: User, kitchen: Restaurant, st: str, rider: User | None = None,
                    pickup_point: bool = True) -> Order:
        if st not in ORDER_STATUSES:
            raise FixtureError(f"unknown status {st}")
        now = _now()
        dishes = await self.items(kitchen)
        lines = [{"menu_item_id": str(d.id), "name": d.name, "quantity": 1, "unit_price": float(d.price),
                  "total": float(d.price), "options": []} for d in dishes]
        subtotal = sum((Decimal(d.price) for d in dishes), Decimal(0))
        fee = Decimal("2.99") if self.m["country"] == "US" else Decimal("30")
        tip = Decimal("2.00") if self.m["country"] == "US" else Decimal("20")
        steps = ["pending_payment", "placed", "accepted", "preparing", "ready", "picked_up", "delivered"]
        reached = steps[: steps.index(st) + 1] if st in steps else ["pending_payment", "placed"]
        start = now - timedelta(minutes=4 * len(reached))
        history = [{"status": s, "at": (start + timedelta(minutes=4 * i)).isoformat(), "by": "system"}
                   for i, s in enumerate(reached)]
        if st == "cancelled":
            history.append({"status": "cancelled", "at": now.isoformat(), "by": "restaurant"})
        addr = await self.address(customer, kitchen)
        assigned = rider is not None and st not in ("pending_payment", "placed", "cancelled")
        order = Order(
            customer_id=customer.id, restaurant_id=kitchen.id, restaurant_name=kitchen.name,
            driver_id=rider.id if assigned else None, items=lines, status=st, market_city=await self.city(kitchen),
            # R80: the real deadlines (a tablet signed in to this demo kitchen counts down from about 3:00); the timeout
            # sweeper skips fixture customers' orders (orders/service/order.py FIXTURE_EMAIL_LIKE), so they still last the run.
            payment_due_at=now + timedelta(minutes=DEFAULT_UNPAID_MINUTES) if st == "pending_payment" else start + timedelta(minutes=10),
            accept_due_at=now + timedelta(seconds=DEFAULT_ACCEPT_SECONDS) if st == "placed" else None,
            placed_at=None if st == "pending_payment" else start + timedelta(minutes=4),
            rider_assigned_at=now - timedelta(minutes=2) if assigned else None,
            picked_up_at=now - timedelta(minutes=1) if st in ("picked_up", "delivered") else None,
            delivery_pin=delivery_pin(),
            delivery_proof={"method": "pin", "at": now.isoformat()} if st == "delivered" else None,
            pickup_lat=kitchen.lat if pickup_point else None, pickup_lng=kitchen.lng if pickup_point else None,
            delivery_lat=addr.lat, delivery_lng=addr.lng, subtotal=subtotal, delivery_fee=fee, taxes=Decimal(0),
            tip=tip, discount=Decimal(0), total=subtotal + fee + tip, currency=self.m["currency"],
            restaurant_payout=subtotal, estimated_prep_minutes=20,
            restaurant_accepted_at=now - timedelta(minutes=8) if st in steps[2:] else None,
            actual_ready_at=now - timedelta(minutes=3) if st in steps[4:] else None,
            status_history=history,
            delivery_address={"street": addr.street, "city": addr.city, "state": addr.state, "zip": addr.postal_code,
                              "country": addr.country, "lat": addr.lat, "lng": addr.lng},
            estimated_delivery_time=now + timedelta(minutes=25),
            actual_delivery_time=now if st == "delivered" else None,
            payment_method="card", payment_intent_id=None,
            cancelled_at=now if st == "cancelled" else None, cancelled_by="restaurant" if st == "cancelled" else None,
            cancellation_reason="restaurant_declined" if st == "cancelled" else None,
        )
        self.db.add(order)
        await self.db.flush()
        self.rec["orders"].append(str(order.id))
        return order

    # ── delivery partners ─────────────────────────────────────────────────
    async def rider(self, step: int = 6) -> User:
        """A delivery partner at onboarding step ``step`` (1-5: that step is the next to do; 6 = approved)."""
        from datetime import date

        from core_api.modules.finance.models import PayoutAccount

        user = await self.person("driver", "Rider")
        self.db.add(RiderProfile(user_id=user.id, date_of_birth=date(1995, 5, 17), vehicle="bike"))
        docs: dict[str, str] = {}
        payout: str | None = None
        if step >= 2:
            docs["licence"] = "submitted" if step == 2 else "approved"
        if step >= 3:
            payout = "pending" if step == 3 else "active"
        if step >= 4:
            docs["insurance"] = "submitted" if step == 4 else "approved"
        if step >= 5:
            docs["background_check"] = "submitted" if step == 5 else "approved"
        for kind, st in docs.items():
            self.db.add(RiderDocument(rider_id=user.id, kind=kind, status=st, file_key=None))
        if payout:
            self.db.add(PayoutAccount(payee_type="rider", payee_id=user.id, provider="fake",
                                      external_id=f"qa_fixture_{self.fid[:16]}", status=payout,
                                      country=self.m["country"], details_submitted=payout == "active",
                                      payouts_enabled=payout == "active"))
        await self.db.flush()
        return user

    async def tokens(self, user: User, keep_user: bool = False) -> dict[str, str]:
        out = await issue_tokens(self.db, user)
        if keep_user:  # a seed account: revoke only this session on DELETE
            fam = decode_token(out.refresh_token).get("fam")
            self.rec["families"].append([str(user.id), fam])
        return {"access_token": out.access_token, "refresh_token": out.refresh_token}


# ── R62: the demo kitchens the screens use are open around the clock on QA (test data, never a production seed) ──
async def always_open(db: AsyncSession, kitchens: list[Restaurant]) -> None:
    """Every day 00:00-00:00 (a range that ends at its start runs 24 h), open day overrides around today (a closed day of the
    seed is opened), their cities delivering around the clock (as the test suite's conftest.open_all_day), and their tablets
    played by the simulator with no tablet record left to overrule it (shared/kitchen_live, 60 s a beat: every fixture beats again). Only behind the QA fixture
    router (main.ALLOWED_ENVS); refused anywhere called production."""
    from datetime import date as date_, time as time_

    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from core_api.modules.catalog.models.options import StoreHours, StoreHoursOverride
    from core_api.modules.markets.models import City
    from shared import kitchen_live

    if get_settings().APP_ENV.strip().lower() in ("production", "prod", "staging"):
        raise FixtureError("demo restaurants are opened around the clock only on QA")
    midnight = time_(0, 0)
    ids = [k.id for k in kitchens]
    await db.execute(sa_delete(StoreHours).where(StoreHours.restaurant_id.in_(ids)))
    db.add_all([StoreHours(restaurant_id=i, weekday=d, opens=midnight, closes=midnight) for i in ids for d in range(7)])
    today = date_.today()
    for i in ids:
        for offset in range(-1, 3):
            stmt = pg_insert(StoreHoursOverride).values(id=uuid.uuid4(), restaurant_id=i, day=today + timedelta(days=offset),
                                                        closed=False, opens=midnight, closes=midnight, note="QA: open all day")
            await db.execute(stmt.on_conflict_do_update(index_elements=["restaurant_id", "day"],
                                                        set_={"closed": False, "opens": midnight, "closes": midnight}))
    cities = {k.city for k in kitchens if k.city}
    if cities:
        await db.execute(update(City).where(City.name.in_(cities), City.service_hours.is_not(None))
                         .values(service_hours={"open": "00:00", "close": "00:00"}))
    await db.flush()
    r = await kitchen_live.redis_client()  # the heartbeats' own Redis (KITCHEN_LIVE_REDIS_URL), as every service reads them
    # R62: a tablet seen in the last 12 h governs alone (kitchen_live._read): the partner screens run these kitchens as their
    # tablet, and when that app closed the kitchen went silent ("Not taking orders right now" on the customer's bag). Their
    # tablet records go, so the simulator's beat counts; a partner screen running one beats again while it is open.
    await r.delete(*[k for i in ids for k in (kitchen_live.tablet_key(i), kitchen_live.gap_key(i), kitchen_live.fetch_key(i),
                                              kitchen_live.stuck_key(i))])
    await kitchen_live.sim_beat([str(i) for i in ids], r)


async def _seed_owner(b: Builder, kitchen: Restaurant) -> User:
    owner = await b.db.get(User, kitchen.owner_id)
    if owner is None or not owner.phone or not owner.phone.startswith(b.m["seed"][0]):
        raise FixtureError("the demo restaurant's owner is not a seed account")
    return owner


async def create(db: AsyncSession, name: str, market: str) -> dict:
    f = FIXTURES[name]
    own = (get_settings().deployment_country or "").upper()
    if own and own != MARKETS[market]["country"]:
        raise FixtureError(f"this deployment serves {own}; ask the {market.upper()} deployment")
    b = Builder(db, name, market)
    signed_in: User
    keep = False
    if f.kind == "customer":
        signed_in = await b.person("customer", "Customer")
    elif f.kind == "cart":
        k = await b.kitchen()
        signed_in = await b.person("customer", "Customer")
        await b.address(signed_in, k)
        dishes = await b.items(k, reach_minimum=True)
        b.ids.update(restaurant_id=str(k.id), menu_item_ids=",".join(str(d.id) for d in dishes))
        # R62: a tip, so the bill shows every line (food, delivery, fees, tax, tip)
        b.params.update(restaurant=str(k.id), items=",".join(str(d.id) for d in dishes), tip="3" if b.m["country"] == "US" else "20")
    elif f.kind == "closed":
        k = await b.closed_kitchen()
        k.is_open = False
        k.paused_until = _now() + EXPIRY
        b.rec["closed"] = str(k.id)
        signed_in = await b.person("customer", "Customer")
        b.ids["restaurant_id"] = str(k.id)
        b.params["id"] = str(k.id)
    elif f.kind == "order":
        k = await b.kitchen()
        signed_in = await b.person("customer", "Customer")
        rider = await b.rider() if f.arg not in ("pending_payment", "placed", "cancelled") else None
        o = await b.order(signed_in, k, f.arg, rider)
        if rider and f.arg in PARTNER_AT:
            await _partner_fix(rider, k, f.arg)  # R67: the tracking map shows the partner where they are, and the route
            b.rec.setdefault("fixes", []).append(str(rider.id))
        b.ids.update(order_id=str(o.id), restaurant_id=str(k.id), **({"rider_id": str(rider.id)} if rider else {}))
        b.params["id"] = str(o.id)
    elif f.kind == "applicant":
        signed_in = await b.rider(step=f.arg)
    elif f.kind == "rider":
        signed_in = await b.rider()
    elif f.kind == "delivery":
        k = await b.kitchen()
        signed_in = await b.rider()
        customer = await b.person("customer", "Customer")
        o = await b.order(customer, k, "picked_up", signed_in)
        await _busy(signed_in, o)
        b.rec["offer"] = {"rider": str(signed_in.id), "order": str(o.id)}
        b.ids.update(order_id=str(o.id), restaurant_id=str(k.id))
        b.params["id"] = str(o.id)
    elif f.kind == "offer":
        k = await b.kitchen()
        signed_in = await b.rider()
        customer = await b.person("customer", "Customer")
        o = await b.order(customer, k, "ready", None, pickup_point=False)  # no pickup point: never dispatched
        await _offer(signed_in, o, k, b.m)
        b.rec["offer"] = {"rider": str(signed_in.id), "order": str(o.id)}
        b.ids.update(order_id=str(o.id), restaurant_id=str(k.id))
        b.params["id"] = str(o.id)
    elif f.kind == "applicant_partner":
        signed_in = await b.person("customer", "Applicant")  # a fresh customer account: may open Apply
    elif f.kind == "applying_partner":
        signed_in = await b.person("restaurant_owner", "Applicant")
        k = await b.applying_kitchen(signed_in)
        b.ids["restaurant_id"] = str(k.id)
    elif f.kind in ("partner", "partner_order", "partner_board"):
        # R61: a new order is shown in a kitchen of its own (R62: order_kitchen, never the customers'); every other partner screen runs a quiet kitchen, and the
        # link names it (the seed owner runs all demo kitchens: the app opened whichever it had last)
        k = await b.order_kitchen() if f.kind in ("partner_order", "partner_board") else await b.quiet_kitchen()
        signed_in = await _seed_owner(b, k)
        keep = True
        b.ids["restaurant_id"] = str(k.id)
        b.params["restaurant"] = str(k.id)
        if f.kind == "partner_order":
            customer = await b.person("customer", "Customer")
            o = await b.order(customer, k, "placed")
            b.ids["order_id"] = str(o.id)
            b.params["id"] = str(o.id)
        elif f.kind == "partner_board":
            # one customer each (a customer's address is made with the order, and only one may be the default)
            made = [await b.order(await b.person("customer", who), k, st, None, pickup_point=False)  # no pickup point: never dispatched
                    for who, st in (("Customer", "preparing"), ("Diner", "preparing"), ("Guest", "ready"))]
            b.ids["order_id"] = b.params["id"] = str(made[0].id)
    else:  # pragma: no cover - FIXTURES and this switch are one list
        raise FixtureError(f"no builder for {name}")
    b.ids["user_id"] = str(signed_in.id)
    tokens = await b.tokens(signed_in, keep_user=keep)
    await _save(b.rec)
    query = {"screen": f.screen, "token": tokens["access_token"], "refresh": tokens["refresh_token"], "net": "online",
             "country": b.m["country"], **b.params}
    logger.info("qa_fixture_created", fixture=name, fixture_id=b.fid, market=market)
    return {"fixture_id": b.fid, "app": f.app, "screen": f.screen, **tokens,
            "link": f"{SCHEMES[f.app]}://qa/open?{urlencode(query)}", "ids": b.ids}


# ── realtime state (the rider's offer / current delivery), Redis keys as realtime/app/services/dispatch.py ──
def realtime_redis_url(redis_url: str, explicit: str = "") -> str:
    """Realtime keeps rider state in its own Redis database, not core_api's (R61: the fixture wrote the offer to core_api's, so the
    rider app never saw it and the delivery was freed as stale). REALTIME_REDIS_URL, else the database three above this one's
    (the QA server: core 0/1, realtime 3/4; docker compose: 0 and 3). Past Redis's 16 databases (CI runs every service on
    database 15) realtime shares this one."""
    if explicit:
        return explicit
    base, sep, db = redis_url.rpartition("/")
    if not (sep and db.isdigit()) or int(db) + 3 > 15:
        return redis_url
    return f"{base}/{int(db) + 3}"


_rt: Any = None
_rt_loop: Any = None


async def get_realtime_redis():  # type: ignore[no-untyped-def]
    """Realtime's Redis database. The same database as core_api's (CI) is the shared client; another one gets its own client,
    made again on a new event loop (a client from a finished loop failed the next test: "attached to a different loop")."""
    import asyncio

    global _rt, _rt_loop
    s = get_settings()
    url = realtime_redis_url(s.REDIS_URL, s.REALTIME_REDIS_URL)
    if url == s.REDIS_URL:
        return await get_redis()
    loop = asyncio.get_running_loop()
    if _rt is None or _rt_loop is not loop:
        from redis.asyncio import Redis

        _rt, _rt_loop = Redis.from_url(url, password=s.REDIS_PASSWORD or None, decode_responses=True), loop
    return _rt


async def _offer(rider: User, order: Order, kitchen: Restaurant, m: dict) -> None:
    r = await get_realtime_redis()
    expires = _now() + timedelta(minutes=10)
    offer = {"order_id": str(order.id), "rider_id": str(rider.id), "expires_at": expires.isoformat(),
             "expires_in": 600, "distance_km": 1.2, "restaurant_name": kitchen.name,
             "pickup": [kitchen.lat, kitchen.lng], "dropoff": [order.delivery_lat, order.delivery_lng], "eta": None,
             "code": str(order.id)[:4].upper(), "currency": m["currency"], "rider_pay": "6.50" if m["country"] == "US"
             else "65.00", "tip": str(order.tip), "items_count": len(order.items), "bags": 1, "ready_in_minutes": 0,
             "drop_area": None, "distance_unit": "mi" if m["country"] == "US" else "km", "trip_km": 2.4}
    ttl = int(EXPIRY.total_seconds())
    await r.set(f"offer:{order.id}", json.dumps(offer), ex=ttl)
    await r.hset(f"rider:{rider.id}:state", mapping={"status": "offered", "order_id": str(order.id)})
    await r.expire(f"rider:{rider.id}:state", ttl)


# R67: where a tracked order's delivery partner is, as a fraction of the way from the kitchen to the drop-off (the drop-off is
# the fixture address, 0.004 deg north-east of the kitchen): coming to the kitchen from the far side before pickup (negative),
# at its door when the food is ready, 40% of the way home after pickup.
PARTNER_AT = {"accepted": -1.5, "preparing": -1.0, "ready": -0.25, "picked_up": 0.4}
ADDRESS_OFFSET = 0.004


async def _partner_fix(rider: User, kitchen: Restaurant, status: str) -> None:
    """The partner's last fix in realtime's Redis (dispatch.loc_key / update_location's shape), so the tracking snapshot has it."""
    r = await get_realtime_redis()
    k = PARTNER_AT[status] * ADDRESS_OFFSET
    fix = {"driver_id": str(rider.id), "lat": (kitchen.lat or 0) + k, "lng": (kitchen.lng or 0) + k, "timestamp": _now().isoformat()}
    await r.set(f"driver:{rider.id}:location", json.dumps(fix), ex=int(EXPIRY.total_seconds()))


async def _busy(rider: User, order: Order) -> None:
    r = await get_realtime_redis()
    await r.hset(f"rider:{rider.id}:state", mapping={"status": "busy", "order_id": str(order.id)})
    await r.expire(f"rider:{rider.id}:state", int(EXPIRY.total_seconds()))


async def _save(rec: dict) -> None:
    r = await get_redis()
    await r.set(record_key(rec["fixture_id"]), json.dumps(rec), ex=RECORD_TTL)
    await r.zadd(INDEX, {rec["fixture_id"]: _now().timestamp()})
    if rec.get("closed"):
        await r.sadd(CLOSED, rec["fixture_id"])


# ── removal ───────────────────────────────────────────────────────────────
async def _remove_people(db: AsyncSession, user_ids: list[uuid.UUID]) -> dict[str, int]:
    """Delete fixture accounts and everything of theirs: their orders (as customer) and the rows hanging off those,
    their payout accounts and legal acceptances; the rest cascades from users. Only ever called with fixture
    accounts (the e-mail marker is checked again here)."""
    if not user_ids:
        return {"users": 0, "orders": 0}
    ids = list((await db.execute(select(User.id).where(
        User.id.in_(user_ids), User.email.like(f"{EMAIL_PREFIX}%@{EMAIL_DOMAIN}")))).scalars())
    if not ids:
        return {"users": 0, "orders": 0}
    order_ids = list((await db.execute(select(Order.id).where(Order.customer_id.in_(ids)))).scalars())
    if order_ids:
        for table in ("reviews", "payment_intents", "order_pricing_snapshots"):
            await db.execute(text(f"DELETE FROM {table} WHERE order_id = ANY(:ids)"), {"ids": order_ids})  # noqa: S608 - fixed names
        await db.execute(sa_delete(Order).where(Order.id.in_(order_ids)))
    await db.execute(text("DELETE FROM payout_accounts WHERE payee_id = ANY(:ids)"), {"ids": ids})
    # R61: kitchens a fixture account applied with (never a seeded one: owned by a fixture account); their rows cascade
    await db.execute(sa_delete(Restaurant).where(Restaurant.owner_id.in_(ids)))
    await db.execute(text("DELETE FROM legal_acceptances WHERE user_id = ANY(:ids)"), {"ids": ids})
    await db.execute(sa_delete(User).where(User.id.in_(ids)))
    for uid in ids:
        await revoke_all_sessions(str(uid))
    return {"users": len(ids), "orders": len(order_ids)}


async def _remove_record(db: AsyncSession, rec: dict) -> dict[str, int]:
    r = await get_redis()
    removed = await _remove_people(db, [uuid.UUID(u) for u in rec.get("users", [])])
    for uid, fam in rec.get("families", []):
        if fam:
            await r.delete(refresh_family_key(uid, fam))
            await r.srem(refresh_families_key(uid), fam)
    if rec.get("offer"):
        o = rec["offer"]
        rt = await get_realtime_redis()
        await rt.delete(f"offer:{o['order']}", f"rider:{o['rider']}:state", f"rider:{o['rider']}:offer_lock")
    if rec.get("fixes"):
        rt = await get_realtime_redis()
        await rt.delete(*[f"driver:{u}:location" for u in rec["fixes"]])
    if rec.get("closed"):
        await r.srem(CLOSED, rec["fixture_id"])
        if not await r.scard(CLOSED):  # the last fixture holding it closed: open it again (if still our pause)
            await db.execute(update(Restaurant).where(Restaurant.id == uuid.UUID(rec["closed"]),
                                                      Restaurant.paused_until.is_not(None))
                             .values(is_open=True, paused_until=None))
            await r.delete(CLOSED_KITCHEN)
    await r.delete(record_key(rec["fixture_id"]))
    await r.zrem(INDEX, rec["fixture_id"])
    return removed


async def delete(db: AsyncSession, fixture_id: str) -> dict[str, int] | None:
    if not fixture_id.isalnum() or len(fixture_id) != 32:
        return None
    raw = await (await get_redis()).get(record_key(fixture_id))
    if raw is None:
        return None
    removed = await _remove_record(db, json.loads(raw))
    logger.info("qa_fixture_deleted", fixture_id=fixture_id, **removed)
    return removed


async def cleanup_expired(db: AsyncSession, now: datetime | None = None) -> dict[str, int]:
    """Everything fixtures made more than EXPIRY ago: records first, then any fixture account left in Postgres."""
    now = now or _now()
    cutoff = now - EXPIRY
    r = await get_redis()
    records = 0
    for fid in await r.zrangebyscore(INDEX, 0, cutoff.timestamp()):
        raw = await r.get(record_key(fid))
        if raw:
            await _remove_record(db, json.loads(raw))
            records += 1
        else:
            await r.zrem(INDEX, fid)
            await r.srem(CLOSED, fid)
    stale = list((await db.execute(select(User.id).where(
        User.email.like(f"{EMAIL_PREFIX}%@{EMAIL_DOMAIN}"), User.created_at < cutoff))).scalars())
    removed = await _remove_people(db, stale)
    if records or removed["users"]:
        logger.info("qa_fixtures_expired", records=records, **removed)
    return {"records": records, **removed}
