#!/usr/bin/env python3
"""Explain why a saved category page parses to few items.

    python tools/explain_parse.py debug-html/gearvn-hdd.html [more.html ...]

For each page (as saved by the workflow's debug-html artifact) it prints:
- how many items parse_listing() and parse_structured_listing() find;
- every price on the page that no item took, with the line just before
  it and the reason that line was not accepted as a product name.
That is usually enough to see which rule in parse_listing() to change.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bs4 import BeautifulSoup  # noqa: E402

import ram_ssd_laptop_price_emailer as m  # noqa: E402


def reason(line, link):
    if m.PRICE_RE.search(line) or m.BARE_NUMBER_RE.match(line):
        return "is itself a price"
    if not 20 <= len(line) <= 150:
        return f"length {len(line)} outside 20-150"
    if line.lower().startswith(m.JUNK_NAME_PREFIXES):
        return "starts with a JUNK_NAME_PREFIXES word"
    if m.JUNK_NAME_RE.match(line):
        return "matches JUNK_NAME_RE"
    if m.SPEC_LABEL_RE.match(line):
        return "matches SPEC_LABEL_RE"
    if m.JS_SYNTAX_RE.search(line):
        return "looks like script"
    if not link:
        return "not inside a link"
    return "accepted as a name, but another line >= 10 chars sat between it and the price"


def explain(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        html = f.read()
    source = re.search(r"<!-- source: (\S+)", html)
    base_url = source.group(1) if source else ""
    items = m.parse_listing(html, max_items=1000, base_url=base_url)
    structured = m.parse_structured_listing(html, max_items=1000, base_url=base_url)
    print(f"== {path}\n   parse_listing: {len(items)} | structured data: {len(structured)}")
    taken = {it["price"] for it in items}
    lines, _imgs, links = m._extract_ordered_lines(BeautifulSoup(html, "html.parser"), base_url)
    shown = 0
    for i, line in enumerate(lines):
        prices = m.PRICE_RE.findall(line) or ([line] if m.BARE_NUMBER_RE.match(line) else [])
        if not prices or prices[0] in taken or i == 0:
            continue
        before = lines[max(0, i - 3):i]
        print(f"   price {prices[0]} not taken; lines before it:")
        for k, prev in enumerate(before, start=i - len(before)):
            print(f"      {prev[:90]!r} -> {reason(prev, links[k])}")
        shown += 1
        if shown >= 25:
            print("   (stopped after 25 prices)")
            break


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for p in sys.argv[1:]:
        explain(p)
