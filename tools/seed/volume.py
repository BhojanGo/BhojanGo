"""R65: real-looking volume on top of the base seed and demo data, for the website and admin screen legs
(tools/sweep/web_screens.py): tables with many rows and long names, in both countries.

Test stacks only (refused in production, like demo.py). Idempotent: ids are uuid5s of the seed's namespace.

Per seeded city (Boise, Hyderabad):
  * VOLUME_KITCHENS live restaurants with long trading names, each with a small menu of long dish names and
    descriptions, the opening hours and licences of the city's first seed restaurant (so they list and open);
  * VOLUME_APPLICANTS restaurants waiting for approval, owned by people with long names;
  * VOLUME_RIDERS delivery partners with long names and their documents.

    docker compose ... exec core-api python /srv/tools/seed/volume.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from demo_guard import refuse_production  # noqa: E402

if __name__ == "__main__":
    refuse_production(what="volume seed (tools/seed/volume.py: test restaurants, riders and owners)")

import asyncio  # noqa: E402
import json  # noqa: E402
from decimal import Decimal  # noqa: E402

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

import seed as S  # noqa: E402

KITCHENS = int(os.environ.get("VOLUME_KITCHENS", "24"))
APPLICANTS = int(os.environ.get("VOLUME_APPLICANTS", "12"))
RIDERS = int(os.environ.get("VOLUME_RIDERS", "30"))

NAMES = {
    "US": {
        "first": ["Treasure Valley", "Grandma Rosalind's", "The Original Downtown", "Sawtooth Mountain", "Old Boise Historic",
                  "North End Neighborhood", "Bogus Basin Ridge", "Capitol Boulevard", "Harris Ranch Family", "Warm Springs Avenue"],
        "kind": ["Wood-Fired Neapolitan Pizzeria", "Smokehouse & Barbecue Company", "Vietnamese Pho and Banh Mi House",
                 "Farm-to-Table Breakfast and Brunch Café", "Authentic Oaxacan Taqueria", "Mediterranean Grill & Mezze Bar",
                 "Hand-Pulled Noodle and Dumpling Shop", "Craft Burger and Milkshake Diner"],
        "cuisine": [["Pizza", "Italian"], ["Barbecue", "American"], ["Vietnamese"], ["Breakfast", "American"], ["Mexican"],
                    ["Mediterranean"], ["Chinese", "Noodles"], ["Burgers", "American"]],
        "areas": ["Hyde Park", "Downtown", "Bench", "Vista", "East End", "Garden City"],
        "people": ["Maximiliana Featherstonehaugh-Delacroix", "Bartholomew Montgomery-Vanderbilt III", "Guadalupe Esperanza Villanueva-Castillo",
                   "Christopher Alexander Worthington", "Anastasia Konstantinovna Petrovskaya", "Oluwaseun Adebayo Ogunleye",
                   "Siobhan Margaret O'Callaghan-Fitzgerald", "Nguyen Thi Minh Khai Tran", "Jean-Baptiste Emmanuel Rousseau",
                   "Elizabeth Catherine Harrington-Smythe"],
        "dishes": [("Slow-Smoked Texas-Style Brisket Platter with Two Sides and Cornbread", "14.95"),
                   ("Roasted Seasonal Vegetable and Ancient Grain Bowl with Lemon-Tahini Dressing", "12.50"),
                   ("Double Cheeseburger with Caramelized Onions, Aged Cheddar and House Sauce", "11.75"),
                   ("Huckleberry Lemonade (Large)", "4.25")],
    },
    "IN": {
        "first": ["Sri Lakshmi Venkateswara", "Hyderabad House of Authentic", "Grand Nizam's Royal", "Annapurna Pure Vegetarian",
                  "Old City Charminar", "Jubilee Hills Family", "Banjara Hills Heritage", "Kukatpally Housing Board",
                  "Secunderabad Cantonment", "Gachibowli Financial District"],
        "kind": ["Andhra Meals & Tiffin Centre", "Dum Biryani and Kebab Restaurant", "Udupi Pure Vegetarian Bhavan",
                 "Chettinad Spice Kitchen and Bar", "Mughlai Darbar and Tandoor Grill", "South Indian Filter Coffee & Breakfast House",
                 "Punjabi Dhaba and Tandoori Corner", "Kolkata Kathi Roll and Chinese Corner"],
        "cuisine": [["Andhra", "South Indian"], ["Hyderabadi", "Biryani"], ["South Indian", "Vegetarian"], ["Chettinad"],
                    ["Mughlai", "North Indian"], ["South Indian", "Breakfast"], ["Punjabi", "North Indian"], ["Bengali", "Chinese"]],
        "areas": ["Madhapur", "Kondapur", "Banjara Hills", "Ameerpet", "Begumpet", "Gachibowli"],
        "people": ["Venkata Satya Naga Sai Lakshmi Prasanna Kumari", "Mohammed Abdul Raheem Siddiqui Qureshi",
                   "Chandrasekhara Venkatasubramanian Iyer", "Bhagyalakshmi Ramalingeswara Rao Pothineni",
                   "Gurpreet Singh Dhillon Randhawa", "Anantha Padmanabha Swamy Kalyanaraman", "Thirumalai Srinivasa Raghavendra",
                   "Sarvepalli Radhakrishnan Venkata Ramana", "Nandamuri Taraka Rama Rao Chowdary", "Priyadarshini Subramaniam Ramachandran"],
        "dishes": [("Hyderabadi Mutton Dum Biryani with Mirchi ka Salan and Raita (Serves Two)", "449.00"),
                   ("Andhra Full Meals with Pappu, Two Curries, Sambar, Rasam, Curd and Sweet", "249.00"),
                   ("Paneer Butter Masala with Two Butter Naan and Jeera Rice Combo", "329.00"),
                   ("Filter Coffee", "40.00")],
    },
}


def long_name(c: dict, i: int) -> str:
    return f"{c['first'][i % len(c['first'])]} {c['kind'][(i // len(c['first']) + i) % len(c['kind'])]}"


async def volume(database_url: str) -> str:
    engine = create_async_engine(database_url)
    made = {"kitchens": 0, "applicants": 0, "riders": 0}
    async with engine.begin() as conn:
        for m in S.MARKETS:
            c = NAMES[m["country"]]
            tmpl = m["restaurants"][0]
            tmpl_id = (await conn.execute(text("SELECT id, cover_url, logo_url FROM restaurants WHERE slug = :s"),
                                          {"s": tmpl["slug"]})).one()
            owner = await S.upsert_user(conn, f"volume.owner.{m['key']}@example.com", c["people"][0], "restaurant_owner",
                                        m, f"{m['phone_prefix']}699")
            for i in range(KITCHENS):
                name = long_name(c, i)
                k = (i // len(c["first"]) + i) % len(c["kind"])
                area = c["areas"][i % len(c["areas"])]
                slug = f"volume-{m['key']}-{i + 1:02d}"
                lat, lng = tmpl["lat"] + (i % 5 - 2) * 0.004, tmpl["lng"] + (i // 5 - 2) * 0.004
                address = {"street": f"{100 + i} {area} Main Road, Suite {i + 1}", "city": m["city"], "state": m["state"],
                           "zip": tmpl["zip"], "country": m["country"], "lat": lat, "lng": lng, "landmark": area}
                rid = (await conn.execute(S.UPSERT_RESTAURANT, {
                    "id": S.sid("restaurant", slug), "name": name, "slug": slug, "owner_id": owner,
                    "description": f"{name}: a neighbourhood favourite in {area}, cooking the same family recipes every day.",
                    "cuisines": c["cuisine"][k], "address": json.dumps(address), "lat": lat, "lng": lng,
                    "rating": round(3.8 + (i % 12) / 10, 1), "review_count": 0, "cover_url": tmpl_id.cover_url,
                    "logo_url": tmpl_id.logo_url, "eta_min": 25 + i % 3 * 5, "eta_max": 35 + i % 3 * 5,
                    "min_order": Decimal(tmpl["min_order"]), "delivery_fee": Decimal(tmpl["delivery_fee"]),
                    "currency": m["currency"], "country": m["country"], "city": m["city"], "tags": [], "pickup": i % 2 == 0,
                })).scalar_one()
                cid = S.sid("category", slug, "Chef's Specials and Family-Style Combination Platters")
                await conn.execute(S.UPSERT_CATEGORY, {"id": cid, "restaurant_id": rid,
                                                       "name": "Chef's Specials and Family-Style Combination Platters", "sort_order": 0})
                for j, (dish, price) in enumerate(c["dishes"]):
                    await conn.execute(S.UPSERT_ITEM, {
                        "id": S.sid("item", slug, dish), "restaurant_id": rid, "category_id": cid, "name": dish,
                        "description": f"{dish}. Freshly made to order; ask the restaurant about allergens before ordering.",
                        "price": Decimal(price), "category": "Chef's Specials and Family-Style Combination Platters",
                        "is_veg": j % 2 == 1, "sort_order": j, "image_url": None})
                await conn.execute(text("DELETE FROM store_hours WHERE restaurant_id = :r"), {"r": rid})
                await conn.execute(text(
                    "INSERT INTO store_hours (id, restaurant_id, weekday, opens, closes) "
                    "SELECT gen_random_uuid(), :r, weekday, opens, closes FROM store_hours WHERE restaurant_id = :t"),
                    {"r": rid, "t": tmpl_id.id})
                await conn.execute(text(
                    "UPDATE restaurants r SET fssai_number = t.fssai_number, fssai_expires_on = t.fssai_expires_on, tier = t.tier, "
                    "food_permit_number = t.food_permit_number, food_permit_expires_on = t.food_permit_expires_on, "
                    "food_permit_status = t.food_permit_status, paused_reason = NULL "
                    "FROM restaurants t WHERE t.id = :t AND r.id = :r"), {"r": rid, "t": tmpl_id.id})
                made["kitchens"] += 1
            # The last one is closed (not open, no hours): the website's closed-restaurant page has one to show.
            closed = S.sid("restaurant", f"volume-{m['key']}-{KITCHENS:02d}")
            await conn.execute(text("DELETE FROM store_hours WHERE restaurant_id = :r"), {"r": closed})
            await conn.execute(text("UPDATE restaurants SET is_open = false WHERE id = :r"), {"r": closed})
            for i in range(APPLICANTS):
                person = c["people"][(i + 1) % len(c["people"])]
                email = f"volume.applicant{i + 1}.{m['key']}@example.com"
                who = await S.upsert_user(conn, email, person, "restaurant_owner", m, f"{m['phone_prefix']}6{i:02d}")
                slug = f"volume-applicant-{m['key']}-{i + 1:02d}"
                name = long_name(c, i + 3)
                await conn.execute(text("""
                    INSERT INTO restaurants (id, name, slug, owner_id, description, cuisine_types, address, lat, lng, rating,
                        review_count, is_open, delivery_time_min, delivery_time_max, minimum_order_amount, delivery_fee,
                        currency, country, city, tags, status, is_active, avg_prep_minutes, busy_extra_minutes, created_at, updated_at)
                    VALUES (:id, :name, :slug, :owner, '', :cuisines, CAST(:address AS jsonb), :lat, :lng, 0, 0, true, 30, 40,
                        0, 0, :currency, :country, :city, '{}', 'pending_approval', true, 20, 0, now() - make_interval(hours => :age), now())
                    ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name, status = 'pending_approval'"""), {
                    "id": S.sid("restaurant", slug), "name": name, "slug": slug, "owner": who,
                    "cuisines": c["cuisine"][i % len(c["cuisine"])], "lat": tmpl["lat"], "lng": tmpl["lng"],
                    "currency": m["currency"], "country": m["country"], "city": m["city"], "age": i * 7,
                    "address": json.dumps({"street": f"{20 + i} Industrial Estate Road", "city": m["city"], "state": m["state"],
                                           "zip": tmpl["zip"], "country": m["country"], "lat": tmpl["lat"], "lng": tmpl["lng"]})})
                made["applicants"] += 1
            for i in range(RIDERS):
                person = c["people"][i % len(c["people"])].split(" ")
                full = " ".join(person[1:] + person[:1]) if i >= len(c["people"]) else " ".join(person)
                email = f"volume.rider{i + 1}.{m['key']}@example.com"
                rider = await S.upsert_user(conn, email, full, "driver", m, f"{m['phone_prefix']}7{i:02d}")
                for kind in ("licence", "insurance", "background_check"):
                    await conn.execute(S.UPSERT_RIDER_DOC, {
                        "id": S.sid("rider_document", email, kind), "rider_id": rider, "kind": kind,
                        "file_key": None if kind == "background_check" else f"rider_document/{rider}/seed-{kind}.jpg"})
                made["riders"] += 1
    await engine.dispose()
    return ", ".join(f"{v} {k}" for k, v in made.items())


def main() -> None:
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set")
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    print("Volume:", asyncio.run(volume(url)))


if __name__ == "__main__":
    main()
