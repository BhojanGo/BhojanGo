import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from core_api.modules.pricing.schemas import OptionPick

OrderStatus = Literal[
    "pending_payment", "placed", "accepted", "preparing", "almost_ready", "ready",
    "picked_up", "delivered", "cancelled",
    # older names, mapped on input (state_machine.LEGACY_NAMES) until the apps move over
    "pending", "confirmed", "ready_for_pickup",
]
PaymentMethod = Literal["card", "wallet", "upi", "net_banking", "cash_on_delivery"]
CancellationReason = Literal[
    "customer_cancelled", "restaurant_cancelled", "driver_not_found",
    "payment_failed", "item_unavailable", "restaurant_closed", "other",
    "payment_timeout", "restaurant_no_response",  # set by the timeout sweeper (P11)
    "restaurant_offline",  # R71: paid while the kitchen's tablet was offline
    "restaurant_busy",  # R86: rejected on the tablet, too busy
]


class AddressInput(BaseModel):
    street: str
    city: str
    state: str
    zip: str
    country: str
    lat: float | None = None
    lng: float | None = None
    landmark: str | None = None


class OrderItemCustomizationInput(BaseModel):
    customization_id: str
    option_id: str


class OrderItemInput(BaseModel):
    menu_item_id: uuid.UUID
    quantity: int = Field(ge=1, le=50)
    # The same picks as in the quote ({"group", "option"}).
    options: list[OptionPick] = Field(default=[])
    # Older clients: {"customization_id": group, "option_id": option}.
    customizations: list[OrderItemCustomizationInput] = Field(default=[])

    def picks(self) -> list[dict]:
        return [o.model_dump() for o in self.options] + [
            {"group": c.customization_id, "option": c.option_id} for c in self.customizations]


class OrderCreateRequest(BaseModel):
    restaurant_id: uuid.UUID
    items: list[OrderItemInput] = Field(min_length=1)
    # R32: a pickup order (the quote decides) needs no delivery address
    delivery_address: AddressInput | None = None
    payment_method: PaymentMethod
    special_instructions: str | None = Field(default=None, max_length=500)
    promo_code: str | None = None
    tip: float = Field(default=0.0, ge=0)
    loyalty_points_to_use: int = Field(default=0, ge=0)
    # The token from POST /pricing/quote: the order is charged exactly the quoted
    # total and keeps its pricing snapshot. Required since P11.
    quote_token: str = Field(min_length=20)


class DeliveryProof(BaseModel):
    """How the rider proved the drop-off (P18): the customer's PIN, or a photo
    uploaded with POST /uploads (purpose delivery_proof)."""

    method: Literal["pin", "photo"]
    pin: str | None = Field(default=None, pattern=r"^\d{4}$")
    photo_key: str | None = Field(default=None, max_length=300)


class PickupCodeRequest(BaseModel):
    """R32: the restaurant enters the code the customer shows at the counter."""

    code: str = Field(pattern=r"^\d{4}$")


class OrderStatusUpdateRequest(BaseModel):
    status: OrderStatus
    note: str | None = None
    # Required when a rider marks the order delivered.
    proof: DeliveryProof | None = None
    # When the restaurant accepts: how long it'll take (P19 tablet "Ready in"); default its usual prep time.
    prep_minutes: int | None = Field(default=None, ge=5, le=120)


class OrderCancelRequest(BaseModel):
    reason: CancellationReason
    note: str | None = Field(default=None, max_length=500)


class OrderItemResponse(BaseModel):
    menu_item_id: str
    name: str
    price: float
    quantity: int
    customizations: list[dict[str, Any]]
    subtotal: float
    image_url: str | None = None


class OrderRatingRequest(BaseModel):
    """Rate the kitchen of a delivered order: 1-5 stars, an optional short comment."""

    stars: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=500)
    # R86: the delivery partner's stars (delivery orders only; ignored for pickup)
    delivery_stars: int | None = Field(default=None, ge=1, le=5)


class OrderRating(BaseModel):
    """The customer's rating of an order. Editable until ``editable_until`` (7 days)."""

    order_id: uuid.UUID
    restaurant_id: uuid.UUID
    stars: int
    comment: str | None
    created_at: datetime
    editable_until: datetime
    editable: bool
    delivery_stars: int | None = None


class CustomerCancel(BaseModel):
    """The customer may cancel this order now (R8): GET /orders/{id}, to its customer only,
    absent when they can't. The rule is the service's (customer_cancel_window): before the
    kitchen accepts, and for the business rule's cancel window after the order was placed."""

    until: datetime | None = None  # when the chance ends (None: until the kitchen accepts)
    refund: float  # what comes back, in full (0 when nothing was charged yet)
    refund_to: str  # the way they paid (the payment method), where the refund goes


class OrderResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    customer_id: uuid.UUID
    restaurant_id: uuid.UUID
    restaurant_name: str
    # Order history (GET /orders): the kitchen's page and "2 × Veg Dum Biryani, Raita".
    restaurant_slug: str | None = None
    items_summary: str | None = None
    driver_id: uuid.UUID | None
    # The assigned rider as the customer sees them (first name only); GET /orders/{id}.
    rider: dict | None = None
    # The PIN the customer gives the rider at the door (P18): GET /orders/{id}, customer only,
    # and only once the rider has picked the order up (R27).
    pin: str | None = None
    # The customer as the assigned rider sees them ("Sam P."), P18.
    customer: dict | None = None
    # Order list (GET /orders), the website's active-order bar: active orders only, the
    # customer's own; rider_first_name once a rider is assigned, the PIN once picked up; eta = estimated delivery.
    rider_first_name: str | None = None
    # R32: delivery | pickup; a pickup order's code (the customer's own, once it is ready), where to collect
    # it, and whether 5 wrong codes locked it (the restaurant calls support)
    fulfillment: str = "delivery"
    pickup_code: str | None = None
    pickup_address: dict | None = None
    pickup_locked: bool = False
    eta: datetime | None = None
    # Order list (GET /orders): has the customer rated it, and the rating ("Rate this order").
    rated: bool | None = None
    rating: OrderRating | None = None
    items: list[dict[str, Any]]
    status: str
    market_city: str | None = None
    # The order's city time zone (IANA, Markets: the city's, else its region's, else its
    # country's). Every time on the order (placed, ETA, receipt) is shown in it, never the device's.
    time_zone: str | None = None
    payment_due_at: datetime | None = None
    accept_due_at: datetime | None = None
    placed_at: datetime | None = None
    picked_up_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancelled_by: str | None = None
    subtotal: float
    delivery_fee: float
    taxes: float
    tip: float
    discount: float
    total: float
    currency: str
    # Pain-point layer: fee transparency + readiness + distance + timeline
    platform_fee: float = 0.0
    restaurant_payout: float = 0.0
    estimated_prep_minutes: int = 20
    restaurant_accepted_at: datetime | None = None
    actual_ready_at: datetime | None = None
    delivery_distance_km: float | None = None
    is_long_distance: bool = False
    status_history: list[dict[str, Any]] = []
    delivery_address: dict[str, Any]
    # The restaurant and the drop-off point, for the rider's and customer's maps (P18).
    pickup_lat: float | None = None
    pickup_lng: float | None = None
    delivery_lat: float | None = None
    delivery_lng: float | None = None
    payment_method: str
    payment_intent_id: str | None
    estimated_delivery_time: datetime | None
    actual_delivery_time: datetime | None
    cancellation_reason: str | None
    cancellation_note: str | None
    # GET /orders/{id}, the customer only (R8): may they cancel now, and what comes back.
    customer_cancel: CustomerCancel | None = None
    # GET /orders/{id} and the orders list (R28), the customer only, once refunds were made: the total refunded.
    refunded: float | None = None
    # R51: GET /orders/{id}: the charge is in an open or lost chargeback, so no refund is sent ("This payment is
    # in a dispute with the bank")
    payment_in_dispute: bool | None = None
    special_instructions: str | None
    promo_code: str | None
    loyalty_points_earned: int
    loyalty_points_used: int
    created_at: datetime
    updated_at: datetime


class OrderListResponse(BaseModel):
    items: list[OrderResponse]
    total: int
    page: int
    limit: int
    total_pages: int


HistoryStatus = Literal["delivered", "cancelled", "active"]


class ReorderRestaurant(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    currency: str


class ReorderOption(BaseModel):
    group: str
    option: str
    name: str


class ReorderItem(BaseModel):
    menu_item_id: uuid.UUID
    name: str
    quantity: int
    options: list[ReorderOption]
    price: float  # today's unit price with the options
    available: bool = True


class ReorderProblem(BaseModel):
    """What changed since the order (R27): ``sold_out``, ``removed`` (no longer on the menu) or
    ``unavailable`` (``detail`` says why) leave the item out; ``option_gone`` (``option``: its name)
    drops that option and still adds the item."""

    item: str
    reason: Literal["sold_out", "removed", "unavailable", "option_gone"]
    option: str | None = None
    detail: str | None = None


class ReorderResponse(BaseModel):
    """What "Order again" puts in the bag: ``items`` at today's prices. Nothing
    is ordered; ``unavailable`` names what couldn't be added, ``problems`` every change."""

    restaurant: ReorderRestaurant
    items: list[ReorderItem]
    unavailable: list[str]
    problems: list[ReorderProblem] = []


class FeeBreakdown(BaseModel):
    """Customer-facing fee transparency breakdown for a single order."""

    food_subtotal: float
    delivery_fee: float
    platform_fee: float          # platform commission / service revenue for this order
    restaurant_payout: float     # what the restaurant receives (subtotal - platform_fee)
    tip: float
    taxes: float
    discount: float
    total: float                 # amount charged to the customer
    currency: str


class PainPointMetrics(BaseModel):
    """Aggregate pain-point analytics for the admin dashboard."""

    total_orders: int
    total_platform_revenue: float
    long_distance_orders: int
    long_distance_rate: float
    avg_estimated_prep_minutes: float
    avg_delivery_distance_km: float
    orders_by_status: dict[str, int]


class StatusTimelineEntry(BaseModel):
    status: str
    at: str | None = None


class OrderTimelineResponse(BaseModel):
    order_id: uuid.UUID
    status: str
    estimated_prep_minutes: int
    restaurant_accepted_at: datetime | None
    actual_ready_at: datetime | None
    timeline: list[StatusTimelineEntry]
