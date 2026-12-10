"""Load the Hyderabad + Boise seed data into the database at DATABASE_URL.

Test environments only (make dev, CI, QA): it refuses production (R19). Production's base data
(markets, rules, help, legal drafts; no accounts or kitchens) is tools/seed/markets.py.

Idempotent: users are upserted by email, restaurants by slug, and categories,
menu items and addresses by deterministic UUIDs, so running it again updates
rows instead of duplicating them.

Spec 03 (docs/specs/03-two-country.md, section 8): ``--country US`` or ``--country IN`` seeds one country only (its
Markets row, cities, zones, kitchens, menus, customers, partners, rules, help and legal drafts, and the staff
accounts, the super admin included): Boise for the US, Hyderabad for India. Without it both, as before (make dev, CI).

Run (needs the backend dependencies, e.g. inside the core-api container):
    make seed                                   # via Docker
    cd backend && uv run python ../tools/seed/seed.py   # on the host
    cd backend && uv run python ../tools/seed/seed.py --country IN
"""
import asyncio
import json
import os
import secrets
import sys
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

if __name__ == "__main__":  # before any database driver is imported (tools/seed/markets_test.py)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from demo_guard import refuse_production

    refuse_production(what="full seed (tools/seed/seed.py: @example.com accounts, seed kitchens, fake payout "
                           "accounts); production's base data is tools/seed/markets.py")

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parent))
# The backend code (rule templates) lives in backend/ on a checkout and in /srv
# in the core-api container.
for _backend in (Path(__file__).resolve().parents[2] / "backend", Path("/srv")):
    if (_backend / "core_api").is_dir():
        sys.path.insert(1, str(_backend))
        break
from legal_docs import seed_legal  # noqa: E402
from data import paused  # noqa: E402  (R37)
from data import (  # noqa: E402
    ADMINS, ADMIN_PASSWORD, COUNTRIES, FSSAI, HOLIDAYS, HOURS, MARKETS, PASSWORD, RULES, SEED_TOTP_SECRET, TIERS, covers,
    dish_photo, menu_dishes, photo_url,
)
from core_api.modules.identity.service import passwords as _passwords, totp as _totp  # noqa: E402
from shared.config import get_settings  # noqa: E402

NS = uuid.UUID("6f1d3c52-6b0e-4a63-9a0d-5b7f6a2b8a11")  # fixed namespace for seed ids


class _Hasher:
    """Argon2id, like the API (identity.service.passwords)."""

    @staticmethod
    def hash(password: str) -> str:
        return _passwords.hash_password(password)


pwd = _Hasher()


def sid(*parts: str) -> uuid.UUID:
    return uuid.uuid5(NS, "/".join(parts))


UPSERT_USER = text("""
INSERT INTO users (id, email, phone, full_name, hashed_password, role, country,
                   preferred_currency, preferred_locale, loyalty_points,
                   is_active, is_verified, is_phone_verified, created_at, updated_at)
VALUES (:id, :email, :phone, :full_name, :hashed_password, :role, :country,
        :currency, :locale, 0, true, true, true, now(), now())
ON CONFLICT (email) DO UPDATE SET
    phone = EXCLUDED.phone, full_name = EXCLUDED.full_name,
    hashed_password = EXCLUDED.hashed_password, role = EXCLUDED.role,
    country = EXCLUDED.country, preferred_currency = EXCLUDED.preferred_currency,
    preferred_locale = EXCLUDED.preferred_locale, is_active = true, updated_at = now()
RETURNING id
""")

# Seed riders have finished onboarding (P18): licence, insurance and background check approved.
UPSERT_RIDER_DOC = text("""
INSERT INTO rider_documents (id, rider_id, kind, status, file_key, created_at, updated_at, reviewed_at)
VALUES (:id, :rider_id, :kind, 'approved', :file_key, now(), now(), now())
ON CONFLICT (rider_id, kind) DO UPDATE SET status = 'approved', updated_at = now()
""")

UPSERT_ADDRESS = text("""
INSERT INTO addresses (id, user_id, label, street, city, state, postal_code, country, lat, lng, created_at)
VALUES (:id, :user_id, 'Home', :street, :city, :state, :postal_code, :country, :lat, :lng, now())
ON CONFLICT (id) DO UPDATE SET
    user_id = EXCLUDED.user_id, street = EXCLUDED.street, city = EXCLUDED.city,
    state = EXCLUDED.state, postal_code = EXCLUDED.postal_code, country = EXCLUDED.country,
    lat = EXCLUDED.lat, lng = EXCLUDED.lng
""")

UPSERT_COUNTRY = text("""
INSERT INTO countries (id, code, name, currency, locales, timezone, payout_timezone, distance_unit, phone_code,
                       payment_providers, tax_regime, payout_provider, settings, status)
VALUES (:id, :code, :name, :currency, :locales, :timezone, :payout_timezone, :distance_unit, :phone_code,
        :payment_providers, :tax_regime, :payout_provider, CAST(:settings AS jsonb), :status)
ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name, currency = EXCLUDED.currency, locales = EXCLUDED.locales,
    timezone = EXCLUDED.timezone, payout_timezone = EXCLUDED.payout_timezone, distance_unit = EXCLUDED.distance_unit,
    phone_code = EXCLUDED.phone_code, payment_providers = EXCLUDED.payment_providers,
    tax_regime = EXCLUDED.tax_regime, payout_provider = EXCLUDED.payout_provider,
    settings = EXCLUDED.settings, status = EXCLUDED.status,
    updated_at = now()
RETURNING id
""")

UPSERT_REGION = text("""
INSERT INTO regions (id, country_id, code, name, short_code, timezone, settings, status)
VALUES (:id, :country_id, :code, :name, upper(split_part(CAST(:code AS varchar), '-', 2)), :timezone, CAST(:settings AS jsonb), :status)
ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name, short_code = COALESCE(regions.short_code, EXCLUDED.short_code),
    timezone = EXCLUDED.timezone, settings = EXCLUDED.settings,
    status = EXCLUDED.status, updated_at = now()
RETURNING id
""")

UPSERT_CITY = text("""
INSERT INTO cities (id, country_id, region_id, code, name, center_lat, center_lng,
                    service_hours, settings, status, timezone)
VALUES (:id, :country_id, :region_id, :code, :name, :lat, :lng,
        CAST(:service_hours AS jsonb), CAST(:settings AS jsonb), :status, :timezone)
ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name, center_lat = EXCLUDED.center_lat, center_lng = EXCLUDED.center_lng,
    timezone = EXCLUDED.timezone,
    service_hours = EXCLUDED.service_hours, settings = EXCLUDED.settings,
    status = EXCLUDED.status, updated_at = now()
RETURNING id
""")

UPSERT_ZONE = text("""
INSERT INTO zones (id, city_id, name, polygon, min_order, color, status, settings)
VALUES (:id, :city_id, :name, ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326), :min_order,
        :color, :status, '{}'::jsonb)
ON CONFLICT (city_id, name) DO UPDATE SET
    polygon = EXCLUDED.polygon, min_order = EXCLUDED.min_order, color = EXCLUDED.color,
    status = EXCLUDED.status, pause_reason = NULL, paused_until = NULL, updated_at = now()
""")


def box(south: float, west: float, north: float, east: float) -> str:
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return json.dumps({"type": "Polygon", "coordinates": [ring]})


def pick(country: str | None) -> dict:
    """The seed's data for one country (US, IN), or for every country (None)."""
    if country is None:
        return {"countries": COUNTRIES, "markets": MARKETS, "admins": ADMINS, "rules": RULES}
    country = country.upper()
    if country not in {c["code"] for c in COUNTRIES}:
        raise SystemExit(f"--country must be one of {', '.join(c['code'] for c in COUNTRIES)}")
    markets = [m for m in MARKETS if m["country"] == country]
    slugs = {r["slug"]: m["scope"] for m in markets for r in m["restaurants"]}
    rules = [r for r in RULES if (slugs.get(r[5], "") if r[4] == "restaurant" else r[5])[:2] in (country, "*")]
    # Staff accounts are per deployment: the super admin too belongs to this one.
    admins = [(email, name, country, roles) for email, name, _, roles in ADMINS
              if all(scope in ("*", country) or scope.startswith(country + "-") for _, scope in roles)]
    return {"countries": [c for c in COUNTRIES if c["code"] == country], "markets": markets, "admins": admins,
            "rules": rules}


async def seed_markets(conn, countries=COUNTRIES) -> None:  # type: ignore[no-untyped-def]
    for c in countries:
        cid = (await conn.execute(UPSERT_COUNTRY, {
            "id": sid("country", c["code"]), **{k: c[k] for k in (
                "code", "name", "currency", "locales", "timezone", "distance_unit", "phone_code",
                "payment_providers", "tax_regime", "payout_provider", "status")},
            "payout_timezone": c.get("payout_timezone"),
            "settings": json.dumps(c["settings"]),
        })).scalar_one()
        for r in c["regions"]:
            rid = (await conn.execute(UPSERT_REGION, {
                "id": sid("region", r["code"]), "country_id": cid, "code": r["code"], "name": r["name"],
                "timezone": r.get("timezone"), "settings": json.dumps(r["settings"]), "status": r["status"],
            })).scalar_one()
            for city in r["cities"]:
                city_id = (await conn.execute(UPSERT_CITY, {
                    "id": sid("city", city["code"]), "country_id": cid, "region_id": rid, "code": city["code"],
                    "name": city["name"], "lat": city["center"][0], "lng": city["center"][1],
                    "service_hours": json.dumps(city["service_hours"]), "settings": json.dumps(city["settings"]),
                    "status": city["status"],
                    # every city has its own zone (the country's is only a label): Boise is America/Boise
                    "timezone": city.get("timezone") or r.get("timezone") or c["timezone"],
                })).scalar_one()
                for name, bounds, min_order, status, color in city["zones"]:
                    await conn.execute(UPSERT_ZONE, {
                        "id": sid("zone", city["code"], name), "city_id": city_id, "name": name,
                        "geojson": box(*bounds), "min_order": Decimal(min_order), "color": color, "status": status,
                    })


UPSERT_RULE = text("""
INSERT INTO rules (id, rule_key, version, family, template, key, slot, name, params, scope_level,
                   scope_id, market_scope, priority, locked, status, effective_from, created_by, paused_at, paused_reason)
VALUES (:id, :id, 1, :family, :template, :key, :slot, :name, CAST(:params AS jsonb), :scope_level,
        :scope_id, :market_scope, 0, false, 'published', '2026-01-01T00:00:00Z', :created_by,
        CASE WHEN CAST(:paused AS boolean) THEN now() END, CASE WHEN CAST(:paused AS boolean) THEN :paused_reason END)
ON CONFLICT (id) DO UPDATE SET params = EXCLUDED.params, name = EXCLUDED.name, updated_at = now()
""")


async def seed_rules(conn, created_by, markets=MARKETS, rules=RULES) -> int:  # type: ignore[no-untyped-def]
    """Rules go through the same template validation as the admin API."""
    from core_api.modules.rules.service.templates import slot_for, validate_params

    slugs = {r["slug"]: m["scope"] for m in markets for r in m["restaurants"]}
    for family, template, key, name, level, scope_id, params in rules:
        market_scope = scope_id
        if level == "restaurant":
            market_scope = slugs[scope_id]
            scope_id = str(sid("restaurant", scope_id))
        await conn.execute(UPSERT_RULE, {
            "id": sid("rule", family, template, key or "", level, scope_id), "family": family,
            "template": template, "key": key, "slot": slot_for(family, template, key), "name": name,
            "params": json.dumps(validate_params(family, template, params)), "scope_level": level, "scope_id": scope_id,
            "market_scope": market_scope, "created_by": created_by, **paused(family, params),
        })
    return len(rules)


UPSERT_GROUP = text("""
INSERT INTO option_groups (id, restaurant_id, name, min_picks, max_picks, sort_order)
VALUES (:id, :restaurant_id, :name, :min_picks, :max_picks, :sort_order)
ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, min_picks = EXCLUDED.min_picks,
    max_picks = EXCLUDED.max_picks, sort_order = EXCLUDED.sort_order
""")

UPSERT_OPTION = text("""
INSERT INTO options (id, group_id, name, price, is_default, is_available, sort_order)
VALUES (:id, :group_id, :name, :price, :is_default, true, :sort_order)
ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, price = EXCLUDED.price,
    is_default = EXCLUDED.is_default, is_available = true, sort_order = EXCLUDED.sort_order
""")

UPSERT_ITEM_GROUP = text("""
INSERT INTO menu_item_option_groups (menu_item_id, group_id, sort_order) VALUES (:item, :group, :sort_order)
ON CONFLICT (menu_item_id, group_id) DO UPDATE SET sort_order = EXCLUDED.sort_order
""")

DAY_INDEX = {d: i for i, d in enumerate(["mon", "tue", "wed", "thu", "fri", "sat", "sun"])}


async def seed_hours_and_licences(conn, restaurant_ids: dict) -> None:
    from datetime import date, time

    for slug, rid in restaurant_ids.items():
        await conn.execute(text("DELETE FROM store_hours WHERE restaurant_id = :r"), {"r": rid})
        for days, opens, closes in HOURS.get(slug, []):
            for day in days:
                await conn.execute(text(
                    "INSERT INTO store_hours (id, restaurant_id, weekday, opens, closes) VALUES (:id, :r, :w, :o, :c)"),
                    {"id": sid("hours", slug, day, opens), "r": rid, "w": DAY_INDEX[day],
                     "o": time.fromisoformat(opens), "c": time.fromisoformat(closes)})
        number, expires = FSSAI.get(slug, (None, None))
        await conn.execute(text(
            "UPDATE restaurants SET fssai_number = :n, fssai_expires_on = :e, tier = :t, "
            # R39: seeded US restaurants hold an approved food permit (Central District Health style number)
            "food_permit_number = CASE WHEN country = 'US' THEN 'CDH-' || upper(substr(md5(slug), 1, 6)) END, food_permit_expires_on = CASE WHEN country = 'US' THEN DATE '2028-06-30' END, food_permit_status = CASE WHEN country = 'US' THEN 'approved' END, food_permit_reminded_for = NULL, "
            "paused_reason = NULL WHERE id = :r"),
            {"n": number, "e": date.fromisoformat(expires) if expires else None, "t": TIERS.get(slug), "r": rid})
    for slug, day, note in HOLIDAYS:
        if slug not in restaurant_ids:  # another country's kitchen (--country)
            continue
        await conn.execute(text(
            "INSERT INTO store_hour_overrides (id, restaurant_id, day, closed, note) VALUES (:id, :r, :d, true, :n) "
            "ON CONFLICT (restaurant_id, day) DO UPDATE SET closed = true, opens = NULL, closes = NULL, note = EXCLUDED.note"),
            {"id": sid("holiday", slug, day), "r": restaurant_ids[slug], "d": date.fromisoformat(day), "n": note})


UPSERT_HELP = text("""
    INSERT INTO help_articles (id, slug, topic, country, language, title, summary, body, status, popular, related, draft,
        version, published_at, created_at, updated_at, updated_by)
    VALUES (:id, :slug, :topic, :country, :language, :title, :summary, :body, 'published', :popular, CAST(:related AS jsonb),
        NULL, 1, now(), now(), now(), NULL)
    ON CONFLICT (slug, country, language) DO UPDATE SET topic = EXCLUDED.topic, title = EXCLUDED.title,
        summary = EXCLUDED.summary, body = EXCLUDED.body, popular = EXCLUDED.popular, related = EXCLUDED.related,
        status = 'published', updated_at = now()
    WHERE help_articles.updated_by IS NULL
    RETURNING id
""")
UPSERT_HELP_VERSION = text("""
    INSERT INTO help_article_versions (id, article_id, version, action, content, status, at, by)
    VALUES (:id, :article_id, 1, 'created', CAST(:content AS jsonb), 'published', now(), NULL)
    ON CONFLICT (id) DO UPDATE SET content = EXCLUDED.content
""")


async def seed_help(conn, country: str | None = None) -> int:  # type: ignore[no-untyped-def]
    """The Help centre's articles (F9): tools/seed/help/<language>/<slug>[.<CC>].md.
    Articles an admin has changed in the console (updated_by set) are left alone. ``country``: only its own
    articles and the ones for every country."""
    from core_api.modules.content.service.help import load_seed_dir

    n = 0
    for a in load_seed_dir(Path(__file__).resolve().parent / "help"):
        if country and a.country not in (country, "*"):
            continue
        aid = sid("help", a.country, a.language, a.slug)
        row = (await conn.execute(UPSERT_HELP, {
            "id": aid, "slug": a.slug, "topic": a.topic, "country": a.country, "language": a.language, "title": a.title,
            "summary": a.summary, "body": a.body, "popular": a.popular, "related": json.dumps(a.related)})).first()
        if row is None:
            continue
        content = {"title": a.title, "summary": a.summary, "body": a.body, "topic": a.topic, "popular": a.popular,
                   "related": a.related}
        await conn.execute(UPSERT_HELP_VERSION, {"id": sid("help_version", str(row[0])), "article_id": row[0],
                                                 "content": json.dumps(content)})
        n += 1
    return n


UPSERT_ADMIN_ROLE = text("""
INSERT INTO admin_role_assignments (id, user_id, role, scope, created_at)
VALUES (:id, :user_id, :role, :scope, now())
ON CONFLICT (user_id, role, scope) DO NOTHING
""")

UPSERT_RESTAURANT = text("""
INSERT INTO restaurants (id, name, slug, owner_id, description, cuisine_types, address, lat, lng,
                         rating, review_count, is_open, opens_at, closes_at,
                         delivery_time_min, delivery_time_max, minimum_order_amount, delivery_fee,
                         currency, country, city, tags, status, is_active, avg_prep_minutes,
                         cover_url, logo_url, pickup_enabled, created_at, updated_at)
VALUES (:id, :name, :slug, :owner_id, :description, :cuisines, CAST(:address AS jsonb), :lat, :lng,
        :rating, :review_count, true, '11:00', '23:00',
        :eta_min, :eta_max, :min_order, :delivery_fee,
        :currency, :country, :city, :tags, 'active', true, 20,
        :cover_url, :logo_url, :pickup, now(), now())
ON CONFLICT (slug) DO UPDATE SET
    name = EXCLUDED.name, owner_id = EXCLUDED.owner_id, description = EXCLUDED.description,
    cuisine_types = EXCLUDED.cuisine_types, address = EXCLUDED.address,
    lat = EXCLUDED.lat, lng = EXCLUDED.lng, rating = EXCLUDED.rating,
    delivery_time_min = EXCLUDED.delivery_time_min, delivery_time_max = EXCLUDED.delivery_time_max,
    minimum_order_amount = EXCLUDED.minimum_order_amount, delivery_fee = EXCLUDED.delivery_fee,
    currency = EXCLUDED.currency, country = EXCLUDED.country, city = EXCLUDED.city,
    tags = EXCLUDED.tags, status = 'active', is_active = true, deleted_at = NULL,
    cover_url = EXCLUDED.cover_url, logo_url = EXCLUDED.logo_url, pickup_enabled = EXCLUDED.pickup_enabled, updated_at = now()
RETURNING id
""")

UPSERT_CATEGORY = text("""
INSERT INTO menu_categories (id, restaurant_id, name, sort_order, is_active, created_at)
VALUES (:id, :restaurant_id, :name, :sort_order, true, now())
ON CONFLICT (id) DO UPDATE SET
    restaurant_id = EXCLUDED.restaurant_id, name = EXCLUDED.name,
    sort_order = EXCLUDED.sort_order, is_active = true
""")

UPSERT_ITEM = text("""
INSERT INTO menu_items (id, restaurant_id, category_id, name, description, price, category,
                        is_veg, is_vegan, is_available, allergens, sort_order,
                        prep_time_minutes, image_url, created_at, updated_at)
VALUES (:id, :restaurant_id, :category_id, :name, :description, :price, :category,
        :is_veg, false, true, '{}', :sort_order,
        15, :image_url, now(), now())
ON CONFLICT (id) DO UPDATE SET
    restaurant_id = EXCLUDED.restaurant_id, category_id = EXCLUDED.category_id,
    name = EXCLUDED.name, description = EXCLUDED.description, price = EXCLUDED.price,
    category = EXCLUDED.category, is_veg = EXCLUDED.is_veg, is_available = true,
    sort_order = EXCLUDED.sort_order, sold_out_until = NULL, image_url = EXCLUDED.image_url,
    deleted_at = NULL, updated_at = now()
""")


# Hosted test environments (QA on Railway) seed with SEED_PASSWORDS=random: every
# account gets its own random password, written only to SEED_LOGINS_FILE (outside
# the repo) and never printed. Locally and in CI the fixed ones stay.
RANDOM_PASSWORDS = os.environ.get("SEED_PASSWORDS", "") == "random"
_random_passwords: dict[str, str] = {}
_totp_secrets: dict[str, str] = {}


def password_for(email: str, admin: bool = False) -> str:
    if RANDOM_PASSWORDS:
        return _random_passwords.setdefault(email, secrets.token_urlsafe(15))
    return ADMIN_PASSWORD if admin else PASSWORD


def totp_secret_for(email: str) -> str | None:
    """Seeded admins' authenticator key: none in production (admins enrol themselves
    at their first sign-in), random per admin on hosted QA, the fixed one elsewhere."""
    if get_settings().production_named:
        return None
    if RANDOM_PASSWORDS:
        return _totp_secrets.setdefault(email, _totp.generate_secret())
    return SEED_TOTP_SECRET


async def upsert_user(conn, email, name, role, market, phone, password=None) -> uuid.UUID:
    password = password or password_for(email)
    row = await conn.execute(UPSERT_USER, {
        "id": sid("user", email), "email": email, "phone": phone, "full_name": name,
        "hashed_password": pwd.hash(password), "role": role,
        "country": market["country"] if market else "US",
        "currency": market["currency"] if market else "USD",
        "locale": market["locale"] if market else "en-US",
    })
    return row.scalar_one()


async def seed(database_url: str, country: str | None = None) -> list[tuple[str, ...]]:
    data = pick(country)
    engine = create_async_engine(database_url)
    logins: list[tuple[str, ...]] = []
    restaurant_ids: dict = {}
    async with engine.begin() as conn:
        await seed_markets(conn, data["countries"])
        for m in data["markets"]:
            k = m["key"]
            where = f"{m['country_name']} ▸ {m['state']} ▸ {m['city']}"

            partner_email = f"partner.{k}@example.com"
            partner_id = await upsert_user(conn, partner_email, m["partner"], "restaurant_owner", m, f"{m['phone_prefix']}900")
            logins.append((where, "partner (owns the restaurants)", partner_email, password_for(partner_email)))

            for i, (name, street, area, postal, lat, lng) in enumerate(m["customers"], start=1):
                email = f"customer{i}.{k}@example.com"
                user_id = await upsert_user(conn, email, name, "customer", m, f"{m['phone_prefix']}1{i:02d}")
                await conn.execute(UPSERT_ADDRESS, {
                    "id": sid("address", email, "home"), "user_id": user_id,
                    "street": f"{street}, {area}", "city": m["city"], "state": m["state"],
                    "postal_code": postal, "country": m["country"], "lat": lat, "lng": lng,
                })
                logins.append((where, f"customer · {name}", email, password_for(email)))

            for i, name in enumerate(m["riders"], start=1):
                email = f"rider{i}.{k}@example.com"
                rider_id = await upsert_user(conn, email, name, "driver", m, f"{m['phone_prefix']}2{i:02d}")
                for kind in ("licence", "insurance", "background_check"):
                    await conn.execute(UPSERT_RIDER_DOC, {
                        "id": sid("rider_document", email, kind), "rider_id": rider_id, "kind": kind,
                        "file_key": None if kind == "background_check" else f"rider_document/{rider_id}/seed-{kind}.jpg"})
                logins.append((where, f"rider · {name}", email, password_for(email)))

            ap = m.get("applicant")
            if ap:
                email = f"applicant.{k}@example.com"
                owner = await upsert_user(conn, email, ap["name"], "restaurant_owner", m, f"{m['phone_prefix']}901")
                await conn.execute(text("""
                    INSERT INTO restaurants (id, name, slug, owner_id, description, cuisine_types, address, lat, lng, rating,
                        review_count, is_open, delivery_time_min, delivery_time_max, minimum_order_amount, delivery_fee,
                        currency, country, city, tags, status, is_active, avg_prep_minutes,
                        busy_extra_minutes, created_at, updated_at)
                    VALUES (:id, :name, :slug, :owner, '', :cuisines, CAST(:address AS jsonb), :lat, :lng, 0, 0, true, 30, 40,
                        0, 0, :currency, :country, :city, '{}', 'pending_approval', true, 20, 0, now(), now())
                    ON CONFLICT (slug) DO UPDATE SET status = 'pending_approval', fssai_number = NULL, gstin = NULL,
                        food_permit_number = NULL, food_permit_expires_on = NULL, food_permit_document_key = NULL,
                        food_permit_status = NULL, food_permit_note = NULL"""), {
                    "id": sid("restaurant", ap["slug"]), "name": ap["restaurant"], "slug": ap["slug"], "owner": owner,
                    "cuisines": ap["cuisines"], "lat": ap["lat"], "lng": ap["lng"], "currency": m["currency"],
                    "country": m["country"], "city": m["city"],
                    "address": json.dumps({"street": ap["street"], "city": m["city"], "state": m["state"], "zip": ap["zip"],
                                           "country": m["country"], "lat": ap["lat"], "lng": ap["lng"], "landmark": ap["area"]}),
                })
                logins.append((where, f"partner applying · {ap['restaurant']}", email, password_for(email)))

            for i, name in enumerate(m.get("new_riders", []), start=1):
                email = f"new.rider{i}.{k}@example.com"
                rider_id = await upsert_user(conn, email, name, "driver", m, f"{m['phone_prefix']}2{90 + i:02d}")
                await conn.execute(text("DELETE FROM rider_documents WHERE rider_id = :r AND kind <> 'licence'"), {"r": rider_id})
                await conn.execute(UPSERT_RIDER_DOC, {"id": sid("rider_document", email, "licence"), "rider_id": rider_id,
                                                      "kind": "licence", "file_key": f"rider_document/{rider_id}/seed-licence.jpg"})
                await conn.execute(text("""
                    INSERT INTO payout_accounts (id, payee_type, payee_id, provider, external_id, status, country, created_at)
                    VALUES (:id, 'rider', :r, 'fake', :ext, 'active', :c, now()) ON CONFLICT (id) DO NOTHING"""),
                    {"id": sid("payout_account", email), "r": rider_id, "ext": f"fake_acct_{rider_id.hex[:12]}", "c": m["country"]})
                logins.append((where, f"rider signing up · {name}", email, password_for(email)))

            cover = covers([(r["slug"], menu_dishes(r["menu"])) for r in m["restaurants"]])
            for r in m["restaurants"]:
                address = {
                    "street": r["street"], "city": m["city"], "state": m["state"], "zip": r["zip"],
                    "country": m["country"], "lat": r["lat"], "lng": r["lng"], "landmark": r["area"],
                }
                rid = (await conn.execute(UPSERT_RESTAURANT, {
                    "id": sid("restaurant", r["slug"]), "name": r["name"], "slug": r["slug"],
                    "owner_id": partner_id, "description": r["description"], "cuisines": r["cuisines"],
                    "address": json.dumps(address), "lat": r["lat"], "lng": r["lng"],
                    "rating": r["rating"], "review_count": 0,
                    "cover_url": photo_url(cover[r["slug"]], 1600),
                    "logo_url": photo_url(cover[r["slug"]], 400),
                    "eta_min": r["eta"][0], "eta_max": r["eta"][1],
                    "min_order": Decimal(r["min_order"]), "delivery_fee": Decimal(r["delivery_fee"]),
                    "currency": m["currency"], "country": m["country"], "city": m["city"],
                    "tags": r["tags"], "pickup": bool(r.get("pickup")),  # R32
                })).scalar_one()
                for c_order, (category, items) in enumerate(r["menu"].items()):
                    cid = sid("category", r["slug"], category)
                    await conn.execute(UPSERT_CATEGORY, {"id": cid, "restaurant_id": rid, "name": category, "sort_order": c_order})
                    for i_order, (name, price, veg, desc, custom) in enumerate(items):
                        item_id = sid("item", r["slug"], name)
                        await conn.execute(UPSERT_ITEM, {
                            "id": item_id, "restaurant_id": rid, "category_id": cid,
                            "name": name, "description": desc, "price": Decimal(price), "category": category,
                            "is_veg": veg, "sort_order": i_order, "image_url": dish_photo(name),
                        })
                        # Option groups (P10): one per customization on the board.
                        await conn.execute(text("DELETE FROM menu_item_option_groups WHERE menu_item_id = :i"), {"i": item_id})
                        for g_order, g in enumerate(custom):
                            gid = sid("group", r["slug"], name, g["name"])
                            await conn.execute(UPSERT_GROUP, {
                                "id": gid, "restaurant_id": rid, "name": g["name"], "sort_order": g_order,
                                "min_picks": 1 if g.get("required") else 0, "max_picks": g.get("max", 1)})
                            for o_order, o in enumerate(g["options"]):
                                await conn.execute(UPSERT_OPTION, {
                                    "id": sid("option", r["slug"], name, g["name"], o["name"]), "group_id": gid,
                                    "name": o["name"], "price": Decimal(str(o["price"])),
                                    "is_default": o_order == 0 and bool(g.get("required")), "sort_order": o_order})
                            await conn.execute(UPSERT_ITEM_GROUP, {"item": item_id, "group": gid, "sort_order": g_order})
                restaurant_ids[r["slug"]] = rid
                # Groups no item uses any more (e.g. copies made by migration 0008).
                await conn.execute(text(
                    "DELETE FROM option_groups g WHERE g.restaurant_id = :r AND NOT EXISTS "
                    "(SELECT 1 FROM menu_item_option_groups l WHERE l.group_id = g.id)"), {"r": rid})

        for email, name, admin_country, roles in data["admins"]:
            market = next(m for m in data["markets"] if m["country"] == admin_country)
            # users.role is the persona the current admin app checks; the scoped
            # permissions come from admin_role_assignments (shared/authz.py).
            persona = "super_admin" if any(r == "super_admin" for r, _ in roles) else "admin"
            user_id = await upsert_user(conn, email, name, persona, market, None, password_for(email, admin=True))
            for role, scope in roles:
                await conn.execute(UPSERT_ADMIN_ROLE, {
                    "id": sid("admin_role", email, role, scope), "user_id": user_id, "role": role, "scope": scope,
                })
            key = totp_secret_for(email)
            # Two-step sign-in (Round 8): enrolled with the seed's key, or (production) not at all.
            await conn.execute(text(
                "UPDATE users SET totp_secret = :s, totp_enabled_at = :at, totp_last_step = NULL WHERE id = :id"),
                {"s": _totp.encrypt_secret(key) if key else None, "at": datetime.now(UTC) if key else None, "id": user_id})
            await conn.execute(text("DELETE FROM recovery_codes WHERE user_id = :id"), {"id": user_id})
            row = ("Admin console", ", ".join(f"{r} @ {s}" for r, s in roles), email, password_for(email, admin=True))
            logins.append((*row, key) if key else row)

        await seed_rules(conn, sid("user", "admin@example.com"), data["markets"], data["rules"])
        await seed_hours_and_licences(conn, restaurant_ids)
        # Terms and Privacy drafts (R8 F10): test environments only; production's are published in the admin console.
        legal_docs = 0 if os.environ.get("APP_ENV", "").strip().lower() == "production" else await seed_legal(conn, sid, country)
        help_articles = await seed_help(conn, country)

        counts = (await conn.execute(text(
            "SELECT (SELECT count(*) FROM restaurants WHERE slug = ANY(:slugs)),"
            "       (SELECT count(*) FROM menu_items mi JOIN restaurants r ON r.id = mi.restaurant_id WHERE r.slug = ANY(:slugs)),"
            "       (SELECT count(*) FROM users WHERE email LIKE '%@example.com'),"
            "       (SELECT count(*) FROM cities), (SELECT count(*) FROM zones),"
            "       (SELECT count(*) FROM rules WHERE status = 'published')"
        ), {"slugs": [r["slug"] for m in data["markets"] for r in m["restaurants"]]})).one()
    await engine.dispose()
    print(f"Seeded {counts[3]} cities with {counts[4]} zones, {counts[5]} published rules, {counts[0]} restaurants, "
          f"{counts[1]} menu items, {counts[2]} users, {help_articles} help articles, {legal_docs} legal documents.")
    return logins


def main() -> None:
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set")
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    import argparse

    parser = argparse.ArgumentParser(description="Seed the Hyderabad + Boise test data (one country with --country).")
    parser.add_argument("--country", choices=sorted(c["code"] for c in COUNTRIES),
                        help="seed only this country (spec 03: each deployment holds its own)")
    country = parser.parse_args().country
    logins = asyncio.run(seed(url, country))
    if RANDOM_PASSWORDS:
        out = os.environ.get("SEED_LOGINS_FILE")
        if not out:
            sys.exit("SEED_PASSWORDS=random needs SEED_LOGINS_FILE (a path outside the repo)")
        # Admin rows have a fifth column: the authenticator key (two-step sign-in).
        rows = ["where\twho\temail\tpassword\ttotp_secret", *("\t".join(row) for row in logins)]
        Path(out).write_text("\n".join(rows) + "\n", encoding="utf-8")
        os.chmod(out, 0o600)
        print(f"{len(logins)} test logins with random passwords written to {out} (passwords not printed).")
        return
    print("\nTest logins (local/staging only):")
    width = max(len(row[2]) for row in logins)
    current = None
    for where, who, email, password, *key in logins:
        if where != current:
            print(f"\n  {where}")
            current = where
        print(f"    {email:<{width}}  {password:<15} {who}")
    if any(len(row) > 4 for row in logins):
        print(f"\n  Admins: two-step codes from an authenticator app with the key {SEED_TOTP_SECRET}")
    print()


if __name__ == "__main__":
    main()
