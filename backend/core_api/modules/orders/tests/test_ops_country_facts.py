"""R80: the admin overview's country facts come from the Markets record, never from the country code."""
from types import SimpleNamespace

from core_api.modules.orders.api.v1.ops import country_facts


def _country(**kw):
    base = {"code": "ZZ", "tax_regime": "gst", "payment_providers": ["razorpay"], "settings": {}}
    return SimpleNamespace(**{**base, **kw})


def test_licence_rule_follows_the_setting_not_the_code() -> None:
    assert country_facts(_country(code="ZZ", settings={"fssai_required": True}))["compliance"] == "FSSAI licence required for every restaurant"
    assert country_facts(_country(code="IN", settings={}))["compliance"] == "No extra rules"


def test_tax_and_payments_from_the_record() -> None:
    f = country_facts(_country(tax_regime="us_sales_tax", payment_providers=["stripe"], settings={"food_permit_required": True}))
    assert f == {"tax": "Sales tax (Stripe Tax)", "payments": "Stripe", "compliance": "Food permit required for every restaurant"}


def test_several_rules_and_unset_fields() -> None:
    f = country_facts(_country(tax_regime="", payment_providers=[], settings={"fssai_required": True, "sms_dlt_required": True}))
    assert f["tax"] == "Not set" and f["payments"] == "Not set"
    assert f["compliance"] == "FSSAI licence required for every restaurant · DLT-registered SMS"
