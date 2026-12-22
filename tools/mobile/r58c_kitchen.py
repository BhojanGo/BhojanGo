"""R58 part C: stand-in for a kitchen tablet while the delivery partner app is tested on AWS QA.

Polls the owner's orders board (that poll is the tablet's heartbeat: without one the kitchen shows "Not taking
orders right now" and the customer cannot order), then walks each new order accepted -> preparing -> almost ready
-> ready, with the pauses given. It is the API calls the tablet's buttons make; use the real tablet app (apps/partner)
when the tablet is what is being tested.

    python tools/mobile/r58c_kitchen.py boi|hyd [--kitchen NAME] [--ready-after SECONDS] [--minutes N]
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request

CITY = {
    "boi": dict(api="https://api.qa.bhojango.com/api/v1", owner="+12085550900", cc="US"),
    "hyd": dict(api="https://api.qa.in.bhojango.com/api/v1", owner="+919000000900", cc="IN"),
}


def call(c, method, path, token=None, body=None):
    req = urllib.request.Request(c["api"] + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
        return json.loads(raw) if raw else {}
    except Exception as e:  # noqa: BLE001 - a poll that fails is tried again
        return {"_error": str(e)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("city", choices=CITY)
    ap.add_argument("--kitchen", default="")
    ap.add_argument("--ready-after", type=int, default=60)
    ap.add_argument("--minutes", type=int, default=25)
    a = ap.parse_args()
    c = CITY[a.city]
    def sign_in() -> str:
        call(c, "POST", "/auth/send-otp", None, {"phone": c["owner"], "country": c["cc"]})
        return call(c, "POST", "/auth/phone", None, {"phone": c["owner"], "otp": "123456", "country": c["cc"]}).get("access_token", "")

    tok = sign_in()
    mine = call(c, "GET", "/restaurants/mine", tok)
    items = mine["items"] if isinstance(mine, dict) and "items" in mine else mine
    k = next((x for x in items if x["name"] == a.kitchen), items[0])
    rid = k["id"]
    print("kitchen:", k["name"], flush=True)
    seen: dict[str, float] = {}
    stage: dict[str, int] = {}
    end = time.time() + a.minutes * 60
    while time.time() < end:
        board = call(c, "GET", f"/orders/restaurant/{rid}", tok)
        if "_error" in board:  # token expiry: sign in again
            tok = sign_in() or tok  # another sign-in of the same owner (a script placing an order) ends this session
            time.sleep(4)
            continue
        call(c, "GET", f"/restaurants/{rid}/today", tok)
        for o in board.get("items", board if isinstance(board, list) else []):
            oid, st = o["id"], o["status"]
            if st == "placed" and oid not in seen:
                seen[oid] = time.time()
                call(c, "PUT", f"/orders/{oid}/status", tok, {"status": "accepted"})
                print("accepted", oid, flush=True)
            elif oid in seen and st in ("accepted", "preparing", "almost_ready"):
                waited = time.time() - seen[oid]
                for n, (s_, at) in enumerate((("preparing", 5), ("almost_ready", a.ready_after * 0.6), ("ready", a.ready_after))):
                    if waited >= at and stage.get(oid, -1) < n and st != s_:
                        r = call(c, "PUT", f"/orders/{oid}/status", tok, {"status": s_})
                        stage[oid] = n
                        print(s_, oid, "_error" in r, flush=True)
                        break
        time.sleep(4)


if __name__ == "__main__":
    main()
