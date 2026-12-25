import os
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8-sig") as f:
        return f.read()


class PromiseListExploreToolsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browse = _read("static", "js", "browse.js")
        cls.css = _read("static", "css", "browse.css")
        cls.promises = _read("templates", "promises.html")
        cls.politicians = _read("templates", "politicians.html")
        cls.detail = _read("templates", "politician_detail.html")

    def test_sort_controls_and_default_recent(self):
        self.assertIn('id="promiseSortSelect"', self.promises)
        self.assertIn('<option value="recent" selected>최신 선거순</option>', self.promises)
        self.assertIn("function sortPromiseCards", self.browse)
        self.assertIn('sortMode === "oldest"', self.browse)
        self.assertIn('sortMode === "candidate"', self.browse)
        self.assertIn('sortMode === "title"', self.browse)
        # Default view is recent-election first, not random.
        self.assertNotIn("pickRandomPromiseCards", self.browse)
        self.assertNotIn("무작위", self.promises)

    def test_result_count_shows_total_and_matched(self):
        self.assertIn('id="promiseResultCount"', self.promises)
        self.assertIn("function updatePromiseResultCount", self.browse)
        self.assertIn("cachedPromiseCards.length", self.browse)
        self.assertIn("조건에 맞는 공약", self.browse)

    def test_filter_reset_button(self):
        self.assertIn('id="promiseFilterResetBtn"', self.promises)
        self.assertIn("필터 초기화", self.promises)
        self.assertIn('sort.value = "recent"', self.browse)
        self.assertIn("검색 조건을 초기화했습니다", self.browse)

    def test_template_summary_boilerplate_hidden(self):
        self.assertIn("function promiseSummaryText", self.browse)
        self.assertIn("분야 공약입니다", self.browse)
        self.assertIn('content ? `<p class="promise-summary">', self.browse)

    def test_static_asset_versions_bumped(self):
        # Versioned static assets are cached immutably for a year; changing
        # browse.js / browse.css without bumping ?v= leaves visitors on
        # the old files.
        self.assertIn("css/browse.css', v='20261225r1'", self.promises)
        self.assertIn("js/browse.js', v='20261222r12'", self.promises)
        self.assertIn("css/browse.css', v='20261225r1'", self.politicians)
        self.assertIn("js/browse.js', v='20261222r12'", self.politicians)
        self.assertIn("css/browse.css', v='20261225r1'", self.detail)
        self.assertIn(".promise-result-count", self.css)


if __name__ == "__main__":
    unittest.main()
