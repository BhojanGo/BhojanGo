"""R47: a dish with its own hours is on customers' menu only inside them, on the restaurant's own clock (Boise and
Hyderabad), like a category (R46). Dish search (/discover/search) never finds a dish the menu doesn't show now:
outside its hours, in a category outside its hours, in a hidden category, hidden, or deleted. A sold-out dish is
found, marked sold_out (the website and app say "Sold out", with no Add). Runs against the migrated test database
like the r43 tests."""
from __future__ import annotations

import os
import uuid

import pytest
from httpx import AsyncClient

from core_api.integration.test_r43_menu_editing import client, login, public_items  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)

MARKETS = [("partner.boi@example.com", "Boise Bowl Co.", "12.50", "US-ID-BOI"),
           ("partner.hyd@example.com", "Spice Route Kitchen", "120", "IN-TG-HYD")]


async def hits(client: AsyncClient, q: str, city: str) -> dict[str, dict]:  # noqa: F811
    r = await client.get("/api/v1/discover/search", params={"q": q, "city": city})
    assert r.status_code == 200, r.text
    return {d["name"]: d for d in r.json()["dishes"]}


@pytest.mark.parametrize(("partner_email", "name", "price", "city"), MARKETS)
async def test_dish_hours_and_search_show_only_what_the_menu_shows(  # noqa: PLR0915
        client: AsyncClient, partner_email: str, name: str, price: str, city: str) -> None:  # noqa: F811
    partner = await login(client, partner_email)
    rid = next(r for r in (await client.get("/api/v1/restaurants", params={"limit": 100})).json()["items"] if r["name"] == name)["id"]
    base = f"/api/v1/restaurants/{rid}"
    tag = "Zr" + uuid.uuid4().hex[:6]
    local = (await client.get(f"{base}/availability")).json()["local_time"]  # the restaurant's clock
    h = int(local[11:13])
    later = {"available_from": f"{(h + 2) % 24:02d}:00", "available_until": f"{(h + 3) % 24:02d}:00"}
    around = {"available_from": f"{h:02d}:00", "available_until": f"{(h + 1) % 24:02d}:00"}
    cats: dict[str, dict] = {}
    for k in ("Brunch", "Hidden"):
        r = await client.post(f"{base}/categories", headers=partner, json={"name": f"R47 {k} {tag}"})
        assert r.status_code == 201, r.text
        cats[k] = r.json()
    dishes: dict[str, dict] = {}

    async def dish(k: str, cat: dict | None = None, **more: object) -> None:
        body = {"name": f"R47 {k} {tag}", "price": price, "category": cat["name"] if cat else "R47", **more}
        if cat:
            body["category_id"] = cat["id"]
        r = await client.post(f"{base}/menu-items", headers=partner, json=body)
        assert r.status_code == 201, r.text
        dishes[k] = r.json()

    try:
        await dish("Plain")                                   # shown: the control
        await dish("Timed", **later)                          # its own hours aren't now
        await dish("Brunchy", cats["Brunch"])                 # its category's hours aren't now
        await dish("Tucked", cats["Hidden"])                  # its category is hidden
        await dish("Gone")                                    # sold out today: found, "Sold out"
        await dish("Shy")                                     # hidden (not available)
        await dish("Deleted")                                 # deleted
        assert (await client.put(f"{base}/categories/{cats['Brunch']['id']}", headers=partner, json=later)).status_code == 200
        assert (await client.put(f"{base}/categories/{cats['Hidden']['id']}", headers=partner, json={"is_active": False})).status_code == 200
        r = await client.put(f"{base}/menu-items/{dishes['Gone']['id']}/sold-out", headers=partner, json={"sold_out": True})
        assert r.status_code == 200, r.text
        assert (await client.put(f"{base}/menu-items/{dishes['Shy']['id']}", headers=partner, json={"is_available": False})).status_code == 200
        assert (await client.delete(f"{base}/menu-items/{dishes['Deleted']['id']}", headers=partner)).status_code == 204

        # the menu: a dish outside its own hours isn't listed (it was listed "later" before R47)
        menu = await public_items(client, rid)
        mine = sorted(n for n in menu if tag in n)
        assert mine == [f"R47 Gone {tag}", f"R47 Plain {tag}"], mine
        assert menu[f"R47 Gone {tag}"]["sold_out_today"] is True and menu[f"R47 Plain {tag}"]["available_now"] is True
        # search: the same dishes; the sold-out one marked
        found = await hits(client, tag, city)
        assert sorted(found) == [f"R47 Gone {tag}", f"R47 Plain {tag}"], sorted(found)
        assert found[f"R47 Gone {tag}"]["sold_out"] is True and found[f"R47 Plain {tag}"]["sold_out"] is False
        for k in ("Timed", "Brunchy", "Tucked", "Shy", "Deleted"):  # by each one's own name, too
            assert f"R47 {k} {tag}" not in await hits(client, f"R47 {k} {tag}", city), k

        # inside its hours (the dish's, the category's): listed with Add and found; back in stock: found, not sold out
        assert (await client.put(f"{base}/menu-items/{dishes['Timed']['id']}", headers=partner, json=around)).status_code == 200
        assert (await client.put(f"{base}/categories/{cats['Brunch']['id']}", headers=partner, json=around)).status_code == 200
        await client.put(f"{base}/menu-items/{dishes['Gone']['id']}/sold-out", headers=partner, json={"sold_out": False})
        menu = await public_items(client, rid)
        assert menu[f"R47 Timed {tag}"]["available_now"] is True and menu[f"R47 Brunchy {tag}"]["available_now"] is True
        found = await hits(client, tag, city)
        assert sorted(found) == [f"R47 Brunchy {tag}", f"R47 Gone {tag}", f"R47 Plain {tag}", f"R47 Timed {tag}"], sorted(found)
        assert not any(d["sold_out"] for d in found.values())
        # its hours cleared (all day): still listed
        r = await client.put(f"{base}/menu-items/{dishes['Timed']['id']}", headers=partner, json={"available_from": None, "available_until": None})
        assert r.status_code == 200 and f"R47 Timed {tag}" in await public_items(client, rid)
    finally:
        for k, d in dishes.items():
            if k != "Deleted":
                await client.delete(f"{base}/menu-items/{d['id']}", headers=partner)
        for c in cats.values():
            await client.delete(f"{base}/categories/{c['id']}", headers=partner)
