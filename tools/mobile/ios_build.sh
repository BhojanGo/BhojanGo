#!/usr/bin/env bash
# R64: one app's iOS simulator build (Release: the JavaScript embedded, the QA addresses baked in, no Metro), zipped to
# .ios/<app>.app.zip. A JavaScript-only change reuses the saved build (.ios/<app>.shell.zip, cached by native inputs).
# Signed "to run locally" (identity -, no Apple account): an unsigned build (CODE_SIGNING_ALLOWED=NO) has no simulated
# entitlements, and its keychain writes fail (expo-secure-store: no session was ever kept). A simulator needs no profile.
#   tools/mobile/ios_build.sh customer
set -eo pipefail
APP="$1"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
sh tools/mobile/env-profile.sh qa
cd "apps/$APP"
SHELL_ZIP="$ROOT/.ios/$APP.shell.zip"  # the last full build with the same native inputs (restored by the workflow's cache)
if [ -f "$SHELL_ZIP" ] && [ "${IOS_FULL:-0}" != 1 ]; then
  # R64 speed: only the JavaScript changed. Bundle it as the release build does (expo export:embed with the QA addresses, then
  # Hermes bytecode), put it into the saved app, sign it again to run locally. About 3 min instead of 50-75 for xcodebuild.
  # Images, fonts, the app config and every package version are in the native key, so a change to any of them builds in full.
  T0=$(date +%s)
  WORK="${RUNNER_TEMP:-/tmp}/ios-shell-$APP"
  rm -rf "$WORK" && mkdir -p "$WORK"
  ditto -x -k "$SHELL_ZIP" "$WORK"
  APPDIR=$(ls -d "$WORK"/*.app | head -1)
  ENTRY=$(node -e "require('expo/scripts/resolveAppEntry')" "$PWD" ios absolute | tail -1)
  rm -rf "$WORK/js" && mkdir -p "$WORK/js"
  CI=1 NODE_ENV=production npx expo export:embed --platform ios --dev false --reset-cache --entry-file "$ENTRY" \
    --bundle-output "$WORK/js/main.jsbundle" --assets-dest "$WORK/js"
  HC=$(node -e "
const path=require('path'),fs=require('fs');const rn=path.dirname(require.resolve('react-native/package.json'));
const c=[];try{c.push(path.join(path.dirname(require.resolve('hermes-compiler/package.json',{paths:[rn]})),'hermesc','osx-bin','hermesc'))}catch(e){}
c.push(path.join(rn,'sdks','hermesc','osx-bin','hermesc'));console.log(c.find(f=>fs.existsSync(f))||'')")
  if [ -n "$HC" ]; then
    "$HC" -emit-binary -max-diagnostic-width=80 -O -out "$APPDIR/main.jsbundle" "$WORK/js/main.jsbundle"
  else
    echo "no hermesc found: plain JavaScript bundle (Hermes runs it, slower to start)"
    cp "$WORK/js/main.jsbundle" "$APPDIR/main.jsbundle"
  fi
  rm -f "$WORK/js/main.jsbundle"
  [ -d "$WORK/js/assets" ] && { rm -rf "$APPDIR/assets"; cp -R "$WORK/js/assets" "$APPDIR/assets"; }
  codesign --force --sign - --preserve-metadata=entitlements --timestamp=none "$APPDIR"
  mkdir -p "$ROOT/.ios"
  rm -f "$ROOT/.ios/$APP.app.zip"
  ditto -c -k --keepParent "$APPDIR" "$ROOT/.ios/$APP.app.zip"
cp "$ROOT/.ios/$APP.app.zip" "$SHELL_ZIP"  # the saved build the next JavaScript-only change reuses (workflow cache, native key)
  echo "ios_build $APP: saved build + new JavaScript in $(( $(date +%s) - T0 )) s"
  exit 0
fi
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
cp "$ROOT/.ios/$APP.app.zip" "$SHELL_ZIP"  # the saved build the next JavaScript-only change reuses (workflow cache, native key)
