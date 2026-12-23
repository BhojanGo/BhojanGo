"""R60: the leg list of the screen pipeline (.github/workflows/screen-pipeline.yml), printed as JSON for the workflow matrix.

    python tools/mobile/r60_matrix.py --apps customer,rider,partner --devices small,pixel7,pro,tab,tabp \
        --fonts 1.0,1.3,2.0 --markets us,in --langs en|all [--per-job 1]

One leg = one emulator job: an app on a device at some text sizes for one market and language.
Devices: small 360x640 dp (1080x1920 @480), pixel7 (1080x2400 @420), pro Pixel 8 Pro (1344x2992 @489),
tab tablet landscape (2560x1600 @320), tabp tablet portrait (1600x2560 @320). The tablet runs the partner app only.
Languages besides English run on pixel7 at 1.0 only: te/hi/ta in the India market, es in the US market.
"""
from __future__ import annotations

import argparse
import json

DEVICES = {
    "small": {"w": 1080, "h": 1920, "dpi": 480, "profile": "pixel_6"},
    "pixel7": {"w": 1080, "h": 2400, "dpi": 420, "profile": "pixel_6"},
    "pro": {"w": 1344, "h": 2992, "dpi": 489, "profile": "pixel_6"},
    "tab": {"w": 2560, "h": 1600, "dpi": 320, "profile": "pixel_tablet"},
    "tabp": {"w": 1600, "h": 2560, "dpi": 320, "profile": "pixel_tablet"},
}
PHONE_ONLY = {"customer", "rider"}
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
            if dev in ("tab", "tabp") and app in PHONE_ONLY:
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


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--apps", default="customer,rider,partner")
    p.add_argument("--devices", default="small,pixel7,pro,tab,tabp")
    p.add_argument("--fonts", default="1.0,1.3,2.0")
    p.add_argument("--markets", default="us,in")
    p.add_argument("--langs", default="en", choices=["en", "all"])
    p.add_argument("--per-job", type=int, default=1)
    p.add_argument("--thin", action="store_true", help="Pixel 7 in full; other devices: smallest and largest text size, one market each")
    p.add_argument("--opposite", action="store_true", help="add the phone-set-to-the-other-market legs (each app, Pixel 7-sized)")
    a = p.parse_args()
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()]  # noqa: E731
    print(json.dumps(legs(split(a.apps), split(a.devices), split(a.fonts), split(a.markets), a.langs, a.per_job, a.opposite, a.thin)))


if __name__ == "__main__":
    main()
