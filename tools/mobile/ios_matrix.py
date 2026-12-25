"""R64: the iOS simulator side of the screen walk. Same functions as r58_matrix (the Android side), so tools/mobile/r59e_run.py walks
an iPhone or iPad with the same test links, fixtures and checks (R64_PLATFORM=ios picks this module).

The walk speaks Android (`input tap`, `am start -d <link>`, `dumpsys input_method`, `logcat`); sh() translates each command it
sends into the simulator's (xcrun simctl) or XCUITest's (Appium's WebDriverAgent, over HTTP). dump() turns XCUITest's page source
into the uiautomator tree the checkers read: pixel bounds, clipped to the scroll views and the screen like Android's dump, text
fields as EditText, the focused field marked, the keyboard (and the status bar with the notch or Dynamic Island, and the home
indicator) as system regions.

Environment (set by tools/mobile/ios_job.py): IOS_UDID, IOS_BUNDLE, IOS_APP (the .app), IOS_DEVICE (JSON: scale, safe-area top and
bottom in points), APPIUM_URL, IOS_TZ.
"""
from __future__ import annotations

import base64
import json
import os
import plistlib
import re
import subprocess
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from r58_matrix import PLACEHOLDER, RAW_ERROR, bounds, centre, find, nodes  # noqa: F401  (the same tree helpers and audit patterns)


class _Always(dict):
    """r59e_run's fast() asks _FAST for a resident dump server: on iOS every dump is the fast kind (WebDriverAgent)."""

    def get(self, key, default=None):
        return True


_FAST = _Always()

APPIUM = os.environ.get("APPIUM_URL", "http://127.0.0.1:4723")
BUNDLE = os.environ.get("IOS_BUNDLE", "")
DEV = json.loads(os.environ.get("IOS_DEVICE") or "{}")

# Dynamic Type for the walk's text sizes: 1.0 the default (Large), 1.3 xxxLarge, 2.0 accessibility AX3
CONTENT_SIZE = {"1.0": "large", "1.3": "extra-extra-extra-large", "2.0": "accessibility-extra-large"}
DYNAMIC_TYPE_NAME = {"1.0": "default", "1.3": "xxxLarge", "2.0": "AX3"}

EDIT = {"XCUIElementTypeTextField", "XCUIElementTypeSecureTextField", "XCUIElementTypeTextView", "XCUIElementTypeSearchField"}
SCROLL = {"XCUIElementTypeScrollView", "XCUIElementTypeTable", "XCUIElementTypeCollectionView"}
TAPPABLE = {"XCUIElementTypeButton", "XCUIElementTypeLink", "XCUIElementTypeCell", "XCUIElementTypeSwitch", "XCUIElementTypeTab",
            "XCUIElementTypeSegmentedControl", "XCUIElementTypeSlider"} | EDIT
CLASS = {"XCUIElementTypeStaticText": "android.widget.TextView", "XCUIElementTypeButton": "android.widget.Button",
         "XCUIElementTypeImage": "android.widget.ImageView", "XCUIElementTypeSwitch": "android.widget.Switch",
         "XCUIElementTypeLink": "android.widget.Button", "XCUIElementTypeCell": "android.view.ViewGroup"}
SYSTEM = {"XCUIElementTypeKeyboard", "XCUIElementTypeStatusBar"}

_S: dict = {"sid": None, "kb": None, "log_at": 0, "stream": None, "offline": False, "size": None}


# ── WebDriverAgent (Appium) ────────────────────────────────────────────────────────────────────────────────────────────
def _slow(what: str, t0: float) -> None:
    if time.time() - t0 > 5:  # where a walk's minutes go: every call over 5 s, in the job log
        print(f"[ios] slow {time.time() - t0:.0f}s: {what[:120]}", flush=True)


def _http(method: str, path: str, body=None, timeout: int = 90):
    t0 = time.time()
    try:
        return _http1(method, path, body, timeout)
    finally:
        _slow(f"{method} {path.split('/', 3)[-1]} {json.dumps(body)[:60] if body else ''}", t0)


def _http1(method: str, path: str, body=None, timeout: int = 90):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(APPIUM + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read() or b"{}")
        except ValueError:
            return {"value": {"error": f"HTTP {e.code}"}}
    except (TimeoutError, urllib.error.URLError, ConnectionError) as e:  # a slow runner: the caller sees an error, the walk goes on
        print(f"[ios] {method} {path.split('/', 3)[-1][:60]}: {type(e).__name__}", flush=True)
        return {"value": {"error": f"{type(e).__name__}: {e}"[:200]}}


def _session() -> str:
    if _S["sid"]:
        return _S["sid"]
    caps = {"platformName": "iOS", "appium:automationName": "XCUITest", "appium:udid": os.environ["IOS_UDID"],
            # no bundleId: the session may start before the app is installed (the iPad's orientation is set first)
            "appium:autoLaunch": False, "appium:noReset": True, "appium:newCommandTimeout": 7200,
            "appium:wdaLaunchTimeout": 600000, "appium:wdaConnectionTimeout": 600000, "appium:reduceMotion": True,
            "appium:waitForQuiescence": False, "appium:shouldTerminateApp": False, "appium:forceAppLaunch": False,
            "appium:simulatorStartupTimeout": 600000, "appium:skipLogCapture": True,
            "appium:autoAcceptAlerts": True,  # WebDriverAgent answers a permission prompt itself (asking each dump cost 0.3-1.3 s)
            "appium:wdaLocalPort": int(os.environ.get("IOS_WDA_PORT", "8100")),
            "appium:mjpegServerPort": int(os.environ.get("IOS_WDA_PORT", "8100")) + 1000}  # one port per simulator (ios_job.py IOS_SIMS)
    if os.environ.get("WDA_DERIVED"):  # WebDriverAgent built once into this folder (cached by the workflow), then reused
        built = (Path(os.environ["WDA_DERIVED"]) / "Build" / "Products").exists()
        caps |= {"appium:derivedDataPath": os.environ["WDA_DERIVED"], "appium:usePrebuiltWDA": built}
    for attempt in range(3):
        r = _http("POST", "/session", {"capabilities": {"alwaysMatch": caps}}, timeout=900)
        sid = (r.get("value") or {}).get("sessionId") or r.get("sessionId")
        if sid:
            _S["sid"] = sid
            _http("POST", f"/session/{sid}/appium/settings", {"settings": {
                "snapshotMaxDepth": 62, "waitForIdleTimeout": 0, "animationCoolOffTimeout": 0, "defaultActiveApplication": BUNDLE,
                "screenshotOrientation": "auto"}})  # a sideways iPad's picture turned as the person sees it
            if DEV.get("orientation"):  # the iPad held sideways or upright for this leg
                _http("POST", f"/session/{sid}/orientation", {"orientation": DEV["orientation"]})
            return sid
        print("WebDriverAgent session failed:", json.dumps(r)[:300], flush=True)
        time.sleep(10)
    raise RuntimeError("no WebDriverAgent session")


def _wda(method: str, path: str, body=None, timeout: int = 90):
    r = _http(method, f"/session/{_session()}{path}", body, timeout)
    err = (r.get("value") or {}).get("error") if isinstance(r.get("value"), dict) else None
    if err in ("invalid session id",):
        _S["sid"] = None
        r = _http(method, f"/session/{_session()}{path}", body, timeout)
    return r


def mobile(cmd: str, **args):
    r = _wda("POST", "/execute/sync", {"script": f"mobile: {cmd}", "args": [args]})
    _S["last"] = None  # a tap, a key, a prompt answered, the app brought up: the screen may differ
    return r


def simctl(*a: str, timeout: int = 120, env: dict | None = None) -> str:
    t0 = time.time()
    p = subprocess.run(["xcrun", "simctl", *a], capture_output=True, text=True, timeout=timeout, env=env)
    _slow("simctl " + " ".join(a[:3]), t0)
    return p.stdout + p.stderr


# ── the screen ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _scale() -> float:
    return float(DEV.get("scale") or 3)


def screen_size(serial: str = ""):
    if _S["size"] is None:
        _session()  # the iPad's orientation first (set with the session): the picture's size follows it
        time.sleep(1)
        tmp = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "ios_size.png"
        screencap(serial, tmp)
        from PIL import Image

        _S["size"] = Image.open(tmp).size
    return _S["size"]


def density(serial: str = "") -> int:
    return round(160 * _scale())  # dp = px * 160 / dpi: an iOS point is a dp


def screencap(serial: str, path) -> None:
    """The screen as a PNG: WebDriverAgent's picture (about 1 s; simctl io took 5-6 s on a busy runner) when it has the screen's
    pixel size and the device is upright, else simctl's."""
    turned = DEV.get("orientation") == "LANDSCAPE"
    if turned or _S["size"]:  # upright: once the size is known (its first picture is simctl's); an iPad held sideways: always
        v = _wda("GET", "/screenshot", timeout=30).get("value")
        if isinstance(v, str) and len(v) > 1000:
            import io

            from PIL import Image
            data = base64.b64decode(v)
            im = Image.open(io.BytesIO(data))  # PNG or JPEG (WebDriverAgent's screenshotQuality)
            w, h = im.size
            if (w, h) == tuple(_S["size"] or ()) or (turned and not _S["size"] and w > h):
                if im.format == "PNG":
                    Path(path).write_bytes(data)
                else:
                    im.convert("RGB").save(path, "PNG")
                return
            if not _S.get("said_size"):
                _S["said_size"] = True
                print(f"[ios] WebDriverAgent picture {w}x{h} {im.format}, screen {_S['size']}: simctl's used", flush=True)
    # simctl's picture is the screen as built (upright); an iPad held sideways would need turning: say so in the log
    if turned:
        print("[ios] WebDriverAgent gave no sideways picture: simctl's (upright) used", flush=True)
    simctl("io", os.environ["IOS_UDID"], "screenshot", "--type=png", str(path))


def _px(v: float) -> int:
    return round(v * _scale())


def _inter(a, b):
    l, t, r, bt = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return (l, t, r, bt) if r > l and bt > t else None


def _active_rect():
    r = _wda("GET", "/element/active")
    v = r.get("value") or {}
    eid = v.get("ELEMENT") or v.get("element-6066-11e4-a52e-4f735466cecf") if isinstance(v, dict) else None
    if not eid:
        return None
    rr = (_wda("GET", f"/element/{eid}/rect").get("value") or {})
    if not isinstance(rr, dict) or "x" not in rr:
        return None
    return (rr["x"], rr["y"], rr["x"] + rr["width"], rr["y"] + rr["height"])


KEYBOARD_KEYS = {"dictation", "Dictate", "emoji", "Emoji", "Next keyboard", "shift", "delete", "Return"}  # keyboard keys with a name


def convert(src: str, active=None) -> tuple[ET.Element, tuple | None]:
    """XCUITest page source -> (uiautomator-shaped tree, keyboard frame in points or None)."""
    x = ET.fromstring(src)
    app = next((e for e in x.iter() if (e.get("type") or e.tag) == "XCUIElementTypeApplication"), x)
    f = lambda e, k: float(e.get(k) or 0)  # noqa: E731
    W, H = f(app, "width") or DEV.get("w", 393), f(app, "height") or DEV.get("h", 852)
    hier = ET.Element("hierarchy", rotation="0")
    top = ET.SubElement(hier, "node", {"class": "android.widget.FrameLayout", "package": BUNDLE, "bounds": f"[0,0][{_px(W)},{_px(H)}]",
                                       "resource-id": "", "text": "", "content-desc": "", "clickable": "false", "scrollable": "false"})
    k = next((e for e in app.iter() if (e.get("type") or e.tag) == "XCUIElementTypeKeyboard"), None)
    kb = (f(k, "x"), f(k, "y"), f(k, "x") + f(k, "width"), f(k, "y") + f(k, "height")) if k is not None else None

    def walk(e: ET.Element, clip, parent: ET.Element) -> None:
        t = e.get("type") or e.tag
        if t == "XCUIElementTypeKeyboard" or t in SYSTEM:
            return
        fr = (f(e, "x"), f(e, "y"), f(e, "x") + f(e, "width"), f(e, "y") + f(e, "height"))
        if kb and fr[1] >= kb[1] - 0.5 and (e.get("name") in KEYBOARD_KEYS or not (e.get("name") and e.get("name") != e.get("label"))):
            # wholly in the keyboard's part of the screen and no testID: the keyboard's own bar (Dictate, the emoji key) or app
            # content hidden behind it. A testID'd field or button stays, so the focused-field rule still sees it under the keyboard.
            for c in e:
                walk(c, clip, parent)
            return
        vis = _inter(fr, clip)
        focused = active is not None and t in EDIT and all(abs(a - b) < 1 for a, b in zip(fr, active))
        here = parent
        # iOS marks what the keyboard covers not visible: kept (the focused-field rule must see a button under the keyboard)
        under_kb = bool(kb and vis and _inter(fr, kb))
        if t not in ("XCUIElementTypeApplication", "XCUIElementTypeWindow") and (vis or focused) and (e.get("visible") != "false" or focused or under_kb):
            box = vis or fr
            name, label, value = e.get("name") or "", e.get("label") or "", e.get("value") or ""
            rid = name if name and name != label else ""
            text = (label or value) if t == "XCUIElementTypeStaticText" else (value if t in EDIT else "")
            here = ET.SubElement(parent, "node", {
                "class": "android.widget.EditText" if t in EDIT else ("android.widget.ScrollView" if t in SCROLL else CLASS.get(t, "android.view.ViewGroup")),
                "package": BUNDLE, "resource-id": rid, "text": text,
                "content-desc": "" if t == "XCUIElementTypeStaticText" else label,
                "clickable": "true" if t in TAPPABLE else "false", "scrollable": "true" if t in SCROLL else "false",
                "enabled": e.get("enabled") or "true", "focused": "true" if focused else "false",
                "checkable": "true" if t == "XCUIElementTypeSwitch" else "false", "checked": "true" if t == "XCUIElementTypeSwitch" and value == "1" else "false",
                "bounds": f"[{_px(box[0])},{_px(box[1])}][{_px(box[2])},{_px(box[3])}]", "ios-type": t})
            if t in ("XCUIElementTypeButton", "XCUIElementTypeLink") and label:
                # iOS folds a button's text into the button (its Text children are not elements): the label as the child text node
                # Android's tree has, so the wording, the validity and the glyph checks read it the same way
                ET.SubElement(here, "node", {"class": "android.widget.TextView", "package": BUNDLE, "resource-id": "", "text": label,
                                             "content-desc": "", "clickable": "false", "scrollable": "false", "enabled": "true",
                                             "focused": "false", "bounds": here.get("bounds"), "synthetic": "1"})
        inner = (vis or clip) if t in SCROLL else clip
        for c in e:
            walk(c, inner, here)

    for c in app:
        # the keyboard's own window (the keys, and its bar under them: Dictate, the emoji key) is not the app's
        if k is not None and any(x is k for x in c.iter()) and not any((x.get("type") or x.tag) in EDIT for x in c.iter()):
            continue
        walk(c, (0, 0, W, H), top)
    return hier, kb


def handle_alert() -> str | None:
    """A system alert (a permission prompt) over the app: its words go to IOS_ALERT_LOG (the permission-text check reads them) and
    it is answered with Allow (While Using the App), so the walk goes on as on Android, where the permissions are granted."""
    r = _wda("GET", "/alert/text", timeout=20)
    text = r.get("value")
    if not isinstance(text, str) or not text:
        return None
    buttons = mobile("alert", action="getButtons").get("value") or []
    pick = next((b for pat in (r"While Using", r"^Allow$", r"^OK$", r"^Open$", r"Allow") for b in buttons if isinstance(b, str) and re.search(pat, b)), None)
    log = os.environ.get("IOS_ALERT_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"app": BUNDLE, "text": text, "buttons": buttons, "chose": pick}) + "\n")
    mobile("alert", action="accept", **({"buttonLabel": pick} if pick else {}))
    time.sleep(.8)
    return text


_T = {"n": 0, "alert": 0.0, "source": 0.0, "convert": 0.0}


def _moved() -> None:
    """Something was done to the screen: the next dump is a fresh one."""
    _S["last"] = None


def dump(serial: str = "") -> ET.Element:
    t0 = time.time()
    last = _S.get("last")
    if last and t0 - last[0] < 0.35:  # asked again at once, nothing done since: the same tree (a dump costs 1-3 s)
        _S["kb"] = last[2]
        return last[1]
    if t0 - _S.get("alert_at", 0) > 15:  # WebDriverAgent accepts prompts (autoAcceptAlerts); this is the fallback, every 15 s
        handle_alert()
        _S["alert_at"] = time.time()
    t1 = time.time()
    for attempt in range(4):
        r = _wda("GET", "/source", timeout=120)
        src = r.get("value")
        if isinstance(src, str) and src.startswith("<"):
            t2 = time.time()
            # the focused field: only asked while a keyboard shows (two requests)
            active = _active_rect() if "XCUIElementTypeKeyboard" in src else None
            root, kb = convert(src, active)
            _S["kb"] = kb
            _S["last"] = (time.time(), root, kb)
            _T["n"] += 1
            _T["alert"] += t1 - t0
            _T["source"] += t2 - t1
            _T["convert"] += time.time() - t2
            if _T["n"] % 25 == 0:  # where a walk's time goes, in the job log
                n = _T["n"]
                print(f"[ios] {n} dumps: alert {_T['alert'] / n:.2f}s, source {_T['source'] / n:.2f}s ({len(src) // 1024} KB), "
                      f"convert {_T['convert'] / n:.2f}s each", flush=True)
            return root
        time.sleep(1.5)
    raise RuntimeError("XCUITest page source failed")


def regions_extra() -> list:
    """The parts of the screen the system draws over (pixels): the status bar with the notch or Dynamic Island, the home indicator."""
    w, h = screen_size()
    out = []
    if DEV.get("top"):
        out.append(("status bar (notch / Dynamic Island)", (0, 0, w, _px(DEV["top"]))))
    if DEV.get("bottom"):
        out.append(("home indicator", (0, h - _px(DEV["bottom"]), w, h)))
    return out


# ── acting ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _tap_px(x: float, y: float) -> None:
    _moved()
    mobile("tap", x=x / _scale(), y=y / _scale())


def _swipe_px(x1, y1, x2, y2, ms: int = 300) -> None:
    _moved()
    s = _scale()
    _wda("POST", "/actions", {"actions": [{"type": "pointer", "id": "finger", "parameters": {"pointerType": "touch"}, "actions": [
        {"type": "pointerMove", "duration": 0, "x": x1 / s, "y": y1 / s}, {"type": "pointerDown", "button": 0},
        {"type": "pause", "duration": 60},
        {"type": "pointerMove", "duration": max(100, ms), "x": x2 / s, "y": y2 / s}, {"type": "pointerUp", "button": 0}]}]})
    _wda("DELETE", "/actions")


def keyboard_shown() -> bool:
    dump()
    return _S["kb"] is not None


def back() -> None:
    """Android's BACK: with the keyboard up it closes the keyboard; else the iOS back gesture (a swipe from the left edge)."""
    if keyboard_shown():
        # a key that closes it (Done / Return), never a swipe: a swipe down scrolled the form back under the keyboard
        mobile("hideKeyboard", keys=["Done", "done", "Return", "return", "Go", "Search"])
        if not keyboard_shown():
            return
        # a number pad has no such key: a tap on plain text inside the form's scroll view (the screens' scroll views close the
        # keyboard on a tap no control takes); never the test banner or a bar outside it
        root = dump()
        kb_top = _px(_S["kb"][1]) if _S["kb"] else 10 ** 6
        parents = {c: p for p in root.iter() for c in p}

        def in_scroller(n):  # plain text in a scroll view, inside no button or link (a tap there would press it)
            if n.get("clickable") == "true":
                return False
            while n in parents:
                n = parents[n]
                if n.get("clickable") == "true":
                    return False
                if n.get("scrollable") == "true":
                    return True
            return False

        for n in root.iter("node"):
            b = bounds(n)
            if (n.get("class") == "android.widget.TextView" and not n.get("synthetic") and b and b[3] < kb_top
                    and b[1] > _px(DEV.get("top", 20)) and in_scroller(n)):
                _tap_px((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
                time.sleep(.6)
                return
        return
    w, h = screen_size()
    _swipe_px(2, h * 0.45, w * 0.75, h * 0.45, 250)


def _exe() -> str:
    try:
        return plistlib.loads((Path(os.environ["IOS_APP"]) / "Info.plist").read_bytes())["CFBundleExecutable"]
    except Exception:  # noqa: BLE001
        return BUNDLE.split(".")[-1]


def _launch_env() -> dict:
    env = dict(os.environ)
    if os.environ.get("IOS_TZ"):
        env["SIMCTL_CHILD_TZ"] = os.environ["IOS_TZ"]  # the market's time zone for the app (a simulator has the Mac's)
    return env


def _running() -> bool:
    if isinstance(_S.get("up"), bool):  # the walk just stopped or started it (launchctl list took 5-30 s on an Intel Mac)
        return _S["up"]
    out = simctl("spawn", os.environ["IOS_UDID"], "launchctl", "list")
    return BUNDLE in out


def start_app(serial: str = "", pkg: str = "", activity: str = "", settle: float = 2.0) -> int:
    _moved()
    _log_file()  # the app's log stream runs before it starts: its first lines (the start-up link) are kept
    simctl("launch", os.environ["IOS_UDID"], BUNDLE, env=_launch_env())
    _S["up"] = True
    time.sleep(settle)
    return 0


def open_url(url: str) -> None:
    _moved()
    seen = _qa_said()  # the app's link lines so far: this link's own come after them
    if not _running():  # cold: start it with the market's time zone, then hand it the link once its JavaScript runs
        start_app(settle=1.5)
        end = time.time() + 25  # a link sent before the JavaScript listens is dropped by iOS (it is no launch URL either)
        while time.time() < end and not any(n.get("resource-id") for n in dump().iter("node")):
            time.sleep(1)
    r = mobile("deepLink", url=url, bundleId=BUNDLE)
    how = "deepLink"
    if isinstance(r.get("value"), dict) and r["value"].get("error"):
        print(f"[ios] deepLink: {json.dumps(r['value'])[:160]}", flush=True)
        simctl("openurl", os.environ["IOS_UDID"], url)
        how = "openurl"
    # iOS may ask "Open in <app>?" for a link to an app: answered with Open (the walk's link is the person's tap)
    time.sleep(1.5)
    asked = handle_alert()
    _S["alert_at"] = time.time()
    screen = re.search(r"screen=([\w-]+)", url)
    said: list[str] = []
    if "qa/open" in url:  # a QA link: the app signs in with it, then navigates; wait for it to say it is done (QA builds log it)
        end = time.time() + 30
        while time.time() < end:
            said = _qa_said()[len(seen):]
            if any(x.startswith(("done", "failed")) for x in said):
                break
            time.sleep(1)
        _moved()
        time.sleep(1)  # the navigation's screen drawn
    ids = sorted({n.get("resource-id") for n in dump().iter("node") if n.get("resource-id")})[:12]
    print(f"[ios] link {screen[1] if screen else '?'} by {how}: prompt {asked!r}; on screen {', '.join(ids)}", flush=True)
    if said:
        print("[ios] app: " + " | ".join(said[-4:]), flush=True)


def _qa_said() -> list[str]:
    """What the app's QA link handler logged so far (heard, navigate, done or failed; never a token)."""
    try:
        return [ln.split("[qa-link]", 1)[1].strip() for ln in _log_file().read_text(encoding="utf-8", errors="replace").splitlines()
                if "[qa-link]" in ln]
    except OSError:
        return []


def _offline(on: bool) -> None:
    """Airplane mode for the app: the QA servers blocked on the Mac (a simulator shares its network), nothing else."""
    if on:
        ips = sorted({ip for host in ("api.qa.bhojango.com", "api.qa.in.bhojango.com")
                      for ip in re.findall(r"has address ([\d.]+)", subprocess.run(["host", host], capture_output=True, text=True).stdout)})
        rules = "".join(f"block drop out quick to {ip}\n" for ip in ips)
        subprocess.run(["sudo", "pfctl", "-E"], capture_output=True)
        subprocess.run(["sudo", "pfctl", "-f", "-"], input=rules, text=True, capture_output=True)
    else:
        subprocess.run(["sudo", "pfctl", "-F", "rules"], capture_output=True)
    _S["offline"] = on


def _log_file() -> Path:
    """The app's React Native log lines, streamed to a file for the whole walk (one `log stream`; `log show` took seconds a screen)."""
    f = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / f"rnlog_{os.getpid()}.txt"
    if not _S.get("stream"):
        fh = open(f, "w", encoding="utf-8")
        _S["stream"] = subprocess.Popen(["xcrun", "simctl", "spawn", os.environ["IOS_UDID"], "log", "stream", "--style", "compact",
                                         "--level", "info", "--predicate", f'process == "{_exe()}" AND subsystem == "com.facebook.react.log"'],
                                        stdout=fh, stderr=subprocess.DEVNULL)
        time.sleep(1)
    return f


def _log_dump() -> str:
    f = _log_file()
    time.sleep(.3)  # the last lines reach the file
    with open(f, encoding="utf-8", errors="replace") as fh:
        fh.seek(_S.get("log_at") or 0)
        out = fh.read()
    return "\n".join(f"I ReactNativeJS: {ln}" for ln in out.splitlines() if "[" in ln)


def sh(serial: str, cmd: str, **kw) -> str:
    """The walk's Android shell commands, done on the simulator."""
    c = cmd.strip()
    if not re.match(r"(dumpsys|logcat -d|getprop|wm )", c):  # only what reads leaves the last tree good
        _moved()
    udid = os.environ["IOS_UDID"]
    if m := re.match(r"input tap (\d+) (\d+)", c):
        _tap_px(int(m[1]), int(m[2]))
        return ""
    if m := re.match(r"input swipe (\d+) (\d+) (\d+) (\d+)(?: (\d+))?", c):
        _swipe_px(*map(int, m.groups()[:4]), int(m[5] or 300))
        return ""
    if c.startswith("input keyevent 4"):
        back()
        return ""
    if c.startswith("input keyevent"):
        return ""
    if m := re.match(r"input text (.*)", c):
        type_text(serial, m[1].strip("'\"").replace("%s", " "))
        return ""
    if m := re.match(r"am force-stop (\S+)", c):
        if m[1] in (BUNDLE, "com.bhojango.app", "com.bhojango.rider", "com.bhojango.partner"):
            simctl("terminate", udid, BUNDLE)
            _S["up"] = False
        return ""  # another app (Android's Chrome): nothing of ours to stop
    if re.match(r"am start -n ", c):  # bring the app to the front (start it if it is not running)
        mobile("activateApp", bundleId=BUNDLE)
        return ""
    if m := re.search(r"-d ['\"]([^'\"]+)['\"]", c):
        open_url(m[1])
        return ""
    if c.startswith("pm clear"):  # a clean start: the app's data gone (uninstall and install again)
        simctl("terminate", udid, BUNDLE)
        _S["up"] = False
        simctl("uninstall", udid, BUNDLE)
        simctl("install", udid, os.environ["IOS_APP"], timeout=300)
        for svc in ("location", "photos", "camera"):
            simctl("privacy", udid, "grant", svc, BUNDLE)
        return ""
    if c.startswith("dumpsys input_method"):
        dump()
        kb = _S["kb"]
        if not kb:
            return "mInputShown=false"
        return f"mInputShown=true\ntouchableRegion=SkRegion(({_px(kb[0])},{_px(kb[1])},{_px(kb[2])},{_px(kb[3])}))"
    if c.startswith("dumpsys window"):
        w, h = screen_size()
        out = ""
        if DEV.get("bottom"):
            out += f"type=navigationBars frame=[0,{h - _px(DEV['bottom'])}][{w},{h}] visible=true\n"
        if _S["kb"]:
            kb = _S["kb"]
            out += f"type=ime frame=[{_px(kb[0])},{_px(kb[1])}][{_px(kb[2])},{_px(kb[3])}] visible=true\n"
        return out
    if c.startswith("dumpsys connectivity"):
        return "" if _S["offline"] else "NetworkAgentInfo VALIDATED"
    if m := re.match(r"cmd connectivity airplane-mode (enable|disable)", c):
        _offline(m[1] == "enable")
        return ""
    if c.startswith("logcat -c"):
        _S["log_at"] = _log_file().stat().st_size
        return ""
    if c.startswith("logcat -d"):
        return _log_dump()
    if m := re.match(r"settings put system font_scale ([\d.]+)", c):
        simctl("ui", udid, "content_size", CONTENT_SIZE.get(m[1], "large"))
        return ""
    if m := re.match(r"cmd alarm set-timezone (\S+)", c):
        os.environ["IOS_TZ"] = m[1]
        return ""
    if m := re.match(r"cmd locale set-app-locales \S+ --locales (\S+)", c):
        simctl("spawn", udid, "defaults", "write", "-g", "AppleLocale", m[1].replace("-", "_"))
        return ""
    if c.startswith(("pm grant", "cmd location", "wm ", "settings ", "cmd ", "getprop")):
        return ""  # granted at install (pm clear); a simulator's size is its own; location by adb("emu", "geo")
    print("ios_matrix: no iOS equivalent for:", c[:120], flush=True)
    return ""


def adb(serial: str, *args: str, timeout: int = 60, binary: bool = False, check: bool = False):
    if args[:3] == ("emu", "geo", "fix"):  # the emulator takes longitude first
        simctl("location", os.environ["IOS_UDID"], "set", f"{args[4]},{args[3]}")
        return ""
    if args and args[0] == "shell":
        return sh(serial, " ".join(args[1:]))
    return ""


def tap(serial: str = "", text=None, rid=None, desc=None, nth=0, wait: float = 8) -> bool:
    end = time.time() + wait
    while True:
        n = find(dump(), text=text, rid=rid, desc=desc, nth=nth)
        if n is not None:
            x, y = centre(n)
            _tap_px(x, y)
            return True
        if time.time() >= end:
            return False
        time.sleep(.6)


def wait_for(serial: str = "", text=None, rid=None, desc=None, seconds: float = 30):
    end = time.time() + seconds
    while True:
        n = find(dump(), text=text, rid=rid, desc=desc)
        if n is not None or time.time() >= end:
            return n
        time.sleep(.8)


def type_text(serial: str, s: str) -> None:
    """Type into the focused field: the active element's value (Appium's element route), else the keys command."""
    _moved()
    v = _wda("GET", "/element/active").get("value") or {}
    eid = (v.get("ELEMENT") or v.get("element-6066-11e4-a52e-4f735466cecf")) if isinstance(v, dict) else None
    if eid:
        r = _wda("POST", f"/element/{eid}/value", {"text": s, "value": list(s)})
        if not (isinstance(r.get("value"), dict) and r["value"].get("error")):
            return
        print(f"[ios] typing into the active element failed: {json.dumps(r)[:200]}", flush=True)
    r = _wda("POST", "/keys", {"value": list(s)})
    if isinstance(r.get("value"), dict) and r["value"].get("error"):
        print(f"[ios] typing failed: {json.dumps(r)[:200]}", flush=True)


def type_into(serial: str, rid: str, text: str, tries: int = 3) -> bool:
    for _ in range(tries):
        if tap(serial, rid=rid, wait=6):
            time.sleep(.6)
            type_text(serial, text)
            return True
    return False


def swipe_up(serial: str = "", frac: float = 0.55) -> None:
    w, h = screen_size()
    _swipe_px(w // 2, int(h * (0.5 + frac / 2)), w // 2, int(h * (0.5 - frac / 2)), 350)
