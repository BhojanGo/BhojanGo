#!/usr/bin/env bash
# R64: one app's iOS simulator build (Release: the JavaScript embedded, the QA addresses baked in, no Metro), zipped to
# .ios/<app>.app.zip. The compiled native code lives in .ios-derived-<app> (cached by the workflow per app).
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
if [ -n "$IOS_SWIFT5_PODS" ]; then
  # an older Xcode (the Intel image's 26.3) rejects some pods' Swift 6 code ("risks causing data races"): those pods only in
  # Swift 5 mode, where that check is a warning. Xcode 26.6 (macos-26) builds them as they are.
  ruby -e '
    pods = ENV["IOS_SWIFT5_PODS"].split(",")
    s = File.read("Podfile")
    hook = "post_install do |installer|\n    installer.pods_project.targets.each { |t| t.build_configurations.each { |c| c.build_settings[\"SWIFT_VERSION\"] = \"5.0\" } if #{pods.inspect}.any? { |p| t.name.start_with?(p) } }\n"
    abort("no post_install in the Podfile") unless s.sub!(/post_install do \|installer\|\n/, hook)
    File.write("Podfile", s)'
  grep -n "SWIFT_VERSION" Podfile
fi
pod install
WS=$(ls -d *.xcworkspace | head -1)
SCHEME="${WS%.xcworkspace}"
echo "workspace $WS scheme $SCHEME"
DERIVED="$ROOT/.ios-derived-$APP"
mkdir -p "$DERIVED" "$ROOT/.ios"
LOG="${RUNNER_TEMP:-/tmp}/xcodebuild-$APP.log"
xcodebuild -workspace "$WS" -scheme "$SCHEME" -configuration Release -sdk iphonesimulator \
  -destination 'generic/platform=iOS Simulator' -derivedDataPath "$DERIVED" \
  CODE_SIGNING_ALLOWED=NO ARCHS="${IOS_ARCH:-arm64}" ONLY_ACTIVE_ARCH=NO build > "$LOG" 2>&1 || {
  cp "$LOG" "$ROOT/.ios/xcodebuild-$APP.log"
  grep -n "error:\|Command PhaseScript\|\*\* BUILD" "$LOG" | cut -c1-300 | head -n 40 || true
  grep -n -B25 "The following build commands failed" "$LOG" | grep -v "Explicit dep\|export " | cut -c1-300 | head -n 40 || true
  exit 1; }
APPDIR=$(ls -d "$DERIVED"/Build/Products/Release-iphonesimulator/*.app | head -1)
echo "built $APPDIR"
ditto -c -k --keepParent "$APPDIR" "$ROOT/.ios/$APP.app.zip"
