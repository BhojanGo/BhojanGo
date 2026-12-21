"""QA's payment keys and Stripe webhooks (infra.yml task qa-payment-keys; QA only, test mode only).

    STRIPE_TEST_SECRET_KEY STRIPE_TEST_PUBLISHABLE_KEY RAZORPAY_TEST_KEY_ID RAZORPAY_TEST_KEY_SECRET \
        python tools/payments/qa_payment_keys.py

1. Stripe (test mode): the three webhook endpoints of https://api.qa.bhojango.com, made again each run (ours with
   the same URLs are deleted first, so a run is idempotent and leaves one endpoint per URL):
     payments  /api/v1/payments/stripe/webhook          stripe_svc.WEBHOOK_EVENTS        STRIPE_WEBHOOK_SECRET
     connect   /api/v1/finance/stripe/connect/webhook   events on connected accounts     STRIPE_CONNECT_WEBHOOK_SECRET
     payouts   /api/v1/finance/stripe/webhook           transfer.*                       STRIPE_PAYOUTS_WEBHOOK_SECRET
   (docs/11_Integration_Setup_Guide.md). Each signing secret is masked (::add-mask::) the moment it arrives.
2. SSM SecureString, overwritten: /bhojango/qa/secret/us/{STRIPE_SECRET_KEY, STRIPE_PUBLISHABLE_KEY, the three
   webhook secrets} and /bhojango/qa/secret/in/{RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET}. deploy.sh loads them into each
   country stack's env at the next deploy. Values go to the AWS CLI in a 0600 file, never on a command line.

Razorpay webhooks can't be made through its API: India works without one (Checkout's signature is verified at
POST /payments/razorpay/verify). Live keys are refused; nothing secret is printed.
"""
from __future__ import annotations

import ast
import base64
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
API = "https://api.qa.bhojango.com"
PREFIX = "/bhojango/qa/secret"
REGION = "us-west-2"
CONNECT_EVENTS = ["account.updated", "account.application.deauthorized", "payout.failed", "payout.paid"]
PAYOUT_EVENTS = ["transfer.created", "transfer.updated", "transfer.reversed"]


def payment_events() -> list[str]:
    """stripe_svc.WEBHOOK_EVENTS, read from the source (no backend packages needed here)."""
    tree = ast.parse((ROOT / "backend/core_api/modules/payments/service/stripe_svc.py").read_text(encoding="utf-8"))
    found: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in ("PAYMENT_EVENTS", "REFUND_EVENTS", "DISPUTE_EVENTS"):
                v = ast.literal_eval(node.value)
                found[name] = list(v.keys()) if isinstance(v, dict) else list(v)
    assert len(found) == 3, f"stripe_svc event lists not found: {sorted(found)}"
    return sorted(e for v in found.values() for e in v)


def mask(value: str) -> None:
    if value:
        print(f"::add-mask::{value}", flush=True)


def stripe(method: str, path: str, key: str, form: list[tuple[str, str]] | None = None) -> dict:
    data = urllib.parse.urlencode(form or []).encode() if method == "POST" else None
    auth = base64.b64encode(f"{key}:".encode()).decode()
    req = urllib.request.Request(f"https://api.stripe.com/v1{path}", method=method, data=data,
                                 headers={"Authorization": f"Basic {auth}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        err = json.loads(e.read() or b"{}").get("error", {})
        sys.exit(f"::error::Stripe {method} {path.split('?')[0]}: {e.code} {err.get('type')} {err.get('message', '')[:200]}")


def webhooks(key: str) -> dict[str, str]:
    """Remake our three endpoints; returns each one's signing secret by setting name."""
    wanted = [
        ("STRIPE_WEBHOOK_SECRET", f"{API}/api/v1/payments/stripe/webhook", payment_events(), False),
        ("STRIPE_CONNECT_WEBHOOK_SECRET", f"{API}/api/v1/finance/stripe/connect/webhook", CONNECT_EVENTS, True),
        ("STRIPE_PAYOUTS_WEBHOOK_SECRET", f"{API}/api/v1/finance/stripe/webhook", PAYOUT_EVENTS, False),
    ]
    urls = {w[1] for w in wanted}
    existing, after = [], None
    while True:
        page = stripe("GET", "/webhook_endpoints?limit=100" + (f"&starting_after={after}" if after else ""), key)
        existing += page["data"]
        if not page.get("has_more"):
            break
        after = page["data"][-1]["id"]
    for ep in existing:
        if ep["url"] in urls:
            stripe("DELETE", f"/webhook_endpoints/{ep['id']}", key)
            print(f"deleted old endpoint {ep['id']} ({urllib.parse.urlparse(ep['url']).path})")
    secrets: dict[str, str] = {}
    for name, url, events, connect in wanted:
        form = [("url", url), ("description", "BhojanGo QA (infra.yml qa-payment-keys)")]
        form += [("enabled_events[]", e) for e in events]
        if connect:
            form.append(("connect", "true"))
        ep = stripe("POST", "/webhook_endpoints", key, form)
        mask(ep.get("secret", ""))
        assert str(ep.get("secret", "")).startswith("whsec_"), f"no signing secret for {url}"
        secrets[name] = ep["secret"]
        print(f"made {ep['id']}: {urllib.parse.urlparse(url).path}, {len(events)} events{', connect' if connect else ''}")
    return secrets


def put(name: str, value: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=os.environ.get("RUNNER_TEMP"))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"Name": name, "Value": value, "Type": "SecureString", "Overwrite": True}, f)
        subprocess.run(["aws", "ssm", "put-parameter", "--region", REGION, "--cli-input-json", f"file://{tmp}"],
                       check=True, stdout=subprocess.DEVNULL)
    finally:
        os.remove(tmp)
    print(f"put {name}")


def main() -> None:
    env = {k: os.environ.get(k, "").strip() for k in ("STRIPE_TEST_SECRET_KEY", "STRIPE_TEST_PUBLISHABLE_KEY",
                                                      "RAZORPAY_TEST_KEY_ID", "RAZORPAY_TEST_KEY_SECRET")}
    for v in env.values():
        mask(v)
    missing = [k for k, v in env.items() if not v]
    if missing:
        sys.exit(f"::error::missing on the infra environment: {', '.join(missing)}")
    sk, pk, rid, rsecret = env.values()
    # Test mode only: QA never gets a live key.
    if not (sk.startswith(("sk_test_", "rk_test_")) and pk.startswith("pk_test_") and rid.startswith("rzp_test_")):
        sys.exit("::error::only Stripe and Razorpay TEST keys go to QA (sk_test_/rk_test_, pk_test_, rzp_test_)")
    hooks = webhooks(sk)
    us = {"STRIPE_SECRET_KEY": sk, "STRIPE_PUBLISHABLE_KEY": pk, **hooks}
    for k, v in us.items():
        put(f"{PREFIX}/us/{k}", v)
    for k, v in {"RAZORPAY_KEY_ID": rid, "RAZORPAY_KEY_SECRET": rsecret}.items():
        put(f"{PREFIX}/in/{k}", v)
    print("done: the next QA deploy loads them (deploy.sh)")


if __name__ == "__main__":
    main()
