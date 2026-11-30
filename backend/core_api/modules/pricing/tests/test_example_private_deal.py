"""R48 (launch rehearsal): the website's "real bill" example never uses an order priced with one restaurant's own
commission deal: the page beside it states the city's terms, and a 15% deal's payout contradicted "Commission: 0%"."""
from core_api.modules.pricing.api.v1.pricing import _private_deal


def test_a_restaurant_commission_rule_is_a_private_deal() -> None:
    assert _private_deal([{"slot": "commission:rate", "scope_level": "restaurant", "scope_id": "r1"}])
    assert _private_deal([{"slot": "fee:delivery", "scope_level": "city"},
                          {"slot": "commission:flat_per_order", "scope_level": "restaurant"}])


def test_city_and_country_terms_and_other_restaurant_rules_are_not() -> None:
    assert not _private_deal([{"slot": "commission:rate", "scope_level": "city"}])
    assert not _private_deal([{"slot": "commission:rate", "scope_level": "country"}])
    assert not _private_deal([{"slot": "offer:discount", "scope_level": "restaurant"}])  # an offer shows on the bill
    assert not _private_deal([])
    assert not _private_deal(None)
