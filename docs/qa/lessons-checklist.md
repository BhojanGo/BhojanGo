# Mobile lessons checklist (from SaaradhiGo and NivasGo)

Every UI, mobile, location, map, font, layout, language, keyboard, notification, permission, offline and tablet bug
found in our sister products, one line each: **what went wrong, then how to check it on BhojanGo (Android)**.
Check every line on all three apps (customer, restaurant tablet, delivery partner) in each QA round.

Source tags: `SG-m#` SaaradhiGo-mobile PR, `SG-d#` SaaradhiGo-driver PR, `SG-w#` SaaradhiGo-web PR,
`NG#` NivasGo PR, `NG-PB#` NivasGo PLAYBOOK rule, `NG-qa:<folder>` NivasGo `docs/qa` report, `BG-PB#` BhojanGo PLAYBOOK rule.
Neither repo had closed bug issues; the lessons come from merged PRs, their bodies and the QA reports.

## Layout and fonts

- Sign-in on a 360x640 screen pushed the phone field and button below the fold (stacked language tiles). Check every sign-in/OTP screen at 360x640, font 1.3, keyboard open: field and button visible. [SG-m#110]
- Keyboard covered the Continue button and half-cut the heading on the code-entry screen. Open the keyboard on every form; the focused field and the primary button stay visible and scroll into view. [SG-d#110, SG-m#110]
- Fixed-height text holders cut text at larger system fonts ("Wallet T...", shift times "1:24 P..."). Set font scale 1.3 and 2.0; no title, time or amount is ellipsised; buttons wrap rather than clip. [SG-m#76, SG-d#92, SG-d#109, NG#82]
- Bottom bars (Help, Privacy) overflowed at large text and showed the debug overflow stripe. At font 2.0 bottom bars grow with the text; no overflow stripe anywhere. [SG-m#75, SG-m#37]
- Hand-written font sizes (190 literals) made a type scale impossible and fell below 13. One family and one scale from the theme; lint fails on raw sizes, colours, spacing. [SG-m#37]
- Weight 800/900 and letter-spacing looked broken in non-Latin scripts. Use only the theme weights; no custom letter-spacing outside PIN/code digits. [SG-m#37]
- A new font changed text height and crowded the hero (12 px gap vs 27 px before). After any font change re-shoot hero, sticky bars and chips and compare before/after. [NG-qa:2026-12-05-typography]
- Plate/code text overflowed by 1.6 px at 320 wide and font 1.3. Test the narrowest width (320dp) with font 1.3 for badges, plates, order numbers. [SG-m#38]
- Phone sheets overflowed in landscape and at 1.3x text. Every bottom sheet scrolls; check landscape and font 2.0. [SG-m#37]
- The QA/env badge covered status-bar icons. Badges sit below the status bar and never over notch/punch-hole icons. [SG-m#110, SG-d#109]
- Amounts and refs broke across lines ("-" split from "$29.58", refs wrapping). Amounts and order numbers are one line (no-break space, nowrap) at every width and language. [SG-w#162, NG#202, SG-w#139]
- Period label collapsed to one letter per line; text squeezed into a column a letter wide. Add a "squeezed text" check: no text container narrower than 3 characters at font 1.3. [SG-w#186]
- Filter chip cut under "More filters"; chips ran off the edge (also in Telugu). Chip rows wrap or scroll with a visible edge; check the last chip at 360 in each language. [NG#176, NG-qa:2026-12-05 S1, NG-qa:2026-12-10-mobile-verify]
- Locality lists left a dangling "." or a lone star at line end; big vertical gaps between wrapped lines. Check wrapped chip and rating rows at 360/390. [NG-qa:2026-12-05 H2/H3/L3]
- Sticky bar button wrapped to two lines ("Request to book"). Sticky bottom bars: one-line label at 360, font 1.3, longest language. [NG-qa:2026-12-05 L1]
- "Add photo" text overflowed its button; photo tiles with bare arrows detached from their labels. Every button label fits or wraps inside its bounds in all 8 languages. [NG-qa:2026-12-05 OE1/OE3]
- Bare glyph arrows (back/forward) with no button shape. Icon-only controls look and measure like buttons (48dp, visible state). [NG-qa:2026-12-05 OE1]
- Selected fills used a cream colour that read as "off" next to grey cards. Selected/unselected states differ clearly in light and dark. [SG-m#75, SG-m#76]
- Dark-mode contrast failed in a few components (fee plan cards). Dark mode on every screen, contrast measured, not eyeballed. [SG-w#239, SG-w#243]
- Edge insets: black band over the status bar in shots, and window insets ignored on gesture vs 3-button nav. Check 3-button and gesture nav; nothing under the system bars. [NG-qa:2026-12-10-mobile-verify #6, SG-m#110]
- Sideways page scroll at phone width. No horizontal scroll on any screen at 360. [SG-w#132, SG-w#231, SG-w#233]
- Fixed heights ignored the usable height (screen minus system bars). Use usable height (minus insets), not screen height, for sizing. [SG-m#110, SG-d#109]

## Text and languages

- Telugu headings drew without the virama and long vowel signs on Android only (web fine; font shaped right in HarfBuzz). Render every non-Latin language on a real Android build with the shipping fonts; zoom into conjuncts and headings. [NG#182, NG-qa:2026-12-14-phone-walk I]
- Short Telugu month "{date}" suffix produced "13 డిసెంన". Check dates in each language and with each month length; get native review. [NG-qa:2026-12-14-phone-walk H]
- Move-in date chips stayed English in Telugu mode. Search every screen in each non-English language for leftover English (dates, chips, error text, sheet titles). [NG-qa:2026-12-11-phone-pass]
- Hardcoded sign-in strings (tabs, validators, snackbars, consent) were English-only. Grep screens for literals; sign-in, validators and snackbars exist in all languages. [SG-m#110, SG-d#109]
- Role names, ETA, seats, "No drivers nearby" untranslated. Every enum/status shown to a user has a label in every language (add a test that every key exists in all 8). [NG#179, SG-m#30]
- Translated tabs ran off the right edge ("Request to book" in Telugu); a truncated "Any budget" in the search box. Longest-language pass on tabs, chips, search boxes at 360. [NG-qa:2026-12-14-phone-walk 4, NG#176]
- Wrapped Telugu trust tiles grew a line and shifted layout. Re-check card heights in the longest language; no fixed-height cards. [NG-qa:2026-12-05-typography T3/T4]
- Dates showed ISO (2028-10-31) or in the browser's locale, not the market's. US mm/dd/yyyy and "31 Oct 2028"-style by market; India dd/mm/yyyy, in language. [SG-d#50, SG-d#105, NG-qa:2026-12-05 L5]
- Negative money rendered as "₹-120". Use one minus style (U+2212 before the symbol) everywhere, including bills and wallet. [SG-m#105, SG-d#105]
- Money in the wrong currency (₹ shown on a US trip; "2 decimals" on menus). ₹ whole on menus, paise on bills; $ with cents; currency follows the order, not the device. [SG-d#55, SG-m#95, SG-m#45]
- Surge multiplier shown as money. Format by type: 1.25x, not $1.25. [SG-d#50]
- Vehicle colour/plate in raw lowercase; raw server text. Capitalise and map codes to words at display. [SG-m#105, SG-d#105]
- Raw error/"Something went wrong"/403 with no reason on a bad link. 404/403/empty each have their own plain text, in the user's language. [NG#185, NG-qa:2026-12-11-phone-pass]
- Placeholder or dev text visible ("null", JSON of rules, dev badge). No raw JSON, "null" or "undefined" on any screen; no dev badge in release builds. [NG-PB#17, NG#178]
- Same label for two different rooms/items ("3 sharing, Non-AC" twice with different rent). Items that differ in price differ in label; check duplicates in menus and variants. [NG-qa:2026-12-14-phone-walk 5]
- Stale labels ("Available from 14 Dec" for a past date; "Completed" for a visit nobody attended). Time-based labels only when future/true; check around midnight and expiry. [NG-qa:2026-12-14-phone-walk 6, G]
- Big number with no label ("So far this month" instead of "Profit so far"). Every figure has a unit and name. [NG-qa:2026-12-14-phone-walk 7]
- Phone numbers: India vs US formats and defaults chosen from SIM/locale put an emulator on the wrong market. Country defaults from SIM/locale are a suggestion; test +91 and +1, and an emulator with a US locale. [SG-m#112, SG-m#100]
- Grouping of references differed between roles (owner sees a long unbroken number, tenant sees it in groups of four). Same format for the same value in every app. [NG-qa:2026-12-14-phone-walk K]
- Emails not dark-mode safe (logo/buttons invisible). Check order emails/receipts in dark mode. [NG#261]

## Location and maps

- Google Maps JS loaded but `Map`/`Marker` were undefined ("map could not load"); script onload fired before `importLibrary` existed. Load maps with the ready callback and one cached load; check on the real QA key. [NG#257, NG#258]
- Map was 0 px tall (blank) on phones due to CSS specificity. Map visible, with tiles, at 360/375 and tablet; not blank beige. [SG-w#157]
- Pins nearly touched because route fit used a 96dp inset. Fit-to-route padding small; pickup and drop pins clearly apart. [SG-m#75]
- OSM/CARTO attribution missing (tile licence breach). Attribution visible on every map, in dark mode too. [SG-m#4, SG-w#87]
- Map area circle clipped in its box; no tiles locally hid it. Check the map component with real tiles, not the simulated provider. [NG-qa:2026-12-05 L4]
- Driver drawn as a straight line between two pins. Show the road route; follow GPX; ETA changes. [SG-d#5]
- Driver app killed mid-trip rejoined the trip but never reopened the location socket; no live position for the rider. Kill the partner app mid-delivery and reopen: tracking resumes, customer map keeps moving. [SG-d#75]
- Live ETA read from stale state. ETA on the customer screen updates from the live location socket. [SG-d#74]
- Socket token in the URL. Sockets use short-lived single-use tickets; check reconnect after token expiry. [SG-d#55]
- "Only in Treasure Valley" after relaunch because the cold start trusted a cached market (SIM guessed US). Kill and reopen in Hyderabad and Boise: market, currency, language stay right. [SG-m#100, SG-m#90]
- Typed addresses suggestion strings broke ("Cyber Towers - HITEC City"). Suggestions: two-line, field shows the short name. [SG-w#143, SG-w#142]
- "Use my location" asked at load instead of on tap, and not tied to the service area. Permission requested on tap with a reason; check denied, "only this time", GPS off, outside area. [NG#80]
- Maps cost: every keystroke billed a Places call. One session token per search; count calls. [SG-w#59, SG-w#102]
- Map key missing from builds (blank map in CI APK). Check the release and QA APKs actually render Google tiles. [SG-m#18]
- Distances measured from the wrong point. Distance shown is from the place searched/delivery address, in miles (US) or km (IN). [NG#109]

## Permissions and notifications

- No Android notification channels; one default channel for everything. Separate channels (orders, safety, payments); the restaurant new-order channel has a sound. [SG-m#99, SG-d#102]
- Notification list showed every item twice after "Load more" (page read before increment). Page twice on a long list; no duplicates. [SG-m#91]
- Notifications used the host frozen at build time after the market changed. Switch market, check notifications load from the right host. [SG-m#91]
- Notification cards looked unread/pastel and hard to read. Unread vs read clearly distinct, contrast AA. [SG-m#76]
- Offer arrived in the background, Accept tapped within 2 s was dropped (resume check raced the accept). Push in background and killed, then tap Accept quickly on the partner app. [SG-d#27]
- Push needs the Firebase key in CI builds; tester APKs had no push. Verify push on the exact APK testers use. [SG-m#96]
- Foreground service not tied to the ride lifecycle. Foreground notification shows during a delivery and ends after it. [SG-m#5]
- Trip share by SMS silently failed; replaced by the share sheet. Use the system share sheet; check clipboard fallback. [SG-m#99]
- Android 13+ notification permission and "Help" tiles that did nothing when tapped. Deny the permission, tap every row/tile in Help: each does something visible. [SG-m#93]
- Owner alerts: push + email + SMS only as fallback. Check the order alert path when push is denied. [NG#153]

## Network and lifecycle

- Screens stuck on loading or on "-" for ever after a refused refresh token; zeros shown on failure. Every screen has skeleton, empty and "couldn't load" with Try again; 10 s timeout; expired session logs out with a message. [SG-m#45, SG-d#34]
- Paid trip, app reopened: Home instead of the receipt; "payment not done" seconds after paying. Kill the app after paying and reopen: receipt and tip show; payment is not shown as pending. [SG-m#69, SG-m#71, SG-m#91]
- First call failed transiently and the earnings error stuck. One retry before showing an error. [SG-d#93]
- Mobile POST bodies empty in React Native so login returned 422. Test every write call on a real device/emulator, not only web. [NG#53]
- Edit screen reopened the previous item (stale editor stayed mounted). Open Add/Edit twice in a row; the second shows the new item. [NG#183]
- Approved user opening Edit crashed on a router redirect. Open every Edit on every role. [SG-d#50]
- User stranded on a screen with no way out. Every screen has back/exit; test each role's start screens. [SG-d#5]
- Code field not focused after Send code (typing went nowhere). After a code is sent, the code field has focus and keyboard. [NG-qa:2026-12-14-phone-walk 3]
- Dev API host baked in the debug APK pointed at a dead server. Install the exact release/QA APK and sign in. [SG-d#5, SG-m#111]
- Offline then back, slow 3G: check each flow resumes and writes are not duplicated. [SG-m#45, SG-d#34]
- "Payment not configured" shown as raw gateway error. Gateway errors map to a plain sentence and an alternative. [SG-m#91]
- Card flow did nothing on Android (Apple Pay merchant id asserted). Run the card sheet on Android emulator in each market. [SG-m#71]
- Rent/pay link opened Chrome in English, second login. Deep links keep language and session. [NG-qa:2026-12-14-phone-walk F]
- Pay option offered though the provider was paused. Hide payment options the server says are off. [NG-qa:2026-12-14-phone-walk 2]

## Tablet

- Phone layout stretched on tablets. Tablet (600dp+): split map and panel, content width capped (about 560). Check 8" and 10-11", both orientations. [SG-m#37, SG-m#110, SG-d#109]
- Size class recomputed only at start; rotation kept old sizes. Rotate on tablet: state and layout both update live. [SG-m#110, SG-d#109]
- Hung tablet emulator waited five hours; keyboard stayed open after Maestro text entry. Cold boot, bounded waits; close the keyboard after each text entry. [BG-PB#18]
- "System UI isn't responding" over the app, from machine load. Do not run emulator flows during CI; look at the screenshot before changing the flow. [BG-PB#20, BG-PB#22]
- Blank/black emulator screenshots (host GPU, ATD image). Start with `-gpu swiftshader_indirect`; fail the run if every screenshot is identical. [BG-PB#65, NG#82]

## Accessibility

- Touch targets under 44-48dp (web icons, close X). Hit-test every tappable at 48dp; a CI gate fails below it. [SG-w#142, SG-w#163]
- First tap on a chart did nothing; scrolling charts not focusable. TalkBack reaches charts and every control; labels on all icons and buttons. [SG-w#119, SG-w#143]
- Lightbox close was a tiny x. Close controls are 44-48dp with a real glyph. [NG-qa:2026-12-10-mobile-verify 5]
- Menus without aria/semantics, focus lost after Escape. Menus announce expanded state; focus returns on close. [SG-w#142]
- Largest system font (2.0) never exercised. Run home, search, detail and login at font scale 2.0 and capture non-blank shots. [NG#82]

## Payments UI

- Amount owed unclear on retry ("Use another card" paid the wrong amount). Retry pays exactly the amount owed, shown before pay. [SG-m#107, SG-m#103]
- Card trips labelled "paid by cash"; receipt cents hidden in US. Payment label comes from the server; US amounts always show cents. [SG-m#89, SG-m#95]
- Wording about a charge was unclear ("confirming"). Plain wording on refusals. [SG-m#106]
- "Wallet" means different things per product (customer balance, not Apple Pay). Label payment methods unambiguously. [BG-PB#37]
- Refund/escalation banner stayed after support cleared it. Banners clear when server state clears. [NG-qa:2026-12-14-phone-walk 1]
- Payment test mode wasn't exercised on a device. Run real test-mode checkout on Android each round. [BG-PB#66]

## Performance

- Hero map and ride cards drew late; fonts loaded from third parties. Self-host fonts; first paint shows cards at once. [SG-w#79]
- Photos uploaded at the wrong size and warned "small". Size images by the shown crop; check image loading on 3G. [NG#183, NG-qa:2026-12-09-photo-sizes]
- Full-size photos in lists. Check list thumbnails; a long menu scrolls with no dropped frames. [NG-qa:2026-12-09-photo-sizes]
- Maps cost ballooned from per-keystroke calls. Count map/geo API calls per session in the round. [SG-w#102]

## Evidence

- Screenshots from an edited or mocked image. Real captures only, named `qa-/ci-/local-fresh-`; no real phone numbers or emails in a public repo. [BG-PB#H1, NG#267]
- Emulator screenshot looked "wrong" (black status band). Know capture artefacts before filing a bug. [NG-qa:2026-12-10-mobile-verify 6]
- Passwords/codes printed by helper scripts. Scripts never print them. [NG#216, NG#184, BG-PB#67]
