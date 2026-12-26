"""R60: the leg list of the screen pipeline (.github/workflows/screen-pipeline.yml), printed as JSON for the workflow matrix.

    python tools/mobile/r60_matrix.py --apps customer,rider,partner --devices small,pixel7,pro,tab,tabp \
        --fonts 1.0,1.3,2.0 --markets us,in --langs en|all [--per-job 1]

One leg = an app on a device at some text sizes for one market and language. R61 speed (--jobs N): the legs are packed into about N
emulator jobs (pack()), each booting ONE emulator and walking several legs on it one after another (screen size, density, text size,
locale, time zone and GPS are all set at run time), balanced by their expected minutes. Every leg is kept; only the boots are shared.
Devices: small 360x640 dp (1080x1920 @480), pixel7 (1080x2400 @420), pro Pixel 8 Pro (1344x2992 @489),
R66: every app on every device, the screen classes all covered: fold an open foldable upright (1840x2208 @420 = 701x841 dp,
medium), foldl the same on its side (841x701 dp, expanded), tab8 an 8" tablet upright (1200x1920 @280 = 686x1097 dp, medium),
tab8l on its side (1097x686 dp, expanded), tab an 11" tablet on its side (2560x1600 @320 = 1280x800 dp, expanded), tabp upright
(800x1280 dp, medium). Phones stay upright (the apps lock them); tablets and foldables turn.
Languages besides English run on pixel7 at 1.0 only: te/hi/ta in the India market, es in the US market.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

DEVICES = {
    "small": {"w": 1080, "h": 1920, "dpi": 480, "profile": "pixel_6"},
    "pixel7": {"w": 1080, "h": 2400, "dpi": 420, "profile": "pixel_6"},
    "pro": {"w": 1344, "h": 2992, "dpi": 489, "profile": "pixel_6"},
    "fold": {"w": 1840, "h": 2208, "dpi": 420, "profile": "pixel_tablet"},
    "foldl": {"w": 2208, "h": 1840, "dpi": 420, "profile": "pixel_tablet"},
    "tab8": {"w": 1200, "h": 1920, "dpi": 280, "profile": "pixel_tablet"},
    "tab8l": {"w": 1920, "h": 1200, "dpi": 280, "profile": "pixel_tablet"},
    "tab": {"w": 2560, "h": 1600, "dpi": 320, "profile": "pixel_tablet"},
    "tabp": {"w": 1600, "h": 2560, "dpi": 320, "profile": "pixel_tablet"},
}
ALL_DEVICES = ",".join(DEVICES)
PHONE_ONLY: set[str] = set()  # R66: every app adapts to tablets and foldables


def window_class(dev: str) -> str:
    """The Material window class of a device's window width in dp (compact < 600, medium < 840, expanded)."""
    d = DEVICES[dev.removesuffix("opp")]
    w = d["w"] * 160 / d["dpi"]
    return "expanded" if w >= 840 else "medium" if w >= 600 else "compact"
LANGS = {"te": "in", "hi": "in", "ta": "in", "es": "us"}


# R60/R61: the screens of an opposite-device leg (a phone set to the other market): where the market shows (currency, payment
# methods, country, city) and every kind of session (signed in, applicant). capture_check.OWN_MARKET lists what they must show.
OPPOSITE_SCREENS = {
    "customer": "home,account,account-payments,account-language,account-address,bag,checkout,tracking-placed,out-of-area,where",
    "rider": "drive,earnings,payouts,account,documents,onboarding-account",
    "partner": "orders,menu,payouts,account,help,apply",
}


def legs(apps, devices, fonts, markets, langs, per_job=1, opposite=False, thin=False):
    """thin (R61, to fit the full set in an hour): Pixel 7 runs every text size in every market; the other devices run the smallest and
    largest text size in ONE market each (alternating, so every market meets every device class somewhere). Layout does not depend on
    the market; wording and data are fully covered on Pixel 7."""
    out = []
    for app in apps:
        for di, dev in enumerate(devices):
            if DEVICES[dev]["profile"] == "pixel_tablet" and app in PHONE_ONLY:
                continue
            thin_dev = thin and dev != "pixel7"
            dfonts = sorted({fonts[0], fonts[-1]}, key=fonts.index) if thin_dev else fonts
            dmarkets = [markets[di % len(markets)]] if thin_dev else markets
            groups = [dfonts[i:i + per_job] for i in range(0, len(dfonts), per_job)]
            for market in dmarkets:
                for g in groups:
                    out.append(dict(app=app, device=dev, market=market, lang="en", fonts=",".join(g), **{k: DEVICES[dev][k] for k in ("w", "h", "dpi", "profile")}))
    if opposite:  # R60: the market follows the account, not the phone: an emulator set to the OTHER market's locale, time zone and GPS
        for app in (a for a in apps if a in OPPOSITE_SCREENS):
            for market in markets:
                out.append(dict(app=app, device="pixel7opp", market=market, lang="en", fonts="1.0", opposite="1", screens=OPPOSITE_SCREENS[app],
                                **{k: DEVICES["pixel7"][k] for k in ("w", "h", "dpi", "profile")}))
    if langs == "all":
        for app in apps:
            for lang, market in LANGS.items():
                if market in markets:
                    out.append(dict(app=app, device="pixel7", market=market, lang=lang, fonts="1.0", **{k: DEVICES["pixel7"][k] for k in ("w", "h", "dpi", "profile")}))
    for leg in out:
        leg.setdefault("opposite", "0")
        leg.setdefault("screens", "-")
    for i, leg in enumerate(out):
        leg["name"] = f"{leg['app']}-{leg['device']}-{leg['market']}-{leg['lang']}-f{leg['fonts'].replace(',', '_')}"
    return out


SCREENS = {app: v["screens"] for app, v in json.loads((Path(__file__).parent / "screens.json").read_text(encoding="utf-8"))["apps"].items()}
PASS_S, SCREEN_S = 75, 17  # a pass's clean start and sign-in, then each screen (link, checks, scroll end); R66 measured 11-15 min a
# customer pass of 37 screens (every pane scrolled, the keyboard focus pictures), up from R61's 11 s a screen


def cost(leg: dict) -> float:
    """Expected seconds of one leg: per text size, the pass's start and sign-in plus its screens (the tablet's bigger pictures: x1.25)."""
    n = len(leg["screens"].split(",")) if leg["screens"] != "-" else len(SCREENS[leg["app"]])
    per = PASS_S + SCREEN_S * n
    return per * len(leg["fonts"].split(",")) * (1.2 if leg["profile"] == "pixel_tablet" else 1.0)


def pack(all_legs: list[dict], jobs: int) -> list[dict]:
    """About `jobs` emulator jobs. A job runs one app (it installs one APK) on one emulator profile (phone or tablet); the legs are
    split into one-text-size units, the jobs of each app and profile get their share of the total minutes, and the units go to the
    least loaded job first (longest first). Units of the same leg that land in one job run as one leg again (one r59e_run call)."""
    units = [dict(leg, fonts=f) for leg in all_legs for f in leg["fonts"].split(",")]
    groups: dict = {}
    for u in units:
        groups.setdefault((u["app"], u["profile"]), []).append(u)
    def lpt(us, n):
        bins = [[0.0, []] for _ in range(n)]
        for u in sorted(us, key=cost, reverse=True):
            b = min(bins, key=lambda x: x[0])
            b[0] += cost(u)
            b[1].append(u)
        return bins

    share = {g: 1 for g in groups}
    while sum(share.values()) < jobs:  # one more job for the app and profile whose longest job is the longest, while that helps
        g = max((g for g in groups if share[g] < len(groups[g])), key=lambda g: max(b[0] for b in lpt(groups[g], share[g])), default=None)
        if g is None:
            break
        share[g] += 1
    out = []
    for (app, profile), us in groups.items():
        bins = lpt(us, share[(app, profile)])
        kind = "tablet" if profile == "pixel_tablet" else "phone"
        for i, (load, members) in enumerate(sorted(bins, key=lambda x: -x[0]), 1):
            legs_ = {}
            for u in members:  # back to legs: the same device, market, language and side share one call
                k = (u["device"], u["market"], u["lang"], u["opposite"], u["screens"])
                if k in legs_:
                    legs_[k]["fonts"] += "," + u["fonts"]
                else:
                    legs_[k] = {x: u[x] for x in ("device", "market", "lang", "fonts", "opposite", "screens", "w", "h", "dpi", "name")}
            for lg in legs_.values():
                lg["fonts"] = ",".join(sorted(lg["fonts"].split(","), key=float))
            out.append({"app": app, "profile": profile, "name": f"{app}-{kind}-{i}", "minutes": math.ceil(load / 60),
                        "legs": sorted(legs_.values(), key=lambda lg: (lg["device"], lg["market"], lg["lang"]))})
    return sorted(out, key=lambda j: -j["minutes"])


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--apps", default="customer,rider,partner")
    p.add_argument("--devices", default=ALL_DEVICES)
    p.add_argument("--fonts", default="1.0,1.3,2.0")
    p.add_argument("--markets", default="us,in")
    p.add_argument("--langs", default="en", choices=["en", "all"])
    p.add_argument("--per-job", type=int, default=1)
    p.add_argument("--thin", action="store_true", help="Pixel 7 in full; other devices: smallest and largest text size, one market each")
    p.add_argument("--opposite", action="store_true", help="add the phone-set-to-the-other-market legs (each app, Pixel 7-sized)")
    p.add_argument("--jobs", type=int, default=0, help="R61: pack the legs into about this many emulator jobs (0: one job per leg, the R60 way)")
    a = p.parse_args()
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()]  # noqa: E731
    ls = legs(split(a.apps), split(a.devices), split(a.fonts), split(a.markets), a.langs, a.per_job, a.opposite, a.thin)
    print(json.dumps(pack(ls, a.jobs) if a.jobs else ls))


if __name__ == "__main__":
    main()
