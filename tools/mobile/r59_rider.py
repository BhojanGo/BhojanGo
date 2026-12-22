"""R59 rider-app driver on top of r58_matrix.py: sign in the demo rider (QA seed phone, OTP 123456), go online, play a GPX drive.

    python tools/mobile/r59_rider.py signin -s SERIAL --market hyd|boi [--pkg com.bhojango.rider]
    python tools/mobile/r59_rider.py online -s SERIAL            taps Go online (and Allow on the disclosure, if shown)
    python tools/mobile/r59_rider.py drive  -s SERIAL FILE       play GPX or JSON points, one per second: emulator `geo fix`, or
                                                                  a real phone through `cmd location providers` test provider (--real)
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import r58_matrix as m  # noqa: E402

PHONES = {"hyd": ("9000000250", "IN"), "boi": ("2085550250", "US")}


def say(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def signin(S: str, market: str, pkg: str) -> bool:
    phone, cc = PHONES[market]
    m.sh(S, f"am force-stop {pkg}")
    m.sh(S, f"am start -n {pkg}/.MainActivity")
    if m.wait_for(S, rid="^sign-in-screen$", seconds=60) is None:
        say("no sign-in screen (already signed in?)")
        return False
    for _ in range(6):
        if m.find(m.dump(S), rid=f"phone-country-{cc}$") is not None:
            break
        m.tap(S, rid="phone-country-", wait=2)
        time.sleep(1)
    if not m.type_into(S, "^phone$", phone):
        say("phone digits did not take")
        return False
    m.tap(S, rid="^send-code$", wait=5)
    if m.wait_for(S, text="6-digit", seconds=60) is None:
        say("code screen never showed")
        return False
    time.sleep(1.5)
    for ch in "123456":
        m.sh(S, f"input text {ch}")
        time.sleep(0.25)
    return m.wait_for(S, rid="^(go-online|go-offline|drive-panel)$", seconds=90) is not None


def online(S: str) -> bool:
    if m.find(m.dump(S), rid="^go-online$") is None:
        return m.find(m.dump(S), rid="^go-offline$") is not None
    m.tap(S, rid="^go-online$", wait=5)
    return m.wait_for(S, rid="^go-offline$", seconds=40) is not None


def points(file: str):
    txt = Path(file).read_text(encoding="utf-8")
    if file.endswith(".gpx"):
        return [(float(a), float(b)) for a, b in re.findall(r'lat="([-\d.]+)"\s+lon="([-\d.]+)"', txt)]
    import json
    return [tuple(p) for p in json.loads(txt)]


def drive(S: str, file: str, real: bool, every: float, start: int, count: int) -> None:
    pts = points(file)[start:start + count]
    if real:
        m.sh(S, "appops set com.android.shell android:mock_location allow; cmd location providers remove-test-provider gps; cmd location providers add-test-provider gps")
        m.sh(S, "cmd location providers set-test-provider-enabled gps true")
    t0 = time.time()
    for i, (lat, lng) in enumerate(pts):
        if real:
            m.sh(S, f"cmd location providers set-test-provider-location gps --location {lat},{lng} --accuracy 5")
        else:
            m.adb(S, "emu", "geo", "fix", str(lng), str(lat))
        wait = t0 + (i + 1) * every - time.time()
        if wait > 0:
            time.sleep(wait)
        if i % 60 == 0:
            say(f"fix {start + i}/{start + len(pts)} {lat:.5f},{lng:.5f}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    for name in ("signin", "online", "drive"):
        x = sp.add_parser(name)
        x.add_argument("-s", required=True)
        x.add_argument("--pkg", default="com.bhojango.rider")
        if name == "signin":
            x.add_argument("--market", choices=PHONES, default="hyd")
        if name == "drive":
            x.add_argument("file")
            x.add_argument("--real", action="store_true")
            x.add_argument("--every", type=float, default=1.0)
            x.add_argument("--start", type=int, default=0)
            x.add_argument("--count", type=int, default=100000)
    a = p.parse_args()
    if a.cmd == "signin":
        say("signed in" if signin(a.s, a.market, a.pkg) else "sign-in failed")
    elif a.cmd == "online":
        say("online" if online(a.s) else "not online")
    else:
        drive(a.s, a.file, a.real, a.every, a.start, a.count)


if __name__ == "__main__":
    main()
