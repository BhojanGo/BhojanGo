"""R72 on Postgres: the refunds safety net. A paid order cancelled without its refund (order dc736d26 on India
QA) is refunded by the sweeper exactly once, with an ops alert; after three failed attempts it stops and the
alert turns critical; a refund that failed at the provider is owed again and refunded with a new key; Razorpay's
refund.processed / refund.failed webhooks and the provider check settle refunds left "pending"."""
import hashlib
import hmac
import json
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from core_api.integration.test_orders_flow import (  # noqa: F401
    client,
    get,
    login,
    new_order,
    pay,
    payment,
    sweep,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


class Boom(Exception):
    pass


def refund_fails(monkeypatch, order_id: str, times: int | None = None) -> dict:  # type: ignore[no-untyped-def]
    """The fake provider's refund of ``order_id`` fails (``times`` times, or always); counts its calls. Other orders'
    refunds go through uncounted: orders earlier tests in the shard left paid and waiting are swept too (R73)."""
    from core_api.modules.payments.service.gateways import FakeGateway

    real = FakeGateway.refund
    calls = {"n": 0, "keys": []}

    async def refund(self, provider_payment_id, amount, idempotency_key, meta):  # type: ignore[no-untyped-def]
        if (meta or {}).get("order_id") != order_id:
            return await real(self, provider_payment_id, amount, idempotency_key, meta)
        calls["n"] += 1
        calls["keys"].append(idempotency_key)
        if times is None or calls["n"] <= times:
            raise Boom("provider said no")
        return await real(self, provider_payment_id, amount, idempotency_key, meta)

    monkeypatch.setattr(FakeGateway, "refund", refund)
    return calls


async def held_sweep(minutes: float = 10) -> dict:
    from core_api.modules.payments.service.order_payments import sweep_held_refunds
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        counts = await sweep_held_refunds(db, now=datetime.now(UTC) + timedelta(minutes=minutes), limit=500)
        await db.commit()
    return counts


async def refunds_of(order_id: str) -> list:
    from sqlalchemy import select

    from core_api.modules.payments.models.payment import Refund
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return list((await db.execute(select(Refund).where(Refund.order_id == uuid.UUID(order_id))
                                      .order_by(Refund.created_at))).scalars())


async def alert_of(order_id: str):  # type: ignore[no-untyped-def]
    from sqlalchemy import select

    from core_api.modules.support.models import OpsAlert
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return (await db.execute(select(OpsAlert).where(OpsAlert.fingerprint == f"refund-held:{order_id}"))).scalar_one_or_none()


async def never_accepted_without_refund(client: AsyncClient, monkeypatch, email: str) -> dict:  # noqa: F811
    """dc736d26: paid, never accepted, cancelled by the timeout, and its refund failed."""
    cust = await login(client, email)
    order = await new_order(client, cust)
    await pay(client, cust, order)
    calls = refund_fails(monkeypatch, order["id"], times=1)
    await sweep(minutes=4)
    o = await get(client, cust, order["id"])
    assert (o["status"], o["cancellation_reason"]) == ("cancelled", "restaurant_no_response")
    assert (await payment(order["id"]))["status"] == "succeeded" and calls["n"] == 1  # the money is still held
    # the customer is told the refund is on its way (the sweeper sends it), never "you have not been charged"
    from sqlalchemy import select

    from shared.db import AsyncSessionLocal
    from shared.outbox import OutboxEvent

    async with AsyncSessionLocal() as db:
        env = (await db.execute(select(OutboxEvent.envelope).where(
            OutboxEvent.aggregate_id == order["id"], OutboxEvent.event_type == "order.cancelled"))).scalar_one()
    assert env["payload"]["refund_amount"] == (await payment(order["id"]))["amount"]
    return {"order": order, "cust": cust, "calls": calls}


async def test_never_accepted_and_not_refunded_is_refunded_once_with_an_alert(client: AsyncClient, monkeypatch) -> None:  # noqa: F811
    s = await never_accepted_without_refund(client, monkeypatch, "customer2.hyd@example.com")
    oid = s["order"]["id"]
    await held_sweep(minutes=1)  # within the grace: the cancellation's own refund still has its chance
    assert (await payment(oid))["status"] == "succeeded"
    await held_sweep()
    p = await payment(oid)
    assert p["status"] == "refunded" and p["refunded"] == p["amount"]
    rows = await refunds_of(oid)
    assert len(rows) == 1 and rows[0].amount == p["amount"] and rows[0].kind == "full"
    alert = await alert_of(oid)
    assert alert is not None and alert.status == "firing" and alert.severity == "warning" and "refunded now" in alert.summary
    # exactly once: more sweeps, and the cancellation path again, refund nothing more
    await held_sweep()
    await held_sweep()
    assert len(await refunds_of(oid)) == 1 and s["calls"]["n"] == 2
    assert (await get(client, s["cust"], oid))["refunded"] == pytest.approx(p["amount"] / 100)


async def test_failures_back_off_page_once_at_three_and_give_up_after_two_days(client: AsyncClient, monkeypatch) -> None:  # noqa: F811
    """dc736d26 again: Razorpay kept turning the refund down (the account's balance was short of it). The sweeper
    retries after 1, 5 and 15 minutes, then hourly; the third failure turns the alert critical (paged once); after
    HELD_GIVE_UP tries it stops for a person; and once the provider takes it, it is refunded once."""
    from core_api.modules.payments.service import order_payments

    s = await never_accepted_without_refund(client, monkeypatch, "customer3.hyd@example.com")
    oid = s["order"]["id"]
    calls = refund_fails(monkeypatch, oid)  # always
    for minutes in (10, 11.5, 17, 18, 33):  # tries at 10, 11.5 (after 1 min), 17 (after 5); 18 is too soon; 33 (after 15)
        await held_sweep(minutes)
    assert calls["n"] == 4
    assert (await payment(oid))["status"] == "succeeded" and not await refunds_of(oid)
    alert = await alert_of(oid)
    assert alert.severity == "critical" and "still not refunded" in alert.summary and "keeps trying" in alert.description
    await held_sweep(60)  # within the hour: nothing
    assert calls["n"] == 4

    from sqlalchemy import select

    from core_api.modules.payments.models.payment import PaymentIntent
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:  # two days of hourly tries later
        intent = (await db.execute(select(PaymentIntent).where(PaymentIntent.order_id == uuid.UUID(oid)))).scalar_one()
        intent.metadata_ = {**intent.metadata_, "refund_sweep_tries": order_payments.HELD_GIVE_UP - 1}
        await db.commit()
    await held_sweep(200)
    alert = await alert_of(oid)
    assert calls["n"] == 5 and "by hand" in alert.description
    await held_sweep(400)
    assert calls["n"] == 5  # given up: a person refunds it


async def test_a_refund_turned_down_for_a_while_is_made_once_the_provider_takes_it(client: AsyncClient, monkeypatch) -> None:  # noqa: F811
    s = await never_accepted_without_refund(client, monkeypatch, "customer2.hyd@example.com")
    oid = s["order"]["id"]
    calls = refund_fails(monkeypatch, oid, times=2)  # turned down twice, then taken
    for minutes in (10, 11.5, 17, 40, 60):
        await held_sweep(minutes)
    assert calls["n"] == 3
    p = await payment(oid)
    assert p["status"] == "refunded" and len(await refunds_of(oid)) == 1
    assert "refunded now" in (await alert_of(oid)).summary


def razorpay_body(event: str, refund_id: str, status: str, amount: int) -> bytes:
    return json.dumps({"event": event, "payload": {"refund": {"entity": {
        "id": refund_id, "entity": "refund", "amount": amount, "currency": "INR", "payment_id": "pay_test", "status": status}}}}).encode()


async def post_razorpay(client: AsyncClient, monkeypatch, body: bytes):  # type: ignore[no-untyped-def]  # noqa: F811
    from shared.config import get_settings

    monkeypatch.setattr(get_settings().payments, "RAZORPAY_WEBHOOK_SECRET", "whsec_r72_test")
    sig = hmac.new(b"whsec_r72_test", body, hashlib.sha256).hexdigest()
    return await client.post("/api/v1/payments/razorpay/webhook", content=body,
                             headers={"content-type": "application/json", "x-razorpay-signature": sig})


async def as_razorpay_refund(order_id: str, refund_id: str) -> None:
    """The order's refund, as Razorpay left it: pending, under a Razorpay refund id."""
    from sqlalchemy import update

    from core_api.modules.payments.models.payment import Refund
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        await db.execute(update(Refund).where(Refund.order_id == uuid.UUID(order_id))
                         .values(provider_refund_id=refund_id, status="pending"))
        await db.commit()


async def test_razorpay_refund_processed_settles_and_failed_is_refunded_again(client: AsyncClient, monkeypatch) -> None:  # noqa: F811
    cust = await login(client, "customer4.hyd@example.com")
    order = await new_order(client, cust)
    await pay(client, cust, order)
    await sweep(minutes=4)  # cancelled, refunded
    p = await payment(order["id"])
    assert p["status"] == "refunded"
    rid = f"rfnd_{uuid.uuid4().hex[:14]}"
    await as_razorpay_refund(order["id"], rid)

    r = await post_razorpay(client, monkeypatch, razorpay_body("refund.failed", rid, "failed", p["amount"]))
    assert r.status_code == 200 and r.json()["updated"] == 1, r.text
    assert (await refunds_of(order["id"]))[0].status == "failed"
    assert (await payment(order["id"]))["status"] == "succeeded"  # the money is owed again
    # the same event again changes nothing
    r = await post_razorpay(client, monkeypatch, razorpay_body("refund.failed", rid, "failed", p["amount"]))
    assert r.json().get("duplicate") is True

    calls = refund_fails(monkeypatch, order["id"], times=0)  # the provider works now: count the calls and keys
    await held_sweep()
    rows = await refunds_of(order["id"])
    assert [x.status for x in rows] == ["failed", "succeeded"] and calls["n"] == 1
    assert calls["keys"][0].endswith(":1")  # a new idempotency key for the new attempt
    assert (await payment(order["id"]))["status"] == "refunded"

    rid2 = f"rfnd_{uuid.uuid4().hex[:14]}"
    from sqlalchemy import update

    from core_api.modules.payments.models.payment import Refund
    from shared.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        await db.execute(update(Refund).where(Refund.id == rows[1].id).values(provider_refund_id=rid2, status="pending"))
        await db.commit()
    r = await post_razorpay(client, monkeypatch, razorpay_body("refund.processed", rid2, "processed", p["amount"]))
    assert r.status_code == 200 and r.json()["updated"] == 1
    assert (await refunds_of(order["id"]))[1].status == "processed"


async def test_a_refund_left_pending_is_checked_at_the_provider(client: AsyncClient, monkeypatch) -> None:  # noqa: F811
    from sqlalchemy import update

    from core_api.modules.payments.models.payment import PaymentIntent
    from core_api.modules.payments.service import razorpay_svc
    from core_api.modules.payments.service.order_payments import check_pending_refunds
    from shared.db import AsyncSessionLocal

    cust = await login(client, "customer5.hyd@example.com")
    order = await new_order(client, cust)
    await pay(client, cust, order)
    await sweep(minutes=4)
    rid = f"rfnd_{uuid.uuid4().hex[:14]}"
    await as_razorpay_refund(order["id"], rid)
    async with AsyncSessionLocal() as db:  # paid by Razorpay, whose refund webhook never came
        await db.execute(update(PaymentIntent).where(PaymentIntent.order_id == uuid.UUID(order["id"])).values(provider="razorpay"))
        await db.commit()
    asked: list[str] = []

    async def refund_status(refund_id: str) -> str:
        asked.append(refund_id)
        return "processed"

    monkeypatch.setattr(razorpay_svc, "refund_status", refund_status)
    async with AsyncSessionLocal() as db:
        await check_pending_refunds(db, now=datetime.now(UTC) + timedelta(minutes=1), limit=500)
        await db.commit()
    assert rid not in asked  # too soon: its webhook may still come
    async with AsyncSessionLocal() as db:
        await check_pending_refunds(db, now=datetime.now(UTC) + timedelta(minutes=6), limit=500)
        await db.commit()
    assert rid in asked and (await refunds_of(order["id"]))[0].status == "processed"


async def test_a_refund_the_provider_answers_failed_is_not_counted_and_bounces_stop_the_sweeper(client: AsyncClient, monkeypatch) -> None:  # noqa: F811
    """R72 review: a "failed" answer is no refund (the money stays owed), and refunds that keep failing at the
    provider count as tries: after three the sweeper stops and pages instead of looping for ever."""
    from core_api.modules.payments.service.gateways import FakeGateway

    s = await never_accepted_without_refund(client, monkeypatch, "customer1.hyd@example.com")
    oid = s["order"]["id"]
    answers = {"n": 0}

    async def refund(self, provider_payment_id, amount, idempotency_key, meta):  # type: ignore[no-untyped-def]
        answers["n"] += 1
        return {"refund_id": f"fake_re_failed_{answers['n']}", "status": "failed"}

    monkeypatch.setattr(FakeGateway, "refund", refund)
    for minutes in (10, 11.5, 17):
        await held_sweep(minutes)
    p = await payment(oid)
    assert p["status"] == "succeeded" and p["refunded"] == 0 and not await refunds_of(oid)  # nothing counted as refunded
    assert answers["n"] == 3
    alert = await alert_of(oid)
    assert alert.severity == "critical" and "is failed" in alert.description
