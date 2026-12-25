#!/usr/bin/env bash
# R64: one app's iOS simulator build (Release: the JavaScript embedded, the QA addresses baked in, no Metro), zipped to
# .ios/<app>.app.zip. The compiled native code lives in .ios-derived-<app> (cached by the workflow per app).
# Signed "to run locally" (identity -, no Apple account): an unsigned build (CODE_SIGNING_ALLOWED=NO) has no simulated
# entitlements, and its keychain writes fail (expo-secure-store: no session was ever kept). A simulator needs no profile.
#   tools/mobile/ios_build.sh customer
set -eo pipefail
APP="$1"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
sh tools/mobile/env-profile.sh qa
cd "apps/$APP"
xcodebuild -version
CI=1 npx expo prebuild --platform ios --no-install
cd ios
# Stripe resolves through Swift Package Manager only with dynamic frameworks; this CI build keeps static linking and takes it through CocoaPods
{ echo '$StripeDisableSPM = true'; cat Podfile; } > Podfile.new && mv Podfile.new Podfile
pod install
WS=$(ls -d *.xcworkspace | head -1)
SCHEME="${WS%.xcworkspace}"
echo "workspace $WS scheme $SCHEME"
DERIVED="$ROOT/.ios-derived-$APP"
mkdir -p "$DERIVED" "$ROOT/.ios"
LOG="${RUNNER_TEMP:-/tmp}/xcodebuild-$APP.log"
xcodebuild -workspace "$WS" -scheme "$SCHEME" -configuration Release -sdk iphonesimulator \
  -destination 'generic/platform=iOS Simulator' -derivedDataPath "$DERIVED" \
  CODE_SIGN_IDENTITY=- ARCHS="${IOS_ARCH:-arm64}" ONLY_ACTIVE_ARCH=NO build > "$LOG" 2>&1 || {
  cp "$LOG" "$ROOT/.ios/xcodebuild-$APP.log"
  grep -n "error:\|Command PhaseScript\|\*\* BUILD" "$LOG" | cut -c1-300 | head -n 40 || true
  grep -n -B25 "The following build commands failed" "$LOG" | grep -v "Explicit dep\|export " | cut -c1-300 | head -n 40 || true
  exit 1; }
APPDIR=$(ls -d "$DERIVED"/Build/Products/Release-iphonesimulator/*.app | head -1)
echo "built $APPDIR"
ditto -c -k --keepParent "$APPDIR" "$ROOT/.ios/$APP.app.zip"
