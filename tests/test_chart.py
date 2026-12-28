"""The history chart: the price index, the biggest cuts, and the email image."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ram_ssd_laptop_price_emailer as bot  # noqa: E402

TODAY = date(2026, 12, 22)


def entries(*pairs, **extra):
    return [{"date": (TODAY - timedelta(days=ago)).isoformat(), "price": price, **extra} for ago, price in pairs]


def category(site="anphat", key="ssd", names=("A",)):
    return {"site": site, "site_label": "An Phát Computer (Hà Nội)", "key": key, "label": "SSD", "url": "https://x",
            "items": [{"name": n, "price": "1.000.000", "old_price": None, "product_url": n} for n in names]}


class IndexTest(unittest.TestCase):
    def test_moves_by_the_average_change_only(self):
        same = [entries((3, 100), (2, 100), (1, 100)) for _ in range(4)]
        # One product goes up 10%; a new, much dearer product must not move the index.
        index = bot.category_price_index(same + [entries((3, 100), (2, 110), (1, 110)), entries((1, 90000))], TODAY)
        self.assertEqual([round(v, 2) for _, v in index], [100.0, 101.92, 101.92])

    def test_too_few_products(self):
        self.assertEqual(bot.category_price_index([entries((2, 100), (1, 50))] * 4, TODAY), [])

    def test_misread_and_gap_are_not_moves(self):
        steps = bot._price_steps(entries((40, 100), (3, 150), (2, 15), (1, 150)), "2026-01-01")
        self.assertEqual(steps, [])


class ChartTest(unittest.TestCase):
    def test_biggest_cuts(self):
        history = {"A": entries((9, 200), (5, 150)), "B": entries((9, 100), (5, 120)), "C": entries((9, 100), (5, 10))}
        chart = bot.history_chart([category(names="ABC")], history, TODAY)
        self.assertEqual(len(chart["text"]), 1)
        self.assertIn("A (An Phát Computer): 150 đ, ▼ -25,0%", chart["text"][0])

    def test_status_page_gets_the_same_panels(self):
        history = {"A": entries((9, 200), (5, 150)), "B": entries((9, 100), (5, 120))}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(bot, "CHART_PAGE_FILE",
                                                                     os.path.join(tmp, "docs", "chart.json")):
            bot.save_page_chart([category(names="AB")], history, TODAY)
            import json
            with open(bot.CHART_PAGE_FILE, encoding="utf-8") as f:
                page = json.load(f)
        self.assertEqual([p["title"] for p in page["panels"]], ["A"])
        self.assertEqual(page["panels"][0]["change"], "▼ -25,0%")
        self.assertEqual(page["panels"][0]["tone"], "good")
        self.assertIn("giảm giá nhiều nhất", page["caption"])

    def test_dashboard_page_shows_the_chart(self):
        with open(bot.__file__, encoding="utf-8") as f:
            page_template = f.read()  # docs/index.html is written from the template in the script
        self.assertIn('<section id="history" hidden></section>', page_template)
        self.assertIn("BotChart.mount(document.getElementById('history'), {repo: 'tech-price-mailer'})", page_template)

    def test_gearvn_prices_from_the_old_reader_do_not_count(self):
        old, new = entries((9, 200), (5, 200)), entries((2, 150), (1, 150), reader=2)
        chart = bot.history_chart([category("gearvn", names=("A",))], {"A": old + new}, TODAY)
        self.assertIn("Chưa đủ lịch sử", chart["html"])

    def test_trend_skips_the_old_reader_and_tags_new_prices(self):
        item = {"name": "A", "price": "150", "product_url": "A"}
        history = {"A": entries((7, 200))}
        bot.update_history_and_get_trends(history, "gearvn", "ssd", [item], TODAY)
        self.assertEqual(item["trend"], {})
        self.assertEqual(history["A"][-1], {"date": "2026-12-22", "price": 150, "reader": 2})

    def test_short_names(self):
        self.assertEqual(bot._short_name("Màn hình Gaming ASUS XG27 (27 inch - QHD)"), "ASUS XG27")
        self.assertEqual(bot._short_name("Laptop"), "Laptop")

    def test_send_attaches_the_image(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(bot, "EMAIL_DIR", tmp):
            for name, data in (("meta.json", b'{"send": true}'), ("subject.txt", b"s"), ("body.txt", b"t"),
                               ("body.html", b'<img src="cid:pricechart">'), ("chart.png", b"\x89PNG\r\n\x1a\n")):
                with open(os.path.join(tmp, name), "wb") as f:
                    f.write(data)
            env = {"GMAIL_ADDRESS": "a@example.com", "GMAIL_APP_PASSWORD": "x", "TECH_RECIPIENT": "b@example.com"}
            with mock.patch.dict(os.environ, env), mock.patch.object(bot.botkit, "send_email") as send, \
                    contextlib.redirect_stdout(io.StringIO()):
                bot.cmd_send()
        self.assertEqual([p["Content-ID"] for p in send.call_args[0][0].walk() if p.get_content_type() == "image/png"],
                         ["<pricechart>"])


if __name__ == "__main__":
    unittest.main()
