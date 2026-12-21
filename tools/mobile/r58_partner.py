"""R58 restaurant-app driver on top of r58_matrix.py (same folder, or the customer worktree's copy while that is unmerged)."""
import sys, time, os
from pathlib import Path
here = Path(__file__).resolve().parent
for d in (here, here.parents[2] / "BhojanGo-r58a" / "tools" / "mobile"):
    if (d / "r58_matrix.py").exists():
        sys.path.insert(0, str(d)); break
import r58_matrix as m  # noqa: E402

OUT = Path(os.environ.get("R58_OUT", r"C:\Users\srini\OneDrive\Documents\BhojanGo\Claude outputs\review\r58\partner"))
PKG = "com.bhojango.partner"

def launch(s, clear=False):
    if clear: m.sh(s, f"pm clear {PKG}"); m.sh(s, f"run-as {PKG} sh -c 'true'")
    m.sh(s, f"am force-stop {PKG}"); m.sh(s, f"am start -n {PKG}/.MainActivity")

def texts(s):
    r = m.dump(s)
    return [(n.get("text") or n.get("content-desc"), n.get("resource-id")) for n in r.iter("node") if (n.get("text") or n.get("content-desc") or n.get("resource-id"))]

def shot(s, screen, device, font, market, lang="en", app="partner"):
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / f"{app}_{screen}_{device}_f{font}_{market}_{lang}.png"
    m.screencap(s, p)
    f = m.audit(s)
    return p, f

if __name__ == "__main__":
    s = sys.argv[1]
    for t in texts(s): print(t)

def tid(s, rid, wait=10, nth=0):
    """Tap the node whose resource-id is exactly rid."""
    end = time.time() + wait
    while True:
        try:
            r = m.dump(s)
            ns = [n for n in r.iter("node") if n.get("resource-id") == rid]
            if len(ns) > nth:
                x, y = m.centre(ns[nth]); m.sh(s, f"input tap {x} {y}"); return True
        except RuntimeError:
            pass
        if time.time() > end: return False
        time.sleep(1)

def ttext(s, text, wait=10):
    end = time.time() + wait
    while True:
        try:
            r = m.dump(s)
            for n in r.iter("node"):
                if (n.get("text") == text or n.get("content-desc") == text):
                    x, y = m.centre(n); m.sh(s, f"input tap {x} {y}"); return True
        except RuntimeError:
            pass
        if time.time() > end: return False
        time.sleep(1)

def has(s, text=None, rid=None):
    r = m.dump(s)
    return any((text and (n.get("text") == text or n.get("content-desc") == text)) or (rid and n.get("resource-id") == rid) for n in r.iter("node"))

def signin(s, phone="9000000900", country="IN"):
    tid(s, "way-phone"); time.sleep(1)
    for _ in range(6):
        if has(s, rid=f"phone-country-{country}"): break
        tid(s, "phone-country-US") or tid(s, "phone-country-IN"); time.sleep(.8)
    tid(s, "phone"); m.type_text(s, phone); time.sleep(1)
    tid(s, "send-code"); time.sleep(3)
    m.type_text(s, "123456"); time.sleep(6)

def set_lang(s, lang):
    tid(s, "rail-orders"); time.sleep(2)
    if not has(s, rid="language-menu"):
        tid(s, "language-pill"); time.sleep(1.5)
    tid(s, f"language-option-{lang}"); time.sleep(2.5)
    if has(s, rid="language-menu"): tid(s, "language-menu-backdrop")

def sweep(s, device, font, market, lang, screens=("orders", "menu", "payouts", "help"), suffix=""):
    import json
    res = {}
    for sc in screens:
        tid(s, f"rail-{sc}"); time.sleep(3.5)
        pth, f = shot(s, sc + suffix, device, font, market, lang)
        res[sc] = f
    return res
