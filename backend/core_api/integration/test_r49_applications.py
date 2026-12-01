"""R49, found by this round's functional run: a view-only admin can read a restaurant's application (and is told who
approves; approving still needs partners.edit), and an owner who deletes their account takes their unfinished
application out of the admins' queue (it stayed "applying" for good)."""
import os

import pytest
from httpx import AsyncClient

from core_api.integration.test_orders_flow import client, login  # noqa: F401
from core_api.integration.test_signup import new_number

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


async def test_a_viewer_reads_an_application_and_a_deleted_owner_s_leaves_the_queue(client: AsyncClient) -> None:  # noqa: F811
    h = await new_number(client)
    r = await client.post("/api/v1/restaurants/apply", headers=h, json={
        "full_name": "R49 Owner", "kitchen_name": "R49 Withdrawn Kitchen", "city_code": "IN-TG-HYD", "street": "Plot 9, Road 12",
        "area": "Banjara Hills", "zip": "500034", "lat": 17.4126, "lng": 78.4400, "cuisines": ["Kerala"]})
    assert r.status_code == 201, r.text
    owner, rid = {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()["restaurant_id"]
    viewer = await login(client, "viewer@example.com", "BhojanGoAdmin1")
    a = await client.get(f"/api/v1/restaurants/{rid}/application", headers=viewer)
    assert a.status_code == 200 and a.json()["name"] == "R49 Withdrawn Kitchen", a.text
    assert (await client.post(f"/api/v1/restaurants/{rid}/approve", headers=viewer)).status_code == 403, "viewing isn't approving"
    ops = await login(client, "ops.hyd@example.com", "BhojanGoAdmin1")
    assert rid in [k["id"] for k in (await client.get("/api/v1/restaurants/admin/pending", headers=ops)).json()]
    assert (await client.delete("/api/v1/users/me", headers=owner)).status_code == 200
    assert rid not in [k["id"] for k in (await client.get("/api/v1/restaurants/admin/pending", headers=ops)).json()], \
        "the deleted owner's application is still waiting"
