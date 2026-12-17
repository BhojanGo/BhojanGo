"""Spec 03 section 8: `tools/seed/seed.py --country IN` seeds India only (each deployment holds its own country).

Runs on a database of its own, made next to the test database for this file and dropped after it: migrated like a
new one, then seeded with --country IN.

    RUN_MIGRATED_DB_TESTS=1 uv run pytest core_api/integration/test_seed_one_country.py -v
"""
import asyncio
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent


def _test_db():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("test_db_tool", ROOT / "tools" / "test_db.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


@pytest.fixture(scope="module")
def india_only() -> str:  # type: ignore[misc]
    """A fresh database (its name has "test" in it, like every database tests write to), seeded with --country IN."""
    tdb = _test_db()
    base = os.environ["DATABASE_URL"]
    name = f"{tdb.database_label(base)}_seed_in"[:63]
    url = tdb.with_database(base, name)
    asyncio.run(tdb._admin(base, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    asyncio.run(tdb._admin(base, f'CREATE DATABASE "{name}"'))
    try:
        asyncio.run(tdb._init(url))
        env = {**os.environ, "DATABASE_URL": url, "PYTHONIOENCODING": "utf-8"}
        for step in ([sys.executable, "-m", "alembic", "upgrade", "head"],
                     [sys.executable, str(ROOT / "tools" / "seed" / "seed.py"), "--country", "IN"]):
            done = subprocess.run(step, cwd=BACKEND, env=env, capture_output=True, text=True, timeout=600)
            assert done.returncode == 0, f"{step}: {done.stdout[-2000:]}\n{done.stderr[-2000:]}"
        yield url
    finally:
        asyncio.run(tdb._admin(base, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


def rows(url: str, sql: str) -> list[tuple]:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    async def run() -> list[tuple]:
        engine = create_async_engine(url)
        try:
            async with engine.connect() as conn:
                return [tuple(r) for r in (await conn.execute(text(sql))).all()]
        finally:
            await engine.dispose()

    return asyncio.run(run())


def test_india_only_has_no_us_rows(india_only: str) -> None:
    url = india_only
    assert rows(url, "SELECT code FROM countries") == [("IN",)]
    cities = {r[0] for r in rows(url, "SELECT code FROM cities")}
    assert "IN-TG-HYD" in cities and all(c.startswith("IN-") for c in cities), cities
    assert rows(url, "SELECT count(*) FROM regions WHERE code NOT LIKE 'IN-%'") == [(0,)]
    assert rows(url, "SELECT count(*) FROM restaurants WHERE country <> 'IN'") == [(0,)]
    assert rows(url, "SELECT count(*) FROM restaurants") != [(0,)]
    assert rows(url, "SELECT count(*) FROM users WHERE country <> 'IN'") == [(0,)]
    assert rows(url, "SELECT count(*) FROM users WHERE phone LIKE '+1%'") == [(0,)]
    assert rows(url, "SELECT count(*) FROM users WHERE phone LIKE '+91%'") != [(0,)]
    assert rows(url, "SELECT count(*) FROM rules WHERE market_scope NOT LIKE 'IN%' AND market_scope <> '*'") == [(0,)]
    assert rows(url, "SELECT count(*) FROM legal_documents WHERE country <> 'IN'") == [(0,)]
    assert rows(url, "SELECT count(*) FROM help_articles WHERE country NOT IN ('IN', '*')") == [(0,)]
    assert rows(url, "SELECT count(*) FROM admin_role_assignments WHERE scope NOT LIKE 'IN%' AND scope <> '*'") == [(0,)]
    assert rows(url, "SELECT count(*) FROM payout_accounts WHERE country <> 'IN'") == [(0,)]


def test_india_has_its_staff(india_only: str) -> None:
    """Staff accounts are per deployment: the super admin and India's country manager live here."""
    staff = dict(rows(india_only, "SELECT u.email, u.country FROM users u JOIN admin_role_assignments a "
                                  "ON a.user_id = u.id WHERE a.role IN ('super_admin', 'country_manager')"))
    assert staff == {"admin@example.com": "IN", "cm.in@example.com": "IN"}
