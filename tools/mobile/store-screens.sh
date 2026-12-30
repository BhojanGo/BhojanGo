#!/bin/bash
# Google Play screenshots from the running apps: the flows under apps/<app>/.maestro/store/ on an Android emulator
# against a throwaway local stack with the demo data, then tools/mobile/store_crop.py cuts the status bar and test
# banner and sizes them. Runs on GitHub Actions (.github/workflows/app-screens.yml, suite=store), never against QA.
#   tools/mobile/store-screens.sh <phone|tablet-7in|tablet-10in> <app> [app ...]
# Needs: the stack on localhost (core 8001, realtime 8004), the APKs in .apk/, Maestro on PATH, emulator-5554 booted,
# python3 with httpx and Pillow. Result: $OUT/store/<app>/<device>/NN-name.png and raw/.
set -u
KIND="${1:?usage: store-screens.sh <phone|tablet-7in|tablet-10in> <app> [app ...]}"
shift
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DEVICE="${DEVICE:-emulator-5554}"
OUT="${OUT:-$ROOT/store-screens-out}"
LOGS="$OUT/logs"
mkdir -p "$LOGS"
COMPOSE="docker compose -f $ROOT/infra/docker/compose.yaml"

# Tests never write to QA or production: the stack must be this machine's.
python3 "$ROOT/tools/target_guard.py" api http://localhost:8001 http://localhost:8004 || exit 3

case "$KIND" in
  phone) SIZE=1080x2280; DENSITY=420 ;;
  tablet-7in) SIZE=1200x1920; DENSITY=320 ;;
  tablet-10in) SIZE=2560x1600; DENSITY=320 ;;
  *) echo "unknown device class $KIND" >&2; exit 2 ;;
esac
adb -s "$DEVICE" shell settings put global hide_error_dialogs 1 >/dev/null 2>&1
for s in window_animation_scale transition_animation_scale animator_duration_scale; do
  adb -s "$DEVICE" shell settings put global "$s" 0 >/dev/null 2>&1
done
adb -s "$DEVICE" shell wm size "$SIZE"
adb -s "$DEVICE" shell wm density "$DENSITY"
trap 'kill $(jobs -p) 2>/dev/null; adb -s "$DEVICE" shell wm size reset; adb -s "$DEVICE" shell wm density reset' EXIT
sleep 5  # the system UI redraws at the new size
STATUS_BAR="$(adb -s "$DEVICE" shell dumpsys window | tr -d '\r' | grep -m1 -oE 'type=statusBars,? *[^}]*frame=\[0,0\]\[[0-9]+,[0-9]+\]' | grep -oE '[0-9]+\]$' | tr -d ']')"
[ -n "$STATUS_BAR" ] || STATUS_BAR=$(( 24 * DENSITY / 160 ))
echo "$KIND: $SIZE at $DENSITY dpi, status bar $STATUS_BAR px"

sh "$ROOT/tools/mobile/metro-host.sh" "$DEVICE"   # before adb reverse: adb root drops it
for p in 8081 8001 8004 8006 3000; do adb -s "$DEVICE" reverse tcp:$p tcp:$p >/dev/null; done
# The dish and restaurant photos ("/food/...") come from the website's address.
python3 -m http.server 3000 --bind 127.0.0.1 -d "$ROOT/apps/web/public" > "$LOGS/photos.log" 2>&1 &

fail=0
for app in "$@"; do
  case "$app" in customer) pkg=com.bhojango.app ;; *) pkg="com.bhojango.$app" ;; esac
  adb -s "$DEVICE" install -r "$ROOT/.apk/$app-debug.apk" > "$LOGS/install-$app.log" 2>&1 || { echo "install $app failed"; cat "$LOGS/install-$app.log"; fail=1; continue; }
  cat > "$ROOT/apps/$app/.env.local" <<ENV
EXPO_PUBLIC_APP_ENV=local
EXPO_PUBLIC_ENV=local
EXPO_PUBLIC_CORE_URL=http://localhost:8001
EXPO_PUBLIC_REALTIME_URL=http://localhost:8004
EXPO_PUBLIC_WEB_URL=http://localhost:3000
ENV
  echo "== $app: data"
  TRACK=
  data() { python3 "$ROOT/tools/mobile/store_data.py" "$@" >> "$LOGS/data-$app.log" 2>&1; }
  case "$app" in
    customer)
      python3 "$ROOT/tools/mobile/store_data.py" track > "$LOGS/track.log" 2>&1 &
      TRACK=$!
      end=$(( $(date +%s) + 180 ))
      until grep -q "TRACK READY" "$LOGS/track.log" || ! kill -0 "$TRACK" 2>/dev/null || [ "$(date +%s)" -ge "$end" ]; do sleep 3; done
      grep -q "TRACK READY" "$LOGS/track.log" || { echo "tracking order not ready"; cat "$LOGS/track.log"; fail=1; } ;;
    partner) { data payouts && data board "$LOGS/board.json"; } || { cat "$LOGS/data-$app.log"; fail=1; } ;;
    rider) { data clear "$LOGS/board.json" && data payouts; } || { cat "$LOGS/data-$app.log"; fail=1; } ;;
  esac
  echo "== $app: Metro"
  (cd "$ROOT/apps/$app" && CI=1 exec pnpm exec expo start -c --port 8081) > "$LOGS/metro-$app.log" 2>&1 &
  METRO=$!
  end=$(( $(date +%s) + 240 ))
  until curl -s -m 3 localhost:8081/status | grep -q running || [ "$(date +%s)" -ge "$end" ]; do sleep 3; done
  sh "$ROOT/tools/mobile/warm-up.sh" "$DEVICE" "$pkg" "$LOGS/metro-$app.log" 600
  for flow in "$ROOT/apps/$app/.maestro/store/"*.yaml; do
    $COMPOSE exec -T redis sh -c "redis-cli -n 0 --scan --pattern 'otp_*' | xargs -r redis-cli -n 0 del" >/dev/null 2>&1
    name="$app-$(basename "$flow" .yaml)"
    mkdir -p "$OUT/run/$name"
    if (cd "$OUT/run/$name" && timeout 600 maestro --device "$DEVICE" test "$flow") > "$LOGS/$name.log" 2>&1; then
      echo "PASS $name"
    else
      echo "FAIL $name"; tail -30 "$LOGS/$name.log"; fail=1
      adb -s "$DEVICE" exec-out screencap -p > "$LOGS/$name-failed.png" 2>/dev/null
    fi
  done
  [ -n "$TRACK" ] && kill "$TRACK" 2>/dev/null
  kill "$METRO" 2>/dev/null; wait "$METRO" 2>/dev/null
  pkill -f "expo start" 2>/dev/null; pkill -f "metro" 2>/dev/null; sleep 3
  # Maestro keeps takeScreenshot files in its run folders or the working directory, depending on the version.
  # Each app's run is after the last one's files were copied, so only newer ones are taken.
  raw="$OUT/store/$app/$KIND/raw"
  mkdir -p "$raw"
  find "$HOME/.maestro" "$OUT/run" -name 'store-*.png' -newer "$LOGS/install-$app.log" 2>/dev/null |
    while read -r f; do b="$(basename "$f")"; cp -f "$f" "$raw/${b#store-}"; done
  python3 "$ROOT/tools/mobile/store_crop.py" "$OUT" "$app" "$KIND" "$STATUS_BAR" || fail=1
done
exit $fail
