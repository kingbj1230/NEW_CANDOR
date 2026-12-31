import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


class FinalAuditFollowupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = read("templates", "layout.html")
        cls.search_js = read("static", "js", "site-search.js")
        cls.main_css = read("static", "css", "main.css")
        cls.browse_css = read("static", "css", "browse.css")

    def test_integrated_search_in_header(self):
        self.assertIn('id="siteSearchForm"', self.layout)
        self.assertIn("정치인 · 공약 · 선거 검색", self.layout)
        self.assertIn("js/site-search.js', v='20261228r1'", self.layout)

    def test_search_uses_existing_apis_and_groups(self):
        self.assertIn("/api/politicians", self.search_js)
        self.assertIn("/api/promises?fields=compact", self.search_js)
        for group in ("정치인", "공약", "선거"):
            self.assertIn(group, self.search_js)
        # Unevaluated must not render as 0.
        self.assertIn("evaluated_count", self.search_js)
        self.assertIn("미평가", self.search_js)

    def test_og_image_png(self):
        self.assertIn("og-candora.png", self.layout)
        self.assertNotIn("og-candora.svg", self.layout)
        from services.og_image import OG_CANDORA_PNG

        self.assertEqual(OG_CANDORA_PNG[:8], b"\x89PNG\r\n\x1a\n")
        # 1200x630 PNG signature + IHDR dimensions (width/height big-endian at bytes 16..24)
        self.assertEqual(OG_CANDORA_PNG[12:16], b"IHDR")
        self.assertEqual(
            (int.from_bytes(OG_CANDORA_PNG[16:20], "big"),
             int.from_bytes(OG_CANDORA_PNG[20:24], "big")),
            (1200, 630),
        )
        # v3.2 OG uses the large summary card on every page carrying twitter:card
        self.assertIn('name="twitter:card" content="summary_large_image"', self.layout)
        for name in ("about", "contact", "privacy", "terms"):
            page = read("static", "pages", f"{name}.html")
            self.assertIn('name="twitter:card" content="summary_large_image"', page)
        self.assertIn("/og-candora.png", read("routes", "pages.py"))

    def test_politician_token_layer_and_versions(self):
        self.assertIn("politician list/detail token layer", self.browse_css)
        self.assertIn(".politician-page .politician-card", self.browse_css)
        self.assertIn("var(--candora-paper-raised", self.browse_css)
        self.assertIn(".site-search-results", self.main_css)
        for tpl in ("politicians.html", "politician_detail.html", "promises.html"):
            self.assertIn(
                "css/browse.css', v='20261225r1'", read("templates", tpl)
            )
        self.assertIn("css/main.css', v='20261222r7'", self.layout)


if __name__ == "__main__":
    unittest.main()
