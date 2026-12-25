# iOS screen pipeline: status (R64, 2026-12-25)

Branch `r64/ios`. iOS work continues on Srini's Mac from here. The keyboard fix and the checker rule were split out into PR #379 (Android-proven).

## How it runs

- Workflow: `.github/workflows/screen-pipeline.yml`, input `platforms=ios|both`. Jobs: `ios-cache` (Ubuntu, finds which apps need building), `iOS (<app>)` (one build job per app), the `ios-<app>-<device>-N` walks, then `report`.
- Scripts:
  - `tools/mobile/ios_build.sh <app>`: builds one app.
  - `tools/mobile/ios_job.py`: boots the simulators and walks the legs (calls `r59e_run.py`, with `R64_PLATFORM=ios`).
  - `tools/mobile/ios_matrix.py`: translates the Android walk's adb commands to `simctl` and Appium XCUITest (WebDriverAgent).
  - `tools/mobile/ios_checks.py`: the iOS-only checks.
- Legs: `r60_matrix.py ios_legs`, 79 for the full run (iPhone SE / 16 / 16 Pro Max × Dynamic Type default, xxxLarge, AX3 × US, India; partner iPad landscape and portrait; customer iPad once; te/hi/ta/es on iPhone 16).
- Quick run, one app and a few screens:
  ```
  gh workflow run screen-pipeline.yml --ref r64/ios -f preset=full -f platforms=ios -f apps=rider \
    -f devices=iphone16 -f fonts=1.0 -f markets=us -f langs=en -f use_fixtures=1 \
    -f ios_screens=account,drive -f ios_sims=1 -f ios_arch=x86_64
  ```
- On a Mac, run the walk locally the way `ios_job.py` does:
  - Build: `IOS_ARCH=arm64 bash tools/mobile/ios_build.sh rider`.
  - Boot a simulator, start Appium with XCUITest.
  - Set `IOS_UDID`, `IOS_BUNDLE`, `IOS_APP`, `IOS_DEVICE`, `R64_PLATFORM=ios`.
  - Run `python3 tools/mobile/r59e_run.py --app rider ...`.

## Runners (GitHub)

- macOS arm64 (`macos-15`, `macos-26`): jobs are often dropped ("not acquired … capacity constraints") or wait 20–30 min.
- Intel `macos-26-intel` (Xcode 26.6): acquired at once. It is the default (`ios_arch=x86_64`). `macos-15-intel` has Xcode 26.3, which can't build Expo 58: expo-modules-jsi fails its Swift 6 checks.
- Intel speed:
  - full app build: 50–75 min;
  - first WebDriverAgent session: 4–7 min;
  - page-source dump: 2–3 s;
  - one screen: about 1–2 min.
  - At that speed the full 79-leg matrix (~1700 screens) would take 4+ hours, which is why the work moved to the Mac.
- Saved build: a JavaScript-only change now reuses the last full build with the same native inputs (cache `qa-ios-shell-v1-…`). `ios_build.sh` swaps in a new Hermes bundle and signs it again, about 3 min. The first run after this change still builds each app in full once.

## What works (checked on GitHub Intel runs, iPhone 16, US)

- All 3 apps build for the simulator, signed "to run locally" (`CODE_SIGN_IDENTITY=-`).
- Signed-out screens (signin, signin-form, code) have 0 findings in all 3 apps (run 51792855923).
- **The keyboard rule on iOS:** the rider code screen shows the 6 boxes and Verify above the number pad.
- **Signed-in screens by test link (run 51825000483, rider):**
  - the app logs `[qa-link] heard … | navigate /account (signed-in) | done true`;
  - rider account: 0 findings;
  - drive and documents open.
- The permission-text check: plist texts read and judged.
  - It found the rider's generic motion text, now fixed in `apps/rider/app.json`. That fix is not yet confirmed by a build.
- Back-swipe: 0 findings for partner (run 51779945481).
- The focused-field checker works on iOS: a button under the keyboard stays in the tree (`under_kb`); keyboard keys such as Dictate are ignored.

## What fails or is unproven

1. **Push with the app closed (`ios-push-closed`):** no banner in all 3 apps. The picture shows the home screen and nothing in Notification Center.
   - Likely cause: notification permission is never granted. `applesimutils --setPermissions notifications=YES` seems to do nothing on iOS 26. The app's own prompt (`push.ts` now asks on iOS even without an EAS project id) is accepted by WebDriverAgent's `autoAcceptAlerts`, so it isn't recorded.
   - The last commit logs whether `VersionedSectionInfo.plist` lists the app (`push: notification settings file …`). Not yet run.
   - On the Mac: open the app signed in, allow notifications by hand once, then run `xcrun simctl push <udid> <bundle> payload.json` with the app closed.
2. **Rider documents:** on iOS the container `checklist` testID isn't in the tree. Its rows and `checklist-refresh` are there. `screens.json` and `ios_checks.py` now accept `checklist-refresh`; not yet confirmed by a run.
3. **Customer back-swipe (search) and rider back-swipe (documents):** failed in the last runs only because the base test link failed before the signing fix. Not rerun since.
4. **Not yet run at all:**
   - iPad landscape and portrait pictures (partner);
   - Apple Pay shown only in the US (`cc.ios_wording` on `account-payments`);
   - Dynamic Type xxxLarge and AX3;
   - India market;
   - te/hi/ta/es;
   - iPhone SE and 16 Pro Max;
   - the full 79-leg run;
   - `store_pick.py` App Store pictures.

## Last error (run 51825000483, `ios-rider-iphone16-1`)

```
documents: 1 finding(s) [{"rule": "wrong-screen", "node": "documents", "detail": "expected /^checklist$/ on the screen named 'documents': it is some other screen"}]
ios-back-swipe: 1 finding(s) [{"rule": "back-swipe", "node": "documents", "detail": "the screen never opened"}]
ios-push-closed: 1 finding(s) [{"rule": "push-closed", "node": "banner", "detail": "no banner for a push with the app closed"}]
```

The first two are covered by the `checklist-refresh` change; the third is item 1 above.

## iOS-only issues found and fixed so far

- **Wallets:** `methodsForPlatform`, so an iPhone shows Apple Pay, not Google Pay.
- **Release builds:** they log through `walkLog`, so the walk can read the app's log.
- **Keyboard:** iOS had no keyboard avoidance. `WithKeyboardInset` now runs on iOS too.
- **Builds:**
  - Expo 58 needs Xcode 26.6.
  - Stripe through SPM fails, so `$StripeDisableSPM` is set.
  - An unsigned build can't write to the keychain, so no session was kept. Builds are now signed to run locally.
- **Permission texts:**
  - Face ID's generic permission text: `faceIDPermission: false`, since no app uses Face ID.
  - The rider's generic motion text was replaced.
- **Test links:**
  - A link that arrived while the app was loading was lost. The link is now buffered from the first render.
  - Notifications were never asked on iOS without an EAS project id. They are asked now.

