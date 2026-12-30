"""The demo data the store screenshot flows need on top of seed.py and demo.py (tools/mobile/store-screens.sh).
This machine's stack only (tools/target_guard.py).

    python tools/mobile/store_data.py payouts          last weeks' payout statements (US and India) and payout set-up
    python tools/mobile/store_data.py board <state>    Nawabi Dum Biryani House's board: two orders cooking, two ready
    python tools/mobile/store_data.py week <marker>    this week's deliveries in Boise (payouts and earnings aren't zero)
    python tools/mobile/store_data.py clear <state>    cancel the board's orders (they would be offered to the rider)
    python tools/mobile/store_data.py track            Priya's order on its way, its rider moving; runs until killed
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from target_guard import ensure_safe_api  # noqa: E402
from totp_signin import finish  # noqa: E402

CORE, RT = "http://localhost:8001/api/v1", "http://localhost:8004/api/v1"
PASSWORD, ADMIN_PASSWORD = "BhojanGo123", "BhojanGoAdmin1"
KITCHEN = "Spice Route Kitchen"
BOARD = "Nawabi Dum Biryani House"  # a demo restaurant with months of orders and ratings


def call(url: str, method: str = "GET", token: str | None = None, body: object = None, ok: bool = True):
    headers = {"Content-Type": "application/json", "X-Idempotency-Key": str(uuid.uuid4())}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if method == "GET" else json.dumps(body or {}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method=method, data=data, headers=headers), timeout=40) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        if ok:
            raise SystemExit(f"{method} {url} -> {e.code}: {e.read()[:300]!r}")
        return {"_status": e.code}
    return json.loads(raw) if raw else {}


def login(email: str, password: str = PASSWORD) -> str:
    body = call(f"{CORE}/auth/login", "POST", None, {"email": email, "password": password})
    return finish(lambda path, data: call(f"{CORE}{path}", "POST", None, data), email, body)["access_token"]


def wait(check, what: str, seconds: int = 90):
    end = time.time() + seconds
    while time.time() < end:
        value = check()
        if value:
            return value
        time.sleep(2)
    raise SystemExit(f"timed out waiting for {what}")


def restaurant(name: str) -> dict:
    return next(r for r in call(f"{CORE}/restaurants?limit=100")["items"] if r["name"] == name)


def order(who: str, dishes: list[tuple[str, int]], tip: int = 30, name: str = KITCHEN,
          method: str = "upi") -> tuple[str, str, dict]:
    """A paid order at a restaurant from a customer to their default address: (order id, customer token, restaurant)."""
    customer = login(f"{who}@example.com")
    rest = restaurant(name)
    menu = call(f"{CORE}/restaurants/{rest['id']}/menu")
    by_name = {i["name"]: i["id"] for c in menu["categories"] for i in c["items"]}
    cart = [{"menu_item_id": by_name[name], "quantity": n} for name, n in dishes]
    addresses = call(f"{CORE}/me/addresses", token=customer)
    home = next((a for a in addresses if a.get("is_default")), addresses[0])
    address = {k: home[k] for k in ("street", "city", "state", "country", "lat", "lng")}
    address["zip"] = home["postal_code"]
    quote = call(f"{CORE}/pricing/quote", "POST", customer, {
        "restaurant_id": rest["id"], "items": cart, "tip": tip, "deliver_to": {"lat": home["lat"], "lng": home["lng"]}})
    made = call(f"{CORE}/orders", "POST", customer, {
        "restaurant_id": rest["id"], "items": cart, "payment_method": method, "quote_token": quote["token"],
        "delivery_address": address})
    call(f"{CORE}/payments/initiate", "POST", customer, {"order_id": made["id"], "payment_method_type": method})
    wait(lambda: call(f"{CORE}/orders/{made['id']}", token=customer)["status"] == "placed", "the payment")
    return made["id"], customer, rest


def advance(order_id: str, partner: str, *states: str) -> None:
    for state in states:
        call(f"{CORE}/orders/{order_id}/status", "PUT", partner, {"status": state})


def board(state: Path) -> None:
    partner = login("partner.demo.hyd@example.com")
    cooking = ("accepted", "preparing")
    ids = []
    for who, dishes, states in (
        ("demo2.hyd", [("Egg Biryani", 1), ("Apollo Fish", 1)], cooking),
        ("demo3.hyd", [("Paneer 65", 1), ("Double Ka Meetha", 2)], cooking),
        ("customer2.hyd", [("Apollo Fish", 1), ("Mirchi Ka Salan", 1)], (*cooking, "almost_ready", "ready")),
        ("demo2.hyd", [("Egg Biryani", 2)], (*cooking, "almost_ready", "ready")),
    ):
        order_id, _, _ = order(who, dishes, name=BOARD)
        advance(order_id, partner, *states)
        ids.append(order_id)
    state.write_text(json.dumps(ids))
    print("board:", len(ids), "orders")


def clear(state: Path) -> None:
    ops = login("ops.hyd@example.com", ADMIN_PASSWORD)
    for order_id in json.loads(state.read_text()) if state.exists() else []:
        call(f"{CORE}/orders/{order_id}/cancel", "POST", ops, {"reason": "other", "note": "Store screenshots done"}, ok=False)


def track() -> None:
    """Priya's order, picked up by rider2, who then moves from the restaurant towards her home and stays on the way."""
    order_id, customer, rest = order("customer2.hyd", [("Chicken Dum Biryani", 1), ("Paneer Tikka", 1)])
    partner = login("partner.hyd@example.com")
    rider = login("rider2.hyd@example.com")
    placed = call(f"{CORE}/orders/{order_id}", token=customer)
    start, home = (placed["pickup_lat"], placed["pickup_lng"]), (placed["delivery_lat"], placed["delivery_lng"])
    call(f"{RT}/riders/me/online", "POST", rider, {"lat": start[0], "lng": start[1]})
    advance(order_id, partner, "accepted", "preparing", "almost_ready")

    def fix(at: tuple, with_order: bool = True) -> None:
        body = {"lat": at[0], "lng": at[1], "speed": 6, "heading": 0, "accuracy": 8}
        call(f"{RT}/delivery/driver/location", "POST", rider, body | ({"order_id": order_id} if with_order else {}), ok=False)

    def offered():
        fix(start, False)
        return (call(f"{RT}/riders/me", token=rider).get("offer") or {}).get("order_id")

    offer = wait(offered, "the delivery offer")
    call(f"{RT}/offers/{offer}/accept", "POST", rider)
    fix(start)
    advance(order_id, partner, "ready")
    call(f"{CORE}/orders/{order_id}/status", "PUT", rider, {"status": "picked_up"})
    step = 0
    while True:  # 2 % of the way every 3 s, up to 55 %: still on the way whenever the flow looks
        k = min(step / 50, 0.55)
        fix((start[0] + (home[0] - start[0]) * k, start[1] + (home[1] - start[1]) * k))
        if step == 10:
            print("TRACK READY", flush=True)
        step += 1
        time.sleep(3)
        if step % 100 == 0:
            rider = login("rider2.hyd@example.com")


def week(marker: Path) -> None:
    """Three orders ordered, cooked and delivered now by Boise's demo delivery partner, so Sawtooth's week so far and
    the partner's earnings show real amounts. Once per stack."""
    if marker.exists():
        return
    partner = login("partner.demo.boi@example.com")
    rider = login("rider.demo.boi@example.com")

    def fix(at: tuple, order_id: str | None = None) -> None:
        body = {"lat": at[0], "lng": at[1], "speed": 0, "heading": 0, "accuracy": 8}
        call(f"{RT}/delivery/driver/location", "POST", rider, body | ({"order_id": order_id} if order_id else {}), ok=False)

    for who, dishes, tip in (("demo1.boi", [("Crispy Chicken Sandwich", 2)], 5),
                             ("demo2.boi", [("Mushroom Swiss Burger", 1), ("Huckleberry Shake", 1)], 3),
                             ("demo3.boi", [("Black Bean Burger", 2), ("Onion Rings", 1)], 4)):
        order_id, customer, _ = order(who, dishes, tip, "Sawtooth Smash Burgers", "card")
        placed = call(f"{CORE}/orders/{order_id}", token=customer)
        start, home = (placed["pickup_lat"], placed["pickup_lng"]), (placed["delivery_lat"], placed["delivery_lng"])
        call(f"{RT}/riders/me/online", "POST", rider, {"lat": start[0], "lng": start[1]})
        advance(order_id, partner, "accepted", "preparing", "almost_ready")

        def offered():
            fix(start)
            return (call(f"{RT}/riders/me", token=rider).get("offer") or {}).get("order_id")

        call(f"{RT}/offers/{wait(offered, 'the delivery offer')}/accept", "POST", rider)
        advance(order_id, partner, "ready")
        fix(start, order_id)
        call(f"{CORE}/orders/{order_id}/status", "PUT", rider, {"status": "picked_up"})
        fix(home, order_id)
        pin = wait(lambda: call(f"{CORE}/orders/{order_id}", token=customer).get("pin"), "the delivery PIN")
        call(f"{CORE}/orders/{order_id}/status", "PUT", rider, {"status": "delivered", "proof": {"method": "pin", "pin": pin}})
        print("delivered", who)
    call(f"{RT}/riders/me/offline", "POST", rider)
    marker.write_text("done")


def payouts() -> None:
    admin = login("admin@example.com", ADMIN_PASSWORD)
    for country, partner_email, kitchen in (("US", "partner.demo.boi@example.com", "Sawtooth Smash Burgers"),
                                            ("IN", "partner.hyd@example.com", KITCHEN)):
        finance = login(f"finance.{country.lower()}@example.com", ADMIN_PASSWORD)
        call(f"{CORE}/finance/payout-accounts", "POST", login(partner_email),
             {"payee_type": "restaurant", "restaurant_id": restaurant(kitchen)["id"]}, ok=False)
        weeks = call(f"{CORE}/finance/payout-weeks?country={country}", token=finance)["weeks"]
        for week in reversed(weeks[1:5]):  # oldest first, so balances carry forward in order
            run = call(f"{CORE}/finance/payout-runs", "POST", finance,
                       {"country": country, "period_start": week["start"], "period_end": week["end"]}, ok=False)
            if "id" in run:
                call(f"{CORE}/finance/payout-runs/{run['id']}/approve", "POST", admin, ok=False)
            print("payouts", country, week["start"], run.get("status", run.get("_status")))


if __name__ == "__main__":
    ensure_safe_api(CORE.removesuffix("/api/v1"))
    ensure_safe_api(RT.removesuffix("/api/v1"))
    cmd = sys.argv[1]
    if cmd in ("board", "clear", "week"):
        {"board": board, "clear": clear, "week": week}[cmd](Path(sys.argv[2]))
    else:
        {"payouts": payouts, "track": track}[cmd]()
