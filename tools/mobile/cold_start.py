"""R62: N cold starts in a row; does the app ever stay on its splash?

    python tools/mobile/cold_start.py -s <serial> --app customer|rider|partner [-n 50] [--wait 20] [--out cold-out] [--keep-data]

Each start is a clean one, as the screen pipeline makes it (r59e_run.launch_clean): `pm clear`, force-stop, the app locale, the
permissions, then r58_matrix.start_app (which waits out Android's remove-task kill and reports a lost process), and waits up to --wait seconds for the sign-in screen. A start that misses it is watched for up to
60 s more: "slow" if the sign-in screen then shows, "stuck" if not. Each miss keeps its [boot] lines (the app's start-up log,
packages/mobile-core/src/boot.ts), the app's other log lines and a screenshot in --out; summary.json has the counts and the
seconds per start. --keep-data: force-stop instead of pm clear (a real phone whose data should stay). Exit 1 on any miss.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r58_matrix as m  # noqa: E402

PKG = {"customer": "com.bhojango.app", "rider": "com.bhojango.rider", "partner": "com.bhojango.partner"}
SIGN_IN = "^(sign-in-screen|phone|sign-in-title|way-phone)$"


def boot_lines(serial: str) -> list[str]:
    out = m.sh(serial, "logcat -d -v time -s ReactNativeJS:V", timeout=60)
    return [ln.strip() for ln in out.splitlines() if "[boot]" in ln]


def one(serial: str, app: str, wait: float, keep: bool, locale: str) -> tuple[str, float, str]:
    pkg = PKG[app]
    if not keep:
        m.sh(serial, f"pm clear {pkg}")
    m.sh(serial, f"am force-stop {pkg}")
    if not keep:
        m.sh(serial, f"cmd locale set-app-locales {pkg} --locales {locale}")
        for p in ("ACCESS_FINE_LOCATION", "POST_NOTIFICATIONS"):
            m.sh(serial, f"pm grant {pkg} android.permission.{p}")
    m.sh(serial, "logcat -c")
    t = time.time()
    lost = m.start_app(serial, pkg)  # R62: the cause of the stuck splash was starting inside Android's remove-task kill
    started = f"process lost and started again {lost}x" if lost else "first try"
    if m.wait_for(serial, rid=SIGN_IN, seconds=wait) is not None:
        return "ok", time.time() - t, started
    if m.wait_for(serial, rid=SIGN_IN, seconds=60) is not None:
        return "slow", time.time() - t, started
    return "stuck", time.time() - t, started


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("-s", "--serial", required=True)
    p.add_argument("--app", default="customer", choices=sorted(PKG))
    p.add_argument("-n", type=int, default=50)
    p.add_argument("--wait", type=float, default=20)
    p.add_argument("--out", default="cold-out")
    p.add_argument("--keep-data", action="store_true")
    p.add_argument("--locale", default="en-US")
    a = p.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    m.sh(a.serial, "settings put global hide_error_dialogs 1")
    results: list[dict] = []
    for i in range(1, a.n + 1):
        verdict, secs, started = one(a.serial, a.app, a.wait, a.keep_data, a.locale)
        lines = boot_lines(a.serial)
        results.append({"start": i, "verdict": verdict, "seconds": round(secs, 1), "launch": started, "boot": lines})
        print(f"{a.app} start {i}/{a.n}: {verdict} in {secs:.1f} s; last [boot]: {lines[-1][-90:] if lines else 'none'}", flush=True)
        if verdict != "ok":
            stem = out / f"{a.app}_start{i:02d}_{verdict}"
            m.screencap(a.serial, stem.with_suffix(".png"))
            pid = m.sh(a.serial, f"pidof {PKG[a.app]}").strip()
            # everything since `am start` (the log was cleared just before) about the app, its process and the launch
            log = m.sh(a.serial, "logcat -d -v time -b main,system,crash,events", timeout=120)
            keep = [ln for ln in log.splitlines() if (pid and re.search(rf"\(\s*{pid}\)", ln)) or PKG[a.app] in ln
                    or re.search(r"Start proc|Killing|frozen|Force stopping|am_proc|am_kill|am_crash|am_anr|FATAL|libc|DEBUG\s*\(|"
                                 r"keystore|Zygote|LocaleManager|starting window|SplashScreen", ln, re.I)]
            stem.with_suffix(".full.log").write_text(log[-400000:], encoding="utf-8")
            top = m.sh(a.serial, "dumpsys activity activities | grep -m3 -E 'topResumedActivity|mResumedActivity'").strip()
            stem.with_suffix(".log").write_text(
                f"am start: {started}\npid {pid or 'none'}; top: {top}\n"
                + "\n".join(lines) + "\n--- app and system lines ---\n" + "\n".join(keep[-400:]), encoding="utf-8")
    times = [r["seconds"] for r in results if r["verdict"] == "ok"]
    summary = {"app": a.app, "starts": a.n, "ok": sum(r["verdict"] == "ok" for r in results),
               "slow": sum(r["verdict"] == "slow" for r in results), "stuck": sum(r["verdict"] == "stuck" for r in results),
               "process_lost": sum(r["launch"] != "first try" for r in results),
               "median_s": round(statistics.median(times), 1) if times else None, "max_ok_s": max(times) if times else None,
               "results": results}
    (out / f"summary_{a.app}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(f"{a.app}: {summary['ok']}/{a.n} reached the sign-in screen within {a.wait:.0f} s, {summary['slow']} slow, {summary['stuck']} stuck, "
          f"{summary['process_lost']} new process lost to Android and started again; "
          f"median {summary['median_s']} s, slowest {summary['max_ok_s']} s", flush=True)
    sys.exit(0 if summary["ok"] == a.n else 1)


if __name__ == "__main__":
    main()
