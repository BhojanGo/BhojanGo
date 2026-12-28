"""Razorpay payment integration (India)."""
import hashlib
import hmac

import razorpay
import structlog

from shared.config import get_settings

logger = structlog.get_logger(__name__)
settings = get_settings()


def get_client() -> razorpay.Client:
    return razorpay.Client(auth=(settings.payments.RAZORPAY_KEY_ID, settings.payments.RAZORPAY_KEY_SECRET))


async def create_order(
    amount: int,   # paise (1 INR = 100 paise)
    currency: str,
    order_id: str,
    idempotency_key: str,
) -> dict:
    client = get_client()
    order = client.order.create({
        "amount": amount,
        "currency": currency,
        "receipt": order_id[:40],
        "notes": {"order_id": order_id, "idempotency_key": idempotency_key},
    })
    logger.info("razorpay_order_created", rz_order_id=order["id"], amount=amount)
    return {"provider_payment_id": order["id"], "razorpay_order_id": order["id"]}


def verify_webhook_signature(payload: bytes, sig_header: str) -> bool:
    # R21 security review (S2): no secret means no webhook. An empty key is public, so
    # anyone could sign a "payment.captured" with it (production has no Razorpay keys).
    secret = settings.payments.RAZORPAY_WEBHOOK_SECRET
    if not secret:
        return False
    expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig_header or "")


async def process_webhook(payload: bytes, sig_header: str) -> dict:
    if not verify_webhook_signature(payload, sig_header):
        raise ValueError("Invalid Razorpay webhook signature")

    import json
    data = json.loads(payload)
    event_type = data.get("event", "")
    payment_entity = data.get("payload", {}).get("payment", {}).get("entity", {})

    if event_type == "payment.captured":
        return {
            "event_type": "payment.captured",
            "provider_payment_id": payment_entity.get("order_id", ""),
            "razorpay_payment_id": payment_entity.get("id", ""),
            "status": "succeeded",
            "event_id": f"{payment_entity.get('id', '')}:captured",
            # R30: what Razorpay kept of this payment (paise, its GST included) and the method used
            # (card, upi, wallet, netbanking): the actual payment fee, per method
            "provider_fee": payment_entity.get("fee") if isinstance(payment_entity.get("fee"), int) else None,
            "method": payment_entity.get("method"),
        }
    elif event_type == "payment.failed":
        return {
            "event_type": "payment.failed",
            "provider_payment_id": payment_entity.get("order_id", ""),
            "status": "failed",
            "event_id": f"{payment_entity.get('id', '')}:failed",
            # R54: the bank's words for the customer ("Payment failed because the bank declined it"), never a code
            **({"failure_reason": payment_entity["error_description"]} if payment_entity.get("error_description") else {}),
        }
    elif event_type in REFUND_EVENTS:
        # R72: a refund's final status (refunds were left "pending" for good without these). Tick
        # refund.processed and refund.failed on the dashboard webhook (Claude outputs/Razorpay-Webhook-Setup.txt).
        refund = data.get("payload", {}).get("refund", {}).get("entity", {})
        rid = refund.get("id", "")
        return {"event_type": event_type, "kind": "refund", "status": "refund", "event_id": f"{rid}:{event_type}",
                "provider_payment_id": refund.get("payment_id", ""),
                "refunds": [{"refund_id": rid, "status": refund.get("status") or REFUND_EVENTS[event_type],
                             "amount": refund.get("amount", 0), "provider_payment_id": refund.get("payment_id", "")}]}
    return {"event_type": event_type, "provider_payment_id": "", "status": "unknown"}


# R72: Razorpay's refund events and the status each one means (its refund entity says the same)
REFUND_EVENTS = {"refund.processed": "processed", "refund.failed": "failed"}


async def create_refund(razorpay_payment_id: str, amount: int | None = None, idempotency_key: str | None = None) -> dict:
    """Refund part or all of a payment, once per ``idempotency_key``: Razorpay has no idempotency key for
    refunds, so the key goes in the refund's notes and a refund already made with it is returned instead
    of a second one (a retry after our side failed to record the first)."""
    client = get_client()
    if idempotency_key:
        made = client.payment.fetch_multiple_refund(razorpay_payment_id, {"count": 100}).get("items", [])
        for r in made:
            # a refund made with this key that failed is no refund: a new one is made (R72 review)
            if (r.get("notes") or {}).get("idempotency_key") == idempotency_key and r.get("status") != "failed":
                logger.warning("razorpay_refund_already_made", refund_id=r["id"], status=r["status"])
                return {"refund_id": r["id"], "status": r["status"], "amount": r["amount"]}
    kwargs: dict = {}
    if amount:
        kwargs["amount"] = amount
    if idempotency_key:
        kwargs["notes"] = {"idempotency_key": idempotency_key}
    refund = client.payment.refund(razorpay_payment_id, kwargs)
    logger.info("razorpay_refund_created", refund_id=refund["id"], amount=refund["amount"], status=refund["status"])
    return {"refund_id": refund["id"], "status": refund["status"], "amount": refund["amount"]}


async def refund_status(refund_id: str) -> str:
    """A refund's status at Razorpay now (pending, processed, failed)."""
    return get_client().refund.fetch(refund_id)["status"]
