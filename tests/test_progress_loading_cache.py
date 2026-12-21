import os
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8-sig") as f:
        return f.read()


class ProgressLoadingCacheTest(unittest.TestCase):
    """Progress page loading mitigation.

    /api/progress-overview can take 17-21s on a server cache miss
    (25-30 sequential Supabase round trips) vs ~0.53s on a hit. The
    server-side fix is the data/API owner's area; the UI mitigates with
    the same sessionStorage stale-while-revalidate pattern as the
    politician list, nav-intent prefetch, an immediate fetch (no
    DOMContentLoaded wait), and skeleton cards.
    """

    @classmethod
    def setUpClass(cls):
        cls.js = _read("static", "js", "progress-admin.js")
        cls.prefetch = _read("static", "js", "list-prefetch.js")
        cls.css = _read("static", "css", "progress.css")
        cls.tpl = _read("templates", "progress.html")
        cls.layout = _read("templates", "layout.html")

    def test_session_cache_like_politician_list(self):
        self.assertIn(
            'OVERVIEW_CACHE_KEY = "progress_overview_cache_v20261221"', self.js
        )
        self.assertIn("OVERVIEW_CACHE_TTL_MS = 90 * 1000", self.js)
        self.assertIn("OVERVIEW_CACHE_STALE_MS = 10 * 60 * 1000", self.js)
        self.assertIn("function readOverviewCache", self.js)
        self.assertIn("function writeOverviewCache", self.js)
        self.assertIn("sessionStorage.getItem(OVERVIEW_CACHE_KEY)", self.js)
        self.assertIn("sessionStorage.setItem(OVERVIEW_CACHE_KEY", self.js)

    def test_stale_while_revalidate_and_fallbacks(self):
        # Cache paints first; stale cache still revalidates in background,
        # fresh cache (e.g. prefetch-warmed) skips the network.
        self.assertIn(
            "const cached = forceNetwork ? null : readOverviewCache();", self.js
        )
        self.assertIn("overviewRows = cached.rows;", self.js)
        self.assertIn("if (cached.isFresh)", self.js)
        # Manual refresh bypasses the cache.
        self.assertIn(
            'refreshBtn?.addEventListener("click", () => loadOverview(true));',
            self.js,
        )
        # A failed background refresh keeps the cached list visible.
        self.assertIn("저장된 이행현황을 표시 중입니다", self.js)
        # Expired / malformed cache falls back to skeleton + network.
        self.assertIn("age > OVERVIEW_CACHE_STALE_MS", self.js)
        self.assertIn("if (!Array.isArray(parsed?.rows)) return null;", self.js)
        self.assertIn("renderOverviewSkeleton();", self.js)
        # Partial (warning) payloads never overwrite a usable cache.
        self.assertIn("if (payload.warning && cached)", self.js)
        self.assertIn("if (!payload.warning) writeOverviewCache(overviewRows);", self.js)

    def test_fetch_dedupes(self):
        self.assertIn("if (overviewFetchPromise) return overviewFetchPromise;", self.js)

    def test_immediate_fetch_without_domcontentloaded(self):
        # Script sits at the end of the body; waiting for DOMContentLoaded
        # only delays a potentially 17-21s request.
        self.assertNotIn('addEventListener("DOMContentLoaded"', self.js)
        self.assertIn('if (window.location.pathname === "/progress")', self.js)

    def test_skeleton_markup_and_styles(self):
        self.assertIn("overview-skeleton-card", self.js)
        self.assertIn(".overview-skeleton-card", self.css)
        self.assertIn("@keyframes overview-skeleton-shimmer", self.css)

    def test_nav_intent_prefetch_warms_progress_cache(self):
        self.assertIn('"/progress"', self.prefetch)
        self.assertIn("/api/progress-overview?limit=200&offset=0", self.prefetch)
        self.assertIn('"progress_overview_cache_v20261221"', self.prefetch)
        for event in ("mouseover", "focusin", "touchstart"):
            self.assertIn(f'"{event}"', self.prefetch)
        # No idle prefetch of the heavy APIs.
        self.assertNotIn("requestIdleCallback", self.prefetch)

    def test_static_asset_versions_bumped(self):
        # Versioned static assets are cached immutably for a year.
        self.assertIn("css/progress.css', v='20261221r6'", self.tpl)
        self.assertIn("js/progress-admin.js', v='20261221r7'", self.tpl)
        self.assertIn("js/list-prefetch.js', v='20261221r2'", self.layout)


if __name__ == "__main__":
    unittest.main()
