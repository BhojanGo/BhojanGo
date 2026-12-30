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
LOGS="$OUT/logs/$KIND"  # one folder per device class: the three artifacts are merged into one
mkdir -p "$LOGS"
COMPOSE="docker compose -f $ROOT/infra/docker/compose.yaml"

# Tests never write to QA or production: the stack must be this machine's.
python3 "$ROOT/tools/target_guard.py" api http://localhost:8001 http://localhost:8004 || exit 3

case "$KIND" in
  # R78b: the phone renders at 1080 x 2120, so under the cut status bar and banner (197 px at 420 dpi) the app is
  # exactly 1080 x 1920, Play's 9:16 (store_crop.py PHONE_RENDER_HEIGHT; it refuses anything else rather than scale).
  phone) SIZE=1080x2120; DENSITY=420 ;;
  # Tall enough that what is left under the cut band is about 9:16 or 16:9, so little padding is added.
  tablet-7in) SIZE=1200x2260; DENSITY=320 ;;
  tablet-10in) SIZE=2560x1580; DENSITY=320 ;;
  *) echo "unknown device class $KIND" >&2; exit 2 ;;
esac
adb -s "$DEVICE" shell settings put global hide_error_dialogs 1 >/dev/null 2>&1
for s in window_animation_scale transition_animation_scale animator_duration_scale; do
  adb -s "$DEVICE" shell settings put global "$s" 0 >/dev/null 2>&1
done
# A large screen keeps the launcher's taskbar (other apps' icons) over the app; without the launcher there is none.
[ "$KIND" = phone ] || adb -s "$DEVICE" shell pm disable-user --user 0 com.google.android.apps.nexuslauncher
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

# R78b: the maps' road routes from QA's own OSRM through its API (backend/core_api/road_route.py), as the QA builds
# do (tools/mobile/env-profile.sh): the stack has no OSRM, and without one the apps draw straight lines. Read-only
# GETs of a two-point route between demo addresses; nothing is written to QA. ROUTING_URL= (empty) turns it off.
ROUTING="${ROUTING_URL-https://api.qa.bhojango.com}"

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
EXPO_PUBLIC_ROUTING_URL=$ROUTING
ENV
  # R67: the restaurant app's 7-inch tablet lies on the counter (1920 x 1200): upright, the board's tabs don't fit.
  if [ "$KIND" = tablet-7in ]; then
    if [ "$app" = partner ]; then adb -s "$DEVICE" shell wm size 1920x1208; else adb -s "$DEVICE" shell wm size "$SIZE"; fi
    sleep 5
  fi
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
    partner) { data week "$LOGS/week.done" && data payouts && data board "$LOGS/board.json"; } || { cat "$LOGS/data-$app.log"; fail=1; } ;;
    rider) { data clear "$LOGS/board.json" && data week "$LOGS/week.done" && data payouts; } || { cat "$LOGS/data-$app.log"; fail=1; } ;;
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
    ok=0
    for try in 1 2; do  # an emulator hiccup gets one more go; a broken flow fails both
      adb -s "$DEVICE" logcat -c >/dev/null 2>&1
      if (cd "$OUT/run/$name" && timeout 600 maestro --device "$DEVICE" test -e STORE_DEVICE="$KIND" "$flow") > "$LOGS/$name.log" 2>&1; then
        echo "PASS $name (try $try)"; ok=1; break
      fi
      echo "FAIL $name (try $try)"; tail -30 "$LOGS/$name.log"
      adb -s "$DEVICE" exec-out screencap -p > "$LOGS/$name-failed.png" 2>/dev/null
      adb -s "$DEVICE" logcat -d -v time > "$LOGS/$name-logcat.log" 2>/dev/null
      last="$(ls -td "$HOME"/.maestro/tests/*/ 2>/dev/null | head -1)"
      [ -n "$last" ] && cp -r "$last" "$LOGS/$name-maestro-$try" 2>/dev/null
    done
    [ "$ok" = 1 ] || fail=1
  done
  [ -n "$TRACK" ] && kill "$TRACK" 2>/dev/null
  kill "$METRO" 2>/dev/null; wait "$METRO" 2>/dev/null
  pkill -f "expo start" 2>/dev/null; pkill -f "metro" 2>/dev/null; sleep 3
  # Maestro keeps takeScreenshot files in its run folders or the working directory, depending on the version.
  # Each app's run is after the last one's files were copied, so only newer ones are taken.
  raw="$OUT/store/$app/$KIND/raw"
  mkdir -p "$raw"
  find "$HOME/.maestro" "$OUT/run" -name 'store-*.png' -not -path '*/logs/*' -newer "$LOGS/install-$app.log" 2>/dev/null |
    while read -r f; do b="$(basename "$f")"; cp -f "$f" "$raw/${b#store-}"; done
  python3 "$ROOT/tools/mobile/store_crop.py" "$OUT" "$app" "$KIND" "$STATUS_BAR" || fail=1
done
# R78b: every store screenshot exactly 9:16 or 16:9, sides 320..3840 px (tools/mobile/store_size_check.py).
python3 "$ROOT/tools/mobile/store_size_check.py" "$OUT/store" || fail=1
exit $fail
