"""Run: python -m unittest discover tests

The listing parser, run against saved copies of real shop pages
(tests/fixtures/sources/): the SSD and laptop pages of every enabled
retailer. Pages the bot renders in headless Chromium are saved as the
rendered HTML. See tests/source_samples.py.
"""
import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import source_samples  # noqa: E402
from test_settings import load  # noqa: E402

emailer = load()

# Pages loaded through this browser helper are saved as rendered HTML.
RECORDED_FUNCTIONS = ["fetch_rendered_page"]

SAMPLED_CATEGORIES = ("ssd", "laptop")
PAGES = [c for c in emailer.CATEGORIES if c["key"] in SAMPLED_CATEGORIES]

# Retailers that already gave no products when these tests were written
# (Dec 21, 2026): HACOM shows a security check to the runner. They are
# reported as warnings instead of failures; take one off once it works.
KNOWN_BROKEN = {"hacom"}


def category_page(cat):
    def check(m):
        return asyncio.run(m.fetch_category(cat["key"], cat["url"], needs_browser=cat["needs_browser"]))
    return check


# Name -> what to fetch. tools/capture_sources.py runs these live.
CHECKS = {f"{c['site']} {c['key']}": category_page(c) for c in PAGES}


class SavedSources(source_samples.SampleTestCase):
    module = emailer
    checks = CHECKS
    recorded_functions = RECORDED_FUNCTIONS

    def test_category_pages(self):
        for cat in PAGES:
            name = f"{cat['site']} {cat['key']}"
            with self.subTest(name):
                if cat["site"] in KNOWN_BROKEN:
                    try:
                        items = self.run_check(name)
                    except unittest.SkipTest:
                        raise
                    except Exception:  # noqa: BLE001
                        items = []
                    if len(items) < 3:
                        print(f"::warning::{name}: still gives no products (known broken)", file=sys.stderr)
                        self.skipTest(f"{name}: known broken")
                else:
                    items = self.run_check(name)
                self.assert_items(items)

    def assert_items(self, items):
        self.assertGreaterEqual(len(items), 3, "the page gave almost no products")
        for item in items:
            self.assertGreaterEqual(len(item["name"].strip()), 5, item)
            price = emailer._price_to_int(item["price"])
            # SSDs and laptops cost between 100 thousand and 300 million VND.
            self.assertTrue(price and 100_000 <= price <= 300_000_000, item)
        with_specs = [i for i in items if any(v != "—" for v in (i.get("specs") or {}).values())]
        self.assertGreater(len(with_specs), len(items) / 2, "most titles lost their specs")


if __name__ == "__main__":
    unittest.main()
