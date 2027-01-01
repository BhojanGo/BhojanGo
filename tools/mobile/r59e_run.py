"""R59E screen walk for all three Expo apps, with the layout and market-wording checks on every screen.

    python tools/mobile/r59e_run.py -s <serial> --app customer|partner|rider --device small|pixel7|pro|tab --market us|in
        --phase before|after --fonts 1.0,1.3,2.0 [--lang en] [--screens home,bag] [--root <evidence root>]

For each font scale: clear the app, walk screens.json for the app (sign-in screens first, then sign in with the seed
phone and the QA code), and for every screen write
    <root>/<app>/<device>/f<scale>/<phase>/<app>_<screen>_<device>_f<scale>_<market>_<lang>.png      (real screencap)
    ...same name .findings.json   {"layout": [...], "wording": [...], "audit": [...]}      and .xml (the uiautomator dump)
A screen that is scrollable is also scrolled to its end and judged there (a button bar must not sit over the last rows);
that dump is saved as <name>.end.xml (and a PNG <name>.end.png when it has findings). The run writes summary.json
(captured, missing, findings per screen) and exits 1 on any finding or any screen of screens.json that was not captured.
Layout rules: layout_check.py. Wording: market_wording.py + market_terms.json. Builds on r58_matrix.py.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import re
import sys
import time
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import capture_check as cc  # noqa: E402
import layout_check as lc  # noqa: E402
import r66_classes as rc  # noqa: E402
import r67_sense as rs  # noqa: E402
import market_wording as mw  # noqa: E402
if os.environ.get("R64_PLATFORM") == "ios":  # R64: the same walk on an iOS simulator (tools/mobile/ios_matrix.py translates)
    import ios_matrix as m  # noqa: E402
else:
    import r58_matrix as m  # noqa: E402
IOS = os.environ.get("R64_PLATFORM") == "ios"
# R80: a real phone (not an emulator): no airplane mode, no emulator geo, no time zone change, no other app touched
REAL = os.environ.get("R80_REAL") == "1"

ROOT = Path(r"C:\Users\srini\OneDrive\Documents\BhojanGo\Claude outputs\review\r59\screens")
INVENTORY = json.loads((Path(__file__).parent / "screens.json").read_text(encoding="utf-8"))["apps"]
CC = {"us": "US", "in": "IN"}
MAP_IDS = ("route-map", "track-map", "live-map", "map-shows")  # R67: a map on the screen: swipes stay off it
GEO = {"us": (43.6150, -116.2023), "in": (17.4350, 78.4100)}  # Boise downtown, Hyderabad (Jubilee Hills): where the seed kitchens deliver


def say(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def light_audit(root: ET.Element, pkg: str) -> list[dict]:
    """The r58_matrix audit's text rules, without adb calls: unfinished copy, raw errors, tappables with no label."""
    found = []
    for n in root.iter("node"):
        t = n.get("text", "")
        if t and m.PLACEHOLDER.search(t):
            found.append({"rule": "placeholder", "node": t[:60]})
        if t and m.RAW_ERROR.search(t):
            found.append({"rule": "raw-error", "node": t[:80]})
        if n.get("clickable") == "true" and n.get("package") == pkg and not any(c.get("text") or c.get("content-desc") for c in n.iter("node")):
            found.append({"rule": "no-label", "node": (n.get("resource-id") or n.get("class") or "?")[:50], "bounds": n.get("bounds")})
    return found


def scr_pre_login(cfg: dict, screen: str) -> bool:
    return bool(next((x for x in cfg["screens"] if x["id"] == screen), {}).get("pre_login"))


class Run:
    def __init__(self, a):
        self.a, self.S = a, a.s
        self.cfg = INVENTORY[a.app]
        self.pkg = os.environ["IOS_BUNDLE"] if IOS else self.cfg["pkg"]  # R64: the iOS bundle id (ios_job.py)
        self.W, self.H = m.screen_size(self.S)
        self.dpi = m.density(self.S)
        self.summary: dict = {"captured": {}, "missing": {}, "findings": {}}
        self.offline = False
        self._pool = None  # R61 speed: fixtures made ahead of the screen that needs them (see fixture())
        self._shared: dict = {}

    def dev_market(self) -> str:
        """The market the PHONE is set to: the leg's own, or (R60_OPPOSITE) the other one, to prove the app follows the account."""
        if os.environ.get("R60_OPPOSITE") == "1":
            return "us" if self.a.market == "in" else "in"
        return self.a.market

    # ── low level ──
    def dump(self) -> ET.Element:
        for i in range(2):  # a busy emulator drops a dump now and then: wait and ask again (m.dump already retries)
            try:
                return m.dump(self.S)
            except Exception:  # noqa: BLE001
                if i == 1:
                    raise
                time.sleep(1 if self.fast() else 4)

    def tap(self, rid=None, desc=None, text=None, wait=8) -> bool:
        return m.tap(self.S, rid=rid, desc=desc, text=text, wait=wait)

    # ── R61 speed: wait for the condition, not for a fixed time ──
    def fast(self) -> bool:
        """True when dumps come from the resident uiautomator2 server (a fraction of a second each): polling is cheap, so the walk
        waits for what it needs to see. With the slow `uiautomator dump` (about 2 s a call) the fixed waits stay."""
        return m._FAST.get(self.S) is not None

    def loading(self, root: ET.Element) -> bool:
        """A spinner of the app is on screen (React Native's ActivityIndicator is an android.widget.ProgressBar)."""
        return any(n.get("class") == "android.widget.ProgressBar" and n.get("package") == self.pkg for n in root.iter("node"))

    @staticmethod
    def shape(root: ET.Element | None) -> tuple:
        """What a still screen keeps: every node's class, id and place. Text is left out, so a ticking timer or countdown does not
        count as movement (with whole dumps such a screen never looked still and every wait ran to its limit)."""
        return tuple((n.get("class"), n.get("resource-id"), n.get("bounds")) for n in root.iter("node")) if root is not None else ()

    def wait_settled(self, most: float, since: bytes | None = None, least: float = 0.0) -> ET.Element | None:
        """Wait until the screen is still: two dumps 0.4 s apart are the same and no spinner of the app shows. With `since` (the
        dump before a tap), first wait for the screen to change from it. At most `most` seconds (the old fixed wait), at least `least`."""
        if not self.fast():
            time.sleep(most)
            return None
        t0 = time.time()
        end = t0 + max(most, least)
        prev, changed, root = None, since is None, None
        while True:
            try:
                root = m.dump(self.S)
            except RuntimeError:
                root = None
            cur = self.shape(root)
            if not changed and root is not None and ET.tostring(root) != since:
                changed = True
            if changed and cur and cur == prev and not self.loading(root) and time.time() - t0 >= least:
                return root
            prev = cur
            if time.time() >= end:
                return root
            time.sleep(.4)

    def link(self, route: str, wait=3.5) -> None:
        before = ET.tostring(self.dump()) if self.fast() else None
        m.sh(self.S, f'am start -a android.intent.action.VIEW -d "{self.cfg["scheme"]}:///{route}" {self.pkg}')
        self.wait_settled(wait + 4, since=before, least=0.8) if self.fast() else time.sleep(wait)

    def show(self, rid: str, tries: int = 6, look_up: int = 0) -> bool:
        """Scroll until the node is fully inside the app window (a half-visible field is tapped at the wrong place).
        R61: a fixed band at the top (the partner sign-in's brand band at 2.0) covers a field scrolled past it: the visible top is
        below that band, and a field above it is brought back with a swipe the other way (the walk only ever swiped one way)."""
        for _ in range(tries):
            root = self.dump()
            n = m.find(root, rid=rid)
            views = [lc.bounds(c) for c in root.iter("node") if c.get("resource-id") == "android:id/content" and lc.bounds(c)]
            vb = max((b[3] for b in views), default=self.H)
            vt = min((b[1] for b in views), default=0)
            items, _parents = lc.flatten(root)
            bands = [i.b[3] for i in items if lc.is_sticky(i) and i.el.get("package") == self.pkg and i.b[1] < vt + (vb - vt) * .3
                     and i.b[3] < vt + (vb - vt) * .5]
            vt = max([vt, *[b_ + int(self.dpi / 160 * 40) for b_ in bands]])  # the band's own padding below its words
            down = False
            # R66: swipe on the scroller itself: a tablet form beside a photo column leaves the window's middle empty, and a swipe there
            # moved nothing (the customer form on the 8" tablet on its side stayed at its foot, the phone field never came back)
            scrollers = [lc.bounds(c) for c in root.iter("node") if c.get("scrollable") == "true" and lc.bounds(c)]
            xs = [self.W // 2]
            if n is not None:
                b = lc.bounds(n)
                if b and b[1] >= vt and b[3] <= vb - 20 and b[3] > b[1]:
                    return True
                down = bool(b) and b[1] < vt  # above the visible part: bring it down
                if b:
                    xs = [(b[0] + b[2]) // 2]
            else:
                # not in the dump: a form left at its foot (look_up) has its field above, so look up first, then down; every scroller
                down = _ < look_up
                xs = [(sb[0] + sb[2]) // 2 for sb in scrollers] or xs
            for x in xs:
                if down:
                    m.sh(self.S, f"input swipe {x} {int(self.H * .45)} {x} {int(self.H * .7)} 250")
                else:
                    m.sh(self.S, f"input swipe {x} {int(self.H * .75)} {x} {int(self.H * .45)} 250")
            time.sleep(.5 if self.fast() else .8)
        return False

    def swipe_down(self, frac=.4) -> None:
        """Drag down (the content moves down: what is above shows). The keyboard, when up, can scroll a form's tabs out of view."""
        x, y0 = self.W // 2, int(self.H * .35)
        m.sh(self.S, f"input swipe {x} {y0} {x} {y0 + int(self.H * frac)} 250")

    def scroller_box(self, root=None, which: int = 0):
        """The biggest scrollable node of the app (px bounds): where a swipe must land (not on the keyboard or a bar).
        R66: `which` 1, 2: the next scrollers side by side with it (a tablet's second pane: the bill beside the bag's form), each at
        least a tenth of the window and not inside a bigger one; None when there is no such pane."""
        root = root if root is not None else self.dump()
        boxes = sorted((b for n in root.iter("node") if n.get("scrollable") == "true" and n.get("package") == self.pkg
                        and (b := lc.bounds(n))), key=lc.area, reverse=True)
        panes: list = []
        for b in boxes:
            if panes and (lc.area(b) < self.W * self.H / 10 or any(lc.inter(b, p) > 0 for p in panes)):
                continue
            panes.append(b)
        best = panes[which] if which < len(panes) else None
        if best is not None:
            # R61: a sticky bar over the scroller's lower part (Save, a tab bar) takes the swipe: start above it, or the scroll never moves
            items, _parents = lc.flatten(root)
            tops = [i.b[1] for i in items if lc.is_sticky(i) and i.el.get("package") == self.pkg and (i.b[1] + i.b[3]) / 2 > (best[1] + best[3]) / 2
                    and i.b[0] < best[2] and i.b[2] > best[0] and i.b[1] > best[1] + (best[3] - best[1]) * .4]
            if tops:
                best = (best[0], best[1], best[2], min(best[3], min(tops)))
        return best

    def swipe_cmd(self, up: bool, box, frac=.6, root=None) -> str:
        x, h = (box[0] + box[2]) // 2, box[3] - box[1]
        # R61: from the middle of the scroller's lower half (a bar the dump did not call sticky, at large text, took the swipes that started at .8)
        start = .7
        if up and root is not None:
            # R61: never start on a text field: a swipe that began on one (the address form at 2.0) did not scroll at all
            fields = [lc.bounds(n) for n in root.iter("node") if n.get("class") == "android.widget.EditText" and lc.bounds(n)]
            for f in (.7, .62, .78, .55, .48, .85):
                y = box[1] + int(h * f)
                if not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in fields):
                    start = f
                    break
        y0, y1 = (box[1] + int(h * start), box[1] + max(int(h * .05), int(h * (start - frac)))) if up else (box[1] + int(h * .2), box[1] + int(h * (.2 + frac)))
        return f"input swipe {x} {y0} {x} {y1} 300"

    def swipe_in(self, up: bool, box=None, frac=.6) -> None:
        box = box or self.scroller_box()
        if box:
            m.sh(self.S, self.swipe_cmd(up, box, frac))

    def scrolled(self, a: ET.Element, b: ET.Element, which: int = 0) -> bool:
        """Did the app's main scroller move between two dumps? Compares the vertical place of the nodes both dumps have inside the
        biggest scrollable node (a ticking timer or a sideways carousel is not a scroll; comparing whole dumps called them one)."""
        def tops(root):
            # R61: only the scroller's own content. The scroller node itself and buttons floating over it (Back, Save) never move,
            # and when they were the only nodes both dumps shared, a long scroll was judged "no movement": the end was called early.
            # R66: the pane being scrolled (`which`, as scroller_box counts them): the bill pane beside the form was judged by the form,
            # which no longer moved, so its total was never reached (the 8" fold on its side at text 2.0)
            nodes = sorted((n for n in root.iter("node") if n.get("scrollable") == "true" and n.get("package") == self.pkg and lc.bounds(n)),
                           key=lambda n: lc.area(lc.bounds(n)), reverse=True)
            panes: list = []
            for n in nodes:
                b_ = lc.bounds(n)
                if panes and (lc.area(b_) < self.W * self.H / 10 or any(lc.inter(b_, lc.bounds(p)) > 0 for p in panes)):
                    continue
                panes.append(n)
            best = panes[which] if which < len(panes) else (panes[0] if panes else None)
            if best is None:
                return {}
            out = {}
            for n in best.iter("node"):
                if n is best:
                    continue
                b_ = lc.bounds(n)
                key = (n.get("resource-id", ""), n.get("text", ""), n.get("content-desc", ""), n.get("class", ""))
                if b_ and any(key[:3]):
                    out.setdefault(key, b_[1])
            return out
        ta, tb = tops(a), tops(b)
        common = [k for k in ta if k in tb]
        if not common:
            return ET.tostring(a) != ET.tostring(b)
        return sum(1 for k in common if abs(ta[k] - tb[k]) > 2) > len(common) * .3


    def scroll_to(self, rid: str, tries=14, center: bool = False) -> bool:
        """Drag until a node with this id shows. R85 `center`: then, if it sits in the scroller's top third, drag it toward the middle,
        so the block around it shows whole (the delivery sign-in at text 2.0: the drag's last step stopped at the form's end, the
        country code above the phone field under the header, and the market check read the form as the other market's)."""
        found = self._scroll_to(rid, tries)
        if found and center:
            root = self.dump()
            node, box = m.find(root, rid=rid), self.scroller_box(root)
            if node is not None and box and lc.bounds(node)[1] < box[1] + (box[3] - box[1]) // 3:
                x, h = box[2] - max(12, (box[2] - box[0]) // 40), box[3] - box[1]
                m.sh(self.S, f"input swipe {x} {box[1] + int(h * .3)} {x} {box[1] + int(h * .65)} 600")
                time.sleep(.8)
                found = m.find(self.dump(), rid=rid) is not None or self._scroll_to(rid, tries)
        return found

    def _scroll_to(self, rid: str, tries=14) -> bool:
        def drag(up: bool) -> None:
            # R66: inside the scroller's lower half: the screen's middle was the partner sign-in band on a foldable at text 2.0 (a
            # band over the form's top), and a drag that starts on it moves nothing (the Phone tab never came back into view)
            root = self.dump()
            box = self.scroller_box(root)
            if not box:
                m.swipe_up(self.S, .4) if up else self.swipe_down()
                return
            # R80: at its right edge, clear of the form's fields: from the middle it started on the email field (8in tablet on its
            # side, text 2.0, the form scrolled to its end) and the drag moved nothing
            x, top, h = box[2] - max(12, (box[2] - box[0]) // 40), box[1], box[3] - box[1]
            y0, y1 = (top + int(h * .85), top + int(h * .5)) if up else (top + int(h * .5), top + int(h * .95))
            m.sh(self.S, f"input swipe {x} {y0} {x} {y1} 350")
        for _ in range(tries):
            if m.find(self.dump(), rid=rid) is not None:
                return True
            drag(True)
            time.sleep(.5 if self.fast() else .8)
        for _ in range(tries):  # it may be above (a form scrolled to its focused field)
            if m.find(self.dump(), rid=rid) is not None:
                return True
            drag(False)
            time.sleep(.5 if self.fast() else .8)
        return m.find(self.dump(), rid=rid) is not None

    def net(self, on: bool) -> None:
        if REAL:  # R80: airplane mode would cut a wireless adb link and is a phone setting: offline states are not walked on phones
            raise RuntimeError("offline states are not walked on a real phone")
        m.sh(self.S, f"cmd connectivity airplane-mode {'disable' if on else 'enable'}")
        self.offline = not on
        if not on:
            time.sleep(3)
            return
        for _ in range(30):  # R61 speed: back online when the phone has a validated default network again (was a fixed 10 s)
            if "VALIDATED" in m.sh(self.S, "dumpsys connectivity | grep -m1 -E 'Active default network|NetworkAgentInfo.*VALIDATED'"):
                time.sleep(1)
                return
            time.sleep(.5)

    # ── sign in ──
    def launch_clean(self) -> bool:
        S = self.S
        self.set_geo()
        m.sh(S, f"pm clear {self.pkg}")  # synchronous; m.start_app waits out the old task's removal before starting
        m.sh(S, f"am force-stop {self.pkg}")
        # R59G: the phone's region follows the market (an Indian phone is en-IN, a US one en-US): the partner app has no GPS, so its
        # signed-out sign-in market comes from this (SIM, then device locale)
        m.sh(S, f"cmd locale set-app-locales {self.pkg} --locales {'en-IN' if self.dev_market() == 'in' else 'en-US'}")
        for p in ("ACCESS_FINE_LOCATION", "POST_NOTIFICATIONS"):
            m.sh(S, f"pm grant {self.pkg} android.permission.{p}")
        want = "^(sign-in-screen|phone|sign-in-title|way-phone)$"
        for attempt in range(2):
            m.sh(S, "logcat -c")
            m.start_app(S, self.pkg)  # R62: never inside Android's remove-task kill after pm clear (the stuck splash)
            ok = m.wait_for(S, rid=want, seconds=90) is not None
            if ok:
                break
            # R61: what was on the phone instead (a picture and the app's last log lines), then one more cold start: a clean start
            # now and then stayed on the splash screen for good (the JavaScript never drew), and a pass of 4 minutes was lost
            a = self.a
            m.screencap(S, self.out_dir() / f"{a.app}_launch-failed_{a.device}_f{a.font}_{a.market}_{a.lang}.png")
            tail = [ln for ln in m.sh(S, "logcat -d -t 400 ReactNativeJS:V AndroidRuntime:E ReactNative:V *:S").splitlines() if ln.strip()][-8:]
            say(f"sign-in screen never showed (try {attempt + 1}); app log:", " | ".join(t[-140:] for t in tail) or "nothing")
            m.sh(S, f"am force-stop {self.pkg}")
        return ok

    def take_phone(self, persona: str) -> str | None:
        """One QA login is one session (a second sign-in of the same phone ends the first), so devices running at the same time
        take different seed phones; a phone in use by another run is locked until its font pass is done."""
        import os
        phones = (self.cfg["personas"].get(persona) or {}).get(self.a.market) or []
        if persona == "links":  # the phone is only typed to reach the code screen: any seed phone of the market will do
            phones = next((v[self.a.market] for v in self.cfg["personas"].values() if v.get(self.a.market)), []) or [("9000000301" if self.a.market == "in" else "2085550301")]
        if os.environ.get("R60_PHONE_INDEX"):  # R60: a CI leg owns one seed phone (the matrix gives each leg of an app and market its own)
            i = int(os.environ["R60_PHONE_INDEX"])
            return phones[i % len(phones)] if phones else None
        lockdir = Path(os.environ.get("TEMP", ".")) / "r59e_locks"
        lockdir.mkdir(exist_ok=True)
        deadline = time.time() + 3600
        while time.time() < deadline:
            for ph in phones:
                try:
                    fd = os.open(lockdir / f"{ph}.lock", os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    os.close(fd)
                    self.lock = lockdir / f"{ph}.lock"
                    return ph
                except FileExistsError:
                    try:  # a lock left by a run that died more than an hour ago
                        if time.time() - (lockdir / f"{ph}.lock").stat().st_mtime > 3600:
                            (lockdir / f"{ph}.lock").unlink()
                    except OSError:
                        pass
            time.sleep(15)
        return None

    def release_phone(self) -> None:
        try:
            self.lock.unlink()
        except (AttributeError, OSError):
            pass

    def sign_in(self, persona: str, phone: str) -> bool:
        S, a = self.S, self.a
        if a.app == "partner" or m.find(self.dump(), rid="^way-phone$") is not None:  # the partner app opens on Email
            # R61: back to the top of the form BEFORE looking for the tab: the sign-in-form snap leaves it scrolled to the bottom at
            # large text, the tab was off screen, the Phone tab was never chosen and the phone field never found (small 2.0)
            for _ in range(3):
                m.sh(S, f"input swipe {self.W // 2} {int(self.H * .4)} {self.W // 2} {int(self.H * .85)} 150")
                time.sleep(.4)
            self.show("^way-phone$")
            m.tap(S, rid="^way-phone$", wait=4)
            time.sleep(1.5)
        if not REAL:  # R80: never another app on a real phone
            m.sh(S, "am force-stop com.android.chrome")  # a stray tap on Terms opens Chrome's first-run screen over the app
        self.show("^phone$", tries=9, look_up=3)
        for _ in range(6):
            if m.find(self.dump(), rid=f"phone-country-{CC[a.market]}$") is not None:
                break
            m.tap(S, rid="phone-country-", wait=2)
            time.sleep(1)
        self.show("^phone$")
        if not m.type_into(S, "^phone$", phone):
            say("phone digits did not take")
            m.screencap(S, self.out_dir() / f"{a.app}_signin-failed_{a.device}_f{a.font}_{a.market}_{a.lang}.png")
            return False
        if self.keyboard_up():  # R66: BACK only while the keyboard shows (with none up, BACK left the form and the phone came back empty)
            m.sh(S, "input keyevent 4")  # close the keyboard: at a large text size it covers the button
            time.sleep(1)
        if m.find(self.dump(), rid="^phone$") is None:  # BACK went further than the keyboard
            m.sh(S, f"am start -n {self.pkg}/.MainActivity")
            time.sleep(2)
        n = m.find(self.dump(), rid="^phone$")
        if n is not None and re.sub(r"\D", "", n.get("text", "")) != re.sub(r"\D", "", phone):  # the digits were lost: type them again
            self.show("^phone$", tries=9, look_up=3)
            m.type_into(S, "^phone$", phone)
            if self.keyboard_up():
                m.sh(S, "input keyevent 4")
                time.sleep(1)
        self.show("^send-code$") or self.show("Send code")
        if not (m.tap(S, rid="^send-code$", wait=5) or m.tap(S, text="^Send code$", wait=5)):
            say("send-code button not found")
            m.screencap(S, self.out_dir() / f"{a.app}_signin-failed_{a.device}_f{a.font}_{a.market}_{a.lang}.png")
            say("on screen:", ", ".join(sorted({(n.get("resource-id") or "").split("/")[-1] + ("[off]" if n.get("enabled") == "false" else "") for n in self.dump().iter("node") if n.get("resource-id")}))[:600])
            return False
        # R66: by id only: the text "6-digit" is on the sign-in form too ("We'll text you a 6-digit code"), so a Send that did not
        # take was taken for the code screen and the sign-in form snapped as "code"
        if m.wait_for(S, rid="^(code|code-boxes|code-screen)$", seconds=95) is None:
            say("code screen never showed; on screen:", " | ".join(t for t in (n.get("text") for n in self.dump().iter("node")) if t)[:400])
            m.screencap(S, self.out_dir() / f"{a.app}_signin-failed_{a.device}_f{a.font}_{a.market}_{a.lang}.png")
            return False
        time.sleep(1.5)
        self.snap("code", scroll=False)  # no swiping here: the field must keep its focus for the digits
        if os.environ.get("R60_LINKS") == "1":  # R60: the session comes from the test link's fixture, not from this phone (no shared seed login)
            return True
        for ch in "123456":
            m.sh(S, f"input text {ch}")
            time.sleep(0.25)
        ok = m.wait_for(S, rid=self.cfg["landing"], seconds=120) is not None
        self.wait_settled(3)
        return ok

    def regions(self):
        """The system navigation bar and the open keyboard (not in uiautomator's dump): read from dumpsys."""
        # R61 speed: the navigation bar does not move during a leg (read once); only the keyboard is asked each time, filtered on the phone
        grep_win = "dumpsys window | grep -E 'type=(navigationBars|ime) |NavigationBar|mFrame='"
        ime = m.adb(self.S, "shell", "dumpsys input_method | grep -E 'mInputShown|touchableRegion'", timeout=30)
        if getattr(self, "_win", None) is None or "mInputShown=true" in ime:  # the keyboard's frame is in the window dump too
            win = m.adb(self.S, "shell", grep_win, timeout=45)
            if getattr(self, "_win", None) is None:
                self._win = win
        else:
            win = self._win
        out = lc.system_regions_from_dumpsys(win, ime, self.W, self.H, self.dpi)
        return out + m.regions_extra() if IOS else out  # R64: the notch or Dynamic Island and the home indicator

    def set_geo(self) -> None:
        lat, lng = GEO[self.dev_market()]
        if REAL:  # R80: test location providers only (needs the shell's mock-location app-op, set and restored by the operator)
            for prov in ("gps", "network", "fused"):
                for c in (f"add-test-provider {prov}", f"set-test-provider-enabled {prov} true", f"set-test-provider-location {prov} --location {lat},{lng} --accuracy 20"):
                    m.sh(self.S, f"cmd location providers {c}")
            return
        m.adb(self.S, "emu", "geo", "fix", str(lng), str(lat))  # the emulator takes longitude first
        # the phone's time zone follows the market (the app no longer reads it, R59G; the clock and dates do)
        m.sh(self.S, "cmd alarm set-timezone " + ("Asia/Kolkata" if self.dev_market() == "in" else "America/Boise"))
        for prov in ("gps", "network", "fused"):  # R61: fused too (a US leg after an Indian one got the old fix); R59G: `geo fix` alone left every provider's last location empty (the app got no fix); a test provider always has one
            for c in (f"add-test-provider {prov}", f"set-test-provider-enabled {prov} true", f"set-test-provider-location {prov} --location {lat},{lng} --accuracy 20"):
                m.sh(self.S, f"cmd location providers {c}")

    def set_language(self, lang: str) -> bool:
        """Pick the UI language: the header pill when the screen has one (this device only), else the customer's account screen
        (account/language, rows "language-<code>"; saved on the account, so every run sets it, English included)."""
        if m.find(self.dump(), rid="^language-pill$") is not None:
            if m.find(self.dump(), rid="^language-pill-code$") is not None and any(
                    (n.get("text") or "").lower() == lang for n in self.dump().iter("node") if n.get("resource-id", "").endswith("language-pill-code")):
                return True
            m.tap(self.S, rid="^language-pill$", wait=3)
            ok = m.tap(self.S, rid=f"^language-option-{lang}$", wait=6)
            time.sleep(3)
            return ok
        if self.a.app != "customer":
            return lang == "en"
        self.link("account/language", 3)
        ok = self.tap(rid=f"^language-{lang}$", wait=8)
        time.sleep(3)
        m.sh(self.S, "input keyevent 4")
        time.sleep(1.5)
        return ok

    # ── capture + checks ──
    def out_dir(self) -> Path:
        a = self.a
        d = Path(a.root) / a.app / a.device / f"f{a.font}" / a.phase
        d.mkdir(parents=True, exist_ok=True)
        return d

    def settle(self, to_top: bool) -> ET.Element:
        """One dump: dismiss a debug build's LogBox toast (its X is at the toast's right end), and for a scroller fling back to
        the top (a tab keeps its scroll position, the earlier screen's end), so the capture is the screen as it opens."""
        root = self.dump()
        for _ in range(2):  # a tap on the toast's body opens the full-screen LogBox inspector: its Dismiss button closes it
            dismiss = next((n for n in root.iter("node") if (n.get("text") or n.get("content-desc")) == "Dismiss" and n.get("package") == self.pkg), None)
            if dismiss is None or not any((n.get("text") or "") == "Minimize" for n in root.iter("node")):
                break
            b = lc.bounds(dismiss)
            m.sh(self.S, f"input tap {(b[0] + b[2]) // 2} {(b[1] + b[3]) // 2}")
            time.sleep(.8)
            root = self.dump()
        for n in root.iter("node"):
            if lc.LOGBOX.match(n.get("content-desc", "") or n.get("text", "")):
                b = lc.bounds(n)
                m.sh(self.S, f"input tap {b[2] - 66} {(b[1] + b[3]) // 2}")
                time.sleep(.8)
                break
        if to_top and any(n.get("scrollable") == "true" for n in root.iter("node") if n.get("package") == self.pkg):
            x, y0, y1 = self.W // 2, int(self.H * .2), int(self.H * .9)
            # R67: on a screen with a map (the rider's offer, the customer's tracking) the swipes at the window's middle landed on the
            # map and flung it: the route was dragged out of view before every capture. There they start inside the scroller.
            box = self.scroller_box(root) if any(n.get("resource-id", "").split("/")[-1].startswith(MAP_IDS) for n in root.iter("node")) else None
            if box:
                x, y0, y1 = (box[0] + box[2]) // 2, box[1] + max(4, (box[3] - box[1]) // 20), box[3] - max(4, (box[3] - box[1]) // 20)
            m.sh(self.S, "; sleep 0.25; ".join([f"input swipe {x} {y0} {x} {y1} 90"] * 4))  # one adb call, not four
            # let the fling settle: a capture mid-scroll is not the screen as it opens
            root = self.wait_settled(1.2, least=.4) if self.fast() else (time.sleep(1.2) or root)
            self._swiped = True
        return root

    def bill_score(self, root) -> int:
        """R63: how much of the bill one picture shows: its lines and total wholly inside the screen and their scroller."""
        parents = {c: p for p in root.iter() for c in p}
        views = [lc.bounds(n) for n in root.iter("node") if n.get("resource-id") == "android:id/content" and lc.bounds(n)]
        window = (min(b[1] for b in views), max(b[3] for b in views)) if views else (0, self.H)
        n_ = 0
        for n in root.iter("node"):
            b = lc.bounds(n)
            if b and re.search(r"^bill-(line|total|label-)", n.get("resource-id") or ""):
                top, bottom = cc._vertical_box(n, parents, window)
                n_ += b[1] >= top and b[3] <= bottom
        return n_

    def keep_bill(self, d, name: str, png, root) -> None:
        """R63: <name>.bill.png is the picture that shows the most of the bill (all of it where it fits; on a small phone at
        2.0 the step with the most lines, the rest in the scroll parts)."""
        import shutil

        score = self.bill_score(root)
        if score > getattr(self, "_bill_best", 0):
            self._bill_best = score
            shutil.copyfile(png, d / f"{name}.bill.png")

    def capture_part(self, d, name: str, k: int, root, scr: dict, regions) -> list[dict]:
        """R63: one scroll step of a long screen: its picture (small WebP, <name>.pK.webp), its glyphs judged, and on a bill
        screen the first step with the whole total line saved as <name>.bill.png (the bill as its own picture)."""
        from PIL import Image

        png = d / f"{name}.p{k}.png"
        # the picture and the tree of one moment: a fling still settling moved the rows a pixel or two between them, and the glyph
        # check reads single pixel rows. Exactly still: every text at the same place before and after the picture.
        place = lambda r: [n.get("bounds") for n in r.iter("node") if n.get("text") and n.get("package") == self.pkg]  # noqa: E731  (a ticking timer changes its words, not its place)
        for _ in range(6):
            m.screencap(self.S, png)
            after = self.dump()
            if place(after) == place(root):
                break
            root = after
            time.sleep(.4)
        # mid-scroll, rows pass under the bars that stay put (the test-site banner, Back, a sticky chip row): text under one of
        # those is scrolled under it, not cut; the top view and the end of the scroll judge what bars cover
        items, _parents = lc.flatten(root)
        bars = [i.b for i in items if lc.is_sticky(i)]
        found = [dict(f, where=f"scroll part {k}") for f in cc.glyph_clip(png, root, pkg=self.pkg, regions=regions)
                 if not (f.get("bounds") and any(lc.inter(lc.bounds_str(f["bounds"]), b) > 0 for b in bars))]
        if scr.get("bill"):
            self.keep_bill(d, name, png, root)
        Image.open(png).convert("RGB").save(d / f"{name}.p{k}.webp", "WEBP", quality=60)
        png.unlink()
        return found

    def keyboard_up(self) -> bool:
        return "mInputShown=true" in m.sh(self.S, "dumpsys input_method | grep -m1 mInputShown")

    def focus_each(self, d, name: str, most: int = 4) -> list[dict]:
        """R64: tap each text field on the screen (up to `most`) and judge it with the keyboard up: the field, and the submit button,
        wholly above the keyboard (cc.focused_visible). A picture of each (<name>.kN.webp). BACK only while the keyboard shows."""
        from PIL import Image

        def fields(root):
            tiny = 4 * (self.dpi or 160) / 160
            out = []
            for n in root.iter("node"):
                b = lc.bounds(n)
                if "EditText" in (n.get("class") or "") and n.get("package") == self.pkg and b and b[2] - b[0] > tiny and b[3] - b[1] > tiny:
                    out.append(n)
            return out

        root = self.dump()
        keys = [(n.get("resource-id") or "", n.get("content-desc") or "", i) for i, n in enumerate(fields(root))][:most]
        # each field's whole height, where it shows clear of every scroller edge (cc.focused_visible: flush with an edge is not cut)
        parents = {c: p for p in root.iter() for c in p}
        natural = {}
        for n in fields(root):
            b = lc.bounds(n)
            top, bottom = cc._vertical_box(n, parents, (0, self.H))
            if b[1] > top and b[3] < bottom:
                natural[(n.get("resource-id") or "").split("/")[-1] or n.get("content-desc") or ""] = b[3] - b[1]
        found: list[dict] = []
        for k, (rid, desc, i) in enumerate(keys, 1):
            if self.keyboard_up():
                m.sh(self.S, "input keyevent 4")
                time.sleep(.8)
            now = fields(self.dump())
            hit = next((n for n in now if (n.get("resource-id") or "", n.get("content-desc") or "") == (rid, desc) and (rid or desc)), None)
            hit = hit if hit is not None else (now[i] if i < len(now) else None)
            if hit is None:
                continue
            x0, y0, x1, y1 = lc.bounds(hit)
            m.sh(self.S, f"input tap {(x0 + x1) // 2} {(y0 + y1) // 2}")
            for _ in range(8):  # the keyboard opens, then the screen moves the field above it (the app tries again up to 1.6 s)
                time.sleep(.4)
                if self.keyboard_up():
                    break
            time.sleep(1.8)
            after = self.dump()
            got = [dict(f, where=f"field {k} tapped") for f in cc.focused_visible(after, self.regions(), self.W, self.H, self.dpi, self.pkg, natural)]
            if got:  # the tree of a failing tap, beside its picture
                (d / f"{name}.k{k}.xml").write_text(ET.tostring(after, encoding="unicode"), encoding="utf-8")
            png = d / f"{name}.k{k}.png"
            m.screencap(self.S, png)
            Image.open(png).convert("RGB").save(d / f"{name}.k{k}.webp", "WEBP", quality=60)
            png.unlink()
            found += got
        if keys and self.keyboard_up():
            m.sh(self.S, "input keyevent 4")
            time.sleep(.8)
        return found

    def snap(self, screen: str, allow=(), scroll: bool = True, top: bool = True) -> None:
        a = self.a
        if screen not in self._wanted_ids():
            return
        name = f"{a.app}_{screen}_{a.device}_f{a.font}_{a.market}_{a.lang}"
        d = self.out_dir()
        self.keep_turned(quiet=True)  # R85: a leg on its side came up upright partway through its screens (customer, 7" at 2.0)
        t0 = time.time()
        marks: list[tuple[str, float]] = []
        mark = lambda k: marks.append((k, round(time.time() - t0, 1)))  # noqa: E731  (R61: where a screen's seconds go, printed with its result)
        self._swiped = False
        # R61 speed: a screen opened cold by its test link is at its top already; fling back only when something scrolled it
        scr_cfg = next((x for x in self.cfg["screens"] if x["id"] == screen), {"id": screen})
        if scr_cfg.get("no_spinner") or scr_cfg.get("enabled"):
            self.wait_ready(scr_cfg)  # R62: the bill loaded and Pay enabled before the picture (checkout was caught mid-load)
        settled = self.settle(scroll and top and (not self.LINKS() or getattr(self, "_moved", True)))
        if (a.app, screen) in rs.MAPS:  # R67: a map fits its route after its tiles and a 0.6 s camera move: wait for its report (20 s at most)
            for _ in range(20):
                if not rs.map_state(self.dump(), a.app, screen):
                    break
                time.sleep(1)
            settled = None
        mark("settle")
        png = d / f"{name}.png"
        sig = self.shape if self.fast() else ET.tostring  # R61: a ticking timer is not movement (see shape)
        before = sig(settled) if settled is not None and self.fast() else None
        for _ in range(4):  # the picture and the tree must be the same moment (a screen still animating gives a picture of one state and a tree of the next)
            before = before or sig(self.dump())
            m.screencap(self.S, png)
            root = self.dump()
            if sig(root) == before:
                break
            before = None
            time.sleep(.5 if self.fast() else 1.5)
        (d / f"{name}.xml").write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")
        if not scr_pre_login(self.cfg, screen):  # R61: the signed-in screens' words, for the leg's own-market check
            self.summary.setdefault("_texts", []).extend(t for _n, _r, text, desc in cc._strings(root) for t in (text, desc) if t)
        mark("shot")
        regions = self.regions()
        mark("regions")
        scrollable = scroll and any(n.get("scrollable") == "true" for n in root.iter("node") if n.get("package") == self.pkg)
        layout = lc.check(root, self.W, self.H, self.dpi, mode="top" if scrollable else "static", must_show=lc.must_show_for(a.app, screen), regions=regions)
        # R66: the screen class: an expanded window never shows one stretched phone column; the sizes are compared across legs (report)
        cm = rc.metrics(root, self.W, self.H, self.dpi, self.pkg)
        # R66: with the keyboard up a short window shows its compact layout on purpose (title folded, smaller lines): not compared
        cm["keyboard"] = self.keyboard_up()
        (d / f"{name}.classes.json").write_text(json.dumps(dict(cm, screen=screen, market=a.market, lang=a.lang)), encoding="utf-8")
        layout += rc.check(cm)
        wording = mw.check(root, a.market, a.lang)
        # R67: basic sense: nothing chosen for the user, maps with their pins and route, no dash for a value, no sparse tablet pane
        sense = rs.check(root, a.app, screen, self.W, self.H, self.dpi, self.pkg)
        scr = scr_cfg
        valid = cc.validity(root, scr, a.market, a.lang, signed_in=not scr.get("pre_login")) + cc.glyph_clip(png, root, pkg=self.pkg, regions=regions)
        valid += cc.settled_check(root, scr, self.pkg)  # R62: never a spinner or a disabled Pay
        valid += sense
        if not REAL and os.environ.get("R83_ROT") in ("1", "3"):  # R84: a leg on its side captured upright passed as OK (7" board)
            from PIL import Image
            with Image.open(png) as shot:
                if shot.width < shot.height:
                    valid.append({"rule": "not-turned", "node": screen, "bounds": None, "detail": f"captured upright ({shot.width}x{shot.height}), leg wants rotation {os.environ['R83_ROT']}"})
        if IOS:  # R64: an iPhone never reads "Google Pay" or "Play Store"; Apple Pay only in the US
            valid += cc.ios_wording(root, screen, a.market)
        self._bill_best = 0
        if scr.get("bill"):
            self.keep_bill(d, name, png, root)  # R63: the whole bill already on the first view (a tall phone)
        seen = [root]
        audit = light_audit(root, self.pkg)
        # R64: a focused field (and the screen's submit button) wholly above the keyboard: as the screen opened, then each field tapped
        valid += cc.focused_visible(root, regions, self.W, self.H, self.dpi, self.pkg)
        valid += self.focus_each(d, name)
        mark("checks")
        if scrollable:  # the end of the scroller: nothing may be left under a bar
            end_root = root
            # R62: the end of the list with the keyboard closed (search opens with it up: the list behind it never reached its end in
            # 15 rounds). BACK only while the keyboard shows: then it only closes the keyboard, never leaves the screen.
            if self.keyboard_up():
                m.sh(self.S, "input keyevent 4")
                time.sleep(.8)
                end_root = self.dump()
                seen.append(end_root)
            reached = False
            self._still_once = False
            part = 0
            # R63: every part of a long screen is captured and checked (the bill, a form's foot): one swipe of less than a screen a
            # round (half a screen on a bill), a picture of each step (<name>.pN.webp) and its glyphs judged; the bill on its own too.
            # R66: then each other pane side by side with it, to its end too (the tablet bill pane held the tip and the total)
            which = 0
            for _ in range(90):  # a long list at 2.0 on a small phone needs more of the shorter steps
                box = self.scroller_box(end_root, which)
                if not box:
                    reached = True
                    break
                m.sh(self.S, self.swipe_cmd(True, box, .5 if scr.get("bill") else .8, end_root))
                time.sleep(.5)
                nxt = self.dump()
                seen.append(nxt)
                moved = self.scrolled(end_root, nxt, which)
                end_root = nxt
                if moved:
                    part += 1
                    valid += self.capture_part(d, name, part, nxt, scr, regions)
                if not moved and not getattr(self, "_still_once", False):
                    # R62: a short bill swipe that did not take is not the end (checkout lost its tip and total). R66: any screen: the
                    # closed restaurant's list on the foldable on its side was called ended mid-list after one still swipe
                    self._still_once = True
                    continue
                self._still_once = False
                if not moved:
                    reached = True
                    if self.scroller_box(end_root, which + 1):
                        which += 1
                        reached = False
                        continue
                    break
            (d / f"{name}.end.xml").write_text(ET.tostring(end_root, encoding="unicode"), encoding="utf-8")
            # R61: a long menu at large text needs more than 5 rounds; judging the middle of the list as its end reported every row
            # under the navigation bar. Only the real end is judged; a scroller that never stops is a capture finding of its own.
            end = lc.check(end_root, self.W, self.H, self.dpi, mode="end", regions=self.regions()) if reached else []
            if not reached:
                valid.append({"rule": "no-scroll-end", "node": screen, "bounds": None, "detail": "still scrolling after every round of swipes"})
            layout += [dict(f, where="end of scroll") for f in end if not any(g["rule"] == f["rule"] and g["node"] == f["node"] for g in layout)]
            if layout:
                m.screencap(self.S, d / f"{name}.end.png")
            wording += [w for w in mw.check(end_root, a.market, a.lang) if w not in wording]
        if scr.get("bill"):  # R62: the whole bill, from every dump of the scroll, adding up exactly
            valid += cc.bill_check(seen, screen)
            if not (d / f"{name}.bill.png").exists():
                valid.append({"rule": "bill", "node": screen, "bounds": None, "detail": "no picture shows a whole bill line"})
        # R63: text cut by a scroller's edge in every capture, and labels cut to an ellipsis (the app's own log)
        valid += cc.never_whole(seen, self.pkg)
        try:
            valid += cc.truncated(m.sh(self.S, "logcat -d -s ReactNativeJS:I"), tuple(allow))
        except Exception as e:  # noqa: BLE001 - the log is a check's input: a failure to read it is a finding, not a pass
            valid.append({"rule": "truncated", "node": screen, "bounds": None, "detail": f"app log unreadable: {e}"[:120]})
        mark("end")
        f = {"layout": layout, "wording": wording, "audit": audit, "capture": valid}
        (d / f"{name}.findings.json").write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
        n = len(layout) + len(wording) + len(audit) + len(valid)
        self.summary["captured"][screen] = str(png)
        if n:
            self.summary["findings"][screen] = f
        if any(v["rule"] == "wrong-screen" for v in valid):  # R61: what the app's own requests said (failed calls are logged as "[api] ... status")
            try:
                tail = [ln for ln in m.sh(self.S, "logcat -d -s ReactNativeJS:I").splitlines() if "[api]" in ln][-6:]
                say(f"{screen}: app's failed requests", " | ".join(t[-110:] for t in tail) or "none logged")
            except Exception:  # noqa: BLE001 - a diagnostic only
                pass
        say(f"{screen}: {n} finding(s) [{' '.join(f'{k}={v}' for k, v in marks)}]", json.dumps(layout[:2] + wording[:2] + valid[:2], ensure_ascii=False)[:300] if n else "")

    def _wanted_ids(self):
        w = self.a.screens.split(",") if self.a.screens else None
        return {s["id"] for s in self.cfg["screens"] if w is None or s["id"] in w}

    # ── walk ──
    API = {"us": "https://api.qa.bhojango.com", "in": "https://api.qa.in.bhojango.com"}

    def open_kitchen_id(self) -> str | None:
        """An open, deliverable kitchen for the market's drop point, from the QA discover API (the app shows the same list)."""
        import urllib.request
        lat, lng = GEO[self.a.market]
        try:
            d = json.loads(urllib.request.urlopen(f"{self.API[self.a.market]}/api/v1/discover?lat={lat}&lng={lng}", timeout=30).read())
        except Exception as e:  # noqa: BLE001
            say("discover failed", e)
            return None
        ks = [k for k in d.get("restaurants", []) if k.get("open_now") and k.get("deliverable") and not k.get("closed_for_now")
              and not k.get("not_taking_orders") and not k.get("temporarily_unavailable")]
        return ks[0]["id"] if ks else None

    def tap_open_kitchen(self, tries=16) -> bool:
        # R62: the customers' own demo kitchen (the signed-in fixture's), never the first open one on the list: that can be a kitchen a
        # partner job runs as its tablet at that moment, and when that app closed the dish read "Not taking orders right now"
        kid = (getattr(self, "_last_ids", None) or {}).get("restaurant_id") if self.a.app == "customer" else None
        kid = kid or self.open_kitchen_id()
        if kid:
            self.link(f"restaurant/{kid}", 5)
            return m.wait_for(self.S, rid="^kitchen$", seconds=20) is not None
        say("no kitchen is open now in", self.a.market)
        return False

    def tap_open_kitchen_ui(self, tries=16) -> bool:
        """Open kitchens' pages until one is open now (a closed kitchen's page has no add button: no item or bag to show).
        Cards already tried are skipped; the app's back returns to the list."""
        tried: set[str] = set()
        for _ in range(tries):
            root = self.dump()
            card = next((n for n in root.iter("node") if re.match(r"^kitchen-card-", n.get("resource-id", "")) and n.get("resource-id") not in tried
                         and lc.bounds(n) and 250 < lc.bounds(n)[1] and lc.bounds(n)[3] < self.H - 250), None)
            if card is None:
                m.swipe_up(self.S, .4)
                time.sleep(.8)
                continue
            tried.add(card.get("resource-id"))
            b = lc.bounds(card)
            m.sh(self.S, f"input tap {(b[0] + b[2]) // 2} {(b[1] + b[3]) // 2}")
            if m.wait_for(self.S, rid="^kitchen$", seconds=12) is None:
                continue
            time.sleep(2)
            page = self.dump()
            if m.find(page, rid="kitchen-banner-closed") is None and m.find(page, rid="dish-blocked-reason") is None and m.find(page, rid="^dish-add-blocked$") is None:
                return True
            m.sh(self.S, "input keyevent 4")
            time.sleep(2)
        return False

    def steps(self, reach) -> bool:
        self.why = None
        for st in reach:
            # R61 speed: the dump before the step, so the wait after it ends when the screen has changed and is still (at most the old sleep)
            pre = ET.tostring(self.dump()) if self.fast() and any(k in st for k in ("tap", "type", "back", "link", "scroll_to")) else None
            if any(k in st for k in ("tap", "type", "back", "scroll_to", "restart", "open_kitchen")):
                self._moved = True
            if "open_kitchen" in st:
                if not self.tap_open_kitchen():
                    return False
                time.sleep(2)
            if "net" in st:
                self.net(st["net"] == "on")
            if "link" in st:
                self.link(st["link"], 2.5)
            if "tap" in st and st.get("unless") and m.find(self.dump(), rid=st["unless"]) is not None:
                continue  # R61: already there (the offer fixture's rider is online, so there is no Go online button)
            if "tap" in st and "^tab-" not in st["tap"] and "^rail-" not in st["tap"]:
                self.show(st["tap"], tries=4)
            if "tap" in st and not self.tap(rid=st["tap"], wait=10):
                self.why = f"no element {st['tap']} to tap"
                return False
            if "require_absent" in st and m.find(self.dump(), rid=st["require_absent"]) is not None:
                self.why = st.get("why", f"{st['require_absent']} is on screen")
                return False
            if "scroll_to" in st and not self.scroll_to(st["scroll_to"], center=bool(st.get("center"))):
                self.why = f"{st['scroll_to']} never came into view"
                return False
            if "type" in st:
                rid, text = st["type"].split("=", 1)
                m.type_into(self.S, f"^{rid}$", text)
            if "restart" in st:  # a cold start (offline: the home screen cannot load and shows its error state)
                m.sh(self.S, f"am force-stop {self.pkg}")
                m.start_app(self.S, self.pkg)  # R62: not inside the remove-task kill after force-stop
                time.sleep(st.get("sleep", 8))
            if "back" in st:
                m.sh(self.S, "input keyevent 4")
            if pre is not None:
                self.wait_settled(st.get("sleep", 1) + 2, since=pre, least=.5)
            elif not self.fast() or not any(k in st for k in ("restart", "net")):
                time.sleep(st.get("sleep", 1))
        return True

    LINKS = lambda self: os.environ.get("R60_LINKS") == "1" and bool(os.environ.get("QA_FIXTURE_KEY"))  # noqa: E731
    # A customer fixture with no address leaves the app without a market and a delivery point (no kitchens, the IP-based country: the
    # CI runner is American). cart-with-items has a saved address in the market, so it is the signed-in customer of every link screen.
    FIXTURE_FOR = {"customer-signed-in": "cart-with-items"}
    BASE = {"customer": ("cart-with-items", "home"), "partner": ("partner-signed-in", "orders"), "rider": ("rider-signed-in", "drive")}

    def on_screen(self, rx: str) -> bool:
        pat = re.compile(rx, re.I)
        return any(pat.search(s) for n in self.dump().iter("node") for s in (n.get("resource-id", "").split("/")[-1], n.get("text") or "", n.get("content-desc") or "") if s)

    def open_link(self, fixture: str, screen: str, offline: bool = False, kind: str = "", expect: list | None = None) -> dict:
        """Make the fixture (deleted by the workflow's cleanup step: every id goes to R60_FIXTURE_LOG) and open its test link."""
        from urllib.parse import urlencode
        fx = self.fixture(fixture)
        m.sh(self.S, f"am force-stop {self.pkg}")  # a cold start with the link: nothing of the earlier fixture's session is left in memory
        time.sleep(.3 if self.fast() else 1.5)
        self._moved = False
        ids = fx.get("ids") or {}
        self._last_ids = ids
        sc = next((x for x in self.cfg["screens"] if x["id"] == screen), {})
        # R83: "link_as": the screen the link names (a state of a screen an older build knows, e.g. the board with orders: "orders")
        q = {"screen": sc.get("link_as", screen), "token": fx.get("access_token", ""), "refresh": fx.get("refresh_token", ""),
             "net": "offline" if offline else "online", "country": self.a.market.upper()}
        if "{id}" in (sc.get("link_screen") or ""):
            # R61: "/delivery/{id}" got the kitchen's id (only paths with "order" in them got the order): the rider saw "not yours"
            q["id"] = ids.get("restaurant_id") if "restaurant" in sc["link_screen"] else ids.get("order_id") or ids.get("restaurant_id")
        if ids.get("menu_item_ids") and ids.get("restaurant_id") and kind == "cart":
            # R62: every dish the fixture picked (enough for the kitchen's minimum order: two sat under it, Pay stayed off), and a tip
            q["restaurant"], q["items"] = ids["restaurant_id"], ids["menu_item_ids"] if isinstance(ids["menu_item_ids"], str) else ",".join(ids["menu_item_ids"])
            q["tip"] = "20" if self.a.market == "in" else "3"
        q = {k: v for k, v in q.items() if v}
        url = f"{self.cfg['scheme']}://qa/open?{urlencode(q)}"
        m.sh(self.S, f"am start -a android.intent.action.VIEW -d '{url}' {self.pkg}")
        if self.fast():
            self.wait_expected(url, expect)
        else:
            time.sleep(6)
            for attempt in range(3):  # a cold start can be slow: wait until a screen this one expects shows, then open the link once more
                if not expect or any(self.on_screen(rx) for rx in expect):
                    break
                time.sleep(5)
                if attempt == 1:
                    m.sh(self.S, f"am start -a android.intent.action.VIEW -d '{url}' {self.pkg}")
                    time.sleep(6)
        if self.a.app == "partner" and m.find(self.dump(), rid="^kitchens-screen$") is not None:
            # the seed owner has several kitchens: the app asks which one this tablet is for. Pick the fixture's own, then open the link again.
            rid = ids.get("restaurant_id")
            self.show(f"^kitchen-{rid}$" if rid else "^kitchen-[0-9a-f-]{8,}$", tries=8)
            if not m.tap(self.S, rid=f"^kitchen-{rid}$" if rid else "^kitchen-[0-9a-f-]{8,}$", nth=0, wait=6):
                m.tap(self.S, rid="^kitchen-[0-9a-f-]{8,}$", nth=0, wait=6)
            m.wait_for(self.S, rid="^rail-orders$", seconds=60)
            self.wait_settled(3)
            m.sh(self.S, f"am start -a android.intent.action.VIEW -d '{url}' {self.pkg}")
            self.wait_expected(url, expect) if self.fast() else time.sleep(5)
        return ids

    def wait_ready(self, scr: dict, most: float = 25) -> None:
        """R62: until the screen's own readiness holds (no spinner, the buttons it is about enabled: cc.settled_check), at most `most` s.
        Still not ready then: the capture records it (a real slow load is a finding, never a picture of a spinner passed as done)."""
        t0 = time.time()
        while time.time() - t0 < most:
            try:
                if not cc.settled_check(m.dump(self.S), scr, self.pkg):
                    return
            except RuntimeError:
                pass
            time.sleep(.5)
        say(f"{scr.get('id')}: not ready after {most:.0f} s")

    def wait_expected(self, url: str | None, expect: list | None, most: float = 30) -> None:
        """R61 speed: after a test link, wait until a node the screen expects shows (polled), then until the screen is still with no
        spinner (data loaded), instead of the fixed 6 s + 5 s. No sign after 12 s: open the link once more (a slow cold start drops it)."""
        pats = [re.compile(rx, re.I) for rx in (expect or [])]
        t0, resent, seen = time.time(), False, 0
        while time.time() - t0 < most:
            try:
                root = m.dump(self.S)
            except RuntimeError:
                root = None
            hit = False
            if root is not None and any(n.get("package") == self.pkg for n in root.iter("node")):
                # R62: every node the screen expects (the capture check needs them all: the bag showed before its bill loaded)
                hay = [x for n in root.iter("node") for x in (n.get("resource-id", "").split("/")[-1], n.get("text") or "", n.get("content-desc") or "") if x]
                hit = not pats or all(any(p.search(x) for x in hay) for p in pats)
            # R62: twice in a row: the first dump after the link can still be the screen before it (the rider's offline earnings
            # matched "connect" on the old screen, then the picture was the splash of the restart)
            seen = seen + 1 if hit else 0
            if seen >= 2:
                break
            if url and not resent and time.time() - t0 > 12:
                m.sh(self.S, f"am start -a android.intent.action.VIEW -d '{url}' {self.pkg}")
                resent = True
            time.sleep(.4)
        self.wait_settled(8, least=1.0)

    # ── R61 speed: fixtures ──
    # The signed-in states no screen changes on the server: one per pass, made in the background at the pass's start. Every other
    # fixture is made when its screen comes and deleted right after it: the partner fixtures and the customers' orders share the
    # seed kitchens, so a fixture made ahead (a partner-new-order's pending order) or left until the job's end showed up on other
    # screens, in this job and in the other jobs of the same market (the new-order takeover over the payouts and help screens).
    SHARED = {"cart-with-items", "partner-signed-in", "rider-signed-in"}
    SHARED_TTL = 480  # s: a fresh one well inside the access token's life (the app must not need to refresh it mid-pass)

    def _create(self, name: str) -> dict:
        import qa_fixtures as qf  # noqa: PLC0415
        return qf.create(self.a.market, name, os.environ.get("R60_FIXTURE_LOG"))

    def _delete(self, fx: dict) -> None:
        import qa_fixtures as qf  # noqa: PLC0415
        try:
            qf.delete(self.a.market, fx["fixture_id"])
        except Exception as e:  # noqa: BLE001  (the job's cleanup step deletes what is left)
            say("fixture delete failed:", type(e).__name__, str(e)[:80])

    def plan_fixtures(self, names: list[str]) -> None:
        self._pool = self._pool or cf.ThreadPoolExecutor(4)
        for n in dict.fromkeys(x for x in names if x in self.SHARED):
            self._shared[n] = (time.time(), self._pool.submit(self._create, n))

    def fixture(self, name: str) -> dict:
        if self._pool is None or name not in self.SHARED:
            fx = self._create(name)
            self._used = fx
            return fx
        made = self._shared.get(name)
        if made is None or time.time() - made[0] > self.SHARED_TTL or (made[1].done() and made[1].exception() is not None):
            if made is not None and made[1].done() and made[1].exception() is None:
                self._pool.submit(self._delete, made[1].result())
            made = (time.time(), self._pool.submit(self._create, name))
            self._shared[name] = made
        return made[1].result()

    def done_with_fixture(self) -> None:
        """The screen is captured: its own fixture goes now (in the background)."""
        fx, self._used = getattr(self, "_used", None), None
        if fx and fx.get("fixture_id"):
            (self._pool or cf.ThreadPoolExecutor(1)).submit(self._delete, fx)

    def fixture_name(self, s: dict) -> str | None:
        """The fixture reach_screen will open this screen with (None: none, it is reached by taps)."""
        if s.get("link_screen") and s.get("fixture"):
            return self.FIXTURE_FOR.get(s["fixture"], s["fixture"])
        if not s.get("pre_login"):
            return self.BASE[self.a.app][0]
        return None

    def reach_screen(self, s: dict) -> bool:
        """R60: with R60_LINKS=1 a screen opens by the QA test link (the app's qa/open route, QA builds only) with a fresh fixture's
        session, then the taps its reach steps make after the link (open the name editor, type a search); a screen with no fixture
        of its own first signs in by the app's base fixture, then runs its reach steps. Otherwise by its reach steps."""
        self.why = None
        if self.LINKS():
            try:
                reach = s["reach"]
                if s.get("link_screen") and s.get("fixture"):
                    fixture = self.FIXTURE_FOR.get(s["fixture"], s["fixture"])
                    self.open_link(fixture, s["id"], offline=any("net" in st for st in reach),
                                   kind="cart" if s["fixture"] in ("cart-with-items", "checkout") else "",
                                   expect=None if any("net" in st for st in reach) else s.get("expect"))
                    # the taps after the link, only when the reach's own first step is the link to this very screen (the bag's reach goes home first)
                    same = bool(reach) and "link" in reach[0] and "/" + reach[0]["link"].strip("/") == s["link_screen"]
                    post = s.get("after_link") or ([st for st in reach[1:] if "open_kitchen" not in st and "link" not in st] if same else [])
                    ok = self.steps(post) if post else True
                    if ok and post and self.fast() and s.get("expect"):  # R61: what the steps lead to may come later than the screen settles
                        self.wait_expected(None, s["expect"], most=max(8, sum(st.get("sleep", 1) for st in post) + 4))
                    return ok
                if not s.get("pre_login"):
                    fixture, screen = self.BASE[self.a.app]
                    self.open_link(fixture, screen)
            except urllib.error.HTTPError as e:
                if e.code == 409:  # the fixture server cannot make this state now (no open demo kitchen at this hour in that market): not an app finding
                    self.why = f"optional, fixture unavailable now (HTTP 409: the QA data needs an open demo kitchen in the {self.a.market.upper()} market)"
                    return False
                say("test link failed, using the reach steps: HTTP", e.code)
            except Exception as e:  # noqa: BLE001
                say("test link failed, using the reach steps:", type(e).__name__, str(e)[:80])
        return self.steps(s["reach"])

    def keep_turned(self, quiet: bool = False) -> None:
        """R83: a matched leg turned on its side (R83_ROT from r61_job) stays turned for every text-size pass: the second pass of a
        leg came up upright. The emulator is turned (the console's rotate, a quarter counter-clockwise a time) until the screen's
        rotation is the leg's, and the screen size is read again."""
        want = os.environ.get("R83_ROT")
        if REAL or want is None:
            return
        turned = 0
        for _ in range(4):
            now = re.search(r"ROTATION_(\d+)", m.sh(self.S, "dumpsys window displays | grep -m1 mCurrentRotation") or "")
            if now and int(now.group(1)) // 90 == int(want):
                break
            m.adb(self.S, "emu", "rotate")
            turned += 1
            time.sleep(1.5)
        if quiet and not turned:
            return
        self.W, self.H = m.screen_size(self.S)
        say(f"turned: rotation {want}, screen {self.W}x{self.H}" + (f" (again, {turned} quarter turn(s))" if quiet else ""))

    def font_pass(self) -> None:
        a = self.a
        m.sh(self.S, f"settings put system font_scale {a.font}")
        lat, lng = GEO[self.dev_market()]
        if not REAL:
            m.adb(self.S, "emu", "geo", "fix", str(lng), str(lat))
        time.sleep(2)
        self.keep_turned()
        screens = [s for s in self.cfg["screens"] if s["id"] in self._wanted_ids()]
        default = "main" if "main" in self.cfg["personas"] else next(iter(self.cfg["personas"]))
        persona_of = lambda s: "links" if self.LINKS() else s.get("persona", default)  # noqa: E731  (links: every session comes from a fixture, one pass)
        for persona in dict.fromkeys(persona_of(s) for s in screens):
            mine = [s for s in screens if persona_of(s) == persona]
            if persona != "links" and not self.cfg["personas"][persona].get(a.market):
                for s in mine:
                    self.summary["missing"][s["id"]] = f"no seeded '{persona}' account in the {a.market.upper()} market"
                continue
            phone = self.take_phone(persona)
            if phone is None:
                for s in mine:
                    self.summary["missing"][s["id"]] = "every seed phone for this persona stayed busy"
                continue
            if not self.launch_clean():
                for s in mine:
                    self.summary["missing"][s["id"]] = "app never reached its sign-in screen"
                self.release_phone()
                continue
            self.wait_settled(3)
            ok = True
            if a.lang != "en" and not self.set_language(a.lang):  # the sign-in screens in the language too
                # R62: a server still starting (502 after a deploy) left the sign-in screen without its language pill: the whole leg
                # was captured in English. One fresh start, then the language again.
                say("language did not take: one more clean start")
                if self.launch_clean():
                    self.wait_settled(3)
                    self.set_language(a.lang)
            for s in mine:
                if s["id"] in ("signin", "signin-form"):
                    if self.steps(s["reach"]):
                        self.snap(s["id"], top=not s.get("keep_scroll"))
                    else:
                        self.summary["missing"][s["id"]] = "step failed: " + json.dumps(s["reach"])[:80]
            if a.presign_only:  # R59G: only the signed-out screens (the sign-in market proof): no login
                self.release_phone()
                continue
            if not self.sign_in(persona, phone):  # snaps "code"
                ok = False
                say("sign-in failed for", persona)
            if not ok:
                for s in mine:
                    if s["id"] not in self.summary["captured"] and not s.get("pre_login"):
                        self.summary["missing"][s["id"]] = f"could not sign in as {persona}"
                self.release_phone()
                continue
            if os.environ.get("R60_LINKS") != "1" and m.find(self.dump(), rid="^name-screen$") is None:  # signed in as a person who has a name: set the language (English too: it is saved on the account)
                if not self.set_language(a.lang):
                    say("could not set the language to", a.lang)
            if m.find(self.dump(), rid="^name-screen$") is not None:  # a first sign-in asks for a name
                for s in mine:
                    if s["id"] == "name":
                        self.snap("name")
                m.tap(self.S, rid="name-skip")
                time.sleep(3)
            if m.find(self.dump(), rid="^kitchens-screen$") is not None:  # a partner with several kitchens picks one
                for s in mine:
                    if s["id"] == "kitchens":
                        self.snap("kitchens")
                self.show("^kitchen-[0-9a-f-]{8,}$", tries=8)
                m.tap(self.S, rid="^kitchen-[0-9a-f-]{8,}$", nth=0, wait=6)
                m.wait_for(self.S, rid="^rail-orders$", seconds=60)
                time.sleep(4)
            if self.LINKS():
                self.plan_fixtures([f for s in mine if not s.get("pre_login") and s["id"] not in self.summary["captured"]
                                    and s["id"] not in ("name", "kitchens") and (f := self.fixture_name(s))])
            for s in mine:
                if s.get("pre_login") or s["id"] in self.summary["captured"]:
                    continue
                if s["id"] in ("name", "kitchens"):  # shown only to an account that is asked (first sign-in; several kitchens)
                    self.summary["missing"][s["id"]] = "optional, not shown to this account"
                    continue
                try:
                    m.sh(self.S, "logcat -c")  # R63: this screen's own "[truncated]" lines only (cc.truncated)
                    if self.reach_screen(s):
                        self.snap(s["id"], s.get("allow_ellipsis", ()), top=not s.get("keep_scroll"))
                        if self.server_down(s["id"]):  # R64: QA itself was down, not the app: once more when it answers
                            self.done_with_fixture()
                            self.summary["findings"].pop(s["id"], None)
                            self.summary["captured"].pop(s["id"], None)
                            m.sh(self.S, "logcat -c")
                            if self.reach_screen(s):
                                self.snap(s["id"], s.get("allow_ellipsis", ()), top=not s.get("keep_scroll"))
                            else:
                                self.summary["missing"][s["id"]] = "unreachable after QA was down: " + (self.why or "")[:80]
                    else:
                        self.summary["missing"][s["id"]] = (self.why if (self.why or "").startswith("optional") else ("optional, not on this account: " if s.get("optional") else "unreachable: ") + (self.why or json.dumps(s["reach"])[:100]))
                except Exception as e:  # noqa: BLE001  one screen failing must not end the pass
                    self.summary["missing"][s["id"]] = f"error: {type(e).__name__}: {str(e)[:80]}"
                    say("error on", s["id"], e)
                self.done_with_fixture()
                if self.offline or (any("net" in st for st in s["reach"]) and not self.fast()):
                    self.net(True)
                if not self.LINKS():  # the next test link cold-starts the app itself
                    m.sh(self.S, f"am start -n {self.pkg}/.MainActivity")
                    time.sleep(1.5)
            self.release_phone()

    def server_down(self, screen: str) -> bool:
        """R64: the screen came out wrong and the app's own log shows QA unreachable (502/503/504, refused connections), as in
        full run 51725898385 when the QA server dropped for two minutes and every job's screens read wrong. Waits until both QA
        health URLs answer (at most 5 minutes) and says so; the screen is then taken once more. Any other finding stands."""
        f = self.summary["findings"].get(screen) or {}
        if not any(v.get("rule") == "wrong-screen" for v in f.get("capture", [])):
            return False
        log = m.sh(self.S, "logcat -d -s ReactNativeJS:I")
        if not re.search(r"\[api\][^\n]* (502|503|504) |ConnectException|Failed to connect|Network request failed", log):
            return False
        import urllib.request
        end = time.time() + 300
        while time.time() < end:
            try:
                if all(urllib.request.urlopen(f"{u}/health", timeout=10).status == 200 for u in self.API.values()):
                    break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(10)
        say(f"{screen}: QA was unreachable (the app's log); taking the screen once more")
        return True

    def finish(self) -> int:
        a = self.a
        if self._pool is not None:
            for _t, fut in self._shared.values():
                if fut.done() and fut.exception() is None:
                    self._pool.submit(self._delete, fut.result())
            self._pool.shutdown(wait=True)
        want = [s["id"] for s in self.cfg["screens"] if s["id"] in self._wanted_ids()]
        missing = {k: v for k, v in self.summary["missing"].items()}
        for sid in want:
            if sid not in self.summary["captured"] and sid not in missing:
                missing[sid] = "not captured"
        self.summary["missing"] = missing
        self.summary["inventory"] = want
        d = Path(a.root) / a.app / a.device / f"f{a.font}" / a.phase
        d.mkdir(parents=True, exist_ok=True)
        (d / f"summary_{a.market}_{a.lang}.json").write_text(json.dumps(self.summary, ensure_ascii=False, indent=1), encoding="utf-8")
        texts = self.summary.pop("_texts", [])
        if os.environ.get("R60_OPPOSITE") == "1" and self.summary["captured"]:
            # R61: a phone set to the other market must still show the account's own market (currency, payment, country, city)
            lost = cc.own_market_missing(a.app, a.market, texts)
            if lost:
                self.summary["findings"]["_own-market"] = {"capture": [{"rule": "own-market-missing", "node": ", ".join(lost), "bounds": None,
                    "detail": f"no screen of this {a.market.upper()} leg on a phone set to the other market showed: {', '.join(lost)}"}]}
                say("own market missing:", ", ".join(lost))
        bad = {k for k, v in self.summary["findings"].items()}
        hard = {s for s, v in missing.items() if not v.startswith("optional")}
        say(f"DONE {a.app} {a.device} f{a.font} {a.market} {a.phase}: captured {len(self.summary['captured'])}/{len(want)}, "
            f"findings on {len(bad)}, missing {sorted(missing)}")
        return 1 if (bad or hard) else 0


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("-s", required=True)
    p.add_argument("--app", required=True, choices=list(INVENTORY))
    p.add_argument("--device", required=True)
    p.add_argument("--market", required=True, choices=list(CC))
    p.add_argument("--phase", required=True, choices=["before", "after"])
    p.add_argument("--fonts", default="1.0,1.3,2.0")
    p.add_argument("--lang", default="en")
    p.add_argument("--screens")
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--presign-only", dest="presign_only", action="store_true", help="capture the signed-out screens only, then stop (no login)")
    p.add_argument("--resume", action="store_true", help="skip a font pass whose summary file exists")
    a = p.parse_args()
    rc = 0
    for font in a.fonts.split(","):
        a.font = font
        done = Path(a.root) / a.app / a.device / f"f{font}" / a.phase / f"summary_{a.market}_{a.lang}.json"
        skipfile = Path(__import__("os").environ.get("TEMP", ".")) / "r59e_skip.json"  # a run-time budget: {"phase","market","fonts"} to skip
        if skipfile.exists():
            sk = json.loads(skipfile.read_text(encoding="utf-8"))
            if sk.get("phase") == a.phase and sk.get("market") == a.market and font in sk.get("fonts", []):
                say("skip (time budget)", a.app, a.device, font, a.market)
                done.parent.mkdir(parents=True, exist_ok=True)
                done.write_text(json.dumps({"captured": {}, "missing": {}, "skipped": sk.get("why", "time budget")}), encoding="utf-8")
                continue
        if a.resume and done.exists():
            say("skip (done)", a.app, a.device, font, a.market)
            continue
        r = Run(a)
        r.font_pass()
        rc |= r.finish()
    sys.exit(rc)


if __name__ == "__main__":
    main()
