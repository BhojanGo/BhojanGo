"""R59 release-build numbers on a real phone (stdlib only; adb on PATH).

    python tools/mobile/r59_perf.py cold   -s SERIAL --pkg com.bhojango.app [-n 5]      am start -W x5, median (ms)
    python tools/mobile/r59_perf.py jank   -s SERIAL --pkg com.bhojango.app [--swipes 20]   gfxinfo reset, scripted swipes, janky %, p50/p90
    python tools/mobile/r59_perf.py size   <apk>                                      APK size (MB)

Run `jank` with the list to scroll (menu, board) already on screen. Debug builds say nothing about these numbers:
use the release APK (tools/android/build-apk.sh, VARIANT=release).
"""
from __future__ import annotations

import argparse
import re
import statistics
import subprocess
import time
from pathlib import Path


def adb(s: str, *a: str, timeout: int = 60) -> str:
    return subprocess.run(["adb", "-s", s, *a], capture_output=True, text=True, timeout=timeout).stdout


def launcher(s: str, pkg: str) -> str:
    out = adb(s, "shell", "cmd", "package", "resolve-activity", "--brief", pkg)
    return out.strip().splitlines()[-1]


def cold(a) -> None:
    comp = launcher(a.s, a.pkg)
    times = []
    for _ in range(a.n):
        adb(a.s, "shell", "am", "force-stop", a.pkg)
        time.sleep(2)
        out = adb(a.s, "shell", "am", "start", "-W", "-n", comp, timeout=90)
        m = re.search(r"TotalTime:\s*(\d+)", out)
        if m:
            times.append(int(m.group(1)))
        time.sleep(4)
    print(f"cold start ms {times} median {statistics.median(times) if times else None}")


def jank(a) -> None:
    adb(a.s, "shell", "dumpsys", "gfxinfo", a.pkg, "reset")
    size = re.search(r"(\d+)x(\d+)", adb(a.s, "shell", "wm", "size"))
    w, h = int(size.group(1)), int(size.group(2))
    for i in range(a.swipes):
        y0, y1 = (int(h * 0.75), int(h * 0.30)) if i % 4 < 3 else (int(h * 0.30), int(h * 0.75))
        adb(a.s, "shell", "input", "swipe", str(w // 2), str(y0), str(w // 2), str(y1), "250")
        time.sleep(0.4)
    out = adb(a.s, "shell", "dumpsys", "gfxinfo", a.pkg)
    for pat in (r"Total frames rendered: \d+", r"Janky frames: \d+ \([\d.]+%\)", r"50th percentile: \d+ms", r"90th percentile: \d+ms", r"95th percentile: \d+ms"):
        m = re.search(pat, out)
        print(m.group(0) if m else f"(no {pat})")


def size(a) -> None:
    print(f"{Path(a.apk).stat().st_size / 1e6:.1f} MB")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    for name, fn in (("cold", cold), ("jank", jank)):
        x = sp.add_parser(name)
        x.add_argument("-s", required=True)
        x.add_argument("--pkg", required=True)
        x.add_argument("-n", type=int, default=5)
        x.add_argument("--swipes", type=int, default=20)
        x.set_defaults(fn=fn)
    x = sp.add_parser("size")
    x.add_argument("apk")
    x.set_defaults(fn=size)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
