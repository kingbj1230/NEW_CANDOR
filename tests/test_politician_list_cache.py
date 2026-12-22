import os
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8-sig") as f:
        return f.read()


class PoliticianListCacheTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browse = _read("static", "js", "browse.js")
        cls.prefetch = _read("static", "js", "list-prefetch.js")
        cls.layout = _read("templates", "layout.html")
        cls.politicians = _read("templates", "politicians.html")
        cls.promises = _read("templates", "promises.html")

    def test_politician_session_cache_like_promise_cache(self):
        self.assertIn('POLITICIAN_CACHE_KEY = "politician_list_cache_v20261222"', self.browse)
        self.assertIn("POLITICIAN_CACHE_TTL_MS = 90 * 1000", self.browse)
        self.assertIn("function readPoliticiansCache", self.browse)
        self.assertIn("function writePoliticiansCache", self.browse)
        self.assertIn("sessionStorage.getItem(POLITICIAN_CACHE_KEY)", self.browse)
        self.assertIn("sessionStorage.setItem(POLITICIAN_CACHE_KEY", self.browse)

    def test_stale_while_revalidate_paints_cache_then_network(self):
        # Cache paints first, network refresh still runs afterwards.
        self.assertIn("const cached = forceNetwork ? null : readPoliticiansCache();", self.browse)
        self.assertIn("applyPoliticians(cached.politicians);", self.browse)
        self.assertIn("await fetchPoliticians();", self.browse)
        # Manual refresh bypasses the cache paint.
        self.assertIn('refreshBtn?.addEventListener("click", () => refresh(true));', self.browse)
        # A failed background refresh keeps the cached list visible.
        self.assertIn("저장된 정치인 목록을 표시 중입니다", self.browse)

    def test_cache_fallbacks_are_safe(self):
        # Expired / malformed cache falls back to skeleton + network.
        self.assertIn("age > POLITICIAN_CACHE_STALE_MS", self.browse)
        self.assertIn("if (!Array.isArray(parsed?.politicians)) return null;", self.browse)
        self.assertIn("renderBrowseSkeleton(\"politicianList\"", self.browse)

    def test_fetch_dedupes_and_writes_cache(self):
        self.assertIn("if (politicianFetchPromise) return politicianFetchPromise;", self.browse)
        self.assertIn("writePoliticiansCache(cachedPoliticians);", self.browse)

    def test_nav_intent_prefetch_warms_list_caches(self):
        self.assertIn("js/list-prefetch.js', v='20261221r2'", self.layout)
        self.assertIn('"/politicians"', self.prefetch)
        self.assertIn('"/promises"', self.prefetch)
        self.assertIn('"politician_list_cache_v20261222"', self.prefetch)
        self.assertIn('"promise_cards_cache_v20261222"', self.prefetch)
        for event in ("mouseover", "focusin", "touchstart"):
            self.assertIn(f'"{event}"', self.prefetch)
        # No idle prefetch of the heavy list APIs.
        self.assertNotIn("requestIdleCallback", self.prefetch)

    def test_static_asset_versions_bumped(self):
        # Versioned static assets are cached immutably for a year; changing
        # browse.js without bumping ?v= leaves visitors on the old file.
        for tpl in (self.politicians, self.promises):
            self.assertIn("js/browse.js', v='20261222r12'", tpl)


if __name__ == "__main__":
    unittest.main()
