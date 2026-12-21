"""Run: python -m unittest discover tests

Offline checks for the price-trend lookup and the listing parser.
"""
import os
import tempfile
import unittest
from datetime import date, timedelta

from test_settings import load

m = load()


def _trends(entries, today, price="1.000.000"):
    history = {"https://shop.example/item": entries}
    item = {"name": "Item", "price": price, "product_url": "https://shop.example/item"}
    m.update_history_and_get_trends(history, "shop", "ram", [item], today)
    return item["trend"]


def _days(today, *days_ago, price=500000):
    return [{"date": (today - timedelta(days=d)).isoformat(), "price": price} for d in sorted(days_ago, reverse=True)]


class Trends(unittest.TestCase):
    def test_gap_in_history_gives_no_trend(self):
        # Same shape as tech-price-state on 2026-10-10: daily points up to
        # 08-20, nothing until 10-07. Both "7 ngày" and "1 tháng" used to
        # fall back to 08-20 and show the same figure.
        today = date(2026, 10, 10)
        entries = []
        d = date(2026, 7, 21)
        while d <= date(2026, 8, 20):
            entries.append({"date": d.isoformat(), "price": 500000})
            d += timedelta(days=1)
        for day in (7, 8, 9):
            entries.append({"date": f"2026-10-0{day}", "price": 900000})
        trend = _trends(entries, today)
        self.assertNotIn("7 ngày", trend)
        self.assertNotIn("1 tháng", trend)
        self.assertNotIn("6 tháng", trend)
        self.assertNotIn("1 năm", trend)

    def test_uses_closest_point_within_tolerance(self):
        today = date(2026, 10, 10)
        entries = _days(today, 9, price=500000) + _days(today, 6, price=800000)
        # 6 days ago is closer to the 7-day target than 9 days ago.
        self.assertEqual(_trends(entries, today)["7 ngày"], 25.0)

    def test_tie_prefers_the_earlier_point(self):
        today = date(2026, 10, 10)
        entries = _days(today, 9, price=500000) + _days(today, 5, price=800000)
        self.assertEqual(_trends(entries, today)["7 ngày"], 100.0)

    def test_point_outside_tolerance_is_ignored(self):
        today = date(2026, 10, 10)
        self.assertEqual(_trends(_days(today, 10), today)["7 ngày"], 100.0)
        self.assertNotIn("7 ngày", _trends(_days(today, 11), today))
        self.assertNotIn("7 ngày", _trends(_days(today, 3), today))

    def test_each_window_uses_its_own_point(self):
        today = date(2026, 10, 10)
        entries = (
            _days(today, 365, price=250000) + _days(today, 180, price=400000)
            + _days(today, 30, price=500000) + _days(today, 7, price=800000)
        )
        self.assertEqual(
            _trends(entries, today),
            {"7 ngày": 25.0, "1 tháng": 100.0, "6 tháng": 150.0, "1 năm": 300.0},
        )

    def test_windows_never_overlap(self):
        ranges = sorted(
            (days - m.TREND_MATCH_TOLERANCE_DAYS[label], days + m.TREND_MATCH_TOLERANCE_DAYS[label])
            for label, days in m.TREND_WINDOWS
        )
        self.assertGreater(ranges[0][0], 0)
        for (_, hi), (lo, _) in zip(ranges, ranges[1:]):
            self.assertLess(hi, lo)
        self.assertLessEqual(ranges[-1][1], m.HISTORY_MAX_AGE_DAYS)


def _page(*cards):
    return "<html><body>" + "".join(cards) + "</body></html>"


class ParseListing(unittest.TestCase):
    def test_spec_bullet_is_not_a_product(self):
        # An Phát-style card: name link, spec bullets, then the price. The
        # last bullet used to be listed as a "Laptop" named "Ổ cứng: ...".
        html = _page(
            "<div><a href='/laptop-dell-inspiron-3530.html'>Laptop Dell Inspiron 15 3530 i5-1334U 16GB 512GB</a>"
            "<ul><li>CPU: Intel Core i5-1334U</li><li>RAM: 16GB DDR4 3200MHz</li>"
            "<li>Ổ cứng: 512GB PCIe® 4.0 NVMe™ M.2 SSD</li></ul><span>83.990.000 ₫</span></div>"
        )
        items = m.parse_listing(html, base_url="https://www.anphatpc.com.vn/laptop.html")
        self.assertEqual([(i["name"], i["price"]) for i in items],
                         [("Laptop Dell Inspiron 15 3530 i5-1334U 16GB 512GB", "83.990.000")])
        self.assertEqual(items[0]["product_url"], "https://www.anphatpc.com.vn/laptop-dell-inspiron-3530.html")

    def test_hacom_card_layout_2026_12(self):
        # HACOM's card as of December 2026: image alt and an <h3> both carry
        # the name, the price digits and the "đ" are separate elements, then
        # the crossed-out price and the discount badge.
        def card(slug, name, price, old, pct, sku):
            return (
                f"<div><a href='/{slug}'><img alt='{name}' src='/{slug}.jpg'></a>"
                f"<a href='/{slug}'><h3>{name}</h3></a>"
                f"<a href='/{slug}'><div><span>{price}</span><span>đ</span>"
                f"<button>Mã: {sku}</button></div><div><span>{old}đ</span><span>-{pct}%</span></div></a>"
                "<span>Sẵn hàng</span></div>"
            )
        html = _page(
            card("ram-kingston-8gb", "Ram Laptop Kingston (KVR32S22S6/8) 8GB (1x8GB) DDR4 3200MHz",
                 "2.089.000", "2.999.000", 30, "RAKT0273"),
            card("ram-lexar-16gb", "RAM Laptop LEXAR (LD5S16G56C46ST-BGS) 16GB (1x16GB) DDR5 5600MHz",
                 "6.890.000", "7.990.000", 14, "RALX0017"),
        )
        items = m.parse_listing(html, base_url="https://hacom.vn/ram-laptop")
        self.assertEqual(
            [(i["name"], i["price"], i["old_price"]) for i in items],
            [("Ram Laptop Kingston (KVR32S22S6/8) 8GB (1x8GB) DDR4 3200MHz", "2.089.000", "2.999.000"),
             ("RAM Laptop LEXAR (LD5S16G56C46ST-BGS) 16GB (1x16GB) DDR5 5600MHz", "6.890.000", "7.990.000")],
        )
        self.assertEqual(items[0]["product_url"], "https://hacom.vn/ram-kingston-8gb")

    def test_hacom_check_page_is_recognised(self):
        text = ("Chờ một chút... Kiểm tra bảo mật Đang kiểm tra kết nối của bạn "
                "Để bảo vệ tài khoản và đơn hàng của bạn, HACOM cần xác nhận bạn là người dùng thật.")
        pattern = m.CHALLENGE_TEXT_JS_RE.strip("/").rsplit("/", 1)[0]
        self.assertRegex(text.lower(), pattern)
        self.assertNotRegex("ram laptop tìm thấy 42 kết quả", pattern)

    def test_spec_label_names_rejected(self):
        for name in (
            "Ổ cứng: 512GB PCIe® 4.0 NVMe™ M.2 SSD",
            "Kích thước : 3.5 inch xxxxxxxxxx",
            "- Kích thước: 3.5Inch xxxxxxxxxxx",
            "Kết nối : SATA 3 6.0Gb/s xxxxxx",
            "Phân giải điểm ảnh: FHD (1920x1080)",
            "Mật độ phân giải: 4K - UHD - 3840 x 2160",
            "Màn hình: 15.6 inch FHD IPS 144Hz",
            "Card đồ họa: NVIDIA RTX 4050 6GB",
            "VGA: NVIDIA GeForce RTX 4060 8GB",
            "Pin: 4 Cell 70Wh xxxxxxxxxxxx",
        ):
            with self.subTest(name=name):
                html = _page(f"<div><a href='/p'>{name}</a><span>1.990.000 ₫</span></div>")
                self.assertEqual(m.parse_listing(html, base_url="https://shop.example/"), [])
                self.assertTrue(m.SPEC_LABEL_RE.match(name))

    def test_line_without_product_link_is_not_a_product(self):
        html = _page(
            "<div><a href='/gia-treo-man-hinh'><img alt='' src='/a.jpg'></a>"
            "<p>Chịu được tới 45.5kgs / TV màn hình phẳng (32 - 75 Inches)</p><span>1.250.000 ₫</span></div>",
            "<div><a href='/man-hinh-lg-27'>Màn hình LG 27GP850-B 27 inch 2K Nano IPS 180Hz</a>"
            "<span>8.990.000 ₫</span></div>",
        )
        items = m.parse_listing(html, base_url="https://shop.example/")
        self.assertEqual([i["name"] for i in items], ["Màn hình LG 27GP850-B 27 inch 2K Nano IPS 180Hz"])

    def test_real_names_starting_with_label_words_kept(self):
        names = [
            "RAM Laptop Acer SD100 8GB DDR4 3200MHz 1.2v SD100-8GB-3200-1R8",
            "Màn hình MSI PRO MP225 E12VL VA 21.45 inch FHD 120Hz",
            "Card màn hình Gigabyte RTX 5070 WINDFORCE OC SFF 12G GDDR7 (GV-N5070WF3OC-12GD)",
            "Ổ cứng HDD WD Ultrastar DC HA340 8TB 3.5 inch, 7200RPM, SATA, 256MB Cache (WUS721208BLE6L4)",
            "VGA ARKTEK GTX 1660 Super 6GB GDDR6",
            "Laptop Lenovo V14 G5 IRL 83HD0062VA (i5-13420H, Intel Graphics, RAM 16GB DDR5, SSD 512GB, 14 Inch IPS FHD 60Hz, NoOS)",
        ]
        html = _page(*(
            f"<div><a href='/p{n}'><img alt='{name}' src='/i{n}.jpg'></a><span>{n + 1}.000.000 ₫</span></div>"
            for n, name in enumerate(names)
        ))
        self.assertEqual([i["name"] for i in m.parse_listing(html, base_url="https://shop.example/")], names)


if __name__ == "__main__":
    unittest.main()


class CategoryCountReport(unittest.TestCase):
    def test_short_categories_are_reported_and_saved(self):
        cat = lambda site, key, label: {  # noqa: E731
            "site": site, "site_label": site.upper(), "key": key, "label": label,
            "url": f"https://example.com/{key}",
        }
        results = [
            (cat("gearvn", "hdd", "HDD"), [{"name": "a"}], False, "<html>hdd page</html>"),
            (cat("memoryzone", "ssd", "SSD"), [{"name": str(i)} for i in range(20)], False, "<html>ok</html>"),
            (cat("hacom", "ram", "RAM Laptop"), [], True, None),
        ]
        with tempfile.TemporaryDirectory() as d:
            summary = os.path.join(d, "summary.md")
            debug = os.path.join(d, "debug-html")
            short = m.report_category_counts(results, summary_path=summary, debug_dir=debug, threshold=12)
            self.assertEqual(short, [("GEARVN", "HDD", 1), ("HACOM", "RAM Laptop", 0)])
            self.assertEqual(os.listdir(debug), ["gearvn-hdd.html"])
            with open(os.path.join(debug, "gearvn-hdd.html"), encoding="utf-8") as f:
                saved = f.read()
            self.assertIn("parsed items: 1", saved)
            self.assertIn("hdd page", saved)
            with open(summary, encoding="utf-8") as f:
                table = f.read()
            self.assertIn("| GEARVN | HDD | 1 | short |", table)
            self.assertIn("| MEMORYZONE | SSD | 20 |  |", table)
            self.assertIn("| HACOM | RAM Laptop | 0 | error |", table)


class StructuredListing(unittest.TestCase):
    def test_jsonld_itemlist(self):
        html = """<html><head><script type="application/ld+json">
        {"@context":"https://schema.org","@type":"ItemList","itemListElement":[
          {"@type":"ListItem","position":1,"item":{"@type":"Product","name":"HDD WD Blue 2TB 3.5 inch 7200RPM",
            "url":"/products/hdd-wd-blue-2tb","image":["/img/a.jpg"],
            "offers":{"@type":"Offer","price":"1650000","priceCurrency":"VND"}}},
          {"@type":"ListItem","position":2,"item":{"@type":"Product","name":"HDD Seagate 4TB",
            "url":"/products/hdd-seagate-4tb","offers":[{"@type":"AggregateOffer","lowPrice":2890000,"highPrice":3190000}]}}
        ]}</script></head><body></body></html>"""
        items = m.parse_structured_listing(html, base_url="https://gearvn.com/collections/hdd")
        self.assertEqual([i["price"] for i in items], ["1.650.000", "2.890.000"])
        self.assertEqual(items[0]["product_url"], "https://gearvn.com/products/hdd-wd-blue-2tb")
        self.assertEqual(items[0]["image_url"], "https://gearvn.com/img/a.jpg")
        self.assertEqual(items[1]["old_price"], "3.190.000")

    def test_microdata(self):
        html = """<div itemscope itemtype="http://schema.org/Product">
          <a itemprop="url" href="/ram-laptop-kingston-8gb"><span itemprop="name">RAM Laptop Kingston 8GB DDR4 3200MHz</span></a>
          <span itemprop="price" content="1290000">1.290.000₫</span></div>
          <div itemscope itemtype="https://schema.org/Product"><span itemprop="name">No price item</span></div>"""
        items = m.parse_structured_listing(html, base_url="https://memoryzone.com.vn/ram-laptop")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["price"], "1.290.000")
        self.assertEqual(items[0]["product_url"], "https://memoryzone.com.vn/ram-laptop-kingston-8gb")

    def test_page_without_structured_data(self):
        self.assertEqual(m.parse_structured_listing("<html><body><p>1.000.000đ</p></body></html>"), [])


GEARVN_CARDS = """
<div data-testid="catalog-product-grid">
 <a href="/products/wd-hdd-4tb-blue-5400rpm"><div><img alt="Ổ Cứng HDD WD 4TB Blue" src="https://product.hstatic.net/wd4tb.png"></div>
  <div data-slot="product-card-content"><div><div><p>Ổ Cứng HDD WD 4TB Blue</p></div>
   <div data-slot="product-specs"><span><span>256 MB</span></span><span><span>4 TB</span></span>
    <span><span>Sata 3 (3.5inch)</span></span><span><span>SATA III</span></span><span><span>3.5 inch</span></span></div></div>
   <div><div><span>5.890.000đ</span><span>-3%</span></div><span>5.690.000đ</span>
    <span aria-hidden="true" data-slot="product-promotion"></span></div></div>
  <div><button type="button">Thêm vào so sánh</button></div></a>
 <a href="/products/wd-hdd-2tb-black"><div><img alt="Ổ Cứng HDD WD 2TB Black" src="https://product.hstatic.net/wd2tb.png"></div>
  <div data-slot="product-card-content"><div><div><p>Ổ Cứng HDD WD 2TB Black</p></div>
   <div data-slot="product-specs"><span><span>2 TB</span></span></div></div>
   <div><span>Liên hệ tư vấn</span></div></div></a>
 <a href="/products/nguon-fsp-650w"><div><img alt="Nguồn FSP 650W" src="https://product.hstatic.net/fsp.png"></div>
  <div data-slot="product-card-content"><div><div><p>Nguồn máy tính FSP VIC WD 650W - 80 Plus</p></div></div>
   <div><div><span>1.090.000đ</span></div><span>990.000đ</span>
    <span data-slot="product-promotion">Quà tặng 150.000đ</span></div></div></a>
</div>"""


class ProductCards(unittest.TestCase):
    def test_gearvn_cards(self):
        items = m.parse_product_cards(GEARVN_CARDS, base_url="https://gearvn.com/collections/hdd-o-cung-pc")
        self.assertEqual([i["name"] for i in items], ["Ổ Cứng HDD WD 4TB Blue", "Nguồn máy tính FSP VIC WD 650W - 80 Plus"])
        self.assertEqual((items[0]["price"], items[0]["old_price"]), ("5.690.000", "5.890.000"))
        self.assertEqual((items[1]["price"], items[1]["old_price"]), ("990.000", "1.090.000"))
        self.assertEqual(items[0]["product_url"], "https://gearvn.com/products/wd-hdd-4tb-blue-5400rpm")
        self.assertEqual(items[0]["image_url"], "https://product.hstatic.net/wd4tb.png")

    def test_text_parse_loses_these_cards(self):
        # Why the card reader exists: the spec chips stop the text parse.
        self.assertLess(len(m.parse_listing(GEARVN_CARDS, base_url="https://gearvn.com/x")), 2)

    def test_page_without_cards(self):
        self.assertEqual(m.parse_product_cards("<html><body><a href='/p'>RAM 8GB</a> 1.000.000đ</body></html>"), [])

    def test_amd_a_series_chipsets(self):
        self.assertEqual(m.extract_mainboard_specs("Bo Mạch Chủ Gigabyte A520M-K V2")["Chipset"], "A520M")
        self.assertEqual(m.extract_mainboard_specs("Bo mạch chủ MSI PRO A620AM-B EVO (DDR5)")["Chipset"], "A620AM")
        self.assertEqual(m.extract_mainboard_specs("Bo mạch chủ ASUS PRIME B760M-K (DDR5)")["Chipset"], "B760M")
