"""Run: python -m unittest discover tests

Notes for the emailer dashboard: a run that reads 0 items sends no email and
leaves an error; a retailer with no items at all leaves a warning.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import ram_ssd_laptop_price_emailer as emailer  # noqa: E402

ITEM = {"name": "RAM 16GB", "price": 1000000, "old_price": None, "url": "https://example.com/a"}


def cat(site, key, items):
    return ({"site": site.lower(), "site_label": site, "key": key, "label": key, "url": "https://example.com/"},
            items, False, "")


class StatusNotes(unittest.TestCase):
    def generate(self, results):
        cwd = os.getcwd()
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                with mock.patch.object(emailer, "CATEGORIES", [r[0] for r in results]), \
                        mock.patch.object(emailer, "_fetch_one_category", new=self.fake(results)), \
                        mock.patch.object(emailer, "report_category_counts", return_value=[]), \
                        mock.patch.object(emailer, "load_price_history", return_value={}), \
                        mock.patch.object(emailer, "update_history_and_get_trends"), \
                        mock.patch.object(emailer, "save_price_history"), \
                        mock.patch.object(emailer, "build_history_csv", return_value=""), \
                        mock.patch.object(emailer, "generate_price_dashboard"), \
                        mock.patch.object(emailer, "load_last_hash", return_value=None), \
                        mock.patch.object(emailer, "save_last_hash"), \
                        mock.patch.object(emailer, "build_html", return_value="<p></p>"), \
                        mock.patch.object(emailer, "build_plain_text", return_value=""), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    emailer.cmd_generate()
                with open(os.path.join(emailer.EMAIL_DIR, "meta.json")) as f:
                    meta = json.load(f)
            finally:
                os.chdir(cwd)
        return out.getvalue(), meta

    @staticmethod
    def fake(results):
        async def fetch(c, browser, semaphore):
            return next(r for r in results if r[0] is c)
        return fetch

    def test_zero_items_sends_nothing(self):
        out, meta = self.generate([cat("GEARVN", "RAM", []), cat("HACOM", "SSD", [])])
        self.assertFalse(meta["send"])
        self.assertIn("::error title=bot-status::", out)

    def test_empty_retailer_is_a_warning(self):
        out, meta = self.generate([cat("GEARVN", "RAM", [ITEM]), cat("HACOM", "SSD", [])])
        self.assertTrue(meta["send"])
        self.assertIn("::warning title=bot-status::Cửa hàng không có sản phẩm nào: HACOM.", out)


if __name__ == "__main__":
    unittest.main()
