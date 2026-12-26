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

## 6. The type scale and the responsive system (R66; all three apps: packages/mobile-core/src/ui/type.ts, responsive.ts, layout.tsx)

Every size grows with the screen: `min` on a 360 dp screen, `max` from 840 dp, linear between (the window's shorter side;
type in 0.5 dp steps), on top of the phone's text-size setting. `type.<role>` is the only way to a font size (lint
`bhojango-native/no-raw-font-size`); `space[n]`, `touch.*` and `size.*` the only way to spacing, tap targets, widths and
heights (lint `no-raw-spacing`, `no-raw-size`).

| Role (`type.*`) | Use | 360 dp → 840 dp+ | Weight | Cap on the Android text-size setting |
|---|---|---|---|---|
| `display`, `h1` | Page title | 22 → 30 | bold | 1.3x |
| `h2` | Section heading | 18 → 24 | semibold | 1.3x |
| `h3` | Card title | 16 → 20 | semibold | 1.3x |
| `body` / `bodyLg` | Body | 15 → 17 / 15.5 → 18 | regular | 2.0x |
| `label`, `small` | Secondary, price (`label` is the semibold one: buttons, chips) | 14 → 16 | semibold / regular | 2.0x |
| `caption` | Caption, uppercase badges | 12 → 14 | bold | 1.5x |

- **Spacing** `space[1..12]` = 4 8 12 16 20 24 32 48 at 360 dp, 1.5x from 840 dp (card padding 16 → 24, screen edge 20 → 30).
  **Tap targets** `touch.min/primary/rider` 48/56/64 → 56/64/72. **Sizes** `size.*` (icons, thumbnails, pictures, maps, panes, a
  form's measure) each with its own range in `SIZE_RANGE`.
- **Screen classes** (Material, from the window's width, live): compact < 600 dp one column; medium 600–839 dp wider cards and
  two-column grids (`Grid`); expanded ≥ 840 dp two panes, list + detail (`Panes`): restaurant list + menu, menu + cart, orders +
  order detail, rider map + offer card, the kitchen board. Forms and text pages keep a measure (`Content`). Phones lock upright;
  tablets and open foldables turn (`useOrientationLock`).
- **The pipeline** walks small phone, Pixel 7, Pixel 8 Pro, an open foldable and an 8" and an 11" tablet, both orientations, for
  every app; the screen-class check (tools/mobile/r66_classes.py) fails an expanded screen with one stretched phone column and
  any medium/expanded screen whose text renders no larger than on the small phone. Side-by-side sheets (small | Pixel 8 Pro |
  tablet): `side/` in the screens artifact.
- **Caps** are `maxFontSizeMultiplier`, applied by the one `Text` (`@bhojango/mobile-core`, `src/ui/text.tsx`) from the size in
  its style: headings and titles 1.3, body and secondary 2.0. **Buttons, chips, segmented controls, the tab bar and the
  search hint** pass `CONTROL_FONT_SCALE` (1.5; `DENSE_FONT_SCALE` is the same number). Never `allowFontScaling={false}`.
- **Lint**: `no-native-text` (import `Text` from `@bhojango/mobile-core`, never `react-native`; a `Text` that is not nested in
  another needs a `style`, i.e. a role), `no-raw-font-size` (nothing under 12), `no-shrink-text` (no `adjustsFontSizeToFit`,
  `minimumFontScale`). Text wraps instead of shrinking; a name that must stay on one line (Order again cards, the search hint)
  says `numberOfLines={1}` with an ellipsis, and its id goes in `allow_ellipsis` in `tools/mobile/screens.json`.
- **Nothing under a sticky element**: a scroller that has a button bar, header, banner or tab bar over it ends with bottom
  padding = that element's height + 16 dp (`useTabBarSpace` for the tab bars; the rider's checklist measures its bar).
- **Search hint** is one line ("Search food or restaurants", key `app.home.search_hint`). **Home** (customer, 360x640 at 1.0):
  greeting, search, Order again and the start of the cuisine row sit above the tab bar.
- **Market wording**: words that differ by market live in `packages/i18n/market-variants.json` (US English: license, ZIP
  code, phone number; the base `en.json` is India's: licence, PIN/postal code, mobile number). Add a key there when a term
  differs; `tools/mobile/market_terms.json` is the table the screenshot check enforces.

## 7. The screen checks (R59E; every screenshot run)

- `tools/mobile/screens.json` lists every screen and state (onboarding, empty, error, every flow step) of the three apps.
  `r59e_run.py` walks it per app, device, font scale and market; a screen of the list that was not captured is in the run's
  `summary.json` under `missing` with the reason, and the run exits 1.
- `layout_check.py` runs on the uiautomator dump of every screen (and of its end of scroll): fails on **covered / hidden**
  (text or a tappable under a sticky element), **clipped**, **overlap** (text, or two tappables that are not parent and child),
  **small-target** (< 48 dp), **not-visible** (a screen's `must_show` texts in screens.json, e.g. the rider's current step, must be on the first view
  and not under a bar). An ellipsized one-liner cannot be seen in the tree: it is for the human review.
  `market_wording.py` fails on the other market's terms. Findings are written next to each PNG (`*.findings.json`).
  Unit tests: `python -m unittest tools/mobile/test_layout_check.py` (recorded dumps in `tools/mobile/fixtures/`).
- R59F additions (all in the same per-screen findings file, `capture` key for the new ones):
  **under-system-ui** (a tappable or text under the system navigation bar or the open keyboard: read from `dumpsys`, because
  uiautomator's dump holds only the app's window), **input-covered** (a text field with a tab bar or anything else drawn over it),
  **clipped-glyph** (`capture_check.py`: ink on the first or last pixel row of a text node's own box means its ascenders or
  descenders are cut; skipped for text on photos and for rows cut by their scroller's own edge), **wrong-screen** (each screen in
  screens.json has `expect` / `forbid` regexes on ids and text; also fails on the sign-in screen after sign-in and on "aren't
  available right now"), **wrong-language** (a `_en` capture with Indic script outside the language picker; a `_te` capture with none),
  **raw-server-string** (Not authenticated, Internal Server Error, Network request failed, HTTP 5xx... in any language and market).
  The picture and the tree are taken as one moment (a screen still animating is re-read). The harness sets the emulator's GPS to the
  market's city (Boise / Hyderabad: the sign-in country follows where the phone is), picks an OPEN kitchen for item and bag, and
  sets the UI language through the app (`--lang te|es|en`; English before every English pass, the customer's language is saved on the
  account). A text size makes Android multiply a style's lineHeight by the whole setting, not the capped one: `Text`
  (mobile-core) hands RN `scaledLineHeight` so a capped heading's line box is cap x size (type.ts).
- Metro on a OneDrive checkout can serve a stale bundle after edits: restart it (`expo start --clear`) before a capture run.
- `r59e_sheets.py` tiles the real captures into contact sheets (<= 12 per sheet, file names printed under each), per
  app, device, font scale and phase (before/after).
- A clean run is not a pass: someone looks at every screenshot and writes one line per screen (OK, or what is wrong) in
  `review/rNN/screen-review.md`; a screen with no line counts as not validated.
- Devices: 360x640 API 29, Pixel 7 API 35, Pixel 8 Pro size (1344x2992 px, 489 dpi, API 35), Pixel tablet API 35 (restaurant
  app; phones too); font scale 1.0 / 1.3 / 2.0.

### Rules the checks enforce in code

- A word that is tappable next to text ("Edit", "Send it again") is a `TextLink` (mobile-core), never an inline `<Text onPress>`: it is a 48 dp target.
- A bar pinned to the bottom uses `useStickyBar()` (mobile-core): it pads itself past the system navigation, and the content above it ends with
  the bar's height + 16 dp.
- Controls are `touch.min` (48) high; no `minHeight: 44` or `height: 40` on anything tappable.
- A hero or banner over a form folds away on a short screen or a big text size; it never takes the room of the form it sits over.
