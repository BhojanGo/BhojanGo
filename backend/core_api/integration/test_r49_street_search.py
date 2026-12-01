"""R49 (the R48 rehearsal's S2): the address box finds streets (no paid API: the fake geocoder in CI, a
Nominatim-compatible one elsewhere), each placed in the open delivery area that contains it, with its postcode;
areas and cities still work."""
import os

import pytest
from httpx import AsyncClient

from core_api.integration.test_orders_flow import client  # noqa: F401

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


@pytest.mark.parametrize("q,city,street,postal", [
    ("800 W Main St", "US-ID-BOI", "800 West Main Street", "83702"),
    ("Road No 36", "IN-TG-HYD", "Road Number 36", "500033"),
])
async def test_a_street_is_found_inside_an_open_area_with_its_postcode(client: AsyncClient, q, city, street, postal) -> None:  # noqa: F811
    hits = (await client.get("/api/v1/markets/areas", params={"q": q})).json()
    first = hits[0]
    assert (first["kind"], first["city_code"], first["street"], first["postal_code"], first["served"]) == ("street", city, street, postal, True), hits
    assert first["label"].startswith(street) and first["area"], first


async def test_areas_and_cities_still_answer_and_a_name_is_not_a_street(client: AsyncClient) -> None:  # noqa: F811
    hits = (await client.get("/api/v1/markets/areas", params={"q": "Downtown"})).json()
    assert hits and all(h["kind"] == "area" for h in hits) and any(h["city_code"] == "US-ID-BOI" for h in hits)
    hits = (await client.get("/api/v1/markets/areas", params={"q": "Hyderabad"})).json()
    assert hits and all(h["kind"] == "area" for h in hits)
    assert (await client.get("/api/v1/markets/areas", params={"q": "9 Nowhere Lane"})).json() == []
