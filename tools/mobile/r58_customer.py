"""R58 customer-app walk on top of r58_matrix.py: sign in (QA seed phone, OTP 123456) and capture every screen.

    python tools/mobile/r58_customer.py -s <serial> --device pixel7 --font 1.0 --market us --lang en --out <dir>
        [--sign-in] [--pick-lang <native name>] [--screens home,search,...]   (default: all)

Static screens open through the app's own links (bhojango:///route, the Expo Router scheme), the dynamic ones
(kitchen, dish, bag, tracking) by tapping through real data, so every shot is the running app on QA.
Seed phones: US 2085550101 (Boise), IN 9000000101 (Hyderabad); the code is always 123456 on QA seeds.
Nothing is written to QA except what a read-only browse does; the bag is local to the phone.
Gotchas learnt the hard way: an xml Element with no children is falsy (use `is not None`); `pm clear` then an
immediate `am start` leaves the app on a splash for ever (wait, force-stop, then start); a cold start after
pm clear takes 30-90 s on a debug build.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import r58_matrix as m

PKG = "com.bhojango.app"
PHONES = {"us": ("2085550101", "US"), "in": ("9000000101", "IN"), "us-demo": ("2085550301", "US"), "in-demo": ("9000000301", "IN"),
          # R59: a QA login is one session: a second sign-in of the same phone ends the first (another agent, the real phone).
          # These two are this tool's own, so a run on an emulator is never signed out by someone else.
          "us2": ("2085550102", "US"), "in2": ("9000000102", "IN")}
STATIC = ["home", "search", "orders", "account", "account/addresses", "account/address", "account/language",
          "account/notifications", "account/payments", "account/privacy", "favourites", "gallery", "where"]


def say(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def link(S: str, route: str, wait: float = 3.5) -> None:
    m.sh(S, f'am start -a android.intent.action.VIEW -d "bhojango:///{route}" {PKG}')
    time.sleep(wait)


def sign_in(S: str, market: str, snap=None) -> bool:
    phone, cc = PHONES[market]
    m.sh(S, f"pm clear {PKG}")
    time.sleep(6)
    m.sh(S, f"am force-stop {PKG}")
    for p in ("ACCESS_FINE_LOCATION", "POST_NOTIFICATIONS"):
        m.sh(S, f"pm grant {PKG} android.permission.{p}")
    m.sh(S, f"am start -n {PKG}/.MainActivity")
    if m.wait_for(S, rid="^(sign-in-screen|phone)$", seconds=200) is None:
        say("sign-in: screen never showed")
        return False
    time.sleep(3)
    if snap:
        snap("signin")  # the first screen as it opens (at a large font the form can be below the fold)
    for _ in range(6):  # at font 1.3/2.0 the phone field is off screen: scroll to it
        if m.find(m.dump(S), rid="^phone$") is not None:
            break
        m.swipe_up(S, .5)
        time.sleep(1)
    if snap:
        snap("signin-form")
    say("sign-in: form up")
    for _ in range(6):  # step the country box to the market's
        if m.find(m.dump(S), rid=f"phone-country-{cc}$") is not None:
            break
        m.tap(S, rid="phone-country-", wait=2)
        time.sleep(1)
    if not m.type_into(S, "^phone$", phone):
        say("sign-in: phone digits did not take")
        return False
    m.tap(S, text="^Send code$", wait=5)
    if m.wait_for(S, text="6-digit", seconds=75) is None:
        say("sign-in: code screen never showed")
        return False
    say("sign-in: code screen")
    time.sleep(1.5)
    for ch in "123456":
        m.sh(S, f"input text {ch}")
        time.sleep(0.25)
    ok = m.wait_for(S, rid="^(home|name-screen|where.*)$", seconds=90) is not None
    say("sign-in: landed" if ok else "sign-in: never landed")
    return ok


def run(a) -> None:
    S = a.s
    out = Path(a.out)

    def shot(screen: str) -> None:
        class A:  # the shot command's arguments
            s, app, device, font, market, lang = S, "customer", a.device, a.font, a.market, a.lang
        A.screen = screen.replace("/", "-")
        A.out = str(out)
        m.cmd_shot(A)

    if a.sign_in and not sign_in(S, a.market, shot):
        print("SIGN-IN FAILED")
        shot("signin-failed")
        return
    if a.pick_lang:
        link(S, "account/language", 4)
        m.tap(S, text=f"^{a.pick_lang}$", wait=8)
        time.sleep(4)
    wanted = a.screens.split(",") if a.screens else None
    todo = lambda n: wanted is None or n in wanted  # noqa: E731
    if todo("name") and m.find(m.dump(S), rid="name-screen") is not None:
        shot("name")
        m.tap(S, rid="name-skip")
        time.sleep(3)
    for r in STATIC:
        if todo(r):
            link(S, r)
            shot(r)
    if todo("restaurant") or todo("item") or todo("bag"):
        link(S, "home", 6)
        m.wait_for(S, rid="^home$", seconds=60)  # R59D: a tap before the first render crashes a release build
        time.sleep(3)
        for _ in range(16):  # R59D: at font 2.0 a card is far down the list
            if m.find(m.dump(S), rid="kitchen-card-") is not None:
                break
            m.swipe_up(S)
            time.sleep(1)
        if todo("home-scrolled"):
            shot("home-scrolled")
        if m.tap(S, rid="kitchen-card-", wait=3):
            time.sleep(4)
            shot("restaurant")
            for _ in range(10):  # R59D: at font 2.0 the first dish is further down
                if m.find(m.dump(S), rid=r"^dish-[0-9a-f-]{8,}$") is not None:
                    break
                m.swipe_up(S, .35)
            time.sleep(1)
            if m.tap(S, rid=r"^dish-[0-9a-f-]{8,}$", wait=3):
                time.sleep(3)
                shot("item")
                for _ in range(6):
                    if m.find(m.dump(S), rid="^add-to-bag$") is not None:
                        break
                    m.swipe_up(S, .35)
                if m.tap(S, rid="^add-to-bag$", wait=3):
                    time.sleep(2)
                    link(S, "bag")
                    shot("bag")
    if todo("tracking") and m.tap(S, rid="active-order", wait=2):
        time.sleep(6)
        shot("tracking")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("-s", required=True)
    p.add_argument("--device", default="dev")
    p.add_argument("--font", default="1.0")
    p.add_argument("--market", default="us", choices=list(PHONES))
    p.add_argument("--lang", default="en")
    p.add_argument("--out", required=True)
    p.add_argument("--sign-in", action="store_true")
    p.add_argument("--screens")
    p.add_argument("--pick-lang", help="native name on the language screen (Hindi, Telugu, Espanol ...) to switch to first")
    run(p.parse_args())


if __name__ == "__main__":
    main()
