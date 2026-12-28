#!/bin/sh
# Build an Expo app's Android debug APK inside Linux (no Windows path limits,
# no OneDrive locks). Runs in reactnativecommunity/react-native-android; see
# `make apk APP=customer`. The APK loads its JavaScript from Metro on the host
# (`pnpm --filter @bhojango/<app> start`), so rebuild only when native code changes.
set -eu
APP="${1:?usage: build-apk.sh <customer|rider|partner>}"
ARCH="${ARCH:-x86_64}" # the emulator; arm64-v8a for phones
# debug: loads its JavaScript from Metro. release (R59): the JavaScript is embedded (no Metro, no dev menu, no
# LogBox), the QA addresses are baked in (env-profile qa), signed with the debug keystore (test installs only).
# bundle (R69): a release .aab for Play (armeabi-v7a, arm64-v8a, x86_64), signed with the upload key (UPLOAD_STORE_FILE,
# UPLOAD_STORE_PASSWORD; .github/workflows/android-release.yml reads it from SSM), plus the universal APK bundletool makes
# from that same .aab, to install on a phone. VERSION_CODE, when set, is the build's versionCode.
VARIANT="${VARIANT:-debug}"

mkdir -p /work
# The repo without host node_modules or generated native projects. R71: --no-wildcards-match-slash so 'apps/*/android'
# is only an app's generated project, not a local native module's source (apps/partner/modules/alarm-stream/android).
tar -C /src --exclude=node_modules --no-wildcards-match-slash --exclude='apps/*/android' --exclude='apps/*/ios' --exclude=.git \
  --exclude=backend --exclude='apps/*/.next' -cf - . | tar -C /work -xf -
cd /work
corepack enable >/dev/null 2>&1 || npm install -g pnpm@9 >/dev/null
pnpm install --frozen-lockfile --store-dir /pnpm-store >/dev/null
if [ "$VARIANT" != debug ]; then sh tools/mobile/env-profile.sh qa; fi
cd "apps/$APP"
if [ -n "${VERSION_CODE:-}" ]; then
  node -e 'const f="app.json",j=JSON.parse(require("fs").readFileSync(f));j.expo.android.versionCode=Number(process.argv[1]);require("fs").writeFileSync(f,JSON.stringify(j,null,2))' "$VERSION_CODE"
fi
CI=1 npx expo prebuild --platform android --no-install
cd android
# Release (R8) fails on Stripe's optional push-provisioning classes, which its public Maven artifacts leave out.
echo '-dontwarn com.stripe.android.pushProvisioning.**' >> app/proguard-rules.pro
# Release lint ("vital") is skipped: Stripe's lint classpath needs play-services-tapandpay, which is not on a public Maven.
if [ "$VARIANT" = bundle ]; then
  : "${UPLOAD_STORE_FILE:?bundle needs the upload key (UPLOAD_STORE_FILE)}" "${UPLOAD_STORE_PASSWORD:?and its password}"
  node /work/tools/android/release-signing.js
  ./gradlew bundleRelease -x lintVitalAnalyzeRelease -x lintVitalReportRelease -x lintVitalRelease \
    -PreactNativeArchitectures=armeabi-v7a,arm64-v8a,x86_64 --console=plain -q
  mkdir -p /out
  cp app/build/outputs/bundle/release/app-release.aab "/out/$APP-release.aab"
  # the universal APK from the same .aab (what Play would serve, in one file), signed with the same key
  curl -sSLo /tmp/bundletool.jar https://github.com/google/bundletool/releases/download/1.17.2/bundletool-all-1.17.2.jar
  # bundletool reads the password from a file (pass: would put it on the command line); the file lives only in this container
  (umask 077; printf %s "$UPLOAD_STORE_PASSWORD" > /tmp/ks.pw)
  java -jar /tmp/bundletool.jar build-apks --bundle="/out/$APP-release.aab" --output=/tmp/app.apks --mode=universal \
    --ks="$UPLOAD_STORE_FILE" --ks-pass=file:/tmp/ks.pw --ks-key-alias=upload --key-pass=file:/tmp/ks.pw
  rm -f /tmp/ks.pw
  (cd /tmp && jar xf app.apks universal.apk) && mv /tmp/universal.apk "/out/$APP-release.apk"
  echo "built /out/$APP-release.aab and /out/$APP-release.apk"
  exit 0
fi
if [ "$VARIANT" = release ]; then SKIP="-x lintVitalAnalyzeRelease -x lintVitalReportRelease -x lintVitalRelease"; TASK=assembleRelease; else SKIP=""; TASK=assembleDebug; fi
# shellcheck disable=SC2086
./gradlew "$TASK" $SKIP -PreactNativeArchitectures="$ARCH" --console=plain -q
mkdir -p /out
cp "app/build/outputs/apk/$VARIANT/app-$VARIANT.apk" "/out/$APP-$VARIANT.apk"
echo "built /out/$APP-$VARIANT.apk"
