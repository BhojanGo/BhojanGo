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
