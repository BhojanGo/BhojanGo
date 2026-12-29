"""R75: the lead's own QA logins, in one country's QA database (infra/scripts/qa-logins.sh runs it in core-api-<c>).

QA only: refused in production (demo_guard); qa-logins.sh runs it only on the QA server. The emails and the password HASHES come
from the environment (QA_LOGINS_JSON: {"admin"|"owner"|"rider": {"email": ..., "hash": ...}}, a GitHub secret);
no plain password ever reaches the server, the repository or a log, and this prints no email.

  admin  super admin (super_admin @ *), no second step on QA (users.mfa_exempt; ignored in production)
  owner  restaurant owner of one demo restaurant in the country (OWNED below; the seed partner owned it before:
         run this again after a seed, which gives it back)
  rider  delivery partner ready to go online: every onboarding step done (fake payout account), like the seed's

Idempotent: users are upserted by email (an existing account keeps its id and history).
  usage: QA_LOGINS_JSON=... python qa_logins.py --country US|IN
"""
import asyncio
import json
import os
import sys
import uuid
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from demo_guard import refuse_production

    refuse_production(what="qa logins")  # and qa-logins.sh runs it only on the server whose server.conf says ENV=qa

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

NS = uuid.UUID("5d0c4f53-6a3e-4b8e-9a51-7c3f2b9e1d75")
# The demo restaurant each country's owner login runs: one no test or rehearsal refers to.
OWNED = {"US": "foothills-pizza-co-north-end", "IN": "curry-leaf-gachibowli"}
MARKET = {"US": ("USD", "en-US"), "IN": ("INR", "en-IN")}
NAMES = {"admin": "Srinivas (QA super admin)", "owner": "BhojanGo QA Restaurant Owner", "rider": "BhojanGo QA Delivery Partner"}
ROLES = {"admin": "super_admin", "owner": "restaurant_owner", "rider": "driver"}

UPSERT = text("""
INSERT INTO users (id, email, phone, full_name, hashed_password, role, country, preferred_currency, preferred_locale,
                   loyalty_points, is_active, is_verified, is_phone_verified, mfa_exempt, created_at, updated_at)
VALUES (:id, :email, NULL, :name, :hash, :role, :country, :currency, :locale, 0, true, true, false, true, now(), now())
ON CONFLICT (email) DO UPDATE SET hashed_password = EXCLUDED.hashed_password, role = EXCLUDED.role,
    country = EXCLUDED.country, is_active = true, is_verified = true, mfa_exempt = true,
    password_changed_at = now(), updated_at = now()
RETURNING id
""")


async def run(url: str, country: str, logins: dict) -> list[str]:
    done: list[str] = []
    engine = create_async_engine(url, hide_parameters=True)  # an error never shows an email or a hash
    async with engine.begin() as conn:
        ids = {}
        for who in ("admin", "owner", "rider"):
            entry = logins[who]
            email, hashed = entry["email"].strip().lower(), entry["hash"]
            if not hashed.startswith("$argon2"):
                sys.exit(f"{who}: the password must come as an Argon2 hash")
            currency, locale = MARKET[country]
            ids[who] = (await conn.execute(UPSERT, {
                "id": uuid.uuid5(NS, f"user/{email}"), "email": email, "name": NAMES[who], "hash": hashed,
                "role": ROLES[who], "country": country, "currency": currency, "locale": locale,
            })).scalar_one()
        # Super admin in this country's console; no authenticator (mfa_exempt), no old recovery codes.
        await conn.execute(text("""
            INSERT INTO admin_role_assignments (id, user_id, role, scope, created_at)
            VALUES (:id, :u, 'super_admin', '*', now()) ON CONFLICT (user_id, role, scope) DO NOTHING"""),
            {"id": uuid.uuid5(NS, f"admin_role/{ids['admin']}"), "u": ids["admin"]})
        await conn.execute(text("UPDATE users SET totp_secret = NULL, totp_enabled_at = NULL, totp_last_step = NULL "
                                "WHERE id = :u"), {"u": ids["admin"]})
        await conn.execute(text("DELETE FROM recovery_codes WHERE user_id = :u"), {"u": ids["admin"]})
        done.append("admin: super_admin @ *, second step off (QA)")
        # The owner runs one demo restaurant.
        row = (await conn.execute(text("UPDATE restaurants SET owner_id = :u WHERE slug = :s RETURNING name"),
                                  {"u": ids["owner"], "s": OWNED[country]})).first()
        if row is None:
            sys.exit(f"owner: demo restaurant {OWNED[country]} not found (seed QA first)")
        done.append(f"owner: runs {row[0]}")
        # The delivery partner has finished onboarding.
        for kind in ("licence", "insurance", "background_check"):
            await conn.execute(text("""
                INSERT INTO rider_documents (id, rider_id, kind, status, file_key, created_at, updated_at, reviewed_at)
                VALUES (:id, :r, :kind, 'approved', :key, now(), now(), now())
                ON CONFLICT (rider_id, kind) DO UPDATE SET status = 'approved', updated_at = now(), reviewed_at = now()"""),
                {"id": uuid.uuid5(NS, f"rider_document/{ids['rider']}/{kind}"), "r": ids["rider"], "kind": kind,
                 "key": None if kind == "background_check" else f"rider_document/{ids['rider']}/seed-{kind}.jpg"})
        # Ready to go online: the identity step (no phone on this login: marked verified, QA only) and a payout
        # account with the fake provider, like the seed's riders.
        await conn.execute(text("UPDATE users SET is_phone_verified = true WHERE id = :u"), {"u": ids["rider"]})
        await conn.execute(text("""
            INSERT INTO payout_accounts (id, payee_type, payee_id, provider, external_id, status, country, created_at)
            VALUES (:id, 'rider', :r, 'fake', :ext, 'active', :c, now()) ON CONFLICT (id) DO NOTHING"""),
            {"id": uuid.uuid5(NS, f"payout_account/{ids['rider']}"), "r": ids["rider"],
             "ext": f"fake_acct_{ids['rider'].hex[:12]}", "c": country})
        done.append("rider: onboarding approved (identity, licence, insurance, background check, payout account)")
    await engine.dispose()
    return done


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="The lead's QA logins in one country's database.")
    parser.add_argument("--country", choices=sorted(OWNED), required=True)
    country = parser.parse_args().country
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        sys.exit("DATABASE_URL is not set")
    url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    logins = json.loads(os.environ.get("QA_LOGINS_JSON") or "{}")
    if set(logins) != {"admin", "owner", "rider"}:
        sys.exit("QA_LOGINS_JSON needs admin, owner and rider")
    try:
        done = asyncio.run(run(url, country, logins))
    except Exception as e:  # noqa: BLE001 - only the error's kind: its text could carry an email (public CI log)
        sys.exit(f"{country} qa logins failed: {type(e).__name__}")
    for line in done:
        print(f"{country} {line}")


if __name__ == "__main__":
    main()
