"""Real TEST-mode payments on QA, one per country, each refunded (deploy.yml qa_task payments-proof).

    CITY=boi|hyd OUT=<dir> STRIPE_TEST_SECRET_KEY=sk_test_... python tools/payments/qa_real_payments.py

Writes to QA on purpose (authorised by Srini for proving real test payments; tools/target_guard.py is for tests):
a new @example.com customer (email code 123456 on QA) orders one dish (pickup, or delivery nearby) from an open kitchen, pays, and
the order must reach "placed" through the real gateway; then the customer cancels it and the gateway refunds it.

boi  Stripe: the PaymentIntent core_api made is confirmed with Stripe's test card pm_card_visa (what the web's
     Payment Element does); the payment_intent.succeeded webhook to https://api.qa.bhojango.com places the order.
     Stripe's own PaymentIntent and Refund must carry exactly the order's total in cents.
hyd  Razorpay: Razorpay Checkout (checkout.js, the options core_api returned, as the web's pay.ts opens it) in a
     browser on the QA site, paid with Razorpay's domestic test card (its test bank says Success); what Checkout hands back goes to
     POST /payments/razorpay/verify (the signature, made with the key secret, is checked there). Razorpay's own
     order (as Checkout loads it) must carry exactly the order's total in paise.
MODE=webhook (hyd): the same Checkout payment, but the browser is closed before anything is sent to /verify (the app
     closed before confirming): only Razorpay's payment.captured webhook can mark the order paid. Then refunded.
MODE=webhook-fail (hyd): the test bank's Failure button; only Razorpay's payment.failed webhook can mark the payment
     failed (with the bank's words); the unpaid order is then cancelled.
MODE=never-accepted (R72, boi or hyd): paid as above, then nobody accepts it: the accept timeout must cancel it
     (restaurant_no_response) and refund it automatically, exactly once (one refund of the whole bill, at the
     provider too), and the refund must reach its final status (Stripe succeeded, Razorpay processed) by the
     refund webhook or core-api's own check; the order page (web) must say it was refunded.
The account is deleted at the end; money records stay. Nothing secret is printed or written to OUT.
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import web_pay

CITY = os.environ.get("CITY", "boi")
OUT = Path(os.environ.get("OUT", "payments-proof")) / CITY
OUT.mkdir(parents=True, exist_ok=True)
CFG = {
    "boi": {"api": "https://api.qa.bhojango.com/api/v1", "web": "https://qa.bhojango.com", "city": "Boise", "country": "US",
                "method": "card", "provider": "stripe", "currency": "USD"},
    "hyd": {"api": "https://api.qa.in.bhojango.com/api/v1", "web": "https://qa.in.bhojango.com", "city": "Hyderabad", "country": "IN",
                "method": "card", "provider": "razorpay", "currency": "INR"},
}[CITY]
API, WEB = CFG["api"], CFG["web"]
PASSWORD = "PayProof-QA-2026!"  # gitleaks:allow (a QA-only test customer, deleted at the end)
OTP = "123456"
MODE = os.environ.get("MODE", "")
RESULT: dict = {"city": CITY, "mode": MODE or "verify", "steps": []}


def log(msg: str) -> None:
    print(msg, flush=True)
    RESULT["steps"].append(msg)


def call(method: str, path: str, token: str | None = None, body=None, *, base: str = API, raw: bool = False):  # type: ignore[no-untyped-def]
    h = {"Accept": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    data = None
    if body is not None or method in ("POST", "PUT", "PATCH"):
        data, h["Content-Type"] = json.dumps(body or {}).encode(), "application/json"
    if method == "POST" and path == "/orders":
        h["X-Idempotency-Key"] = str(uuid.uuid4())
    req = urllib.request.Request(f"{base}{path}", method=method, headers=h, data=data)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, out = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, out = e.code, e.read()
    parsed = json.loads(out) if out else {}
    if raw:
        return status, parsed
    if status >= 400:
        raise SystemExit(f"{method} {path} -> {status}: {str(parsed)[:300]}")
    return parsed


def stripe(method: str, path: str, form: dict | None = None) -> dict:
    key = os.environ["STRIPE_TEST_SECRET_KEY"]
    assert key.startswith(("sk_test_", "rk_test_")), "a Stripe TEST key only"
    auth = base64.b64encode(f"{key}:".encode()).decode()
    req = urllib.request.Request(f"https://api.stripe.com/v1{path}", method=method, headers={"Authorization": f"Basic {auth}"},
                                 data=urllib.parse.urlencode(form or {}).encode() if method == "POST" else None)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Stripe {method} {path}: {e.code} {json.loads(e.read() or b'{}').get('error', {}).get('message', '')[:200]}") from e


def minor(amount) -> int:  # type: ignore[no-untyped-def]
    return int((Decimal(str(amount)) * 100).to_integral_value())


def sign_up() -> str:
    email = f"pay.proof.{CITY}.{int(time.time())}.{uuid.uuid4().hex[:6]}@example.com"  # R72: several at once
    call("POST", "/auth/email/sign-up", None, {"email": email, "password": PASSWORD, "country": CFG["country"], "full_name": "Payment Proof"})
    tok = call("POST", "/auth/email/verify", None, {"email": email, "code": OTP})["access_token"]
    RESULT["customer"] = email
    log(f"customer {email} signed up (email code)")
    return tok


def picks(item: dict) -> list[dict] | None:
    """Each required option group's default (or first available) option; None if one has none."""
    out = []
    for g in item.get("option_groups") or []:
        if (g.get("min_picks") or 0) > 0:
            opts = [o for o in g.get("options", []) if o.get("is_available", True)]
            pick = next((o for o in opts if o.get("is_default")), opts[0] if opts else None)
            if pick is None:
                return None
            out.append({"group": g["id"], "option": pick["id"]})
    return out


def choose(tok: str) -> tuple[dict, list[dict], dict, dict]:
    """An open kitchen and its cheapest dish that quotes (its minimum met): pickup where the kitchen offers it,
    otherwise delivery to a point about 200 m north of the kitchen."""
    rests = call("GET", f"/restaurants?city={urllib.parse.quote(CFG['city'])}&is_open=true&limit=50")["items"]
    rests.sort(key=lambda r: not r.get("pickup_enabled"))
    errors = []
    for r in rests:
        a = r.get("address") or {}
        if r.get("pickup_enabled"):
            how: dict = {"fulfillment": "pickup"}
            order_extra: dict = {}
        else:
            lat, lng = float(r["lat"]) + 0.002, float(r["lng"])
            how = {"fulfillment": "delivery", "deliver_to": {"lat": lat, "lng": lng, "postal_code": a.get("zip")}}
            order_extra = {"delivery_address": {"street": "1 Payment Proof Lane", "city": a.get("city") or CFG["city"],
                                                "state": a.get("state") or "", "zip": a.get("zip") or "", "country": CFG["country"],
                                                "lat": lat, "lng": lng}}
        menu = call("GET", f"/restaurants/{r['id']}/menu")
        dishes = sorted((i for c in menu.get("categories", []) for i in c.get("items", [])
                         if i.get("is_available") and i.get("available_now", True) and picks(i) is not None),
                        key=lambda i: i["price"])
        for d in dishes[:2]:
            for qty in (1, 2, 3, 4):
                items = [{"menu_item_id": d["id"], "quantity": qty, "options": picks(d)}]
                st, q = call("POST", "/pricing/quote", tok, {"restaurant_id": r["id"], "items": items, **how}, raw=True)
                if st >= 400:
                    errors.append(f"{r['name']}: {st} {str(q.get('detail', q))[:160]}")
                    break
                if Decimal(str(q.get("short_by") or 0)) <= 0:
                    log(f"kitchen {r['name']} ({how['fulfillment']}): {qty} x {d['name']}, quoted total {q['total']} {q['currency']}")
                    return r, items, q, order_extra
    raise SystemExit(f"no open kitchen in {CFG['city']} quotes an order: {errors[:8]}")


def place(tok: str) -> tuple[str, int, dict]:
    r, items, q, extra = choose(tok)
    order = call("POST", "/orders", tok, {"restaurant_id": r["id"], "items": items, "payment_method": CFG["method"],
                                          "quote_token": q["token"], **extra})
    oid = order["id"]
    want = minor(q["total"])
    init = call("POST", "/payments/initiate", tok, {"order_id": oid, "payment_method_type": CFG["method"]})
    assert init["provider"] == CFG["provider"], f"the gateway is {init['provider']}, not {CFG['provider']} (keys loaded? PAYMENT_PROVIDER?)"
    assert init["amount"] == want and init["currency"].upper() == CFG["currency"], f"initiate asks {init['amount']} {init['currency']}, the bill is {want}"
    RESULT.update(order_id=oid, kitchen=r["name"], bill_total=str(q["total"]), currency=CFG["currency"], amount_minor=want)
    log(f"order {oid} placed for payment: {want} {CFG['currency']} minor units via {init['provider']}")
    return oid, want, init


def wait_paid(oid: str, tok: str, seconds: int = 120) -> dict:
    s: dict = {}
    for _ in range(seconds // 2):
        s = call("GET", f"/payments/orders/{oid}/status", tok)
        if s["payment_status"] == "succeeded" and s["order_status"] not in ("pending_payment",):
            log(f"paid: payment {s['payment_status']}, order {s['order_status']}")
            return s
        if s["payment_status"] == "failed":
            break
        time.sleep(2)
    raise SystemExit(f"order {oid} did not reach paid: {s}")


def cancel_and_refund(oid: str, tok: str) -> list[dict]:
    call("POST", f"/orders/{oid}/cancel", tok, {"reason": "other", "note": "QA real test payment proof: refunded"})
    refunds: list = []
    for _ in range(30):
        st, body = call("GET", f"/payments/orders/{oid}/refunds", tok, raw=True)
        refunds = body if st < 400 and isinstance(body, list) else []
        if refunds:
            break
        time.sleep(2)
    log(f"cancelled; refunds: {json.dumps(refunds, default=str)[:400]}")
    return refunds


SETTLED = ("succeeded", "processed")


def never_accepted(oid: str, want: int, tok: str) -> list[dict]:
    """R72: nobody accepts the paid order: the timeout cancels and refunds it, once, and the refund settles."""
    t0 = time.time()
    o: dict = {}
    for _ in range(150):  # the accept timeout (3 min on QA) and the sweeper (every 10 s)
        o = call("GET", f"/orders/{oid}", tok)
        if o["status"] == "cancelled":
            break
        time.sleep(4)
    assert o["status"] == "cancelled", f"not cancelled after {round(time.time() - t0)} s: {o['status']}"
    RESULT.update(cancelled_after_s=round(time.time() - t0), cancellation_reason=o.get("cancellation_reason"))
    log(f"cancelled by the server after {RESULT['cancelled_after_s']} s: {o.get('cancellation_reason')}")
    refunds: list = []
    for _ in range(100):  # Razorpay test refunds settle in minutes; core-api asks after 5 minutes without a webhook
        st, body = call("GET", f"/payments/orders/{oid}/refunds", tok, raw=True)
        refunds = [r for r in (body if st < 400 and isinstance(body, list) else []) if r["status"] not in ("failed", "canceled")]
        if refunds and all(r["status"] in SETTLED for r in refunds):
            break
        time.sleep(6)
    RESULT.update(refund_ids=[r["provider_refund_id"] for r in refunds], refund_status=[r["status"] for r in refunds],
                  refunded_minor=sum(r["amount"] for r in refunds), refund_settled_after_s=round(time.time() - t0))
    assert len(refunds) == 1, f"want exactly one refund, got {[(r['provider_refund_id'], r['status']) for r in refunds]}"
    assert refunds[0]["amount"] == want and refunds[0]["kind"] == "full", f"refund {refunds[0]['amount']}, the bill is {want}"
    assert refunds[0]["status"] in SETTLED, f"refund still {refunds[0]['status']}"
    o = call("GET", f"/orders/{oid}", tok)
    assert minor(o.get("refunded") or 0) == want, f"the order page's refunded is {o.get('refunded')}"
    pay = call("GET", f"/payments/orders/{oid}/status", tok)
    RESULT.update(order_refunded=str(o.get("refunded")), payment_status_after=pay["payment_status"])
    assert pay["payment_status"] == "refunded", pay
    log(f"refunded once: {refunds[0]['provider_refund_id']} {refunds[0]['amount']} minor units, {refunds[0]['status']}")
    order_page_shot(oid)
    return refunds


def order_page_shot(oid: str) -> None:
    """The customer's order page on the QA site (best effort: a sign-in change mustn't fail the money proof)."""
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page(viewport={"width": 1280, "height": 900})
            p.goto(f"{WEB}/signin?way=email", wait_until="domcontentloaded")
            p.locator("#tab-email").click()  # Phone and Email are tabs; the email form shows under its tab
            p.fill("input[name=email]", RESULT["customer"])
            pw_box = p.locator("input[type=password]")
            if not pw_box.count():
                p.keyboard.press("Enter")
                pw_box.first.wait_for(timeout=15000)
            pw_box.first.fill(PASSWORD)
            pw_box.first.press("Enter")
            p.wait_for_url(lambda u: "/signin" not in u, timeout=30000)
            p.goto(f"{WEB}/orders/{oid}/track", wait_until="networkidle")
            p.get_by_text(re.compile("refunded", re.IGNORECASE)).first.wait_for(timeout=20000)
            RESULT["order_page_says"] = p.get_by_text(re.compile("refunded", re.IGNORECASE)).first.inner_text().strip()[:160]
            p.screenshot(path=str(OUT / f"order-page-{oid[:8]}.png"), full_page=True)
            b.close()
        log(f"order page: {RESULT['order_page_says']}")
    except Exception as e:  # noqa: BLE001
        RESULT["order_page_says"] = f"(no screenshot: {type(e).__name__}: {str(e)[:120]})"


def stripe_proof(oid: str, want: int, init: dict, tok: str) -> None:
    # payment_intent_id is BhojanGo's own id; Stripe's PaymentIntent id is the
    # part of the client secret before "_secret_".
    pi = (init.get("client_secret") or "").split("_secret_")[0]
    assert pi.startswith("pi_"), pi
    stripe("POST", f"/payment_intents/{pi}/confirm", {"payment_method": "pm_card_visa", "return_url": f"{WEB}/checkout/return?order={oid}"})
    log(f"{pi} confirmed with pm_card_visa; waiting for the webhook to place the order")
    wait_paid(oid, tok)
    got = stripe("GET", f"/payment_intents/{pi}")
    assert got["status"] == "succeeded" and got["amount_received"] == want and got["currency"] == "usd", \
        f"Stripe says {got['status']} {got['amount_received']} {got['currency']}, the bill is {want} usd"
    RESULT.update(provider_payment_id=pi, charged_minor=got["amount_received"], charged_currency="USD", livemode=got["livemode"])
    log(f"Stripe: {pi} succeeded, amount_received {got['amount_received']} usd (bill {want}), livemode {got['livemode']}")
    if MODE == "never-accepted":
        never_accepted(oid, want, tok)
        at_stripe = stripe("GET", f"/refunds?payment_intent={pi}")["data"]
        RESULT["stripe_refunds"] = [(r["id"], r["amount"], r["status"]) for r in at_stripe]
        assert [(r["amount"], r["status"]) for r in at_stripe] == [(want, "succeeded")], f"Stripe refunds: {RESULT['stripe_refunds']}"
        return
    cancel_and_refund(oid, tok)
    refunds: list = []
    for _ in range(20):
        refunds = stripe("GET", f"/refunds?payment_intent={pi}")["data"]
        if refunds and refunds[0]["status"] == "succeeded":
            break
        time.sleep(3)
    assert refunds and sum(r["amount"] for r in refunds if r["status"] == "succeeded") == want, f"Stripe refunds: {[(r['amount'], r['status']) for r in refunds]}"
    RESULT.update(refund_ids=[r["id"] for r in refunds], refunded_minor=sum(r["amount"] for r in refunds))
    log(f"Stripe refund {refunds[0]['id']} succeeded: {refunds[0]['amount']} usd")


def razorpay_proof(oid: str, want: int, init: dict, tok: str) -> None:
    from playwright.sync_api import sync_playwright

    c = dict(init["checkout"])
    assert c.get("sdk") == "razorpay_checkout" and str(c.get("key_id", "")).startswith("rzp_test_"), "Razorpay TEST checkout only"
    assert str(c["order_id"]).startswith("order_") and c["amount"] == want
    seen: list[dict] = []
    urls: list[str] = []
    shots = OUT / "shots"
    shots.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        ctx = b.new_context(viewport={"width": 1280, "height": 900})
        p = ctx.new_page()

        def on_response(r) -> None:  # type: ignore[no-untyped-def]
            if "razorpay.com" in r.url and "json" in (r.headers.get("content-type") or ""):
                try:
                    body = r.json()
                except Exception:  # noqa: BLE001
                    return
                urls.append(r.url.split("?")[0])
                for o in (body, body.get("order") if isinstance(body, dict) else None):
                    if isinstance(o, dict) and o.get("id") == c["order_id"] and o.get("amount") is not None:
                        seen.append({"url": r.url.split("?")[0], "amount": o.get("amount"), "currency": o.get("currency"), "id": o.get("id")})
        ctx.on("response", on_response)
        p.goto(f"{WEB}/", wait_until="domcontentloaded")
        opts = {"key": c["key_id"], "order_id": c["order_id"], "amount": c["amount"], "currency": c["currency"], "name": c.get("name", "BhojanGo"),
                "prefill": {**(c.get("prefill") or {}), "contact": "+919000090001"}, "method": c.get("method")}
        p.evaluate("""(o) => new Promise((res, rej) => {
            const s = document.createElement('script'); s.src = 'https://checkout.razorpay.com/v1/checkout.js';
            s.onload = () => { const rz = new window.Razorpay({...o, handler: (r) => { window.__rzp = r; },
                modal: { ondismiss: () => { window.__rzp_dismissed = true; } } });
                rz.on('payment.failed', (e) => { window.__rzp_failed = (e && e.error && e.error.description) || 'failed'; });
                rz.open(); res(true); };
            s.onerror = () => rej(new Error('checkout.js did not load')); document.head.appendChild(s); })""", opts)
        # what Razorpay shows as the amount to pay (its order's amount, not ours: an order_id fixes it)
        shown = p.frame_locator("iframe.razorpay-checkout-frame").get_by_text(re.compile(r"₹\s?[\d,]+\.\d\d")).first
        shown.wait_for(timeout=30000)
        RESULT["razorpay_shows"] = shown.inner_text().strip()
        done = lambda: p.evaluate("() => !!window.__rzp || !!window.__rzp_failed || !!window.__rzp_dismissed")
        web_pay.razorpay(p, done, shots, "Failure" if MODE == "webhook-fail" else "Success")  # Razorpay's test card and test bank
        for i in range(45):
            if done():
                break
            p.wait_for_timeout(2000)
            if i % 5 == 0:
                p.screenshot(path=str(shots / f"3-wait-{i}.png"))
        got = p.evaluate("() => ({ok: window.__rzp || null, failed: window.__rzp_failed || null, dismissed: !!window.__rzp_dismissed})")
        p.screenshot(path=str(shots / "4-end.png"))
        b.close()
    RESULT["razorpay_order_seen"] = seen
    if MODE == "webhook-fail":
        return failed_by_webhook(oid, got, tok)
    if not got["ok"]:
        raise SystemExit(f"Razorpay Checkout did not complete: failed={got['failed']} dismissed={got['dismissed']} (screenshots in {shots})")
    r = got["ok"]
    assert r["razorpay_order_id"] == c["order_id"]
    if MODE == "webhook":
        # the app was closed before confirming: nothing goes to /verify, only Razorpay's webhook can say "paid"
        log(f"Razorpay Checkout paid {r['razorpay_payment_id']}; browser closed, /verify never called; waiting for payment.captured")
        st = call("GET", f"/payments/orders/{oid}/status", tok)
        RESULT["status_right_after_close"] = st
        t0 = time.time()
        s = wait_paid(oid, tok, 300)
        RESULT.update(paid_by="webhook payment.captured", webhook_seconds=round(time.time() - t0, 1), status_after_webhook=s)
    else:
        call("POST", "/payments/razorpay/verify", tok, {k: r[k] for k in ("razorpay_order_id", "razorpay_payment_id", "razorpay_signature")})
        log(f"Razorpay Checkout paid {r['razorpay_payment_id']} on {r['razorpay_order_id']}; signature verified by QA")
        wait_paid(oid, tok)
    RESULT["razorpay_json_urls"] = sorted(set(urls))[:20]
    shown_minor = minor(re.sub(r"[^\d.]", "", RESULT["razorpay_shows"]))
    assert shown_minor == want, f"Razorpay Checkout shows {RESULT['razorpay_shows']}, the bill is {want} paise"
    rz_amounts = {(x["amount"], x["currency"]) for x in seen}
    assert rz_amounts <= {(want, "INR")}, f"Razorpay's order says {rz_amounts}, the bill is {want} INR"
    RESULT.update(provider_payment_id=r["razorpay_payment_id"], razorpay_order_id=c["order_id"], charged_minor=want, charged_currency="INR")
    log(f"Razorpay's own order {c['order_id']}: {want} paise INR (bill {want})")
    if MODE == "never-accepted":
        never_accepted(oid, want, tok)
        return
    refunds = cancel_and_refund(oid, tok)
    assert refunds, "no refund recorded after the cancel"
    total = sum(x["amount"] for x in refunds)
    RESULT.update(refund_ids=[x["provider_refund_id"] for x in refunds], refund_status=[x["status"] for x in refunds], refunded=str(total))
    assert all(str(x["provider_refund_id"]).startswith("rfnd_") for x in refunds), "not a Razorpay refund"
    assert total == want, f"refunded {total} paise, the bill is {want} paise"
    log(f"Razorpay refund(s) {RESULT['refund_ids']}: {total} paise, {RESULT['refund_status']}")


def failed_by_webhook(oid: str, got: dict, tok: str) -> None:
    assert not got["ok"], "the test bank's Failure button still paid"
    log(f"Checkout reported a failure ({got['failed']}); browser closed; waiting for payment.failed")
    t0 = time.time()
    s: dict = {}
    for _ in range(150):
        s = call("GET", f"/payments/orders/{oid}/status", tok)
        if s["payment_status"] == "failed":
            break
        time.sleep(2)
    assert s.get("payment_status") == "failed", f"no payment.failed reached QA: {s}"
    RESULT.update(checkout_said=got["failed"], failed_by="webhook payment.failed", webhook_seconds=round(time.time() - t0, 1), status_after_webhook=s)
    log(f"payment failed by webhook: {s}")
    st, body = call("POST", f"/orders/{oid}/cancel", tok, {"reason": "other", "note": "QA webhook proof: failed payment"}, raw=True)
    RESULT["unpaid_order_cancel"] = st
    RESULT["status_after_cancel"] = call("GET", f"/payments/orders/{oid}/status", tok)


def main() -> None:
    tok = sign_up()
    try:
        oid, want, init = place(tok)
        (stripe_proof if CITY == "boi" else razorpay_proof)(oid, want, init, tok)
        RESULT["result"] = "PASS"
    except BaseException as e:
        RESULT["result"] = f"FAIL: {e}"[:500]
        raise
    finally:
        st, _ = call("DELETE", "/users/me", tok, raw=True)
        RESULT["account_deleted"] = st
        (OUT / "result.json").write_text(json.dumps(RESULT, indent=1, default=str), encoding="utf-8")
        print(json.dumps({k: v for k, v in RESULT.items() if k != "steps"}, default=str))


if __name__ == "__main__":
    sys.exit(main())
