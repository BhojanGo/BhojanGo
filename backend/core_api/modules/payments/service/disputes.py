"""R39: chargebacks (Stripe ``charge.dispute.created`` / ``.updated`` / ``.closed``).

* Opened: the dispute is recorded against its order (admin Finance > Chargebacks; the order shows it) and
  ops are alerted (Operations page + the paging webhook).
* Evidence: finance uploads files and a note in admin, then submits them to the provider.
* Closed, won (or an inquiry closed with no chargeback): any hold comes back on the next payout run.
* Closed, lost: the loss is split per the restaurant agreement; the restaurant's part comes off the next
  payout (net of what was held); BhojanGo's part is recorded as ``platform_loss``. The provider's dispute
  fee is BhojanGo's.

R51 (the decided rule, replacing R40's):
* The restaurant bears a lost chargeback ONLY when the order was delivered AND the reason is the food's
  quality (``product_unacceptable``): the food amount (at most the disputed amount). "Not received", fraud
  and every other reason, and any order that wasn't delivered (never accepted, cancelled, still open):
  BhojanGo bears it all; the restaurant bears 0, whatever the reason.
* While a dispute is open its share (its payout less the card fee, at most the disputed amount) is held
  from its next payout run only when it could bear the loss (delivered + food quality).
* Evidence added on its own when the dispute arrives (``auto`` entries): for "not received" on a delivered
  order, the delivery proof (when and how it was handed over: the customer's PIN, a photo at the door or the
  pickup code; the photo; the delivery partner's GPS at drop-off). If a refund had already gone out before
  the dispute, the refund is the evidence and it is submitted to the provider at once.
* No refund is sent on a charge with an open or lost dispute (``refund_block``): the bank's decision stands
  and the customer can't be paid twice. A cancelled order whose dispute is then won is refunded.
Amounts are minor units. Each event is applied once (processed_webhook_events), in any order.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

import structlog
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.modules.payments.models.payment import PaymentDispute, PaymentIntent
from shared import outbox

logger = structlog.get_logger(__name__)

RESTAURANT_REASONS: tuple[str, ...] = ("product_unacceptable",)  # R51: food quality only
CLOSED = {"won", "lost", "warning_closed", "charge_refunded"}
ALERT = "ChargebackOpened"
IN_DISPUTE = "This payment is in a dispute with the bank"  # R51: why a refund isn't sent


def fingerprint(d: PaymentDispute) -> str:
    return f"dispute:{d.provider_dispute_id}"[:64]


def _minor(v: Decimal | None) -> int:
    return int((Decimal(v or 0) * 100).to_integral_value())


def outcome_of(status: str) -> str | None:
    """won | lost for a closed dispute; None while open. An inquiry closed without a chargeback, or a
    charge refunded before it became one, costs nothing: shown as won."""
    if status == "lost":
        return "lost"
    if status in CLOSED:
        return "won"
    return None


def restaurant_bears(reason: str, delivered: bool) -> bool:
    """R51: the restaurant can bear a chargeback only for food it delivered and only for the food's quality."""
    return delivered and reason in RESTAURANT_REASONS


def hold_for(reason: str, share: int, amount: int, delivered: bool) -> int:
    """What is held from the restaurant's next payout while a dispute is open: its share of the order (at
    most the disputed amount) when it could bear the loss (R51: delivered + food quality); otherwise nothing."""
    return max(0, min(share, amount)) if restaurant_bears(reason, delivered) else 0


def split_loss(reason: str, amount: int, food: int, delivered: bool) -> tuple[str, int, int]:
    """(who bears it, the restaurant's part, BhojanGo's part) of a lost dispute."""
    if restaurant_bears(reason, delivered):
        theirs = max(0, min(food, amount))
        return "restaurant", theirs, amount - theirs
    return "platform", 0, amount


def _delivered(order) -> bool:  # type: ignore[no-untyped-def]
    return order is not None and order.status == "delivered"


def _share(order) -> int:  # type: ignore[no-untyped-def]
    return max(0, _minor(order.restaurant_payout) - _minor(order.card_fee)) if order is not None else 0


async def refund_block(db: AsyncSession, order_id: uuid.UUID) -> PaymentDispute | None:
    """R51: the dispute that stops a refund on this order's charge: one still open, or lost (the bank already
    gave the customer the money back). None when a refund may go out."""
    return (await db.execute(select(PaymentDispute).where(
        PaymentDispute.order_id == order_id,
        or_(PaymentDispute.outcome.is_(None), PaymentDispute.outcome == "lost")).limit(1))).scalars().first()


async def no_refund_in_dispute(db: AsyncSession, order_id: uuid.UUID) -> None:
    """Raise RefundError(IN_DISPUTE) if this order's charge is in an open or lost dispute."""
    from core_api.modules.payments.service.refunds import RefundError

    if await refund_block(db, order_id) is not None:
        logger.warning("refund_blocked_in_dispute", order_id=str(order_id))
        raise RefundError(IN_DISPUTE)


async def disputed_orders(db: AsyncSession, order_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """The orders among these whose charge is in an open or lost dispute."""
    if not order_ids:
        return set()
    return {r for (r,) in (await db.execute(select(PaymentDispute.order_id).where(
        PaymentDispute.order_id.in_(order_ids),
        or_(PaymentDispute.outcome.is_(None), PaymentDispute.outcome == "lost")))).all()}


def _when(v) -> datetime | None:  # type: ignore[no-untyped-def]
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v
    try:
        return datetime.fromtimestamp(int(v), UTC)
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(str(v))
        except ValueError:
            return None


async def apply_dispute_event(db: AsyncSession, provider: str, event: dict) -> dict:
    """Record or update a dispute from the provider's event (``event["dispute"]``)."""
    from core_api.modules.orders.models.order import Order
    from core_api.modules.support.service.alerts import raise_alert, resolve_alert
    from shared.money import format_money

    d = event.get("dispute") or {}
    if not d.get("id"):
        return {"received": True, "ignored": "no dispute"}
    row = (await db.execute(select(PaymentDispute).where(PaymentDispute.provider_dispute_id == d["id"])
                            .with_for_update())).scalars().first()
    status = str(d.get("status") or "needs_response")[:30]
    now = datetime.now(UTC)
    if row is None:
        intent = None
        if d.get("payment_intent"):
            intent = (await db.execute(select(PaymentIntent).where(
                PaymentIntent.provider_payment_id == d["payment_intent"]))).scalars().first()
        order = await db.get(Order, intent.order_id) if intent else None
        amount = int(d.get("amount") or 0)
        city = order.market_city if order else None
        reason = str(d.get("reason") or "general")[:40]
        held = hold_for(reason, _share(order), amount, _delivered(order))
        row = PaymentDispute(
            id=uuid.uuid4(), provider=provider, provider_dispute_id=d["id"], provider_payment_id=d.get("payment_intent"),
            order_id=order.id if order else None, restaurant_id=order.restaurant_id if order else None,
            country=(city or "")[:2] or None, market_city=city,
            currency=str(d.get("currency") or (order.currency if order else "USD")).upper(), amount=amount,
            reason=reason, status=status, held=held, evidence=[],
            restaurant_loss=0, platform_loss=0,
            evidence_due_by=_when(d.get("due_by")), opened_at=_when(d.get("created")) or now)
        db.add(row)
        await db.flush()
        await auto_evidence(db, row, order)
        money = lambda minor: format_money(Decimal(minor) / 100, row.currency)  # noqa: E731
        code = str(row.order_id)[:8].upper() if row.order_id else "unknown"
        due = f" before {row.evidence_due_by:%d %b %Y}" if row.evidence_due_by else ""
        await raise_alert(
            db, fingerprint(row), ALERT,
            f"Chargeback opened: {money(amount)}{' in ' + city if city else ''} ({row.reason.replace('_', ' ')})",
            (f"Order {code}: the restaurant's share ({money(row.held)}) is held from its next payout. " if row.held
             else "BhojanGo bears this one (nothing is held from the restaurant). ")
            + f"Add evidence in admin Finance > Chargebacks{due}.",
            severity="warning", city=city, page=True, now=now)
        await outbox.add(db, "payment.dispute_opened", "order", row.order_id or row.id, {
            "dispute_id": str(row.id), "order_id": str(row.order_id) if row.order_id else None, "amount": amount,
            "currency": row.currency, "reason": row.reason, "held": row.held}, "payment-svc")
        logger.warning("dispute_opened", dispute=d["id"], order_id=str(row.order_id), amount=amount, reason=row.reason)
    else:
        row.status = status
        if d.get("reason") and str(d["reason"])[:40] != row.reason:
            row.reason = str(d["reason"])[:40]
            o = await db.get(Order, row.order_id) if row.order_id is not None else None
            if row.hold_statement_id is None and o is not None:  # the hold follows the reason
                row.held = hold_for(row.reason, _share(o), row.amount, _delivered(o))
            if row.outcome is None:
                await auto_evidence(db, row, o)
        if d.get("amount"):
            row.amount = int(d["amount"])
        if d.get("due_by"):
            row.evidence_due_by = _when(d["due_by"])
    outcome = outcome_of(status)
    if outcome and row.outcome is None:
        await _close(db, row, outcome, now)
        await resolve_alert(db, fingerprint(row), now)
    await db.flush()
    return {"received": True, "dispute": str(row.id), "status": row.status, "outcome": row.outcome}


async def _close(db: AsyncSession, row: PaymentDispute, outcome: str, now: datetime) -> None:
    from core_api.modules.orders.models.order import Order

    row.outcome, row.closed_at = outcome, now
    order = await db.get(Order, row.order_id) if row.order_id else None
    if outcome == "lost":
        food = _minor(order.subtotal) if order else 0
        row.loss_bearer, row.restaurant_loss, row.platform_loss = split_loss(row.reason, row.amount, food, _delivered(order))
    elif order is not None and order.status == "cancelled":
        await db.flush()
        await _refund_after_win(db, row, order)
    await outbox.add(db, "payment.dispute_closed", "order", row.order_id or row.id, {
        "dispute_id": str(row.id), "order_id": str(row.order_id) if row.order_id else None, "outcome": outcome,
        "restaurant_loss": row.restaurant_loss, "platform_loss": row.platform_loss, "currency": row.currency}, "payment-svc")
    logger.info("dispute_closed", dispute=row.provider_dispute_id, outcome=outcome, bearer=row.loss_bearer,
                restaurant_loss=row.restaurant_loss, platform_loss=row.platform_loss)


async def _refund_after_win(db: AsyncSession, row: PaymentDispute, order) -> None:  # type: ignore[no-untyped-def]
    """R51: a cancelled order's refund waited for the bank. Won: the money stayed with us, so the customer gets
    it back now (once: refund_in_full is idempotent)."""
    from core_api.modules.payments.service.order_payments import refund_in_full

    if await refund_block(db, order.id) is not None:
        return  # another dispute on the same charge is still open or lost
    try:
        async with db.begin_nested():
            done = await refund_in_full(db, order.id, "cancelled_dispute_won")
    except Exception as e:  # noqa: BLE001 - recorded; finance can refund it from the order
        logger.error("refund_after_dispute_won_failed", order_id=str(order.id), error=str(e)[:200])
        await outbox.add(db, "payment.refund_failed", "order", order.id, {
            "order_id": str(order.id), "reason": "cancelled_dispute_won", "error": str(e)[:300]}, "payment-svc")
        return
    if done:
        logger.info("refunded_after_dispute_won", order_id=str(order.id), amount=done["amount"], dispute=row.provider_dispute_id)


# ── evidence added on its own (R51) ──────────────────────────────────────────

FIX_FRESH_SECONDS = 15 * 60  # a delivery partner's last GPS fix counts as "at drop-off" if this recent


def _has_auto(row: PaymentDispute, kind: str) -> bool:
    return any(e.get("auto") == kind for e in row.evidence or [])


def _metres(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    import math

    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return int(round(6371000 * 2 * math.asin(math.sqrt(a))))


def _utc(iso: str | None) -> str:
    when = _when(iso) if iso else None
    return f"{when.astimezone(UTC):%d %b %Y %H:%M} UTC" if when else "an unknown time"


def delivery_evidence(order) -> list[dict]:  # type: ignore[no-untyped-def]
    """The delivery proof of a delivered order, as evidence entries: a note (when and how it was handed over, the
    delivery partner's GPS at drop-off and how far that was from the address) and the door photo if one was taken."""
    proof = order.delivery_proof or {}
    method = proof.get("method")
    at = proof.get("at") or (order.actual_delivery_time.isoformat() if order.actual_delivery_time else None)
    code = str(order.id)[:8].upper()
    how = {"pin": "The delivery partner handed the order over only after the customer gave them the 4-digit delivery PIN, "
                  "which is shown to the customer alone, in their app.",
           "photo": "The delivery partner took a photo of the order at the customer's door (attached).",
           "pickup_code": "The customer collected the order at the restaurant's counter by showing their pickup code.",
           }.get(method or "", "It was marked delivered.")
    lines = [f"Order {code} was delivered on {_utc(at)}. {how}"]
    gps = proof.get("gps") or {}
    if isinstance(gps.get("lat"), (int, float)) and isinstance(gps.get("lng"), (int, float)):
        far = ""
        if order.delivery_lat is not None and order.delivery_lng is not None:
            far = f", {_metres(gps['lat'], gps['lng'], order.delivery_lat, order.delivery_lng)} m from the delivery address"
        lines.append(f"The delivery partner's GPS at drop-off: {gps['lat']:.5f}, {gps['lng']:.5f} at {_utc(gps.get('at'))}{far}.")
    out = [{"auto": "delivery", "note": " ".join(lines)}]
    key = proof.get("photo_key")
    if method == "photo" and key:
        ext = key.rsplit(".", 1)[-1].lower()
        ctype = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(ext, "image/jpeg")
        out.append({"auto": "delivery", "note": "", "key": key, "name": f"delivery-photo.{ext}", "content_type": ctype})
    return out


async def refund_evidence(db: AsyncSession, row: PaymentDispute) -> dict | None:
    """Refunds that went out on this order before the dispute arrived, as one evidence note."""
    from core_api.modules.payments.models.payment import Refund
    from shared.money import format_money

    if row.order_id is None:
        return None
    refunds = [r for r in (await db.execute(select(Refund).where(Refund.order_id == row.order_id)
                                            .order_by(Refund.created_at))).scalars()
               if r.status not in ("failed", "rejected", "pending")]
    if not refunds:
        return None
    total = sum(r.amount for r in refunds)
    each = "; ".join(f"{format_money(Decimal(r.amount) / 100, r.currency)} on "
                     f"{_utc(r.created_at.isoformat() if r.created_at else None)} (refund {r.provider_refund_id or r.id})"
                     for r in refunds)
    return {"auto": "refund", "note": f"The customer was already refunded before this dispute was opened: {each}. "
                                     f"Refunded in all: {format_money(Decimal(total) / 100, row.currency)} of the "
                                     f"{format_money(Decimal(row.amount) / 100, row.currency)} disputed."}


async def auto_evidence(db: AsyncSession, row: PaymentDispute, order) -> None:  # type: ignore[no-untyped-def]
    """R51: attach what we already know. "Not received" on a delivered order: the delivery proof. A refund that
    went out before the dispute: the refund, and the evidence is submitted to the provider at once. Each kind once."""
    if row.evidence_submitted_at is not None or row.outcome is not None:
        return
    new: list[dict] = []
    if _delivered(order) and row.reason == "product_not_received" and not _has_auto(row, "delivery"):
        new += delivery_evidence(order)
    refund = None if _has_auto(row, "refund") else await refund_evidence(db, row)
    if refund:
        new.append(refund)
    if not new:
        return
    now = datetime.now(UTC).isoformat()
    n = len(row.evidence or [])
    row.evidence = [*(row.evidence or []),
                    *({**e, "n": n + i + 1, "uploaded_at": now, "by": "system"} for i, e in enumerate(new))]
    await db.flush()
    logger.info("dispute_evidence_added", dispute=row.provider_dispute_id, kinds=sorted({e["auto"] for e in new}))
    if refund:
        try:
            await send_evidence(row)
        except Exception as e:  # noqa: BLE001 - kept unsent; finance can send it from admin
            logger.error("dispute_refund_evidence_not_sent", dispute=row.provider_dispute_id, error=str(e)[:200])
            return
        row.evidence_submitted_at = datetime.now(UTC)
        if row.status in ("needs_response", "warning_needs_response"):
            row.status = "under_review"
        await db.flush()


async def send_evidence(row: PaymentDispute) -> None:
    """Send the dispute's evidence (notes and files) to its provider and submit it. The local fake provider has
    nothing to send to."""
    from core_api.modules.payments.service import stripe_svc
    from shared.providers.storage import get_storage

    if row.provider != "stripe":
        return
    text = "\n\n".join(e["note"] for e in row.evidence or [] if e.get("note"))
    files = []
    for e in row.evidence or []:
        if e.get("key") and (got := await get_storage().get(e["key"])):
            files.append((e.get("name") or "evidence", got[0], got[1]))
    await stripe_svc.submit_dispute_evidence(row.provider_dispute_id, text, files)


# ── the payout run ───────────────────────────────────────────────────────────

@dataclass
class Adjustment:
    dispute: PaymentDispute
    amount: int  # minor units added to the restaurant's statement (< 0 held or charged, > 0 released)
    kind: str  # dispute_hold | dispute_released | dispute_loss | dispute_settled


def adjustment(d: PaymentDispute) -> Adjustment | None:
    """What the next payout run does with this dispute, if anything."""
    if d.outcome is None:
        return Adjustment(d, -d.held, "dispute_hold") if d.hold_statement_id is None and d.held > 0 else None
    if d.settle_statement_id is not None:
        return None
    held = d.held if d.hold_statement_id is not None else 0
    delta = held - d.restaurant_loss
    if delta == 0 and held == 0:
        return None  # never held, nothing to charge
    kind = "dispute_released" if delta > 0 else ("dispute_loss" if delta < 0 else "dispute_settled")
    return Adjustment(d, delta, kind)


async def payout_adjustments(db: AsyncSession, country: str, lock: bool = False) -> dict[str, list[Adjustment]]:
    """Per restaurant: the holds, releases and losses the next payout run applies."""
    q = select(PaymentDispute).where(
        PaymentDispute.country == country, PaymentDispute.restaurant_id.is_not(None),
        or_(PaymentDispute.hold_statement_id.is_(None), PaymentDispute.settle_statement_id.is_(None)))
    if lock:
        q = q.with_for_update()
    found: dict[str, list[Adjustment]] = defaultdict(list)
    for d in (await db.execute(q)).scalars():
        a = adjustment(d)
        if a is not None:
            found[str(d.restaurant_id)].append(a)
    return dict(found)


def mark_applied(adjustments: list[Adjustment], statement_id: uuid.UUID) -> None:
    for a in adjustments:
        if a.kind == "dispute_hold":
            a.dispute.hold_statement_id = statement_id
        else:
            a.dispute.settle_statement_id = statement_id
            if a.dispute.hold_statement_id is None:
                a.dispute.hold_statement_id = statement_id


def summary_lines(adjustments: list[Adjustment]) -> list[dict]:
    return [{"dispute_id": str(a.dispute.id), "order_id": str(a.dispute.order_id) if a.dispute.order_id else None,
             "kind": a.kind, "amount": a.amount, "reason": a.dispute.reason} for a in adjustments]


def dispute_out(d: PaymentDispute, restaurant: str | None = None) -> dict:
    a = adjustment(d)
    return {"id": str(d.id), "provider": d.provider, "provider_dispute_id": d.provider_dispute_id,
            "order_id": str(d.order_id) if d.order_id else None,
            "order_code": str(d.order_id)[:8].upper() if d.order_id else None,
            "restaurant_id": str(d.restaurant_id) if d.restaurant_id else None, "restaurant": restaurant,
            "country": d.country, "city": d.market_city, "currency": d.currency, "amount": d.amount, "reason": d.reason,
            "status": d.status, "outcome": d.outcome, "held": d.held,
            "hold_applied": d.hold_statement_id is not None, "settled": d.settle_statement_id is not None,
            "next_payout": a.amount if a else 0, "loss_bearer": d.loss_bearer, "restaurant_loss": d.restaurant_loss,
            "platform_loss": d.platform_loss,
            "evidence": [{k: e.get(k) for k in ("n", "name", "content_type", "size", "note", "uploaded_at", "auto")}
                         for e in d.evidence or []],
            "evidence_submitted_at": d.evidence_submitted_at.isoformat() if d.evidence_submitted_at else None,
            "evidence_due_by": d.evidence_due_by.isoformat() if d.evidence_due_by else None,
            "opened_at": d.opened_at.isoformat() if d.opened_at else None,
            "closed_at": d.closed_at.isoformat() if d.closed_at else None}
