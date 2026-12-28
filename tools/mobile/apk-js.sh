#!/bin/sh
# R61 speed: the JavaScript of a QA release APK, for an app whose native part has not changed since its last full build.
#   apk-js.sh <customer|rider|partner>      (in reactnativecommunity/react-native-android, like tools/android/build-apk.sh)
# Writes /out/index.android.bundle: the app's bundle exactly as the release build makes it (expo export:embed, QA addresses from
# env-profile qa, then Hermes bytecode). tools/mobile/apk_swap_bundle.py puts it into the cached APK and signs it. About 3 minutes
# instead of the 15 of a Gradle build. Images, fonts, the app config and every package version are in the native cache key
# (.github/workflows/screen-pipeline.yml), so a change to any of them takes the full build instead.
set -eu
APP="${1:?usage: apk-js.sh <customer|rider|partner>}"
T0=$(date +%s)
phase() { echo "apk-js $APP: $1 at $(( $(date +%s) - T0 )) s"; }
mkdir -p /work /out
tar -C /src --exclude=node_modules --no-wildcards-match-slash --exclude='apps/*/android' --exclude='apps/*/ios' --exclude=.git \
  --exclude=backend --exclude='apps/*/.next' -cf - . | tar -C /work -xf -
cd /work
corepack enable >/dev/null 2>&1 || npm install -g pnpm@9 >/dev/null
pnpm install --frozen-lockfile --store-dir /pnpm-store >/dev/null
sh tools/mobile/env-profile.sh qa
phase "packages installed"
cd "apps/$APP"
ENTRY=$(node -e "require('expo/scripts/resolveAppEntry')" "$PWD" android absolute | tail -1)
echo "entry: $ENTRY"
CI=1 NODE_ENV=production npx expo export:embed --platform android --dev false --reset-cache --entry-file "$ENTRY" \
  --bundle-output /tmp/index.android.bundle --assets-dest /tmp/res
phase "bundled"
# Hermes: the compiler of the react-native this lockfile pins (hermes-compiler package on new versions, sdks/hermesc on old)
HC=$(node -e "
const path=require('path'),fs=require('fs');const rn=path.dirname(require.resolve('react-native/package.json'));
const c=[];try{c.push(path.join(path.dirname(require.resolve('hermes-compiler/package.json',{paths:[rn]})),'hermesc','linux64-bin','hermesc'))}catch(e){}
c.push(path.join(rn,'sdks','hermesc','linux64-bin','hermesc'));console.log(c.find(f=>fs.existsSync(f))||'')")
[ -n "$HC" ] || { echo "no hermesc found"; exit 1; }
echo "hermesc: $HC"
"$HC" -emit-binary -max-diagnostic-width=80 -O -out /out/index.android.bundle /tmp/index.android.bundle
ls -l /out/index.android.bundle
phase "Hermes bytecode written"
