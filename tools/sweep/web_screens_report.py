"""R65: the website and admin screen legs' report: every shard's web-screens-*.json merged into web-screens.md and
web-screens.json, plus contact sheets (one per page: a row per user/country/language, a column per width and zoom).

    python tools/sweep/web_screens_report.py <dir with the shards' folders or files> <out dir> [--sheets]

Needs Pillow for the sheets. Exit 1 when any check has a problem.
"""
from __future__ import annotations

import collections
import glob
import json
import os
import subprocess
import sys


def load(src: str) -> list[dict]:
    rows: list[dict] = []
    for p in sorted(glob.glob(os.path.join(src, "**", "web-screens-*.json"), recursive=True)):
        with open(p, encoding="utf-8") as f:
            for r in json.load(f):
                r["_dir"] = os.path.dirname(p)
                rows.append(r)
    return rows


def summary(rows: list[dict]) -> dict:
    out = {}
    for app in ("web", "admin"):
        rs = [r for r in rows if r["app"] == app]
        pw: dict[tuple, bool] = {}
        for r in rs:
            if r["result"] == "SKIP":
                continue
            k = (r["screen"], r["width"])
            pw[k] = pw.get(k, True) and r["result"] == "OK"
        out[app] = {"checks": len(rs), "ok": sum(r["result"] == "OK" for r in rs),
                    "problem": sum(r["result"] == "PROBLEM" for r in rs), "skip": sum(r["result"] == "SKIP" for r in rs),
                    "page_widths_ok": sum(pw.values()), "page_widths_problem": sum(not v for v in pw.values()),
                    "screens": len({r["screen"] for r in rs})}
    return out


def level_roles() -> dict[str, set[str]]:
    """R80: the roles the design tokens hold at one size on every width (min == max; since R75 body text is 16 px everywhere).
    `base` (the page's own size) is body text. Read from packages/ui/tokens.js, the one token source."""
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
    js = ("const t=require('./packages/ui/tokens');const f=s=>Object.keys(s).filter(k=>s[k].min===s[k].max);"
          "console.log(JSON.stringify({web:f(t.typeScale),admin:f(t.adminTypeScale)}))")
    try:
        got = json.loads(subprocess.run(["node", "-e", js], cwd=root, capture_output=True, text=True, check=True, timeout=30).stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {"web": set(), "admin": set()}
    return {app: set(roles) | ({"base"} if "body" in roles else set()) for app, roles in got.items()}


def class_problems(rows: list[dict]) -> list[str]:
    """R66: across widths, at zoom 100%: every type role a page renders (body, small, headings, and the page's base size) is larger
    at 768 than at 360 and at 1440 than at 768 (a tablet never reads the small phone's sizes, a desktop never the tablet's).
    Roles held at a floor (the admin console's 14 px minimum) or at one size by the tokens (R75: body 16 px) may stay level;
    they never shrink."""
    level = level_roles()
    by: dict[tuple, dict] = collections.defaultdict(dict)
    for r in rows:
        c = r.get("classes")
        if c and c.get("roles"):
            by[(r["app"], r["screen"], r["who"], r["market"], r["lang"], r.get("scope") or "")][r["width"]] = c["roles"]
    out = []
    for k, w in sorted(by.items()):
        for lo, hi in ((360, 768), (768, 1440)):
            if lo not in w or hi not in w:
                continue
            for role in sorted(set(w[lo]) & set(w[hi])):
                a, b = w[lo][role], w[hi][role]
                floor = (k[0] == "admin" and a <= 14.01 and role in ("small", "caption", "label")) or role in level.get(k[0], set())
                if b < a - 0.01 or (b <= a + 0.01 and not floor):
                    out.append(f"{k[0]} {k[1]} ({k[2]} {k[3]} {k[4]}): {role} {b} px at {hi} is not larger than {a} px at {lo}")
    return out


def write_md(rows: list[dict], out: str) -> str:
    s = summary(rows)
    lines = ["# Website and admin screens (R65)", ""]
    lines += ["| | Screens | Pages x widths OK | with problems | Checks OK | with problems | skipped |", "|---|---|---|---|---|---|---|"]
    for app, name in (("web", "Website"), ("admin", "Admin console")):
        a = s[app]
        lines.append(f"| {name} | {a['screens']} | {a['page_widths_ok']} | {a['page_widths_problem']} | {a['ok']} | {a['problem']} | {a['skip']} |")
    rules = collections.Counter(p["rule"] for r in rows for p in r.get("problems", []))
    if rules:
        lines += ["", "## Problems by rule", "", "| Rule | Checks |", "|---|---|"] + [f"| {k} | {v} |" for k, v in rules.most_common()]
    by = collections.defaultdict(list)
    for r in rows:
        for p in r.get("problems", []):
            by[(r["app"], r["screen"], p["rule"], p.get("el", ""), p["detail"][:90])].append(r)
    if by:
        lines += ["", "## Every problem (where it shows)", "", "| App | Screen | Rule | Element | Detail | Where (who country lang scope width zoom) |",
                  "|---|---|---|---|---|---|"]
        for (app, scr, rule, el, det), rs in sorted(by.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
            where = sorted({f"{r['who']} {r['market']} {r['lang']} {r.get('scope') or ''} {r['width']} z{r['zoom']}".replace("  ", " ") for r in rs})
            more = f" (+{len(where) - 6} more)" if len(where) > 6 else ""
            lines.append(f"| {app} | {scr} | {rule} | {el.replace('|', '/')[:60]} | {det.replace('|', '/')} | {', '.join(where[:6])}{more} |")
    allowed = collections.Counter((r["screen"], p["rule"], p["detail"][:60]) for r in rows for p in r.get("allowed", []))
    if allowed:
        lines += ["", "## Allowed by design (ALLOW in web_screens.py)", ""] + [f"- {a} {b}: {c} ({n})" for (a, b, c), n in allowed.most_common()]
    for hp in glob.glob(os.path.join(os.path.dirname(out.rstrip("/")) or ".", "**", "web-hosts.json"), recursive=True)[:1]:
        hosts = json.load(open(hp, encoding="utf-8"))
        lines += ["", "## QA hosts: the India redirect and the US / IN switch", "", "| Check | Result | Detail |", "|---|---|---|"]
        lines += [f"| {h['check']} | {h['result']} | {h['detail'].replace('|', '/')[:200]} |" for h in hosts]
    cp = class_problems(rows)
    lines += ["", "## Screen classes (R66): text grows 360 → 768 → 1440 px", "", f"Problems: {len(cp)}"] + [f"- {x}" for x in cp]
    skips = sorted({(r["app"], r["screen"], r.get("why", "")) for r in rows if r["result"] == "SKIP"})
    if skips:
        lines += ["", "## Skipped", ""] + [f"- {a} {b}: {c}" for a, b, c in skips]
    md = "\n".join(lines) + "\n"
    with open(os.path.join(out, "web-screens.md"), "w", encoding="utf-8") as f:
        f.write(md)
    return md


def sheets(rows: list[dict], out: str) -> int:
    from PIL import Image, ImageDraw

    os.makedirs(os.path.join(out, "sheets"), exist_ok=True)
    groups = collections.defaultdict(list)
    for r in rows:
        if r.get("shot"):
            groups[(r["app"], r["screen"], bool(r.get("down")))].append(r)
    n = 0
    TH = 520  # thumbnail height (the top of the page)
    for (app, screen, down), rs in groups.items():
        cols = sorted({(r["width"], r["zoom"]) for r in rs})
        keyf = lambda r: (r["who"], r["market"], r["lang"], r.get("scope") or "")  # noqa: E731
        rws = sorted({keyf(r) for r in rs})
        widths = {c: max(110, int(c[0] / (c[1] if c[0] >= 768 else 1) * 0.25)) for c in cols}
        W = sum(widths.values()) + 10 * (len(cols) + 1) + 150
        H = (TH + 34) * len(rws) + 30
        sheet = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(sheet)
        x = 160
        for c in cols:
            d.text((x, 6), f"{c[0]} z{c[1] * 100}%", fill="black")
            x += widths[c] + 10
        for i, k in enumerate(rws):
            y = 30 + i * (TH + 34)
            d.text((6, y + 4), " ".join(v for v in k if v), fill="black")
            x = 160
            for c in cols:
                r = next((r for r in rs if keyf(r) == k and (r["width"], r["zoom"]) == c), None)
                if r:
                    try:
                        im = Image.open(os.path.join(r["_dir"], r["shot"])).convert("RGB")
                        scale = widths[c] / im.width
                        im = im.resize((widths[c], max(1, int(im.height * scale))))
                        im = im.crop((0, 0, widths[c], min(im.height, TH)))
                        sheet.paste(im, (x, y + 20))
                    except Exception:  # noqa: BLE001
                        d.text((x, y + 40), "no picture", fill="red")
                    color = "red" if r["result"] == "PROBLEM" else "green"
                    d.rectangle([x - 2, y + 18, x + widths[c] + 1, y + 20 + TH + 1], outline=color, width=3)
                    if r["result"] == "PROBLEM":
                        d.text((x, y + 2), r["problems"][0]["rule"][:18], fill="red")
                x += widths[c] + 10
        sheet.save(os.path.join(out, "sheets", f"{app}-{screen}{'-down' if down else ''}.jpg"), quality=70)
        n += 1
    return n


def side(rows: list[dict], out: str) -> int:
    """R66: one sheet per page, phone 360 | tablet 768 | desktop 1440 at zoom 100%, drawn at one scale (the top 1100 px of each)."""
    from PIL import Image, ImageDraw

    os.makedirs(os.path.join(out, "side"), exist_ok=True)
    # the same account and market in all three (an admin page seen by a city role at one width read "no access")
    cands = collections.defaultdict(lambda: collections.defaultdict(dict))
    for r in rows:
        if r.get("shot") and r["zoom"] == 1 and r["lang"] == "en" and not r.get("down") and r["width"] in (360, 768, 1440):
            cands[(r["app"], r["screen"])][(r.get("who"), r.get("market"))].setdefault(r["width"], r)
    groups = {key: max(by_who.values(), key=lambda by: (len(by), sum(x["result"] != "PROBLEM" for x in by.values())))
              for key, by_who in cands.items()}
    n = 0
    k, TOP = 0.5, 1100  # half size; the first 1100 css px of each page
    for (app, screen), by in sorted(groups.items()):
        ims = []
        for w in (360, 768, 1440):
            r = by.get(w)
            im = None
            if r:
                try:
                    im = Image.open(os.path.join(r["_dir"], r["shot"])).convert("RGB")
                    im = im.crop((0, 0, im.width, min(im.height, TOP)))
                    im = im.resize((int(im.width * k), int(im.height * k)))
                except Exception:  # noqa: BLE001
                    im = None
            ims.append((w, r, im))
        W = sum(int(w * k) for w, _r, _i in ims) + 20 * 4
        H = int(TOP * k) + 50
        sheet = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(sheet)
        x = 20
        for w, r, im in ims:
            d.text((x, 6), f"{app} {screen} · {w} px" + (f" · {r['who']} {r['market']}" if r else " · not captured"), fill="black")
            if im:
                sheet.paste(im, (x, 30))
                d.rectangle([x - 2, 28, x + im.width + 1, 30 + im.height + 1], outline="red" if r["result"] == "PROBLEM" else "#9aa", width=2)
            x += int(w * k) + 20
        sheet.save(os.path.join(out, "side", f"{app}-{screen}.jpg"), quality=70)
        n += 1
    return n


def main() -> int:
    src, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    rows = load(src)
    md = write_md(rows, out)
    with open(os.path.join(out, "web-screens.json"), "w", encoding="utf-8") as f:
        json.dump([{k: v for k, v in r.items() if k != "_dir"} for r in rows], f, ensure_ascii=False)
    if "--sheets" in sys.argv:
        print(f"{sheets(rows, out)} sheets, {side(rows, out)} side-by-side")
    print(md[:1500])
    return 1 if any(r["result"] == "PROBLEM" for r in rows) or class_problems(rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
