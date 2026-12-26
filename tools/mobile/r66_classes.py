"""R66: the screen-class check. A tablet must not render the phone layout or the small phone's sizes.

Per screen, per leg (r59e_run.snap calls metrics() and check()):
  metrics(root, W, H, dpi, pkg)  the window class (Material: compact < 600 dp wide, medium < 840, expanded), the text line height
                                 that most of the screen's one-line text has (dp: the rendered size of the body/secondary text),
                                 the widest content row (share of the window), whether two content columns sit side by side.
  check(metrics)                 expanded: content in two panes / columns, or kept to a measure (no row of text wider than
                                 WIDE_SHARE of the window with nothing beside it): "phone-layout" otherwise.
Across legs (the report job, cross_check()): for every screen and text size, each medium and expanded leg's text line height is
larger than the small phone's ("same-sizes" otherwise), and an expanded leg's layout differs from the small phone's
("same-layout": the same single column).
"""
from __future__ import annotations

import json
import re
import statistics
import xml.etree.ElementTree as ET
from pathlib import Path

BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
WIDE_SHARE = 0.75  # a content row wider than this share of an expanded window, with nothing beside it, is a stretched phone row
MEASURE_DP = 780  # ... unless it keeps to a page's measure (size.content tops out at 760 dp): a column that narrow is a measure, not a stretch
WIDE_ROWS = 3  # ... and this many such rows make the screen a stretched phone layout
BAND = (0.12, 0.88)  # content is judged between the top bar and the bottom bar (vertical centre in this band of the window)


def window_class(width_dp: float) -> str:
    return "expanded" if width_dp >= 840 else "medium" if width_dp >= 600 else "compact"


def _box(n: ET.Element):
    m = BOUNDS.match(n.get("bounds", ""))
    return tuple(int(x) for x in m.groups()) if m else None


def metrics(root: ET.Element, W: int, H: int, dpi: int, pkg: str) -> dict:
    dp = dpi / 160
    texts = []  # (box, text)
    parents = {c: p for p in root.iter() for c in p}

    def cut(n, b) -> bool:
        """A text its scroller shows only part of (scrolled past an edge, under a sticky bar's scroller edge): its box is not its size."""
        a_ = parents.get(n)
        while a_ is not None:
            if a_.get("scrollable") == "true":
                sb = _box(a_)
                return bool(sb) and (b[1] < sb[1] - 1 or b[3] > sb[3] + 1 or b[0] < sb[0] - 1 or b[2] > sb[2] + 1)
            a_ = parents.get(a_)
        return False

    for n in root.iter("node"):
        if n.get("package") != pkg:
            continue
        t = (n.get("text") or "").strip()
        b = _box(n)
        if not t or not b or b[2] <= b[0] or b[3] <= b[1] or cut(n, b):
            continue
        cy = (b[1] + b[3]) / 2
        if not (BAND[0] * H <= cy <= BAND[1] * H):
            continue
        texts.append((b, t))
    # The rendered size of the screen's running text: one-line text nodes' heights (dp), the most common one (ties: the median).
    heights = [round((b[3] - b[1]) / dp) for b, t in texts if "\n" not in t and (b[3] - b[1]) / dp < 60]
    line = None
    if heights:
        counts: dict[int, int] = {}
        for h in heights:
            counts[h] = counts.get(h, 0) + 1
        top = max(counts.values())
        line = statistics.median(h for h, c in counts.items() if c == top)
    wide = [b for b, _t in texts if (b[2] - b[0]) > max(WIDE_SHARE * W, MEASURE_DP * dp)]
    widest = max(((b[2] - b[0]) / W for b, _t in texts), default=0.0)
    # Two columns: two text nodes, each at least a quarter of the window wide... or any two side by side whose horizontal spans don't
    # overlap and whose vertical spans do (a list beside a detail, a menu beside its cart, a grid row of cards).
    side = False
    cols = sorted((b for b, _t in texts if (b[2] - b[0]) >= 0.2 * W), key=lambda b: b[0])
    for i, a in enumerate(cols):
        for c in cols[i + 1:]:
            if c[0] >= a[2] - 2 and min(a[3], c[3]) > max(a[1], c[1]):
                side = True
                break
        if side:
            break
    # Any content right of the window's middle while also left of it at the same height (a second pane of narrower nodes)
    if not side:
        left = [b for b, _t in texts if b[2] <= W * 0.55]
        right = [b for b, _t in texts if b[0] >= W * 0.45]
        side = any(min(a[3], c[3]) > max(a[1], c[1]) for a in left for c in right) and bool(left) and bool(right)
    # each one-line string's rendered height (dp): the same strings compared across devices (cross_check)
    lines = {}
    for b, t in texts:
        if "\n" not in t and len(lines) < 120 and 10 <= (b[3] - b[1]) / dp < 60:
            lines.setdefault(t[:60], round((b[3] - b[1]) / dp, 1))
    return {"cls": window_class(W / dp), "width_dp": round(W / dp), "line_dp": line, "lines": lines, "widest": round(widest, 2),
            "wide_rows": len(wide), "side_by_side": side, "texts": len(texts)}


def check(m: dict) -> list[dict]:
    """Expanded windows: two panes or columns, or content kept to a measure."""
    if m["cls"] != "expanded" or m["texts"] < 3:
        return []
    if m["side_by_side"] or m["wide_rows"] < WIDE_ROWS:
        return []
    return [{"rule": "phone-layout", "node": f"{m['wide_rows']} rows wider than {int(WIDE_SHARE * 100)}% of a {m['width_dp']} dp window",
             "bounds": None, "detail": "an expanded window shows one stretched column: use two panes (Panes), columns (Grid) or a measure (Content)"}]


def cross_check(root: Path) -> tuple[list[str], list[str]]:
    """The report job: every screen's medium/expanded legs against the small phone at the same text size.
    Returns (problems, table rows). Reads <root>/<app>/<device>/f<scale>/after/<name>.classes.json (written per screen by the leg)."""
    rows: dict[tuple, dict] = {}
    for f in root.glob("*/*/f*/after/*.classes.json"):
        app, dev, font = f.parts[-5], f.parts[-4], f.parts[-3]
        name = f.name[: -len(".classes.json")]
        m = json.loads(f.read_text(encoding="utf-8"))
        screen = m.get("screen") or name
        rows.setdefault((app, screen, font), {})[dev] = m
    problems, table = [], []
    for (app, screen, font), devs in sorted(rows.items()):
        base = devs.get("small")
        for dev, m in sorted(devs.items()):
            if m["cls"] == "compact" or m.get("keyboard") or (base or {}).get("keyboard"):
                continue  # R66: a keyboard-up capture is the compact layout above the keyboard, on any device
            verdict = "OK"
            # a string that wraps onto two lines on one device and not the other is no measure of its size: only strings within
            # 1.6x of each device's own text line (one line on both)
            def one_line(d, t):
                return not d.get("line_dp") or d["lines"][t] <= 1.6 * d["line_dp"]
            common = sorted(t for t in set((base or {}).get("lines", {})) & set(m.get("lines", {})) if one_line(base, t) and one_line(m, t)
                            # R66: the curve never shrinks text: a string a third shorter than on the small phone wrapped there (a
                            # screen of headings and one-off lines has a tall "line", so the 1.6x test let two-line strings through)
                            and base["lines"][t] and m["lines"][t] / base["lines"][t] >= 0.75)
            if base and len(common) >= 3:  # the same strings on both: each one's line height, the median ratio
                ratio = statistics.median(m["lines"][t] / base["lines"][t] for t in common if base["lines"][t])
                if ratio <= 1.02:
                    verdict = f"same-sizes: {len(common)} strings render {ratio:.2f}x their small-phone height"
            elif base and len(common) < 3:
                # not the same strings (another market's data, the board empty on one device): sizes can't be compared; the layout still is
                verdict = "n/a"
            elif m["cls"] == "expanded" and base and not m["side_by_side"] and m["wide_rows"] >= WIDE_ROWS and base["wide_rows"] >= WIDE_ROWS:
                verdict = "same-layout: one stretched column, as on the small phone"
            if verdict == "n/a" and m["cls"] == "expanded" and not m["side_by_side"] and m["wide_rows"] >= WIDE_ROWS and (base or {}).get("wide_rows", 0) >= WIDE_ROWS:
                verdict = "same-layout: one stretched column, as on the small phone"
            if verdict not in ("OK", "n/a"):
                problems.append(f"{app} {screen} {dev} {font}: {verdict}")
            table.append(f"| {app} | {screen} | {font[1:]} | {dev} | {m['cls']} | {m.get('line_dp')} | {base.get('line_dp') if base else '-'} | "
                         f"{'yes' if m['side_by_side'] else 'no'} | {m['widest']} | {verdict} |")
    return problems, table


def main() -> None:
    import argparse
    import sys
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    a = p.parse_args()
    root = Path(a.root)
    problems, table = cross_check(root)
    md = ["# R66 screen classes", "", "Each medium / expanded leg against the small phone at the same text size: text line height (dp) and layout.", "",
          "| app | screen | text | device | class | line dp | small phone | side by side | widest | result |", "|---|---|---|---|---|---|---|---|---|---|",
          *table, "", f"Problems: {len(problems)}", *[f"- {x}" for x in problems]]
    (root / "classes.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    na = sum(r.endswith("| n/a |") for r in table)
    print(f"screen classes: {len(table)} medium/expanded screens compared ({len(table) - na} by the same strings), {len(problems)} problem(s)")
    for x in problems[:40]:
        print(" ", x)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
