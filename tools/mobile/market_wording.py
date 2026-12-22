"""R59E market wording check: US screens use US terms, India screens Indian terms (table: market_terms.json).

    python tools/mobile/market_wording.py dump.xml --market us|in --lang en
Reads every text and content-desc in a uiautomator dump and reports the terms the other market uses.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

TERMS = json.loads((Path(__file__).with_name("market_terms.json")).read_text(encoding="utf-8"))
MARKETS = {"us": "US", "in": "IN"}


RAW_SERVER = [re.compile(p, re.I) for p in TERMS.get("_raw_server", {}).get("patterns", [])]


def rules(market: str, lang: str) -> list[dict]:
    t = TERMS[MARKETS[market.lower()]]  # (the "_raw_server" key is not a market)
    return t.get(lang, []) + t.get("*", [])


def texts(root: ET.Element) -> list[str]:
    out = []
    for n in root.iter("node"):
        for k in ("text", "content-desc"):
            v = (n.get(k) or "").strip()
            if v:
                out.append(v)
    return out


def check_texts(strings: list[str], market: str, lang: str) -> list[dict]:
    found, seen = [], set()
    for s in strings:
        for r in rules(market, lang):
            if re.search(r["pattern"], s, re.I):
                key = (r["term"], s)
                if key not in seen:
                    seen.add(key)
                    found.append({"rule": "market-wording", "market": market.upper(), "term": r["term"], "use": r["use"], "text": s[:80]})
    for s in strings:  # R59F: a raw server or network message, on any screen in any language
        for rx in RAW_SERVER:
            if rx.search(s) and ("raw-server", s) not in seen:
                seen.add(("raw-server", s))
                found.append({"rule": "raw-server-string", "market": market.upper(), "term": rx.pattern, "use": "translated copy only", "text": s[:80]})
    return found


def check(root: ET.Element, market: str, lang: str) -> list[dict]:
    return check_texts(texts(root), market, lang)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("dump")
    p.add_argument("--market", required=True, choices=list(MARKETS))
    p.add_argument("--lang", default="en")
    a = p.parse_args()
    f = check(ET.parse(a.dump).getroot(), a.market, a.lang)
    print(json.dumps(f, ensure_ascii=False, indent=1))
    sys.exit(1 if f else 0)


if __name__ == "__main__":
    main()
