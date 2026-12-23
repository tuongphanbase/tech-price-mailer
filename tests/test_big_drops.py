"""Run: python -m unittest discover tests

With BIG_DROPS_ONLY the bot emails only when an item got at least
BIG_DROP_PCT % cheaper than in its last email.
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


def item(name, price):
    return {"name": name, "price": price, "old_price": None, "url": f"https://example.com/{name}"}


def cat(items):
    return ({"site": "gearvn", "site_label": "GEARVN", "key": "ram", "label": "RAM", "url": "https://example.com/"},
            items, False, "")


class BigDrops(unittest.TestCase):
    def setUp(self):
        self.cwd = os.getcwd()
        self.tmp = tempfile.TemporaryDirectory()
        os.chdir(self.tmp.name)
        self.state = os.path.join(self.tmp.name, "state", "last_price.json")

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def generate(self, items):
        results = [cat(items)]

        async def fetch(c, browser, semaphore):
            return results[0]

        out = io.StringIO()
        with mock.patch.object(emailer, "CATEGORIES", [results[0][0]]), \
                mock.patch.object(emailer, "_fetch_one_category", new=fetch), \
                mock.patch.object(emailer, "report_category_counts", return_value=[]), \
                mock.patch.object(emailer, "load_price_history", return_value={}), \
                mock.patch.object(emailer, "update_history_and_get_trends"), \
                mock.patch.object(emailer, "save_price_history"), \
                mock.patch.object(emailer, "build_history_csv", return_value=""), \
                mock.patch.object(emailer, "generate_price_dashboard"), \
                mock.patch.object(emailer, "build_html", return_value="<p></p>"), \
                mock.patch.object(emailer, "build_plain_text", return_value=""), \
                mock.patch.object(emailer, "STATE_FILE", self.state), \
                mock.patch.object(emailer, "BIG_DROPS_ONLY", True), \
                mock.patch.object(emailer, "SEND_ONLY_ON_CHANGE", True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            emailer.cmd_generate()
        with open(os.path.join(emailer.EMAIL_DIR, "meta.json")) as f:
            meta = json.load(f)
        subject = None
        if meta["send"]:
            with open(os.path.join(emailer.EMAIL_DIR, "subject.txt")) as f:
                subject = f.read()
        return meta["send"], subject

    def test_first_run_saves_reference_quietly(self):
        self.assertEqual(self.generate([item("ram16", 1_000_000)]), (False, None))

    def test_small_drop_is_quiet_big_drop_emails_once(self):
        self.generate([item("ram16", 1_000_000), item("ssd1t", 2_000_000)])
        self.assertFalse(self.generate([item("ram16", 950_000), item("ssd1t", 2_100_000)])[0])
        send, subject = self.generate([item("ram16", 890_000), item("ssd1t", 2_100_000)])
        self.assertTrue(send)
        self.assertIn("1 mon giam tu 10%", subject)
        # The email moved the reference: the same price doesn't email again.
        self.assertFalse(self.generate([item("ram16", 880_000), item("ssd1t", 2_100_000)])[0])

    def test_big_drops_helper(self):
        drops = emailer.big_drops({"a": 100, "b": 100, "c": 100}, {"a": 89, "b": 95, "c": 120, "d": 1}, 10)
        self.assertEqual([(d[0], round(d[3])) for d in drops], [("a", 11)])


if __name__ == "__main__":
    unittest.main()
