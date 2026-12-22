"""R58 part C (delivery partner app): place one real paid TEST-mode DELIVERY order on AWS QA for a seeded kitchen, so a delivery partner
has an offer to accept. Uses the seeded customer1.<city>@example.com through the website (Playwright) and
tools/payments/web_pay.py for the gateway's test card. Seed phones with the fixed QA code (no passwords).

    python tools/mobile/r58c_order.py boi|hyd [--shots DIR]     prints the order id
    python tools/mobile/r58c_order.py boi|hyd --cancel ORDER_ID  (cleanup helper: cancels as the customer)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools" / "payments")]
import web_pay  # noqa: E402

CITY = {
    "boi": dict(web="https://qa.bhojango.com", api="https://api.qa.bhojango.com/api/v1", path="/us/boise",
                owner="+12085550900", cust="+12085550101", cc="US", geo=(43.6180, -116.2050), street="800 W Main St", zip="83702", area="Downtown"),
    "hyd": dict(web="https://qa.in.bhojango.com", api="https://api.qa.in.bhojango.com/api/v1", path="/in/hyderabad",
                owner="+919000000900", cust="+919000000101", cc="IN", geo=(17.4350, 78.4100), street="Road No. 36, Jubilee Hills", zip="500033", area="Jubilee Hills"),
}


def api(c, method, path, token=None, body=None):
    req = urllib.request.Request(c["api"] + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("city", choices=CITY)
    ap.add_argument("--shots", default="")
    a = ap.parse_args()
    c = CITY[a.city]
    api(c, "POST", "/auth/send-otp", None, {"phone": c["owner"], "country": c["cc"]})
    otok = api(c, "POST", "/auth/phone", None, {"phone": c["owner"], "otp": "123456", "country": c["cc"]})["access_token"]
    mine = api(c, "GET", "/restaurants/mine", otok)
    items = mine["items"] if isinstance(mine, dict) and "items" in mine else mine
    import os
    want = os.environ.get("KITCHEN", "")
    k = next((x for x in items if x["name"] == want), items[0])
    slug = api(c, "GET", f"/restaurants/{k['id']}", otok)["slug"]
    print("kitchen:", k["name"], file=sys.stderr)
    from playwright.sync_api import sync_playwright
    shots = Path(a.shots) if a.shots else None
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="en-US",
                            geolocation={"latitude": c["geo"][0], "longitude": c["geo"][1]}, permissions=["geolocation"])
        pg = ctx.new_page()
        pg.set_default_timeout(30000)
        pg.goto(f"{c['web']}/signin?way=phone", wait_until="networkidle")
        pg.locator("input[name=phone]").fill(os.environ.get("CUST", c["cust"])[-10:])  # CUST: another seed customer (the app walk signs in as ...301)
        pg.get_by_role("button", name="Send code").click()
        pg.wait_for_timeout(2500)
        pg.locator("input[autocomplete=one-time-code]").click()
        pg.keyboard.type("123456", delay=80)
        pg.get_by_role("button", name="Verify and continue").click()
        pg.wait_for_url(lambda u: "/signin" not in u, timeout=40000)
        pg.goto(f"{c['web']}{c['path']}/{slug}", wait_until="networkidle")
        for i in range(3):  # a few dishes: the kitchen's minimum order
            pg.get_by_role("button", name=re.compile(r"^Add ")).nth(i % 2).click()
            pg.wait_for_timeout(900)
            dlg = pg.get_by_role("dialog")
            if dlg.count():
                dlg.get_by_role("button", name=re.compile(r"^Add")).last.click()
                pg.wait_for_timeout(600)
        pg.goto(f"{c['web']}/checkout", wait_until="networkidle")
        pg.wait_for_timeout(1500)
        pg.wait_for_timeout(1500)
        if pg.get_by_test_id("checkout-no-address").count():  # no saved address: pick one
            pg.get_by_test_id("checkout-no-address").get_by_role("button").click()
            dlg = pg.get_by_role("dialog")
            dlg.locator("input").first.fill(c["area"])
            dlg.get_by_role("option").first.click(timeout=20000)
            pg.wait_for_load_state("networkidle")
            pg.get_by_placeholder(re.compile("Flat, house|Street|street", re.I)).first.fill(c["street"])
            if pg.get_by_test_id("checkout-zip").count():
                pg.get_by_test_id("checkout-zip").fill(c["zip"])
        pay = pg.get_by_role("button", name=re.compile(r"^Pay"))
        for _ in range(60):
            if pay.count() and pay.last.is_enabled():
                break
            pg.wait_for_timeout(500)
        pay.last.click()
        web_pay.pay(pg, shots)
        pg.wait_for_url(re.compile(r"/orders/[0-9a-f-]{36}"), timeout=60000)
        print(re.search(r"/orders/([0-9a-f-]{36})", pg.url).group(1))
        b.close()


if __name__ == "__main__":
    main()
