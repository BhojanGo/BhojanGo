#!/bin/bash
# R60: one pipeline leg on a running emulator (called by reactivecircus/android-emulator-runner).
#   r60_leg.sh <app> <device> <market> <lang> <fonts> <w> <h> <dpi> <apk> <out>
# Installs the QA release APK, sets the screen size and density of the device class, walks the app's screens
# (r59e_run.py), and exits 1 on any layout / wording / wrong-screen finding or a screen that was not reached.
set -u
APP=$1 DEV=$2 MARKET=$3 LANG_=$4 FONTS=$5 W=$6 H=$7 DPI=$8 APK=$9 OUT=${10} OPP=${11:-0} SCREENS=${12:--}
[ "$OPP" = 1 ] && export R60_OPPOSITE=1
cd "$(dirname "$0")/../.."
adb wait-for-device
for _ in $(seq 1 60); do [ "$(adb shell getprop sys.boot_completed | tr -d '\r')" = 1 ] && break; sleep 3; done
adb shell settings put global hide_error_dialogs 1
adb shell settings put global window_animation_scale 0
adb shell settings put global transition_animation_scale 0
adb shell settings put global animator_duration_scale 0
adb shell wm size "${W}x${H}"
adb shell wm density "$DPI"
adb install -r -g "$APK"
adb shell wm size; adb shell wm density
mkdir -p "$OUT"
python3 -X utf8 tools/mobile/r59e_run.py -s "$(adb get-serialno)" --app "$APP" --device "$DEV" --market "$MARKET" --phase after \
  --fonts "$FONTS" --lang "$LANG_" --root "$OUT" $([ "$SCREENS" != - ] && echo --screens "$SCREENS")
rc=$?
echo "r59e_run exit $rc"
exit $rc
