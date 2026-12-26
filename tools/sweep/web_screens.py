"""R65 screen legs for the website and the admin console: every page and state, checked as strictly as the apps' screens
(tools/mobile/layout_check.py), on a local test stack (tools/target_guard.py) in the Playwright image.

    SHARD=<name> OUT=/out python /t/web_screens.py        (tools/sweep/web_screens.sh runs it; screen-pipeline.yml, job "web")
    SHARD=<name> PLAN=1 python tools/sweep/web_screens.py  (print the shard's checks, no browser)

The matrix (SHARDS below):
  website   US and India customers, anonymous and signed in, widths 360 390 768 1024 1280 1440 1920 at zoom 100% and 200%,
            in English; every other language of each country (US: es; India: hi te ta kn mr bn) at 390 and 1440.
  admin     the super admin in both countries at every width and zoom; every other role in its own place and in the other
            country (its "no access" state) at 390 and 1440.
  down      core-api stopped: the error state of the main pages (web_screens.sh stops and restarts it).
Zoom 200% (browser zoom): at 768 px and wider the window shows half as many CSS pixels (1440 -> 720); on a phone
(360, 390) it is text at 200% (the phone's text size), as the apps' text-size legs.

Checks on every screen (rule names as in the apps' checker):
  status       the page answers (4xx/5xx fails, except the screens that are the "not found" page)
  errors       no uncaught page error, no hydration error
  overflow     no sideways scroll (the document no wider than the window)
  offscreen    no text past the window's edge (outside a scroller)
  cut-off      no text cut by a box that hides overflow (part of it shown)
  truncated    no text cut with an ellipsis or a line clamp
  spill        no label sticking out of its button
  overlap      no two texts drawn over each other
  covered      nothing under a bar pinned to the screen (headers judged at the top, bottom bars at the end of the page)
  small-target click/tap targets at least 44 x 44 CSS px on a phone (24 x 24 wider), or that much room around them
  words/keys/currency/phone/weekday   tools/sweep/sweep_web.py text_problems (BhojanGo's words, no message keys, ...)
  market       wording by market (tools/mobile/market_terms.json, as the apps), other-market content fails
and at 390 and 1440 px (zoom 100%), the "deep" checks:
  focus-input  each text field, focused with the phone's keyboard up (the window 55% as tall), is wholly visible and
               not covered
  keyboard     Tab reaches every control in order, the focused control is visible, not covered, and shows a focus ring;
               no keyboard trap
  a11y         axe-core (WCAG 2.2 A/AA): serious and critical fail (colour contrast among them)

Writes OUT/web-screens-<shard>.json (one row per screen x user x language x width x zoom) and OUT/shots/<app>/*.jpg.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import os
import re
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "functional"), "/guard", "/mobile", "/a11y",
                os.path.join(HERE, "..", "mobile"), os.path.join(HERE, "..", "a11y"), os.path.join(HERE, "..", "web"), os.path.join(HERE, "..")]

OUT = os.environ.get("OUT", "/out")
SHARD = os.environ.get("SHARD", "web-us-en-a")
ONLY = re.compile(os.environ.get("ONLY", ".*"))
WORKERS = int(os.environ.get("WORKERS", "3"))

WIDTHS = [360, 390, 768, 1024, 1280, 1440, 1920]
LANGS = {"us": ["en", "es"], "in": ["en", "hi", "te", "ta", "kn", "mr", "bn"]}
DEEP_WIDTHS = (390, 1440)

# ── the screens ─────────────────────────────────────────────────────────────────────────────────────────────────────
# (id, route, who, path, action). who: anon (no city chosen), city (anon, city chosen), cust (the market's customer),
# fresh (a new customer: nothing yet). path: a path with {city} {rest} {placed} {delivered}, or "@resolver".
# action: what is done after the page loads (ACTIONS).
WEB = [
    ("home-new", "/", "anon", "/", ""),
    ("home", "/", "city", "/", ""),
    ("home-signed-in", "/", "cust", "/", ""),
    ("cities", "/cities", "city", "/cities", ""),
    ("city", "/[country]/[city]", "city", "{city}", ""),
    ("city-unknown", "/[country]/[city]", "city", "{country}/no-such-city", "notfound"),
    ("restaurant", "/[country]/[city]/[kitchen]", "city", "{rest}", ""),
    ("restaurant-long-names", "/[country]/[city]/[kitchen]", "city", "@volume_rest", ""),
    ("restaurant-closed", "/[country]/[city]/[kitchen]", "city", "@closed_rest", ""),
    ("dish-options", "/[country]/[city]/[kitchen]", "city", "{choices_rest}", "dish"),
    ("cart", "/[country]/[city]/[kitchen]", "cust", "{rest}", "bag"),
    ("checkout", "/checkout", "cust", "/checkout", "bag-filled"),
    ("checkout-empty", "/checkout", "cust", "/checkout", ""),
    ("checkout-return", "/checkout/return", "cust", "/checkout/return?order={placed}", ""),
    ("tracking", "/orders/[id]/track", "cust", "/orders/{placed}/track", ""),
    ("tracking-delivered", "/orders/[id]/track", "cust", "/orders/{delivered}/track", ""),
    ("order", "/orders/[id]", "cust", "/orders/{delivered}", ""),
    ("order-report", "/orders/[id]/report", "cust", "/orders/{delivered}/report", ""),
    ("account-order-report", "/account/orders/[id]/report", "cust", "/account/orders/{delivered}/report", ""),
    ("account-profile", "/account/profile", "cust", "/account/profile", ""),
    ("account-orders", "/account/orders", "cust", "/account/orders", ""),
    ("account-favourites", "/account/favourites", "cust", "/account/favourites", ""),
    ("account-orders-empty", "/account/orders", "fresh", "/account/orders", ""),
    ("account-favourites-empty", "/account/favourites", "fresh", "/account/favourites", ""),
    ("account-signed-out", "/account/profile", "city", "/account/profile", ""),
    ("help", "/help", "city", "/help", ""),
    ("help-topic", "/help/[topic]", "city", "@help_topic", ""),
    ("help-article", "/help/[topic]/[slug]", "city", "@help_article", ""),
    ("help-a", "/help/a/[slug]", "city", "@help_a", ""),
    ("terms", "/terms", "city", "/terms", ""),
    ("terms-history", "/terms/history", "city", "/terms/history", ""),
    ("terms-version", "/terms/history/[version]", "city", "@terms_version", ""),
    ("privacy", "/privacy", "city", "/privacy", ""),
    ("privacy-history", "/privacy/history", "city", "/privacy/history", ""),
    ("privacy-version", "/privacy/history/[version]", "city", "@privacy_version", ""),
    ("credits", "/credits", "city", "/credits", ""),
    ("deliver", "/deliver", "city", "/deliver", ""),
    ("deliver-app", "/deliver/app", "city", "/deliver/app", ""),
    ("partner", "/partner", "city", "/partner", ""),
    ("partner-errors", "/partner", "city", "/partner", "submit-empty"),
    ("signin", "/signin", "city", "/signin", ""),
    ("signin-errors", "/signin", "city", "/signin", "submit-empty"),
    ("signin-email", "/signin", "city", "/signin?way=email", ""),
    ("signin-code", "/signin/code", "city", "/signin/code?phone={phone}&next=%2F", ""),
    ("signin-forgot", "/signin/forgot", "city", "/signin/forgot", ""),
    ("signin-reset-expired", "/signin/reset", "city", "/signin/reset?token=expired-screen-token", ""),
    ("signin-name", "/signin/name", "cust", "/signin/name", ""),
    ("payouts-done", "/payouts/done", "city", "/payouts/done", ""),
    ("not-found", "/", "city", "/no-such-page-r65", "notfound"),
]
ADMIN = [
    ("login", "/login", "anon", "/login", ""),
    ("login-errors", "/login", "anon", "/login", "submit-empty"),
    ("root", "/", "role", "/?scope={scope}", ""),
    ("overview", "/overview", "role", "/overview?scope={scope}", ""),
    ("operations", "/operations", "role", "/operations?scope={scope}", ""),
    ("incidents", "/incidents", "role", "/incidents?scope={scope}", ""),
    ("partners", "/partners", "role", "/partners?scope={scope}", ""),
    ("pricing", "/pricing", "role", "/pricing?scope={scope}", ""),
    ("pricing-fees", "/pricing/fees", "role", "/pricing/fees?scope={scope}", ""),
    ("pricing-simulator", "/pricing/simulator", "role", "/pricing/simulator?scope={scope}", ""),
    ("markets", "/markets", "role", "/markets?scope={scope}", ""),
    ("markets-country", "/markets/[country]", "role", "/markets/{country_code}?scope={scope}", ""),
    ("markets-city", "/markets/[country]/[city]", "role", "@admin_city", ""),
    ("finance", "/finance", "role", "/finance?scope={scope}", ""),
    ("finance-all-countries", "/finance/all-countries", "role", "/finance/all-countries", ""),
    ("finance-statement", "/finance/statements/[id]", "role", "@admin_statement", ""),
    ("settings", "/settings", "role", "/settings?scope={scope}", ""),
    ("content-help", "/content/help", "role", "/content/help?scope={scope}", ""),
    ("content-help-new", "/content/help/new", "role", "/content/help/new?scope={scope}", ""),
    ("content-help-article", "/content/help/[id]", "role", "@admin_help", ""),
    ("content-legal", "/content/legal", "role", "/content/legal?scope={scope}", ""),
]
# the API-down state (core-api stopped): the pages a visitor most likely has open
DOWN_WEB = {"home", "city", "restaurant", "checkout", "tracking", "account-orders", "help", "signin"}
DOWN_ADMIN = {"overview", "operations", "partners", "finance", "markets"}

# admin roles (tools/seed/data.py ADMINS): their own scope, and the other country (its no-access state)
ROLES = {"super": ("admin@example.com", ["US", "IN"]), "cm_us": ("cm.us@example.com", ["US", "IN"]),
         "cm_in": ("cm.in@example.com", ["IN", "US"]), "finance_us": ("finance.us@example.com", ["US", "IN"]),
         "finance_in": ("finance.in@example.com", ["IN", "US"]), "viewer_us": ("viewer.us@example.com", ["US", "IN"]),
         "viewer_in": ("viewer@example.com", ["IN", "US"]), "ops_boi": ("ops.boi@example.com", ["US-ID-BOI", "IN"]),
         "ops_hyd": ("ops.hyd@example.com", ["IN-TG-HYD", "US"]), "support_boi": ("support.boi@example.com", ["US-ID-BOI", "IN"]),
         "support_hyd": ("support.hyd@example.com", ["IN-TG-HYD", "US"])}

CITY = {"us": ("/us/boise", "US-ID-BOI", "/us"), "in": ("/in/hyderabad", "IN-TG-HYD", "/in")}
REST = {"us": "/us/boise/boise-bowl-co-hyde-park", "in": "/in/hyderabad/spice-route-kitchen-madhapur"}
# a kitchen with dishes that have choices (sizes, add-ons): the US seed kitchen has none, a demo one does (tools/seed/demo_data.py)
CHOICES_REST = {"us": "/us/boise/ridgeline-pizza-kitchen-west-boise", "in": REST["in"]}
PHONE = {"us": "%2B12085550105", "in": "%2B919000000101"}


def shards() -> dict[str, list[dict]]:
    """Every shard's checks: {app, screen, route, who, market, lang, scope, width, zoom, deep}."""
    out: dict[str, list[dict]] = {}

    def web(market: str, langs: list[str], widths: list[int], zooms: tuple[int, ...]) -> list[dict]:
        return [{"app": "web", "screen": s, "route": r, "who": who, "market": market, "lang": lang, "scope": "",
                 "width": w, "zoom": z, "deep": w in DEEP_WIDTHS and z == 1}
                for (s, r, who, _p, _a) in WEB for lang in langs for w in widths for z in zooms]

    for m in ("us", "in"):
        out[f"web-{m}-en-a"] = web(m, ["en"], [360, 390, 768], (1, 2))
        out[f"web-{m}-en-b"] = web(m, ["en"], [1024, 1280, 1440, 1920], (1, 2))
    out["web-us-lang"] = web("us", ["es"], list(DEEP_WIDTHS), (1,))
    out["web-in-lang-1"] = web("in", ["hi", "te", "ta"], list(DEEP_WIDTHS), (1,))
    out["web-in-lang-2"] = web("in", ["kn", "mr", "bn"], list(DEEP_WIDTHS), (1,))

    def admin(roles: list[str], widths: list[int], zooms: tuple[int, ...], own_only: bool = False) -> list[dict]:
        rows = []
        for role in roles:
            scopes = ROLES[role][1][:1] if own_only else ROLES[role][1]
            for scope in scopes:
                for (s, r, who, _p, _a) in ADMIN:
                    if who == "anon" and (role != roles[0] or scope != scopes[0]):
                        continue  # the sign-in page once per shard
                    if s == "finance-all-countries" and scope != scopes[0]:
                        continue  # one page for every country
                    market = "in" if scope.startswith("IN") else "us"
                    rows += [{"app": "admin", "screen": s, "route": r, "who": "anon" if who == "anon" else role,
                              "market": market, "lang": "en", "scope": scope, "width": w, "zoom": z,
                              "deep": w in DEEP_WIDTHS and z == 1} for w in widths for z in zooms]
        return rows

    out["admin-super-a"] = admin(["super"], [360, 390, 768], (1, 2))
    out["admin-super-b"] = admin(["super"], [1024, 1280, 1440, 1920], (1, 2))
    others = [r for r in ROLES if r != "super"]
    out["admin-roles-a"] = admin(others[:5], list(DEEP_WIDTHS), (1,))
    out["admin-roles-b"] = admin(others[5:], list(DEEP_WIDTHS), (1,))
    down = [{"app": "web", "screen": s, "route": r, "who": who, "market": m, "lang": "en", "scope": "", "width": w,
             "zoom": 1, "deep": False, "down": True}
            for (s, r, who, _p, _a) in WEB if s in DOWN_WEB for m in ("us", "in") for w in DEEP_WIDTHS]
    down += [{"app": "admin", "screen": s, "route": r, "who": "super", "market": m, "lang": "en", "scope": sc, "width": w,
              "zoom": 1, "deep": False, "down": True}
             for (s, r, _who, _p, _a) in ADMIN if s in DOWN_ADMIN for m, sc in (("us", "US"), ("in", "IN")) for w in DEEP_WIDTHS]
    out["down"] = down
    return out


def viewport(width: int, zoom: int) -> tuple[dict, bool]:
    """(the window in CSS px, text at 200%)."""
    h = {360: 780, 390: 844, 768: 1024, 1920: 1080}.get(width, 900)
    if zoom == 2 and width >= 768:
        return {"width": width // 2, "height": h // 2}, False
    return {"width": width, "height": h}, zoom == 2


# ── checks in the page ──────────────────────────────────────────────────────────────────────────────────────────────
CHECK_JS = r"""(o) => {
  const W = document.documentElement.clientWidth, H = innerHeight, phone = o.phone;
  const out = [], count = {};
  const label = el => { if (!el || !el.tagName) return ''; const t = ((el.getAttribute && el.getAttribute('aria-label')) || el.innerText || el.value || el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 60);
    return el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (t ? ' "' + t + '"' : ''); };
  const add = (rule, el, detail) => { count[rule] = (count[rule] || 0) + 1; if (count[rule] <= 4) out.push({rule, el: label(el), detail: detail || ''}); };
  const cs = el => getComputedStyle(el);
  const vis = el => el.checkVisibility({opacityProperty: true, visibilityProperty: true}) && (r => r.width > 0.5 && r.height > 0.5)(el.getBoundingClientRect());
  const clippedAway = el => { const r = el.getBoundingClientRect();
    for (let a = el.parentElement; a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
      const s = getComputedStyle(a);
      if (s.clip === 'rect(0px, 0px, 0px, 0px)' || /inset\(50%\)/.test(s.clipPath)) return true;
      if (!/(hidden|clip|auto|scroll)/.test(s.overflowX + s.overflowY)) continue;
      const b = a.getBoundingClientRect();
      if (b.width <= 2 || b.height <= 2 || r.right <= b.left || r.left >= b.right || r.bottom <= b.top || r.top >= b.bottom) return true;
    }
    return false; };
  const quiet = el => !!el.closest('[aria-hidden="true"],.sr-only,[hidden],[inert],nextjs-portal') || (r => r.width <= 1 || r.height <= 1)(el.getBoundingClientRect()) || clippedAway(el);
  const clipX = s => s.overflowX === 'hidden' || s.overflowX === 'clip', clipY = s => s.overflowY === 'hidden' || s.overflowY === 'clip';
  const scrolls = s => /(auto|scroll)/.test(s.overflowX) || /(auto|scroll)/.test(s.overflowY);
  const pinned = el => { for (let a = el; a && a !== document.body && a !== document.documentElement; a = a.parentElement) { const p = cs(a).position; if (p === 'fixed' || p === 'sticky') return a; } return null; };
  const dialogOpen = [...document.querySelectorAll('[role=dialog],[role=alertdialog],dialog[open]')].some(vis);

  // the texts on the page (one entry per text node)
  const texts = [];
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (tw.nextNode()) {
    const n = tw.currentNode, el = n.parentElement;
    if (!n.textContent.trim() || !el || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|OPTION)$/.test(el.tagName) || !vis(el) || quiet(el)) continue;
    const rg = document.createRange(); rg.selectNodeContents(n);
    const rects = [...rg.getClientRects()].filter(q => q.width > 0.5 && q.height > 0.5);
    if (rects.length) texts.push({n, el, rects});
  }

  // overflow: the document wider than the window
  const sw = document.documentElement.scrollWidth;
  if (sw > W + 1) {
    const inScroller = e => { for (let a = e.parentElement; a && a !== document.body; a = a.parentElement) if (/(auto|scroll|hidden|clip)/.test(cs(a).overflowX)) return true; return false; };
    const culprit = [...document.querySelectorAll('body *')].find(e => { const r = e.getBoundingClientRect(); if (r.right <= W + 1 || !vis(e) || inScroller(e)) return false;
      const p = e.parentElement; return !p || p === document.body || p.getBoundingClientRect().right <= W + 1; });
    add('overflow', culprit, `page ${sw}px wide in a ${W}px window`);
  }

  // per text: off the window, cut by a clipping box, its label out of its button
  const seen = new Set();
  for (const {el, rects} of texts) {
    let scroller = null; const clips = [];
    for (let a = el; a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
      const s = cs(a);
      if (scrolls(s)) { scroller = a; break; }
      if (clipX(s) || clipY(s)) clips.push([a, clipX(s), clipY(s)]);
    }
    const ellipsis = cs(el).textOverflow === 'ellipsis' || (cs(el).webkitLineClamp && cs(el).webkitLineClamp !== 'none');
    for (const q of rects) {
      if (!scroller && !pinned(el) && (q.right > W + 1.5 || q.left < -1.5) && !seen.has(el)) { seen.add(el); add('offscreen', el, `text at x ${Math.round(q.left)}..${Math.round(q.right)} in a ${W}px window`); }
      for (const [a, cx, cy] of clips) {
        const b = a.getBoundingClientRect();
        const inter = q.left < b.right && q.right > b.left && q.top < b.bottom && q.bottom > b.top;
        const outX = cx && (q.left < b.left - 1.5 || q.right > b.right + 1.5), outY = cy && (q.top < b.top - 1.5 || q.bottom > b.bottom + 1.5);
        if (inter && (outX || outY) && !seen.has(el) && !ellipsis) { seen.add(el); add('cut-off', el, `cut by ${label(a).slice(0, 40)}`); }
      }
    }
  }
  // truncated: an ellipsis or a line clamp that is cutting text now
  for (const el of new Set(texts.map(t => t.el))) {
    const s = cs(el);
    const x = s.textOverflow === 'ellipsis' && el.scrollWidth > el.clientWidth + 1;
    const y = s.webkitLineClamp && s.webkitLineClamp !== 'none' && el.scrollHeight > el.clientHeight + 1;
    if (x || y) add('truncated', el, x ? 'ellipsis' : `line clamp ${s.webkitLineClamp}`);
    // cramped: wrapped lines closer than the text is tall (a line height in px that did not grow with the text)
    const lh = parseFloat(s.lineHeight), fs = parseFloat(s.fontSize);
    if (lh && fs && lh < fs * 0.98 && el.getClientRects().length && el.getBoundingClientRect().height > lh * 1.5)
      add('cramped', el, `lines ${Math.round(lh)}px apart for ${Math.round(fs)}px text`);
  }
  // spill: a control's label past the control's edges
  const controls = [...document.querySelectorAll('button,[role=button],[role=tab],a[class*="rounded"],select')].filter(e => vis(e) && !quiet(e));
  for (const c of controls) {
    const b = c.getBoundingClientRect(); if (cs(c).overflow !== 'visible') continue;
    for (const t of texts) { if (!c.contains(t.el)) continue;
      if (t.rects.some(q => q.right > b.right + 2 || q.left < b.left - 2 || q.bottom > b.bottom + 2 || q.top < b.top - 2)) { add('spill', c, 'label wider or taller than its control'); break; } }
  }
  // overlap: two texts drawn over each other (page coordinates; pinned bars are judged by "covered")
  const boxes = [];
  // the part of a text a scroller or clipping box lets show (a line scrolled under an inner scroller's edge is not drawn there)
  const clipOf = el => { let c = {l: -1e9, t: -1e9, r: 1e9, b: 1e9};
    for (let a = el.parentElement; a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
      const s = cs(a); if (!/(hidden|clip|auto|scroll)/.test(s.overflowX + s.overflowY)) continue;
      const q = a.getBoundingClientRect(); c = {l: Math.max(c.l, q.left), t: Math.max(c.t, q.top), r: Math.min(c.r, q.right), b: Math.min(c.b, q.bottom)}; }
    return c; };
  for (const t of texts) { if (pinned(t.el)) continue; const c = clipOf(t.el);
    for (const q of t.rects) { const l = Math.max(q.left, c.l), tp = Math.max(q.top, c.t), r = Math.min(q.right, c.r), b = Math.min(q.bottom, c.b);
      if (r - l > 1 && b - tp > 1) boxes.push({el: t.el, l: l + scrollX, t: tp + scrollY, r: r + scrollX, b: b + scrollY}); } }
  boxes.sort((a, b) => a.t - b.t);
  let overlaps = 0;
  for (let i = 0; i < boxes.length && overlaps < 4; i++) {
    const a = boxes[i];
    for (let j = i + 1; j < boxes.length && boxes[j].t < a.b; j++) {
      const b = boxes[j]; if (a.el === b.el || a.el.contains(b.el) || b.el.contains(a.el)) continue;
      if (!!pinned(a.el) !== !!pinned(b.el)) continue;  // a bar fixed to the window over the page: the covered rule's
      const w = Math.min(a.r, b.r) - Math.max(a.l, b.l), h = Math.min(a.b, b.b) - Math.max(a.t, b.t);
      if (w <= 0 || h <= 0) continue;
      const small = Math.min((a.r - a.l) * (a.b - a.t), (b.r - b.l) * (b.b - b.t));
      if (w * h > 0.15 * small) { overlaps++; add('overlap', a.el, `over ${label(b.el).slice(0, 50)}`); break; }
    }
  }

  // targets: 44 x 44 on a phone, 24 x 24 wider; a smaller one passes with that much room around it (WCAG 2.5.8)
  const T = phone ? 44 : 24;
  const sel = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=tab],[role=checkbox],[role=radio],[role=switch],[role=menuitem],[role=option],label:has(input[type=checkbox]),label:has(input[type=radio])';
  // an open modal dialog: only its own controls can be used (the page behind it is out of reach)
  const modal = [...document.querySelectorAll('[aria-modal="true"]')].find(vis);
  const targets = [...document.querySelectorAll(sel)].filter(e => !e.disabled && vis(e) && !quiet(e) && !(e.tagName === 'INPUT' && /checkbox|radio/.test(e.type) && e.closest('label'))
    && (!modal || modal.contains(e)));
  // a bar fixed to the window lines up with different content at every scroll position: being covered by it is judged
  // by the covered rule, so it is not a neighbour of the page's own controls here
  const inSentence = e => { if (e.tagName !== 'A' || cs(e).display !== 'inline') return false; const p = e.parentElement; return p && (p.textContent || '').trim().length > (e.textContent || '').trim().length + 12; };
  // a control's hit area: its box and any absolutely placed part of it (a 32 px heart with a 44 px invisible ring)
  const hit = e => { const r = e.getBoundingClientRect(); let l = r.left, t = r.top, ri = r.right, bo = r.bottom;
    for (const d of e.querySelectorAll('*')) { const s = cs(d); if (s.position !== 'absolute' || s.pointerEvents === 'none') continue;
      const q = d.getBoundingClientRect(); if (q.width < 1 || q.height < 1) continue; l = Math.min(l, q.left); t = Math.min(t, q.top); ri = Math.max(ri, q.right); bo = Math.max(bo, q.bottom); }
    return {left: l, top: t, right: ri, bottom: bo, width: ri - l, height: bo - t}; };
  const rectsT = targets.map(e => [e, hit(e)]);
  for (const [e, r] of rectsT) {
    if (r.width >= T - 0.5 && r.height >= T - 0.5) continue;
    if (inSentence(e)) continue;
    const cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2, hw = Math.max(r.width, T) / 2, hh = Math.max(r.height, T) / 2;
    const room = {l: cx - hw, r: cx + hw, t: cy - hh, b: cy + hh};
    const mine = !!pinned(e);
    const crowded = rectsT.find(([f, q]) => f !== e && !f.contains(e) && !e.contains(f) && (mine || !pinned(f)) && q.left < room.r && q.right > room.l && q.top < room.b && q.bottom > room.t);
    if (crowded) add('small-target', e, `${Math.round(r.width)}x${Math.round(r.height)} px, next to ${label(crowded[0]).slice(0, 40)}`);
  }

  // covered: content under a pinned bar. Bars in the upper half judged at the top of the page, the others at its end.
  const scrollerOf = () => { const doc = document.scrollingElement; if (doc.scrollHeight > doc.clientHeight + 4) return doc;
    let best = doc, area = 0;
    for (const e of document.querySelectorAll('main,div,section')) { const s = cs(e); if (!/(auto|scroll)/.test(s.overflowY) || e.scrollHeight <= e.clientHeight + 4) continue;
      const r = e.getBoundingClientRect(), a = r.width * r.height; if (a > area && a > 0.4 * W * H) { best = e; area = a; } }
    return best; };
  const sc = scrollerOf();
  const bars = [...document.querySelectorAll('body *')].filter(e => { const p = cs(e).position; if ((p !== 'fixed' && p !== 'sticky') || !vis(e) || quiet(e)) return false;
    const r = e.getBoundingClientRect(); return r.height < H * 0.6 && r.width > 40 && !e.parentElement.closest('[style*="position: fixed"]'); }).filter((e, i, all) => !all.some(f => f !== e && f.contains(e)));
  const judge = (which) => {
    const live = bars.filter(b => { const r = b.getBoundingClientRect(); return r.bottom > 0 && r.top < H && (which === 'top' ? (r.top + r.bottom) / 2 < H / 2 : (r.top + r.bottom) / 2 >= H / 2); });
    if (!live.length) return;
    const things = [...new Set([...texts.map(t => t.el), ...targets])].filter(e => !live.some(b => b.contains(e)) && !pinned(e));
    let n = 0;
    for (const e of things) {
      const r = e.getBoundingClientRect(); if (r.bottom <= 0 || r.top >= H || r.width < 2 || r.height < 2) continue;
      let hit = 0;
      for (const fx of [0.2, 0.5, 0.8]) for (const fy of [0.25, 0.5, 0.75]) {
        const x = r.left + r.width * fx, y = r.top + r.height * fy; if (x < 0 || x >= W || y < 0 || y >= H) continue;
        const stack = document.elementsFromPoint(x, y);
        const iBar = stack.findIndex(s => live.some(b => b.contains(s))), iEl = stack.findIndex(s => s === e || e.contains(s));
        if (iBar !== -1 && (iEl === -1 || iBar < iEl)) hit++;
      }
      if (hit) { n++; const bar = live.find(b => b.contains(document.elementsFromPoint(r.left + r.width / 2, Math.min(H - 1, Math.max(0, r.top + r.height / 2)))[0])) || live[0];
        add('covered', e, `under ${label(bar).slice(0, 50)} (${which} of the page)`); if (n > 3) break; }
    }
  };
  if (!dialogOpen) {
    const y0 = sc.scrollTop;
    sc.scrollTop = 0; judge('top');
    sc.scrollTop = sc.scrollHeight; judge('end');
    sc.scrollTop = y0;
  }
  return {problems: out, counts: count, text: document.body.innerText, height: Math.max(document.documentElement.scrollHeight, document.body.scrollHeight), lang: document.documentElement.lang};
}"""

# R66: the screen class of a page (Material: compact < 600 px, medium < 840, expanded): the size most of its visible text renders
# at, the widest row of text (share of the window), and whether two columns of text sit side by side (panes, a grid, a table).
CLASS_JS = r"""() => {
  const W = innerWidth, H = innerHeight, out = [];
  const walker = document.createTreeWalker(document.querySelector('main') || document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (!n.textContent.trim()) continue;
    const el = n.parentElement;
    if (!el || seen.has(el)) continue;
    seen.add(el);
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || r.bottom < 0 || r.top > document.scrollingElement.scrollHeight) continue;
    if (el.closest('header, nav, footer, [role=dialog]')) continue;
    out.push({x: r.left, y: r.top + scrollY, w: r.width, h: r.height, fs: parseFloat(cs.fontSize)});
  }
  const counts = {};
  for (const o of out) { const k = Math.round(o.fs * 2) / 2; counts[k] = (counts[k] || 0) + 1; }
  const top = Object.entries(counts).sort((a, b) => b[1] - a[1])[0];
  // a block of text fills its container: the container (the nearest block) decides the row's width
  const wide = out.filter(o => o.w > 0.75 * W).length;
  let side = false;
  const big = out.filter(o => o.w >= 0.2 * W).sort((a, b) => a.x - b.x);
  for (let i = 0; i < big.length && !side; i++) for (let j = i + 1; j < big.length; j++) {
    const a = big[i], c = big[j];
    if (c.x >= a.x + a.w - 2 && Math.min(a.y + a.h, c.y + c.h) > Math.max(a.y, c.y)) { side = true; break; }
  }
  if (!side) {
    const left = out.filter(o => o.x + o.w <= W * 0.55), right = out.filter(o => o.x >= W * 0.45);
    side = left.some(a => right.some(c => Math.min(a.y + a.h, c.y + c.h) > Math.max(a.y, c.y)));
  }
  // each type role's rendered size (its first visible element): compared role by role across widths in the report
  const roles = {};
  for (const r of ['display', 'h1', 'h2', 'h3', 'body-lg', 'body', 'label', 'small']) {
    const el = [...document.querySelectorAll('.text-' + r)].find(e => e.getClientRects().length && !e.closest('[role=dialog]'));
    if (el) roles[r] = parseFloat(getComputedStyle(el).fontSize);
  }
  roles.base = parseFloat(getComputedStyle(document.body).fontSize);
  return {cls: W >= 840 ? 'expanded' : W >= 600 ? 'medium' : 'compact', font: top ? +top[0] : null, roles, wide, side, texts: out.length,
          widest: out.length ? Math.round(Math.max(...out.map(o => o.w)) / W * 100) / 100 : 0};
}"""

FOCUS_JS = r"""(el) => {
  const clippedAway = el => { const r = el.getBoundingClientRect();
    for (let a = el.parentElement; a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
      const s = getComputedStyle(a);
      if (s.clip === 'rect(0px, 0px, 0px, 0px)' || /inset\(50%\)/.test(s.clipPath)) return true;
      if (!/(hidden|clip|auto|scroll)/.test(s.overflowX + s.overflowY)) continue;
      const b = a.getBoundingClientRect();
      if (b.width <= 2 || b.height <= 2 || r.right <= b.left || r.left >= b.right || r.bottom <= b.top || r.top >= b.bottom) return true;
    }
    return false; };
  if (document.activeElement !== el) return '';  // focus did not land (a field that cannot be typed in)
  if (clippedAway(el)) return '';  // inside a collapsed or clipped panel: nobody can tap it (the keyboard walk judges focus there)
  const r = el.getBoundingClientRect(), H = innerHeight, W = document.documentElement.clientWidth;
  // a text area taller than half the window: the caret starts on its first line, so its top lines must show
  const tall = el.tagName === 'TEXTAREA' && r.height > H * 0.5;
  if (tall ? (r.top < -1 || r.top > H - 48) : (r.top < -1 || r.bottom > H + 1) || r.left < -1 || r.right > W + 1) return `outside the window (${Math.round(r.top)}..${Math.round(r.bottom)} of ${H})`;
  for (const [fx, fy] of [[0.5, 0.5], [0.1, 0.5], [0.9, 0.5]]) {
    const x = r.left + r.width * fx, y = tall ? r.top + 24 : r.top + r.height * fy;
    const top = document.elementFromPoint(x, y);
    if (top && top !== el && !el.contains(top) && !(top.contains(el) && top.tagName === 'LABEL')) {
      const box = el.closest('label,div');
      if (!(box && box.contains(top) && !/(fixed|sticky)/.test(getComputedStyle(top).position))) return `covered by ${top.tagName.toLowerCase()} "${(top.innerText || '').trim().slice(0, 40)}"`;
    }
  }
  return '';
}"""

KEY_JS = r"""() => {
  const el = document.activeElement; if (!el || el === document.body || el === document.documentElement) return null;
  // a visually hidden radio or checkbox drawn by its label: where it is, is where its label is
  const box0 = el.getBoundingClientRect();
  const shown = (box0.width <= 2 || box0.height <= 2) && el.labels && el.labels[0] ? el.labels[0] : el;
  const r = shown.getBoundingClientRect(), H = innerHeight, W = document.documentElement.clientWidth;
  const sig = el.tagName + '|' + (el.id || '') + '|' + (el.getAttribute('href') || '') + '|' + (el.getAttribute('aria-label') || el.innerText || el.value || '').trim().slice(0, 40) + '|' + Math.round(r.left) + ',' + Math.round(r.top + scrollY);
  // the focus ring is judged after the walk (RING_JS): blurring here would reset a field (a date goes back to its
  // first part) and fire its blur handlers in the middle of the walk
  window.__kbEls = window.__kbEls || []; if (!window.__kbEls.includes(el)) window.__kbEls.push(el);
  const clippedAway = el => { const r = el.getBoundingClientRect();
    for (let a = el.parentElement; a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
      const s = getComputedStyle(a);
      if (s.clip === 'rect(0px, 0px, 0px, 0px)' || /inset\(50%\)/.test(s.clipPath)) return true;
      if (!/(hidden|clip|auto|scroll)/.test(s.overflowX + s.overflowY)) continue;
      const b = a.getBoundingClientRect();
      if (b.width <= 2 || b.height <= 2 || r.right <= b.left || r.left >= b.right || r.bottom <= b.top || r.top >= b.bottom) return true;
    }
    return false; };
  let where = '';
  if (r.width < 1 || r.height < 1) where = 'not visible';
  else if (clippedAway(shown)) where = 'hidden from view (inside a collapsed or clipped panel)';
  else if (r.bottom < 0 || r.top > H || r.right < 0 || r.left > W) where = 'off the window';
  else { const top = document.elementFromPoint(Math.min(W - 1, Math.max(0, r.left + r.width / 2)), Math.min(H - 1, Math.max(0, r.top + r.height / 2)));
    if (top && top !== el && top !== shown && !shown.contains(top) && !top.contains(el) && /(fixed|sticky)/.test(getComputedStyle(top).position + getComputedStyle(top.parentElement || top).position)) where = 'covered by ' + top.tagName.toLowerCase(); }
  const name = (el.getAttribute('aria-label') || el.innerText || el.value || el.getAttribute('placeholder') || '').trim().replace(/\s+/g, ' ').slice(0, 50);
  return {sig, where, name: el.tagName.toLowerCase() + (name ? ' "' + name + '"' : '')};
}"""

RING_JS = r"""() => {
  const one = e => { const s = getComputedStyle(e); return [s.outlineStyle, s.outlineWidth, s.outlineColor, s.boxShadow, s.borderColor, s.backgroundColor, s.textDecorationLine, s.color].join(';'); };
  const snap = e => [e, e.parentElement, e.parentElement && e.parentElement.parentElement].filter(Boolean).map(one).join('|');
  const out = [];
  for (const el of (window.__kbEls || []).slice(0, 70)) {
    if (!el.isConnected) continue;
    document.activeElement && document.activeElement.blur();
    const off = snap(el); el.focus({preventScroll: true}); const on = snap(el);
    if (document.activeElement === el && on === off) {
      const name = (el.getAttribute('aria-label') || el.innerText || el.value || el.getAttribute('placeholder') || '').trim().replace(/\s+/g, ' ').slice(0, 50);
      out.push(el.tagName.toLowerCase() + (name ? ' "' + name + '"' : ''));
    }
  }
  document.activeElement && document.activeElement.blur(); window.__kbEls = [];
  return out;
}"""

TABBABLE_JS = r"""() => { const modal = [...document.querySelectorAll('[aria-modal="true"]')].find(m => m.getClientRects().length);
  const clippedAway = el => { const r = el.getBoundingClientRect();
    for (let a = el.parentElement; a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
      const s = getComputedStyle(a);
      if (s.clip === 'rect(0px, 0px, 0px, 0px)' || /inset\(50%\)/.test(s.clipPath)) return true;
      if (!/(hidden|clip|auto|scroll)/.test(s.overflowX + s.overflowY)) continue;
      const b = a.getBoundingClientRect();
      if (b.width <= 2 || b.height <= 2 || r.right <= b.left || r.left >= b.right || r.bottom <= b.top || r.top >= b.bottom) return true;
    }
    return false; }; return [...document.querySelectorAll('a[href],button:not([disabled]),input:not([type=hidden]):not([disabled]),select:not([disabled]),textarea:not([disabled]),summary,[tabindex]:not([tabindex="-1"])')]
  .filter(e => !e.matches(':disabled'))  // inside a <fieldset disabled> too (a read-only role's form)
  .filter(e => !modal || modal.contains(e))  // an open modal dialog keeps Tab inside it
  .filter(e => e.checkVisibility({opacityProperty: true, visibilityProperty: true}) && !e.closest('[inert],[aria-hidden="true"]') && e.tabIndex >= 0 && (r => r.width > 1 && r.height > 1)(e.getBoundingClientRect()) && !clippedAway(e))
  .filter((e, i, all) => !(e.type === 'radio' && e.name) || all.findIndex(o => o.type === 'radio' && o.name === e.name && o.form === e.form) === i)
  .length; }"""  # a radio group is one Tab stop (arrow keys move inside it)


# ── one worker: a browser, its contexts per user and language ───────────────────────────────────────────────────────
class Worker:
    def __init__(self, ctx_data: dict) -> None:
        from playwright.sync_api import sync_playwright

        self.d = ctx_data
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(args=["--disable-dev-shm-usage"])
        self.contexts: dict[tuple, object] = {}
        self.axe_js = open(self.d["axe"], encoding="utf-8").read() if self.d.get("axe") else ""
        from sweep_web import text_problems
        from market_wording import check_texts
        self.text_problems, self.check_texts = text_problems, check_texts

    def context(self, app: str, who: str, market: str, lang: str):  # type: ignore[no-untyped-def]
        key = (app, who, market, lang)
        if key in self.contexts:
            return self.contexts[key]
        state = self.d["states"].get(f"{app}|{who}|{market}") if who not in ("anon", "city") else None
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}, storage_state=state, bypass_csp=True,
                                       locale="en-IN" if market == "in" else "en-US")
        if app == "web":
            cookies = [{"name": "bg_lang", "value": lang, "url": self.d["web"]}]
            if who != "anon":
                cookies.append({"name": "bg_city", "value": CITY[market][1], "url": self.d["web"]})
            ctx.add_cookies(cookies)
            ctx.add_init_script("window.__r65 = 1;")
        page = ctx.new_page()
        page.set_default_timeout(15000)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)[:160]))
        page.on("console", lambda m: errors.append("console: " + m.text[:160]) if m.type == "error" and re.search(r"hydrat|did not match|Minified React error", m.text, re.I) else None)
        # a failed server render reaches the browser only as a digest: name the request behind it
        page.on("response", lambda r: errors.append(f"server {r.status}: {r.url[:160]}")
                if r.status >= 500 and r.url.startswith((self.d["web"], self.d["admin"])) else None)
        self.contexts[key] = (ctx, page, errors)
        return self.contexts[key]

    def close(self) -> None:
        for ctx, _p, _e in self.contexts.values():
            try:
                ctx.close()
            except Exception:  # noqa: BLE001
                pass
        self.browser.close()
        self.pw.stop()

    def run(self, task: dict) -> dict:
        row = {k: task[k] for k in ("app", "screen", "route", "who", "market", "lang", "scope", "width", "zoom")}
        row["down"] = bool(task.get("down"))
        path = task["path"]
        if path is None:
            return {**row, "result": "SKIP", "problems": [], "why": task.get("why") or "nothing to open for this user"}
        ctx, page, errors = self.context(task["app"], task["who"], task["market"], task["lang"])
        vp, text200 = viewport(task["width"], task["zoom"])
        phone = vp["width"] < 600
        base = self.d["web"] if task["app"] == "web" else self.d["admin"]
        problems: list[dict] = []
        try:
            page.set_viewport_size(vp)
            if task.get("bag"):
                page.goto(base + "/favicon.ico")
                page.evaluate("(b) => localStorage.setItem('bhojango-bag', JSON.stringify({state: b, version: 0}))", task["bag"])
            elif task["app"] == "web" and task["screen"] in ("checkout-empty", "cart") or task["screen"] == "restaurant":
                page.goto(base + "/favicon.ico")
                page.evaluate("() => localStorage.removeItem('bhojango-bag')")
            errors.clear()
            resp = page.goto(base + path, wait_until="domcontentloaded", timeout=45000)
            try:
                page.wait_for_load_state("networkidle", timeout=4000 if not task.get("down") else 8000)
            except Exception:  # noqa: BLE001 - a page that keeps polling: checked as it is
                pass
            page.evaluate("() => document.fonts ? document.fonts.ready.then(() => true) : true")
            # smooth scrolling and animations off: a focused field is measured where it ends up, not mid-way
            page.add_style_tag(content="html{scroll-behavior:auto !important}*,*::before,*::after{transition-duration:0s !important;"
                                       "animation-duration:0s !important;animation-delay:0s !important}")
            if text200:
                page.add_style_tag(content="html{font-size:200% !important}")
            page.wait_for_timeout(250)
            act = task.get("action", "")
            if act:
                problems += self.act(page, act, phone)
            status = resp.status if resp else 0
            if task.get("down"):
                problems += self.down_state(page)
            elif act == "notfound":
                if status != 404:
                    problems.append({"rule": "status", "el": "", "detail": f"a page that doesn't exist answered {status}, not 404"})
            elif status >= 400:
                problems.append({"rule": "status", "el": "", "detail": f"HTTP {status}"})
            got = page.evaluate(CHECK_JS, {"phone": phone})
            problems += got["problems"]
            if task.get("down"):  # the server is down on purpose: its 5xx and failed server renders are the scenario
                errors[:] = [e for e in errors if not re.match(r"server 5\d\d|console: .*React error #441", e)]
            for e in errors[:2]:
                problems.append({"rule": "errors", "el": "", "detail": e})
            problems += self.words(got["text"], {**task, "final": page.url.replace(base, "")})
            if task["zoom"] == 1 and not task.get("down"):  # R66: the class check (sizes compared across widths in the report)
                cm = page.evaluate(CLASS_JS)
                row["classes"] = cm
                if cm["cls"] == "expanded" and cm["texts"] >= 3 and not cm["side"] and cm["wide"] >= 3:
                    problems.append({"rule": "phone-layout", "el": f"{cm['wide']} rows wider than 75% of {task['width']} px",
                                     "detail": "an expanded window shows one stretched column: two panes, columns or a measure"})
            if task["deep"] and not task.get("down"):
                problems += self.focus_inputs(page, vp, phone)
                problems += self.keyboard(page)
                problems += self.axe(page)
            shot = f"shots/{task['app']}/{task['screen']}-{task['who']}-{task['market']}-{task['lang']}-{task['scope'] or 'x'}-{task['width']}-z{task['zoom']}{'-down' if task.get('down') else ''}.jpg"
            os.makedirs(os.path.dirname(f"{OUT}/{shot}"), exist_ok=True)
            page.evaluate("() => { const s = document.scrollingElement; s.scrollTop = 0; }")
            height = min(int(got["height"] or vp["height"]), 5000)
            page.screenshot(path=f"{OUT}/{shot}", type="jpeg", quality=55, full_page=True,
                            clip={"x": 0, "y": 0, "width": vp["width"], "height": max(height, vp["height"])})
            row.update(shot=shot, url=path, final=page.url.replace(base, ""), css=vp, text200=text200)
        except Exception as e:  # noqa: BLE001 - a screen that can't be opened is a problem with its reason
            problems.append({"rule": "open", "el": "", "detail": f"{type(e).__name__}: {str(e)[:200]}"})
            row.update(url=path)
            self.contexts.pop((task["app"], task["who"], task["market"], task["lang"]), None)
            try:
                ctx.close()
            except Exception:  # noqa: BLE001
                pass
        allowed = [p for p in problems if allowed_by(task, p)]
        problems = [p for p in problems if p not in allowed]
        return {**row, "result": "PROBLEM" if problems else "OK", "problems": problems, "allowed": allowed}

    # actions after the page loads
    def act(self, page, act: str, phone: bool) -> list[dict]:  # type: ignore[no-untyped-def]
        if act == "dish":
            for b in page.locator("main [data-testid=dish-add][data-choices]").all()[:3]:  # a dish with choices (by test id: labels are in the page's language)
                try:
                    b.scroll_into_view_if_needed(timeout=3000)
                    b.evaluate("e => e.click()")  # a sticky bar may sit over it at the window's top edge
                    page.wait_for_timeout(300)
                    if page.locator("[role=dialog]").count():
                        page.wait_for_timeout(300)
                        return []
                    page.evaluate("() => localStorage.removeItem('bhojango-bag')")
                except Exception:  # noqa: BLE001
                    continue
            return [{"rule": "state", "el": "", "detail": "no dish with choices to open"}]
        if act in ("bag", "bag-filled"):
            if act == "bag":
                btn = page.locator("main [data-testid=dish-add]").first
                try:
                    btn.click(timeout=4000)
                    page.wait_for_timeout(300)
                    if page.locator("[role=dialog] [data-testid=dialog-add]").count():
                        add = page.locator("[role=dialog] [data-testid=dialog-add]").first
                        for g in page.locator("[role=dialog] [role=radiogroup], [role=dialog] fieldset").all():
                            if add.is_enabled():
                                break
                            r = g.locator("input[type=radio], [role=radio]").first
                            if r.count():
                                r.click(timeout=2000)
                        add.click(timeout=4000)
                except Exception as e:  # noqa: BLE001
                    return [{"rule": "state", "el": "", "detail": f"could not add a dish: {str(e)[:120]}"}]
                page.wait_for_timeout(400)
                bar = page.locator("[data-testid=cart-bar]")
                if bar.count() and bar.first.is_visible():
                    bar.first.click()
                    page.wait_for_timeout(400)
            return []
        if act == "submit-empty":
            btn = page.locator("main form button[type=submit]:visible, main form button:not([type]):visible").first
            if not btn.count():
                btn = page.locator("main button:visible").filter(has_text=re.compile(r"continue|send|submit|sign|next|apply|save|start", re.I)).first
            try:
                field = page.locator("main input:visible:not([type=hidden]):not([type=checkbox]):not([type=radio])").first
                for typed in ("1", "1234567890"):  # a button that stays off until the field looks complete: a wrong but whole entry
                    if not btn.is_disabled():
                        break
                    field.fill(typed)
                    page.wait_for_timeout(200)
                btn.click(timeout=4000)
                page.wait_for_timeout(500)
            except Exception as e:  # noqa: BLE001
                return [{"rule": "state", "el": "", "detail": f"no submit button to press: {str(e)[:100]}"}]
            return []
        return []

    def down_state(self, page) -> list[dict]:  # type: ignore[no-untyped-def]
        said = re.compile(r"couldn.t|could not|try again|unavailable|can.t (load|reach)|something went wrong|not available|offline|"
                          r"no connection|isn.t loading|didn.t load|reach", re.I)
        for _ in range(20):
            body = page.locator("body").inner_text()
            if said.search(body):
                return []
            page.wait_for_timeout(1000)
        body = page.locator("body").inner_text()
        if re.search(r"Application error|Unhandled Runtime Error|Internal Server Error", body):
            return [{"rule": "down", "el": "", "detail": f"a crash page: {body[:100]!r}"}]
        if page.locator("h1").count() and len(body) > 300:
            return []  # the server's last good copy (Next.js cache), as the functional down checks accept
        return [{"rule": "down", "el": "", "detail": f"no message that it couldn't load: {body[:100]!r}"}]

    def words(self, text: str, task: dict) -> list[dict]:
        found = []
        final = task.get("final") or ""
        country_page = task["app"] == "web" or (bool(task["scope"]) and ("scope=" in final or re.match(r"^/markets/[A-Z]{2}", final) is not None)
                                                 and task["screen"] not in ("finance-all-countries", "markets", "login", "login-errors"))
        names = self.d["names"]
        for p in self.text_problems(text, task["market"], country_page, names):
            rule, _, detail = p.partition(": ")
            found.append({"rule": rule, "el": "", "detail": detail})
        if country_page:
            clean = text
            for n in names:
                clean = clean.replace(n, "")
            for f in self.check_texts([ln for ln in clean.splitlines() if ln.strip()], task["market"], task["lang"]):
                found.append({"rule": "market", "el": "", "detail": f"{f.get('term')!r} in {str(f.get('text', ''))[:60]!r} (use {f.get('use')})"})
        return found

    def focus_inputs(self, page, vp: dict, phone: bool) -> list[dict]:  # type: ignore[no-untyped-def]
        found = []
        modal = page.locator("[aria-modal=true]:visible")
        scope = modal.last if modal.count() else page  # an open dialog: only its fields can be reached
        fields = scope.locator("input:visible:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=file]):not([type=submit]):not([tabindex=\"-1\"]):not([disabled]):not([readonly]), textarea:visible:not([tabindex=\"-1\"]):not([disabled]):not([readonly])")
        n = min(fields.count(), 6)
        for i in range(n):
            f = fields.nth(i)
            try:
                if phone:
                    page.set_viewport_size({"width": vp["width"], "height": int(vp["height"] * 0.55)})
                f.evaluate("e => e.blur()")  # an autofocused field: focusing it again would not scroll
                f.focus(timeout=2000)
                page.wait_for_timeout(150)
                why = f.evaluate(FOCUS_JS)
                if why:
                    name = f.get_attribute("aria-label") or f.get_attribute("name") or f.get_attribute("placeholder") or f"field {i + 1}"
                    found.append({"rule": "focus-input", "el": f"input {name!r}", "detail": why + (" (keyboard up)" if phone else "")})
                f.evaluate("e => e.blur()")
            except Exception:  # noqa: BLE001 - a field that went away (a step that changed)
                pass
            finally:
                if phone:
                    page.set_viewport_size(vp)
        page.evaluate("() => { const s = document.scrollingElement; s.scrollTop = 0; }")
        return found

    def keyboard(self, page) -> list[dict]:  # type: ignore[no-untyped-def]
        found: list[dict] = []
        try:
            total = page.evaluate(TABBABLE_JS)
            page.evaluate("""() => { document.activeElement && document.activeElement.blur(); window.scrollTo(0, 0);
              const b = document.body; b.setAttribute('tabindex', '-1'); b.focus({preventScroll: true}); b.removeAttribute('tabindex'); }""")
            seq: list[str] = []
            seen: set[str] = set()
            where = 0
            presses = 0
            stop, last = "out of key presses", ""
            while presses < min(total, 70) + 2 + 60:  # 60 more for the parts of date and time fields
                presses += 1
                if len(seen) > min(total, 70) + 2:
                    break
                page.keyboard.press("Tab")
                k = page.evaluate(KEY_JS)
                if k is None:
                    if seq:
                        stop = "focus left the page's controls"
                        break  # past the last control (back to the page)
                    continue
                if seq and k["sig"] == seq[-1]:
                    continue  # the parts of one field (a date's day, month and year)
                if k["sig"] in seen:
                    stop = f"came back to {k['name']}"
                    break  # round again
                seen.add(k["sig"])
                last = k["name"]
                seq.append(k["sig"])
                if k["where"] and where < 3:
                    where += 1
                    found.append({"rule": "keyboard", "el": k["name"], "detail": f"focused but {k['where']}"})
            for name in page.evaluate(RING_JS)[:3]:
                found.append({"rule": "keyboard", "el": name, "detail": "no visible focus ring"})
            if total and not seq:
                found.append({"rule": "keyboard", "el": "", "detail": f"Tab reaches none of the {total} controls"})
            elif total <= 70 and len(seq) < total * 0.8 - 1:
                found.append({"rule": "keyboard", "el": "", "detail": f"Tab reaches {len(seq)} of {total} controls (a trap or controls out of reach): after {last}, {stop}"})
        except Exception as e:  # noqa: BLE001
            found.append({"rule": "keyboard", "el": "", "detail": f"could not walk with Tab: {str(e)[:100]}"})
        finally:
            page.evaluate("() => { document.activeElement && document.activeElement.blur(); window.scrollTo(0, 0); }")
        return found

    def axe(self, page) -> list[dict]:  # type: ignore[no-untyped-def]
        if not self.axe_js:
            return []
        try:
            if not page.evaluate("() => typeof window.axe !== 'undefined'"):
                page.add_script_tag(content=self.axe_js)
            vs = page.evaluate("""async () => {
                const r = await window.axe.run({exclude: [['nextjs-portal']]}, {runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']}, resultTypes: ['violations']});
                return r.violations.filter(v => v.impact === 'serious' || v.impact === 'critical').map(v => ({id: v.id, impact: v.impact, n: v.nodes.length,
                  where: v.nodes.slice(0, 2).map(n => n.target.join(' ')).join(' | '), what: (v.nodes[0] && v.nodes[0].failureSummary || '').slice(0, 160)}));
            }""")
        except Exception as e:  # noqa: BLE001
            return [{"rule": "a11y", "el": "", "detail": f"axe could not run: {str(e)[:100]}"}]
        return [{"rule": "a11y", "el": v["where"][:80], "detail": f"{v['impact']} {v['id']} x{v['n']}: {v['what']}"} for v in vs]


# Designed exceptions, each with its reason (the apps' allow_ellipsis): (screen regex, rule, detail/element regex, why).
ALLOW: list[tuple[str, str, str, str]] = [
    # (screen regex, rule, element/detail regex, why)
    ("^(cities|home|home-new|home-signed-in)$", "market", r"Boise / Idaho",
     "the local stack serves every host as its first country (packages/ui/sites.js), so /cities and a new "
     "visitor's home list the US cities there; one country per host is checked on the real hosts (web_hosts_qa.py)"),
    ("^markets-country$", "market", r"licen[cs]e",
     "the delivery-partner settings offer both spellings for the admin to choose the one the country's app uses"),
    ("^content-help-(article|new)$", "market", r"postal code",
     "the editor shows an article's shared text, written for every country (each country's own version is what the "
     "website shows, and the website legs check it)"),
    ("^signin-errors$", "phone", r"1234 567 890",
     "the wrong number the check types to show the error, shown back as typed (no real number is grouped this way)"),
]


def allowed_by(task: dict, p: dict) -> bool:
    for scr, rule, pat, _why in ALLOW:
        if p["rule"] == rule and re.search(scr, task["screen"]) and re.search(pat, f"{p.get('el', '')} {p.get('detail', '')}"):
            return True
    return False


_W: Worker | None = None


def _init(ctx_data: dict) -> None:
    global _W
    _W = Worker(ctx_data)


def _run(task: dict) -> dict:
    assert _W is not None
    started = time.time()
    try:
        row = _W.run(task)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc(limit=2)
        row = {**{k: task.get(k) for k in ("app", "screen", "route", "who", "market", "lang", "scope", "width", "zoom")},
               "result": "PROBLEM", "problems": [{"rule": "open", "el": "", "detail": str(e)[:200]}]}
    row["seconds"] = round(time.time() - started, 1)
    return row


# ── the parent: sessions, items to open, then the workers ───────────────────────────────────────────────────────────
def payout_runs() -> None:
    """Last week's payout run in each country, so a statement page exists (local and CI stacks only)."""
    import framework as fw
    try:
        tok = fw.token("super")
        for cc in ("US", "IN"):
            weeks = fw.api("GET", f"/finance/payout-weeks?country={cc}", tok).get("weeks", [])
            if weeks:
                fw.api("POST", "/finance/payout-runs", tok, {"country": cc, "period_start": weeks[0]["start"],
                                                             "period_end": weeks[0]["end"]})
    except Exception as e:  # noqa: BLE001 - the statement page is then skipped, and says why
        print("payout run:", str(e)[:160], flush=True)


def prepare(tasks: list[dict]) -> dict:
    """Sign-ins (once), the items the pages with an id open, and each task's path."""
    import framework as fw
    from playwright.sync_api import sync_playwright

    import web_session

    data: dict = {"web": fw.WEB, "admin": fw.ADMIN, "states": {}, "names": []}
    for p in ("/a11y/vendor/axe.min.js", os.path.join(HERE, "..", "a11y", "vendor", "axe.min.js")):
        if os.path.isfile(p):
            data["axe"] = p
            break
    need = {(t["app"], t["who"], t["market"]) for t in tasks}
    if any(t["app"] == "admin" for t in tasks):
        need.add(("admin", "super", "us"))  # the items behind the admin pages with an id are found as the super admin
    items = {m: {} for m in ("us", "in")}
    try:
        data["names"] = [r["name"] for r in fw.api("GET", "/restaurants?limit=100").get("items", [])]
    except Exception as e:  # noqa: BLE001
        print("names:", e, flush=True)
    if any(a == "web" and w == "cust" for a, w, _m in need):
        import web as fweb  # the functional suite's orders: one placed, one delivered, and a cart, per market
        fweb.setup()
        for m in ("us", "in"):
            items[m].update(fweb.S.get("orders", {}).get(m, {}))
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for app, who, m in sorted(need):
            if who in ("anon", "city"):
                continue
            key = f"{app}|{who}|{m}"
            try:
                if app == "web" and who == "cust":
                    body = fw.api("POST", "/auth/login", None, {"email": fw.MARKET[m]["email"], "password": fw.PASSWORD})
                    me = fw.api("GET", "/users/me", body["access_token"])
                    ctx = browser.new_context()
                    ctx.add_cookies(web_session.cookies(fw.CORE, body["access_token"], body["refresh_token"]))
                    ctx.add_init_script(web_session.script(me))
                    pg = ctx.new_page()
                    pg.goto(fw.WEB + "/favicon.ico")
                    pg.evaluate(web_session.script(me))
                    data["states"][key] = ctx.storage_state()
                    ctx.close()
                elif app == "web" and who == "fresh":
                    data["states"][key] = fw.sessions.get(browser, "web", "fresh", fw.MARKET[m])
                elif app == "admin":
                    data["states"][key] = fw.sessions.get(browser, "admin", ROLES[who][0], fw.MARKET[m])
            except Exception as e:  # noqa: BLE001 - that user's screens then fail to open, with this reason
                print("sign-in", key, str(e)[:200], flush=True)
        if any(t["app"] == "admin" for t in tasks):
            payout_runs()  # after the console sign-ins: one second-step code is never used twice
        # the items behind the pages with an id: from the pages themselves (as a visitor follows them)
        res: dict[tuple[str, str], str | None] = {}
        page = browser.new_page()
        admin_page = None
        if data["states"].get("admin|super|us") or data["states"].get("admin|super|in"):
            actx = browser.new_context(storage_state=data["states"].get("admin|super|us") or data["states"].get("admin|super|in"))
            admin_page = actx.new_page()

        def first(pg, url: str, sel: str) -> str | None:  # type: ignore[no-untyped-def]
            try:
                pg.goto(url, wait_until="networkidle", timeout=45000)
                link = pg.locator(sel).first
                link.wait_for(state="attached", timeout=8000)
                return link.get_attribute("href")
            except Exception:  # noqa: BLE001
                return None

        for m in ("us", "in"):
            cc = "US" if m == "us" else "IN"
            page.context.add_cookies([{"name": "bg_city", "value": CITY[m][1], "url": fw.WEB}])
            topic = first(page, fw.WEB + "/help", "a[href^='/help/']:not([href^='/help/a/'])")
            res[("help_topic", m)] = topic
            res[("help_article", m)] = first(page, fw.WEB + topic, f"a[href^='{topic}/']") if topic else None
            res[("help_a", m)] = first(page, fw.WEB + "/help", "a[href^='/help/a/']")
            if not res[("help_a", m)] and res[("help_article", m)]:  # the same article by its short link
                res[("help_a", m)] = "/help/a/" + res[("help_article", m)].rstrip("/").rsplit("/", 1)[-1]
            if not res[("help_a", m)]:
                hb = fw.api("GET", f"/help?country={cc}")
                slug = next((a.get("slug") for t in hb.get("topics", []) for a in t.get("articles", []) if a.get("slug")), None)
                res[("help_a", m)] = f"/help/a/{slug}" if slug else None
            res[("terms_version", m)] = first(page, fw.WEB + "/terms/history", "a[href^='/terms/history/']") or "/terms/history/1"
            res[("privacy_version", m)] = first(page, fw.WEB + "/privacy/history", "a[href^='/privacy/history/']") or "/privacy/history/1"
            try:
                rest = [r for r in fw.api("GET", "/restaurants?limit=100").get("items", []) if r.get("country") == cc]
            except Exception as e:  # noqa: BLE001
                print("restaurants:", e, flush=True)
                rest = []
            vol = next((r for r in rest if str(r.get("slug", "")).startswith("volume-")), None)
            res[("volume_rest", m)] = f"{CITY[m][0]}/{vol['slug']}" if vol else None
            closed = next((r for r in rest if r.get("is_open") is False or r.get("paused_until")), None)
            # volume.py seeds the last of its kitchens closed (no hours), whatever the list returns
            key = "boi" if m == "us" else "hyd"
            slug = closed["slug"] if closed else f"volume-{key}-{int(os.environ.get('VOLUME_KITCHENS', '24')):02d}"
            res[("closed_rest", m)] = f"{CITY[m][0]}/{slug}"
            if admin_page:
                res[("admin_city", m)] = first(admin_page, f"{fw.ADMIN}/markets/{cc}?scope={cc}", f"a[href^='/markets/{cc}/']")
                res[("admin_statement", m)] = first(admin_page, f"{fw.ADMIN}/finance?scope={cc}", "a[href^='/finance/statements/']")
                res[("admin_help", m)] = first(admin_page, f"{fw.ADMIN}/content/help?scope={cc}", "a[href^='/content/help/']:not([href$='/new'])")
        browser.close()
    data["resolved"] = {f"{k}|{m}": v for (k, m), v in res.items()}
    data["items"] = items
    return data


def path_for(task: dict, data: dict) -> tuple[str | None, str]:
    defs = {s: (p, a) for (s, _r, _w, p, a) in (WEB if task["app"] == "web" else ADMIN)}
    p, act = defs[task["screen"]]
    m = task["market"]
    if p.startswith("@"):
        got = data["resolved"].get(f"{p[1:]}|{m}")
        if got and task["app"] == "admin" and task["scope"] and "scope=" not in got:
            got += ("&" if "?" in got else "?") + f"scope={task['scope']}"
        return got, act
    it = data["items"].get(m, {})
    for k in ("placed", "delivered"):
        if "{" + k + "}" in p:
            if not it.get(k):
                return None, act
            p = p.replace("{" + k + "}", it[k])
    sc = task["scope"]
    return (p.replace("{city}", CITY[m][0]).replace("{choices_rest}", CHOICES_REST[m]).replace("{rest}", REST[m]).replace("{country}", CITY[m][2])
            .replace("{phone}", PHONE[m]).replace("{scope}", sc).replace("{country_code}", sc[:2] if sc else "US")), act


def main() -> int:
    all_shards = shards()
    tasks = [t for t in all_shards[SHARD] if ONLY.search(f"{t['app']}:{t['screen']}")]
    if os.environ.get("PLAN"):
        for name, ts in all_shards.items():
            print(f"{name:16} {len(ts):5} checks")
        print("total", sum(len(ts) for ts in all_shards.values()))
        return 0
    import framework as fw
    from target_guard import ensure_safe_api

    for port, target in fw.FORWARD.items():
        fw.forward(port, target)
    started = time.time()
    prep = f"{OUT}/prep-{SHARD}.json"
    if os.environ.get("PHASE") == "run" and os.path.exists(prep):  # the down shard: prepared before core-api stopped
        data = json.load(open(prep, encoding="utf-8"))
    else:
        ensure_safe_api("http://core-api:8001")
        data = prepare(tasks)
        os.makedirs(OUT, exist_ok=True)
        json.dump(data, open(prep, "w", encoding="utf-8"))
        print(f"prepared in {time.time() - started:.0f} s: {len(data['states'])} sessions, "
              f"{sum(v is not None for v in data['resolved'].values())}/{len(data['resolved'])} items", flush=True)
        if os.environ.get("PHASE") == "prep":
            return 0
    for t in tasks:
        t["path"], t["action"] = path_for(t, data)
        if t["action"] == "bag-filled":
            t["bag"] = data["items"].get(t["market"], {}).get("cart")
            if not t["bag"]:
                t["path"], t["why"] = None, "no cart to put in the bag"
    # one worker per user and language keeps its signed-in context; the order keeps each page's widths together
    tasks.sort(key=lambda t: (t["app"], t["who"], t["market"], t["lang"], t["screen"], t["width"], t["zoom"]))
    rows: list[dict] = []
    ctx = mp.get_context("spawn")
    with ctx.Pool(WORKERS, initializer=_init, initargs=(data,)) as pool:
        for row in pool.imap(_run, tasks, chunksize=4):
            rows.append(row)
            why = "; ".join(f"{p['rule']}: {p.get('el', '')} {p['detail']}"[:120] for p in row.get("problems", [])[:2])
            print(row["result"], row["app"], row["screen"], row["who"], row["market"], row["lang"], row.get("scope", ""),
                  row["width"], f"z{row['zoom']}", f"{row.get('seconds')}s", why, flush=True)
    if data["states"].get("web|fresh|us") or data["states"].get("web|fresh|in"):
        try:
            if fw.sessions.fresh_email:
                st, body = fw.api("POST", "/auth/login", None, {"email": fw.sessions.fresh_email, "password": fw.FRESH_PASSWORD}, raw=True)
                if st == 200:
                    fw.forget(token=body["access_token"])
                print("clean-up: the new customer", "deleted" if st == 200 else f"NOT deleted ({st})", flush=True)
        except Exception as e:  # noqa: BLE001
            print("clean-up:", e, flush=True)
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/web-screens-{SHARD}.json", "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1, ensure_ascii=False)
    bad = sum(r["result"] == "PROBLEM" for r in rows)
    print(f"{SHARD}: {len(rows) - bad}/{len(rows)} OK, {bad} with problems, {sum(r['result'] == 'SKIP' for r in rows)} skipped, "
          f"{time.time() - started:.0f} s", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
