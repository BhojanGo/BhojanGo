"""Payments for orders: what the orders module asks of payments (P11).

* ``refund_in_full``: give back everything still refundable on an order
  (cancelled after it was paid, or paid after it was cancelled).
* ``sweep_held_refunds`` (R72): the safety net. A paid order that was cancelled but still holds the
  customer's money (its refund failed, or never ran) is refunded here, once, with an ops alert; and a
  refund still "pending" at the provider is asked for its final status (in case its webhook never came).
* ``place_review_order`` (R20): an app store review order costs nothing; it is
  paid on the spot with no payment provider (a $0 PaymentIntent is refused by
  Stripe, and there is nothing to charge).
"""
import uuid
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.modules.payments.models.payment import PaymentIntent, Refund
from core_api.modules.payments.service.gateways import gateway_by_name
from shared import outbox

REVIEW_PROVIDER = "review"  # payment_intents.provider of a review order's (zero) payment

logger = structlog.get_logger(__name__)


async def refund_in_full(db: AsyncSession, order_id: uuid.UUID, reason: str) -> dict | None:
    """Refund what remains of the order's captured payment, to where it came
    from. Idempotent: an order already fully refunded returns None."""
    rows = (await db.execute(
        select(PaymentIntent)
        .where(PaymentIntent.order_id == order_id, PaymentIntent.status.in_(("succeeded", "partially_refunded")))
        .with_for_update()
    )).scalars().all()
    done = None
    if any(i.amount - (i.refunded_amount or 0) > 0 and i.provider != "wallet" for i in rows):
        from core_api.modules.payments.service.disputes import no_refund_in_dispute

        await no_refund_in_dispute(db, order_id)  # R51: RefundError while the bank decides (or decided)
    for intent in rows:
        remaining = intent.amount - (intent.refunded_amount or 0)
        if remaining <= 0:
            continue
        # R72: a new key for each new attempt after a refund failed at the provider: the same key would only
        # hand back the failed refund (Stripe) or be taken for the refund already made (Razorpay's notes)
        failed = (await db.execute(select(func.count()).select_from(Refund).where(
            Refund.payment_intent_id == intent.id, Refund.status.in_(("failed", "canceled"))))).scalar_one()
        key = f"refund-in-full:{intent.id}" + (f":{failed}" if failed else "")
        if intent.provider == "wallet":
            from decimal import Decimal

            from core_api.modules.payments.repository.payment import WalletRepository

            await WalletRepository(db).credit(intent.user_id, Decimal(remaining) / 100, f"Refund: {reason}",
                                              reference_id=str(order_id), reference_type="refund")
            result = {"refund_id": f"wallet_refund_{uuid.uuid4()}", "status": "succeeded"}
        else:
            result = await gateway_by_name(intent.provider).refund(intent.provider_payment_id, remaining, key,
                                                                   {**intent.metadata_, "order_id": str(order_id)})
        if result["status"] in ("failed", "canceled"):
            # R72 review: the provider turned it down (or handed back a refund that failed): nothing came back,
            # so nothing is recorded as refunded; the caller logs it and the sweeper tries again with a new key
            from core_api.modules.payments.service.refunds import RefundError

            raise RefundError(f"the provider's refund {result['refund_id']} is {result['status']}")
        full = not intent.refunded_amount
        intent.refunded_amount = intent.amount
        intent.status = "refunded"
        intent.metadata_ = {**intent.metadata_, "refunds": [*intent.metadata_.get("refunds", []), {
            "idempotency_key": key, "refund_id": result["refund_id"], "amount": remaining, "status": result["status"],
            "refund_to": "original_payment", "reason": reason, "created_at": datetime.now(UTC).isoformat()}]}
        from core_api.modules.payments.service.refunds import reverse_tax

        await reverse_tax(intent, key, remaining, full)
        db.add(Refund(order_id=order_id, payment_intent_id=intent.id, amount=remaining, currency=intent.currency,
                      kind="full", reason=reason[:60], lines=[], provider_refund_id=result["refund_id"],
                      status=result["status"]))
        await outbox.add(db, "payment.refunded", "order", order_id, {
            "order_id": str(order_id), "user_id": str(intent.user_id), "payment_intent_id": str(intent.id),
            "amount": remaining, "currency": intent.currency, "reason": reason, "provider": intent.provider,
        }, "payment-svc")
        from core_api.modules.pricing.service import offer_budget

        await offer_budget.give_back(db, order_id)  # R38: refunded in full: the offer cost goes back to its budget
        logger.info("order_refunded_in_full", order_id=str(order_id), amount=remaining, reason=reason)
        done = {"refund_id": result["refund_id"], "amount": remaining, "currency": intent.currency}
    await db.flush()
    return done


async def refund_intent(db: AsyncSession, intent: PaymentIntent, reason: str) -> dict:
    """R54: give back one payment in full (a second payment for an order another payment already
    paid). The order isn't touched: it stays as its first payment placed it, with that payment's tax
    and offer; this one was never counted, so nothing else is reversed."""
    key = f"refund-duplicate:{intent.id}"
    result = await gateway_by_name(intent.provider).refund(intent.provider_payment_id, intent.amount, key,
                                                           {**intent.metadata_, "order_id": str(intent.order_id)})
    intent.refunded_amount = intent.amount
    intent.status = "refunded"
    intent.metadata_ = {**intent.metadata_, "refunds": [*intent.metadata_.get("refunds", []), {
        "idempotency_key": key, "refund_id": result["refund_id"], "amount": intent.amount, "status": result["status"],
        "refund_to": "original_payment", "reason": reason, "created_at": datetime.now(UTC).isoformat()}]}
    db.add(Refund(order_id=intent.order_id, payment_intent_id=intent.id, amount=intent.amount, currency=intent.currency,
                  kind="full", reason=reason[:60], lines=[], provider_refund_id=result["refund_id"], status=result["status"]))
    await outbox.add(db, "payment.refunded", "order", intent.order_id, {
        "order_id": str(intent.order_id), "user_id": str(intent.user_id), "payment_intent_id": str(intent.id),
        "amount": intent.amount, "currency": intent.currency, "reason": reason, "provider": intent.provider,
    }, "payment-svc")
    await db.flush()
    logger.warning("duplicate_payment_refunded_in_full", order_id=str(intent.order_id), intent_id=str(intent.id), amount=intent.amount)
    return {"refund_id": result["refund_id"], "amount": intent.amount, "currency": intent.currency}


async def place_review_order(db: AsyncSession, order_id: uuid.UUID, user_id: uuid.UUID, currency: str) -> None:
    """Record a zero payment for an app store review order and place the order, in this
    transaction, as a provider's webhook would (payment.succeeded, then placed). The
    caller has checked it is one (orders: a review account's $0 order in its review-only
    city); no payment provider is called. Idempotent: a second call changes nothing."""
    from core_api.modules.payments.api.v1.payments import apply_payment_event
    from core_api.modules.payments.repository.payment import PaymentRepository

    provider_id = f"review:{order_id}"
    repo = PaymentRepository(db)
    if await repo.get_by_provider_id(provider_id) is None:
        await repo.create_intent(
            order_id=order_id, user_id=user_id, provider=REVIEW_PROVIDER, provider_payment_id=provider_id,
            amount=0, currency=currency, status="pending", idempotency_key=f"{order_id}:review",
            metadata_={"payment_method": "none", "review": True})
    await apply_payment_event(db, REVIEW_PROVIDER, {"event_type": "payment.succeeded", "provider_payment_id": provider_id,
                                                    "status": "succeeded", "event_id": provider_id})
    logger.info("review_order_placed_without_payment", order_id=str(order_id))


# ── R72: the safety net for refunds ──────────────────────────────────────────
HELD_GRACE = timedelta(minutes=2)       # a cancellation's own refund has had its chance by then
# R72: retry with backoff. A refund the provider turns down for a while (Razorpay refuses one bigger than the
# account's balance: dc736d26 on QA, its only payment of the day netted less than the refund) must keep being
# tried until the money is there, not given up after a minute.
HELD_BACKOFF = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1))
HELD_TRIES = 3                          # failed attempts before ops are paged (once); it keeps trying hourly
HELD_GIVE_UP = 48                       # about two days of hourly tries: then a person refunds it by hand
PENDING_CHECK_AFTER = timedelta(minutes=5)
PENDING_CHECK_WITHIN = timedelta(days=30)
ALERT_NAME = "PaidOrderNotRefunded"
SETTLED = ("succeeded", "processed")    # a refund's final, good status (Stripe, Razorpay)


async def sweep_held_refunds(db: AsyncSession, now: datetime | None = None, limit: int = 20) -> dict[str, int]:
    """Refund every paid order that is cancelled but still holds money: once (``refund_in_full`` locks
    the payment and is idempotent, and the provider gets an idempotency key), with an ops alert, since
    it means a cancellation's own refund didn't happen. A payment in a dispute is left to the bank. A
    failure is tried again after HELD_BACKOFF; the HELD_TRIES-th failure pages; after HELD_GIVE_UP it
    stops for a person to refund by hand. Safe with several core_api replicas."""
    from core_api.modules.orders.models.order import Order
    from core_api.modules.payments.service.disputes import IN_DISPUTE

    now = now or datetime.now(UTC)
    counts = {"refunded": 0, "failed": 0}
    meta = PaymentIntent.metadata_
    rows = (await db.execute(
        select(PaymentIntent).join(Order, Order.id == PaymentIntent.order_id)
        .where(PaymentIntent.status.in_(("succeeded", "partially_refunded")),
               PaymentIntent.amount > func.coalesce(PaymentIntent.refunded_amount, 0),
               func.coalesce(meta["refund_sweep"].as_string(), "").not_in(("in_dispute", "gave_up")),
               func.coalesce(meta["refund_sweep_next"].as_string(), "") < now.isoformat(),  # ISO UTC: in time order
               Order.status == "cancelled", Order.cancelled_at < now - HELD_GRACE)
        .order_by(Order.cancelled_at).limit(limit).with_for_update(of=PaymentIntent, skip_locked=True)
    )).scalars().all()
    for intent in rows:
        order = await db.get(Order, intent.order_id)
        held = intent.amount - (intent.refunded_amount or 0)
        # R72 review: refunds that failed at the provider after they were made count as tries too, or a card
        # that always bounces refunds would loop for ever without paging anyone
        bounced = (await db.execute(select(func.count()).select_from(Refund).where(
            Refund.payment_intent_id == intent.id, Refund.status.in_(("failed", "canceled"))))).scalar_one()
        error = f"{bounced} refund(s) failed at the provider"
        if int(intent.metadata_.get("refund_sweep_tries", 0)) + bounced < HELD_GIVE_UP:
            try:
                async with db.begin_nested():
                    done = await refund_in_full(db, intent.order_id, order.cancellation_reason or "cancelled")
            except Exception as e:  # noqa: BLE001 - one payment must not stop the rest
                await db.refresh(intent)  # as the savepoint left it
                if str(e) == IN_DISPUTE:
                    intent.metadata_ = {**intent.metadata_, "refund_sweep": "in_dispute"}
                    logger.warning("held_refund_left_to_dispute", order_id=str(intent.order_id))
                    continue
                error = str(e)[:300]
            else:
                if done:
                    counts["refunded"] += 1
                    logger.warning("held_refund_made", order_id=str(intent.order_id), amount=done["amount"],
                                   refund_id=done["refund_id"])
                    await _alert(db, intent, order, done["amount"], now, refunded=True, refund_id=done["refund_id"])
                continue  # refunded now, or nothing was left to refund
        counts["failed"] += 1
        own = int(intent.metadata_.get("refund_sweep_tries", 0)) + 1
        tries = own + bounced
        gave_up = tries >= HELD_GIVE_UP
        wait = HELD_BACKOFF[min(own, len(HELD_BACKOFF)) - 1]
        page = gave_up or (tries >= HELD_TRIES and not intent.metadata_.get("refund_sweep_paged"))
        intent.metadata_ = {**intent.metadata_, "refund_sweep_tries": own, "refund_sweep_next": (now + wait).isoformat(),
                            "refund_sweep_error": error, **({"refund_sweep_paged": True} if page else {}),
                            **({"refund_sweep": "gave_up"} if gave_up else {})}
        logger.error("held_refund_failed", order_id=str(intent.order_id), tries=tries, error=error)
        await _alert(db, intent, order, held, now, refunded=False, error=error, tries=tries, gave_up=gave_up, page=page)
    await db.flush()
    if any(counts.values()):
        logger.info("held_refunds_swept", **counts)
    return counts


async def _alert(db: AsyncSession, intent: PaymentIntent, order, amount: int, now: datetime, *,  # type: ignore[no-untyped-def]
                 refunded: bool, refund_id: str | None = None, error: str | None = None, tries: int = 0,
                 gave_up: bool = False, page: bool = False) -> None:
    """One ops alert per order (admin: Alerts), updated as the sweeper goes: a warning while it retries,
    critical (and paged, once) from the HELD_TRIES-th failure, and when it gives up."""
    from decimal import Decimal

    from core_api.modules.support.models import OpsAlert
    from shared.money import format_money

    ref = str(intent.order_id)[:8]
    money = format_money(Decimal(amount) / 100, intent.currency)
    why = order.cancellation_reason or "cancelled"
    if refunded:
        severity, summary = "warning", f"Order {ref} was cancelled ({why}) without its refund: {money} refunded now"
        text = (f"The safety sweeper refunded {money} to the customer's {intent.provider} payment (refund {refund_id}). "
                "The cancellation's own refund didn't happen: look at core-api's order_refund_failed log for this order.")
    else:
        severity = "critical" if tries >= HELD_TRIES or gave_up else "warning"
        summary = f"Order {ref} was cancelled ({why}) but {money} is still not refunded"
        text = (f"The refund failed {tries} time(s): {error}. "
                + ("The sweeper has stopped trying: refund it by hand (admin: Operations, the order, Refund)."
                   if gave_up else
                   "The sweeper keeps trying (1, 5, 15 minutes, then hourly for two days). Razorpay turns down a "
                   "refund bigger than the account balance: if that is why, add funds on its dashboard."))
    values = {"name": ALERT_NAME, "status": "firing", "severity": severity, "city": None,
              "summary": summary[:300], "description": text[:1000], "starts_at": now, "ends_at": None, "updated_at": now}
    fp = f"refund-held:{intent.order_id}"
    if (await db.execute(select(OpsAlert.id).where(OpsAlert.fingerprint == fp))).first():
        await db.execute(update(OpsAlert).where(OpsAlert.fingerprint == fp).values(**values))
    else:
        await db.execute(insert(OpsAlert).values(fingerprint=fp, **values))
    if page:  # once while it retries, and when it gives up
        from shared import paging

        await paging.page(summary, text, "critical", {"alert": ALERT_NAME, "order_id": str(intent.order_id)})


async def set_refund_status(db: AsyncSession, provider: str, row: Refund, new: str) -> bool:
    """Record a refund's status from the provider (its webhook, or the sweeper asking). A refund that
    failed (or was cancelled) is taken back off the payment's refunded amount, so the money is still
    owed: the sweeper refunds it again. Returns whether anything changed."""
    if row.status == new or row.status in ("failed", "canceled"):
        return False
    row.status = new
    if new in ("failed", "canceled"):
        intent = await db.get(PaymentIntent, row.payment_intent_id, with_for_update=True)
        if intent is not None:
            intent.refunded_amount = max(0, (intent.refunded_amount or 0) - row.amount)
            intent.status = "succeeded" if intent.refunded_amount == 0 else "partially_refunded"
        await outbox.add(db, "payment.refund_failed", "order", row.order_id, {
            "order_id": str(row.order_id), "refund_id": str(row.id), "amount": row.amount, "currency": row.currency,
            "provider": provider, "provider_refund_id": row.provider_refund_id}, "payment-svc")
        logger.error("refund_failed_at_provider", refund_id=str(row.id), provider_refund_id=row.provider_refund_id)
    return True


async def check_pending_refunds(db: AsyncSession, now: datetime | None = None, limit: int = 20) -> int:
    """Ask the provider for the final status of refunds still "pending" after PENDING_CHECK_AFTER (their
    webhook may never come: Razorpay's refund events were not subscribed on QA). Returns how many changed."""
    now = now or datetime.now(UTC)
    rows = (await db.execute(
        select(Refund, PaymentIntent.provider).join(PaymentIntent, PaymentIntent.id == Refund.payment_intent_id)
        .where(Refund.status.in_(("pending", "requires_action")), Refund.provider_refund_id.is_not(None),
               PaymentIntent.provider.in_(("stripe", "razorpay")),
               Refund.created_at < now - PENDING_CHECK_AFTER, Refund.created_at > now - PENDING_CHECK_WITHIN)
        # random, not oldest first (R72 review): refunds that never settle or can't be looked up mustn't keep
        # the newer ones from ever being checked
        .order_by(func.random()).limit(limit).with_for_update(of=Refund, skip_locked=True)
    )).all()
    changed = 0
    for row, provider in rows:
        try:
            status = await gateway_by_name(provider).refund_status(row.provider_refund_id)
        except Exception as e:  # noqa: BLE001 - asked again next time
            logger.warning("refund_status_unavailable", refund_id=str(row.id), error=str(e)[:200])
            continue
        if status and await set_refund_status(db, provider, row, status):
            changed += 1
            logger.info("refund_status_checked", refund_id=str(row.id), status=status)
    await db.flush()
    return changed
