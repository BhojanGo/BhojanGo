"""R59E: run r59e_run.py for every app on the given emulators, both markets and all font scales, one Metro per app.

    python tools/mobile/r59e_matrix.py --phase before|after --worktree <repo checkout whose JS Metro serves>
        --devices emulator-5560:small,emulator-5562:pixel7 [--apps customer,partner,rider] [--markets us,in] [--fonts 1.0,1.3,2.0]
Devices run in parallel (one app at a time, so one Metro on 8089 serves them; each device has adb reverse 8081 -> 8089).
The tablet runs the partner app only (the customer and rider apps are phone apps).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
PHONE_ONLY = {"customer", "rider"}


def metro_up() -> bool:
    try:
        return b"packager-status:running" in urllib.request.urlopen("http://localhost:8089/status", timeout=3).read()
    except Exception:
        return False


def start_metro(worktree: Path, app: str, log: Path) -> subprocess.Popen:
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Get-NetTCPConnection -LocalPort 8089 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }"],
                   capture_output=True)
    time.sleep(3)
    env = dict(os.environ, CI="1")
    p = subprocess.Popen("npx expo start --port 8089 --clear", cwd=worktree / "apps" / app, shell=True, stdout=open(log, "w"), stderr=subprocess.STDOUT, env=env)
    for _ in range(90):
        if metro_up():
            warm_up()
            return p
        time.sleep(2)
    raise RuntimeError("Metro did not start")


def warm_up() -> None:
    """Build the bundle once before any device asks: a cold build takes minutes and the first launch of a pass would time out."""
    import urllib.request
    try:
        urllib.request.urlopen("http://localhost:8089/node_modules/expo-router/entry.bundle?platform=android&dev=true&minify=false", timeout=900).read(1)
    except Exception as e:  # the pass still runs; the first screens may be slow
        print("warm-up failed:", e, flush=True)


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--phase", required=True)
    a.add_argument("--worktree", required=True)
    a.add_argument("--devices", required=True)
    a.add_argument("--apps", default="customer,partner,rider")
    a.add_argument("--markets", default="us,in")
    a.add_argument("--fonts", default="1.0,1.3,2.0")
    a.add_argument("--lang", default="en")
    a.add_argument("--screens")
    a.add_argument("--log", default=str(Path(os.environ.get("TEMP", ".")) / "r59e_logs"))
    x = a.parse_args()
    logs = Path(x.log)
    logs.mkdir(parents=True, exist_ok=True)
    devices = [d.split(":") for d in x.devices.split(",")]
    for app in x.apps.split(","):
        runs = [(s, name) for s, name in devices if not (name == "tab" and app in PHONE_ONLY)]
        if not runs:
            continue
        metro = start_metro(Path(x.worktree), app, logs / f"metro_{x.phase}_{app}.log")
        try:
            import threading

            def walk(serial: str, name: str) -> None:
                subprocess.run(["adb", "-s", serial, "reverse", "tcp:8081", "tcp:8089"], capture_output=True)
                with open(logs / f"{x.phase}_{app}_{name}.log", "a", encoding="utf-8") as log:
                    for market in x.markets.split(","):
                        cmd = [sys.executable, "-X", "utf8", str(HERE / "r59e_run.py"), "-s", serial, "--app", app, "--device", name, "--market", market,
                               "--phase", x.phase, "--fonts", x.fonts, "--lang", x.lang, "--resume"] + (["--screens", x.screens] if x.screens else [])
                        subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)

            threads = [threading.Thread(target=walk, args=r) for r in runs]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        finally:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(metro.pid)], capture_output=True)
        print(time.strftime("%H:%M"), "done", app, flush=True)


if __name__ == "__main__":
    main()
