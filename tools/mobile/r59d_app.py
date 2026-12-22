"""R59 part D: partner and rider app screens at a font scale, for the font-rule before/after shots.

    python tools/mobile/r59d_app.py -s <serial> --app partner|rider --device pixel7 --font 2.0 --out <dir> [--sign-in]

Signs in with a QA seed phone (code 123456; US owner 2085550900, rider 2085550291... see PHONES), then taps each tab/rail
item (testIDs rail-<key> in the partner app, tab-<name> in the rider app) and takes a real capture of each. Real
captures only: nothing composed. Builds on r58_matrix.py (shot = screencap + audit).
"""
from __future__ import annotations

import argparse
import time

import r58_matrix as m

APPS = {
    "partner": dict(pkg="com.bhojango.partner", phone="2085550900", cc="US", landing=r"^(rail-orders|rail-menu|kitchens-screen)$",
                    tabs=["rail-orders", "rail-menu", "rail-payouts", "rail-help"]),
    "rider": dict(pkg="com.bhojango.rider", phone="2085550291", cc="US", landing=r"^(tab-drive|tab-earnings)$",
                  tabs=["tab-drive", "tab-earnings", "tab-account"]),
}


def say(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("-s", required=True)
    p.add_argument("--app", required=True, choices=APPS)
    p.add_argument("--device", default="dev")
    p.add_argument("--font", default="1.0")
    p.add_argument("--market", default="us")
    p.add_argument("--lang", default="en")
    p.add_argument("--out", required=True)
    p.add_argument("--sign-in", action="store_true")
    p.add_argument("--phone")
    a = p.parse_args()
    S, cfg = a.s, APPS[a.app]
    pkg = cfg["pkg"]

    def shot(screen: str) -> None:
        class A:
            s, app, device, font, market, lang, out = S, a.app, a.device, a.font, a.market, a.lang, a.out
        A.screen = screen
        m.cmd_shot(A)

    if a.sign_in:
        m.sh(S, f"pm clear {pkg}")
        time.sleep(6)
        m.sh(S, f"am force-stop {pkg}")
        for perm in ("ACCESS_FINE_LOCATION", "POST_NOTIFICATIONS"):
            m.sh(S, f"pm grant {pkg} android.permission.{perm}")
        m.sh(S, f"am start -n {pkg}/.MainActivity")
        if m.wait_for(S, rid="^(sign-in-screen|phone|sign-in-title)$", seconds=240) is None:
            say("sign-in screen never showed")
            return
        time.sleep(3)
        shot("signin")
        if m.find(m.dump(S), rid="^way-phone$") is not None:  # the partner app opens on Email
            m.tap(S, rid="^way-phone$", wait=4)
            time.sleep(1.5)
        for _ in range(6):
            if m.find(m.dump(S), rid="^phone$") is not None:
                break
            m.swipe_up(S, .5)
            time.sleep(1)
        shot("signin-form")
        for _ in range(6):
            if m.find(m.dump(S), rid=f"phone-country-{cfg['cc']}$") is not None:
                break
            m.tap(S, rid="phone-country-", wait=2)
            time.sleep(1)
        if not m.type_into(S, "^phone$", a.phone or cfg["phone"]):
            say("phone digits did not take")
            return
        m.tap(S, rid="^send-code$", wait=5)
        if m.wait_for(S, rid="^(code|verify|code-screen)$", seconds=75) is None:
            say("code screen never showed")
            return
        time.sleep(2)
        shot("code")
        for ch in "123456":
            m.sh(S, f"input text {ch}")
            time.sleep(0.25)
        if m.wait_for(S, rid=cfg["landing"], seconds=120) is None:
            say("never landed")
            shot("not-landed")
            return
        say("signed in")
        time.sleep(3)
    else:
        m.sh(S, f"am force-stop {pkg}")
        m.sh(S, f"am start -n {pkg}/.MainActivity")
        m.wait_for(S, rid=cfg["landing"], seconds=200)
        time.sleep(4)
    if a.app == "partner" and m.find(m.dump(S), rid="^kitchens-screen$") is not None:  # an owner with several kitchens picks one
        shot("kitchens")
        m.tap(S, rid="^kitchen-[0-9a-f-]{8,}$", nth=1, wait=6)
        m.wait_for(S, rid="^rail-orders$", seconds=60)
        time.sleep(4)
    for tab in cfg["tabs"]:
        if m.tap(S, rid=f"^{tab}$", wait=6):
            time.sleep(4)
            shot(tab.split("-", 1)[1])
        else:
            say("no", tab)


if __name__ == "__main__":
    main()
