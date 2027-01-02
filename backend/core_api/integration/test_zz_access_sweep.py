"""Access-control sweep: every core_api endpoint, three ways. (Named to run
last: if a hole lets a request through, it can't spoil the other tests' data.)

1. No token → refused (401/403), unless the route is deliberately public.
2. A signed-in user of the wrong kind (customer on a partner route, partner
   on an admin route, an admin without the permission) → refused.
3. Someone else's resource (another customer's order, another restaurant's
   menu, another rider's delivery, another city's or country's data) →
   refused (403/404, never 2xx and never a business error that means the
   check was passed).

Every route must have a policy in POLICY; a new endpoint without one fails
`test_every_route_has_a_policy`. Requests carry valid bodies, so a refusal
can't hide behind a validation error.
"""
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from core_api.modules.identity.tests.signin import login_response

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)

REFUSED = {401, 403, 404}
NO_TOKEN = {401, 403}
ADMIN_PW = "BhojanGoAdmin1"

# Who plays which part. The resources below belong to the "own" side.
ACTORS = {
    "customer": ("customer1.hyd@example.com", "BhojanGo123"),          # owns the order
    "other_customer": ("customer2.hyd@example.com", "BhojanGo123"),
    "partner": ("partner.hyd@example.com", "BhojanGo123"),             # owns Spice Route
    "other_partner": ("partner.boi@example.com", "BhojanGo123"),
    "rider": ("rider1.hyd@example.com", "BhojanGo123"),                # delivered the order
    "other_rider": ("rider2.hyd@example.com", "BhojanGo123"),
    "ops_hyd": ("ops.hyd@example.com", ADMIN_PW),
    "ops_boi": ("ops.boi@example.com", ADMIN_PW),                      # another city
    "support_hyd": ("support.hyd@example.com", ADMIN_PW),
    "support_boi": ("support.boi@example.com", ADMIN_PW),              # another country (R27)
    "viewer": ("viewer@example.com", ADMIN_PW),                        # read-only, India only (R27)
    "viewer_us": ("viewer.us@example.com", ADMIN_PW),                  # read-only, USA only (R27)
    "finance_in": ("finance.in@example.com", ADMIN_PW),
    "finance_us": ("finance.us@example.com", ADMIN_PW),                # another country
    "cm_in": ("cm.in@example.com", ADMIN_PW),
    "cm_us": ("cm.us@example.com", ADMIN_PW),
}
NOT_ADMINS = ["customer", "partner", "rider"]


@dataclass
class Policy:
    kind: str  # public | signed | user | admin
    refused: list[str] = field(default_factory=list)  # wrong role or someone else's resource
    body: Callable[["Ctx"], Any] | None = None
    params: Callable[["Ctx"], dict] | None = None
    why: str = ""
    files: dict | None = None


def public(why: str) -> Policy:
    return Policy("public", why=why)


def user(*refused: str, body=None, params=None, files=None) -> Policy:  # type: ignore[no-untyped-def]
    return Policy("user", list(refused), body, params, files=files)


def admin(*refused: str, body=None, params=None) -> Policy:  # type: ignore[no-untyped-def]
    return Policy("admin", NOT_ADMINS + list(refused), body, params)


# Bodies (valid, so a refusal isn't a validation error)
def _bulk(c: "Ctx") -> dict:  # R17: a bulk refund's selection in Hyderabad
    return {"city": "IN-TG-HYD", "placed_from": "2026-11-01T00:00:00Z", "placed_to": "2026-11-02T00:00:00Z", "mode": "full"}


def _items(c: "Ctx") -> list[dict]:
    return [{"menu_item_id": c.item, "quantity": 1}]


ADDRESS = {"street": "Flat 1", "city": "Hyderabad", "state": "Telangana", "zip": "500081", "country": "IN"}
OPTION_GROUP = {"name": "Sweep extras", "min_picks": 0, "max_picks": 1, "options": [{"name": "Lemon", "price": 0}]}
MENU_ITEM = {"name": "Sweep item", "price": 10, "category": "Sweep"}
MENU_FILE = {"file": ("menu.csv", b"category,dish,price\nSweep,Sweep dish,10\n", "text/csv")}
RESTAURANT = {
    "name": "Sweep Kitchen", "cuisine_types": ["Indian"], "currency": "INR", "country": "IN", "city": "Hyderabad",
    "address": {"street": "1 Sweep Rd", "city": "Hyderabad", "state": "Telangana", "zip": "500081", "country": "IN"},
    "location": {"lat": 17.44, "lng": 78.39}, "delivery_time_min": 20, "delivery_time_max": 40,
    "minimum_order_amount": 0, "delivery_fee": 0,
}
HYD = {"country": "IN", "region": "IN-TG", "city": "IN-TG-HYD"}
POLYGON = {"type": "Polygon", "coordinates": [[[78.30, 17.40], [78.31, 17.40], [78.31, 17.41], [78.30, 17.40]]]}

R = "/api/v1/restaurants/{restaurant_id}"
POLICY: dict[tuple[str, str], Policy] = {
    # ── public by design ──────────────────────────────────────────────────────
    ("GET", "/.well-known/jwks.json"): public("public keys"),
    ("GET", "/api/v1/auth/jwks"): public("public keys"),
    ("GET", "/api/v1/auth/providers"): public("which sign-in buttons to show, with the web's public OAuth client id"),
    ("GET", "/health"): public("probe"), ("GET", "/health/live"): public("probe"),
    ("GET", "/health/ready"): public("probe"), ("GET", "/metrics"): public("scraped inside the VPC"),
    ("GET", "/route/v1/driving/{coords}"): public("R68: the maps' road line between two points, from our own OSRM"),
    **{("POST", f"/api/v1/auth/{p}"): public("signing in")
       for p in ("login", "phone", "refresh", "reset-password", "send-otp", "social-login", "verify-otp",
                 "email/sign-up", "email/code", "email/verify", "password/forgot", "password/reset/check",
                 "password/reset")},
    # An admin's second step: the mfa_token from a right password is the proof (service/mfa.py).
    **{("POST", f"/api/v1/auth/mfa/{p}"): public("signing in: an admin's second step, with the mfa_token")
       for p in ("verify", "recovery", "enrol/start", "enrol/confirm")},
    # Spec 03 section 6: the other deployment asks with an HMAC (PEER_TOTALS_SECRET); 404 without it, numbers
    # only with it (test_two_countries.py checks both).
    ("GET", "/internal/v1/totals"): public("peer-signed totals: 404 without a valid PEER_TOTALS_SECRET signature"),
    ("GET", "/api/v1/admin/all-countries/totals"): admin(
        "ops_hyd", "support_hyd", "viewer", "cm_in", params=lambda c: {"from": "2026-11-01", "to": "2026-11-07"}),
    ("POST", "/api/v1/finance/stripe/connect/webhook"): public("signature-checked webhook"),
    ("POST", "/api/v1/finance/stripe/webhook"): public("signature-checked webhook (payout transfers, R10)"),
    ("GET", "/api/v1/finance/payout-onboarding"): public("a signed link that expires (Stripe's refresh_url, admins' copy): R10"),
    ("GET", "/api/v1/finance/commission-invoice"): public("a signed link that expires in an hour (the Kitchen app opens the invoice): R16"),
    ("POST", "/api/v1/payments/fake/webhook"): public("signature-checked webhook"),
    ("POST", "/api/v1/payments/razorpay/webhook"): public("signature-checked webhook"),
    ("POST", "/api/v1/payments/stripe/webhook"): public("signature-checked webhook"),
    ("GET", "/api/v1/markets/locate"): public("does this address get delivery"),
    ("POST", "/api/v1/ops/alerts/webhook"): public("Alertmanager's webhook, token-checked (P23)"),
    ("GET", "/api/v1/markets/cities"): public("where we deliver: the web's city pages"),
    ("GET", "/api/v1/pricing/example"): public("the web home page's example bill, from the real engine"),
    ("GET", "/api/v1/pricing/tips"): public("R55: the tip buttons for a restaurant's city at checkout, before an address is set"),
    ("GET", "/api/v1/restaurants/by-slug/{slug}"): public("browse: the web's restaurant pages"),
    ("POST", "/api/v1/markets/waitlist"): public("notify me: coming-soon cities and unserved addresses"),
    ("GET", "/api/v1/markets/directory"): public("where we deliver: countries, states, cities (web v2)"),
    # Terms and Privacy per country (R8 F10): published versions only, never drafts
    ("GET", "/api/v1/legal/{kind}"): public("the website's /terms and /privacy"),
    ("GET", "/api/v1/legal/{kind}/versions"): public("the documents' version history"),
    ("GET", "/api/v1/legal/{kind}/versions/{number}"): public("an older published version"),
    ("GET", "/api/v1/uploads/menu-photo/{owner}/{name}"): public("dish photos the menu shows customers (menu_photo uploads only)"),
    ("GET", "/api/v1/markets/cities/{country}/{slug}"): public("a city's public page (web v2)"),
    ("GET", "/api/v1/markets/areas"): public("the address box: find an area by name"),
    ("GET", "/api/v1/markets/hint"): public("near-you hint from the visitor's IP"),
    ("GET", "/api/v1/kitchens/terms"): public("Add your kitchen: commission, payouts, documents and cities, from live data"),
    ("POST", "/api/v1/kitchens/apply"): public("Add your kitchen: a new kitchen partner signs up with email and password (rate-limited)"),
    ("GET", "/api/v1/delivery/sign-up"): public("the delivery partner sign-up forms (web /deliver, the Delivery app): a country's minimum age and vehicles"),
    ("GET", "/api/v1/delivery/terms"): public("the web's Deliver with BhojanGo page: a city's delivery partner pay and requirements"),
    ("GET", "/api/v1/discover"): public("kitchens, fees and offers for an address (same for everyone)"),
    ("GET", "/api/v1/discover/search"): public("R36: restaurants and dishes matching a search, for an address (same for everyone)"),
    # the Help centre (F9): published articles for everyone; votes and the contact form are rate-limited
    ("GET", "/api/v1/help"): public("Help: topics and popular articles"),
    ("GET", "/api/v1/help/topics/{topic}"): public("Help: a topic's articles"),
    ("GET", "/api/v1/help/search"): public("Help: search published articles"),
    ("GET", "/api/v1/help/articles/{slug}"): public("Help: one published article"),
    ("POST", "/api/v1/help/votes"): public("Help: was this helpful (anonymous, rate-limited)"),
    ("POST", "/api/v1/help/contact"): public("Help: the contact form for people not signed in (rate-limited, honeypot)"),
    ("GET", "/api/v1/restaurants"): public("browse"), ("GET", "/api/v1/restaurants/search"): public("browse"),
    ("GET", R): public("browse"), ("GET", f"{R}/availability"): public("browse"),
    ("GET", f"{R}/delivery-check"): public("browse"), ("GET", f"{R}/hours"): public("browse"),
    ("GET", f"{R}/menu"): public("browse"), ("GET", f"{R}/option-groups"): public("browse"),
    # ── service to service ───────────────────────────────────────────────────
    ("GET", "/api/v1/internal/orders/{order_id}/dispatch"): Policy("signed"),
    ("GET", "/api/v1/internal/dispatch/needing-rider"): Policy("signed"),
    ("POST", "/api/v1/internal/orders/{order_id}/assign-rider"): Policy("signed", body=lambda c: {"rider_id": c.rider_id}),
    ("POST", "/api/v1/internal/orders/{order_id}/no-partner"): Policy("signed", body=lambda c: {"firing": False}),  # R28
    ("GET", "/api/v1/internal/riders/{rider_id}/ready"): Policy("signed"),
    ("GET", "/api/v1/internal/restaurants/{restaurant_id}/staff/{user_id}"): Policy("signed"),  # R27: the kitchen socket
    ("POST", "/api/v1/internal/review/orders/{order_id}/step"): Policy("signed", body=lambda c: {"step": "accept"}),
    # R60: QA screen fixtures (test environments only; never mounted in production): the X-QA-Fixture-Key, no user token
    ("GET", "/qa/fixtures"): Policy("signed"),
    ("POST", "/qa/fixtures/{name}"): Policy("signed", body=lambda c: {"market": "in"}),
    ("DELETE", "/qa/fixtures/{fixture_id}"): Policy("signed"),
    # ── signed-in, own data only (nothing in the path points at someone else) ─
    ("POST", "/api/v1/auth/logout"): user(), ("GET", "/api/v1/users/me"): user(),
    ("POST", "/api/v1/auth/socket-ticket"): user(),  # R22 S8: the website's realtime ticket, for the signed-in person
    ("PATCH", "/api/v1/users/me"): user(body=lambda c: {}), ("PUT", "/api/v1/users/me"): user(body=lambda c: {}),
    ("DELETE", "/api/v1/users/me"): user(),
    ("POST", "/api/v1/users/me/skip-name"): user(),
    ("GET", "/api/v1/me/addresses"): user(), ("POST", "/api/v1/me/addresses"): user(body=lambda c: {"street": "x", "city": "y"}),
    ("DELETE", "/api/v1/me/addresses/{address_id}"): user("other_customer"),
    ("PATCH", "/api/v1/me/addresses/{address_id}"): user("other_customer", body=lambda c: {"label": "Sweep"}),
    ("POST", "/api/v1/me/addresses/{address_id}/default"): user("other_customer"),
    # the web's account area: your own cards, favourites, preferences and data
    ("GET", "/api/v1/me/payment-methods"): user(),
    ("POST", "/api/v1/me/payment-methods"): user(body=lambda c: {
        "provider": "fake", "provider_token": f"pm_fake_{uuid.uuid4().hex[:12]}", "brand": "visa", "last4": "4242",
        "exp_month": 12, "exp_year": date.today().year + 3}),
    ("DELETE", "/api/v1/me/payment-methods/{payment_method_id}"): user("other_customer"),
    ("POST", "/api/v1/me/payment-methods/{payment_method_id}/default"): user("other_customer"),
    ("GET", "/api/v1/me/favourites"): user(),
    ("PUT", "/api/v1/me/favourites/{kind}/{target_id}"): user(),
    ("DELETE", "/api/v1/me/favourites/{kind}/{target_id}"): user(),
    ("GET", "/api/v1/me/notification-preferences"): user(),
    ("PUT", "/api/v1/me/notification-preferences"): user(body=lambda c: {"offers": {"email": False}}),
    ("GET", "/api/v1/me/export"): user(),
    # R19: this phone's push token (own rows only: the delete filters by the signed-in person)
    ("POST", "/api/v1/me/devices"): user(body=lambda c: {"token": "ExponentPushToken[sweep-device-0001]", "platform": "android"}),
    ("DELETE", "/api/v1/me/devices"): user(params=lambda c: {"token": "ExponentPushToken[sweep-device-0001]"}),
    # "We updated our Terms" (R8 F10): your own acceptances only
    ("GET", "/api/v1/me/legal/pending"): user(),
    ("POST", "/api/v1/me/legal/accept"): user(body=lambda c: {"kinds": ["terms"]}),
    # Sign-in and security (Round 8, D5): always the signed-in person's own account.
    ("GET", "/api/v1/me/security"): user(),
    ("POST", "/api/v1/me/password"): user(body=lambda c: {"new_password": "Sweep-password-1"}),
    ("POST", "/api/v1/me/email"): user(body=lambda c: {"email": "sweep@example.com"}),
    ("POST", "/api/v1/me/email/verify"): user(body=lambda c: {"email": "sweep@example.com", "code": "123456"}),
    ("POST", "/api/v1/me/phone"): user(body=lambda c: {"phone": "+919000099999", "country": "IN"}),
    ("POST", "/api/v1/me/phone/verify"): user(body=lambda c: {"phone": "+919000099999", "code": "123456"}),
    ("POST", "/api/v1/me/mfa/recovery-codes"): user(body=lambda c: {"code": "123456"}),
    ("GET", "/api/v1/wallet/balance"): user(), ("GET", "/api/v1/wallet/transactions"): user(),
    ("POST", "/api/v1/pricing/quote"): user(body=lambda c: {"restaurant_id": c.spice, "items": _items(c),
                                                             "deliver_to": {"lat": 17.4483, "lng": 78.3915}}),
    ("GET", "/api/v1/pricing/quotes/{quote_id}"): user("other_customer"),
    ("GET", "/api/v1/orders"): user(),
    ("POST", "/api/v1/orders"): user(body=lambda c: {"restaurant_id": c.spice, "items": _items(c), "payment_method": "upi",
                                                     "quote_token": "x", "delivery_address": ADDRESS}),
    ("GET", "/api/v1/finance/payout-accounts/me"): user(), ("GET", "/api/v1/finance/statements/me"): user(),
    # self sign-up (B1): your own account only; admins use another number
    ("POST", "/api/v1/riders/apply"): user("ops_hyd", body=lambda c: {"full_name": "Sweep", "city_code": "IN-TG-HYD",
                                                                          "date_of_birth": "1995-06-15", "vehicle": "scooter"}),
    ("POST", "/api/v1/restaurants/apply"): user("ops_hyd", body=lambda c: {
        "full_name": "Sweep", "kitchen_name": "Sweep", "city_code": "IN-TG-HYD", "street": "Road 1", "area": "Madhapur",
        "zip": "500081", "lat": 17.44, "lng": 78.39, "cuisines": ["Thali"]}),
    # riders only (P18)
    ("GET", "/api/v1/finance/earnings/me"): user("customer", "partner", "ops_hyd"),
    ("POST", "/api/v1/uploads"): user("ops_hyd"),  # riders, partners (P19) and customers (problem photos, B5); purpose checked per role
    ("GET", "/api/v1/riders/me/onboarding"): user("customer", "partner", "ops_hyd"),
    ("POST", "/api/v1/riders/me/documents"): user("customer", "partner", "ops_hyd",
                                                   body=lambda c: {"kind": "licence", "file_key": f"rider_document/{c.rider_id}/x.jpg"}),
    # a key another rider uploaded is refused even to a rider: see test_riders.py
    ("POST", "/api/v1/finance/payout-accounts"): user(
        "other_partner", "customer", body=lambda c: {"payee_type": "restaurant", "restaurant_id": c.spice}),
    ("GET", "/api/v1/finance/payout-accounts/me/setup"): user(
        "other_partner", "customer", "rider", params=lambda c: {"payee_type": "restaurant", "restaurant_id": c.spice}),
    # ── orders: the customer, the restaurant, the assigned rider, admins for the city ──
    ("GET", "/api/v1/orders/{order_id}"): user("other_customer", "other_partner", "other_rider", "ops_boi"),
    ("GET", "/api/v1/orders/{order_id}/breakdown"): user("other_customer", "other_partner", "other_rider", "ops_boi"),
    # order again and the receipt PDF: the order's customer only
    ("POST", "/api/v1/orders/{order_id}/reorder"): user("other_customer", "partner", "rider", "ops_hyd"),
    ("GET", "/api/v1/orders/{order_id}/receipt.pdf"): user("other_customer", "partner", "rider", "ops_hyd"),
    # rate the order (web v3): the order's customer only
    ("GET", "/api/v1/orders/{order_id}/rating"): user("other_customer", "partner", "rider", "ops_hyd"),
    ("POST", "/api/v1/orders/{order_id}/rating"): user("other_customer", "partner", "rider", "ops_hyd",
                                                      body=lambda c: {"stars": 5, "comment": "sweep"}),
    # report a problem (B5): the order's customer only
    ("POST", "/api/v1/orders/{order_id}/problems"): user("other_customer", "partner", "rider", "ops_hyd",
                                                        body=lambda c: {"items": [{"menu_item_id": c.item, "quantity": 1}], "reason": "quality"}),
    # call-back requests (B3): the kitchen's owner asks; admins see and resolve them in their city
    ("POST", f"{R}/callback"): user("other_partner", "customer", "rider", "ops_hyd", body=lambda c: {"topic": "other"}),
    ("GET", f"{R}/callback"): user("other_partner", "customer", "rider", "ops_hyd"),
    # Help from a signed-in customer (F9): their own orders only (others' are 404, see test_help_centre.py)
    ("POST", "/api/v1/help/messages"): user(body=lambda c: {"topic": "orders", "message": "Access sweep message"}),
    # Content -> Help in the console (F9): content.view reads (global ones too), content.edit writes its country
    ("GET", "/api/v1/ops/help/articles"): admin("ops_hyd", "finance_in"),
    ("POST", "/api/v1/ops/help/articles"): admin("viewer", "ops_hyd", "support_hyd", "finance_in", "cm_us", body=lambda c: {
        "slug": "access-sweep", "country": "IN", "language": "en", "topic": "orders", "title": "Access sweep"}),
    ("GET", "/api/v1/ops/help/articles/{article_id}"): admin("ops_hyd", "finance_in", "cm_us"),
    ("GET", "/api/v1/ops/help/articles/{article_id}/history"): admin("ops_hyd", "finance_in", "cm_us"),
    ("PATCH", "/api/v1/ops/help/articles/{article_id}"): admin("viewer", "ops_hyd", "support_hyd", "finance_in", "cm_us",
                                                              body=lambda c: {"title": "Access sweep"}),
    ("POST", "/api/v1/ops/help/articles/{article_id}/publish"): admin("viewer", "ops_hyd", "support_hyd", "finance_in", "cm_us"),
    ("POST", "/api/v1/ops/help/articles/{article_id}/unpublish"): admin("viewer", "ops_hyd", "support_hyd", "finance_in", "cm_us"),
    ("GET", "/api/v1/ops/tickets"): admin(),
    ("GET", "/api/v1/ops/alerts"): admin(),  # P23
    ("POST", "/api/v1/ops/alerts/test"): admin("ops_hyd", "viewer", "finance_us", "cm_us"),  # R39: super admins only
    ("POST", "/api/v1/ops/alerts/{alert_id}/acknowledge"): admin(),  # R87: orders.edit where the alert is (test_observe proves the roles)
    ("POST", "/api/v1/ops/tickets/{ticket_id}/resolve"): admin("ops_boi", "viewer", "finance_in", body=lambda c: {"resolution": "Sweep"}),
    # quick messages (B2): the order's customer and rider only; not the kitchen, not admins
    ("GET", "/api/v1/orders/{order_id}/messages"): user("other_customer", "other_partner", "other_rider", "partner", "ops_hyd"),
    ("POST", "/api/v1/orders/{order_id}/messages"): user("other_customer", "other_partner", "other_rider", "partner", "ops_hyd",
                                                         body=lambda c: {"preset": "outside"}),
    # R19 report or block (Apple 1.2): the order's customer and rider only
    ("POST", "/api/v1/orders/{order_id}/messages/{message_id}/report"): user(
        "other_customer", "other_partner", "other_rider", "partner", "ops_hyd", body=lambda c: {"reason": "spam"}),
    ("POST", "/api/v1/orders/{order_id}/messages/block"): user("other_customer", "other_partner", "other_rider", "partner", "ops_hyd"),
    ("DELETE", "/api/v1/orders/{order_id}/messages/block"): user("other_customer", "other_partner", "other_rider", "partner", "ops_hyd"),
    ("GET", "/api/v1/orders/{order_id}/timeline"): user("other_customer", "other_partner", "other_rider", "ops_boi"),
    ("POST", "/api/v1/orders/{order_id}/cancel"): user("other_customer", "other_partner", "other_rider", "ops_boi",
                                                       body=lambda c: {"reason": "customer_cancelled"}),
    ("PUT", "/api/v1/orders/{order_id}/status"): user("other_customer", "other_partner", "other_rider", "ops_boi",
                                                      body=lambda c: {"status": "delivered"}),
    # R32: the restaurant enters the customer's pickup code; nobody else (the customer neither)
    ("POST", "/api/v1/orders/{order_id}/pickup"): user("customer", "other_customer", "other_partner", "rider", "other_rider", "ops_boi",
                                                       body=lambda c: {"code": "0000"}),
    ("GET", "/api/v1/orders/restaurant/{restaurant_id}"): user("customer", "other_partner", "rider", "ops_boi"),
    ("GET", "/api/v1/orders/driver/active"): user("customer", "partner"),
    ("GET", "/api/v1/orders/admin/pain-points"): admin("ops_boi"),
    ("GET", "/api/v1/payments/{order_id}"): user("other_customer", "other_partner", "other_rider", "ops_boi"),
    ("GET", "/api/v1/payments/provider"): user(params=lambda c: {"country": "US"}),
    ("GET", "/api/v1/payments/orders/{order_id}/status"): user("other_customer", "other_partner", "other_rider"),
    ("GET", "/api/v1/payments/orders/{order_id}/refunds"): user("other_customer", "other_partner", "other_rider", "ops_boi"),
    ("POST", "/api/v1/payments/initiate"): user("other_customer", "other_partner", "other_rider",
                                                body=lambda c: {"order_id": c.order, "payment_method_type": "upi"}),
    ("POST", "/api/v1/payments/fake/{payment_intent_id}/complete"): user(
        "other_customer", "other_partner", "other_rider", body=lambda c: {"outcome": "succeeded"}),
    ("POST", "/api/v1/payments/razorpay/verify"): user("other_customer", body=lambda c: {
        "razorpay_order_id": c.intent_provider_id, "razorpay_payment_id": "pay_x", "razorpay_signature": "x"}),
    ("POST", "/api/v1/payments/orders/{order_id}/refunds"): admin("viewer", "ops_boi", "finance_us", body=lambda c: {
        "items": _items(c), "reason": "goodwill"}),
    ("GET", "/api/v1/pricing/orders/{order_id}/bill"): user("other_customer", "other_partner", "other_rider", "ops_boi"),
    ("GET", "/api/v1/pricing/orders/{order_id}/snapshot"): admin("ops_boi", "finance_us"),
    ("POST", "/api/v1/pricing/simulate"): admin("ops_boi", "cm_us", body=lambda c: {
        "city": "IN-TG-HYD", "cart": {"food_subtotal": "560"}, "distance": "4.2", "local_time": "2026-11-12T20:00:00"}),
    # ── restaurants: their owner or admins for the city ──────────────────────
    ("POST", "/api/v1/restaurants"): user("customer", "rider", body=lambda c: RESTAURANT),
    ("GET", "/api/v1/restaurants/admin/pending"): admin(),
    ("GET", "/api/v1/restaurants/admin/permits"): admin(),  # R39: food permits to review, cut to the admin's cities
    ("GET", f"{R}/food-permit"): user("customer", "rider", "other_partner", "ops_boi"),
    ("PUT", f"{R}/food-permit"): user("customer", "rider", "other_partner", "ops_boi",
                                     body=lambda c: {"number": "CDH-1", "expires_on": "2030-01-01"}),
    ("POST", f"{R}/food-permit/review"): user("customer", "rider", "partner", "other_partner", "ops_boi", "viewer",
                                              body=lambda c: {"decision": "approve"}),
    ("GET", "/api/v1/restaurants/admin/kitchens"): admin(),  # the full record (commission, licence expiry)
    ("POST", "/api/v1/restaurants/licences/check"): admin("ops_boi"),
    ("PUT", R): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: {"description": "sweep"}),
    ("POST", f"{R}/approve"): admin("partner", "viewer", "ops_boi"),
    ("POST", f"{R}/request-changes"): admin("partner", "viewer", "ops_boi", body=lambda c: {"note": "sweep note"}),  # R86
    ("POST", f"{R}/resubmit"): user("customer", "rider", "other_partner", "ops_boi"),  # R86: the owner sends it again
    ("POST", f"{R}/reject"): admin("partner", "viewer", "ops_boi", params=lambda c: {"reason": "sweep"}),
    ("PUT", f"{R}/hours"): user("customer", "rider", "other_partner", "ops_boi",
                                body=lambda c: {"weekly": [{"weekday": 0, "opens": "09:00", "closes": "22:00"}]}),
    ("PUT", f"{R}/hours/overrides/{{day}}"): user("customer", "rider", "other_partner", "ops_boi",
                                                  body=lambda c: {"closed": True, "note": "sweep"}),
    ("DELETE", f"{R}/hours/overrides/{{day}}"): user("customer", "rider", "other_partner", "ops_boi"),
    ("PUT", f"{R}/licence"): user("customer", "rider", "other_partner", "ops_boi",
                                  body=lambda c: {"fssai_number": "12345678901234", "fssai_expires_on": "2030-01-01"}),
    ("PUT", f"{R}/prep-time"): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: {"minutes": 25}),
    # partner tablet (P19)
    ("GET", "/api/v1/restaurants/mine"): user(),  # only ever your own
    ("GET", f"{R}/today"): user("customer", "rider", "other_partner", "ops_boi"),
    ("GET", f"{R}/ratings/summary"): user("customer", "rider", "other_partner", "ops_boi"),  # round 4: the dashboard's ratings
    ("PUT", f"{R}/pause"): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: {"paused": False}),
    ("PUT", f"{R}/busy"): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: {"extra_minutes": 0}),
    ("GET", f"{R}/offers"): user("customer", "rider", "other_partner", "ops_boi"),
    ("POST", f"{R}/offers"): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: {
        "template": "free_delivery", "name": "Sweep", "weekly_cap": "100"}),
    ("POST", f"{R}/offers/{{offer_id}}/end"): user("customer", "rider", "other_partner", "ops_boi"),
    ("GET", f"{R}/application"): user("customer", "rider", "other_partner", "ops_boi"),
    ("GET", f"{R}/week-so-far"): user("customer", "rider", "other_partner", "ops_boi"),  # R49: the owner's week so far
    ("PUT", f"{R}/business"): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: {
        "street": "Road 1", "area": "Madhapur", "zip": "500081", "cuisines": ["Thali"]}),
    ("PUT", f"{R}/gst"): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: {"gstin": "36AABCU9603R1ZM"}),
    ("PUT", f"{R}/pricing"): user("customer", "rider", "other_partner", "ops_boi",
                                  body=lambda c: {"pricing_model": "percentage_commission"}),
    ("POST", f"{R}/menu-items"): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: MENU_ITEM),
    ("PUT", f"{R}/menu-items/{{item_id}}"): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: {"price": 999}),
    ("DELETE", f"{R}/menu-items/{{item_id}}"): user("customer", "rider", "other_partner", "ops_boi"),
    ("PUT", f"{R}/menu-items/{{item_id}}/option-groups"): user("customer", "rider", "other_partner", "ops_boi",
                                                              body=lambda c: {"group_ids": []}),
    ("PUT", f"{R}/menu-items/{{item_id}}/sold-out"): user("customer", "rider", "other_partner", "ops_boi",
                                                         body=lambda c: {"sold_out": True}),
    ("POST", f"{R}/option-groups"): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: OPTION_GROUP),
    ("PUT", f"{R}/option-groups/{{group_id}}"): user("customer", "rider", "other_partner", "ops_boi",
                                                     body=lambda c: OPTION_GROUP),
    ("DELETE", f"{R}/option-groups/{{group_id}}"): user("customer", "rider", "other_partner", "ops_boi"),
    # R43: menu editing (the owner, or an admin with partners.edit for the city; history: partners.view)
    ("GET", f"{R}/menu/manage"): user("customer", "rider", "other_partner", "ops_boi"),
    ("GET", f"{R}/menu/history"): user("customer", "rider", "other_partner", "ops_boi"),
    ("POST", f"{R}/categories"): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: {"name": "Sweep"}),
    ("PUT", f"{R}/categories/{{category_id}}"): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: {"name": "Sweep"}),
    ("DELETE", f"{R}/categories/{{category_id}}"): user("customer", "rider", "other_partner", "ops_boi"),
    ("PUT", f"{R}/categories-order"): user("customer", "rider", "other_partner", "ops_boi",
                                         body=lambda c: {"category_ids": [c.category]}),
    # R86: dishes in a new order, and the menu from a file (the template is the same fixed file for everyone)
    ("PUT", f"{R}/categories/{{category_id}}/dishes-order"): user("customer", "rider", "other_partner", "ops_boi",
                                                               body=lambda c: {"item_ids": [c.item]}),
    ("GET", f"{R}/menu/import/template"): public("the menu import template: a fixed file, nothing of the restaurant in it"),
    ("POST", f"{R}/menu/import/preview"): user("customer", "rider", "other_partner", "ops_boi", files=MENU_FILE),
    ("POST", f"{R}/menu/import"): user("customer", "rider", "other_partner", "ops_boi", files=MENU_FILE),
    # R48: several dishes at once (the same owner-or-partners.edit rule)
    ("PUT", f"{R}/pan"): user("customer", "rider", "other_partner", "ops_boi", body=lambda c: {"pan": "AABCU9603R"}),  # R49
    ("POST", f"{R}/menu-items/bulk"): user("customer", "rider", "other_partner", "ops_boi",
                                         body=lambda c: {"item_ids": [c.item], "action": "hide"}),
    ("POST", f"{R}/reviews"): user("other_customer", "partner", "rider",
                                   body=lambda c: {"order_id": c.order, "rating": 5, "comment": "sweep"}),
    # ── admin: rules, markets, audit, admins, users ──────────────────────────
    ("GET", "/api/v1/rules"): admin(params=lambda c: {"family": "customer_fee"}),
    ("POST", "/api/v1/rules"): admin("viewer", "ops_boi", "support_hyd", body=lambda c: {
        "family": "business", "template": "cancel_window", "params": {"minutes": 2},
        "scope_level": "city", "scope_id": "IN-TG-HYD"}),
    ("GET", "/api/v1/rules/approvals"): admin(), ("GET", "/api/v1/rules/templates"): admin(),
    ("GET", "/api/v1/rules/resolve"): admin(params=lambda c: HYD),
    ("GET", "/api/v1/rules/{rule_id}"): admin("ops_boi", "cm_us"),
    ("GET", "/api/v1/rules/{rule_id}/history"): admin("ops_boi", "cm_us"),
    ("PATCH", "/api/v1/rules/{rule_id}"): admin("viewer", "ops_boi", "cm_us", body=lambda c: {"name": "sweep"}),
    ("DELETE", "/api/v1/rules/{rule_id}"): admin("viewer", "ops_boi", "cm_us"),
    ("POST", "/api/v1/rules/{rule_id}/versions"): admin("viewer", "ops_boi", "cm_us", body=lambda c: {}),
    ("POST", "/api/v1/rules/{rule_id}/submit"): admin("viewer", "ops_boi", "cm_us"),
    ("POST", "/api/v1/rules/{rule_id}/approve"): admin("viewer", "ops_boi", "cm_us", body=lambda c: {}),
    ("POST", "/api/v1/rules/{rule_id}/reject"): admin("viewer", "ops_boi", "cm_us", body=lambda c: {"note": "sweep"}),
    ("POST", "/api/v1/rules/{rule_id}/rollback"): admin("viewer", "ops_boi", "cm_us"),
    # B4: pause/resume a kitchen's own offer (partners.edit or rules.approve in its city)
    ("POST", "/api/v1/rules/{rule_id}/pause"): admin("viewer", "ops_boi", "cm_us", "support_hyd", body=lambda c: {"reason": "Sweep"}),
    ("POST", "/api/v1/rules/{rule_id}/resume"): admin("viewer", "ops_boi", "cm_us", "support_hyd"),
    ("POST", "/api/v1/rules/{rule_id}/end"): admin("viewer", "ops_boi", "cm_us", body=lambda c: {}),
    # Commissions in the console: a restaurant's rate, tier changes (maker-checker), a draft's preview
    ("GET", "/api/v1/rules/commission/restaurants/{restaurant_id}"): admin("ops_boi", "cm_us", "finance_us"),
    ("POST", "/api/v1/rules/commission/restaurants/{restaurant_id}/tier"): admin(
        "viewer", "ops_hyd", "support_hyd", "finance_in", "cm_us", body=lambda c: {"tier": "A", "note": "access sweep"}),
    ("POST", "/api/v1/rules/commission/tier-changes/{change_id}/approve"): admin("viewer", "ops_hyd", "cm_us", body=lambda c: {}),
    ("POST", "/api/v1/rules/commission/tier-changes/{change_id}/reject"): admin("viewer", "ops_hyd", "cm_us", body=lambda c: {}),
    # R29: admin Pricing -> Fees (read at the level's market; set: rules.edit; unset: rules.approve)
    ("GET", "/api/v1/rules/fees"): admin("ops_boi", "cm_us", params=lambda c: {"level": "city", "scope_id": "IN-TG-HYD"}),
    ("POST", "/api/v1/rules/fees"): admin("viewer", "ops_boi", "cm_us", "support_hyd", body=lambda c: {
        "level": "city", "scope_id": "IN-TG-HYD", "field": "platform_fee_pct", "value": {"percent": 10}}),
    ("DELETE", "/api/v1/rules/fees"): admin("viewer", "ops_hyd", "cm_us", params=lambda c: {
        "level": "city", "scope_id": "IN-TG-HYD", "field": "platform_fee_pct"}),
    ("GET", "/api/v1/rules/commission/preview/{rule_id}"): admin("ops_boi", "cm_us", "finance_us"),
    # R37: BhojanGo offer budgets (read: rules.view in the country; set: rules.approve at the place) and an offer's economics
    ("GET", "/api/v1/rules/offers/budgets"): admin("ops_boi", "cm_us", params=lambda c: {"country": "IN"}),
    ("PUT", "/api/v1/rules/offers/budgets/city/{city}"): admin("viewer", "ops_hyd", "cm_us", "support_hyd", body=lambda c: {"monthly": None}),
    ("GET", "/api/v1/rules/offers/{rule_id}/economics"): admin("ops_boi", "cm_us", "finance_us"),
    ("GET", "/api/v1/finance/contribution"): admin(
        "ops_hyd", "support_hyd", "finance_us", params=lambda c: {"scope": "IN-TG-HYD", "start": "2026-11-09", "end": "2026-11-16"}),
    ("GET", "/api/v1/finance/payout-preview/restaurants/{restaurant_id}"): admin(
        "ops_hyd", "support_hyd", "finance_us", params=lambda c: {"country": "IN", "start": "2026-11-09", "end": "2026-11-16"}),
    ("GET", "/api/v1/markets"): admin(),
    ("GET", "/api/v1/markets/waitlist/demand"): admin(),
    ("POST", "/api/v1/markets/countries"): admin("cm_in", "viewer", body=lambda c: {
        "code": "GB", "name": "United Kingdom", "currency": "GBP", "locales": ["en-GB"], "timezone": "Europe/London",
        "phone_code": "+44", "payment_providers": ["stripe"], "tax_regime": "us_sales_tax"}),
    ("PATCH", "/api/v1/markets/countries/{country}"): admin("cm_us", "viewer", "ops_hyd", body=lambda c: {"name": "India"}),
    ("POST", "/api/v1/markets/countries/{country}/regions"): admin("cm_us", "viewer", "ops_hyd",
                                                                   body=lambda c: {"code": "IN-KA", "name": "Karnataka"}),
    ("PATCH", "/api/v1/markets/regions/{region}"): admin("cm_us", "viewer", "ops_boi", body=lambda c: {"name": "Telangana"}),
    ("POST", "/api/v1/markets/regions/{region}/cities"): admin("cm_us", "viewer", "ops_boi", body=lambda c: {
        "code": "IN-TG-WGL", "name": "Warangal", "center_lat": 17.97, "center_lng": 79.59}),
    ("GET", "/api/v1/markets/cities/{city}"): admin("ops_boi", "cm_us"),
    ("PATCH", "/api/v1/markets/cities/{city}"): admin("ops_boi", "cm_us", "viewer", body=lambda c: {"name": "Hyderabad"}),
    ("POST", "/api/v1/markets/cities/{city}/zones"): admin("ops_boi", "cm_us", "viewer",
                                                          body=lambda c: {"name": "Sweep", "polygon": POLYGON}),
    ("PATCH", "/api/v1/markets/zones/{zone_id}"): admin("ops_boi", "cm_us", "viewer", body=lambda c: {"name": "Sweep"}),
    ("POST", "/api/v1/markets/zones/{zone_id}/pause"): admin("ops_boi", "cm_us", "viewer", body=lambda c: {"reason": "sweep"}),
    ("POST", "/api/v1/markets/zones/{zone_id}/resume"): admin("ops_boi", "cm_us", "viewer"),
    ("GET", "/api/v1/audit"): admin(),
    # Content → Legal (R8 F10): every admin reads; country managers edit and publish their country's
    ("GET", "/api/v1/admin/legal/documents"): admin(),
    ("GET", "/api/v1/admin/legal/documents/{doc_id}"): admin("ops_boi", "cm_us", "finance_us"),
    ("POST", "/api/v1/admin/legal/documents"): admin("viewer", "ops_hyd", "support_hyd", "finance_in", "cm_us",
                                                    body=lambda c: {"kind": "terms", "country": "IN"}),
    ("PATCH", "/api/v1/admin/legal/documents/{doc_id}"): admin("viewer", "ops_hyd", "finance_in", "cm_us",
                                                             body=lambda c: {"title": "Sweep"}),
    ("POST", "/api/v1/admin/legal/documents/{doc_id}/publish"): admin("viewer", "ops_hyd", "finance_in", "cm_us"),
    ("DELETE", "/api/v1/admin/legal/documents/{doc_id}"): admin("viewer", "ops_hyd", "finance_in", "cm_us"),
    # admin console (P21): cut to your scopes; another city's scope is refused
    ("GET", "/api/v1/ops/overview"): admin("ops_boi", params=lambda c: {"scope": "IN-TG-HYD"}),
    # R86: reports (reports.view), ratings (partners.view), restaurant-funded offers (rules.view)
    ("GET", "/api/v1/ops/reports"): admin("support_hyd", "ops_boi", "finance_us", "viewer_us", params=lambda c: {"scope": "IN-TG-HYD"}),
    ("GET", "/api/v1/ops/ratings"): admin("ops_boi", "finance_us", "viewer_us", params=lambda c: {"scope": "IN-TG-HYD"}),
    ("GET", "/api/v1/ops/offers"): admin("support_hyd", "ops_boi", "finance_us", "viewer_us", params=lambda c: {"scope": "IN-TG-HYD"}),
    ("GET", "/api/v1/riders/me/ratings"): user("customer", "partner", "ops_hyd"),
    ("GET", "/api/v1/ops/routing"): admin(),  # R32: road vs fallback counts only, no money or people
    ("GET", "/api/v1/ops/orders"): admin("ops_boi", "finance_us", params=lambda c: {"scope": "IN-TG-HYD"}),
    ("GET", "/api/v1/riders/documents"): admin(),  # filtered to the countries you can see
    ("POST", "/api/v1/riders/documents/{document_id}/review"): admin("viewer", "ops_boi", "finance_in", "support_hyd",
                                                                    body=lambda c: {"decision": "approve"}),
    ("GET", "/api/v1/uploads/view"): admin("ops_boi", "finance_us", params=lambda c: {"key": c.rider_doc_key}),
    ("GET", "/api/v1/admin/me"): admin(),
    ("GET", "/api/v1/admin/role-assignments"): admin(),
    ("POST", "/api/v1/admin/role-assignments"): admin("viewer", "ops_hyd", "cm_us", body=lambda c: {
        "user_id": c.customer_id, "role": "country_manager", "scope": "IN"}),
    ("DELETE", "/api/v1/admin/role-assignments/{assignment_id}"): admin("viewer", "ops_boi", "cm_us"),
    ("GET", "/api/v1/users/{user_id}"): admin("other_customer", "ops_boi"),
    ("DELETE", "/api/v1/users/{user_id}/anonymize"): admin("other_customer", "viewer", "ops_boi"),
    # ── finance ──────────────────────────────────────────────────────────────
    ("GET", "/api/v1/finance/payout-runs"): admin(params=lambda c: {"country": "IN"}),
    ("GET", "/api/v1/finance/payout-weeks"): admin("finance_us", "ops_boi", params=lambda c: {"country": "IN"}),
    # R49: this week's running amounts (finance.view for the country)
    ("GET", "/api/v1/finance/week-so-far"): admin("finance_us", "ops_boi", params=lambda c: {"country": "IN"}),
    # R23: kitchens below zero for 4 weeks (finance.view for the country)
    ("GET", "/api/v1/finance/to-collect"): admin("finance_us", "ops_boi", params=lambda c: {"country": "IN"}),
    # R39: chargebacks (finance.view to read, finance.edit to add and send evidence; the dispute's country)
    ("GET", "/api/v1/finance/disputes"): admin("finance_us", "ops_boi", params=lambda c: {"country": "IN"}),
    ("GET", "/api/v1/finance/disputes/{dispute_id}"): admin("finance_us", "ops_boi"),
    ("GET", "/api/v1/finance/disputes/{dispute_id}/evidence/{number}"): admin("finance_us", "ops_boi"),
    ("POST", "/api/v1/finance/disputes/{dispute_id}/evidence"): admin("finance_us", "ops_hyd", "viewer", "ops_boi"),
    ("POST", "/api/v1/finance/disputes/{dispute_id}/submit"): admin("finance_us", "ops_hyd", "viewer", "ops_boi"),
    ("POST", "/api/v1/finance/payout-runs"): admin("ops_hyd", "viewer", "finance_us", body=lambda c: {
        "country": "IN", "period_start": "2001-01-01", "period_end": "2001-01-08"}),
    ("GET", "/api/v1/finance/payout-runs/{run_id}"): admin("finance_us", "ops_boi"),
    ("POST", "/api/v1/finance/payout-runs/{run_id}/approve"): admin("finance_us", "ops_hyd", "viewer"),
    ("POST", "/api/v1/finance/payout-runs/{run_id}/retry"): admin("finance_us", "ops_hyd", "viewer"),
    ("GET", "/api/v1/finance/reconciliation"): admin("finance_us", "ops_boi", params=lambda c: {
        "country": "IN", "start": "2001-01-01", "end": "2001-01-08"}),
    # a payee's payout set-up (R10): finance for the country, partners.* for the kitchen's city
    ("GET", "/api/v1/finance/payees/{kind}/{target_id}/payout-account"): admin("ops_boi", "finance_us", "cm_us"),
    ("POST", "/api/v1/finance/payees/{kind}/{target_id}/payout-account/link"): admin(
        "viewer", "support_hyd", "ops_boi", "finance_us", "cm_us", body=lambda c: {"send": False}),
    ("GET", "/api/v1/finance/statements/{statement_id}"): user("other_partner", "other_rider", "customer", "finance_us"),
    # R16: the commission tax invoice to the kitchen, by the same rule as its statement
    ("GET", "/api/v1/finance/statements/{statement_id}/commission-invoice"): user("other_partner", "other_rider", "customer", "finance_us"),
    ("POST", "/api/v1/finance/statements/{statement_id}/commission-invoice/link"): user("other_partner", "other_rider", "customer", "finance_us"),
    # R17 incident tools: each needs its permission in the scope (another city's or country's admin, a viewer,
    # support and finance where they lack it are refused); a valid body with a reason and confirm.
    ("POST", "/api/v1/incidents/kitchens/{restaurant_id}/pause"): admin(
        "ops_boi", "cm_us", "viewer", "support_hyd", "finance_in", body=lambda c: {"reason": "sweep check", "confirm": True}),
    ("POST", "/api/v1/incidents/kitchens/{restaurant_id}/resume"): admin(
        "ops_boi", "cm_us", "viewer", "support_hyd", "finance_in", body=lambda c: {"reason": "sweep check", "confirm": True}),
    ("GET", "/api/v1/incidents/kitchens/paused"): admin(),
    ("GET", "/api/v1/incidents/ordering-pauses/active"): public(
        "the website and app banner: where ordering is paused and the customers' note, never the admin's reason (R17)"),
    ("GET", "/api/v1/incidents/ordering-pauses"): admin(),
    ("POST", "/api/v1/incidents/ordering-pauses"): admin(
        "ops_boi", "cm_us", "viewer", "support_hyd", "finance_in",
        body=lambda c: {"scope": "IN-TG-HYD", "reason": "sweep check", "confirm": True}),
    # R21: a real (already ended) Hyderabad pause, so another city's or country's admin is checked too
    ("POST", "/api/v1/incidents/ordering-pauses/{pause_id}/end"): admin(
        "ops_boi", "cm_us", "viewer", "support_hyd", "finance_in", body=lambda c: {"reason": "sweep check", "confirm": True}),
    ("POST", "/api/v1/incidents/refunds/preview"): admin("ops_boi", "cm_us", "viewer", "support_hyd", "finance_us", body=_bulk),
    ("POST", "/api/v1/incidents/refunds"): admin(
        "ops_boi", "cm_us", "viewer", "support_hyd", "finance_us",
        body=lambda c: {**_bulk(c), "reason": "sweep check", "confirm": True}),
    ("GET", "/api/v1/incidents/refunds"): admin(),
    # R21: a real Hyderabad bulk refund (rejected, so nothing can run), not a made-up id
    ("GET", "/api/v1/incidents/refunds/{refund_id}"): admin("ops_boi", "cm_us", "finance_us"),
    ("POST", "/api/v1/incidents/refunds/{refund_id}/approve"): admin(
        "ops_boi", "cm_us", "viewer", "support_hyd", "finance_us", body=lambda c: {"note": "sweep check", "confirm": True}),
    ("POST", "/api/v1/incidents/refunds/{refund_id}/reject"): admin(
        "ops_boi", "cm_us", "viewer", "support_hyd", "finance_us", body=lambda c: {"note": "sweep check", "confirm": True}),
    ("GET", "/api/v1/incidents/messages/templates"): admin("viewer", "support_hyd", "finance_in"),
    ("POST", "/api/v1/incidents/messages/preview"): admin(
        "ops_boi", "cm_us", "viewer", "support_hyd", "finance_in", body=lambda c: {"city": "IN-TG-HYD", "template": "payment_problem"}),
    ("POST", "/api/v1/incidents/messages"): admin(
        "ops_boi", "cm_us", "viewer", "support_hyd", "finance_in",
        body=lambda c: {"city": "IN-TG-HYD", "template": "payment_problem", "reason": "sweep check", "confirm": True}),
    ("GET", "/api/v1/incidents/messages"): admin(),
    ("GET", "/api/v1/incidents/log"): admin(),
}


# ── resources owned by the "own" actors ─────────────────────────────────────

@dataclass
class Ctx:
    tokens: dict[str, dict]
    order: str = ""
    spice: str = ""
    item: str = ""
    group: str = ""
    address: str = ""
    quote: str = ""
    intent: str = ""
    intent_provider_id: str = ""
    rule: str = ""
    zone: str = ""
    run: str = ""
    statement: str = ""
    assignment: str = ""
    rider_doc: str = ""
    rider_doc_key: str = ""
    customer_id: str = ""
    rider_id: str = ""
    ticket: str = ""
    payment_method: str = ""
    legal_doc: str = ""
    help_article: str = ""
    # R21: real rows for the ids the sweep used to make up (a refusal for a missing row proves nothing)
    offer: str = ""
    tier_change: str = ""
    pause: str = ""
    bulk_refund: str = ""
    message: str = ""
    dispute: str = ""  # R39
    category: str = ""  # R43

    def path(self, template: str) -> str:
        values = {"order_id": self.order, "restaurant_id": self.spice, "item_id": self.item, "group_id": self.group, "category_id": self.category,
                  "address_id": self.address, "quote_id": self.quote, "payment_intent_id": self.intent,
                  "rule_id": self.rule, "zone_id": self.zone, "run_id": self.run, "statement_id": self.statement,
                  "assignment_id": self.assignment, "user_id": self.customer_id, "rider_id": self.rider_id,
                  "offer_id": self.offer, "slug": "spice-route-kitchen-madhapur",
                  "document_id": self.rider_doc, "ticket_id": self.ticket, "change_id": self.tier_change,
                  "payment_method_id": self.payment_method, "article_id": self.help_article, "topic": "orders", "kind": "restaurant", "target_id": self.spice,
                  "doc_id": self.legal_doc, "number": "1",
                  "day": (date.today() + timedelta(days=30)).isoformat(),
                  "pause_id": self.pause, "refund_id": self.bulk_refund, "message_id": self.message, "dispute_id": self.dispute,
                  "country": "IN", "region": "IN-TG", "city": "IN-TG-HYD", "code": "IN-TG-HYD",
                  "name": "customer-signed-in", "fixture_id": "0" * 32,
                  "alert_id": "00000000-0000-0000-0000-000000000000"}  # R87: no such alert (404 past the role check)
        return template.format(**values)


def _routes() -> list[tuple[str, str]]:
    from fastapi.routing import APIRoute

    from core_api.main import app

    out = set()
    for r in app.routes:
        if isinstance(r, APIRoute):
            out |= {(m, r.path) for m in r.methods}
        elif type(r).__name__ == "_IncludedRouter":
            out |= {(m, c.path) for c in r.effective_route_contexts() for m in (c.methods or ())}
    return sorted((m, p) for m, p in out if m != "HEAD")


# The markets paths name their code differently per level; POLICY uses readable placeholders.
_ALIASES = {"/api/v1/markets/countries/{code}": "/api/v1/markets/countries/{country}",
            "/api/v1/markets/countries/{code}/regions": "/api/v1/markets/countries/{country}/regions",
            "/api/v1/markets/regions/{code}": "/api/v1/markets/regions/{region}",
            "/api/v1/markets/regions/{code}/cities": "/api/v1/markets/regions/{region}/cities",
            "/api/v1/markets/cities/{code}": "/api/v1/markets/cities/{city}",
            "/api/v1/markets/cities/{code}/zones": "/api/v1/markets/cities/{city}/zones",
            "/api/v1/rules/offers/budgets/{level}/{code}": "/api/v1/rules/offers/budgets/city/{city}"}


def routes() -> list[tuple[str, str]]:
    return [(m, _ALIASES.get(p, p)) for m, p in _routes()]


@pytest.fixture(scope="module")
def ctx() -> Ctx:  # type: ignore[misc]
    """Built once in its own event loop; every test then runs in a fresh one."""
    import asyncio

    c = asyncio.run(_build())
    yield c
    asyncio.run(_teardown(c))


async def _teardown(c: Ctx) -> None:
    from core_api.main import app
    from shared.db import engine
    from shared.redis import close_redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.post(f"/api/v1/rules/{c.rule}/end", headers=_h(c, "cm_in"), json={})
        if c.offer:
            await client.post(f"{R.format(restaurant_id=c.spice)}/offers/{c.offer}/end", headers=_h(c, "partner"))
    if c.tier_change:
        from sqlalchemy import text

        from shared.db import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            await db.execute(text("UPDATE restaurant_tier_changes SET status = 'rejected' WHERE id = :i AND status = 'pending'"),
                             {"i": c.tier_change})
            await db.commit()
    await close_redis()
    await engine.dispose()


def _h(c: Ctx, actor: str) -> dict:
    return {k: v for k, v in c.tokens[actor].items() if k != "_id"}


async def _build() -> Ctx:
    from sqlalchemy import text

    from core_api.integration.test_orders_flow import assign, move, new_order, pay
    from core_api.main import app
    from shared.db import AsyncSessionLocal, engine
    from shared.redis import close_redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        from core_api.modules.identity.api.v1.auth import limiter

        tokens = {}
        for name, (email, pw) in ACTORS.items():
            limiter.reset()
            r = await login_response(client, email, pw)
            assert r.status_code == 200, (email, r.text)
            tokens[name] = {"Authorization": f"Bearer {r.json()['access_token']}", "_id": r.json()["user"]["id"]}
        c = Ctx(tokens)
        h = {k: v for k, v in tokens["customer"].items() if k != "_id"}
        order = await new_order(client, h)
        intent = await pay(client, h, order)
        partner = {k: v for k, v in tokens["partner"].items() if k != "_id"}
        rider = {k: v for k, v in tokens["rider"].items() if k != "_id"}
        for s in ("accepted", "preparing", "ready"):
            await move(client, partner, order["id"], s)
        await assign(client, order["id"], rider)
        for s in ("picked_up", "delivered"):
            await move(client, rider, order["id"], s)
        c.order, c.intent = order["id"], intent["payment_intent_id"]
        c.intent_provider_id = intent.get("provider_payment_id") or intent.get("razorpay_order_id") or "order_x"
        c.spice = order["restaurant_id"]
        c.item = order["items"][0]["menu_item_id"]
        c.customer_id, c.rider_id = tokens["customer"]["_id"], tokens["rider"]["_id"]
        r = await client.post("/api/v1/me/addresses", headers=h, json={"street": "Sweep", "city": "Hyderabad"})
        c.address = r.json()["id"]
        r = await client.post("/api/v1/me/payment-methods", headers=h, json={
            "provider": "fake", "provider_token": f"pm_fake_{uuid.uuid4().hex[:12]}", "brand": "visa", "last4": "4242",
            "exp_month": 12, "exp_year": date.today().year + 3})
        c.payment_method = r.json()["id"]
        r = await client.post("/api/v1/pricing/quote", headers=h, json={
            "restaurant_id": c.spice, "items": _items(c), "deliver_to": {"lat": 17.4483, "lng": 78.3915}})
        c.quote = r.json()["quote_id"]
        r = await client.post(f"{R.format(restaurant_id=c.spice)}/option-groups", headers=partner, json=OPTION_GROUP)
        c.group = r.json()["id"]
        r = await client.get(f"{R.format(restaurant_id=c.spice)}/menu/manage", headers=partner)  # R43
        c.category = r.json()["categories"][0]["id"]
        r = await client.post(f"{R.format(restaurant_id=c.spice)}/callback", headers=partner, json={"topic": "other", "note": "Access sweep"})
        c.ticket = r.json()["id"]
        # R21: a kitchen offer that never applies (minimum far above any cart); ended in teardown
        r = await client.post(f"{R.format(restaurant_id=c.spice)}/offers", headers=partner, json={
            "template": "free_delivery", "name": "Access sweep offer", "weekly_cap": "1", "min_subtotal": "999999"})
        assert r.status_code == 201, r.text
        c.offer = next(o["id"] for o in r.json() if o["name"] == "Access sweep offer")
        cm = {k: v for k, v in tokens["cm_in"].items() if k != "_id"}
        r = await client.post("/api/v1/rules", headers=cm, json={
            "family": "business", "template": "cancel_window", "params": {"minutes": 2}, "name": "Access sweep",
            "scope_level": "city", "scope_id": "IN-TG-HYD"})
        c.rule = r.json()["id"]
        async with AsyncSessionLocal() as db:
            c.zone = str((await db.execute(text(
                "SELECT z.id FROM zones z JOIN cities ci ON ci.id = z.city_id WHERE ci.code = 'IN-TG-HYD' LIMIT 1"))).scalar())
            row = (await db.execute(text(
                "SELECT d.id, d.file_key FROM rider_documents d JOIN users u ON u.id = d.rider_id "
                "WHERE u.email = 'rider1.hyd@example.com' AND d.kind = 'licence'"))).one()
            c.rider_doc, c.rider_doc_key = str(row[0]), row[1]
            c.legal_doc = str((await db.execute(text(  # India's seeded Terms (R8 F10)
                "SELECT id FROM legal_documents WHERE country = 'IN' AND kind = 'terms' AND language = 'en' "
                "ORDER BY version DESC NULLS LAST LIMIT 1"))).scalar())
            # an India help article (F9): India's to edit, not the US's
            c.help_article = str((await db.execute(text(
                "SELECT id FROM help_articles WHERE slug = 'ways-to-pay' AND country = 'IN' AND language = 'en'"))).scalar())
            c.assignment = str((await db.execute(text(
                "SELECT a.id FROM admin_role_assignments a JOIN users u ON u.id = a.user_id "
                "WHERE u.email = 'ops.hyd@example.com' LIMIT 1"))).scalar())
            # R21: a quick message on the order, an ended pause and a rejected bulk refund in Hyderabad,
            # and a pending tier change for Spice Route (rejected in teardown).
            from datetime import UTC, datetime

            from core_api.modules.incidents.models import BulkRefund, OrderingPause
            from core_api.modules.orders.models.message import OrderMessage
            from core_api.modules.rules.models import TierChange

            msg = OrderMessage(order_id=uuid.UUID(c.order), sender_id=uuid.UUID(c.customer_id), sender_role="customer",
                               preset="outside", text="I'm outside")
            ops_id, fin_id, cm_id = (uuid.UUID(tokens[a]["_id"]) for a in ("ops_hyd", "finance_in", "cm_in"))
            pause = OrderingPause(scope="IN-TG-HYD", area="Hyderabad", reason="Access sweep", created_by=ops_id,
                                  ended_at=datetime.now(UTC), ended_by=ops_id)
            bulk = BulkRefund(market_city="IN-TG-HYD", filters={}, mode="full", reason="Access sweep", orders=[], count=0,
                              total=0, currency="INR", status="rejected", requested_by=fin_id, results=[])
            tier = TierChange(restaurant_id=uuid.UUID(c.spice), from_tier=None, to_tier="C", note="Access sweep",
                              scope="IN-TG-HYD", status="pending", requested_by=cm_id)
            db.add_all([msg, pause, bulk])
            if not (await db.execute(text("SELECT 1 FROM restaurant_tier_changes WHERE restaurant_id = :r AND status = 'pending'"),
                                     {"r": c.spice})).first():
                db.add(tier)
            await db.flush()
            c.message, c.pause, c.bulk_refund = str(msg.id), str(pause.id), str(bulk.id)
            c.tier_change = str(tier.id) if tier.id else str((await db.execute(text(
                "SELECT id FROM restaurant_tier_changes WHERE restaurant_id = :r AND status = 'pending'"), {"r": c.spice})).scalar())
            # A payout run in the distant past with statements for Spice Route and the rider.
            from core_api.modules.finance.models import PayoutRun, PayoutStatement

            # Pick a random past week, then step past any week an earlier build already used
            # (payout runs are unique per country and period).
            start = date(2001, 1, 1) + timedelta(weeks=uuid.uuid4().int % 500)
            while (await db.execute(text("SELECT 1 FROM payout_runs WHERE country = 'IN' AND period_start = :s"),
                                    {"s": start})).first():
                start += timedelta(weeks=1)
            run = PayoutRun(country="IN", currency="INR", period_start=start, period_end=start + timedelta(days=7),
                            status="draft", totals={}, created_by=uuid.UUID(c.customer_id))
            db.add(run)
            await db.flush()
            st = PayoutStatement(run_id=run.id, payee_type="restaurant", payee_id=uuid.UUID(c.spice),
                                 payee_name="Spice Route Kitchen", currency="INR", amount=0, summary={}, lines=[])
            db.add(st)
            await db.flush()
            run_id, st_id = run.id, st.id
            # R39: a chargeback on the sweep's order (Spice Route, Hyderabad)
            from core_api.modules.payments.models import PaymentDispute

            dispute = PaymentDispute(provider="fake", provider_dispute_id=f"dp_sweep_{uuid.uuid4().hex[:12]}",
                                     order_id=uuid.UUID(c.order), restaurant_id=uuid.UUID(c.spice), country="IN",
                                     market_city="IN-TG-HYD", currency="INR", amount=45000, reason="product_unacceptable",  # R41: ₹450, a real order size
                                     status="needs_response", held=0, restaurant_loss=0, platform_loss=0, evidence=[])
            db.add(dispute)
            await db.flush()
            dispute_id = dispute.id
            await db.commit()
            c.run, c.statement, c.dispute = str(run_id), str(st_id), str(dispute_id)
    await close_redis()
    await engine.dispose()
    return c


@pytest.fixture
async def client():  # type: ignore[no-untyped-def]
    from core_api.main import app
    from shared.db import engine
    from shared.redis import close_redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await close_redis()
    await engine.dispose()


async def call(client: AsyncClient, c: Ctx, method: str, template: str, actor: str | None, headers: dict | None = None):  # type: ignore[no-untyped-def]
    p = POLICY[(method, template)]
    h = {k: v for k, v in (c.tokens[actor] if actor else {}).items() if k != "_id"}
    kw: dict[str, Any] = {"headers": {**h, **(headers or {})}}
    if p.body:
        kw["json"] = p.body(c)
    if p.params:
        kw["params"] = p.params(c)
    if p.files:
        kw["files"] = p.files
    return await client.request(method, c.path(template), **kw)


# ── the tests ────────────────────────────────────────────────────────────────

def test_every_route_has_a_policy() -> None:
    have = set(routes())
    missing = sorted(have - set(POLICY))
    stale = sorted(set(POLICY) - have)
    assert not missing, f"routes with no access policy (add them to POLICY): {missing}"
    assert not stale, f"POLICY entries for routes that no longer exist: {stale}"


PROTECTED = [k for k, p in POLICY.items() if p.kind != "public"]


@pytest.mark.parametrize(("method", "path"), PROTECTED, ids=[f"{m} {p}" for m, p in PROTECTED])
async def test_no_token_is_refused(client: AsyncClient, ctx: Ctx, method: str, path: str) -> None:
    r = await call(client, ctx, method, path, None)
    want = {401} if POLICY[(method, path)].kind == "signed" else NO_TOKEN
    assert r.status_code in want, f"{method} {path} without a token → {r.status_code} {r.text[:200]}"


SIGNED = [k for k, p in POLICY.items() if p.kind == "signed"]


@pytest.mark.parametrize(("method", "path"), SIGNED, ids=[f"{m} {p}" for m, p in SIGNED])
async def test_internal_endpoints_refuse_user_tokens(client: AsyncClient, ctx: Ctx, method: str, path: str) -> None:
    for actor in ("customer", "rider", "ops_hyd"):
        r = await call(client, ctx, method, path, actor)
        assert r.status_code == 401, f"{method} {path} as {actor} → {r.status_code}"


CASES = [(m, p, a) for (m, p), pol in POLICY.items() for a in pol.refused]


@pytest.mark.parametrize(("method", "path", "actor"), CASES, ids=[f"{m} {p} as {a}" for m, p, a in CASES])
async def test_wrong_role_or_someone_elses_resource_is_refused(client: AsyncClient, ctx: Ctx, method: str, path: str,
                                                               actor: str) -> None:
    r = await call(client, ctx, method, path, actor)
    assert r.status_code in REFUSED, f"{method} {path} as {actor} → {r.status_code} {r.text[:300]}"


ADMIN_ROUTES = [k for k, p in POLICY.items() if p.kind == "admin"]


@pytest.mark.parametrize(("method", "path"), ADMIN_ROUTES, ids=[f"{m} {p}" for m, p in ADMIN_ROUTES])
async def test_admin_routes_need_the_second_step(client: AsyncClient, ctx: Ctx, method: str, path: str) -> None:
    """Round 8 D5: an admin's token made without the second step (e.g. one from before
    two-step sign-in shipped) opens no admin route, whatever roles it names."""
    from core_api.modules.identity.service.security import create_access_token

    token, _ = create_access_token(ctx.tokens["ops_hyd"]["_id"], "ops.hyd@example.com", "admin", "IN",
                                   ["city_ops@IN-TG-HYD", "super_admin@*"], mfa=False)
    r = await call(client, ctx, method, path, None, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code in REFUSED, f"{method} {path} without the second step → {r.status_code} {r.text[:200]}"


def test_public_routes_are_deliberate() -> None:
    assert all(p.why for p in POLICY.values() if p.kind == "public")


# ── every admin role × every country (R27) ──────────────────────────────────
# R26: a viewer the console called "Viewer (IN)" read US finance. Every admin read
# (each GET an admin may call, found from POLICY, so a new route is swept the day
# it lands) is asked for India's data by every scoped role in every country. An
# admin from the other country is refused when the path names India's resource,
# and otherwise gets a 2xx answer with nothing of India in it (lists are cut to
# their scopes). Every admin also never sees the other country's data in any
# answer. A new role in shared/authz.py without a row here fails the sweep.

COUNTRY_ADMINS: dict[str, dict[str, str]] = {  # role → country → actor
    "country_manager": {"IN": "cm_in", "US": "cm_us"},
    "city_ops": {"IN": "ops_hyd", "US": "ops_boi"},
    "support_agent": {"IN": "support_hyd", "US": "support_boi"},
    "finance": {"IN": "finance_in", "US": "finance_us"},
    "viewer": {"IN": "viewer", "US": "viewer_us"},
}
# What gives a country's data away in an answer: its market codes, its seeded city, its currency.
MARKERS = {"IN": ("IN-TG", "Hyderabad", "INR"), "US": ("US-ID", "Boise", "USD")}
OTHER = {"IN": "US", "US": "IN"}
# Reads whose answer names both countries on purpose: route → why.
BOTH_COUNTRIES_BY_DESIGN: dict[tuple[str, str], str] = {
    ("GET", "/api/v1/admin/all-countries/totals"): "spec 03 section 6: every country's totals (numbers only), "
                                                    "finance and super admins only",
}
# Reads that name India's resource outside the path (the sweep's own resources are all India's).
RESOURCE_IN_QUERY = {("GET", "/api/v1/uploads/view")}

ADMIN_READS = sorted(k for k, p in POLICY.items()
                     if k[0] == "GET" and (p.kind == "admin" or (p.kind == "user" and "ops_boi" in p.refused)))
SCOPED = [(m, p, role, country) for m, p in ADMIN_READS for role in COUNTRY_ADMINS for country in ("IN", "US")]


def scoping_problem(method: str, path: str, country: str, status: int, body: str) -> str | None:
    """Why an answer to an admin from ``country`` breaks country scoping (None: it doesn't).
    Every sweep request asks for India's data."""
    if status in REFUSED:
        return None
    names_resource = "{" in path or (method, path) in RESOURCE_IN_QUERY
    if country != "IN" and names_resource:
        return f"answered {status}: a {country} admin read India's resource"
    if not 200 <= status < 300:  # India's own admins may get a business error (a rule that isn't a commission rule)
        return None if country == "IN" else f"answered {status}: neither refused nor an answer"
    if (method, path) in BOTH_COUNTRIES_BY_DESIGN:
        return None
    leaked = [m for m in MARKERS[OTHER[country]] if m in body]
    return f"a {country} admin's answer shows {OTHER[country]} data ({', '.join(leaked)})" if leaked else None


def test_every_admin_role_is_swept_in_every_country() -> None:
    from shared import authz

    assert set(COUNTRY_ADMINS) == set(authz.ROLES) - {"super_admin"}, "add the new role's admins to COUNTRY_ADMINS"
    assert all(set(c) == {"IN", "US"} for c in COUNTRY_ADMINS.values())
    assert len(ADMIN_READS) > 40, ADMIN_READS  # the sweep found the admin reads


@pytest.mark.parametrize(("method", "path", "role", "country"), SCOPED,
                         ids=[f"{m} {p} as {r} {c}" for m, p, r, c in SCOPED])
async def test_admins_see_only_their_countrys_data(client: AsyncClient, ctx: Ctx, method: str, path: str,
                                                   role: str, country: str) -> None:
    r = await call(client, ctx, method, path, COUNTRY_ADMINS[role][country])
    problem = scoping_problem(method, path, country, r.status_code, r.text)
    assert problem is None, f"{method} {path} as {role} ({country}): {problem}: {r.text[:300]}"


# ── canaries: the sweep must catch holes planted on purpose ──────────────────
# A sweep that finds nothing proves nothing until it has caught one (PLAYBOOK
# rule 34). Each canary adds a broken route to the app for one test, runs the
# sweep's own check on it, and requires the check to fail.

CANARY = "/api/v1/__canary/orders/{order_id}"


def _plant(endpoint, policy: Policy | None):  # type: ignore[no-untyped-def]
    from fastapi.routing import APIRoute

    from core_api.main import app

    route = APIRoute(CANARY, endpoint, methods=["GET"])
    app.router.routes.append(route)
    if policy:
        POLICY[("GET", CANARY)] = policy
    return route


def _unplant(route) -> None:  # type: ignore[no-untyped-def]
    from core_api.main import app

    app.router.routes.remove(route)
    POLICY.pop(("GET", CANARY), None)


async def _order_for_anyone(order_id: uuid.UUID) -> dict:
    """Hole 1: no sign-in at all."""
    from core_api.modules.orders.models.order import Order
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        o = await db.get(Order, order_id)
        return {"id": str(o.id), "total": float(o.total)} if o else {}


def test_canary_a_route_without_a_policy_is_caught() -> None:
    route = _plant(_order_for_anyone, None)
    try:
        assert ("GET", CANARY) in set(routes()) - set(POLICY), "the policy check missed a new route"
    finally:
        _unplant(route)


async def test_canary_a_route_without_sign_in_is_caught(client: AsyncClient, ctx: Ctx) -> None:
    route = _plant(_order_for_anyone, user("other_customer"))
    try:
        r = await call(client, ctx, "GET", CANARY, None)
        assert r.status_code not in NO_TOKEN, "test_no_token_is_refused would have passed an open route"
    finally:
        _unplant(route)


async def test_canary_a_missing_ownership_check_is_caught(client: AsyncClient, ctx: Ctx) -> None:
    from typing import Annotated

    from fastapi import Depends

    from core_api.modules.orders.api.dependencies import CurrentUser, get_current_user

    async def any_signed_in_user(order_id: uuid.UUID, user: Annotated[CurrentUser, Depends(get_current_user)]) -> dict:
        """Hole 2: signed in, but nobody checks whose order it is."""
        return await _order_for_anyone(order_id)

    route = _plant(any_signed_in_user, user("other_customer"))
    try:
        assert (await call(client, ctx, "GET", CANARY, None)).status_code in NO_TOKEN  # sign-in is checked...
        r = await call(client, ctx, "GET", CANARY, "other_customer")
        assert r.status_code == 200 and r.json().get("id") == ctx.order, r.text  # ...ownership isn't
        assert r.status_code not in REFUSED, "test_wrong_role_or_someone_elses_resource_is_refused would have passed"
    finally:
        _unplant(route)


async def test_canary_an_admin_list_without_scoping_is_caught(client: AsyncClient, ctx: Ctx) -> None:
    from typing import Annotated

    from fastapi import Depends

    from core_api.modules.identity.api.dependencies import AdminContext, get_admin

    async def every_city(admin: Annotated[AdminContext, Depends(get_admin)]) -> list[dict]:
        """Hole 3: any admin, every country's rows (no scopes_with)."""
        return [{"city": "IN-TG-HYD", "currency": "INR"}, {"city": "US-ID-BOI", "currency": "USD"}]

    from fastapi.routing import APIRoute

    from core_api.main import app

    route = APIRoute("/api/v1/__canary/cities", every_city, methods=["GET"])
    app.router.routes.append(route)
    POLICY[("GET", "/api/v1/__canary/cities")] = admin()
    try:
        r = await call(client, ctx, "GET", "/api/v1/__canary/cities", "cm_us")
        assert r.status_code == 200, r.text
        caught = scoping_problem("GET", "/api/v1/__canary/cities", "US", r.status_code, r.text)
        assert caught, "test_admins_see_only_their_countrys_data would have passed a list that ignores scopes"
        assert scoping_problem("GET", CANARY, "US", 200, "{}"), "a US admin reading India's order must be caught"
    finally:
        app.router.routes.remove(route)
        POLICY.pop(("GET", "/api/v1/__canary/cities"), None)
