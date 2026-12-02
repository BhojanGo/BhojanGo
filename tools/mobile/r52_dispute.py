"""R52: the customer app's "This payment is in a dispute with the bank", on the emulator, US and India.

The test payment provider's dispute webhook can't be signed from a Maestro flow, so this drives it from the host:
  1. two paid orders of the market's customer (API): CANCEL (placed, not yet accepted) and REPORT (delivered);
  2. Maestro apps/customer/.maestro/r52/in-dispute-before.yaml: Cancel is offered, Report a problem shows its form;
  3. an open chargeback for each order, written directly in the TEST database (payment_disputes);
  4. Maestro r52/in-dispute-after.yaml: the customer cancels in the app -> the dispute message instead of a refund;
     Report a problem -> the dispute message instead of the form;
  5. checks against the API and the database: cancelled, payment_in_dispute, no refund row, the payment not refunded,
     a problem report refused with 409 IN_DISPUTE, no ticket.
Local test stack only (POSTGRES_DB must be a test database; the container is r48-postgres-1 unless PG_CONTAINER).

  python tools/mobile/r52_dispute.py us|in <screenshot dir>        (DEVICE, default emulator-5554)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/sweep/functional"), str(ROOT / "tools/sweep"), str(ROOT / "tools")]
from framework import MARKET, api, token  # noqa: E402
from r51 import IN_DISPUTE, deliver, paid  # noqa: E402
from target_guard import test_database  # noqa: E402

DB = os.environ.get("POSTGRES_DB", "bhojango_e2e_test")
PG = os.environ.get("PG_CONTAINER", "r48-postgres-1")
DEVICE = os.environ.get("DEVICE", "emulator-5554")
FLOWS = ROOT / "apps/customer/.maestro/r52"


def sql(q: str) -> list[list[str]]:
    if not test_database(DB):
        raise SystemExit(f"REFUSED: writes only to a test database, not {DB!r}")
    out = subprocess.run(["docker", "exec", PG, "psql", "-U", "bhojango", "-d", DB, "-AtF", "|", "-v", "ON_ERROR_STOP=1",
                          "-c", q], capture_output=True, text=True, check=True).stdout
    return [line.split("|") for line in out.splitlines() if line]


def maestro(flow: str, market: str, out: str, ids: dict[str, str]) -> None:
    m = MARKET[market]
    (phone,), = sql(f"SELECT phone FROM users WHERE email = '{m['email']}'")  # the market customer's own phone
    env = {"PHONE": phone.removeprefix("+1" if market == "us" else "+91"), "COUNTRY": m["cc"], "MARKET": market, **ids}
    cmd = ["maestro", "--device", DEVICE, "test", *(f"-e={k}={v}" for k, v in env.items()), str(FLOWS / f"{flow}.yaml")]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900, shell=os.name == "nt")
    print(r.stdout[-1500:])
    runs = sorted((Path.home() / ".maestro/tests").iterdir(), key=lambda d: d.stat().st_mtime)
    for png in runs[-1].glob("*/takeScreenshot/*.png"):  # Maestro keeps them in its own run folder: copy to out
        shutil.copy2(png, Path(out) / png.name)
    if r.returncode:
        raise SystemExit(f"FAIL {flow} ({market}): maestro exit {r.returncode}")


def open_dispute(oid: str, reason: str) -> str:
    """An open chargeback on the order's payment, as the provider's webhook would record it (nothing held: neither
    reason is one the restaurant could bear)."""
    dp = f"dp_r52_{uuid.uuid4().hex[:12]}"
    sql(f"""INSERT INTO payment_disputes (id, provider, provider_dispute_id, provider_payment_id, order_id, restaurant_id,
              country, market_city, currency, amount, reason, status, held, restaurant_loss, platform_loss, evidence,
              evidence_due_by, opened_at, updated_at)
            SELECT gen_random_uuid(), pi.provider, '{dp}', pi.provider_payment_id, o.id, o.restaurant_id, left(o.market_city, 2),
                   o.market_city, upper(pi.currency), pi.amount, '{reason}', 'needs_response', 0, 0, 0, '[]'::jsonb,
                   now() + interval '7 days', now(), now()
            FROM orders o JOIN payment_intents pi ON pi.order_id = o.id AND pi.status = 'succeeded'
            WHERE o.id = '{oid}'::uuid""")
    (n,), = sql(f"SELECT count(*) FROM payment_disputes WHERE provider_dispute_id = '{dp}'")
    if n != "1":
        raise SystemExit(f"no succeeded payment to dispute on {oid}")
    return dp


def main(market: str, out: str) -> None:
    cust = token(market)
    cancel_id, _ = paid(market)
    # the restaurant has 3 minutes to accept, then it's cancelled for it: keep it waiting while the app is driven
    sql(f"UPDATE orders SET accept_due_at = now() + interval '30 minutes' WHERE id = '{cancel_id}'::uuid")
    report_id, _ = paid(market)
    deliver(market, report_id, cust)
    ids = {"CANCEL_ID": cancel_id, "REPORT_ID": report_id}
    print(f"{market}: CANCEL {cancel_id}  REPORT {report_id}")
    for oid in ids.values():
        if api("GET", f"/orders/{oid}", cust).get("payment_in_dispute"):
            raise SystemExit(f"{oid} already in dispute before the chargeback")

    maestro("in-dispute-before", market, out, ids)
    disputes = {oid: open_dispute(oid, r) for oid, r in ((cancel_id, "fraudulent"), (report_id, "general"))}
    print(f"open chargebacks written: {disputes}")
    maestro("in-dispute-after", market, out, ids)

    bad = []
    c = api("GET", f"/orders/{cancel_id}", cust)
    r = api("GET", f"/orders/{report_id}", cust)
    if c["status"] != "cancelled" or c.get("payment_in_dispute") is not True:
        bad.append(f"cancel order: {c['status']} in_dispute={c.get('payment_in_dispute')}")
    if r["status"] != "delivered" or r.get("payment_in_dispute") is not True:
        bad.append(f"report order: {r['status']} in_dispute={r.get('payment_in_dispute')}")
    st, body = api("POST", f"/orders/{report_id}/problems", cust,
                   {"items": [{"menu_item_id": r["items"][0]["menu_item_id"], "quantity": 1}], "reason": "missing_item"}, raw=True)
    if st != 409 or "IN_DISPUTE" not in json.dumps(body):
        bad.append(f"problem report: {st} {str(body)[:120]}")
    for oid in ids.values():
        (refunds, refunded, tickets, withheld), = sql(
            f"SELECT (SELECT count(*) FROM refunds WHERE order_id = '{oid}'::uuid),"
            f" (SELECT coalesce(sum(refunded_amount), 0) FROM payment_intents WHERE order_id = '{oid}'::uuid),"
            f" (SELECT count(*) FROM support_tickets WHERE order_id = '{oid}'::uuid),"
            f" (SELECT count(*) FROM outbox_events WHERE aggregate_id = '{oid}' AND event_type = 'payment.refund_withheld')")
        print(f"{oid}: refunds {refunds}, refunded {refunded}, tickets {tickets}, 'refund withheld' events {withheld}")
        if refunds != "0" or refunded != "0" or tickets != "0":
            bad.append(f"{oid}: refunds {refunds}, refunded {refunded}, tickets {tickets}")
    if bad:
        raise SystemExit("FAIL " + "; ".join(bad))
    print(f"PASS {market}: '{IN_DISPUTE}' on the cancelled order and on Report a problem; no refund, API 409 IN_DISPUTE")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
