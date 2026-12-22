"""R59 part D: a delivery partner stand-in for the tracking frame strips (it is the API calls the rider app makes).

    python tools/mobile/r59d_rider.py boi|hyd [--wait 300] [--drive 40]

Seeded rider (QA fixed code, onboarding complete) goes online near the city's customer, waits for an offer, accepts,
drives to the kitchen sending a GPS fix every 2 s ("Partner on the way to restaurant"), waits for ready, picks up
and drives to the customer ("Arriving now" at the end), then delivers with the customer's PIN. Prints stages only.
Needs a kitchen stand-in (r58c_kitchen.py) so the order reaches ready. Never prints tokens or phones.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request

C = {
    "boi": dict(api="https://api.qa.bhojango.com/api/v1", rt="https://rt.qa.bhojango.com", phone="+12085550201", cc="US", cust="+12085550101",
                geo=(43.6180, -116.2050)),
    "hyd": dict(api="https://api.qa.in.bhojango.com/api/v1", rt="https://rt.qa.in.bhojango.com", phone="+919000000201", cc="IN", cust="+919000000101",
                geo=(17.4350, 78.4100)),
}


def call(url, method="GET", token=None, body=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def login(c, phone):
    call(c["api"] + "/auth/send-otp", "POST", None, {"phone": phone, "country": c["cc"]})
    return call(c["api"] + "/auth/phone", "POST", None, {"phone": phone, "otp": "123456", "country": c["cc"]})["access_token"]


def say(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def drive(c, tok, order, a, b, seconds):
    """Straight-line fixes from a to b every 2 s."""
    steps = max(1, int(seconds / 2))
    for i in range(steps + 1):
        k = i / steps
        try:
            call(c["rt"] + "/api/v1/delivery/driver/location", "POST", tok,
                 {"lat": a[0] + (b[0] - a[0]) * k, "lng": a[1] + (b[1] - a[1]) * k, "order_id": order, "speed": 8, "heading": 0, "accuracy": 8})
        except Exception as e:  # noqa: BLE001
            say("fix failed", str(e)[:60])
        time.sleep(2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("city", choices=C)
    ap.add_argument("--wait", type=int, default=300)
    ap.add_argument("--drive", type=int, default=40, help="seconds for each leg")
    a = ap.parse_args()
    c = C[a.city]
    tok = login(c, c["phone"])
    ctok = login(c, c["cust"])
    start = c["geo"]
    call(c["rt"] + "/api/v1/riders/me/online", "POST", tok, {"lat": start[0], "lng": start[1]})
    say("online")
    deadline = time.time() + a.wait
    order = None
    while time.time() < deadline and not order:
        try:
            call(c["rt"] + "/api/v1/delivery/driver/location", "POST", tok, {"lat": start[0], "lng": start[1], "speed": 0, "heading": 0, "accuracy": 8})
            offer = call(c["rt"] + "/api/v1/riders/me", "GET", tok).get("offer")
        except Exception as e:  # noqa: BLE001
            say("poll failed", str(e)[:60])
            offer = None
        if offer:
            order = offer["order_id"]
            call(c["rt"] + f"/api/v1/offers/{order}/accept", "POST", tok)
            say("accepted an offer")
        else:
            time.sleep(2)
    if not order:
        say("no offer")
        sys.exit(1)
    info = call(c["rt"] + "/api/v1/delivery/driver/active-order", "GET", tok)["order"] or {}
    pickup, dropoff = tuple(info.get("pickup") or start), tuple(info.get("dropoff") or start)
    say("driving to the restaurant")
    # start about 1 km away, arrive at the kitchen
    far = (pickup[0] + 0.009, pickup[1] + 0.009)
    drive(c, tok, order, far, pickup, a.drive)
    say("at the restaurant, waiting for ready")
    for _ in range(120):
        st = call(c["api"] + f"/orders/{order}", "GET", tok).get("status")
        if st in ("ready", "picked_up", "delivered"):
            break
        call(c["rt"] + "/api/v1/delivery/driver/location", "POST", tok, {"lat": pickup[0], "lng": pickup[1], "order_id": order, "speed": 0, "heading": 0, "accuracy": 8})
        time.sleep(2)
    say("status", st)
    call(c["api"] + f"/orders/{order}/status", "PUT", tok, {"status": "picked_up"})
    say("picked up; driving to the customer")
    drive(c, tok, order, pickup, dropoff, a.drive)
    pin = call(c["api"] + f"/orders/{order}", "GET", ctok).get("pin")
    call(c["api"] + f"/orders/{order}/status", "PUT", tok, {"status": "delivered", "proof": {"method": "pin", "pin": pin}})
    say("delivered")


if __name__ == "__main__":
    main()
