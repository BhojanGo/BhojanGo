"""R55: the r54 review's app items on the emulator, US and India, driven from the host (the dispute webhook is signed
and core-api is stopped and started here, which a Maestro flow can't do):

  track      a paid delivery order through every status (API), the tracking steps after each (r55/step.yaml: the
             current step = the real status); at "ready" the status row with the restaurant's name in full
  cancelled  a paid order the customer cancelled: "Cancelled", why, the refund; no steps, no map
  dispute    a delivered order the bank disputes (the test provider's signed webhook): Report a problem explains it,
             Chat with support sends a ticket (checked in the database)
  tips       the cart's tips before an address (a new number) and after (the market's customer): the city's choices
  options    an option keeps its case in the cart ("Double")
  offline    core-api stopped: the offline bar and Pay waiting; started again: the bar goes, Pay is back

Local test stack only (POSTGRES_DB must be a test database; the containers are r48-*).

  python tools/mobile/r55_app.py us|in <screenshot dir> [part ...]      (DEVICE, default emulator-5554)
"""
from __future__ import annotations

import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/sweep/functional"), str(ROOT / "tools/sweep"), str(ROOT / "tools")]
from framework import MARKET, api, forget, token  # noqa: E402
from r52_dispute import sql  # noqa: E402  (docker exec psql on the test database only)

DEVICE = os.environ.get("DEVICE", "emulator-5554")
FLOWS = ROOT / "apps/customer/.maestro/r55"
CORE = os.environ.get("CORE_CONTAINER", "r48-core-api-1")
OPTIONS = {"us": ("Sawtooth Smash Burgers", "Bacon Cheeseburger", "Double", ""),
           "in": ("Spice Route Kitchen", "Chicken Dum Biryani", "Regular", "Mild")}
TIPS = {"us": ("2", "3", "5", "3"), "in": ("10", "20", "30", "20")}
results: list[str] = []


def maestro(flow: str, market: str, out: str, **env: str) -> None:
    m = MARKET[market]
    if "PHONE" not in env:
        (phone,), = sql(f"SELECT phone FROM users WHERE email = '{m['email']}'")
        env["PHONE"] = phone.removeprefix("+1" if market == "us" else "+91")
    env = {"COUNTRY": m["cc"], "MARKET": market, **env}
    cmd = ["maestro", "--device", DEVICE, "test", *(f"-e={k}={v}" for k, v in env.items()), str(FLOWS / f"{flow}.yaml")]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900, shell=os.name == "nt")
    runs = sorted((Path.home() / ".maestro/tests").iterdir(), key=lambda d: d.stat().st_mtime)
    for png in runs[-1].glob("**/*.png"):  # Maestro keeps them in its own run folder: copy to out
        if png.name.startswith("r55-"):
            shutil.copy2(png, Path(out) / png.name)
    if r.returncode:
        print(r.stdout[-2500:])
        raise SystemExit(f"FAIL {flow} ({market}, {env.get('WANT') or env.get('PART') or env.get('WHO') or ''}): maestro exit {r.returncode}")


def status(oid: str, cust: str) -> str:
    return api("GET", f"/orders/{oid}", cust)["status"]


def track(market: str, out: str) -> None:
    from web import paid_order, rt, uid
    m, cust = MARKET[market], token(market)
    oid = paid_order(market)
    sql(f"UPDATE orders SET accept_due_at = now() + interval '30 minutes' WHERE id = '{oid}'::uuid")  # time to drive it
    partner, rider = token(m["partner"]), token(m["rider"])
    ops = token("ops_boi" if market == "us" else "ops_hyd")
    rest = api("GET", f"/orders/{oid}", cust)["restaurant_name"]
    steps = [("placed", "placed", None), ("accepted", "accepted", "accepted"), ("preparing", "preparing", "preparing"),
             ("ready", "waiting_partner", "ready"), ("assigned", "waiting_partner", "assign"),
             ("picked_up", "on_the_way", "picked_up"), ("delivered", "none", "delivered")]
    seen = []
    for i, (name, want, act) in enumerate(steps):
        if act in ("accepted", "preparing", "ready"):
            api("PUT", f"/orders/{oid}/status", partner, {"status": act})
        elif act == "assign":
            # the dispatcher may already have offered it to a partner nearby who took it: then that partner drives it
            driver = api("GET", f"/orders/{oid}", cust).get("driver_id")
            if driver:
                (email,), = sql(f"SELECT email FROM users WHERE id = '{driver}'::uuid")
                rider = token(email)
            else:
                rt("POST", "/delivery/assign", ops, {"order_id": oid, "driver_id": uid(rider)})
        elif act == "picked_up":
            api("PUT", f"/orders/{oid}/status", rider, {"status": "picked_up"})
        elif act == "delivered":
            api("PUT", f"/orders/{oid}/status", rider, {"status": "delivered", "proof": {"method": "pin", "pin": api("GET", f"/orders/{oid}", cust)["pin"]}})
        real = status(oid, cust)
        if real != ("ready" if name == "assigned" else name):
            raise SystemExit(f"FAIL track: API status {real} after {name}")
        maestro("step", market, out, ORDER_ID=oid, WANT=want, SHOT=f"track-{i + 1}-{name}", FIRST="yes" if i == 0 else "no")
        if name == "preparing":  # before a partner is assigned (then the partner's card takes the row's place)
            maestro("status-row", market, out, ORDER_ID=oid, REST=rest)
        seen.append(f"{real}→{want}")
    results.append(f"track {market}: " + ", ".join(seen))


def cancelled(market: str, out: str) -> None:
    from web import paid_order
    cust = token(market)
    oid = paid_order(market)
    api("POST", f"/orders/{oid}/cancel", cust, {"reason": "customer_cancelled"})
    o = api("GET", f"/orders/{oid}", cust)
    if o["status"] != "cancelled" or o["cancellation_reason"] != "customer_cancelled":
        raise SystemExit(f"FAIL cancelled: {o['status']} {o['cancellation_reason']}")
    maestro("cancelled", market, out, ORDER_ID=oid)
    results.append(f"cancelled {market}: API cancelled/customer_cancelled, refunded {o.get('refunded')}; app 'Cancelled', reason, refund line")


def dispute(market: str, out: str) -> None:
    from admin import webhook
    from r51 import deliver, paid
    cust = token(market)
    oid, init = paid(market)
    deliver(market, oid, cust)
    d = {"id": f"dp_r55_{random.randint(10**9, 10**10)}", "amount": init["amount"], "currency": init["currency"].lower(),
         "reason": "product_not_received", "status": "needs_response", "payment_intent": init["client_secret"].split("_secret_")[0],
         "due_by": int(time.time()) + 7 * 86400}
    webhook("dispute.created", d)
    for _ in range(20):
        if api("GET", f"/orders/{oid}", cust).get("payment_in_dispute"):
            break
        time.sleep(1)
    else:
        raise SystemExit("FAIL dispute: the order isn't in dispute")
    maestro("dispute", market, out, ORDER_ID=oid)
    rows = sql(f"SELECT kind, topic FROM support_tickets WHERE order_id = '{oid}'::uuid AND kind = 'message'")
    if rows != [["message", "payments-refunds"]]:
        raise SystemExit(f"FAIL dispute: support tickets {rows}")
    results.append(f"dispute {market}: explained; Chat with support -> ticket {rows[0]}")


def tips(market: str, out: str) -> None:
    from web import menu_item, restaurant
    m = MARKET[market]
    rest = restaurant(market)
    rule = api("GET", f"/pricing/tips?restaurant_id={rest['id']}")
    a, b, c, default = TIPS[market]
    want = [str(int(float(x))) for x in rule["amounts"]]
    if want != [a, b, c] or want[rule["default_index"]] != default:
        raise SystemExit(f"FAIL tips: the city's rule {rule}")
    dish = menu_item(market, m["dish"])["name"]
    phone = ("2085550" + str(random.randint(500, 899))) if market == "us" else ("90000" + str(random.randint(10000, 99999)))
    try:
        maestro("tips", market, out, PHONE=phone, WHO="new", REST_ID=rest["id"], DISH=dish, A=a, B=b, C=c, DEFAULT=default)
    finally:
        forget(phone=phone, country=m["cc"])
    maestro("tips", market, out, WHO="saved", REST_ID=rest["id"], DISH=dish, A=a, B=b, C=c, DEFAULT=default)
    results.append(f"tips {market}: No tip, {a}/{b}/{c} (default {default}), Other; before an address (new number) and after")


def options(market: str, out: str) -> None:
    name, dish, option, option2 = OPTIONS[market]
    rid = next(r["id"] for r in api("GET", "/restaurants?limit=100")["items"] if r["name"] == name)
    maestro("options", market, out, REST_ID=rid, DISH=dish, OPTION=option, OPTION2=option2, LOWER=option.lower())
    results.append(f"options {market}: '{dish} · {option}' in the cart, never '· {option.lower()}'")


def offline(market: str, out: str) -> None:
    from web import menu_item, restaurant
    m = MARKET[market]
    rest = restaurant(market)
    dish = menu_item(market, m["dish"])["name"]
    default = TIPS[market][3]
    maestro("offline", market, out, PART="before", REST_ID=rest["id"], DISH=dish, DEFAULT=default)
    subprocess.run(["docker", "stop", CORE], check=True, capture_output=True)
    try:
        maestro("offline", market, out, PART="down", REST_ID=rest["id"], DISH=dish, DEFAULT=default)
    finally:
        subprocess.run(["docker", "start", CORE], check=True, capture_output=True)
        for _ in range(60):
            try:
                if api("GET", "/markets/directory", raw=True)[0] == 200:
                    break
            except Exception:  # noqa: BLE001 - still starting
                pass
            time.sleep(2)
    maestro("offline", market, out, PART="back", REST_ID=rest["id"], DISH=dish, DEFAULT=default)
    results.append(f"offline {market}: bar + Pay disabled with core-api stopped; bar gone and Pay back after it started")


PARTS = {"track": track, "cancelled": cancelled, "dispute": dispute, "tips": tips, "options": options, "offline": offline}


def main(market: str, out: str, parts: list[str]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]  (Windows consoles default to cp1252)
    os.makedirs(out, exist_ok=True)
    for name in parts or list(PARTS):
        PARTS[name](market, out)
        print("PASS", results[-1], flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
