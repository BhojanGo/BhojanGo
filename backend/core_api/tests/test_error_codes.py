"""R59: refusals a customer reads carry a stable error code, the English text stays as it was, and the catalog the
apps translate from (packages/i18n apierr.*) matches this table in all 8 languages."""
import json
import re
from pathlib import Path

from core_api.modules.catalog.service.cart import CartError
from core_api.modules.pricing.api.v1.pricing import _unprocessable
from core_api.modules.pricing.service.quotes import QuoteError, refuse
from shared.error_codes import MESSAGES, text

MESSAGES_DIR = Path(__file__).resolve().parents[3] / "packages" / "i18n" / "messages"
LANGS = ("en", "es", "hi", "te", "ta", "kn", "mr", "bn")
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _catalog(lang: str) -> dict:
    return json.loads((MESSAGES_DIR / f"{lang}.json").read_text(encoding="utf-8"))["apierr"]


def test_every_code_is_translated_in_all_eight_languages_with_the_same_placeholders():
    for lang in LANGS:
        cat = _catalog(lang)
        assert set(cat) == set(MESSAGES), f"{lang}: {set(cat) ^ set(MESSAGES)}"
        for code, english in MESSAGES.items():
            assert set(PLACEHOLDER.findall(cat[code])) == set(PLACEHOLDER.findall(english)), f"{lang} {code}"


def test_the_english_catalog_is_the_text_the_api_sends():
    assert _catalog("en") == MESSAGES


def test_the_english_messages_did_not_change():
    assert text("CITY_NOT_FOUND") == "City not found"
    assert text("NOT_DELIVERING") == "We don't deliver here yet"
    assert text("PICKUP_OFF", name="Dosa Co.") == "Dosa Co. doesn't take pickup orders"
    assert text("ITEM_SOLD_OUT", name="Masala Dosa") == "Masala Dosa is sold out today"
    assert text("ORDERING_PAUSED_IN", area="Hyderabad") == "Ordering in Hyderabad is paused for now while we fix a problem."


def test_a_quote_refusal_is_422_with_its_code_and_details():
    e = refuse("PICKUP_OFF", name="Dosa Co.")
    assert e.code == "PICKUP_OFF" and str(e) == "Dosa Co. doesn't take pickup orders"
    assert _unprocessable(e).detail == {"name": "Dosa Co.", "code": "PICKUP_OFF", "message": "Dosa Co. doesn't take pickup orders"}
    # a refusal without a code keeps the old shape and the English message
    assert _unprocessable(QuoteError("City not found")).detail == {"code": "CANNOT_QUOTE", "message": "City not found"}


def test_every_quote_refusal_code_can_be_built():
    details = {"name": "X", "city": "X", "zone": "X", "reason": "x", "area": "X", "from_time": "1", "until_time": "2"}
    for code in MESSAGES:
        e = refuse(code, **{k: v for k, v in details.items() if "{" + k + "}" in MESSAGES[code]})
        assert e.code == code and "{" not in str(e)


def test_a_cart_error_keeps_its_code_for_the_quote():
    from core_api.modules.catalog.service.cart import _refuse

    e = _refuse("ITEM_SOLD_OUT", name="Masala Dosa")
    assert isinstance(e, CartError) and e.code == "ITEM_SOLD_OUT" and e.details == {"name": "Masala Dosa"}
    assert str(e) == "Masala Dosa is sold out today"
    assert CartError("Pick at most 2 for sides").code == "CANNOT_QUOTE"


def test_an_order_refused_at_checkout_keeps_QUOTE_INVALID_and_says_why():
    from core_api.modules.orders.service.order import _quote_invalid

    h = _quote_invalid(refuse("PRICES_CHANGED"))
    assert h.status_code == 409
    assert h.detail == {"code": "QUOTE_INVALID", "message": "Prices have changed since you opened your cart; please review the new total",
                        "reason": "PRICES_CHANGED"}
