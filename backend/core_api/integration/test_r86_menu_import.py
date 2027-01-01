"""R86: a menu from a CSV or Excel file (template, preview, import, re-import), dishes in a new order, and
calories, vegan and allergens on a dish. On a migrated, seeded database; every test uses names of its own."""
import csv
import io
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from openpyxl import Workbook, load_workbook

from core_api.modules.catalog.service.menu_import import COLUMNS
from core_api.modules.identity.tests.signin import login_response

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


@pytest.fixture
async def client():
    from core_api.main import app
    from shared.db import engine
    from shared.redis import close_redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await close_redis()
    await engine.dispose()


async def login(client: AsyncClient, email: str) -> dict:
    r = await login_response(client, email, "BhojanGo123")
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def spice_route(client: AsyncClient) -> str:
    items = (await client.get("/api/v1/restaurants", params={"limit": 50})).json()["items"]
    return next(r for r in items if r["name"] == "Spice Route Kitchen")["id"]


def row(**cells: object) -> dict:
    return {c: "" for c in COLUMNS} | cells


def as_csv(rows: list[dict]) -> dict:
    out = io.StringIO()
    w = csv.DictWriter(out, COLUMNS)
    w.writeheader()
    w.writerows(rows)
    return {"file": ("menu.csv", out.getvalue().encode("utf-8-sig"), "text/csv")}


def as_xlsx(rows: list[dict]) -> dict:
    wb = Workbook()
    wb.active.append(COLUMNS)
    for r in rows:
        wb.active.append([r[c] if r[c] != "" else None for c in COLUMNS])
    out = io.BytesIO()
    wb.save(out)
    return {"file": ("menu.xlsx", out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}


def menu_rows(tag: str, price: object = 120) -> list[dict]:
    return [
        row(category=f"Cat {tag}", dish=f"Plain {tag}", description="No options", price=price, calories=520, veg="yes",
            vegan="yes", spice=1, allergens="Sesame, Tree nuts, saffron", available="yes", prep_minutes=20),
        row(category=f"Cat {tag}", dish=f"Sized {tag}", price=200, veg="no", option_group=f"Size {tag}", option_required="yes",
            option_min=1, option_max=1, option_name="Regular", option_price=0),
        row(dish=f"Sized {tag}", option_group=f"Size {tag}", option_name="Large", option_price=40),
        row(dish=f"Sized {tag}", option_group=f"Extras {tag}", option_required="no", option_max=2, option_name="Raita", option_price=30),
    ]


async def manage(client: AsyncClient, h: dict, rid: str) -> dict:
    return (await client.get(f"/api/v1/restaurants/{rid}/menu/manage", headers=h)).json()


async def post(client: AsyncClient, h: dict, rid: str, files: dict, preview: bool = False):  # type: ignore[no-untyped-def]
    return await client.post(f"/api/v1/restaurants/{rid}/menu/import" + ("/preview" if preview else ""), headers=h, files=files)


async def test_templates_download_and_import_as_they_are(client: AsyncClient) -> None:
    partner, rid = await login(client, "partner.hyd@example.com"), await spice_route(client)
    url = f"/api/v1/restaurants/{rid}/menu/import/template"
    c = await client.get(url, params={"format": "csv"})
    x = await client.get(url, params={"format": "xlsx"})
    assert c.status_code == x.status_code == 200 and "attachment" in c.headers["content-disposition"]
    assert c.content.decode("utf-8-sig").splitlines()[0] == ",".join(COLUMNS)
    assert [v.value for v in next(load_workbook(io.BytesIO(x.content)).active.iter_rows(max_row=1))] == list(COLUMNS)
    for name, body in (("menu-template.csv", c.content), ("menu-template.xlsx", x.content)):
        r = await post(client, partner, rid, {"file": (name, body, "application/octet-stream")}, preview=True)
        assert r.status_code == 200 and r.json()["ok"], r.text
        assert r.json()["summary"]["total_rows"] == 3


@pytest.mark.parametrize("make", [as_csv, as_xlsx], ids=["csv", "xlsx"])
async def test_a_good_file_imports_once_and_updates_without_duplicates(client: AsyncClient, make) -> None:  # type: ignore[no-untyped-def]
    partner, rid, tag = await login(client, "partner.hyd@example.com"), await spice_route(client), uuid.uuid4().hex[:6]
    before = len((await manage(client, partner, rid))["items"])

    r = await post(client, partner, rid, make(menu_rows(tag)), preview=True)
    assert r.status_code == 200 and r.json()["ok"], r.text
    assert r.json()["summary"] == {"total_rows": 4, "rows_with_errors": 0, "categories_to_create": [f"Cat {tag}"],
                                   "dishes_to_create": 2, "dishes_to_update": 0, "dishes_unchanged": 0}
    assert len((await manage(client, partner, rid))["items"]) == before  # the preview wrote nothing

    r = await post(client, partner, rid, make(menu_rows(tag)))
    assert r.json() == {"categories_created": 1, "dishes_created": 2, "dishes_updated": 0, "dishes_unchanged": 0}, r.text
    m = await manage(client, partner, rid)
    plain = next(i for i in m["items"] if i["name"] == f"Plain {tag}")
    sized = next(i for i in m["items"] if i["name"] == f"Sized {tag}")
    assert (plain["price"], plain["calories"], plain["is_veg"], plain["is_vegan"], plain["spice_level"]) == ("120.00", 520, True, True, 1)
    assert plain["allergens"] == ["sesame", "tree_nut", "saffron"]
    groups = {g["id"]: g for g in m["option_groups"]}
    mine = [groups[i] for i in sized["option_group_ids"]]
    assert [(g["name"], g["min_picks"], g["max_picks"], [o["name"] for o in g["options"]]) for g in mine] == [
        (f"Size {tag}", 1, 1, ["Regular", "Large"]), (f"Extras {tag}", 0, 2, ["Raita"])]
    # customers see the same
    menu = (await client.get(f"/api/v1/restaurants/{rid}/menu")).json()
    shown = next(i for c in menu["categories"] for i in c["items"] if i["name"] == f"Plain {tag}")
    assert (shown["calories"], shown["is_vegan"], shown["allergens"]) == (520, True, ["sesame", "tree_nut", "saffron"])

    r = await post(client, partner, rid, make(menu_rows(tag)))  # the same file again changes nothing
    assert r.json() == {"categories_created": 0, "dishes_created": 0, "dishes_updated": 0, "dishes_unchanged": 2}, r.text

    changed = menu_rows(tag, price=130)
    changed[0]["dish"] = f"PLAIN {tag}"  # matched whatever the case
    changed[2]["option_price"] = 55
    r = await post(client, partner, rid, make(changed))
    assert r.json() == {"categories_created": 0, "dishes_created": 0, "dishes_updated": 2, "dishes_unchanged": 0}, r.text
    after = await manage(client, partner, rid)
    assert len(after["items"]) == before + 2
    sized = next(i for i in after["items"] if i["name"] == f"Sized {tag}")
    groups = {g["id"]: g for g in after["option_groups"]}
    assert sized["option_group_ids"] == [g["id"] for g in mine]  # its own group changed in place
    assert groups[mine[0]["id"]]["options"][1]["price"] == "55.00"
    history = (await client.get(f"/api/v1/restaurants/{rid}/menu/history", headers=partner,
                                params={"item_id": plain["id"]})).json()["changes"]
    assert [h["action"] for h in history] == ["changed", "added"]
    assert {"field": "price", "old": "120.00", "new": "130.00"} in history[0]["changes"]


async def test_a_file_with_errors_is_previewed_and_refused(client: AsyncClient) -> None:
    partner, rid, tag = await login(client, "partner.hyd@example.com"), await spice_route(client), uuid.uuid4().hex[:6]
    rows = [
        row(category="C", dish=f"Good {tag}", price=100),
        row(category="C", price=100),
        row(category="C", dish=f"A {tag}", price="abc"),
        row(category="C", dish=f"B {tag}", price=-5),
        row(category="C", dish=f"D {tag}", price="99.50"),  # whole rupees here
        row(category="C", dish=f"E {tag}", price=10, spice=7),
        row(category="C", dish=f"F {tag}", price=10, veg="maybe"),
        row(category="C", dish=f"G {tag}", price=10, option_group="Size", option_min=2, option_max=1, option_name="S"),
        row(dish=f"H {tag}", price=10),
    ]
    p = await post(client, partner, rid, as_csv(rows), preview=True)
    assert p.status_code == 200 and not p.json()["ok"], p.text
    bad = {r["row"]: [(e["column"], e["code"]) for e in r["errors"]] for r in p.json()["rows"] if r["errors"]}
    assert bad == {3: [("dish", "name_missing")], 4: [("price", "not_number")], 5: [("price", "price_negative")],
                   6: [("price", "price_whole")], 7: [("spice", "whole_number")], 8: [("veg", "yes_no")],
                   9: [("option_min", "min_max")], 10: [("category", "category_missing")]}
    assert all(e["message"] for r in p.json()["rows"] for e in r["errors"])
    before = len((await manage(client, partner, rid))["items"])
    r = await post(client, partner, rid, as_csv(rows))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "IMPORT_ERRORS", r.text
    assert len((await manage(client, partner, rid))["items"]) == before  # not even the good row


async def test_a_group_other_dishes_share_is_not_changed(client: AsyncClient) -> None:
    partner, rid, tag = await login(client, "partner.hyd@example.com"), await spice_route(client), uuid.uuid4().hex[:6]
    rows = [row(category="C", dish=f"{n} {tag}", price=100, option_group=f"Size {tag}", option_name="Regular") for n in ("First", "Second")]
    assert (await post(client, partner, rid, as_csv(rows))).status_code == 200
    rows[0]["option_name"] = "Family"  # only the first dish's choices change
    r = await post(client, partner, rid, as_csv(rows[:1]))
    assert r.json()["dishes_updated"] == 1, r.text
    m = await manage(client, partner, rid)
    groups = {g["id"]: g for g in m["option_groups"]}
    picks = {i["name"]: [o["name"] for o in groups[i["option_group_ids"][0]]["options"]]
             for i in m["items"] if i["name"].endswith(tag)}
    assert picks == {f"First {tag}": ["Family"], f"Second {tag}": ["Regular"]}


async def test_unreadable_and_oversized_files(client: AsyncClient) -> None:
    partner, rid = await login(client, "partner.hyd@example.com"), await spice_route(client)
    for body, code in ((b"name,cost\nx,1\n", "columns_missing"), (b"", "file_empty"),
                       (b"PK\x03\x04not really a workbook", "file_unreadable"), (b"dish,price\n" + b"x" * (1024 * 1024), "file_big"),
                       (b"dish,price\n" + b"x,1\n" * 1001, "too_many_rows")):
        r = await post(client, partner, rid, {"file": ("m.csv", body, "text/csv")}, preview=True)
        assert r.status_code == 422 and r.json()["detail"]["code"] == code, (code, r.text)


async def test_another_restaurants_owner_cannot_import(client: AsyncClient) -> None:
    other, rid = await login(client, "partner.boi@example.com"), await spice_route(client)
    for preview in (True, False):
        r = await post(client, other, rid, as_csv([row(category="C", dish="Not yours", price=10)]), preview=preview)
        assert r.status_code == 403, r.text


async def test_dishes_in_a_new_order_and_the_diet_fields(client: AsyncClient) -> None:
    partner, rid, tag = await login(client, "partner.hyd@example.com"), await spice_route(client), uuid.uuid4().hex[:6]
    cat = (await client.post(f"/api/v1/restaurants/{rid}/categories", headers=partner, json={"name": f"Order {tag}"})).json()["id"]
    ids = []
    for n in ("One", "Two", "Three"):
        r = await client.post(f"/api/v1/restaurants/{rid}/menu-items", headers=partner,
                              json={"name": f"{n} {tag}", "price": 100, "category": "x", "category_id": cat})
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    url = f"/api/v1/restaurants/{rid}/categories/{cat}/dishes-order"
    new = [ids[2], ids[0], ids[1]]
    r = await client.put(url, headers=partner, json={"item_ids": new})
    assert r.status_code == 200 and r.json() == new, r.text
    assert [i["id"] for i in (await manage(client, partner, rid))["items"] if i["category_id"] == cat] == new
    menu = (await client.get(f"/api/v1/restaurants/{rid}/menu")).json()
    assert [i["id"] for c in menu["categories"] if c["id"] == cat for i in c["items"]] == new
    assert (await client.put(url, headers=partner, json={"item_ids": ids[:2]})).status_code == 422
    other = await login(client, "partner.boi@example.com")
    assert (await client.put(url, headers=other, json={"item_ids": new})).status_code == 403

    item = f"/api/v1/restaurants/{rid}/menu-items/{ids[0]}"
    r = await client.put(item, headers=partner, json={"calories": 300, "is_vegan": True, "allergens": ["milk", "cashew paste"]})
    assert r.status_code == 200 and (r.json()["calories"], r.json()["is_vegan"], r.json()["allergens"]) == (300, True, ["milk", "cashew paste"])
    r = await client.put(item, headers=partner, json={"calories": None})
    assert r.json()["calories"] is None and r.json()["is_vegan"] is True
    for i in ids:  # leave the seed menu as it was
        await client.delete(f"/api/v1/restaurants/{rid}/menu-items/{i}", headers=partner)
    await client.delete(f"/api/v1/restaurants/{rid}/categories/{cat}", headers=partner)
