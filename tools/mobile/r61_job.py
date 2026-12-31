"""R61 speed: one emulator job of the screen pipeline walks several legs on ONE booted emulator (r60_matrix.pack).

    JOB='<json job from r60_matrix.py --jobs>' python3 tools/mobile/r61_job.py --out leg-out [--apk .apk/<app>-release.apk]

Called by reactivecircus/android-emulator-runner once the emulator has booted. While the emulator boots the APK may still be
building in the same run: with R61_WAIT_APK=1 (and GH_TOKEN, GITHUB_REPOSITORY, GITHUB_RUN_ID) this waits for the run's artifact
apk-<app> and downloads it, so each app's legs start the moment its own APK is ready. Then, per leg: the device's screen size and
density, and r59e_run.py for its text sizes, market, language and side (R60_OPPOSITE). Every leg runs even when an earlier one has
findings; exit 1 when any leg had a finding or a missing screen.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def say(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def adb(*a: str, timeout: int = 120) -> str:
    return subprocess.run(["adb", *a], capture_output=True, text=True, timeout=timeout).stdout


def wait_apk(app: str, dest: Path, minutes: int = 50) -> Path:
    """The run's apk-<app> artifact (uploaded by the APK job of this same run), downloaded when it appears."""
    apk = dest / f"{app}-release.apk"
    if apk.exists():
        return apk
    repo, run = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"]
    end = time.time() + minutes * 60
    while time.time() < end:
        names = subprocess.run(["gh", "api", f"repos/{repo}/actions/runs/{run}/artifacts?per_page=100", "--jq", ".artifacts[].name"],
                               capture_output=True, text=True).stdout.split()
        if f"apk-{app}" in names:
            dest.mkdir(parents=True, exist_ok=True)
            r = subprocess.run(["gh", "run", "download", run, "-R", repo, "-n", f"apk-{app}", "-D", str(dest)], capture_output=True, text=True)
            if r.returncode == 0 and apk.exists():
                return apk
            say("download failed, again:", r.stderr.strip()[:200])
        jobs = subprocess.run(["gh", "api", f"repos/{repo}/actions/runs/{run}/jobs?per_page=100", "--jq",
                               f'.jobs[] | select(.name == "APK ({app})") | .conclusion'], capture_output=True, text=True).stdout.strip()
        if jobs in ("failure", "cancelled", "skipped"):
            raise SystemExit(f"the APK job for {app} ended {jobs}: nothing to walk")
        time.sleep(10)
    raise SystemExit(f"apk-{app} did not appear within {minutes} minutes")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="leg-out")
    p.add_argument("--apk", default="")
    a = p.parse_args()
    job = json.loads(os.environ["JOB"])
    app = job["app"]
    os.chdir(ROOT)
    t0 = time.time()
    adb("wait-for-device")
    for _ in range(60):
        if adb("shell", "getprop", "sys.boot_completed").strip() == "1":
            break
        time.sleep(3)
    for k, v in (("global", "hide_error_dialogs 1"), ("global", "window_animation_scale 0"), ("global", "transition_animation_scale 0"),
                 ("global", "animator_duration_scale 0")):
        adb("shell", f"settings put {k} {v}")
    say(f"emulator ready in {time.time() - t0:.0f} s")
    t1 = time.time()
    apk = Path(a.apk) if a.apk else wait_apk(app, ROOT / ".apk")
    say(f"APK {apk.name} ready after {time.time() - t1:.0f} s of waiting")
    out = adb("install", "-r", "-g", str(apk), timeout=300)
    if "Success" not in out:
        raise SystemExit(f"install failed: {out[-300:]}")
    serial = adb("get-serialno").strip()
    if job.get("mode") == "coldstart":  # R62: N clean starts in a row, no legs (tools/mobile/cold_start.py)
        t2 = time.time()
        r = subprocess.run([sys.executable, "-X", "utf8", "tools/mobile/cold_start.py", "-s", serial, "--app", app,
                            "-n", os.environ.get("COLD_STARTS", "50"), "--out", a.out])
        Path(a.out).mkdir(parents=True, exist_ok=True)
        (Path(a.out) / f"timing_{job['name']}.json").write_text(json.dumps({"job": job["name"], "legs": [], "apk_wait_minutes": round((t2 - t1) / 60, 1),
                                                                             "walk_minutes": round((time.time() - t2) / 60, 1)}), encoding="utf-8")
        sys.exit(r.returncode)
    t2 = time.time()
    rc = 0
    timings = []
    turns = 0
    launcher_on = True
    home = adb("shell", "cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME").strip().splitlines()
    launcher = home[-1].split("/")[0] if home and "/" in home[-1] else ""
    for i, leg in enumerate(job["legs"]):
        ts = time.time()
        adb("shell", f"wm size {leg['w']}x{leg['h']}")
        adb("shell", f"wm density {leg['dpi']}")
        # R83: a leg matched to a real phone also takes its navigation (gestures or three buttons) and how it is turned (the S21
        # set to a 7" tablet on its side: user rotation 1); the next leg without a turn goes back upright
        if leg.get("nav"):
            adb("shell", f"cmd overlay enable-exclusive --category com.android.internal.systemui.navbar.{leg['nav']}")
        # R83: the bars of a phone set to a 7" size (the S21 shows a plain navigation bar, no taskbar): the launcher that draws the
        # taskbar is turned off for that leg (a matched leg), back on for the next one
        want_bar = "rot" not in leg
        if launcher and want_bar != launcher_on:
            adb("shell", f"pm {'enable' if want_bar else 'disable-user --user 0'} {launcher}")
            launcher_on = want_bar
        # R83: a tablet-sized screen turns by the sensor (the app's lock is "either way"), so the emulator is turned (the console's
        # rotate: 90 degrees a time) as a person turns the tablet; the rotation lock follows for apps that read it
        rot = int(leg.get("rot", 0))
        for _ in range((rot - turns) % 4):
            adb("emu", "rotate")
        turns = rot
        adb("shell", f"cmd window user-rotation lock {rot}")
        time.sleep(3 if leg.get("nav") or rot else 0)
        if "rot" in leg:
            shown = adb("shell", "dumpsys window displays | grep -m1 -o 'mCurrentRotation=[A-Z_0-9]*'").strip()
            say(f"leg {leg['name']}: wanted rotation {rot}, {shown or 'rotation unknown'}; launcher {'on' if launcher_on else 'off'} ({launcher or 'none'})")
        env = dict(os.environ, R60_PHONE_INDEX=str(int(os.environ.get("R60_PHONE_INDEX", "0")) * 20 + i))
        env.pop("R60_OPPOSITE", None)
        if leg.get("opposite") == "1":
            env["R60_OPPOSITE"] = "1"
        cmd = [sys.executable, "-X", "utf8", "tools/mobile/r59e_run.py", "-s", serial, "--app", app, "--device", leg["device"],
               "--market", leg["market"], "--phase", "after", "--fonts", leg["fonts"], "--lang", leg["lang"], "--root", a.out]
        if leg.get("screens", "-") != "-":
            cmd += ["--screens", leg["screens"]]
        say(f"leg {i + 1}/{len(job['legs'])}: {leg['name']} fonts {leg['fonts']}")
        r = subprocess.run(cmd, env=env)
        rc |= 1 if r.returncode else 0
        timings.append((leg["name"], leg["fonts"], round((time.time() - ts) / 60, 1), r.returncode))
        say(f"leg {leg['name']} fonts {leg['fonts']}: exit {r.returncode} in {timings[-1][2]} min")
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / f"timing_{job['name']}.json").write_text(json.dumps({"job": job["name"], "legs": timings,
                                                                         "apk_wait_minutes": round((t2 - t1) / 60, 1),
                                                                         "walk_minutes": round((time.time() - t2) / 60, 1)}), encoding="utf-8")
    say("job timings:", json.dumps(timings))
    sys.exit(rc)


if __name__ == "__main__":
    main()
