"""R49 (the R48 rehearsal's S8): kitchens and partners see the customer's name, or none and the phone's last 4
digits (a phone sign-up gets the placeholder "BhojanGo customer": the card said "BhojanGo")."""
from types import SimpleNamespace

from core_api.modules.orders.api.v1.orders import customer_for_people


def test_a_real_name_is_kept_and_the_placeholder_is_not_a_name() -> None:
    assert customer_for_people(SimpleNamespace(full_name="Priya Sharma", phone="+919000006501")) == {
        "parts": ["Priya", "Sharma"], "phone_last4": "6501"}
    assert customer_for_people(SimpleNamespace(full_name="BhojanGo customer", phone="+12085550650")) == {
        "parts": [], "phone_last4": "0650"}
    assert customer_for_people(SimpleNamespace(full_name="", phone=None)) == {"parts": [], "phone_last4": None}
    assert customer_for_people(None) == {"parts": [], "phone_last4": None}
