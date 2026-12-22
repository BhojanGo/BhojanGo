"""R59: watch a delivery partner's position as the SERVER has it (what the customer's map is fed from).

    python tools/mobile/r59_track.py hyd|boi --seconds 1800 --every 2 --out FILE.csv

Signs in the seeded demo rider (QA fixed code), polls GET /riders/me on realtime every --every seconds and writes
poll time, the server's fix time, lat, lng, status. Prints counts and the longest gap only (no tokens, no phones).
"""
from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.request

M = {
    "hyd": dict(api="https://api.qa.in.bhojango.com/api/v1", rt="https://rt.qa.in.bhojango.com", phone="+919000000250", cc="IN"),
    "boi": dict(api="https://api.qa.bhojango.com/api/v1", rt="https://rt.qa.bhojango.com", phone="+12085550250", cc="US"),
}


def call(url: str, method="GET", token=None, body=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def login(c) -> str:
    call(c["api"] + "/auth/send-otp", "POST", None, {"phone": c["phone"], "country": c["cc"]})
    return call(c["api"] + "/auth/phone", "POST", None, {"phone": c["phone"], "otp": "123456", "country": c["cc"]})["access_token"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("market", choices=M)
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--every", type=float, default=2)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    c = M[a.market]
    token = login(c)
    t0 = time.time()
    rows, fixes = [], []
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["poll_at", "fix_at", "lat", "lng", "status"])
        while time.time() - t0 < a.seconds:
            try:
                me = call(c["rt"] + "/api/v1/riders/me", token=token)
            except Exception as e:  # noqa: BLE001
                if getattr(e, "code", None) == 401:
                    token = login(c)
                continue
            loc = me.get("location") or {}
            row = [time.strftime("%H:%M:%S"), loc.get("timestamp", ""), loc.get("lat", ""), loc.get("lng", ""), (me.get("state") or {}).get("status", "")]
            w.writerow(row)
            f.flush()
            if loc.get("timestamp") and (not fixes or fixes[-1] != loc["timestamp"]):
                fixes.append(loc["timestamp"])
            time.sleep(a.every)
    from datetime import datetime
    ts = [datetime.fromisoformat(x) for x in fixes]
    gaps = [(b - a_).total_seconds() for a_, b in zip(ts, ts[1:])]
    print(f"{len(fixes)} distinct server fixes in {a.seconds}s; longest gap {max(gaps) if gaps else None}s; first {fixes[:1]} last {fixes[-1:]}")


if __name__ == "__main__":
    main()
