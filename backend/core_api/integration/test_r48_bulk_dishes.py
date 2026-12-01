"""R48: several dishes at once on the tablet (POST /restaurants/{id}/menu-items/bulk): move them to a category,
hide them, show them. US (Boise) and India (Hyderabad). Each dish that changes has its own history row; customers'
menu and search follow at once; all or nothing (a dish that isn't on this menu changes none). Runs against the
migrated test database like the r43 tests."""
from __future__ import annotations

import os
import uuid

import pytest
from httpx import AsyncClient

from core_api.integration.test_r43_menu_editing import (  # noqa: F401  (fixture)
    client,
    history,
    login,
    public_items,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)

MARKETS = [("partner.boi@example.com", "Boise Bowl Co.", "12.50", "US-ID-BOI", "partner.hyd@example.com"),
           ("partner.hyd@example.com", "Spice Route Kitchen", "120", "IN-TG-HYD", "partner.boi@example.com")]


def where(menu: dict, name: str) -> str | None:
    """The customers' menu category a dish is listed under (None: not listed)."""
    for c in menu["categories"]:
        if any(i["name"] == name for i in c["items"]):
            return c["name"]
    return "(none)" if any(i["name"] == name for i in menu["uncategorized_items"]) else None


@pytest.mark.parametrize(("partner_email", "name", "price", "city", "other_partner"), MARKETS)
async def test_move_hide_show_several_dishes(
        client: AsyncClient, partner_email: str, name: str, price: str, city: str, other_partner: str) -> None:  # noqa: F811
    partner = await login(client, partner_email)
    rid = next(r for r in (await client.get("/api/v1/restaurants", params={"limit": 100})).json()["items"] if r["name"] == name)["id"]
    base = f"/api/v1/restaurants/{rid}"
    bulk = f"{base}/menu-items/bulk"
    tag = "Zb" + uuid.uuid4().hex[:6]
    cats: dict[str, dict] = {}
    dishes: dict[str, dict] = {}
    try:
        for k in ("From", "To"):
            r = await client.post(f"{base}/categories", headers=partner, json={"name": f"R48 {k} {tag}"})
            assert r.status_code == 201, r.text
            cats[k] = r.json()
        for k in ("A", "B", "C"):
            r = await client.post(f"{base}/menu-items", headers=partner, json={
                "name": f"R48 {k} {tag}", "price": price, "category": cats["From"]["name"], "category_id": cats["From"]["id"]})
            assert r.status_code == 201, r.text
            dishes[k] = r.json()
        ids = [dishes[k]["id"] for k in ("A", "B", "C")]

        # move A and B: customers see them under "To"; C stays; one history row per dish, old -> new category
        r = await client.post(bulk, headers=partner, json={"item_ids": ids[:2], "action": "move", "category_id": cats["To"]["id"]})
        assert r.status_code == 200, r.text
        assert sorted(r.json()["changed"]) == sorted(ids[:2]) and r.json()["unchanged"] == []
        menu = (await client.get(f"{base}/menu")).json()
        assert [where(menu, f"R48 {k} {tag}") for k in ("A", "B", "C")] == [cats["To"]["name"], cats["To"]["name"], cats["From"]["name"]]
        for k in ("A", "B"):
            rows = await history(client, partner, rid, dishes[k]["id"])
            assert rows[0]["action"] == "changed" and rows[0]["who"] == "you"
            assert rows[0]["changes"] == [{"field": "category", "old": cats["From"]["name"], "new": cats["To"]["name"]}]
        assert len(await history(client, partner, rid, dishes["C"]["id"])) == 1  # only "added"
        # the editor's view agrees (category_id)
        manage = (await client.get(f"{base}/menu/manage", headers=partner)).json()
        assert {i["id"]: i["category_id"] for i in manage["items"] if i["id"] in ids} == {
            ids[0]: cats["To"]["id"], ids[1]: cats["To"]["id"], ids[2]: cats["From"]["id"]}

        # all three to "To": A and B are there already (unchanged, no new history row)
        r = await client.post(bulk, headers=partner, json={"item_ids": ids, "action": "move", "category_id": cats["To"]["id"]})
        assert r.json()["changed"] == [ids[2]] and sorted(r.json()["unchanged"]) == sorted(ids[:2])
        assert len(await history(client, partner, rid, dishes["A"]["id"])) == 2

        # hide all three: off the menu and out of search; history is_available true -> false
        r = await client.post(bulk, headers=partner, json={"item_ids": ids, "action": "hide"})
        assert r.status_code == 200 and sorted(r.json()["changed"]) == sorted(ids), r.text
        items = await public_items(client, rid)
        assert not any(tag in n for n in items)
        found = (await client.get("/api/v1/discover/search", params={"q": tag, "city": city})).json()["dishes"]
        assert found == []
        rows = await history(client, partner, rid, dishes["B"]["id"])
        assert rows[0]["changes"] == [{"field": "is_available", "old": True, "new": False}]
        # show them again: back, under "To"
        r = await client.post(bulk, headers=partner, json={"item_ids": ids, "action": "show"})
        assert sorted(r.json()["changed"]) == sorted(ids)
        menu = (await client.get(f"{base}/menu")).json()
        assert {where(menu, f"R48 {k} {tag}") for k in ("A", "B", "C")} == {cats["To"]["name"]}
        found = (await client.get("/api/v1/discover/search", params={"q": tag, "city": city})).json()["dishes"]
        assert sorted(d["name"] for d in found) == sorted(f"R48 {k} {tag}" for k in ("A", "B", "C"))

        # all or nothing: a deleted dish in the list changes none
        assert (await client.delete(f"{base}/menu-items/{ids[2]}", headers=partner)).status_code == 204
        r = await client.post(bulk, headers=partner, json={"item_ids": ids, "action": "hide"})
        assert r.status_code == 404 and r.json()["detail"]["missing"] == [ids[2]], r.text
        assert all(i["is_available"] for i in (await client.get(f"{base}/menu/manage", headers=partner)).json()["items"] if i["id"] in ids[:2])
        # the rules: move needs a category; hide/show take none; another restaurant's category is not found
        r = await client.post(bulk, headers=partner, json={"item_ids": ids[:2], "action": "move"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "BULK_RULE"
        r = await client.post(bulk, headers=partner, json={"item_ids": ids[:2], "action": "hide", "category_id": cats["To"]["id"]})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "BULK_RULE"
        r = await client.post(bulk, headers=partner, json={"item_ids": ids[:2], "action": "move", "category_id": str(uuid.uuid4())})
        assert r.status_code == 404
        # wrong role: another restaurant's partner, a customer, nobody
        other = await login(client, other_partner)
        assert (await client.post(bulk, headers=other, json={"item_ids": ids[:2], "action": "hide"})).status_code == 403
        customer = await login(client, "customer1.boi@example.com")
        assert (await client.post(bulk, headers=customer, json={"item_ids": ids[:2], "action": "hide"})).status_code == 403
        assert (await client.post(bulk, json={"item_ids": ids[:2], "action": "hide"})).status_code in (401, 403)
    finally:
        for d in dishes.values():
            await client.delete(f"{base}/menu-items/{d['id']}", headers=partner)
        for c in cats.values():
            await client.delete(f"{base}/categories/{c['id']}", headers=partner)
