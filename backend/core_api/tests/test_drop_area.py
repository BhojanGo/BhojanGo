"""R49 (the R48 rehearsal's S10): an offer says roughly where the drop-off is: the area, or the street's name,
never the flat or unit ("Near Apt 4") nor the house number."""
from core_api.modules.orders.api.v1.internal import drop_area


def test_the_area_or_the_street_never_the_flat() -> None:
    assert drop_area({"street": "800 W Main St, Apt 4", "city": "Boise"}) == "W Main St"
    assert drop_area({"street": "Flat 302, Road No. 36", "city": "Hyderabad"}) == "Road No. 36"
    assert drop_area({"street": "#12, Suite 5", "city": "Boise"}) == "Boise"
    assert drop_area({"street": "Apt 4", "area": "Downtown", "city": "Boise"}) == "Downtown"
    assert drop_area({"landmark": "Jubilee Hills", "street": "Flat 1, Road 2"}) == "Jubilee Hills"
    assert drop_area(None) is None
