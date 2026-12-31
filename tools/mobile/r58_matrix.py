"""R58 device-matrix harness for the Expo apps (customer first; partner and rider reuse it).

Stdlib + Pillow only. It drives a phone or emulator through adb and uiautomator (no Maestro needed), so a
screen can be captured at any font scale, display size, theme, nav mode and market with one line each.

    python tools/mobile/r58_matrix.py setup  -s <serial> [--font 1.3] [--density 480|reset] [--dark on|off]
                                              [--nav 3button|gesture] [--saver on|off] [--geo LAT,LNG]
    python tools/mobile/r58_matrix.py shot   -s <serial> --app customer --screen home --device pixel7
                                              --font 1.0 --market us --lang en --out <dir>   (audits it too)
    python tools/mobile/r58_matrix.py audit  -s <serial>            findings for the screen on display (JSON lines)
    python tools/mobile/r58_matrix.py perf   -s <serial> --pkg com.bhojango.app   cold start x3 (am start -W)
    python tools/mobile/r58_matrix.py gfx    -s <serial> --pkg com.bhojango.app   jank stats (call after a scroll)
    python tools/mobile/r58_matrix.py sheet  <dir> <out.png> [--match PATTERN]    contact sheet of the PNGs
    python tools/mobile/r58_matrix.py strip  -s <serial> --seconds 120 --every 2 --out <dir>   frames every 2 s
    python tools/mobile/r58_matrix.py route  <gpx|json> -s <serial>   play a route as emulator GPS (adb emu geo fix)

Screenshot names: app_screen_device_fontscale_market_lang.png (e.g. customer_home_pixel7_f1.0_us_en.png).
Real captures only (PLAYBOOK H1): `shot` is screencap of what is on the device, nothing is composed except the
contact sheets and frame strips, which tile real captures.

Audit rules (per screen, from the uiautomator tree; dp = px * 160 / density):
  small-target     clickable node smaller than 48 x 48 dp (a clickable parent's hit area counts, not its glyph)
  no-label         clickable node with neither text nor content-desc anywhere inside it (TalkBack says nothing)
  placeholder      text that looks like unfinished copy: lorem, TODO, undefined, null, [object, {{, %s, NaN
  raw-error        text that looks like an exception or HTTP dump: Traceback, 500, ECONN, Network request failed,
                   TypeError, Unexpected, AxiosError
  clipped          node with text whose bounds touch the screen edge or sit past it (cut off)
  nav-overlap      a clickable node that sits under the system nav bar
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ADB = os.environ.get("ADB", "adb")
PLACEHOLDER = re.compile(r"lorem|(?-i:\bTODO\b)|\bundefined\b|\bnull\b|\[object|\{\{|%s\b|\bNaN\b|\bFIXME\b|xxx", re.I)
RAW_ERROR = re.compile(r"Traceback|ECONN|Network request failed|TypeError|Unexpected token|AxiosError|(?<![\d.,$\u20b9\u20ac\u00a3])\b50[0-4]\b(?![.,]\d)|"
                       r"Internal Server|JSON Parse|Cannot read|is not a function|ReferenceError|\bERR_", re.I)


def adb(serial: str, *args: str, timeout: int = 60, binary: bool = False, check: bool = False):
    p = subprocess.run([ADB, "-s", serial, *args], capture_output=True, timeout=timeout)
    if check and p.returncode:
        raise RuntimeError(p.stderr.decode(errors="replace"))
    return p.stdout if binary else p.stdout.decode("utf-8", errors="replace")


def sh(serial: str, cmd: str, **kw):
    return adb(serial, "shell", cmd, **kw)


# ── device settings ──────────────────────────────────────────────────────────────────────────────────────────────────
def density(serial: str) -> int:
    m = re.search(r"(?:Override|Physical) density: (\d+)", sh(serial, "wm density"))
    out = sh(serial, "wm density")
    ov = re.search(r"Override density: (\d+)", out)
    ph = re.search(r"Physical density: (\d+)", out)
    return int((ov or ph or m).group(1)) if (ov or ph or m) else 420


def setup(a) -> None:
    s = a.s
    if a.font:
        sh(s, f"settings put system font_scale {a.font}")
    if a.density:
        sh(s, "wm density reset" if a.density == "reset" else f"wm density {a.density}")
    if a.dark:
        sh(s, f"cmd uimode night {'yes' if a.dark == 'on' else 'no'}")
    if a.nav:
        ov = "com.android.internal.systemui.navbar." + ("threebutton" if a.nav == "3button" else "gestural")
        sh(s, f"cmd overlay enable-exclusive --category {ov}")
    if a.saver:
        sh(s, f"settings put global low_power {1 if a.saver == 'on' else 0}")
    if a.geo:
        lat, lng = a.geo.split(",")
        adb(s, "emu", "geo", "fix", lng, lat)  # emulator takes longitude first
    if a.net:  # gsm | edge | umts | hsdpa | full  (emulator only)
        adb(s, "emu", "network", "speed", a.net)
    if a.airplane:
        sh(s, f"cmd connectivity airplane-mode {'enable' if a.airplane == 'on' else 'disable'}")
    if a.hide_errors:
        sh(s, "settings put global hide_error_dialogs 1")
    print(json.dumps({"font": sh(s, "settings get system font_scale").strip(), "density": density(s),
                      "night": sh(s, "cmd uimode night").strip(), "nav": sh(s, "cmd overlay list | grep -i navbar | grep '\\[x\\]'").strip()}))


# ── screen reading ───────────────────────────────────────────────────────────────────────────────────────────────────
_FAST: dict = {}


def _fast(serial: str):
    """R61 speed: a resident uiautomator2 server (pip uiautomator2; its u2.apk is pushed from the wheel, no network) answers a dump in
    a fraction of a second and without `uiautomator dump`'s wait for an idle screen. That wait cost about 2 s per dump, and on a screen
    that never goes idle (a live timer, a pulsing badge) `uiautomator dump` gave up with "could not get idle state" after 4 x 30 s.
    Only the active window is dumped, as `uiautomator dump` does. R61_FAST_DUMP=0, or a server that does not start, keeps the old way."""
    if serial in _FAST:
        return _FAST[serial]
    _FAST[serial] = None
    if os.environ.get("R61_FAST_DUMP", "1") != "1":
        return None
    try:
        import uiautomator2 as u2  # noqa: PLC0415
        d = u2.connect(serial, timeout=60)
        try:  # never wait for an idle screen: the caller compares two dumps itself when it needs a still screen
            cfg = d.jsonrpc.getConfigurator()
            if isinstance(cfg, dict):
                d.jsonrpc.setConfigurator({k: (0 if "idle" in k.lower() else v) for k, v in cfg.items()})
        except Exception as e:  # noqa: BLE001
            print("fast dump: idle timeout left as is:", type(e).__name__, str(e)[:80], flush=True)
        d.jsonrpc.dumpWindowHierarchy(False, 50, False)  # the server answers
        _FAST[serial] = d
        print("fast dump: uiautomator2 server ready", flush=True)
    except Exception as e:  # noqa: BLE001
        print("fast dump unavailable, using uiautomator dump:", type(e).__name__, str(e)[:120], flush=True)
    return _FAST[serial]


SYSTEM_WINDOWS = re.compile(r"^(com\.android\.systemui|com\.google\.android\.inputmethod\.latin|com\.android\.inputmethod.*|com\.google\.android\.apps\.nexuslauncher)$")
_EMPTY: dict = {}


def _fast_dump(d) -> ET.Element | None:
    """The active window (as `uiautomator dump`). When the server reports no active window (it happened after a clean start of the
    app now and then, and stayed so: a whole pass lost), the topmost window that is not the system's (status bar, navigation bar,
    keyboard, launcher) from the all-windows dump: the same window in practice."""
    out = d.jsonrpc.dumpWindowHierarchy(False, 200, True)
    i = out.find("<hierarchy") if out else -1
    if i >= 0:
        root = ET.fromstring(out[i:].encode("utf-8"))
        if len(root):
            return root
    out = d.jsonrpc.dumpWindowHierarchy(False, 200, False)
    i = out.find("<hierarchy") if out else -1
    if i < 0:
        return None
    full = ET.fromstring(out[i:].encode("utf-8"))
    win = next((w for w in full if not SYSTEM_WINDOWS.match(w.get("package", ""))), None)
    if win is None:
        return None
    root = ET.Element("hierarchy", full.attrib)
    root.append(win)
    return root


def dump(serial: str) -> ET.Element:
    d = _fast(serial)
    if d is not None:
        for attempt in range(4):
            try:
                root = _fast_dump(d)
                if root is not None:
                    _EMPTY[serial] = 0
                    return root
            except Exception:  # noqa: BLE001  (the server restarts itself on the next call)
                pass
            time.sleep(.4)
        _EMPTY[serial] = _EMPTY.get(serial, 0) + 1
        if _EMPTY[serial] == 3:  # a dead or stuck server: start it again once
            print("fast dump: no window three times, restarting the uiautomator2 server", flush=True)
            try:
                d.stop_uiautomator()
                d.start_uiautomator()
            except Exception as e:  # noqa: BLE001
                print("fast dump: restart failed:", type(e).__name__, str(e)[:80], flush=True)
        if _EMPTY[serial] >= 6:  # still nothing: this one dump the old way (it needs the server gone; the next call starts it again)
            print("fast dump: no window again, one uiautomator dump", flush=True)
            try:
                d.stop_uiautomator()
            except Exception:  # noqa: BLE001
                pass
            _EMPTY[serial] = 0
        else:
            raise RuntimeError("uiautomator2 dump failed")
    for _ in range(4):  # R59D: a busy emulator needs a few tries (R61: 4 x 30 s, not 6 x 45 s: a screen that never goes idle cost a leg 15 minutes)
        try:
            out = adb(serial, "exec-out", "uiautomator", "dump", "/dev/tty", timeout=30)
        except subprocess.TimeoutExpired:
            continue
        i = out.find("<?xml")
        j = out.rfind("</hierarchy>")
        if i >= 0 and j > 0:
            return ET.fromstring(out[i:j + len("</hierarchy>")])
        time.sleep(2)
    raise RuntimeError("uiautomator dump failed")


def bounds(n: ET.Element):
    m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.get("bounds", ""))
    return tuple(map(int, m.groups())) if m else None


def nodes(root: ET.Element):
    return [n for n in root.iter("node")]


def find(root: ET.Element, text: str | None = None, rid: str | None = None, desc: str | None = None, nth: int = 0):
    hits = []
    for n in nodes(root):
        if text and not re.search(text, n.get("text", ""), re.I):
            continue
        if rid and not re.search(rid, n.get("resource-id", "")):
            continue
        if desc and not re.search(desc, n.get("content-desc", ""), re.I):
            continue
        if not (text or rid or desc):
            continue
        hits.append(n)
    return hits[nth] if len(hits) > nth else None


def centre(n: ET.Element):
    b = bounds(n)
    return ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)


def tap(serial: str, text=None, rid=None, desc=None, nth=0, wait: float = 8) -> bool:
    end = time.time() + wait
    while True:
        try:
            n = find(dump(serial), text, rid, desc, nth)
        except RuntimeError:
            n = None
        if n is not None:
            x, y = centre(n)
            sh(serial, f"input tap {x} {y}")
            return True
        if time.time() > end:
            return False
        time.sleep(.4 if _FAST.get(serial) else 1)


def wait_for(serial: str, text=None, rid=None, desc=None, seconds: float = 30):
    end = time.time() + seconds
    while time.time() < end:
        try:
            r = dump(serial)
        except RuntimeError:
            time.sleep(2)
            continue
        if find(r, text, rid, desc) is not None:
            return r
        time.sleep(.4 if _FAST.get(serial) else 1.5)
    return None


def type_text(serial: str, s: str) -> None:
    sh(serial, "input text " + s.replace(" ", "%s"))


def type_into(serial: str, rid: str, text: str, tries: int = 3) -> bool:
    """Type into a field and check what it shows: a slow emulator drops or repeats keystrokes."""
    want = re.sub(r"\D", "", text)
    for _ in range(tries):
        tap(serial, rid=rid)
        time.sleep(0.8)
        sh(serial, "input keyevent KEYCODE_MOVE_END " + " ".join(["KEYCODE_DEL"] * 24))
        for ch in text:
            sh(serial, "input text " + ("%s" if ch == " " else ch))
            time.sleep(0.12)
        time.sleep(0.8)
        n = find(dump(serial), rid=rid)
        if n is not None and re.sub(r"\D", "", n.get("text", "")) == want:
            return True
    return False


def screen_size(serial: str):
    """The screen as it is now, in px. R83: `wm size` is the upright size: a screen turned on its side (a 7" tablet-sized phone
    turned to rotation 1 or 3) swaps it, or every node past the upright width read as "runs past the screen edge"."""
    m = re.search(r"(\d+)x(\d+)", sh(serial, "wm size").split("Override")[-1])
    w, h = int(m.group(1)), int(m.group(2))
    rot = re.search(r"mCurrentRotation=ROTATION_(\d+)", sh(serial, "dumpsys window displays | grep -m1 mCurrentRotation"))
    return (h, w) if rot and rot.group(1) in ("90", "270") else (w, h)


def swipe_up(serial: str, frac: float = 0.55) -> None:
    w, h = screen_size(serial)
    sh(serial, f"input swipe {w // 2} {int(h * .75)} {w // 2} {int(h * (.75 - frac))} 350")


# ── cold starts (R62) ────────────────────────────────────────────────────────────────────────────────────────────────
# The stuck splash (about 1 in 6 clean starts in the R61 pipeline, 1 in 50 in the R62 cold-start runs) was not the app: `pm clear`
# (or force-stop) kills the old process and removes its task, and Android's "Destroy timeout of remove-task" fires about a second
# later and kills the package's process again. An `am start` inside that second loses its brand-new process ("Killing <pid>:
# <pkg> (adj -10000): remove task", then "failed to attach"); the system's splash window of the new task stays for good, with no
# process behind it and so no JavaScript (run 51537086585, partner start 9). R61C had dropped the R59 wait after pm clear.
# So: start only once the old task is gone and that timeout has passed, and check the new process is still alive.

def _has_task(serial: str, pkg: str) -> bool:
    return f":{pkg}" in sh(serial, f"dumpsys activity activities | grep -E 'A=[0-9]+:{pkg}'")


def start_app(serial: str, pkg: str, activity: str = ".MainActivity", settle: float = 2.0) -> int:
    """`am start` after a pm clear or force-stop, safely; returns how many times the new process was lost and started again."""
    lost = 0
    for attempt in range(3):
        end = time.time() + 10
        while _has_task(serial, pkg) and time.time() < end:  # the old task is still being removed
            time.sleep(.3)
        time.sleep(settle)  # the remove-task destroy timeout (about 1 s after the task went) has passed
        sh(serial, f"am start -n {pkg}/{activity}")
        time.sleep(3)
        if sh(serial, f"pidof {pkg}").strip():
            return lost
        lost += 1
        print(f"start_app: {pkg} lost its new process (Android's remove-task kill); starting it again", flush=True)
        sh(serial, f"am force-stop {pkg}")
    return lost


def screencap(serial: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(adb(serial, "exec-out", "screencap", "-p", binary=True, timeout=60))


# ── audit ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def audit(serial: str, root: ET.Element | None = None) -> list[dict]:
    root = root if root is not None else dump(serial)
    dpi = density(serial)
    dp = lambda px: px * 160 / dpi  # noqa: E731
    W, H = screen_size(serial)
    found: list[dict] = []

    def labelled(n: ET.Element) -> bool:
        return any(c.get("text") or c.get("content-desc") for c in n.iter("node"))

    for n in nodes(root):
        b = bounds(n)
        if not b:
            continue
        if b[3] <= b[1] or b[2] <= b[0] or b[3] <= 0 or b[1] >= H:
            continue  # off screen (inside a scroller, not shown now)
        w, h = dp(b[2] - b[0]), dp(b[3] - b[1])
        label = (n.get("text") or n.get("content-desc") or n.get("resource-id") or "?")[:50]
        if n.get("clickable") == "true" and n.get("package") == "com.bhojango.app":
            if w < 47.5 or h < 47.5:
                found.append({"rule": "small-target", "node": label, "dp": f"{w:.0f}x{h:.0f}"})
            if not labelled(n):
                found.append({"rule": "no-label", "node": label, "bounds": n.get("bounds")})
        t = n.get("text", "")
        if t:
            if PLACEHOLDER.search(t):
                found.append({"rule": "placeholder", "node": t[:60]})
            if RAW_ERROR.search(t):
                found.append({"rule": "raw-error", "node": t[:80]})
            if b[0] < 0 or b[2] > W + 1 or (b[0] == 0 and b[2] >= W and len(t) > 25 and h < 30):
                found.append({"rule": "clipped", "node": t[:60], "bounds": n.get("bounds")})
    return found


# ── commands ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def name_for(a) -> str:
    return f"{a.app}_{a.screen}_{a.device}_f{a.font}_{a.market}_{a.lang}.png"


def cmd_shot(a) -> None:
    out = Path(a.out) / name_for(a)
    screencap(a.s, out)
    root = dump(a.s)
    f = audit(a.s, root)
    (out.with_suffix(".audit.json")).write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
    print(out.name, f"findings={len(f)}", json.dumps(f[:6], ensure_ascii=False) if f else "")


def cmd_perf(a) -> None:
    """Cold start x n: the system's "Displayed" time (first frame; `am start -W` times out behind a long splash) and
    the time until the first real screen (a node with resource-id home or sign-in-screen) is on display."""
    shown, ready = [], []
    for _ in range(a.n):
        sh(a.s, f"am force-stop {a.pkg}")
        time.sleep(2)
        adb(a.s, "logcat", "-c")
        t0 = time.time()
        sh(a.s, f"am start -n {a.pkg}/.MainActivity", timeout=120)
        r = wait_for(a.s, rid="^(home|sign-in-screen)$", seconds=120)
        ready.append(round((time.time() - t0) * 1000) if r is not None else -1)
        m = re.search(r"Displayed %s/[^:]+: \+(?:(\d+)s)?(\d+)ms" % re.escape(a.pkg), adb(a.s, "logcat", "-d", "-s", "ActivityTaskManager:I"))
        shown.append(int(m.group(1) or 0) * 1000 + int(m.group(2)) if m else -1)
        time.sleep(4)
    print(json.dumps({"first_frame_ms": shown, "first_screen_ms": ready, "median_first_screen_ms": sorted(ready)[len(ready) // 2]}))


def cmd_gfx(a) -> None:
    out = sh(a.s, f"dumpsys gfxinfo {a.pkg}")
    keys = ("Total frames rendered", "Janky frames", "50th percentile", "90th percentile", "95th percentile", "99th percentile")
    print("\n".join(l.strip() for l in out.splitlines() if any(k in l for k in keys)))


def cmd_sheet(a) -> None:
    from PIL import Image, ImageDraw
    files = sorted(p for p in Path(a.dir).glob("*.png") if not a.match or re.search(a.match, p.name))
    if not files:
        sys.exit("no PNGs match")
    h = 640
    thumbs = []
    for p in files:
        im = Image.open(p).convert("RGB")
        im = im.resize((int(im.width * h / im.height), h))
        thumbs.append((p.stem, im))
    cols = max(1, min(8, math.ceil(math.sqrt(len(thumbs) * 1.6))))
    cw = max(t.width for _, t in thumbs) + 12
    rows = math.ceil(len(thumbs) / cols)
    sheet = Image.new("RGB", (cols * cw, rows * (h + 36)), "white")
    d = ImageDraw.Draw(sheet)
    for i, (label, t) in enumerate(thumbs):
        x, y = (i % cols) * cw + 6, (i // cols) * (h + 36)
        sheet.paste(t, (x, y + 30))
        d.text((x, y + 8), label[:int(cw / 6.2)], fill="black")
    sheet.save(a.out)
    print(a.out, len(thumbs), "screens")


def cmd_strip(a) -> None:
    from PIL import Image, ImageDraw
    d = Path(a.out)
    d.mkdir(parents=True, exist_ok=True)
    frames = []
    t0 = time.time()
    i = 0
    while time.time() - t0 < a.seconds:
        t = time.time()
        p = d / f"frame_{i:03d}.png"
        screencap(a.s, p)
        frames.append((int(t - t0), p))
        i += 1
        time.sleep(max(0, a.every - (time.time() - t)))
    thumbs = []
    for sec, p in frames:
        im = Image.open(p).convert("RGB")
        im = im.resize((int(im.width * 520 / im.height), 520))
        ImageDraw.Draw(im).text((8, 6), f"t+{sec}s", fill="black")
        thumbs.append(im)
    per = 10
    for k in range(0, len(thumbs), per):
        chunk = thumbs[k:k + per]
        sheet = Image.new("RGB", (sum(t.width for t in chunk), 520), "white")
        x = 0
        for t in chunk:
            sheet.paste(t, (x, 0))
            x += t.width
        sheet.save(d / f"strip_{k // per + 1}.png")
    print(len(frames), "frames in", d)


def cmd_route(a) -> None:
    """Play points (GPX <trkpt lat= lon=> or JSON [[lat,lng],..]) as emulator GPS, one every --every seconds."""
    txt = Path(a.file).read_text(encoding="utf-8")
    pts = ([(float(x), float(y)) for x, y in re.findall(r'lat="([-\d.]+)"\s+lon="([-\d.]+)"', txt)]
           if a.file.endswith(".gpx") else [tuple(p) for p in json.loads(txt)])
    for lat, lng in pts:
        adb(a.s, "emu", "geo", "fix", str(lng), str(lat))
        time.sleep(a.every)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)

    def dev(x):
        x.add_argument("-s", required=False, default=os.environ.get("ANDROID_SERIAL", ""))
        return x
    x = dev(sp.add_parser("setup"))
    for k in ("font", "density", "dark", "nav", "saver", "geo", "net", "airplane"):
        x.add_argument(f"--{k}")
    x.add_argument("--hide-errors", action="store_true")
    x.set_defaults(fn=setup)
    x = dev(sp.add_parser("shot"))
    for k, d in (("app", "customer"), ("screen", "screen"), ("device", "dev"), ("font", "1.0"), ("market", "us"), ("lang", "en"), ("out", ".")):
        x.add_argument(f"--{k}", default=d)
    x.set_defaults(fn=cmd_shot)
    x = dev(sp.add_parser("audit"))
    x.set_defaults(fn=lambda a: print(json.dumps(audit(a.s), ensure_ascii=False, indent=1)))
    x = dev(sp.add_parser("perf"))
    x.add_argument("--pkg", default="com.bhojango.app")
    x.add_argument("-n", type=int, default=3)
    x.set_defaults(fn=cmd_perf)
    x = dev(sp.add_parser("gfx"))
    x.add_argument("--pkg", default="com.bhojango.app")
    x.set_defaults(fn=cmd_gfx)
    x = sp.add_parser("sheet")
    x.add_argument("dir")
    x.add_argument("out")
    x.add_argument("--match")
    x.set_defaults(fn=cmd_sheet)
    x = dev(sp.add_parser("strip"))
    x.add_argument("--seconds", type=int, default=120)
    x.add_argument("--every", type=float, default=2)
    x.add_argument("--out", required=True)
    x.set_defaults(fn=cmd_strip)
    x = dev(sp.add_parser("route"))
    x.add_argument("file")
    x.add_argument("--every", type=float, default=2)
    x.set_defaults(fn=cmd_route)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
