import os
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8-sig") as f:
        return f.read()


class FrontendPerceivedSpeedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = _read("static", "js", "home.js")
        cls.browse = _read("static", "js", "browse.js")
        cls.prefetch = _read("static", "js", "list-prefetch.js")
        cls.search = _read("static", "js", "site-search.js")
        cls.index = _read("templates", "index.html")
        cls.layout = _read("templates", "layout.html")
        cls.politicians = _read("templates", "politicians.html")
        cls.promises = _read("templates", "promises.html")

    def test_home_shares_politician_cache_key_with_list_pages(self):
        # A mismatched key meant menu prefetch never warmed the home.
        self.assertIn('cacheKey: "politician_list_cache_v20261222"', self.home)
        self.assertNotIn("politician_list_cache_v20261221", self.home)

    def test_promise_list_stale_while_revalidate(self):
        self.assertIn("PROMISE_CACHE_STALE_MS = 10 * 60 * 1000", self.browse)
        self.assertIn("isFresh: age <= PROMISE_CACHE_TTL_MS", self.browse)
        self.assertIn("onCachedPaint", self.browse)
        # Failed or warning refresh keeps the cached list on screen.
        self.assertIn("refreshFailed: true", self.browse)
        self.assertIn("저장된 공약 목록을 표시 중입니다", self.browse)

    def test_intent_prefetch_covers_home_and_uses_compact_promises(self):
        self.assertIn('"/": [', self.prefetch)
        self.assertIn('api: "/api/promises?fields=compact"', self.prefetch)
        self.assertNotIn('api: "/api/promises",', self.prefetch)
        # Still intent-only: no idle prefetch of the heavy list APIs.
        self.assertIn('addEventListener("mouseover"', self.prefetch)
        self.assertNotIn("requestIdleCallback", self.prefetch)

    def test_site_search_reuses_session_caches(self):
        self.assertNotIn('"politician_list_cache_v20261222"', self.search)
        self.assertNotIn('"promise_cards_cache_v20261222"', self.search)
        self.assertIn('"site_search_politicians_v20261231"', self.search)
        self.assertIn('"site_search_promises_v20261231"', self.search)
        self.assertIn("overviewVisibility", self.search)
        self.assertIn("readSessionCache", self.search)
        self.assertIn("writeSessionCache", self.search)

    def test_changed_static_assets_bumped(self):
        self.assertIn("js/home.js', v='20261229r4'", self.index)
        self.assertIn("js/browse.js', v='20261228r2'", self.politicians)
        self.assertIn("js/browse.js', v='20261228r2'", self.promises)
        self.assertIn("js/site-search.js', v='20261228r1'", self.layout)
        self.assertIn("js/list-prefetch.js', v='20261228r1'", self.layout)


if __name__ == "__main__":
    unittest.main()
