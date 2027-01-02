"""R57: the launch rehearsal on AWS QA, one city (Hyderabad or Boise), played as real people (docs/launch/rehearsal-r48.md).

    CITY=hyd|boi TASK=run|payout|cleanup LOGINS=<admin logins tsv> OUT=<dir> python rehearsal.py

TASK=run      restaurant owner (website sign-up and application, then the tablet's calls), city ops / country manager
              (review and approve), delivery partner (the delivery app's calls), customer 1 (website: delivery order
              with a tip), customer 2 (website: pickup order), a problem report with a partial refund; every amount is
              recorded and checked against the API.
TASK=payout   after the week ends: finance prepares the weekly run, a second admin approves, every statement is checked.
TASK=cancel_order  city ops cancels one stuck QA test order (ORDER_ID; refunded in full if paid).
TASK=cleanup  the rehearsal restaurant off, the partner offline, the accounts deleted (money records stay).

The admin logins file (where, who, email, password, totp_secret) is read from LOGINS and never printed. Nothing secret is
written to OUT. Website steps use Playwright; the restaurant tablet and the delivery app are driven through the same
API calls those apps make (the emulator is a later round: stated in the report)."""
from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
import urllib.error
import urllib.request
import uuid
import zlib
import struct
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from totp_signin import next_code  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "payments"))
import web_pay  # noqa: E402

# the phone field: "Mobile number" in India, "Phone number" in the US (packages/i18n/market-variants.json)
PHONE_FIELD = re.compile(r"^(Mobile|Phone) number$")

CITY = os.environ.get("CITY", "hyd")
TASK = os.environ.get("TASK", "run")
OUT = Path(os.environ.get("OUT", "rehearsal-out"))
LOGINS = os.environ.get("LOGINS", "")
PASSWORD = "R57-rehearsal-2026"  # gitleaks:allow (QA-only rehearsal accounts, deleted afterwards)
OTP = "123456"
APPROVER = "admin@example.com"  # the payout run's second admin (see payout())
TAG = os.environ.get("TAG", "")  # the state of an earlier run (payout, cleanup): its state.json is OUT/state.json

CFG = {
    "hyd": dict(web="https://qa.in.bhojango.com", api="https://api.qa.in.bhojango.com/api/v1", rt="https://rt.qa.in.bhojango.com/api/v1",
                code="IN-TG-HYD", cc="IN", cur="₹", name="Hyderabad", path="/in/hyderabad", phone="+91", national="9000007",
                method="upi", pin=(17.4307, 78.4072), home=(17.4350, 78.4100), street="Road No. 36, Jubilee Hills",
                area="Jubilee Hills", zip="500033", cuisines="South Indian, Biryani", vehicle="motorcycle", dob="1995-04-12",
                search_area="Jubilee Hills", ops="ops.hyd@example.com", cm="cm.in@example.com", support="support.hyd@example.com",
                finance="finance.in@example.com", tz="Asia/Kolkata", tag="Hyderabad", state="Telangana"),
    "boi": dict(web="https://qa.bhojango.com", api="https://api.qa.bhojango.com/api/v1", rt="https://rt.qa.bhojango.com/api/v1",
                code="US-ID-BOI", cc="US", cur="$", name="Boise", path="/us/boise", phone="+1", national="2085550",
                method="card", pin=(43.6150, -116.2023), home=(43.6180, -116.2050), street="800 W Main St",
                area="Downtown", zip="83702", cuisines="Indian, Curry", vehicle="car", dob="1994-08-20",
                search_area="Downtown", ops="ops.boi@example.com", cm="cm.us@example.com", support="support.boi@example.com",
                finance="finance.us@example.com", tz="America/Boise", tag="Boise", state="Idaho"),
}[CITY]
API, RT, WEB = CFG["api"], CFG["rt"], CFG["web"]
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "shots").mkdir(exist_ok=True)
STATE_FILE = OUT / "state.json"
S: dict = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() and TASK != "run" else {}
STEPS: list[dict] = []
NUMBERS: list[str] = []


SKIP = set(os.environ.get("R57_SKIP", "").split(","))  # with R57_RESUME=<an earlier state.json>: steps already done


def save() -> None:
    safe = {k: v for k, v in S.items() if not k.endswith("_token") and not k.startswith("_")}  # no tokens in the artifact
    STATE_FILE.write_text(json.dumps({**safe, "steps": STEPS, "numbers": NUMBERS}, indent=1, ensure_ascii=False), encoding="utf-8")


# ── HTTP ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
class Fail(AssertionError):
    pass


def call(base: str, method: str, path: str, token: str | None = None, body=None, *, raw=False, headers=None, form=None):  # type: ignore[no-untyped-def]
    h = {"Accept": "application/json", **({"Authorization": f"Bearer {token}"} if token else {}), **(headers or {})}
    data = None
    if form is not None:
        boundary = uuid.uuid4().hex
        parts = []
        for k, v in form["fields"].items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        fn, ct, content = form["file"]
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{fn}"\r\nContent-Type: {ct}\r\n\r\n'.encode() + content + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        data = b"".join(parts)
        h["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif body is not None or method in ("POST", "PUT", "PATCH"):
        data = json.dumps(body if body is not None else {}).encode()
        h["Content-Type"] = "application/json"
    if method == "POST" and path.rstrip("/") == "/orders":
        h.setdefault("X-Idempotency-Key", str(uuid.uuid4()))
    req = urllib.request.Request(f"{base}{path}", method=method, headers=h, data=data)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw_body, status = r.read(), r.status
        except urllib.error.HTTPError as e:
            raw_body, status = e.read(), e.code
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(3)
            continue
        break
    try:
        out = json.loads(raw_body) if raw_body else {}
    except ValueError:
        out = {"_text": raw_body[:200].decode(errors="replace")}
    if raw:
        return status, out
    if status >= 400:
        raise Fail(f"{method} {path} -> {status}: {str(out)[:300]}")
    return out


def core(method, path, token=None, body=None, **kw):  # type: ignore[no-untyped-def]
    return call(API, method, path, token, body, **kw)


def rt(method, path, token=None, body=None, **kw):  # type: ignore[no-untyped-def]
    return call(RT, method, path, token, body, **kw)


def ok(cond: object, why: object = "") -> None:
    if not cond:
        raise Fail(str(why)[:400])


def png(w: int = 640, h: int = 480, rgb=(200, 120, 40)) -> bytes:  # type: ignore[no-untyped-def]
    row = b"\x00" + bytes(rgb) * w
    raw = zlib.compress(row * h)

    def chunk(t: bytes, d: bytes) -> bytes:
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


PNG_FILE = OUT / "photo.png"
PNG_FILE.write_bytes(png())


def upload(token: str, purpose: str) -> dict:
    return core("POST", "/uploads", token, form={"fields": {"purpose": purpose}, "file": ("photo.png", "image/png", PNG_FILE.read_bytes())})


# ── admin sign-in (two-step; the logins file stays on the runner, mode 600) ──────────────────────────────────────────
_admin_rows: dict[str, tuple[str, str]] = {}


def admin_token(email: str) -> str:
    if not _admin_rows:
        for line in Path(LOGINS).read_text(encoding="utf-8").splitlines()[1:]:
            c = line.split("\t")
            # Column 6 is the row's country (qa-fetch-logins.sh): admin@example.com is in both, each its own password.
            if len(c) >= 4 and (len(c) < 6 or c[5] == CFG["cc"]):
                _admin_rows[c[2]] = (c[3], c[4] if len(c) > 4 else "")
    ok(email in _admin_rows, f"no login for {email} in the QA logins file")
    pw, key = _admin_rows[email]
    st, body = core("POST", "/auth/login", None, {"email": email, "password": pw}, raw=True)
    ok(st == 200, f"admin sign-in {email} -> {st}")
    for _ in range(3):
        if not body.get("mfa_required"):
            return body["access_token"]
        st, body = core("POST", "/auth/mfa/verify", None, {"mfa_token": body["mfa_token"], "code": next_code(email, key)}, raw=True)
        if st == 200:
            return body["access_token"]
    raise Fail(f"admin second step {email} failed")


def login(email: str) -> str:
    return core("POST", "/auth/login", None, {"email": email, "password": PASSWORD})["access_token"]


# ── the step table ───────────────────────────────────────────────────────────────────────────────────────────────────
class Blocked(Exception):
    pass


def step(n: str, name: str, role: str, fn, *, critical: bool = True):  # type: ignore[no-untyped-def]
    """Run one step; record PASS / FAIL, the seconds and the issue (fn returns the note, or (note, 'workaround' text))."""
    t0 = time.time()
    row = {"n": n, "step": name, "role": role, "result": "PASS", "seconds": 0, "issue": "", "shot": ""}
    print(f"--- {n} {name}", flush=True)
    if n in SKIP:  # R57_RESUME: done by an earlier run of the same restaurant
        row.update(result="SKIPPED", issue="done in the earlier run")
        STEPS.append(row)
        return
    try:
        r = fn()
        if isinstance(r, tuple):
            row["issue"], row["result"] = r[0], "PASS (workaround)"
            row["issue"] = r[0]
        elif r:
            row["issue"] = str(r)
    except Exception as e:  # noqa: BLE001
        row["result"] = "FAIL"
        row["issue"] = f"{type(e).__name__}: {str(e)[:500]}"
        traceback.print_exc(limit=3)
        shot(f"{n}-fail")
    row["seconds"] = round(time.time() - t0)
    row["shot"] = LAST_SHOT.get("path", "")
    STEPS.append(row)
    save()
    print(f"    {row['result']} {row['seconds']}s {row['issue'][:200]}", flush=True)
    if row["result"] == "FAIL" and critical:
        raise Blocked(f"{n} {name}: {row['issue']}")


LAST_SHOT: dict = {}
PAGE: dict = {}


def shot(name: str) -> None:
    p = PAGE.get("page")
    if p is None:
        return
    path = OUT / "shots" / f"{CITY}-{name}.png"
    try:
        p.screenshot(path=str(path))
        LAST_SHOT["path"] = path.name
    except Exception:  # noqa: BLE001
        pass


def money(x) -> Decimal:  # type: ignore[no-untyped-def]
    return Decimal(str(x)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def note(line: str) -> None:
    NUMBERS.append(line)
    print("  #", line, flush=True)


# ── the run ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def pw_context(pw, *, phone: bool, geo=None):  # type: ignore[no-untyped-def]
    b = pw.chromium.launch()
    kw: dict = dict(viewport={"width": 390, "height": 844} if phone else {"width": 1440, "height": 900}, locale="en-US")
    if phone:
        kw.update(is_mobile=True, has_touch=True, device_scale_factor=2)
    if geo:
        kw.update(geolocation={"latitude": geo[0], "longitude": geo[1]}, permissions=["geolocation"])
    ctx = b.new_context(**kw)
    return b, ctx


def new_phone(k: int) -> str:
    return f"{CFG['national']}{(S['phone_base'] + k) % 1000:03d}"


def sign_up_website(p, email: str) -> None:  # type: ignore[no-untyped-def]
    p.goto(f"{WEB}/signup?way=email", wait_until="networkidle")
    p.get_by_role("textbox", name="Email").fill(email)
    p.locator("input[name=new-password]").fill(PASSWORD)
    p.get_by_role("button", name="Create account").click()
    p.get_by_role("textbox", name="Digit 1").fill(OTP)
    p.get_by_role("button", name="Continue").click()
    p.wait_for_url(lambda u: "/signin" not in u and "/signup" not in u, timeout=40000)
    p.wait_for_load_state("networkidle")


def bill_of(oid: str, tok: str) -> dict:
    """The bill's lines as the customer's screen shows them (GET /pricing/orders/{id}/bill), in the shape of the fee
    breakdown. The order's own delivery_fee includes the platform fee; the bill's delivery line is the partner's."""
    bill = core("GET", f"/pricing/orders/{oid}/bill", tok)
    by: dict[str, Decimal] = {}
    for ln in bill["lines"]:
        by[ln["code"]] = by.get(ln["code"], Decimal(0)) + money(ln["amount"])
    out = {"food_subtotal": by.pop("food", Decimal(0)), "delivery_fee": by.pop("delivery_fee", Decimal(0)),
           "platform_fee": by.pop("platform_fee", Decimal(0)), "taxes": by.pop("tax", Decimal(0)), "tip": by.pop("tip", Decimal(0))}
    out["discount"] = -sum((v for v in by.values() if v < 0), Decimal(0))
    out["other"] = sum((v for v in by.values() if v > 0), Decimal(0))
    out["total"] = money(bill["total"])
    out["lines"] = [(ln["label"], ln["amount"]) for ln in bill["lines"]]
    ok(sum((money(ln["amount"]) for ln in bill["lines"]), Decimal(0)) == out["total"],
       f"the bill's lines add to {sum((money(ln['amount']) for ln in bill['lines']), Decimal(0))}, its total says {out['total']}")
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in out.items()}


def heartbeat(rid: str, email: str, stop) -> None:  # type: ignore[no-untyped-def]
    """The tablet's heartbeat: a kitchen takes orders only while its tablet is live (shared/kitchen_live.py). Every good
    board poll by the owner (GET /orders/restaurant/{id}, what the tablet does every few seconds) counts. Without a
    tablet, customers would see "Not taking orders right now"; this stands in for the tablet until the emulator run."""
    token_ = None
    while not stop.is_set():
        try:
            token_ = token_ or login(email)
            st, _ = core("GET", f"/orders/restaurant/{rid}", token_, raw=True)
            if st == 401:
                token_ = None
        except Exception:  # noqa: BLE001
            token_ = None
        stop.wait(5)


def sign_in_website(p, email: str) -> None:  # type: ignore[no-untyped-def]
    """An account made by an earlier run (a resumed run): sign in with its password."""
    p.goto(f"{WEB}/signin?way=email", wait_until="networkidle")
    p.get_by_role("textbox", name="Email").fill(email)
    p.locator("input[type=password]").first.fill(PASSWORD)
    p.get_by_role("button", name=re.compile("^Sign in", re.I)).first.click()
    p.wait_for_url(lambda u: "/signin" not in u and "/signup" not in u, timeout=40000)
    p.wait_for_load_state("networkidle")


def run() -> None:
    from playwright.sync_api import sync_playwright

    stamp = int(time.time())
    resume = os.environ.get("R57_RESUME")
    earlier: dict = {}
    if resume:
        earlier = json.loads(Path(resume).read_text(encoding="utf-8"))
        S.update(earlier)
    keep = {k: S[k] for k in ("owner_email", "partner_email", "kitchen", "tag", "phone_base", "partner_phone", "partner_user") if k in S}
    S.update(city=CITY, started=datetime.now(timezone.utc).isoformat(), tag=f"{stamp % 100000}", phone_base=100 + (stamp % 850))
    tag = S["tag"]
    S["owner_email"] = f"r57.owner.{CITY}.{tag}@example.com"
    S["partner_email"] = f"r57.partner.{CITY}.{tag}@example.com"
    S["cust1_email"] = f"r57.cust1.{CITY}.{tag}@example.com"
    S["cust2_email"] = f"r57.cust2.{CITY}.{tag}@example.com"
    S["kitchen"] = f"Rehearsal Kitchen {CFG['tag']} R57-{tag}"
    if resume:  # the owner, partner and kitchen of the earlier run; new customers unless their sign-up already passed
        S.update(keep)
        for step_, key in (("16", "cust1_email"), ("22", "cust2_email")):
            if step_ in SKIP and key in earlier:
                S[key] = earlier[key]
    cc, cur = CFG["cc"], CFG["cur"]
    with sync_playwright() as pw:
        try:
            _run(pw, cc, cur)
        except Blocked as e:
            print("STOPPED:", e)
            S["stopped"] = str(e)
        finally:
            if S.get("_stop"):
                S["_stop"].set()
            S.pop("_stop", None)
            save()


def _run(pw, cc: str, cur: str) -> None:  # type: ignore[no-untyped-def]
    # 1. restaurant owner on the website (desktop)
    br, ctx = pw_context(pw, phone=False, geo=CFG["pin"])
    p = ctx.new_page()
    PAGE["page"] = p
    p.set_default_timeout(30000)

    def owner_signup() -> str:
        p.goto(f"{WEB}/partner", wait_until="networkidle")
        p.get_by_label("Restaurant name").fill(S["kitchen"])
        p.get_by_label("Your name").fill("Rehearsal Owner")
        city = p.get_by_label("City")
        city.select_option(label=next(o for o in city.locator("option").all_inner_texts() if CFG["name"] in o))
        p.get_by_role("textbox", name=PHONE_FIELD).fill(new_phone(0))
        p.get_by_label("Email").fill(S["owner_email"])
        p.get_by_label("Password", exact=True).fill(PASSWORD)
        p.get_by_role("checkbox").check()
        shot("1-owner-form")
        p.get_by_test_id("partner-submit").click()
        p.get_by_role("heading", name="Check your email").wait_for(timeout=30000)
        shot("2-owner-code")
        return ""

    step("1", "Sign up on the website: Add your restaurant, the form, Create account", "restaurant owner", owner_signup)

    def owner_code() -> str:
        p.get_by_label("6-digit code").fill(OTP)
        p.get_by_role("button", name=re.compile("^Create account and continue")).click()
        p.get_by_test_id("partner-application").wait_for(timeout=40000)
        shot("3-owner-application")
        return ""

    step("2", "The emailed code; the application opens", "restaurant owner", owner_code)
    S["owner_token"] = login(S["owner_email"])
    otok = S["owner_token"]
    mine = core("GET", "/restaurants/mine", otok)
    S["rest_id"] = rid = mine[0]["id"]
    import threading
    stop = threading.Event()
    threading.Thread(target=heartbeat, args=(rid, S["owner_email"], stop), daemon=True).start()
    S["_stop"] = stop

    def business() -> str:
        p.get_by_role("button", name=re.compile("Business details")).first.click()
        p.get_by_label("Street address").fill(CFG["street"])
        p.get_by_label("Area or neighbourhood").fill(CFG["area"])
        p.get_by_label("ZIP code" if len(CFG["zip"]) == 5 else "PIN code").fill(CFG["zip"])
        p.get_by_label("Cuisines").fill(CFG["cuisines"])
        p.get_by_role("button", name=re.compile("use my location")).click()
        p.wait_for_timeout(1500)
        shot("4-owner-business")
        p.get_by_test_id("business-save").click()
        p.wait_for_load_state("networkidle")
        p.wait_for_timeout(2000)
        app = core("GET", f"/restaurants/{rid}/application", otok)
        ok(next(s for s in app["steps"] if s["key"] == "business")["done"], "business details not saved")
        return ""

    step("3", "Application: business details (address, cuisines, use my location)", "restaurant owner", business)

    def licence() -> str | tuple:
        india = cc == "IN"
        app = core("GET", f"/restaurants/{rid}/application", otok)
        lic = next(s for s in app["steps"] if s["key"] == "fssai")
        if lic["done"] and not india:
            return "Not asked: this QA market does not require a food permit (Markets: Food permit switch is off)"
        p.get_by_role("button", name=re.compile("FSSAI|Food permit|food licence", re.I)).first.click()
        exp = (date.today() + timedelta(days=400)).isoformat()
        if india:
            p.get_by_label("Licence number").fill("12345678901234")
            p.get_by_label("Valid until").fill(exp)
            p.locator("input[type=file]").first.set_input_files(str(PNG_FILE))
            p.wait_for_timeout(2500)
            shot("5-owner-fssai")
            p.get_by_role("button", name=re.compile("Save and continue")).click()
        else:
            p.get_by_test_id("permit-number").fill("ADA-FP-R57-001")
            p.get_by_test_id("permit-expires").fill(exp)
            p.get_by_test_id("permit-file").set_input_files(str(PNG_FILE))
            p.wait_for_timeout(2500)
            shot("5-owner-permit")
            p.get_by_role("button", name=re.compile("Save and continue")).click()
        p.wait_for_load_state("networkidle")
        p.wait_for_timeout(2000)
        app = core("GET", f"/restaurants/{rid}/application", otok)
        ok(next(s for s in app["steps"] if s["key"] == "fssai")["done"], "licence / permit not saved")
        return ""

    step("4", "Application: FSSAI licence (India) / food permit (US): number, expiry, photo", "restaurant owner", licence)

    def tax_bank() -> str:
        p.get_by_role("button", name=re.compile("GST and bank|Tax and bank")).first.click()
        if cc == "IN":
            p.get_by_label("GSTIN", exact=True).fill("36AABCU9603R1ZM")
            p.get_by_role("button", name=re.compile("Save GSTIN|Update")).first.click()
            p.wait_for_timeout(1500)
            p.get_by_label("PAN", exact=True).fill("AABCU9603R")
            p.get_by_test_id("pan-form").get_by_role("button").click()
            p.wait_for_timeout(1500)
        p.get_by_role("button", name=re.compile("Add bank account|^Continue")).first.click()
        p.wait_for_timeout(3000)
        shot("6-owner-tax-bank")
        p.goto(f"{WEB}/partner", wait_until="networkidle")
        app = core("GET", f"/restaurants/{rid}/application", otok)
        S["bank_status"] = app.get("payout_account")
        ok(app.get("payout_account"), "no payout account was made")
        return f"payout account: {app.get('payout_account')}"

    step("5", "Application: tax and bank (payout set-up)", "restaurant owner", tax_bank, critical=False)
    br.close()

    # 2. the tablet (calls the restaurant tablet makes): menu, hours, photo, pickup
    def menu() -> str:
        cats = {}
        for name in ("Starters", "Mains", "Drinks"):
            cats[name] = core("POST", f"/restaurants/{rid}/categories", otok, {"name": name})
        prices = ({"Paneer Tikka": 260, "Chicken 65": 300, "Samosa Chaat": 120, "Veg Dum Biryani": 320, "Chicken Dum Biryani": 400,
                   "Butter Chicken": 380, "Masala Dosa": 140, "Mango Lassi": 100, "Filter Coffee": 70} if cc == "IN" else
                  {"Paneer Tikka": 12, "Chicken 65": 13, "Samosa Chaat": 8, "Veg Dum Biryani": 14, "Chicken Dum Biryani": 17,
                   "Butter Chicken": 16, "Masala Dosa": 11, "Mango Lassi": 5, "Filter Coffee": 4})
        nonveg = {"Chicken 65", "Chicken Dum Biryani", "Butter Chicken"}
        dishes = {"Starters": ["Paneer Tikka", "Chicken 65", "Samosa Chaat"],
                  "Mains": ["Veg Dum Biryani", "Chicken Dum Biryani", "Butter Chicken", "Masala Dosa"],
                  "Drinks": ["Mango Lassi", "Filter Coffee"]}
        S["dishes"] = {}
        for cat, rows in dishes.items():
            cid = cats[cat].get("id")
            for name in rows:
                price = prices[name]
                body = {"category_id": cid, "name": name, "description": f"{name}, made fresh", "price": price, "category": cat,
                        "prep_time_minutes": 15}
                if cc == "IN":
                    body["is_veg"] = name not in nonveg
                it = core("POST", f"/restaurants/{rid}/menu-items", otok, body)
                S["dishes"][name] = {"id": it["id"], "price": str(price)}
        # an option group (Size) on the biryani; Masala Dosa served only 07:00-11:00 (limited hours)
        up = 60 if cc == "IN" else 3
        g = core("POST", f"/restaurants/{rid}/option-groups", otok, {"name": "Size", "min_picks": 1, "max_picks": 1, "options": [
            {"name": "Half", "price": 0, "is_default": True}, {"name": "Full", "price": up}]})
        core("PUT", f"/restaurants/{rid}/menu-items/{S['dishes']['Chicken Dum Biryani']['id']}/option-groups", otok, {"group_ids": [g["id"]]})
        core("PUT", f"/restaurants/{rid}/menu-items/{S['dishes']['Masala Dosa']['id']}", otok, {"available_from": "07:00", "available_until": "11:00"})
        m = core("GET", f"/restaurants/{rid}/menu/manage", otok)
        n = len(m.get("items", []))
        return f"{len(cats)} categories, {len(S['dishes'])} dishes, an option group (Size), Masala Dosa served 07:00-11:00 ({n} listed)"

    step("6", "Tablet: menu (3 categories, 9 dishes, an option group, a dish with limited hours)", "restaurant owner", menu)

    def hours() -> str:
        core("PUT", f"/restaurants/{rid}/hours", otok, {"weekly": [{"weekday": d, "opens": "00:30", "closes": "23:30"} for d in range(7)]})
        h = core("GET", f"/restaurants/{rid}/hours", otok)
        return f"open every day 00:30-23:30 ({len(h.get('weekly', []))} day rows)"

    step("7", "Tablet: opening hours", "restaurant owner", hours)

    def photo() -> str:
        up = upload(otok, "menu_photo")
        url = up.get("public_path") or up["key"]
        url = url if url.startswith("http") else f"{API.rsplit('/api/v1', 1)[0]}{url}"
        core("PUT", f"/restaurants/{rid}/menu-items/{S['dishes']['Paneer Tikka']['id']}", otok, {"image_url": url})
        return "Paneer Tikka has a photo"

    step("8", "Tablet: a dish photo (upload, save)", "restaurant owner", photo)

    def pickup_on() -> str:
        core("PUT", f"/restaurants/{rid}", otok, {"pickup_enabled": True})
        ok(core("GET", f"/restaurants/{rid}", otok).get("pickup_enabled") is True, "pickup did not stay on")
        return ""

    step("9", "Tablet: Pickup on", "restaurant owner", pickup_on)

    # 3. admin: ops reviews the documents, approves, goes live
    def approve() -> str:
        ops = admin_token(CFG["ops"])
        cm = admin_token(CFG["cm"])
        if core("GET", f"/restaurants/{rid}/application", otok).get("status") == "active":
            return "already live (approved in an earlier run)"
        pend = core("GET", "/restaurants/admin/pending", ops)
        ok(any(r["id"] == rid for r in pend), "the application is not in the admin's pending list")
        # R87: a test run's restaurant is marked as one before it goes live: customers never see it in a list
        marked = core("PUT", f"/restaurants/{rid}", ops, {"is_test": True})
        ok(marked.get("is_test") is True, f"marking it a test restaurant -> {str(marked)[:200]}")
        extra = "marked a test restaurant; "
        if cc == "US":
            fp = core("GET", f"/restaurants/{rid}/food-permit", ops, raw=True)
            if fp[0] == 200 and (fp[1].get("number") or fp[1].get("status")):
                core("POST", f"/restaurants/{rid}/food-permit/review", ops, {"decision": "approve", "note": "R57 rehearsal"})
                extra = "food permit approved; "
        # R86: the admin asks for a fix once; the owner reads the note on the website and sends it again
        st, body = core("POST", f"/restaurants/{rid}/request-changes", ops, {"note": "Please add a clearer photo of the licence"}, raw=True)
        ok(st == 200, f"ask for a fix -> {st} {str(body)[:200]}")
        if st == 200:
            # the owner's browser from steps 1-5 is closed by now: sign in again on the website
            obr, octx = pw_context(pw, phone=False, geo=CFG["pin"])
            op = octx.new_page()
            op.set_default_timeout(30000)
            PAGE["page"] = op
            try:
                sign_in_website(op, S["owner_email"])
                op.goto(f"{WEB}/partner", wait_until="networkidle")
                op.get_by_test_id("review-note").first.wait_for(timeout=20000)
                note = op.get_by_test_id("review-note").first.inner_text()
                op.get_by_test_id("review-note").first.scroll_into_view_if_needed()
                op.wait_for_timeout(400)
                shot("10a-owner-asked-for-a-fix")
                ok("clearer photo" in note, f"the owner doesn't see the admin's note: {note!r}")
                op.get_by_test_id("send-again").first.click()
                op.wait_for_load_state("networkidle")
                op.wait_for_timeout(2000)
                shot("10b-owner-sent-again")
            finally:
                obr.close()
            again = core("GET", f"/restaurants/{rid}/application", otok)
            ok(again.get("status") == "pending_approval", f"after sending again the status is {again.get('status')}")
            extra += f"asked for a fix ({note.strip()}), the owner sent it again; "
        for who, tok in (("city ops", ops), ("country manager", cm)):
            st, body = core("POST", f"/restaurants/{rid}/approve", tok, raw=True)
            if st == 200:
                extra += f"approved by {who} ({body.get('status')})"
                break
            extra += f"{who}: {st} {str(body)[:120]}; "
        for _ in range(30):  # the restaurant record is cached for a moment: the application page's status is read fresh
            app_ = core("GET", f"/restaurants/{rid}/application", otok)
            if app_.get("status") == "active":
                break
            time.sleep(1)
        ok(app_.get("status") == "active", f"status {app_.get('status')}: {extra}")
        return extra

    step("10", "Admin reviews the application and documents; asks for a fix once; the owner sends it again; approves; live", "city ops / country manager", approve)

    # 4. delivery partner (the delivery app's calls)
    pphone = f"{CFG['phone']}{new_phone(1)}"
    pcountry = cc

    def partner_signup() -> str:
        core("POST", "/auth/send-otp", None, {"phone": pphone, "country": pcountry}, raw=True)
        t = core("POST", "/auth/phone", None, {"phone": pphone, "otp": OTP, "country": pcountry})
        a = core("POST", "/riders/apply", t["access_token"], {"full_name": "Rehearsal Partner", "city_code": CFG["code"],
                                                              "date_of_birth": CFG["dob"], "vehicle": CFG["vehicle"], "language": "en"})
        S["partner_token"] = a["access_token"]
        S["partner_phone"] = pphone
        S["partner_user"] = a["user"]["id"]
        return ""

    step("11", "Delivery app: sign up (phone, code, name, city, date of birth, vehicle)", "delivery partner", partner_signup)
    if S.get("partner_phone") and not S.get("partner_token"):
        S["partner_token"] = login_phone(S["partner_phone"])
    ptok = S.get("partner_token")

    def partner_docs() -> str:
        for kind in ("licence", "insurance"):
            k = upload(ptok, "rider_document")["key"]
            core("POST", "/riders/me/documents", ptok, {"kind": kind, "file_key": k})
        ob = core("GET", "/riders/me/onboarding", ptok)
        return "; ".join(f"{s['title']}: {s['status']}" for s in ob["steps"])

    step("12", "Delivery app: licence and insurance photos, Send for review", "delivery partner", partner_docs)

    def partner_payout() -> str:
        # a partner who signed up by phone has no email: payouts need one (R48 B4)
        st, body = core("POST", "/finance/payout-accounts", ptok, {"payee_type": "rider", "contact_email": S["partner_email"]}, raw=True)
        ok(st in (200, 201), f"payout account -> {st} {str(body)[:200]}")
        acct = core("GET", "/finance/payout-accounts/me", ptok, raw=True)
        return f"payout account: {str(acct[1])[:120]}"

    step("13", "Delivery app: payout account (email asked)", "delivery partner", partner_payout, critical=False)

    def partner_approve() -> str:
        cm = admin_token(CFG["cm"])
        docs = core("GET", "/riders/documents", cm)
        mine = [d for d in docs if d["rider_id"] == S["partner_user"] or d.get("rider_phone") == pphone]
        ok(mine, f"the partner's documents are not in the admin list ({len(docs)} listed)")
        n = 0
        for d in mine:
            if d["status"] != "approved":  # licence, insurance and the background check (made once both are in)
                core("POST", f"/riders/documents/{d['id']}/review", cm, {"decision": "approve", "note": "R57"})
                n += 1
        ob = core("GET", "/riders/me/onboarding", ptok)
        return f"{n} documents approved; ready={ob['ready']}: " + "; ".join(f"{s['title']}: {s['status']}" for s in ob["steps"])

    step("14", "Admin approves the partner's licence and insurance", "country manager", partner_approve)

    def go_online() -> str:
        # other riders online near the kitchen would take the offer: ours waits at the kitchen's pin
        la, ln = CFG["pin"]
        try:
            admin_token(CFG["ops"])  # loads the logins file
        except Exception:  # noqa: BLE001 - a local dry run has no logins file
            pass
        others = [e for e in _admin_rows if re.match(rf"rider\d*\.{CITY}@", e)]
        for e in others:  # the seeded riders go offline, as the demo flows do, so the offer comes to ours
            try:
                st, b = core("POST", "/auth/login", None, {"email": e, "password": _admin_rows[e][0]}, raw=True)
                if st == 200 and b.get("access_token"):
                    rt("POST", "/riders/me/offline", b["access_token"], raw=True)
            except Exception:  # noqa: BLE001
                pass
        rt("POST", "/riders/me/online", ptok, {"lat": la, "lng": ln})
        me = rt("GET", "/riders/me", ptok)
        return f"online: {str(me)[:160]}"

    step("15", "Delivery app: Go online", "delivery partner", go_online)

    # 5. customer 1 on the website (phone-sized): delivery order with a tip
    br1, ctx1 = pw_context(pw, phone=True, geo=CFG["home"])
    c1 = ctx1.new_page()
    c1.set_default_timeout(30000)
    PAGE["page"] = c1

    def c1_signup() -> str:
        sign_up_website(c1, S["cust1_email"])
        shot("20-cust1-signed-in")
        return ""

    step("16", "Customer 1: sign up on the website", "customer", c1_signup)
    c1tok = login(S["cust1_email"])

    def c1_search() -> str:
        slug = core("GET", f"/restaurants/{rid}", c1tok).get("slug")
        S["slug"] = slug
        # R87: a test restaurant is never listed to customers (search, the home list); its link still opens it
        res = core("GET", f"/discover/search?q={urllib.request.quote('Rehearsal Kitchen')}&lat={CFG['home'][0]}&lng={CFG['home'][1]}", c1tok)
        ok(rid not in json.dumps(res), "search lists the test restaurant to a customer")
        home = core("GET", f"/discover?lat={CFG['home'][0]}&lng={CFG['home'][1]}", c1tok)
        ok(rid not in json.dumps(home), "the home list shows the test restaurant to a customer")
        c1.goto(f"{WEB}{CFG['path']}/{slug}", wait_until="networkidle")
        shot("21-cust1-restaurant")
        ok(c1.get_by_text("Veg Dum Biryani").count() > 0, "the restaurant page shows no dishes")
        return "not in search or the home list (a test restaurant); its link opens the restaurant page"

    step("17", "Customer 1: opens the new (test) restaurant by its link; customers never see it listed", "customer", c1_search)

    def pay_in_checkout(p, fulfillment: str, tip) -> str:  # type: ignore[no-untyped-def]
        p.goto(f"{WEB}/checkout", wait_until="networkidle")
        p.wait_for_timeout(1500)
        if fulfillment == "pickup":
            p.get_by_test_id("how-pickup").click()
        else:
            if p.get_by_test_id("checkout-no-address").count():
                p.get_by_test_id("checkout-no-address").get_by_role("button").click()
                dlg = p.get_by_role("dialog")
                dlg.locator("input").first.fill(CFG["search_area"])
                dlg.get_by_role("option").first.click(timeout=20000)
                p.wait_for_load_state("networkidle")
            p.get_by_placeholder(re.compile("Flat, house|Street|street", re.I)).first.fill(CFG["street"])
            if p.get_by_test_id("checkout-zip").count():
                p.get_by_test_id("checkout-zip").fill(CFG["zip"])
            group = p.get_by_role("radiogroup", name="Tip your delivery partner")
            group.wait_for(timeout=20000)
            for r in group.get_by_role("radio").all():
                digits = re.sub(r"[^\d.]", "", r.inner_text())
                if digits and float(digits) == float(tip):
                    r.click()
                    break
            else:
                raise Fail(f"no tip chip for {tip}: {[r.inner_text() for r in group.get_by_role('radio').all()]}")
        pay = p.get_by_role("button", name=re.compile(r"^Pay"))
        for _ in range(60):
            if pay.count() and pay.last.is_enabled():
                break
            p.wait_for_timeout(500)
        ok(pay.count() and pay.last.is_enabled(), "Pay is not enabled")
        shot(f"{fulfillment}-checkout")
        pay.last.click()
        # the fake's "Pay (test mode)" Approve, or the real gateway in TEST mode (Stripe card / Razorpay UPI)
        via = web_pay.pay(p, OUT / "shots")
        note(f"{fulfillment} order paid via {via}")
        shot(f"{fulfillment}-paid-{via}")
        p.wait_for_url(re.compile(r"/orders/[0-9a-f-]{36}"), timeout=60000)
        return re.search(r"/orders/([0-9a-f-]{36})", p.url).group(1)  # type: ignore[union-attr]

    def c1_order() -> str:
        if "16" in SKIP:  # signed up in the earlier run: this browser signs in
            sign_in_website(c1, S["cust1_email"])
        c1.goto(f"{WEB}{CFG['path']}/{S['slug']}", wait_until="networkidle")
        bag = [("Chicken Dum Biryani", True), ("Butter Chicken", False), ("Samosa Chaat", False)]
        for dish, options in bag:
            c1.get_by_role("button", name=f"Add {dish}").first.click()
            dlg = c1.get_by_role("dialog")
            c1.wait_for_timeout(600)
            if dlg.count():
                if options and dlg.get_by_role("radio", name=re.compile("Full")).count():
                    dlg.get_by_role("radio", name=re.compile("Full")).first.check(force=True)
                dlg.get_by_role("button", name=re.compile("^Add to cart")).click()
            c1.wait_for_timeout(400)
        tip = 20 if cc == "IN" else 3
        oid = pay_in_checkout(c1, "delivery", tip)
        S["order1"] = oid
        o = core("GET", f"/orders/{oid}", c1tok)
        S["order1_items"] = o["items"]
        shot("22-cust1-tracking")
        return f"order {oid[:8]} placed and paid (test mode), tip {cur}{tip}"

    step("18", "Customer 1: delivery order with a tip (3 dishes, Full size), pay (test mode: Approve)", "customer", c1_order)
    br1.close()

    # 6. the tablet accepts; the delivery app picks up
    def wait_status(oid: str, tok: str, want: str, seconds: int = 90) -> dict:
        for _ in range(seconds):
            o = core("GET", f"/orders/{oid}", tok)
            if o["status"] == want:
                return o
            time.sleep(1)
        raise Fail(f"order {oid[:8]} stayed {o['status']}, not {want}")

    def tablet_accept() -> str:
        oid = S["order1"]
        wait_status(oid, otok, "placed")
        board = core("GET", f"/orders/restaurant/{rid}", otok)
        ok(oid in json.dumps(board), "the order is not on the tablet's board")
        for s_ in ("accepted", "preparing", "almost_ready", "ready"):
            core("PUT", f"/orders/{oid}/status", otok, {"status": s_})
        return "accepted, preparing, almost ready, ready"

    step("19", "Tablet: the order rings; Accept; Mark ready", "restaurant owner", tablet_accept)

    def rider_deliver() -> str:
        oid = S["order1"]
        offer = None
        passed = []
        end = time.time() + 300
        while time.time() < end:
            me = rt("GET", "/riders/me", ptok, raw=True)[1]
            cand = me.get("offer") or me.get("pending_offer") or me.get("current_offer")
            if cand and oid in json.dumps(cand):
                offer = cand
                break
            if cand:  # an order left over from an earlier attempt: pass it
                other = cand.get("order_id") or ((cand.get("orders") or [{}])[0].get("order_id"))
                if other and other not in passed:
                    passed.append(other)
                    rt("POST", f"/offers/{other}/pass", ptok, raw=True)
            time.sleep(2)
        if passed:
            note(f"Offers for other (left-over) orders passed: {passed}")
        ok(offer, "no offer for the order reached the delivery partner within 5 minutes")
        S["offer"] = offer
        note(f"Delivery partner's offer on screen: {json.dumps(offer)[:300]}")
        st, body = rt("POST", f"/offers/{oid}/accept", ptok, raw=True)
        ok(st == 200, f"accept offer -> {st} {str(body)[:200]} (offer seen: {str(offer)[:200]})")
        core("PUT", f"/orders/{oid}/status", ptok, {"status": "picked_up"})
        pin = core("GET", f"/orders/{oid}", c1tok).get("pin")
        ok(pin, "the customer sees no PIN after pickup")
        core("PUT", f"/orders/{oid}/status", ptok, {"status": "delivered", "proof": {"method": "pin", "pin": pin}})
        o = core("GET", f"/orders/{oid}", c1tok)
        ok(o["status"] == "delivered", f"status {o['status']}")
        return f"offer accepted, picked up, handed over with PIN {pin}"

    step("20", "Delivery app: offer, Accept, Picked up; Hand over with the customer's PIN", "delivery partner", rider_deliver)

    def c1_receipt() -> str:
        o = core("GET", f"/orders/{S['order1']}", c1tok)
        S["order1_final"] = o
        b = bill_of(S["order1"], c1tok)
        S["order1_breakdown"] = b
        total = money(b["total"])
        parts = money(b["food_subtotal"]) + money(b["delivery_fee"]) + money(b["platform_fee"]) + money(b["taxes"]) + money(b["tip"]) - money(b["discount"])
        note(f"Order 1 bill: food {cur}{b['food_subtotal']}, delivery {cur}{b['delivery_fee']}, platform fee {cur}{b['platform_fee']}, "
             f"tax {cur}{b['taxes']}, tip {cur}{b['tip']}, discount {cur}{b['discount']}, total {cur}{b['total']}")
        ok(parts == total, f"the lines add to {parts}, the total says {total}")
        fee_pct = money(b["platform_fee"]) / money(b["food_subtotal"]) * 100
        note(f"Order 1 platform fee is {fee_pct:.2f}% of food (model: 10% on delivery)")
        ok(fee_pct >= Decimal("9.95"), f"platform fee is {fee_pct:.2f}% of food on a delivery order (model: 10%)")
        return f"delivered; bill lines add to the total ({cur}{total})"

    step("21", "Customer 1: Delivered; the bill checks", "customer", c1_receipt)

    # 7. customer 2: pickup order with the counter code
    br2, ctx2 = pw_context(pw, phone=True)
    c2 = ctx2.new_page()
    c2.set_default_timeout(30000)
    PAGE["page"] = c2

    def c2_order() -> str:
        try:
            sign_up_website(c2, S["cust2_email"])
        except Exception:  # noqa: BLE001 - already made by an earlier attempt of this step
            sign_in_website(c2, S["cust2_email"])
        c2.goto(f"{WEB}{CFG['path']}/{S['slug']}", wait_until="networkidle")
        for dish in ("Paneer Tikka", "Mango Lassi"):
            c2.get_by_role("button", name=f"Add {dish}").first.click()
            c2.wait_for_timeout(600)
            dlg = c2.get_by_role("dialog")
            if dlg.count():
                dlg.get_by_role("button", name=re.compile("^Add to cart")).click()
            c2.wait_for_timeout(400)
        oid = pay_in_checkout(c2, "pickup", 0)
        S["order2"] = oid
        shot("30-cust2-tracking")
        return f"pickup order {oid[:8]} placed and paid (test mode)"

    step("22", "Customer 2: sign up; pickup order (Paneer Tikka, Mango Lassi); pay (test mode)", "customer 2", c2_order)
    br2.close()
    c2tok = login(S["cust2_email"])

    def pickup_counter() -> str:
        oid = S["order2"]
        wait_status(oid, otok, "placed")
        for s_ in ("accepted", "preparing", "almost_ready", "ready"):
            core("PUT", f"/orders/{oid}/status", otok, {"status": s_})
        code = core("GET", f"/orders/{oid}", c2tok).get("pickup_code")
        ok(code, "the customer sees no counter code")
        wrong = "".join(str((int(ch) + 1) % 10) for ch in str(code))
        st, _ = core("POST", f"/orders/{oid}/pickup", otok, {"code": wrong}, raw=True)
        ok(st >= 400, f"a wrong code was accepted ({st})")
        core("POST", f"/orders/{oid}/pickup", otok, {"code": code})
        o = core("GET", f"/orders/{oid}", c2tok)
        ok(o["status"] == "delivered", f"status {o['status']}")
        S["order2_final"] = o
        b = bill_of(oid, c2tok)
        S["order2_breakdown"] = b
        note(f"Order 2 (pickup) bill: food {cur}{b['food_subtotal']}, platform fee {cur}{b['platform_fee']}, tax {cur}{b['taxes']}, total {cur}{b['total']}")
        note("Order 2 bill lines: " + "; ".join(f"{lbl} {cur}{amt}" for lbl, amt in b["lines"]))
        fee_pct = money(b["platform_fee"]) / money(b["food_subtotal"]) * 100
        note(f"Order 2 platform fee is {fee_pct:.2f}% of food (model: 5% on pickup; a city's minimum fee can make it more)")
        ok(fee_pct >= Decimal("4.95"), f"platform fee is {fee_pct:.2f}% of food on a pickup order (model: 5%)")
        ok(money(b["delivery_fee"]) == 0 and money(b["tip"]) == 0, f"a pickup bill has delivery {b['delivery_fee']} and tip {b['tip']}")
        return f"accept, ready; a wrong code refused; code {code}: handed over"

    step("23", "Tablet: accept, Mark ready; at the counter a wrong code, then the customer's code", "restaurant owner / customer 2", pickup_counter)

    # 8. one problem report with a partial refund
    def problem() -> str:
        oid = S["order1"]
        item = next(i for i in S["order1_items"] if "Butter Chicken" in json.dumps(i))
        mid = item.get("menu_item_id") or S["dishes"]["Butter Chicken"]["id"]
        r = core("POST", f"/orders/{oid}/problems", c1tok, {"items": [{"menu_item_id": mid, "quantity": 1}], "reason": "missing_item", "note": "R57: the Butter Chicken was missing"})
        S["problem"] = r
        note(f"Problem report (Butter Chicken missing): outcome {r['outcome']}, amount {cur}{r['amount']}, limit {cur}{r['limit']}")
        return f"outcome {r['outcome']} {cur}{r['amount']} (limit {cur}{r['limit']}); ticket {r.get('ticket_id')}"

    step("24", "Customer 1 reports one item missing", "customer", problem)

    def refund() -> str:
        oid = S["order1"]
        if S["problem"]["outcome"] == "refunded":
            ref = core("GET", f"/payments/orders/{oid}/refunds", c1tok)
            note(f"Refund was automatic: {json.dumps(ref)[:300]}")
            return "refunded automatically (under the city's limit)"
        sup = admin_token(CFG["support"])
        tickets = core("GET", "/ops/tickets?state=open&limit=100", sup)
        items = tickets.get("items", tickets) if isinstance(tickets, dict) else tickets
        t = next((x for x in items if x.get("order_id") == oid or x.get("id") == S["problem"].get("ticket_id")), None)
        ok(t, f"the ticket is not in the support queue ({len(items)} open)")
        mid = S["dishes"]["Butter Chicken"]["id"]
        who, body = "support agent", {}
        for who, email in (("support agent", CFG["support"]), ("city ops", CFG["ops"]), ("country manager", CFG["cm"])):
            tok = admin_token(email)
            st, body = core("POST", f"/payments/orders/{oid}/refunds", tok, {"items": [{"menu_item_id": mid, "quantity": 1}], "reason": "missing_item", "note": "R57 rehearsal"}, raw=True)
            if st in (200, 201):
                break
            note(f"Refund as {who} refused: {st} {str(body)[:200]}")
        ok(st in (200, 201), f"refund -> {st} {str(body)[:300]}")
        S["refund"] = body
        note(f"Refund ({who}, Butter Chicken): {json.dumps(body)[:300]}")
        core("POST", f"/ops/tickets/{t['id']}/resolve", sup, {"resolution": "Refunded the missing item (R57 rehearsal)"})
        return f"refunded: {json.dumps(body)[:160]}"

    step("25", "Support: the ticket; refund the item (partial); resolve", "support agent", refund)

    # 9. the numbers
    def numbers() -> str:
        wk = core("GET", f"/restaurants/{rid}/week-so-far", otok)
        S["week_so_far"] = wk
        note(f"Restaurant week so far (tablet): {json.dumps({k: wk.get(k) for k in ('orders', 'earned', 'disputes', 'amount', 'to_pay', 'summary')})[:500]}")
        er = core("GET", "/finance/earnings/me", ptok, raw=True)
        S["partner_earnings"] = er[1]
        note(f"Delivery partner's earnings: {json.dumps(er[1])[:500]}")
        b1, b2 = S["order1_breakdown"], S["order2_breakdown"]
        offer_expected = money(b1["delivery_fee"]) + money(b1["tip"])
        note(f"Expected partner offer (delivery fee + tip, 100% to the partner): {cur}{offer_expected}")
        food = money(b1["food_subtotal"]) + money(b2["food_subtotal"])
        S["expected_food"] = str(food)
        note(f"Expected restaurant food total (0% commission): {cur}{food}; the refund comes off the restaurant")
        bd = {x["code"]: money(x["amount"]) for x in wk.get("breakdown", [])}
        note(f"Restaurant week lines: {', '.join(f'{k} {cur}{v}' for k, v in bd.items())}")
        ok(bd.get("food_sales") == food, f"food_sales {bd.get('food_sales')} is not the food total {food}")
        refunded_food = money(S["dishes"]["Butter Chicken"]["price"])  # the missing item, charged to the restaurant (food only, no tax)
        ok(abs(bd.get("refunds", Decimal(0))) == refunded_food, f"the refund line is {bd.get('refunds')}, the missing dish's price is {refunded_food}")
        # card fee of the whole charge, per order (R48), the seeded card_fee_estimate for a card payment: Stripe 2.9% +
        # 0.30; Razorpay 2% (R86: the website pays Razorpay by card, UPI on desktop being a QR code only)
        pct, fixed = {"US": (Decimal("0.029"), Decimal("0.30")), "IN": (Decimal("0.02"), Decimal("0"))}[cc]
        card = Decimal("0")
        for b in (b1, b2):
            card += (money(b["total"]) * pct + fixed).quantize(Decimal("0.01"), ROUND_HALF_UP)
        note(f"Expected card fee {cur}{card}; the statement says {cur}{abs(bd.get('card_fees', Decimal(0)))}; refund line {cur}{bd.get('refunds')} (problem report amount {cur}{refunded_food})")
        ok(abs(bd.get("card_fees", Decimal(0))) == card, f"card fees {bd.get('card_fees')} vs expected {card}")
        net = food - refunded_food - card
        note(f"Expected restaurant net so far: {cur}{net}; the screen says {cur}{money(wk.get('amount', 0))}")
        ok(money(wk.get("amount", 0)) == net, f"week so far {wk.get('amount')} vs expected {net}")
        return ""

    step("26", "Record every amount and check it against the API", "finance", numbers, critical=False)
    S["finished"] = datetime.now(timezone.utc).isoformat()


# ── payout and cleanup (later) ───────────────────────────────────────────────────────────────────────────────────────
def cleanup() -> None:
    ok(S.get("rest_id"), "no state: OUT/state.json from the run is needed")
    def go() -> str:
        otok = login(S["owner_email"])
        res = []
        # switching a kitchen off is an admin's call (R21 S4: the owner can't change its status): city ops switches off
        # this run's kitchen and any other R57 rehearsal kitchen left live in the city (earlier dry runs)
        ops = admin_token(CFG["ops"])
        listed = core("GET", f"/restaurants/admin/kitchens?country={CFG['cc']}&limit=100", ops, raw=True)[1] or {}
        rows = listed.get("items") or listed.get("restaurants") or listed.get("data") or []
        ids = {S["rest_id"]} | {r["id"] for r in rows if str(r.get("name", "")).startswith("Rehearsal Kitchen") and "R57-" in r["name"]}
        for rid in sorted(ids):
            res.append(("kitchen off", rid[:8], core("PUT", f"/restaurants/{rid}", ops, {"is_open": False, "status": "inactive"}, raw=True)[0]))
        for who, email in (("cust1", S["cust1_email"]), ("cust2", S["cust2_email"])):
            st, b = core("POST", "/auth/login", None, {"email": email, "password": PASSWORD}, raw=True)
            if st == 200:
                res.append((who, core("DELETE", "/users/me", b["access_token"], raw=True)[0]))
        try:
            ok(S.get("partner_phone"), "no partner")
            rt("POST", "/riders/me/offline", login_phone(S["partner_phone"]))
        except Exception as e:  # noqa: BLE001
            res.append(("partner offline", str(e)[:80]))
        st, b = core("POST", "/auth/login", None, {"email": S["owner_email"], "password": PASSWORD}, raw=True)
        res.append(("owner delete", core("DELETE", "/users/me", otok, raw=True)))
        return str(res)[:400]
    step("C1", "Clean-up: restaurant off, customers deleted, partner offline, owner delete", "all", go, critical=False)


STALE_AFTER = timedelta(hours=6)  # a QA test order still "on its way" this long after it was placed is left over


def tidy() -> None:
    """R87: after every rehearsal run and walk (deploy.yml), and on its own (rehearsal-tidy): QA stays clean.
    City ops switches off every test restaurant except the one this run still needs (KEEP: its id; none after the
    walk, the last step), marking older rehearsal restaurants made before the test flag existed as test ones first,
    closes test applications a run left waiting, and cancels left-over test orders (placed more than 6 hours ago and
    still not delivered) with a reason, which refunds any that were paid; one a delivery partner already picked up
    can't be cancelled, so it is closed as delivered. Everything goes through the admin API (audited), as an operator would."""
    keep = os.environ.get("KEEP", "").strip()

    def go() -> str:
        ops = admin_token(CFG["ops"])
        listed = core("GET", f"/restaurants/admin/kitchens?country={CFG['cc']}&limit=100", ops, raw=True)[1] or {}
        rows = listed.get("items") or []
        # before R87 there was no flag: the rehearsal's restaurants were known by the name it gave them
        legacy = [r for r in rows if not r.get("is_test") and str(r.get("name", "")).startswith("Rehearsal Kitchen") and "R57-" in r["name"]]
        for r in legacy:
            core("PUT", f"/restaurants/{r['id']}", ops, {"is_test": True})
        off = [r for r in rows if (r.get("is_test") or r in legacy) and r["id"] != keep]
        for r in off:
            core("PUT", f"/restaurants/{r['id']}", ops, {"is_open": False, "status": "inactive"})
        # applications a test run left waiting (pending, or asked for a fix) are closed too: they aren't real restaurants
        pend = [r for r in core("GET", "/restaurants/admin/pending", ops) if r.get("country") == CFG["cc"] and r["id"] != keep
                and (r.get("is_test") or (str(r.get("name", "")).startswith("Rehearsal Kitchen") and "R57-" in r["name"]))]
        for r in pend:
            core("PUT", f"/restaurants/{r['id']}", ops, {"is_test": True})
            core("POST", f"/restaurants/{r['id']}/reject?reason={urllib.request.quote('Test application from a QA run: closed')}", ops, {})
        live = core("GET", f"/ops/orders?scope={CFG['cc']}&view=live&limit=300", ops)
        now = datetime.now(timezone.utc)
        stale = [o for o in live if o.get("placed_at")
                 and now - datetime.fromisoformat(o["placed_at"].replace("Z", "+00:00")) > STALE_AFTER]
        cancelled, failed = 0, []
        for o in stale:
            st, body = core("POST", f"/orders/{o['id']}/cancel", ops,
                            {"reason": "driver_not_found", "note": "QA test order left over from a test run: closed by city ops"}, raw=True)
            if st != 200 and o.get("status") == "picked_up":
                # after pickup an order can't be cancelled (the delivery partner has it): city ops closes it as delivered
                st, body = core("PUT", f"/orders/{o['id']}/status", ops,
                                {"status": "delivered", "note": "QA test order left with a delivery partner: closed by city ops"}, raw=True)
            if st == 200:
                cancelled += 1
            else:
                failed.append(f"{o.get('code')} {o.get('status')} {st} {str(body)[:80]}")
        left = [o for o in core("GET", f"/ops/orders?scope={CFG['cc']}&view=live&limit=300", ops)
                if o.get("placed_at") and now - datetime.fromisoformat(o["placed_at"].replace("Z", "+00:00")) > STALE_AFTER]
        S["tidy"] = {"kitchens_off": [r["name"] for r in off], "legacy_marked": len(legacy), "applications_closed": len(pend),
                     "orders_cancelled": cancelled,
                     "failed": failed, "stale_left": len(left)}
        ok(not left, f"{len(left)} left-over orders still open: {failed[:5]}")
        return (f"{len(off)} test restaurants switched off ({len(legacy)} older ones marked test first); "
                f"{len(pend)} test applications closed; "
                f"{cancelled} left-over orders closed (cancelled, or delivered if already picked up); none left")
    step("T1", "Tidy QA: test restaurants off, test applications closed, left-over test orders cancelled", "city ops", go,
         critical=False)


def login_phone(phone: str) -> str:
    cc = "IN" if phone.startswith("+91") else "US"
    for attempt in range(2):
        core("POST", "/auth/send-otp", None, {"phone": phone, "country": cc}, raw=True)
        st, body = core("POST", "/auth/phone", None, {"phone": phone, "otp": OTP, "country": cc}, raw=True)
        if st == 200:
            return body["access_token"]
        time.sleep(31)  # one code request per number every 30 s
    raise Fail(f"phone sign-in {phone} -> {st} {str(body)[:200]}")


def cancel_order() -> None:
    oid = os.environ.get("ORDER_ID", "").strip()
    ok(len(oid) == 36, "ORDER_ID (the order's full id) is needed")

    def go() -> str:
        ops = admin_token(CFG["ops"])
        st, body = core("POST", f"/orders/{oid}/cancel", ops,
                        {"reason": "driver_not_found", "note": "QA test order left with no delivery partner: closed by city ops"}, raw=True)
        ok(st == 200, f"cancel {oid} -> {st} {str(body)[:300]}")
        return f"order {oid[:8]} {body.get('status')}"
    step("X1", "City ops cancels a stuck test order", "city ops", go)


def end_deals() -> None:
    """Owner's decision (20 Dec): 0% commission and no restaurant has a commission deal anywhere. The super admin ends
    every published restaurant-level commission rule now (POST /rules/{id}/end: audited), then reads them back."""
    def go() -> str:
        sa = admin_token(APPROVER)
        deals = [r for r in core("GET", "/rules?family=commission", sa)
                 if r["scope_level"] == "restaurant" and r["template"] == "percent" and r["status"] == "published"]
        for r in deals:
            ended = core("POST", f"/rules/{r['id']}/end", sa, {})
            note(f"ended {r['name']} ({r['params']}) at restaurant {r['scope_id']}: {ended['status']} {ended.get('effective_to')}")
        left = [r for r in core("GET", "/rules?family=commission", sa)
                if r["scope_level"] == "restaurant" and r["status"] == "published"
                and not (r.get("effective_to") and datetime.fromisoformat(r["effective_to"].replace("Z", "+00:00")) <= datetime.now(timezone.utc))]
        ok(not left, f"still live: {[(r['name'], r['params']) for r in left]}")
        return f"{len(deals)} restaurant commission deals ended; none left"
    step("E1", "End every restaurant commission deal (0% for all)", "super admin", go, critical=False)


def payout() -> None:
    ok(S.get("rest_id"), "no state: OUT/state.json from the run is needed")
    # payouts.approve is finance's and the super admin's (shared/authz.py), never the admin who prepared the run: the
    # country has one finance admin, so the second admin is the super admin (the country manager can't approve payouts)
    fin, cm = admin_token(CFG["finance"]), admin_token(APPROVER)
    weeks = core("GET", f"/finance/payout-weeks?country={CFG['cc']}", fin, raw=True)
    note(f"payout weeks: {json.dumps(weeks[1])[:300]}")
    # the week the rehearsal orders fall in is chosen by the caller (PERIOD_START / PERIOD_END)
    ps, pe = os.environ["PERIOD_START"], os.environ["PERIOD_END"]
    st, run_ = core("POST", "/finance/payout-runs", fin, {"country": CFG["cc"], "period_start": ps, "period_end": pe}, raw=True)
    if st != 201:  # an earlier attempt already prepared this week: carry on with that run if it is still a draft
        runs = core("GET", f"/finance/payout-runs?country={CFG['cc']}", fin)
        run_ = next((r for r in runs if r["period_start"] == ps and r["period_end"] == pe and r["status"] == "draft"), None)
        ok(run_, f"preparing the run -> {st} {str(run_)[:200]}, and no draft run for {ps}..{pe}")
    note(f"run prepared by finance: {run_.get('id')} {run_.get('status')}")
    # QA approves a run only when every payee owed money has a ready payout account (payouts.approve_and_pay): finance
    # sends each one still waiting a set-up link, as Statements does (with QA's stand-in provider it is ready at once)
    draft = core("GET", f"/finance/payout-runs/{run_['id']}", fin)
    waiting = [s for s in draft.get("statements", []) if s["amount"] > 0 and s.get("payout_setup") != "ready"]
    for s in waiting:
        st, b = core("POST", f"/finance/payees/{s['payee_type']}/{s['payee_id']}/payout-account/link", fin, {"send": True}, raw=True)
        note(f"set-up link for {s['payee_type']} {s['payee_name']} ({s.get('payout_setup')}): {st} "
             f"{(b or {}).get('state') or (b or {}).get('status') or str(b)[:120]}")
    note(f"{len(waiting)} payees were waiting for a payout account")
    appr = core("POST", f"/finance/payout-runs/{run_['id']}/approve", cm)
    note(f"run approved by a second admin ({APPROVER}): {appr.get('status')}")
    detail = core("GET", f"/finance/payout-runs/{run_['id']}", cm)
    S["run"] = detail
    note(f"run detail: {json.dumps(detail)[:1500]}")
    # every statement with its lines, so each one can be checked to the cent/paisa (tools/rehearsal/check_statements.py)
    full = [core("GET", f"/finance/statements/{s['id']}", cm) for s in detail.get("statements", [])]
    (OUT / "statements.json").write_text(json.dumps({"run": detail, "statements": full}, indent=1, default=str))
    note(f"{len(full)} statements saved to statements.json")


if __name__ == "__main__":
    code = 0
    try:
        {"run": run, "payout": payout, "cleanup": cleanup, "tidy": tidy, "end_deals": end_deals, "cancel_order": cancel_order}[TASK]()
    except Blocked:
        code = 1
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        code = 1
    save()
    fails = [s for s in STEPS if s["result"] == "FAIL"]
    lines = [f"## Rehearsal r57 {CFG['tag']} ({TASK})", "", "| # | Step | Role | Result | Time | Note |", "|---|---|---|---|---|---|"]
    lines += [f"| {s['n']} | {s['step']} | {s['role']} | {s['result']} | {s['seconds']} s | {s['issue'][:200].replace('|', '/')} |" for s in STEPS]
    lines += ["", "**Numbers**", ""] + [f"- {n}" for n in NUMBERS]
    (OUT / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    sys.exit(1 if fails or code else 0)
