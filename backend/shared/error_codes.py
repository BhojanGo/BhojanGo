"""R59: stable error codes for refusals a customer reads (quote, cart, locate).

The English text stays what it always was (older clients, logs, support); each refusal also carries its ``code`` and
the ``details`` that fill the {placeholders}, and the apps and the website show their own translation of
``errors.<CODE>`` (packages/i18n/messages, all 8 languages), falling back to the English message for a code they
don't know. tests/test_error_codes.py keeps this table and the English catalog identical.
"""
from __future__ import annotations

MESSAGES: dict[str, str] = {
    # the quote
    "CITY_NOT_FOUND": "City not found",
    "ADDRESS_NOT_ON_MAP": "We couldn't find that address on the map; drop a pin instead",
    "PICKUP_OFF": "{name} doesn't take pickup orders",
    "RESTAURANT_NOT_ON_MAP": "This restaurant isn't on the map yet",
    "CHOOSE_ADDRESS": "Choose where to deliver",
    "NOT_DELIVERING": "We don't deliver here yet",
    "CITY_NOT_LIVE": "We're not delivering in {city} yet",
    "ZONE_PAUSED": "Delivery in {zone} is paused: {reason}",
    "ORDERING_PAUSED": "Ordering is paused for now while we fix a problem.",
    "ORDERING_PAUSED_IN": "Ordering in {area} is paused for now while we fix a problem.",
    "RESTAURANT_TOO_FAR": "This restaurant doesn't deliver to that address",
    "QUOTE_EXPIRED": "This quote has expired; we'll price your cart again",
    "PRICES_CHANGED": "Prices have changed since you opened your cart; please review the new total",
    "QUOTE_NOT_YOURS": "This quote isn't yours",
    "CART_CHANGED": "Your cart changed after it was priced; please review the new total",
    "QUOTE_TAMPERED": "This quote has been tampered with",
    "QUOTE_USED": "This quote was already used",
    "OFFER_ENDED": "This offer has just ended; we'll price your cart again",
    # the cart
    "RESTAURANT_NOT_TAKING_ORDERS": "This restaurant isn't taking orders",
    "ITEM_GONE": "An item in your cart is no longer on the menu",
    "ITEM_SOLD_OUT": "{name} is sold out today",
    "ITEM_NOT_SERVED_NOW": "{name} is served {from_time}–{until_time}",
    "QUANTITY_RANGE": "Quantity must be between 1 and 50",
    "OPTION_UNAVAILABLE": "{name} is unavailable today",
    # an order refused at checkout (HTTP 409 QUOTE_INVALID carries one of the quote codes above as ``reason``)
    "QUOTE_INVALID": "Your cart changed; please review the new total",
}


def text(code: str, **details: object) -> str:
    """The English message for ``code`` with its details filled in."""
    return MESSAGES[code].format(**details)
