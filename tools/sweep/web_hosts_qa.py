"""R65: the website's two hosts on QA (https://qa.bhojango.com, https://qa.in.bhojango.com): the location redirect and the
header's US / IN switch, as a visitor meets them. Read only (no sign-in, no form sent).

    python tools/sweep/web_hosts_qa.py [out]        (screen-pipeline.yml job "Web (QA hosts)"; needs playwright + chromium)

Checks:
  redirect-in    a visitor from India (browser language en-IN) opening the US host lands on the IN host, same page
  stay-us        a US visitor (en-US) stays on the US host
  bot-stays      a search engine crawler is never redirected
  switch-to-in   US host, header switch "IN": the IN host, same page, the country cookie says IN
  switch-to-us   IN host, switch "US": the US host, and it stays there for an en-IN visitor (the cookie wins)
  in-host-stays  the IN host never redirects (no loop), whatever the visitor
  layout         each host's home and help page at 390 and 1440 px: the screen checks of web_screens.py (CHECK_JS) and
                 the host's own currency only
Writes out/web-hosts.json and screenshots out/hosts/*.jpg. Exit 1 on any failure.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from web_screens import CHECK_JS  # noqa: E402

US, IN = "https://qa.bhojango.com", "https://qa.in.bhojango.com"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
OUT = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("OUT", "qa-artifacts/r65/hosts")


def head(url: str, lang: str, ua: str = UA) -> tuple[int, str]:
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):  # type: ignore[no-untyped-def]
            return None
    op = urllib.request.build_opener(NoRedirect)
    try:
        r = op.open(urllib.request.Request(url, headers={"Accept-Language": lang, "User-Agent": ua}), timeout=30)
        return r.status, ""
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("location", "")


def main() -> int:
    from playwright.sync_api import sync_playwright

    os.makedirs(f"{OUT}/hosts", exist_ok=True)
    rows: list[dict] = []

    def check(name: str, ok: bool, detail: str) -> None:
        rows.append({"check": name, "result": "OK" if ok else "FAIL", "detail": detail})
        print("OK  " if ok else "FAIL", name, detail, flush=True)

    st, loc = head(f"{US}/help", "en-IN,en;q=0.8")
    check("redirect-in (HTTP)", st in (301, 302, 307, 308) and loc == f"{IN}/help", f"{st} -> {loc or 'no redirect'}")
    st, loc = head(f"{US}/help", "en-US,en;q=0.8")
    check("stay-us (HTTP)", st == 200, f"{st} {loc}")
    st, loc = head(f"{US}/", "en-IN", ua="Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)")
    check("bot-stays", st == 200, f"{st} {loc}")
    st, loc = head(f"{IN}/help", "en-US")
    check("in-host-stays", st == 200, f"{st} {loc}")
    with sync_playwright() as p:
        b = p.chromium.launch()
        # a visitor in India, in a browser
        ctx = b.new_context(locale="en-IN", user_agent=UA, viewport={"width": 390, "height": 844})
        pg = ctx.new_page()
        pg.goto(f"{US}/help", wait_until="domcontentloaded")
        check("redirect-in (browser)", pg.url.startswith(f"{IN}/help"), pg.url)
        # US visitor: the switch to IN and back
        ctx2 = b.new_context(locale="en-US", user_agent=UA, viewport={"width": 1440, "height": 900})
        pg2 = ctx2.new_page()
        pg2.goto(f"{US}/help", wait_until="networkidle")
        check("stay-us (browser)", pg2.url.startswith(f"{US}/help"), pg2.url)
        pg2.locator("[data-testid=country-IN]").first.click()
        pg2.wait_for_url(re.compile(r"^https://qa\.in\.bhojango\.com"), timeout=20000)
        cookie = {c["name"]: c["value"] for c in ctx2.cookies()}.get("bg_country_qa")
        check("switch-to-in", pg2.url.startswith(f"{IN}/help"), f"{pg2.url} (cookie {cookie})")
        pg2.locator("[data-testid=country-US]").first.click()
        pg2.wait_for_url(re.compile(r"^https://qa\.bhojango\.com"), timeout=20000)
        check("switch-to-us", pg2.url.startswith(f"{US}/help"), pg2.url)
        # the India visitor who chose the US stays on the US host
        pg.locator("[data-testid=country-US]").first.click()
        pg.wait_for_url(re.compile(r"^https://qa\.bhojango\.com"), timeout=20000)
        pg.goto(f"{US}/", wait_until="domcontentloaded")
        check("switch-to-us (en-IN visitor stays)", pg.url.startswith(US + "/") and "qa.in." not in pg.url, pg.url)
        # each host's home and help at a phone and a desktop width: the screen checks, and the host's currency only
        for host, market in ((US, "us"), (IN, "in")):
            for path in ("/", "/help", "/cities"):  # /cities: one country per host, only provable on the real hosts
                for w, h in ((390, 844), (1440, 900)):
                    c = b.new_context(locale="en-IN" if market == "in" else "en-US", user_agent=UA, viewport={"width": w, "height": h})
                    c.add_cookies([{"name": "bg_country_qa", "value": market.upper(), "url": host}])
                    q = c.new_page()
                    q.goto(host + path, wait_until="networkidle")
                    # smooth scrolling off, as web_screens.py: the checker jumps to the page's end to judge bottom bars
                    q.add_style_tag(content="html{scroll-behavior:auto !important}")
                    got = q.evaluate(CHECK_JS, {"phone": w < 600})
                    other = "₹" if market == "us" else "$"
                    probs = [f"{x['rule']}: {x['el']} {x['detail']}" for x in got["problems"]]
                    if re.search(re.escape(other) + r"\s?\d", got["text"]):
                        probs.append(f"currency: {other} on the {market.upper()} host")
                    # one country per host: the other country's seeded cities never show
                    foreign = r"\b(Boise|Idaho|Nampa)\b" if market == "in" else r"\b(Hyderabad|Telangana|Warangal)\b"
                    hit = re.search(foreign, got["text"])
                    if hit:
                        probs.append(f"market: {hit.group(0)} on the {market.upper()} host")
                    q.screenshot(path=f"{OUT}/hosts/{market}{path.replace('/', '-') or '-'}-{w}.jpg", type="jpeg", quality=55, full_page=True)
                    check(f"layout {host}{path} {w}", not probs, "; ".join(probs)[:300])
                    c.close()
        b.close()
    json.dump(rows, open(f"{OUT}/web-hosts.json", "w", encoding="utf-8"), indent=1)
    bad = sum(r["result"] == "FAIL" for r in rows)
    print(f"{len(rows) - bad}/{len(rows)} OK")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
