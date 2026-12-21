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
VARIANT="${VARIANT:-debug}"

mkdir -p /work
# The repo without host node_modules or generated native projects.
tar -C /src --exclude=node_modules --exclude='apps/*/android' --exclude='apps/*/ios' --exclude=.git \
  --exclude=backend --exclude='apps/*/.next' -cf - . | tar -C /work -xf -
cd /work
corepack enable >/dev/null 2>&1 || npm install -g pnpm@9 >/dev/null
pnpm install --frozen-lockfile --store-dir /pnpm-store >/dev/null
if [ "$VARIANT" = release ]; then sh tools/mobile/env-profile.sh qa; fi
cd "apps/$APP"
CI=1 npx expo prebuild --platform android --no-install
cd android
# Release (R8) fails on Stripe's optional push-provisioning classes, which its public Maven artifacts leave out.
echo '-dontwarn com.stripe.android.pushProvisioning.**' >> app/proguard-rules.pro
# Release lint ("vital") is skipped: Stripe's lint classpath needs play-services-tapandpay, which is not on a public Maven.
if [ "$VARIANT" = release ]; then SKIP="-x lintVitalAnalyzeRelease -x lintVitalReportRelease -x lintVitalRelease"; TASK=assembleRelease; else SKIP=""; TASK=assembleDebug; fi
# shellcheck disable=SC2086
./gradlew "$TASK" $SKIP -PreactNativeArchitectures="$ARCH" --console=plain -q
mkdir -p /out
cp "app/build/outputs/apk/$VARIANT/app-$VARIANT.apk" "/out/$APP-$VARIANT.apk"
echo "built /out/$APP-$VARIANT.apk"
