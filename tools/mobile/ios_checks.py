"""R64: the iOS-only checks of a screen-pipeline job, once per app after its legs (tools/mobile/ios_job.py).

    R64_PLATFORM=ios IOS_...=... python3 tools/mobile/ios_checks.py --app customer --device iphone16 --market us --root leg-out

- ios-permission-texts: every permission the app asks for has its own purpose text in the built Info.plist (not Expo's generic
  "Allow $(PRODUCT_NAME) to ..."), and each permission prompt that showed during the walk (IOS_ALERT_LOG) carries that text.
  A clean install with nothing granted is opened once at its home screen, so the prompts the app asks on its own show here too.
- ios-push-closed: with the app closed, a simulated push (xcrun simctl push) shows as a banner on the home screen.
- ios-back-swipe: a screen opened on top of another goes back with the swipe from the left edge.
Each check is a "screen" of the leg (a picture and findings) in <root>/<app>/<device>/f1.0/after/summary_<market>_checks.json.
"""
from __future__ import annotations

import argparse
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

os.environ["R64_PLATFORM"] = "ios"
sys.path.insert(0, str(Path(__file__).parent))
import ios_matrix as m  # noqa: E402
import r59e_run as walk  # noqa: E402

USAGE = re.compile(r"^NS\w+UsageDescription$")
GENERIC = re.compile(r"\$\(PRODUCT_NAME\)|^Allow .* to \w+ your", re.I)  # a library's stock text ("Allow X to detect your ...")
# a pushed screen over the app's base screen, for the back swipe
BACK = {"customer": ("search", r"^search-input$"), "rider": ("documents", r"^(checklist|checklist-refresh)$"), "partner": ("account", r"^account-screen$")}


def permission_texts(app_path: Path, alert_log: Path) -> tuple[list[dict], dict]:
    info = plistlib.loads((app_path / "Info.plist").read_bytes())
    texts = {k: v for k, v in info.items() if USAGE.match(k)}
    found = []
    for k, v in texts.items():
        if not str(v).strip() or GENERIC.search(str(v)):
            found.append({"rule": "permission-text", "node": k, "bounds": None, "detail": f"no purpose of its own: {str(v)[:80]}"})
    seen = [json.loads(ln) for ln in alert_log.read_text(encoding="utf-8").splitlines() if ln.strip()] if alert_log.exists() else []
    for a in seen:
        body = a.get("text") or ""
        if re.search(r"Location|Camera|Photos|Microphone", body) and not any(str(v) in body for v in texts.values()):
            found.append({"rule": "permission-text", "node": body.split("\n")[0][:60], "bounds": None,
                          "detail": "the prompt does not carry the app's purpose text"})
    return found, {"plist": texts, "prompts": [a.get("text") for a in seen]}


def springboard_text() -> str:
    m._wda("POST", "/appium/settings", {"settings": {"defaultActiveApplication": "com.apple.springboard"}})
    try:
        r = m._wda("GET", "/source")
        return r.get("value") if isinstance(r.get("value"), str) else ""
    finally:
        m._wda("POST", "/appium/settings", {"settings": {"defaultActiveApplication": m.BUNDLE}})


def push_closed(udid: str, out_png: Path) -> list[dict]:
    if not shutil.which("applesimutils"):  # the grant tool is missing: say so (a push to an app never allowed to notify shows nothing)
        return [{"rule": "push-closed", "node": "banner", "bounds": None, "detail": "applesimutils missing: notifications not granted"}]
    subprocess.run(["applesimutils", "--byId", udid, "--bundle", m.BUNDLE, "--setPermissions", "notifications=YES"], capture_output=True)
    # what iOS holds for the app's notifications (granted by the app's own prompt, accepted by WebDriverAgent, or by applesimutils)
    bb = Path.home() / "Library/Developer/CoreSimulator/Devices" / udid / "data/Library/BulletinBoard/VersionedSectionInfo.plist"
    held = subprocess.run(["plutil", "-p", str(bb)], capture_output=True, text=True).stdout if bb.exists() else ""
    walk.say(f"push: notification settings file {'found' if bb.exists() else 'missing'}; app listed: {m.BUNDLE in held}")
    m.simctl("terminate", udid, m.BUNDLE)
    m._S["up"] = False
    m.mobile("pressButton", name="home")
    time.sleep(1.5)
    title = f"QA push {int(time.time()) % 100000}"
    payload = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "push.json"
    payload.write_text(json.dumps({"Simulator Target Bundle": m.BUNDLE,
                                   "aps": {"alert": {"title": title, "body": "Your order is on its way"}, "sound": "default"}}))
    # the banner shows for a few seconds and simctl push itself can take longer: look while it runs, then in Notification Center
    push = subprocess.Popen(["xcrun", "simctl", "push", udid, m.BUNDLE, str(payload)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    shown = False
    for _ in range(25):
        time.sleep(1)
        if title in springboard_text():
            shown = True
            m.screencap(udid, out_png)
            break
    push.wait(timeout=60)
    if not shown:
        w, h = m.screen_size()
        m._swipe_px(w * 0.3, 2, w * 0.3, h * 0.6, 400)  # Notification Center: what came while the app was closed stays there
        time.sleep(1.5)
        shown = title in springboard_text()
        m.screencap(udid, out_png)
        m.mobile("pressButton", name="home")
    return [] if shown else [{"rule": "push-closed", "node": "banner", "bounds": None, "detail": "no banner for a push with the app closed"}]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--app", required=True)
    p.add_argument("--device", required=True)
    p.add_argument("--market", required=True)
    p.add_argument("--root", default="leg-out")
    a = p.parse_args()
    udid = os.environ["IOS_UDID"]
    d = Path(a.root) / a.app / a.device / "f1.0" / "after"
    d.mkdir(parents=True, exist_ok=True)
    name = lambda check: f"{a.app}_{check}_{a.device}_f1.0_{a.market}_checks"  # noqa: E731
    summary: dict = {"captured": {}, "missing": {}, "findings": {}}

    def record(check: str, png: Path, found: list[dict], extra: dict | None = None) -> None:
        summary["captured"][check] = str(png)
        f = {"layout": [], "wording": [], "audit": [], "capture": found}
        (d / f"{name(check)}.findings.json").write_text(json.dumps(dict(f, **(extra or {})), ensure_ascii=False, indent=1), encoding="utf-8")
        if found:
            summary["findings"][check] = f
        walk.say(f"{check}: {len(found)} finding(s)", json.dumps(found, ensure_ascii=False)[:300] if found else "")

    run = walk.Run(argparse.Namespace(s=udid, app=a.app, device=a.device, market=a.market, lang="en", font="1.0", root=a.root,
                                      phase="after", screens=None, presign_only=False, resume=False))
    base_fx, base_screen = run.BASE[a.app]
    # a clean install with nothing granted, at its home screen: the prompts the app asks on its own (each recorded, then allowed)
    m.simctl("uninstall", udid, m.BUNDLE)
    m._S["up"] = False
    m.simctl("install", udid, os.environ["IOS_APP"], timeout=300)
    try:
        run.open_link(base_fx, base_screen)
        for _ in range(10):
            m.dump()
            time.sleep(1.5)
        png = d / f"{name('ios-permission-texts')}.png"
        m.screencap(udid, png)
        found, extra = permission_texts(Path(os.environ["IOS_APP"]), Path(os.environ.get("IOS_ALERT_LOG", "/nonexistent")))
        record("ios-permission-texts", png, found, extra)

        # the back swipe: a screen on top of the base screen, then the swipe from the left edge
        target, rx = BACK[a.app]
        run.link(target.lstrip("/"), 4)
        if m.keyboard_shown():
            m.back()
        before = run.on_screen(rx)
        w, h = m.screen_size()
        m._swipe_px(2, h * 0.45, w * 0.75, h * 0.45, 250)
        time.sleep(2)
        png = d / f"{name('ios-back-swipe')}.png"
        m.screencap(udid, png)
        gone = not run.on_screen(rx)
        found = [] if (before and gone) else [{"rule": "back-swipe", "node": target, "bounds": None,
                                               "detail": "the screen never opened" if not before else "the swipe from the left edge did not go back"}]
        record("ios-back-swipe", png, found)
    except Exception as e:  # noqa: BLE001 - a check that could not run is missing, never passed
        summary["missing"]["ios-checks"] = f"could not run: {type(e).__name__}: {str(e)[:100]}"
    png = d / f"{name('ios-push-closed')}.png"
    record("ios-push-closed", png, push_closed(udid, png))
    run.done_with_fixture()
    (d / f"summary_{a.market}_checks.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(1 if summary["findings"] or summary["missing"] else 0)


if __name__ == "__main__":
    main()
