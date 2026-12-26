"""R61: the fixtures' rider state goes to realtime's Redis database, not core_api's."""
from core_api.modules.qa_fixtures.service import realtime_redis_url


def test_realtime_is_three_databases_above_core():
    assert realtime_redis_url("redis://valkey:6379/0") == "redis://valkey:6379/3"  # US
    assert realtime_redis_url("redis://valkey:6379/1") == "redis://valkey:6379/4"  # India


def test_an_explicit_url_wins():
    assert realtime_redis_url("redis://valkey:6379/0", "redis://other:6379/9") == "redis://other:6379/9"


def test_a_url_with_no_database_is_left_alone():
    assert realtime_redis_url("redis://valkey:6379") == "redis://valkey:6379"


def test_past_the_last_database_realtime_shares_it():
    assert realtime_redis_url("redis://localhost:6379/15") == "redis://localhost:6379/15"  # CI: every service on 15
    assert realtime_redis_url("redis://localhost:6379/12") == "redis://localhost:6379/15"


def test_partner_fix_shape_and_place(monkeypatch):
    """R67: a tracked order's partner has a live fix where the map expects them: before pickup on the far side of the
    kitchen, after pickup between the kitchen and home; in realtime's location key, in update_location's shape."""
    import asyncio
    import json
    import uuid
    from types import SimpleNamespace

    from core_api.modules.qa_fixtures import service

    stored: dict = {}

    class R:
        async def set(self, key, value, ex=None):
            stored[key] = (json.loads(value), ex)

    async def fake():
        return R()

    monkeypatch.setattr(service, "get_realtime_redis", fake)
    rider = SimpleNamespace(id=uuid.uuid4())
    kitchen = SimpleNamespace(lat=17.4, lng=78.4)
    asyncio.run(service._partner_fix(rider, kitchen, "picked_up"))
    fix, ttl = stored[f"driver:{rider.id}:location"]
    assert fix["driver_id"] == str(rider.id) and ttl and "timestamp" in fix
    home = (17.4 + service.ADDRESS_OFFSET, 78.4 + service.ADDRESS_OFFSET)
    assert 17.4 < fix["lat"] < home[0] and 78.4 < fix["lng"] < home[1]  # on the way home
    asyncio.run(service._partner_fix(rider, kitchen, "accepted"))
    fix, _ = stored[f"driver:{rider.id}:location"]
    assert fix["lat"] < 17.4 and fix["lng"] < 78.4  # coming to the kitchen from the far side
