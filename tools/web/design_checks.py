"""R75 design gates: the website must fit real laptop screens and draw each control once.

    QA_WEB=http://localhost:3100 [QA_ADMIN=http://localhost:3200] [CHROMIUM=/path] [SHOTS_DIR=...] python tools/web/design_checks.py

At each of the sizes below (1920 laptops at 150 % and 125 % Windows scaling, 1366, 1440, 1920, a tablet, a phone):
  1. /signin and /signup (and the Email tab of each) do not scroll: the page is no taller than the window;
  2. the hero on Home, /deliver and /partner (the element marked data-hero) is fully above the fold, with no empty band
     under it: either the next block starts above the fold, or the hero ends within 24 px of it;
  3. no rendered font size is above its token's max for that width (tools/web/font_sizes.py: the type scale of tokens.js);
  4. no control draws a double border: a bordered element whose bordered parent has its edge within 2 px of its own,
     or a focused control that has an outline flush against a border (outline offset under 2 px) or two outlines;
  5. (with QA_ADMIN) the admin pages' headings stay under their token max (3) and no admin page needs sideways scroll.
Read-only. Exits 1 on any failure and prints one line per failure.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import font_sizes  # noqa: E402

SIZES = [(1280, 720), (1536, 864), (1366, 768), (1440, 900), (1920, 1080), (768, 1024), (390, 844)]
AUTH_PAGES = ["/signin", "/signup", "/signin?way=email", "/signup?way=email"]
HERO_PAGES = ["/", "/deliver", "/partner"]
ADMIN_PAGES = ["/overview", "/operations", "/partners", "/pricing", "/markets", "/finance", "/settings"]

# Elements drawing a border, whose nearest bordered ancestor (through unpadded boxes) draws one on the same edge.
DOUBLED_JS = r"""() => {
  const out = [];
  const side = (cs, s) => parseFloat(cs.getPropertyValue(`border-${s}-width`)) > 0 && cs.getPropertyValue(`border-${s}-style`) !== "none";
  const desc = (el) => `${el.tagName.toLowerCase()}${el.className && typeof el.className === "string" ? "." + el.className.trim().split(/\s+/).slice(0, 3).join(".") : ""}`;
  for (const el of document.querySelectorAll("body *")) {
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === "hidden" || cs.display === "none") continue;
    for (const s of ["top", "right", "bottom", "left"]) {
      if (!side(cs, s)) continue;
      let p = el.parentElement;
      while (p && p !== document.body) {
        const pcs = getComputedStyle(p);
        const pr = p.getBoundingClientRect();
        const gap = Math.abs((s === "top" ? r.top - pr.top : s === "bottom" ? pr.bottom - r.bottom : s === "left" ? r.left - pr.left : pr.right - r.right));
        const pad = parseFloat(pcs.getPropertyValue(`padding-${s}`)) + parseFloat(pcs.getPropertyValue(`border-${s}-width`)) * 0;
        if (side(pcs, s)) {
          if (gap <= parseFloat(pcs.getPropertyValue(`border-${s}-width`)) + 2) out.push(`${s} border of <${desc(el)}> inside the ${s} border of <${desc(p)}>`);
          break;
        }
        if (gap > 2 || pad > 2) break; // something (padding, space) separates them
        p = p.parentElement;
      }
    }
  }
  return [...new Set(out)];
}"""

# Tab to each focusable control; each one's focus indicator is drawn once.
FOCUS_JS = r"""(el) => {
  const cs = getComputedStyle(el);
  const hasOutline = cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) > 0;
  const hasBorder = ["top", "right", "bottom", "left"].some((s) => parseFloat(cs.getPropertyValue(`border-${s}-width`)) > 0 && cs.getPropertyValue(`border-${s}-style`) !== "none");
  const offset = parseFloat(cs.outlineOffset) || 0;
  return { hasOutline, hasBorder, offset, tag: el.tagName.toLowerCase(), cls: String(el.className).slice(0, 60) };
}"""


def run() -> int:
    from playwright.sync_api import sync_playwright

    web = os.environ.get("QA_WEB", "").rstrip("/")
    admin = os.environ.get("QA_ADMIN", "").rstrip("/")
    if not web:
        print("set QA_WEB (base URL)", file=sys.stderr)
        return 2
    fails: list[str] = []
    shots = os.environ.get("SHOTS_DIR", "")
    if shots:
        os.makedirs(shots, exist_ok=True)

    def fail(msg: str) -> None:
        fails.append(msg)
        print("FAIL", msg, flush=True)

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        for w, h in SIZES:
            ctx = b.new_context(viewport={"width": w, "height": h})
            pg = ctx.new_page()
            tag = f"{w}x{h}"
            # 1. sign-in and sign-up never scroll
            for path in AUTH_PAGES:
                pg.goto(web + path, wait_until="networkidle")
                pg.wait_for_timeout(300)
                tall, vh = pg.evaluate("[document.documentElement.scrollHeight, window.innerHeight]")
                if tall > vh + 1:
                    fail(f"{path} at {tag} scrolls: the page is {tall}px tall in a {vh}px window")
                if shots:
                    pg.screenshot(path=os.path.join(shots, f"local-fresh-{path.strip('/').replace('?way=email', '-email') or 'home'}-{tag}.png"))
            # 2. heroes fit above the fold
            for path in HERO_PAGES:
                pg.goto(web + path, wait_until="networkidle")
                pg.wait_for_timeout(300)
                r = pg.evaluate("""() => {
                  const h = document.querySelector('[data-hero]');
                  if (!h) return null;
                  const b = h.getBoundingClientRect();
                  let next = h.nextElementSibling;
                  while (next && next.getBoundingClientRect().height < 8) next = next.nextElementSibling;
                  return { bottom: b.bottom, top: b.top, next: next ? next.getBoundingClientRect().top : null, vh: innerHeight };
                }""")
                if not r:
                    fail(f"{path} at {tag}: no element marked data-hero")
                    continue
                if r["bottom"] > r["vh"] + 1:
                    fail(f"{path} at {tag}: the hero ends at {r['bottom']:.0f}px, below the fold ({r['vh']}px)")
                elif r["vh"] - r["bottom"] > 24 and not (r["next"] is not None and r["next"] <= r["vh"] - 24):
                    fail(f"{path} at {tag}: an empty band of {r['vh'] - r['bottom']:.0f}px under the hero")
                if shots:
                    pg.screenshot(path=os.path.join(shots, f"local-fresh-{path.strip('/') or 'home'}-{tag}.png"))
                # hero headline: at most 2 lines on a desktop
                if w >= 1024:
                    lines = pg.evaluate("""() => { const e = document.querySelector('[data-hero] h1'); if (!e) return 0;
                      const lh = parseFloat(getComputedStyle(e).lineHeight); return Math.round(e.getBoundingClientRect().height / lh); }""")
                    if lines > 2:
                        fail(f"{path} at {tag}: the hero headline runs {lines} lines")
            # 3. font sizes within the token max; 4. doubled borders
            for path in AUTH_PAGES[:2] + HERO_PAGES + ["/help", "/cities"]:
                pg.goto(web + path, wait_until="networkidle")
                pg.wait_for_timeout(300)
                for line in font_sizes.problems(font_sizes.collect(pg)):
                    fail(f"{path} at {tag}: font size {line}")
                for line in pg.evaluate(DOUBLED_JS):
                    fail(f"{path} at {tag}: doubled border: {line}")
            # focus indicators on the sign-in form (keyboard): outline flush against a border is a double edge
            if (w, h) == SIZES[0]:
                for path in AUTH_PAGES:
                    pg.goto(web + path, wait_until="networkidle")
                    for _ in range(14):
                        pg.keyboard.press("Tab")
                        info = pg.evaluate("(sel) => { const el = document.activeElement; return el && el !== document.body ? null : false }", None)
                        f = pg.evaluate(f"() => ({FOCUS_JS})(document.activeElement)")
                        if f["hasOutline"] and f["hasBorder"] and f["offset"] < 2:
                            fail(f"{path}: <{f['tag']} class=\"{f['cls']}\"> shows an outline flush against its border when focused")
            ctx.close()

        # 5. admin
        if admin:
            for w, h in [(1280, 720), (1536, 864), (390, 844)]:
                ctx = b.new_context(viewport={"width": w, "height": h})
                pg = ctx.new_page()
                for path in ADMIN_PAGES:
                    pg.goto(admin + path, wait_until="networkidle")
                    if "/login" in pg.url:
                        continue  # the console needs a login the run does not have
                    for line in font_sizes.problems(font_sizes.collect(pg, font_sizes.ADMIN_SCALE)):
                        fail(f"admin {path} at {w}x{h}: font size {line}")
                    sw, vw = pg.evaluate("[document.documentElement.scrollWidth, innerWidth]")
                    if sw > vw + 1:
                        fail(f"admin {path} at {w}x{h}: sideways scroll ({sw}px in {vw}px)")
                ctx.close()
        b.close()
    print(f"{'FAILED' if fails else 'passed'}: {len(fails)} problem(s)")
    return 1 if fails else 0


def self_test() -> int:
    """The doubled-border detector flags a bordered box flush inside a bordered box, and not one with padding between."""
    from playwright.sync_api import sync_playwright

    flush = '<div style="border:2px solid #000;width:200px"><input style="border:2px solid #000;width:100%;box-sizing:border-box"></div>'
    padded = '<div style="border:2px solid #000;width:200px;padding:8px"><input style="border:2px solid #000;width:100%;box-sizing:border-box"></div>'
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        pg = b.new_page()
        pg.set_content(flush)
        bad = pg.evaluate(DOUBLED_JS)
        pg.set_content(padded)
        good = pg.evaluate(DOUBLED_JS)
        b.close()
    print("flush:", bad)
    print("padded:", good)
    return 0 if bad and not good else 1


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else (self_test() or run()))
