"""R27: a kitchen's tablet heartbeat (shared/kitchen_live.py): live for 60 s after a beat, the
gap recorded when it comes back, the demo simulator's beat only for kitchens no tablet runs,
and where a tablet is required at all."""
import time

import fakeredis
import pytest

from shared import kitchen_live as K
from shared.config import get_settings

RID = "6b7f3c1e-0000-4000-8000-000000000001"


@pytest.fixture
def r():  # type: ignore[no-untyped-def]
    return fakeredis.aioredis.FakeRedis(decode_responses=True)


async def test_live_for_60_seconds_after_a_heartbeat(r) -> None:  # type: ignore[no-untyped-def]
    now = time.time()
    assert (await K.status(RID, r, now)).live is False, "never heard from: not live"
    await K.beat(RID, "poll", r, now)
    s = await K.status(RID, r, now + 59)
    assert s.live and s.via == "poll" and not s.by_simulator
    assert (await K.status(RID, r, now + 61)).live is False, "silent for over 60 s: paused"


async def test_coming_back_records_the_gap(r) -> None:  # type: ignore[no-untyped-def]
    now = time.time()
    await K.beat(RID, "socket", r, now)
    await K.beat(RID, "socket", r, now + 10)
    assert (await K.status(RID, r, now + 10)).gap_from is None, "a beat 10 s later is no gap"
    await K.beat(RID, "poll", r, now + 310)
    s = await K.status(RID, r, now + 310)
    assert s.live
    assert s.gap_from is not None and s.gap_to is not None
    assert abs(s.gap_from.timestamp() - (now + 10 + K.LIVE_SECONDS)) < 1, "paused from 60 s after the last beat"
    assert abs(s.gap_to.timestamp() - (now + 310)) < 1, "to the beat that brought it back"


async def test_the_demo_simulator_keeps_only_kitchens_no_tablet_runs_live(r) -> None:  # type: ignore[no-untyped-def]
    now = time.time()
    await K.sim_beat([RID], r)
    s = await K.status(RID, r, now)
    assert s.live and s.by_simulator, "a demo kitchen with no tablet: the simulator keeps it open"
    # A real tablet runs it (R26: Morning Ridge Bakery on the lead's tablet), then goes quiet:
    await K.beat(RID, "socket", r, now - 120)
    await K.sim_beat([RID], r)
    s = await K.status(RID, r, now)
    assert s.live is False and not s.by_simulator, "the simulator never keeps a tablet's kitchen open"


def test_required_by_environment(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    s = get_settings()
    for env, flag, want in (("qa", "auto", True), ("production", "auto", True), ("staging", "auto", True),
                            ("development", "auto", False), ("test", "auto", False), ("local", "auto", False),
                            ("development", "1", True), ("production", "0", False)):
        monkeypatch.setattr(s, "APP_ENV", env)
        monkeypatch.setattr(s.catalog, "KITCHEN_TABLET_REQUIRED", flag)
        assert K.required() is want, (env, flag)


def test_only_the_present_needs_a_tablet() -> None:
    from datetime import UTC, datetime, timedelta

    from core_api.modules.catalog.service.menu import is_present

    now = datetime.now(UTC)
    assert is_present(None) and is_present(now) and is_present(now - timedelta(seconds=2))
    assert not is_present(now - timedelta(days=30)), "the demo seed's history is priced in the past"
    assert not is_present(now + timedelta(hours=1))


# ── R49: a stuck tablet (socket answers, order fetches fail) ─────────────────────────────────────

async def test_a_tablet_that_answers_but_cannot_fetch_is_stuck_after_60_seconds_and_resumes_after_2_fetches(r) -> None:  # type: ignore[no-untyped-def]
    t0 = time.time()
    await K.beat(RID, "poll", r, t0)
    assert not (await K.fetched(RID, r, t0)), "a good fetch while not stuck ends nothing"
    for s in range(10, 130, 10):  # the socket keeps answering every 10 s; every fetch fails from t0 on
        await K.beat(RID, "socket", r, t0 + s)
        st = await K.status(RID, r, t0 + s)
        if s <= K.STUCK_SECONDS:
            assert st.live and not st.stuck, s
        else:
            assert not st.live and st.stuck, f"{s} s without a good fetch: stuck (paused within 90 s)"
    since = await K.stuck_since(RID, r)
    assert since is not None and abs(since.timestamp() - (t0 + K.STUCK_SECONDS)) < 1
    # the tablet fetches again: one good fetch isn't enough, the second resumes it
    assert not await K.fetched(RID, r, t0 + 130)
    await K.beat(RID, "poll", r, t0 + 130)
    assert (await K.status(RID, r, t0 + 131)).stuck, "1 good fetch: still paused"
    assert await K.fetched(RID, r, t0 + 142), "the 2nd good fetch ends the stuck spell"
    await K.beat(RID, "poll", r, t0 + 142)
    st = await K.status(RID, r, t0 + 143)
    assert st.live and not st.stuck
    assert await K.stuck_since(RID, r) is None


async def test_a_new_session_gets_60_seconds_before_its_first_fetch_counts(r) -> None:  # type: ignore[no-untyped-def]
    t0 = time.time()
    await K.fetched(RID, r, t0 - 3600)  # yesterday's session fetched; this one hasn't yet
    await K.beat(RID, "socket", r, t0)  # a new session (no beat for an hour)
    await K.beat(RID, "socket", r, t0 + 50)
    assert (await K.status(RID, r, t0 + 50)).live, "the session's own first minute"
    await K.beat(RID, "socket", r, t0 + 61)
    assert (await K.status(RID, r, t0 + 61)).stuck


async def test_a_silent_tablet_is_paused_as_before_not_stuck(r) -> None:  # type: ignore[no-untyped-def]
    t0 = time.time()
    await K.beat(RID, "socket", r, t0)
    st = await K.status(RID, r, t0 + 200)
    assert not st.live and not st.stuck, "no heartbeat at all: the R27 pause (Not taking orders right now)"
    assert await K.tablets(r) == [RID]


async def test_a_kitchen_pinned_to_the_simulator_ignores_tablet_beats_until_the_pin_ends(r) -> None:  # type: ignore[no-untyped-def]
    """R62: QA's customer kitchen: a partner screen's tablet opening it must not leave a record that later goes silent."""
    now = time.time()
    await K.beat("k1", "poll", r, now=now - 30)  # a tablet ran it before the pin
    await K.pin_to_simulator("k1", 600, r)
    assert await r.get(K.tablet_key("k1")) is None, "the pin clears the tablet record"
    await K.beat("k1", "poll", r, now=now)
    assert await r.get(K.tablet_key("k1")) is None, "a pinned kitchen's tablet beat is not recorded"
    await K.sim_beat(["k1"], r)
    assert (await K.status("k1", r)).by_simulator is True, "the simulator's beat governs it"
    await r.delete(K.pin_key("k1"))
    await K.beat("k1", "poll", r)
    assert await r.get(K.tablet_key("k1")) is not None, "without a pin a tablet governs as before"


async def test_a_pinned_kitchen_stays_live_with_no_beat_at_all_and_pauses_when_the_pin_ends(r) -> None:  # type: ignore[no-untyped-def]
    """R62: the simulator never played QA's customer kitchen; a fixture's 60 s beat left it silent between fixtures."""
    assert (await K.status("k2", r)).live is False
    await K.pin_to_simulator("k2", 600, r)
    t = await K.status("k2", r, now=time.time() + 300)
    assert t.live is True and t.by_simulator is True
    await r.delete(K.pin_key("k2"))
    assert (await K.status("k2", r)).live is False, "unpinned with no beat: paused, as any kitchen"
