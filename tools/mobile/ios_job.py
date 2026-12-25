"""R64: one iOS job of the screen pipeline: ONE simulator (an iPhone or iPad model) walks several legs of one app, then the iOS-only
checks (ios_checks.py); with IOS_SIMS=2 two simulators of that model walk the legs side by side. The iOS twin of r61_job.py; the walk is the same r59e_run.py, driven through ios_matrix.py.

    JOB='<json job from r60_matrix.py --platform ios>' python3 tools/mobile/ios_job.py --out leg-out

Waits for this run's artifact ios-<app> (the simulator build of the ios-app job), boots the job's simulator model with the software
keyboard on, installs the app, starts Appium (XCUITest), then per leg: language and region, orientation (iPad), r59e_run.py for its
text sizes (Dynamic Type), market and language. Exit 1 when any leg or check had a finding or a missing screen.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
from r60_matrix import IOS_DEVICES  # noqa: E402

BUNDLE = {"customer": "com.bhojango.app", "rider": "com.bhojango.rider", "partner": "com.bhojango.partner"}
LOCALE = {"en": None, "te": "te_IN", "hi": "hi_IN", "ta": "ta_IN", "es": "es_US"}


def say(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def run(*a: str, timeout: int = 600, check: bool = False) -> str:
    p = subprocess.run(list(a), capture_output=True, text=True, timeout=timeout)
    if check and p.returncode:
        raise SystemExit(f"{' '.join(a[:4])} failed: {(p.stderr or p.stdout)[-400:]}")
    return p.stdout


def sign_for_keychain(app_path: Path) -> None:
    """Sign the simulator build ad hoc with a keychain entitlement. The build is unsigned (CODE_SIGNING_ALLOWED=NO: no Apple
    account), and an unsigned app's keychain writes fail on iOS: expo-secure-store's setValueWithKeyAsync, so a test link's
    session was never kept and every signed-in screen showed the sign-in screen. A simulator accepts any ad hoc signature."""
    bundle = run("/usr/libexec/PlistBuddy", "-c", "Print :CFBundleIdentifier", str(app_path / "Info.plist")).strip()
    ent = app_path.parent / "keychain.entitlements"
    ent.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>application-identifier</key><string>SIMULATOR.{bundle}</string>
<key>keychain-access-groups</key><array><string>SIMULATOR.{bundle}</string></array>
</dict></plist>
""", encoding="utf-8")
    nested = sorted([*app_path.glob("Frameworks/*.framework"), *app_path.glob("Frameworks/*.dylib"), *app_path.glob("PlugIns/*.appex")],
                    key=lambda q: -len(q.parts))
    for q in nested:
        run("codesign", "--force", "--sign", "-", "--timestamp=none", str(q))
    run("codesign", "--force", "--sign", "-", "--timestamp=none", "--entitlements", str(ent), str(app_path), check=True)
    say(f"signed ad hoc for the keychain: {bundle} ({len(nested)} nested)")


def wait_app(app: str, dest: Path, minutes: int = 90) -> Path:
    """This run's ios-<app> artifact (the zipped .app of the ios-app job), unzipped when it appears."""
    cached = ROOT / ".ios" / f"{app}.app.zip"  # restored from the build cache by the workflow (no build ran this time)
    if cached.exists():
        dest.mkdir(parents=True, exist_ok=True)
        run("ditto", "-x", "-k", str(cached), str(dest), check=True)
        apps = sorted(dest.rglob("*.app"))
        if apps:
            say(f"{app}: the cached build")
            return apps[0]
    repo, rid = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"]
    end = time.time() + minutes * 60
    while time.time() < end:
        names = run("gh", "api", f"repos/{repo}/actions/runs/{rid}/artifacts?per_page=100", "--jq", ".artifacts[].name").split()
        if f"ios-{app}" in names:
            dest.mkdir(parents=True, exist_ok=True)
            run("gh", "run", "download", rid, "-R", repo, "-n", f"ios-{app}", "-D", str(dest), timeout=900)
            for z in dest.glob("*.zip"):
                run("ditto", "-x", "-k", str(z), str(dest), check=True)
            apps = sorted(dest.rglob("*.app"))
            if apps:
                return apps[0]
            say("artifact had no .app, again")
        state = run("gh", "api", f"repos/{repo}/actions/runs/{rid}/jobs?per_page=100", "--jq",
                    f'.jobs[] | select(.name == "iOS ({app})") | .conclusion').strip()
        if state in ("failure", "cancelled", "skipped"):
            raise SystemExit(f"the iOS build for {app} ended {state}: nothing to walk")
        time.sleep(15)
    raise SystemExit(f"ios-{app} did not appear within {minutes} minutes")


def boot(model: str, name: str = "walk") -> str:
    runtime = json.loads(run("xcrun", "simctl", "list", "runtimes", "-j"))["runtimes"]
    ios = sorted((r for r in runtime if r.get("isAvailable") and r["identifier"].startswith("com.apple.CoreSimulator.SimRuntime.iOS")),
                 key=lambda r: [int(x) for x in r["version"].split(".")])[-1]
    types = json.loads(run("xcrun", "simctl", "list", "devicetypes", "-j"))["devicetypes"]
    t = next((d["identifier"] for d in types if d["name"] == model), None)
    if not t:
        raise SystemExit(f"no simulator model {model!r}; have: {', '.join(d['name'] for d in types if 'iP' in d['name'])}")
    # the software keyboard, as on a phone (a Mac keyboard "connected" to the simulator hides it)
    run("defaults", "write", "com.apple.iphonesimulator", "ConnectHardwareKeyboard", "-bool", "false")
    udid = run("xcrun", "simctl", "create", name, t, ios["identifier"], check=True).strip()
    run("xcrun", "simctl", "boot", udid, check=True)
    run("xcrun", "simctl", "bootstatus", udid, "-b", timeout=900)
    for k, v in (("com.apple.Preferences", ["KeyboardAutocorrection", "-bool", "false"]), ("com.apple.Preferences", ["KeyboardPrediction", "-bool", "false"])):
        run("xcrun", "simctl", "spawn", udid, "defaults", "write", k, *v)
    say(f"simulator {model} ({ios['name']}) booted: {udid}")
    return udid


def appium_up() -> None:
    log = open(Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "appium.log", "w")
    subprocess.Popen(["appium", "--port", "4723", "--log-level", "warn"], stdout=log, stderr=subprocess.STDOUT)
    for _ in range(60):
        try:
            urllib.request.urlopen("http://127.0.0.1:4723/status", timeout=3)
            return
        except Exception:  # noqa: BLE001
            time.sleep(2)
    raise SystemExit("Appium did not start")


def split_legs(legs: list, n: int) -> list[list]:
    """The legs over n simulators: longest first (text size and screen count), each to the least loaded."""
    cost = lambda leg: (len(leg["fonts"].split(",")) * (len(leg["screens"].split(",")) if leg.get("screens", "-") != "-" else 40))  # noqa: E731
    out, load = [[] for _ in range(n)], [0] * n
    for i, leg in sorted(enumerate(legs), key=lambda x: -cost(x[1])):
        k = load.index(min(load))
        out[k].append((i, leg))
        load[k] += cost(leg)
    return [sorted(x, key=lambda y: y[0]) for x in out if x]


def wda_dir(slot: int) -> str | None:
    """Simulator `slot`'s WebDriverAgent build folder: the first uses the cached one; the others a copy (one build per xcodebuild)."""
    base = os.environ.get("WDA_DERIVED")
    if not base or slot == 0:
        return base
    mine = f"{base}{slot}"
    if Path(base, "Build", "Products").exists() and not Path(mine).exists():
        run("cp", "-R", base, mine, timeout=300)
    return mine


def walk_legs(slot: int, udid: str, app: str, app_path: Path, legs: list, out: str, alerts: Path, timings: list) -> int:
    rc = 0
    wda = wda_dir(slot)
    for i, leg in legs:
        ts = time.time()
        dev = IOS_DEVICES[leg["device"]]
        loc = LOCALE.get(leg["lang"])
        langs = [leg["lang"]] if loc else ["en"]
        run("xcrun", "simctl", "spawn", udid, "defaults", "write", "-g", "AppleLanguages", "-array", *langs)
        run("xcrun", "simctl", "spawn", udid, "defaults", "write", "-g", "AppleLocale", loc or ("en_IN" if leg["market"] == "in" else "en_US"))
        env = dict(os.environ, R64_PLATFORM="ios", IOS_UDID=udid, IOS_BUNDLE=BUNDLE[app], IOS_APP=str(app_path),
                   IOS_DEVICE=json.dumps(dev), IOS_ALERT_LOG=str(alerts), APPIUM_URL="http://127.0.0.1:4723",
                   IOS_WDA_PORT=str(8100 + slot), R60_PHONE_INDEX=str(int(os.environ.get("R60_PHONE_INDEX", "0")) * 20 + i))
        if wda:
            env["WDA_DERIVED"] = wda
        env.pop("R60_OPPOSITE", None)
        cmd = [sys.executable, "-X", "utf8", "tools/mobile/r59e_run.py", "-s", udid, "--app", app, "--device", leg["device"],
               "--market", leg["market"], "--phase", "after", "--fonts", leg["fonts"], "--lang", leg["lang"], "--root", out]
        only = os.environ.get("IOS_SCREENS") or leg.get("screens", "-")  # IOS_SCREENS: a quick run of a few screens
        if only != "-":
            cmd += ["--screens", only]
        say(f"[sim {slot}] leg {i + 1}: {leg['name']} fonts {leg['fonts']}")
        try:  # a leg that hangs must not eat the job: the job still ends, with its pictures and log uploaded
            code = subprocess.run(cmd, env=env, timeout=int(os.environ.get("IOS_LEG_MIN", "40")) * 60).returncode
        except subprocess.TimeoutExpired:
            say(f"[sim {slot}] leg {leg['name']}: stopped after {os.environ.get('IOS_LEG_MIN', '40')} min")
            code = 124
        rc |= 1 if code else 0
        timings.append((leg["name"], leg["fonts"], round((time.time() - ts) / 60, 1), code))
        say(f"[sim {slot}] leg {leg['name']}: exit {code} in {timings[-1][2]} min")
    return rc


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="leg-out")
    a = p.parse_args()
    job = json.loads(os.environ["JOB"])
    app = job["app"]
    os.chdir(ROOT)
    t0 = time.time()
    # IOS_SIMS simulators side by side (GitHub runs 5 macOS jobs at a time: two walks a runner halve the iOS minutes)
    groups = split_legs(job["legs"], max(1, int(os.environ.get("IOS_SIMS", "1"))))
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(len(groups)) as pool:  # booted side by side (a boot is minutes)
        udids = list(pool.map(lambda k: boot(job["profile"], f"walk{k}"), range(len(groups))))
    app_path = wait_app(app, ROOT / ".ios" / app)
    sign_for_keychain(app_path)
    say(f"{app_path.name} ready after {time.time() - t0:.0f} s")
    for udid in udids:
        run("xcrun", "simctl", "install", udid, str(app_path), check=True, timeout=600)
    appium_up()
    t2 = time.time()
    timings: list = []
    alerts = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / f"alerts_{app}.jsonl"
    with ThreadPoolExecutor(len(groups)) as pool:
        futs = [pool.submit(walk_legs, k, udids[k], app, app_path, g, a.out, alerts, timings) for k, g in enumerate(groups)]
        rc = 0
        for f in futs:
            rc |= f.result()
    if job.get("checks"):  # the iOS-only checks, once per app (the first leg's device and market)
        first = job["legs"][0]
        env = dict(os.environ, R64_PLATFORM="ios", IOS_UDID=udids[0], IOS_BUNDLE=BUNDLE[app], IOS_APP=str(app_path),
                   IOS_DEVICE=json.dumps(IOS_DEVICES[first["device"]]), IOS_ALERT_LOG=str(alerts), APPIUM_URL="http://127.0.0.1:4723",
                   IOS_WDA_PORT="8100")
        r = subprocess.run([sys.executable, "-X", "utf8", "tools/mobile/ios_checks.py", "--app", app, "--device", first["device"],
                            "--market", first["market"], "--root", a.out], env=env)
        rc |= 1 if r.returncode else 0
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / f"timing_{job['name']}.json").write_text(json.dumps({"job": job["name"], "sims": len(groups), "legs": timings,
                                                                         "apk_wait_minutes": round((t2 - t0) / 60, 1),
                                                                         "walk_minutes": round((time.time() - t2) / 60, 1)}), encoding="utf-8")
    sys.exit(rc)


if __name__ == "__main__":
    main()
