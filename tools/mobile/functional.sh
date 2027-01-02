#!/bin/bash
# R42 functional validation of one app: every Maestro flow its functions name (tools/sweep/functional/app_flows.py),
# on an Android emulator, against a throwaway stack. Runs on GitHub Actions (.github/workflows/app-screens.yml, suite
# "functional"), never against QA. The logic is tools/mobile/e2e.sh's (hours open, OTP counters reset, rider geo fix,
# "isn't responding" dialogs), plus the flows that need core-api stopped, run last.
#   tools/mobile/functional.sh <app>           (env: OUT, DEVICE, ONLY="flow flow" for a subset,
#                                               SHARD=k/N: only the k-th of N equal runs of the flow list, each on its own
#                                               emulator and stack; the core-api-down flows run in the last one)
# Results: $OUT/results-<app>.txt, one line per flow ("PASS customer/r42-bill-in #1", "FAIL ...: why"; index.py reads them),
# $OUT/flaky-<app>.txt (flows that failed once and passed on the retry), logs in $OUT/logs, screenshots in $OUT/apps/<app>/.
set -u
APP="${1:?usage: functional.sh <customer|rider|partner>}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DEVICE="${DEVICE:-emulator-5554}"
OUT="${OUT:-$ROOT/functional-out}"
SHARD="${SHARD:-1/1}"; K="${SHARD%/*}"; N="${SHARD#*/}"
TAG="$APP"; [ "$N" != 1 ] && TAG="$APP-$K"   # results-customer-2.txt: index.py reads every results-*.txt
LOGS="$OUT/logs"; SHOTS="$OUT/apps/$APP"; RESULTS="$OUT/results-$TAG.txt"; FLAKY="$OUT/flaky-$TAG.txt"
mkdir -p "$LOGS" "$SHOTS" "$OUT/work"
: > "$RESULTS"; : > "$FLAKY"
COMPOSE="docker compose -f $ROOT/infra/docker/compose.yaml"

# Tests never write to QA or production: the stack must be this machine's (and on a test database).
python3 "$ROOT/tools/target_guard.py" api http://localhost:8001 http://localhost:8004 || exit 3

case "$APP" in customer) pkg=com.bhojango.app ;; *) pkg="com.bhojango.$APP" ;; esac
adb -s "$DEVICE" logcat -G 16M >/dev/null 2>&1
for s in hide_error_dialogs:1 window_animation_scale:0 transition_animation_scale:0 animator_duration_scale:0; do
  adb -s "$DEVICE" shell settings put global "${s%%:*}" "${s##*:}" >/dev/null 2>&1
done
sh "$ROOT/tools/mobile/metro-host.sh" "$DEVICE"   # before adb reverse: adb root drops it
reverse() { for p in 8081 8001 8004 8006 3000; do adb -s "$DEVICE" reverse tcp:$p tcp:$p >/dev/null 2>&1; done; }
reverse
adb -s "$DEVICE" install -r "$ROOT/.apk/$APP-debug.apk" > "$LOGS/install-$APP.log" 2>&1 || { echo "install $APP failed"; cat "$LOGS/install-$APP.log"; exit 1; }

cat > "$ROOT/apps/$APP/.env.local" <<EOF
EXPO_PUBLIC_APP_ENV=local
EXPO_PUBLIC_ENV=local
EXPO_PUBLIC_CORE_URL=http://localhost:8001
EXPO_PUBLIC_REALTIME_URL=http://localhost:8004
EXPO_PUBLIC_WEB_URL=http://localhost:3000
EOF
echo "== $APP: Metro"
(cd "$ROOT/apps/$APP" && CI=1 exec pnpm exec expo start -c --port 8081) > "$LOGS/metro-$APP.log" 2>&1 &
METRO=$!
trap 'kill $METRO 2>/dev/null' EXIT
end=$(( $(date +%s) + 240 ))
until curl -s -m 3 localhost:8081/status | grep -q running || [ "$(date +%s)" -ge "$end" ]; do sleep 3; done
sh "$ROOT/tools/mobile/warm-up.sh" "$DEVICE" "$pkg" "$LOGS/metro-$APP.log" 600
# The rider waits near Spice Route Kitchen, Madhapur (emulator GPS: longitude latitude); the others set their own location.
adb -s "$DEVICE" emu geo fix 78.3925 17.4495 >/dev/null

# The photo picker flows ("Choose photo" then a "Photo taken..." tile) need photos in the gallery; a fresh emulator has none.
adb -s "$DEVICE" shell mkdir -p /sdcard/DCIM/Camera
for i in 1 2 3; do
  adb -s "$DEVICE" shell screencap -p /sdcard/DCIM/Camera/IMG_ci_$i.png
  adb -s "$DEVICE" shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard/DCIM/Camera/IMG_ci_$i.png >/dev/null 2>&1
done

# r39-permit-us picks "permit.png" from Downloads (its header: "the runner pushes it").
adb -s "$DEVICE" shell screencap -p /sdcard/Download/permit.png
adb -s "$DEVICE" shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard/Download/permit.png >/dev/null 2>&1

# A busy host can leave an "isn't responding" dialog over everything: answer it before each flow (as e2e.sh does).
dismiss_anr() {
  focus="$(timeout 10 adb -s "$DEVICE" shell dumpsys window 2>/dev/null | grep "mCurrentFocus=")"
  case "$focus" in
    *"Not Responding: com.android.systemui"*)
      echo "restarting System UI (it stopped responding)"
      timeout 15 adb -s "$DEVICE" root >/dev/null 2>&1; sleep 3
      timeout 10 adb -s "$DEVICE" shell pkill -f com.android.systemui >/dev/null 2>&1; sleep 8
      reverse ;;
    *"Application Not Responding"*)
      echo "dismissing an 'isn't responding' dialog"
      timeout 10 adb -s "$DEVICE" shell input keyevent KEYCODE_BACK >/dev/null 2>&1; sleep 2 ;;
  esac
}

# R87: the menu import flows choose files from Downloads: made again for each try (new dish names each time). The
# template they tap opens in Chrome, whose first-run screens are switched off.
import_files() {
  d="$OUT/work/import-$1"
  python3 "$ROOT/tools/mobile/menu_import_files.py" "$1" "$d"
  adb -s "$DEVICE" shell "rm -f /sdcard/Download/menu-template*"  # an earlier try's download: Chrome would ask again
  for file in "$d"/*; do
    adb -s "$DEVICE" push "$file" /sdcard/Download/ >/dev/null
    adb -s "$DEVICE" shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d "file:///sdcard/Download/$(basename "$file")" >/dev/null 2>&1
  done
  adb -s "$DEVICE" shell "echo '_ --disable-fre --no-default-browser-check --no-first-run' > /data/local/tmp/chrome-command-line"
  adb -s "$DEVICE" shell am set-debug-app --persistent com.android.chrome >/dev/null 2>&1
}

# run_flow <flow>: one try; 0 on PASS. The log of try N is $LOGS/<app>-<flow>-tryN.log.
run_flow() {
  dismiss_anr
  $COMPOSE exec -T redis sh -c "redis-cli -n 0 --scan --pattern 'otp_*' | xargs -r redis-cli -n 0 del" >/dev/null 2>&1
  adb -s "$DEVICE" logcat -c >/dev/null 2>&1
  case "$1" in r87-menu-import-*) import_files "${1##*-}" ;; esac
  (cd "$OUT/work" && timeout 900 maestro --device "$DEVICE" test "$ROOT/apps/$APP/.maestro/$1.yaml") > "$LOGS/$APP-$1-try$2.log" 2>&1
}
# Why it failed, from Maestro's log: the line after the last failed step, else the last lines.
why() { grep -iE "assertion|not found|failed|timed out|error" "$1" | grep -v "^$" | tail -1 | cut -c1-140 | tr -d '\r|' ; }

fail=0; flaky=0
do_flow() {
  f="$1"
  if run_flow "$f" 1; then echo "PASS $APP/$f #1" >> "$RESULTS"; echo "PASS $f"
  else
    adb -s "$DEVICE" exec-out screencap -p > "$LOGS/$APP-$f-try1-failed.png" 2>/dev/null
    adb -s "$DEVICE" logcat -d -v threadtime > "$LOGS/$APP-$f-try1-logcat.log" 2>/dev/null
    echo "RETRY $f (infra flake? one retry)"; tail -15 "$LOGS/$APP-$f-try1.log"
    if run_flow "$f" 2; then
      echo "PASS $APP/$f #1" >> "$RESULTS"; echo "$f" >> "$FLAKY"; flaky=$((flaky+1)); echo "PASS $f (on retry: flaky)"
    else
      msg="$(why "$LOGS/$APP-$f-try2.log")"
      echo "FAIL $APP/$f #1: ${msg:-see logs/$APP-$f-try2.log}" >> "$RESULTS"; fail=$((fail+1)); echo "FAIL $f"
      adb -s "$DEVICE" exec-out screencap -p > "$LOGS/$APP-$f-failed.png" 2>/dev/null
      adb -s "$DEVICE" logcat -d -v threadtime > "$LOGS/$APP-$f-logcat.log" 2>/dev/null
    fi
  fi
}

python3 "$ROOT/tools/mobile/hours.py" open >/dev/null
MAIN="${ONLY:-$(python3 "$ROOT/tools/sweep/functional/app_flows.py" "$APP" main | tr -d '\r')}"
if [ -n "${ONLY:-}" ] && [ "$K" != 1 ]; then MAIN=""   # a chosen subset runs in the first part only
elif [ -z "${ONLY:-}" ] && [ "$N" != 1 ]; then  # the k-th contiguous run of the list (keeps each flow's neighbours)
  MAIN="$(echo $MAIN | tr ' ' '\n' | awk -v k="$K" -v n="$N" '{a[NR]=$0} END {per=int((NR+n-1)/n); for (i=(k-1)*per+1; i<=k*per && i<=NR; i++) print a[i]}')"
fi
for f in $MAIN; do do_flow "$f"; done

# The flows that need core-api stopped. The api-down flow starts signed in (as an earlier flow left the app): sign in once more.
DOWN="$(python3 "$ROOT/tools/sweep/functional/app_flows.py" "$APP" down | tr -d '\r')"
if [ -z "${ONLY:-}" ] && [ -n "$DOWN" ] && [ "$K" = "$N" ]; then
  run_flow sign-in-email 0 >/dev/null 2>&1   # not counted: its own result is the main run's
  $COMPOSE stop core-api >/dev/null
  for f in $DOWN; do do_flow "$f"; done
  $COMPOSE start core-api >/dev/null; $COMPOSE up -d --wait --no-recreate core-api >/dev/null 2>&1
fi
python3 "$ROOT/tools/mobile/hours.py" close >/dev/null 2>&1

# Maestro writes takeScreenshot files under the run's folder (~/.maestro/tests/...) or the working directory,
# depending on its version: gather docs/screenshots/$APP/*.png from both (the names index.py looks for).
for f in $(find "$HOME/.maestro/tests" "$OUT/work" -path "*docs/screenshots/$APP/*.png" 2>/dev/null); do cp -f "$f" "$SHOTS/"; done
total=$(wc -l < "$RESULTS")
echo "== $TAG: $total flows, $fail FAIL, $flaky flaky (passed on the retry)"
exit 0
