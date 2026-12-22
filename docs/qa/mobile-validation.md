# Mobile validation: the standard checklist (Android now; iOS, SaaradhiGo and NivasGo reuse it)

Run it for each Expo app before a release and after any change to layout, fonts, maps, location or keyboard handling.
First round (R58, customer app): `docs/qa/lessons-checklist.md` lists every sister-product bug to re-check.

## 1. Tools (tools/mobile/)

- `r58_matrix.py`: device settings (font scale, display size, dark mode, nav mode, battery saver, GPS, network speed),
  `shot` (real screencap named `app_screen_device_fontscale_market_lang.png` plus an audit), `audit`, `perf`, `gfx`,
  `sheet` (contact sheet of real captures), `strip` (a frame every 2 s, for the tracking map), `route` (play GPX or
  JSON points as emulator GPS). Stdlib + Pillow, no Maestro.
- `r58_customer.py`: signs in with a QA seed phone (OTP 123456) and walks every customer screen: static ones through the
  Expo Router scheme (`bhojango:///account/language`), dynamic ones by tapping through real data. For another app,
  copy it and change the routes and testIDs.
- Setup: `sh tools/mobile/env-profile.sh qa`, `make apk APP=<app>` (x86_64 for emulators, `ARCH=arm64-v8a` for phones;
  25-60 min the first time), Metro on 8081 (`adb reverse`), `sh tools/mobile/metro-host.sh <serial>`, emulators with
  `-gpu swiftshader_indirect`, `settings put secure show_ime_with_hard_keyboard 1` (or the keyboard never shows).
- Devices used in R58: Nexus 5 profile 360x640dp API 29 (3-button nav), Pixel 7 API 34 (punch hole, gesture nav),
  Pixel 7 Pro API 35 (the SDK has no Pixel 8 Pro), a real Moto g31 Android 12 (arm64). Tablets: partner app.

## 2. Rows (pairwise; cover each value where it is most likely to break)

| Row | Where | What to look at |
|---|---|---|
| Every screen, both markets, font 1.0 | Pixel 7 | layout, copy, money, units, phone format |
| Font 1.3 and 2.0, display size large | 360x640 phone | cut-off text, clipped buttons, squeezed titles, fixed-height cards, form below the fold |
| All languages (en, es / en, hi, te, ta, kn, mr, bn) | Pixel 7 font 1.0; hi and ta at 1.3 on the small phone | leftover English, overflow, glyph shaping (zoom into Telugu conjuncts) |
| Real phone | main journeys | speed, GPS, real keyboard, jank |
| Location | emulator `geo fix` | Boise, Hyderabad, outside the area, permission denied, GPS off, "only this time" |
| Keyboard | every form | focused field and primary button above the keyboard, on 3-button and gesture nav |
| Maps | tracking | tiles, pins, route, attribution visible (OSM licence), dark mode, ETA and step updates, marker moves |
| Conditions | each flow | offline then online, slow 3G (`emu network speed gsm`), kill mid-order and reopen, back never loses the cart, notification permission denied |
| Perf | each device | first screen time (`perf`), dropped frames on a long menu (`gfx`), APK size; use a release build for numbers |

## 3. The audit (per screen, from the uiautomator tree)

`small-target` (< 48dp), `no-label` (clickable with no text or content-desc), `placeholder` (lorem, null, undefined,
{{), `raw-error` (stack trace or HTTP words), `clipped`. A clean audit is not a pass: open the PNG and judge it as a picky
user (wrapping, alignment, colour, wording). Contrast (WCAG AA) is checked by eye and with the theme tokens, not by the audit.

## 4. Evidence (never committed; Claude outputs/review/rNN/<app>/)

`raw/` named shots, `contact-sheets/` one per device and market, `recordings/` mp4 of the main journey per market
(`adb shell screenrecord`; use `MSYS_NO_PATHCONV=1` in Git Bash), `tracking_*/` frame strip every 2 s, `before/` and
`after/` for every fix, `conditions/`. Real captures only (PLAYBOOK H1); no real phone numbers or emails in a repo.

## 5. Gotchas

- An ElementTree node with no children is falsy: use `is not None`. `pm clear` then `am start` at once leaves an
  endless splash: wait, `am force-stop`, start. `am start -W` times out behind a long splash: time to first screen instead.
- Two emulators plus a Docker build starve each other: `pm clear` and uiautomator dumps time out. One heavy job at a time.
- Debug builds (Metro) take 20 s to first screen on a Moto g31 and jank 30% in lists: they say nothing about release speed.
- QA's demo simulator places a Hyderabad order for the demo customers every few minutes (orders tab shows it), so
  tracking can be watched without creating data. Boise kitchens are closed at night (Mountain time): no cart or order then.

## 6. The font rule (R59; all three apps, in the theme: packages/mobile-core/src/ui/type.ts)

- **Body text is one fixed size in sp** on every screen and follows the Android font setting (Settings > Display > Font size):
  bodyLg 16, body 15, label 14 (buttons), small 13, caption 12 (uppercase badges only). It is never shrunk to fit.
- **Headings step with the window's shorter side**, chosen once in the theme (`type.h1` etc. read it; no screen picks a size):
  below 360 dp one step smaller, 360-599 dp the base, tablets (>= 600 dp) one step larger.
  display 32 / 36 / 44, h1 24 / 28 / 32, h2 20 / 22 / 26, h3 16 / 17 / 19.
- **Layouts wrap instead of cutting text.** No `adjustsFontSizeToFit`, `minimumFontScale`, `allowFontScaling={false}`, and no
  `numberOfLines` on body text, names, prices or button labels (lint rule `bhojango-native/no-shrink-text` fails the first
  three; a test in packages/mobile-core/test/type.test.ts pins the sizes). `maxFontSizeMultiplier={DENSE_FONT_SCALE}` (1.3)
  is allowed only where a row cannot wrap: tab bars, the side rail and the rider's chart amounts; the offline/test banner caps at 1.5.
  Buttons and bottom bars grow with the text; scroll content leaves room above the bottom bar (`useTabBarSpace`).
- **Tablets use two columns where it helps**: the customer home restaurant list, the partner board and menu detail.
- Check: each main screen at font scale 1.0 and 2.0 on the 360x640 phone, Pixel 7, Pixel 8 Pro and a tablet
  (`r58_matrix.py shot`, then `sheet`): nothing cut, nothing overlapping the bottom bar or the title.

