import asyncio
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.modules.payments.api.dependencies import CurrentUser, get_current_user
from shared import outbox
from shared.db import get_db
from core_api.modules.payments.repository.payment import PaymentRepository, WalletRepository
from core_api.modules.payments.schemas.payment import (
    ItemRefundRequest,
    RazorpayVerifyRequest,
    FakeCompleteRequest,
    PaymentInitiateRequest,
    PaymentInitiateResponse,
    PaymentProviderOut,
    PaymentResponse,
    RefundRequest,
    RefundResponse,
    WalletBalanceResponse,
    WalletTransactionListResponse,
    WalletTransactionResponse,
)
from core_api.modules.identity.api.dependencies import AdminContext, require_permission
from core_api.modules.payments.service import stripe_svc
from core_api.modules.payments.service.gateways import (
    verify_razorpay_checkout,
    fake_webhook_body,
    gateway_by_name,
    get_gateway,
    sign_fake,
)
from shared.config import get_settings
from shared.providers import ProviderConfigError

router = APIRouter(prefix="/payments", tags=["Payments"])
logger = structlog.get_logger(__name__)


async def _saved_method_token(db: AsyncSession, user_id, method_id: str | None, provider: str) -> str | None:  # type: ignore[no-untyped-def]
    """A saved card's id (what the apps send) -> its provider token. A card saved with another
    provider (e.g. a fake demo card where the country now pays through Stripe) can't be charged
    there: 409, so the customer pays with a new card instead of a raw provider error (R10)."""
    import uuid as _uuid

    from core_api.modules.payments.models.payment_method import PaymentMethod

    if not method_id:
        return None
    try:
        key = _uuid.UUID(str(method_id))
    except ValueError:
        return method_id  # already a provider token (a provider's test token, a fake outcome)
    m = await db.get(PaymentMethod, key)
    if m is None or m.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "CARD_NOT_FOUND", "message": "Card not found"})
    if m.provider != provider and provider != "fake":  # the fake (no keys: local, CI) takes any card
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
            "code": "CARD_NOT_USABLE", "message": "This saved card can't be used here. Pay with a new card."})
    return m.provider_token


@router.post("/initiate", response_model=PaymentInitiateResponse, status_code=status.HTTP_201_CREATED)
async def initiate_payment(
    data: PaymentInitiateRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> PaymentInitiateResponse:
    """Pay for an order waiting for payment. The amount and currency are the
    order's (its quoted total), never the client's; the gateway follows the
    order's country (Razorpay in India, Stripe in the US). Calling it again
    returns the same open payment; after a failure it starts a new one."""
    from core_api.modules.orders.service.lookup import order_for_payment

    order = await order_for_payment(db, data.order_id, current_user.id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    from core_api.modules.markets.service.countries import ensure_own_country

    ensure_own_country(order["country"])  # spec 03: another country's order -> 409 wrong_country
    if order["status"] != "pending_payment":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail={"code": "ORDER_NOT_PAYABLE", "message": f"This order is {order['status'].replace('_', ' ')}"})
    # R27: never take money for an order nobody will see: the kitchen's tablet must be connected
    # (checked before an open payment is handed back too, so a checkout can't be finished later).
    from core_api.modules.catalog.service.menu import tablet_offline

    offline = await tablet_offline(db, order["restaurant_id"])
    if offline:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"code": "KITCHEN_OFFLINE", "message": offline})
    amount, currency, country = order["amount_minor"], order["currency"], order["country"]
    if (data.amount is not None and data.amount != amount) or (data.currency is not None and data.currency != currency):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail={"code": "AMOUNT_MISMATCH", "message": "The amount doesn't match the order"})

    # R54: a double click on Pay sends two of these at once; one at a time per order, so the second
    # finds the first's open payment instead of starting a second one (two charges for one order).
    await _one_at_a_time(db, f"pay-initiate:{data.order_id}")
    repo = PaymentRepository(db)
    attempts = await repo.list_by_order_id(data.order_id)
    open_intent = next((i for i in attempts if i.status in ("pending", "processing", "succeeded")), None)
    if open_intent:
        checkout = open_intent.metadata_.get("checkout")
        if open_intent.provider == "stripe" and checkout and open_intent.status != "succeeded":
            checkout = await gateway_by_name("stripe").refresh_checkout(checkout)  # type: ignore[attr-defined]
        return PaymentInitiateResponse(
            payment_intent_id=str(open_intent.id), provider=open_intent.provider,  # type: ignore[arg-type]
            client_secret=open_intent.metadata_.get("client_secret"),
            razorpay_order_id=open_intent.metadata_.get("razorpay_order_id"),
            amount=open_intent.amount, currency=open_intent.currency,  # type: ignore[arg-type]
            checkout=_with_ids(checkout, open_intent.id),
        )
    idempotency_key = f"{data.order_id}:attempt-{len(attempts) + 1}"

    if data.payment_method_type == "wallet":
        wallet_repo = WalletRepository(db)
        await wallet_repo.debit(current_user.id, amount=Decimal(amount) / 100, description=f"Order payment {data.order_id}",
                                reference_id=str(data.order_id), reference_type="order")
        intent = await repo.create_intent(
            order_id=data.order_id, user_id=current_user.id, provider="wallet", provider_payment_id=idempotency_key,
            amount=amount, currency=currency, status="pending", idempotency_key=idempotency_key,
            metadata_={"payment_method": "wallet"},
        )
        await apply_payment_event(db, "wallet", {"event_type": "payment.succeeded", "provider_payment_id": idempotency_key,
                                                 "status": "succeeded", "event_id": f"wallet:{intent.id}"})
        return PaymentInitiateResponse(payment_intent_id=str(intent.id), provider="wallet", amount=amount, currency=currency)

    gateway = get_gateway(country)
    method_token = await _saved_method_token(db, current_user.id, data.payment_method_id, gateway.name)
    customer = await _checkout_customer(db, gateway, current_user.id, country)
    result = await gateway.create(
        amount=amount, currency=currency, order_id=str(data.order_id), idempotency_key=idempotency_key,
        payment_method_id=method_token, customer=customer,
        **({"interactive": True} if data.interactive and gateway.name == "fake" else {}),
    )
    meta = {k: v for k, v in result.items() if k in ("client_secret", "razorpay_order_id", "fake_outcome", "checkout")}
    intent = await repo.create_intent(
        order_id=data.order_id, user_id=current_user.id, provider=gateway.name,
        provider_payment_id=result["provider_payment_id"], amount=amount, currency=currency, status="pending",
        idempotency_key=idempotency_key, metadata_=meta,
    )
    return PaymentInitiateResponse(
        payment_intent_id=str(intent.id), provider=gateway.name,  # type: ignore[arg-type]
        client_secret=meta.get("client_secret"), razorpay_order_id=meta.get("razorpay_order_id"),
        amount=amount, currency=currency, checkout=_with_ids(meta.get("checkout"), intent.id),
    )


@router.get("/provider", response_model=PaymentProviderOut)
async def payment_provider(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    country: str = Query(..., min_length=2, max_length=2, description="The order's country (ISO 3166-1 alpha-2)"),
) -> PaymentProviderOut:
    """Which checkout the apps open for an order in this country (Stripe
    PaymentSheet, Razorpay Checkout, or the local fake one), decided by the
    server's keys; and Stripe's publishable key when it is Stripe."""
    try:
        name = get_gateway(country.upper()).name
    except ProviderConfigError:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail={"code": "PAYMENTS_UNAVAILABLE", "message": "Payments aren't set up for this country"})
    return PaymentProviderOut(
        provider=name,  # type: ignore[arg-type]
        publishable_key=(get_settings().payments.STRIPE_PUBLISHABLE_KEY or None) if name == "stripe" else None)


def _with_ids(checkout: dict | None, intent_id) -> dict | None:  # type: ignore[no-untyped-def]
    if checkout and "complete_path" in checkout:
        checkout = {**checkout, "complete_path": checkout["complete_path"].format(payment_intent_id=intent_id)}
    return checkout


async def _checkout_customer(db: AsyncSession, gateway, user_id: uuid.UUID, country: str) -> dict:  # type: ignore[no-untyped-def]
    """Who is paying (prefill) and how they may pay in this country (markets)."""
    from core_api.modules.identity.service.profile import user_profile
    from core_api.modules.markets.service.markets import MarketService
    from core_api.modules.payments.models.payment import PaymentCustomer

    profile = await user_profile(db, user_id) or {"user_id": str(user_id)}
    c = await MarketService(db).repo.country(country)
    methods = list((c.settings or {}).get("payment_methods", [])) if c else []
    row = await db.get(PaymentCustomer, (user_id, gateway.name))
    customer_id = await gateway.ensure_customer(profile, row.customer_id if row else None)
    if customer_id and row is None:
        db.add(PaymentCustomer(user_id=user_id, provider=gateway.name, customer_id=customer_id))
        await db.flush()
    return {**profile, "provider_customer_id": customer_id, "methods": methods}


async def _handle_webhook(gateway_name: str, request: Request, db: AsyncSession) -> dict:
    """Verify, then apply a payment webhook. Idempotent: a repeated or late
    event for a payment that already has that outcome changes nothing and
    publishes nothing."""
    gateway = gateway_by_name(gateway_name)
    payload = await request.body()
    try:
        event = await gateway.parse_webhook(payload, request.headers.get(gateway.signature_header, ""))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    if event.get("kind") == "refund":
        return await apply_refund_event(db, gateway_name, event)
    if event.get("kind") == "dispute":  # R39: chargebacks
        if event.get("event_id") and not await _first_delivery(db, gateway_name, event["event_id"]):
            return {"received": True, "duplicate": True}
        from core_api.modules.payments.service.disputes import apply_dispute_event

        return await apply_dispute_event(db, gateway_name, event)
    return await apply_payment_event(db, gateway_name, event)


async def apply_refund_event(db: AsyncSession, gateway_name: str, event: dict) -> dict:
    """A refund's outcome from the provider. Our refund rows are written when we
    ask for the refund; this records the final status. A refund that failed
    (or was cancelled) is taken back off the payment's refunded amount, so it
    can be issued again. Idempotent per event and per status."""
    from sqlalchemy import select

    from core_api.modules.payments.models.payment import PaymentIntent, Refund

    if event.get("event_id") and not await _first_delivery(db, gateway_name, event["event_id"]):
        return {"received": True, "duplicate": True}
    changed = 0
    for r in event.get("refunds", []):
        if not r.get("refund_id"):
            continue
        row = (await db.execute(select(Refund).where(Refund.provider_refund_id == r["refund_id"]).with_for_update())).scalars().first()
        if row is None or row.status == r["status"] or row.status in ("failed", "canceled"):
            continue
        row.status = r["status"]
        changed += 1
        if r["status"] in ("failed", "canceled"):
            intent = await db.get(PaymentIntent, row.payment_intent_id, with_for_update=True)
            if intent is not None:
                intent.refunded_amount = max(0, (intent.refunded_amount or 0) - row.amount)
                intent.status = "succeeded" if intent.refunded_amount == 0 else "partially_refunded"
            await outbox.add(db, "payment.refund_failed", "order", row.order_id, {
                "order_id": str(row.order_id), "refund_id": str(row.id), "amount": row.amount, "currency": row.currency,
                "provider": gateway_name, "provider_refund_id": r["refund_id"]}, "payment-svc")
            logger.error("refund_failed_at_provider", refund_id=str(row.id), provider_refund_id=r["refund_id"])
    await db.flush()
    return {"received": True, "updated": changed}


async def _one_at_a_time(db: AsyncSession, key: str) -> None:
    """R54: a lock held until this transaction ends, per key (Postgres; the unit tests' SQLite runs one at a time anyway)."""
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text

        await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": key})


async def apply_payment_event(db: AsyncSession, gateway_name: str, event: dict) -> dict:
    if event["status"] not in ("succeeded", "failed"):
        return {"received": True}
    if event.get("event_id") and not await _first_delivery(db, gateway_name, event["event_id"]):
        logger.info("webhook_event_already_processed", provider=gateway_name, event_id=event["event_id"])
        return {"received": True, "duplicate": True}
    repo = PaymentRepository(db)
    intent = await repo.get_by_provider_id(event["provider_payment_id"], for_update=True)
    if not intent:
        logger.warning("webhook_intent_not_found", provider=gateway_name, provider_id=event["provider_payment_id"])
        return {"received": True}
    if intent.provider != gateway_name:
        # R21 security review (S2): a provider only ever settles its own payments. One
        # provider's event naming another's payment id is refused (it would place the order unpaid).
        logger.warning("webhook_provider_mismatch", provider=gateway_name, intent_provider=intent.provider,
                       intent_id=str(intent.id))
        return {"received": True, "ignored": "provider_mismatch"}

    new_status = event["status"]
    if intent.status == new_status or intent.status in ("refunded", "partially_refunded"):
        logger.info("webhook_duplicate_ignored", provider=gateway_name, intent_id=str(intent.id), status=intent.status)
        return {"received": True, "duplicate": True}
    if intent.status == "succeeded" and new_status == "failed":
        # A late failure never undoes a captured payment.
        logger.warning("webhook_late_failure_ignored", provider=gateway_name, intent_id=str(intent.id))
        return {"received": True, "duplicate": True}
    if gateway_name == "fake" and intent.status != "pending":
        # R54 (the r53 review: a declined test payment ended up paid): a fake payment settles once.
        # Unlike a real gateway, the fake has no second try on the same payment (a retry is a new
        # attempt), so a "succeeded" after "failed" is only the gateway's own auto-complete
        # arriving after the customer's Decline: it never turns a declined payment into a paid one.
        logger.warning("fake_payment_already_settled", intent_id=str(intent.id), status=intent.status, outcome=new_status,
                       auto=bool(event.get("auto")))
        return {"received": True, "ignored": "already_settled"}
    if new_status == "succeeded":
        # R54: one order, one payment. Another attempt of this order already succeeded (a double
        # click that got past the lock on an old client, a Stripe retry that landed after a new
        # attempt): this second charge goes straight back, and the order stays as the first placed it.
        # two attempts' webhooks at once: one at a time per order, so the second sees the first
        await _one_at_a_time(db, f"pay-settle:{intent.order_id}")
        other = await repo.other_succeeded(intent.order_id, intent.id)
        if other is not None:
            from core_api.modules.payments.service.order_payments import refund_intent

            if event.get("razorpay_payment_id"):  # Razorpay refunds the payment (pay_...), not its order
                intent.metadata_ = {**intent.metadata_, "razorpay_payment_id": event["razorpay_payment_id"]}

            await refund_intent(db, intent, "duplicate_payment")
            await outbox.add(db, "payment.duplicate_refunded", "order", intent.order_id, {
                "payment_intent_id": str(intent.id), "kept_payment_intent_id": str(other.id), "order_id": str(intent.order_id),
                "amount": intent.amount, "currency": intent.currency, "provider": gateway_name}, "payment-svc")
            logger.warning("duplicate_payment_refunded", intent_id=str(intent.id), kept=str(other.id), order_id=str(intent.order_id))
            return {"received": True, "refunded": "duplicate_payment"}

    await repo.update_status(intent.id, new_status)
    if event.get("razorpay_payment_id"):
        intent.metadata_ = {**intent.metadata_, "razorpay_payment_id": event["razorpay_payment_id"]}

    base = {
        "payment_intent_id": str(intent.id),
        "order_id": str(intent.order_id),
        "user_id": str(intent.user_id),
        "amount": intent.amount,
        "currency": intent.currency,
        "provider": gateway_name,
    }
    if new_status == "succeeded":
        await outbox.add(db, "payment.succeeded", "order", intent.order_id, base, "payment-svc")
        from core_api.modules.orders.service.order import OrderService

        await OrderService(db).on_payment_succeeded(intent.order_id)  # same transaction: paid <=> placed
        await _record_tax_transaction(db, intent)
        fee = None
        if gateway_name == "stripe":  # R15: the real fee for the finance reports (else they estimate it)
            try:
                fee = await asyncio.to_thread(stripe_svc.actual_fee, intent.provider_payment_id)
            except Exception as e:  # noqa: BLE001 (best effort: never fails the webhook)
                logger.info("stripe_fee_unavailable", intent_id=intent.provider_payment_id, error=str(e)[:200])
        elif gateway_name == "razorpay":  # R30: Razorpay sends the fee with the payment (card, UPI, wallet, net banking)
            fee = event.get("provider_fee")
        if fee is not None:
            intent.metadata_ = {**intent.metadata_, "provider_fee": fee,
                                **({"provider_method": event["method"]} if event.get("method") else {})}
            if get_settings().is_production:  # R29: local and QA keep the configured estimate
                await OrderService(db).apply_actual_card_fee(intent.order_id, fee)
        if event.get("method") and not get_settings().is_production:
            # R31: local and QA: the estimate follows the method the gateway reports (a gateway wallet...)
            await OrderService(db).apply_reported_method(intent.order_id, event["method"])
    else:
        intent.metadata_ = {**intent.metadata_, "failure_reason": event.get("failure_reason") or event["event_type"]}
        await outbox.add(db, "payment.failed", "order", intent.order_id,
                         {**base, "failure_reason": event.get("failure_reason") or event["event_type"]}, "payment-svc")
        from core_api.modules.orders.service.order import OrderService

        await OrderService(db).on_payment_failed(intent.order_id)
    return {"received": True}


async def _record_tax_transaction(db: AsyncSession, intent) -> None:  # type: ignore[no-untyped-def]
    """US: turn the order's Stripe Tax calculation into a tax transaction (what
    Stripe reports and files). Best effort: a failure is logged for finance."""
    from core_api.modules.payments.service.tax import record_tax_transaction
    from core_api.modules.pricing.service.quotes import QuoteService

    snap = await QuoteService(db).snapshot(intent.order_id)
    calc = (snap.context or {}).get("tax_calculation") if snap else None
    if not calc:
        return
    tx = await record_tax_transaction(calc["provider"], calc["calculation_id"], str(intent.order_id))
    if tx:
        intent.metadata_ = {**intent.metadata_, "tax_transaction": tx}


async def _first_delivery(db: AsyncSession, provider: str, event_id: str) -> bool:
    """Record the event id; False if we have seen it (a redelivery)."""
    from sqlalchemy import text

    row = (await db.execute(text(
        "INSERT INTO processed_webhook_events (provider, event_id) VALUES (:p, :e) "
        "ON CONFLICT DO NOTHING RETURNING event_id"), {"p": provider, "e": event_id})).first()
    return row is not None


@router.post("/stripe/webhook")
async def stripe_webhook(request: Request, db: Annotated[AsyncSession, Depends(get_db, scope="function")]) -> dict:
    """Stripe webhook. Verifies the signature, then applies the event."""
    return await _handle_webhook("stripe", request, db)


@router.post("/razorpay/webhook")
async def razorpay_webhook(request: Request, db: Annotated[AsyncSession, Depends(get_db, scope="function")]) -> dict:
    return await _handle_webhook("razorpay", request, db)


@router.post("/fake/webhook", include_in_schema=False)
async def fake_webhook(request: Request, db: Annotated[AsyncSession, Depends(get_db, scope="function")]) -> dict:
    """Webhooks from the local fake gateway (refused in production)."""
    if get_settings().is_production:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    return await _handle_webhook("fake", request, db)


@router.post("/fake/{payment_intent_id}/complete")
async def complete_fake_payment(
    payment_intent_id: uuid.UUID,
    data: FakeCompleteRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> dict:
    """Local only: finish a fake payment as if the customer paid (or the card
    was declined). Sends the same signed webhook a real gateway would."""
    if get_settings().is_production:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    # R54: locked, so two clicks at once can't both complete it (the second waits, then sees it settled)
    intent = await PaymentRepository(db).get_by_id(payment_intent_id, for_update=True)
    if not intent or intent.provider != "fake" or str(intent.user_id) != current_user.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fake payment not found")
    if intent.status != "pending":
        # R54: settled already (a second click, or the window answered twice): say so; the client reads the status.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
            "code": "PAYMENT_SETTLED", "message": "This payment has already been completed", "status": intent.status})
    outcome = data.outcome or intent.metadata_.get("fake_outcome", "succeeded")
    body = fake_webhook_body(intent.provider_payment_id, outcome)
    gateway = gateway_by_name("fake")
    event = await gateway.parse_webhook(body, sign_fake(body))
    result = await apply_payment_event(db, "fake", event)
    return {**result, "outcome": outcome}


@router.get("/{order_id}", response_model=PaymentResponse)
async def get_payment(
    order_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> PaymentResponse:
    """The order's payment: for the customer who paid, or an admin who can view the order."""
    if not await _may_view_order(db, current_user, order_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    intent = await PaymentRepository(db).get_by_order_id(order_id)
    if not intent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    return PaymentResponse.model_validate(intent)


async def _may_view_order(db: AsyncSession, user: CurrentUser, order_id: uuid.UUID) -> bool:
    """The order's customer, or an admin with orders.view for its city."""
    from core_api.modules.orders.service.lookup import order_customer, order_market
    from shared import authz

    owner = await order_customer(db, order_id)
    if owner is None:
        return False
    if owner == user.id:
        return True
    city = await order_market(db, order_id)
    return bool(city) and authz.can([authz.Assignment.parse(a) for a in user.admin], "orders.view", city)


@router.post("/razorpay/verify")
async def razorpay_verify(
    data: RazorpayVerifyRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> dict:
    """The app calls this with what Razorpay Checkout returned. A valid signature
    captures the payment now; the webhook that follows is a duplicate."""
    # Whose payment first: someone else's gets the same answer as one that doesn't exist.
    intent = await PaymentRepository(db).get_by_provider_id(data.razorpay_order_id)
    if intent is None or intent.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    if not verify_razorpay_checkout(data.razorpay_order_id, data.razorpay_payment_id, data.razorpay_signature):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid Razorpay signature")
    return await apply_payment_event(db, "razorpay", {
        "event_type": "payment.captured", "provider_payment_id": data.razorpay_order_id, "status": "succeeded",
        "razorpay_payment_id": data.razorpay_payment_id, "event_id": f"{data.razorpay_payment_id}:captured"})


@router.get("/orders/{order_id}/status")
async def payment_status(
    order_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> dict:
    """For the "payment didn't go through" screen: what happened, whether the
    customer can try again, and until when the order's price is held."""
    from core_api.modules.orders.service.lookup import order_for_payment

    order = await order_for_payment(db, order_id, current_user.id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    attempts = await PaymentRepository(db).list_by_order_id(order_id)
    # R54: the attempt that paid, when one did (a second payment refunded as a duplicate comes after it)
    paid = next((a for a in attempts if a.status in ("succeeded", "partially_refunded")), None)
    last = paid or (attempts[-1] if attempts else None)
    return {
        "order_id": str(order_id), "order_status": order["status"],
        "amount": order["amount_minor"], "currency": order["currency"],
        "payment_status": last.status if last else "not_started",
        "failure_reason": last.metadata_.get("failure_reason") if last else None,
        "attempts": len(attempts),
        "can_retry": order["status"] == "pending_payment" and (last is None or last.status == "failed"),
        "price_held_until": order["payment_due_at"],
    }


@router.post("/orders/{order_id}/refunds", status_code=status.HTTP_201_CREATED)
async def refund_by_item(
    order_id: uuid.UUID,
    data: ItemRefundRequest,
    admin: Annotated[AdminContext, Depends(require_permission("refunds.issue"))],
    db: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> dict:
    """Refund items (each with its share of discounts and its tax), and/or the
    delivery fee. Support agents are limited per order (business rule)."""
    from core_api.modules.orders.service.lookup import order_market
    from core_api.modules.payments.service import refunds

    city = await order_market(db, order_id)
    if city is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    admin.require("refunds.issue", city or "*")
    try:
        r = await refunds.refund_items(
            db, order_id=order_id, requests=[refunds.ItemRequest(str(i.menu_item_id), i.quantity) for i in data.items],
            include_delivery=data.include_delivery_fee, reason=data.reason, note=data.note,
            actor_id=admin.user.id, assignments=admin.assignments)
    except refunds.RefundError as e:
        code = status.HTTP_403_FORBIDDEN if "refund limit" in str(e) else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=code, detail={"code": "REFUND_REFUSED", "message": str(e)})
    return _refund_out(r)


@router.get("/orders/{order_id}/refunds")
async def list_order_refunds(
    order_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> list[dict]:
    """The order's refunds: for its customer, or an admin who can view it."""
    from core_api.modules.payments.service.refunds import list_refunds

    if not await _may_view_order(db, current_user, order_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return [_refund_out(r) for r in await list_refunds(db, order_id)]


def _refund_out(r) -> dict:  # type: ignore[no-untyped-def]
    return {"id": str(r.id), "order_id": str(r.order_id), "amount": r.amount, "currency": r.currency, "kind": r.kind,
            "reason": r.reason, "fault": r.fault, "note": r.note, "lines": r.lines, "status": r.status,
            "provider_refund_id": r.provider_refund_id, "created_at": r.created_at.isoformat() if r.created_at else None}


# ── Wallet routes ─────────────────────────────────────────────────────────────
wallet_router = APIRouter(prefix="/wallet", tags=["Wallet"])


# R21 security review (S3): there is no wallet top-up. The old POST /wallet/topup credited
# any amount without taking a payment, and the balance then paid for real orders
# (payment_method_type "wallet"). A wallet is credited only by refunds of wallet payments.


@wallet_router.get("/balance", response_model=WalletBalanceResponse)
async def get_wallet_balance(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> WalletBalanceResponse:
    wallet_repo = WalletRepository(db)
    from core_api.modules.markets.service import countries

    country = await countries.lookup(db, current_user.country)
    wallet = await wallet_repo.get_or_create(current_user.id, currency=country.currency if country else "USD")
    return WalletBalanceResponse.model_validate(wallet)


@wallet_router.get("/transactions", response_model=WalletTransactionListResponse)
async def get_wallet_transactions(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db, scope="function")],
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
) -> WalletTransactionListResponse:
    wallet_repo = WalletRepository(db)
    txns, total = await wallet_repo.list_transactions(current_user.id, page=page, limit=limit)
    return WalletTransactionListResponse(
        items=[WalletTransactionResponse.model_validate(t) for t in txns],
        total=total,
        page=page,
        limit=limit,
    )
