"""Rule templates (docs/specs/01-structure.md, section 3).

Admins never write formulas: each rule picks a template and fills in its
parameters, which are validated by the template's model below. Amounts are in
the country's currency (major units, e.g. 35.00 = ₹35), percentages are 0-100,
times are local HH:MM, distances use the country's unit (km or mi).

A *slot* is what rules compete for: for each slot the resolver takes the most
specific active rule. Delivery fee has one slot (one fee per order, whichever
template). Every other template is its own slot, and a rule may add a ``key``
when several of the same template apply together (e.g. GST on food and GST
on fees).
"""
import re
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
Money = Decimal
Pct = Field(ge=0, le=100)


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _hhmm(v: str) -> str:
    if not HHMM.match(v):
        raise ValueError("Use 24-hour HH:MM")
    return v


class TimeWindow(_P):
    start: str = Field(examples=["19:00"])
    end: str = Field(examples=["21:30"], description="May be after midnight (wraps)")
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(
        default_factory=lambda: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    )
    @field_validator("start", "end")
    @classmethod
    def hhmm(cls, v: str) -> str:
        return _hhmm(v)


# ── Delivery fee ──────────────────────────────────────────────────────────────

class DeliveryFlat(_P):
    amount: Money = Field(ge=0)


class Slab(_P):
    up_to: Decimal = Field(gt=0, description="Distance up to and including this many km/mi")
    fee: Money = Field(ge=0)


class DeliveryDistanceSlabs(_P):
    slabs: list[Slab] = Field(min_length=1)
    beyond_per_unit: Money | None = Field(default=None, ge=0, description="Per km/mi past the last slab; None = not delivered")

    @model_validator(mode="after")
    def ascending(self) -> "DeliveryDistanceSlabs":
        ups = [s.up_to for s in self.slabs]
        if ups != sorted(ups) or len(set(ups)) != len(ups):
            raise ValueError("Slabs must go up in distance, without repeats")
        return self


class DeliveryFreeAbove(_P):
    min_subtotal: Money = Field(gt=0, description="Free delivery at or above this food subtotal")
    otherwise: Money = Field(ge=0, description="Fee below the threshold")


class DeliveryBasePerDistance(_P):
    """R30: base + per km/mi from the restaurant to the customer (the country's unit: per mile in the
    USA, per km in India). The whole fee goes to the delivery partner."""

    base: Money = Field(ge=0)
    per_unit: Money = Field(ge=0, description="Per km/mi from the restaurant to the customer")


class DeliveryTierBase(_P):
    tiers: dict[str, Money] = Field(min_length=1, examples=[{"A": 25, "B": 30, "C": 40}])
    default_tier: str

    @model_validator(mode="after")
    def tier_known(self) -> "DeliveryTierBase":
        if self.default_tier not in self.tiers:
            raise ValueError("default_tier must be one of the tiers")
        return self


# ── Other customer fees ───────────────────────────────────────────────────────

class ServiceFee(_P):
    percent: Decimal = Pct
    min: Money = Field(ge=0)
    max: Money = Field(ge=0)
    base: Literal["food_subtotal", "after_promotions"] = "food_subtotal"

    @model_validator(mode="after")
    def bounds(self) -> "ServiceFee":
        if self.max < self.min:
            raise ValueError("max must be at least min")
        return self


class SmallOrderFee(_P):
    below: Money = Field(gt=0, description="Charged when the food subtotal is below this")
    fee: Money = Field(ge=0)


class PackagingLevy(_P):
    amount: Money = Field(ge=0, description="Per order")


class SurgeLevy(_P):
    windows: list[TimeWindow] = Field(min_length=1)
    amount: Money = Field(ge=0)


class LateNightFee(_P):
    window: TimeWindow
    amount: Money = Field(ge=0)


# ── Tax ───────────────────────────────────────────────────────────────────────

TaxLine = Literal["food", "packaging", "delivery_fee", "platform_fee", "service_fee", "small_order_fee", "surge", "late_night_fee"]


class TaxRateOnLines(_P):
    label: str = Field(min_length=2, examples=["GST on food"])
    rate_percent: Decimal = Pct
    target_lines: list[TaxLine] = Field(min_length=1)
    collected_by: Literal["platform", "restaurant"] = "platform"
    inclusive: bool = False
    after_promotions: bool = Field(default=True, description="A discount the restaurant funds reduces the tax base")
    # R16: who funds a discount decides whether it lowers the tax base. India's default: a discount the
    # platform funds does NOT (5% GST on the food before it). Until a CA confirms, admin says so.
    platform_discounts_reduce_base: bool = Field(default=True, description="A discount the platform funds reduces the tax base")
    ca_confirmed: bool = Field(default=False, description="Checked with a chartered accountant (admin warns until it is)")


class TaxExternal(_P):
    """US: rates come from Stripe Tax per order (P9)."""

    provider: Literal["stripe_tax"] = "stripe_tax"
    collected_by: Literal["platform"] = "platform"
    # R33: which bill lines are taxable where this rule applies (set per state: Idaho taxes the food and the
    # platform fee, a service charge, but not a separately stated delivery fee; tips are never a bill line here).
    # Unset: every line is sent and the provider decides by its tax code. Lines not listed are sent as non-taxable.
    taxable_lines: list[TaxLine] | None = Field(default=None, examples=[["food", "platform_fee"]])


# ── Fee model v2 (R29): platform fee, its minimum, the card fee estimate ───────
# Each is its own slot, so each inherits on its own: Country -> State -> City -> Restaurant,
# the most specific published, in-date rule wins; a level with no rule inherits.

class FeePlatformPct(_P):
    """The platform fee the customer pays: this percentage of the food subtotal (food only: not
    delivery, tax or tip). Goes to BhojanGo."""

    percent: Decimal = Pct


class FeePickupPlatformPct(_P):
    """R32: the platform fee on a pickup order: this percentage of the food subtotal (the same minimum as
    delivery, fee:min_platform_fee). Goes to BhojanGo."""

    percent: Decimal = Pct


class GstOfferBase(_P):
    """R32 (India): do offers BhojanGo funds lower the base GST is charged on? Off by default: GST is on the
    price before the platform's offer (R16). Overrides the tax rules' own platform_discounts_reduce_base."""

    platform_offers_reduce_base: bool = False


class FeeMinPlatform(_P):
    """The smallest platform fee charged (e.g. 0.99: food 6.00 at 10% is 0.60, so 0.99)."""

    amount: Money = Field(ge=0)


class MethodFee(_P):
    percent: Decimal = Field(ge=0, le=10)
    fixed: Money = Field(default=Decimal(0), ge=0)


PAY_METHODS = ("card", "upi", "wallet", "net_banking")  # cash: never a fee


class FeeCardEstimate(_P):
    """The payment processing fee estimate per payment method (R30), percent + fixed of what the customer
    is charged (the whole charge, tip included; R40), deducted from the restaurant's payout. A method left out uses the card rate;
    cash has no fee. In production the gateway's actual fee for the payment (webhook) replaces it; local
    and QA keep the estimate. The R29 shape ``{percent, fixed}`` still reads as the card rate."""

    card: MethodFee
    upi: MethodFee | None = None
    wallet: MethodFee | None = None
    net_banking: MethodFee | None = None

    @model_validator(mode="before")
    @classmethod
    def single_rate(cls, v: Any) -> Any:
        if isinstance(v, dict) and "percent" in v and "card" not in v:
            return {"card": {"percent": v["percent"], "fixed": v.get("fixed", 0)}}
        return v


# ── Commission ────────────────────────────────────────────────────────────────

class CommissionByTier(_P):
    tiers: dict[str, Decimal] = Field(min_length=1, examples=[{"A": 18, "B": 15, "C": 12}])
    default_tier: str
    base: Literal["food_subtotal"] = "food_subtotal"

    @model_validator(mode="after")
    def tier_known(self) -> "CommissionByTier":
        if self.default_tier not in self.tiers:
            raise ValueError("default_tier must be one of the tiers")
        if any(not (0 <= v <= 100) for v in self.tiers.values()):
            raise ValueError("Commission is a percentage between 0 and 100")
        return self


class CommissionPercent(_P):
    """One percentage of the food subtotal, whatever the restaurant's tier
    (typically a restaurant's or a city's own deal)."""

    percent: Decimal = Field(ge=0, le=100)
    base: Literal["food_subtotal"] = "food_subtotal"


class CommissionFlat(_P):
    amount: Money = Field(ge=0, description="Per order, on top of the percentage")


class PayoutSchedule(_P):
    frequency: Literal["weekly", "biweekly"] = "weekly"
    day: Literal["mon", "tue", "wed", "thu", "fri"] = "mon"
    hold_days: int = Field(default=2, ge=0, le=14)


# ── Rider pay ─────────────────────────────────────────────────────────────────

class RiderBaseDistanceWait(_P):
    base: Money = Field(ge=0)
    per_unit: Money = Field(ge=0, description="Per km/mi, restaurant to customer")
    per_wait_minute: Money = Field(default=Decimal("0"), ge=0)
    free_wait_minutes: int = Field(default=5, ge=0)


class RiderHourlyFloor(_P):
    per_active_hour: Money = Field(gt=0, description="Weekly top-up so active hours earn at least this")


class RiderBatchBonus(_P):
    per_extra_order: Money = Field(ge=0)


class RiderPeakBonus(_P):
    windows: list[TimeWindow] = Field(min_length=1)
    per_order: Money = Field(ge=0)


# ── Business rules ────────────────────────────────────────────────────────────

class AcceptTimeout(_P):
    seconds: int = Field(ge=30, le=1800)


class UnpaidAutoCancel(_P):
    minutes: int = Field(ge=1, le=120)


class CancelWindow(_P):
    minutes: int = Field(ge=0, le=60, description="Customer can cancel free of charge this long after placing")


class RefundWindow(_P):
    hours: int = Field(ge=1, le=720)


class CodLimit(_P):
    max_amount: Money = Field(ge=0, description="0 = cash on delivery off")


class TipPresets(_P):
    amounts: list[Money] = Field(min_length=1, max_length=5)
    default_index: int | None = Field(default=None, ge=0)


class MaxRadius(_P):
    distance: Decimal = Field(gt=0, description="km/mi from restaurant to customer")


class DispatchOfferTimeout(_P):
    seconds: int = Field(ge=10, le=120)


class DispatchOfferExclusion(_P):
    """R28: how long a delivery partner who passed on an order, or let its offer time out, isn't
    offered that same order again (other orders: at once). At most 2 minutes; 0 means at once."""

    seconds: int = Field(ge=0, le=120)


class NoPartnerAlert(_P):
    """R28: an order still without a delivery partner this many minutes after it started looking
    alerts admin Operations, and the customer is told (with a later arrival time)."""

    minutes: int = Field(ge=1, le=60)


class Batching(_P):
    """Task 43: one rider carries two orders from the same kitchen. The batch
    engine always runs in shadow (it only logs what it would do); ``live`` lets
    riders in this city be offered pairs. Off unless a city turns it on."""

    live: bool = False


class SupportRefundLimit(_P):
    """The most a support agent may refund on one order (P12); above it, a
    city ops, country manager or finance admin does it."""

    max_per_order: Money = Field(ge=0)


class MethodFee(_P):
    percent: Decimal = Field(ge=0, le=10, description="Of the amount charged")
    fixed: Money = Field(default=Decimal(0), ge=0, description="Per charge")


class CommissionTax(_P):
    """Tax on the platform's commission (R16): India 18% GST, deducted from the kitchen's payout
    and owed by the platform (the commission tax invoice to the kitchen); US 0%."""

    label: str = Field(default="GST on commission", min_length=2)
    rate_percent: Decimal = Pct
    ca_confirmed: bool = Field(default=False, description="Checked with a chartered accountant (admin warns until it is)")


class PayoutTds(_P):
    """Tax deducted at source from kitchen payouts (R16; India section 194-O): a percent of the
    kitchen's gross sales (food and packaging), deducted on its statement and owed by the platform."""

    label: str = Field(default="TDS (section 194-O)", min_length=2)
    rate_percent: Decimal = Pct
    base: Literal["gross_sales"] = "gross_sales"
    ca_confirmed: bool = Field(default=False, description="Checked with a chartered accountant (admin warns until it is)")
    # R49: a kitchen with no PAN on file pays this higher rate instead (section 206AA); only while TDS is on
    # (rate_percent above 0). None: the same rate.
    no_pan_rate_percent: Decimal | None = Field(default=None, ge=0, le=100, description="TDS % for a restaurant without a PAN")


class PaymentFees(_P):
    """What the payment provider keeps of each order (item 1): a percentage plus a fixed
    amount per payment method, and the tax service where one calculates tax (US: Stripe Tax
    0.5% of the order). Not a price: customers don't see it; it comes off what the platform
    keeps. Methods not listed use ``card``."""

    methods: dict[str, MethodFee] = Field(min_length=1)
    tax_service_percent: Decimal = Field(default=Decimal(0), ge=0, le=5)

    @model_validator(mode="after")
    def card_listed(self) -> "PaymentFees":
        if "card" not in self.methods:
            raise ValueError("card must be listed (it's the fallback for methods not listed)")
        return self


class AutoRefundLimit(_P):
    """B5: a customer's problem report is refunded at once up to this much per
    order; above it, it goes to support as a ticket. A bulk refund (incidents) runs
    without a second admin only when every order is within ``max_per_order`` and the
    whole batch is within ``max_bulk_total`` (R22 security review, S12; unset: 50 x
    ``max_per_order``)."""

    max_per_order: Money = Field(ge=0)
    max_bulk_total: Money | None = Field(default=None, ge=0, description="A bulk refund above this total needs a second admin")


# ── Promotions ────────────────────────────────────────────────────────────────

class _Promo(_P):
    funded_by: Literal["platform", "restaurant"]
    budget_cap: Money | None = Field(default=None, gt=0, description="Stop when this much has been given away")
    weekly_cap: Money | None = Field(default=None, gt=0, description="Stop each week (Monday, market time) at this much")
    min_subtotal: Money = Field(default=Decimal("0"), ge=0)
    code: str | None = Field(default=None, pattern=r"^[A-Z0-9]{3,20}$", description="None = applies automatically")


class PromoPercentOff(_Promo):
    percent: Decimal = Field(gt=0, le=100)
    max_discount: Money | None = Field(default=None, gt=0)


class PromoFlatOff(_Promo):
    amount: Money = Field(gt=0)


class PromoFreeDelivery(_Promo):
    pass


class PromoFirstOrder(_Promo):
    percent: Decimal = Field(gt=0, le=100)
    max_discount: Money | None = Field(default=None, gt=0)


class PromoReferral(_Promo):
    amount: Money = Field(gt=0)


# ── Registry ──────────────────────────────────────────────────────────────────

FAMILIES = ("delivery_fee", "customer_fee", "fee", "tax", "commission", "rider_pay", "business", "promotion")
MONEY_FAMILIES = frozenset(FAMILIES) - {"business"}
# Business rules publish at once, except these: they change what riders are paid or
# offered (batching: a second drop-off's pay), so a second admin approves them too.
APPROVAL_TEMPLATES = frozenset({("business", "batching"), ("business", "commission_tax"), ("business", "payout_tds")})  # R16: they move money
# The commission rate: whichever of these is most specific wins (restaurant > city >
# country). A flat fee per order is added on top, in its own slot.
COMMISSION_RATE_TEMPLATES = frozenset({"percent", "percent_by_tier"})


def needs_approval(family: str, template: str) -> bool:
    """Money rules (they change customer prices, rider pay or commission) need a second admin."""
    return family in MONEY_FAMILIES or (family, template) in APPROVAL_TEMPLATES


def commission_percent(template: str, params: dict, tier: str | None) -> Decimal:
    """The commission percentage a rate rule gives a restaurant of this tier."""
    if template == "percent":
        return Decimal(str(params["percent"]))
    tiers = params["tiers"]
    return Decimal(str(tiers.get(tier or params["default_tier"], tiers[params["default_tier"]])))

LEVELS = ("platform", "country", "region", "city", "zone", "restaurant")
ALLOWED_LEVELS: dict[str, frozenset[str]] = {
    # A country default that a new city inherits (a city launched in admin prices
    # orders from day one); cities, zones and kitchens override it.
    "delivery_fee": frozenset({"country", "region", "city", "zone", "restaurant"}),  # R30: states too
    "customer_fee": frozenset({"country", "city", "zone", "restaurant"}),
    "tax": frozenset({"country", "region", "city"}),
    "fee": frozenset({"country", "region", "city", "restaurant"}),  # R29: platform fee, its minimum, card fee estimate
    "commission": frozenset({"country", "region", "city", "zone", "restaurant"}),  # R15: zones too; R29: states
    "rider_pay": frozenset({"country", "region", "city"}),
    "business": frozenset({"platform", "country", "city"}),
    "promotion": frozenset({"country", "city", "restaurant"}),
}

# R31: a template allowed at more levels than its family (the max delivery distance goes with the
# delivery bands: country, state, city, restaurant).
TEMPLATE_LEVELS: dict[tuple[str, str], frozenset[str]] = {
    ("business", "max_radius"): frozenset({"platform", "country", "region", "city", "restaurant"}),
    ("business", "gst_offer_base"): frozenset({"country"}),  # R32
}


def allowed_levels(family: str, template: str) -> frozenset[str]:
    return TEMPLATE_LEVELS.get((family, template), ALLOWED_LEVELS[family])


TEMPLATES: dict[str, dict[str, type[BaseModel]]] = {
    "delivery_fee": {
        "flat": DeliveryFlat,
        "distance_slabs": DeliveryDistanceSlabs,
        "free_above": DeliveryFreeAbove,
        "tier_base": DeliveryTierBase,
        "base_per_distance": DeliveryBasePerDistance,
    },
    "customer_fee": {
        "service_fee": ServiceFee,
        "small_order_fee": SmallOrderFee,
        "packaging_levy": PackagingLevy,
        "surge_levy": SurgeLevy,
        "late_night_fee": LateNightFee,
    },
    "fee": {"platform_fee_pct": FeePlatformPct, "min_platform_fee": FeeMinPlatform, "card_fee_estimate": FeeCardEstimate,
            "pickup_platform_fee_pct": FeePickupPlatformPct},
    "tax": {"rate_on_lines": TaxRateOnLines, "external": TaxExternal},
    "commission": {"percent": CommissionPercent, "percent_by_tier": CommissionByTier, "flat_per_order": CommissionFlat,
                   "payout_schedule": PayoutSchedule},
    "rider_pay": {
        "base_distance_wait": RiderBaseDistanceWait,
        "hourly_floor": RiderHourlyFloor,
        "batch_bonus": RiderBatchBonus,
        "peak_bonus": RiderPeakBonus,
    },
    "business": {
        "accept_timeout": AcceptTimeout,
        "unpaid_auto_cancel": UnpaidAutoCancel,
        "cancel_window": CancelWindow,
        "refund_window": RefundWindow,
        "cod_limit": CodLimit,
        "tip_presets": TipPresets,
        "gst_offer_base": GstOfferBase,
        "max_radius": MaxRadius,
        "dispatch_offer_timeout": DispatchOfferTimeout,
        "dispatch_offer_exclusion": DispatchOfferExclusion,
        "no_partner_alert": NoPartnerAlert,
        "support_refund_limit": SupportRefundLimit,
        "auto_refund_limit": AutoRefundLimit,
        "payment_fees": PaymentFees,
        "commission_tax": CommissionTax,
        "payout_tds": PayoutTds,
        "batching": Batching,
    },
    "promotion": {
        "percent_off": PromoPercentOff,
        "flat_off": PromoFlatOff,
        "free_delivery": PromoFreeDelivery,
        "first_order": PromoFirstOrder,
        "referral": PromoReferral,
    },
}

KEY_RE = re.compile(r"^[a-z0-9_]{2,40}$")


class TemplateError(ValueError):
    pass


def validate_params(family: str, template: str, params: dict) -> dict:
    """Validate against the template; returns the normalised params (JSON-ready)."""
    if family not in TEMPLATES:
        raise TemplateError(f"Unknown rule family {family!r}")
    model = TEMPLATES[family].get(template)
    if model is None:
        raise TemplateError(f"{family} has no template {template!r}; pick one of {', '.join(TEMPLATES[family])}")
    return model.model_validate(params).model_dump(mode="json")


def slot_for(family: str, template: str, key: str | None) -> str:
    if family == "delivery_fee":
        return "delivery_fee"
    if family == "promotion":
        # Every promotion is its own slot: several offers can be live at once.
        return f"promotion:{template}:{key or 'default'}"
    if family == "commission" and template in COMMISSION_RATE_TEMPLATES:
        return "commission:rate"  # one rate: the most specific rule replaces the others
    return f"{family}:{template}" + (f":{key}" if key else "")


def check_key(key: str | None) -> None:
    if key is not None and not KEY_RE.match(key):
        raise TemplateError("key: 2-40 lowercase letters, digits or _")


def catalogue() -> list[dict]:
    """What the admin console shows when someone adds a rule."""
    return [
        {
            "family": family,
            "template": name,
            "money": needs_approval(family, name),
            "allowed_levels": sorted(allowed_levels(family, name), key=LEVELS.index),
            "params_schema": model.model_json_schema(),
        }
        for family, templates in TEMPLATES.items()
        for name, model in templates.items()
    ]
