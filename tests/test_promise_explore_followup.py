import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class PromiseExploreFollowupTests(unittest.TestCase):
    """Explore follow-up fixes from the 2026-12-21 live check.

    - Home topic entry (?topic=) clears leftover filters so the home
      count matches the list result (back/forward keeps restore).
    - Client-side "더보기" paging beyond the first 10 rows.
    - Score display keeps two decimals so it never contradicts the
      status band (2.96 must not read as 3/5점 in the 2~3 band).
    - Topic counts can overlap; home shows every topic group the
      dropdown offers instead of a top-8 cut.
    - The filter-reset notice disappears on the next interaction.
    - Candidate/election filters only list pledge-bearing targets.
    """

    @classmethod
    def setUpClass(cls):
        cls.promises = _read(os.path.join("templates", "promises.html"))
        cls.index = _read(os.path.join("templates", "index.html"))
        cls.browse_js = _read(os.path.join("static", "js", "browse.js"))
        cls.browse_css = _read(os.path.join("static", "css", "browse.css"))
        cls.home_js = _read(os.path.join("static", "js", "home.js"))

    def test_topic_entry_clears_other_filters(self):
        self.assertIn('navType !== "back_forward"', self.browse_js)
        self.assertIn("category.value = topicParam", self.browse_js)
        # Leftover filters are cleared on a fresh topic entry.
        self.assertIn('if (election) election.value = "";', self.browse_js)
        self.assertIn('if (status) status.value = "";', self.browse_js)

    def test_more_button_paging(self):
        self.assertIn('id="promiseMoreBtn"', self.promises)
        self.assertIn("PROMISE_PAGE_SIZE = 10", self.browse_js)
        self.assertIn("promiseVisibleCount += PROMISE_PAGE_SIZE", self.browse_js)
        # Filter/sort changes restart paging at the first page.
        self.assertIn("renderFiltered(true)", self.browse_js)
        self.assertIn("남은 공약 ${remaining}개", self.browse_js)
        self.assertIn(".promise-more-button", self.browse_css)

    def test_score_display_two_decimals(self):
        self.assertIn("n.toFixed(2)", self.browse_js)
        self.assertNotIn("n.toFixed(1)", self.browse_js)

    def test_topic_overlap_explained_and_home_shows_all_topics(self):
        self.assertIn("여러 주제에 함께 셀 수 있어", self.promises)
        self.assertIn("여러 주제에 함께 셀 수 있어", self.index)
        # No top-8 cut: home topics match the explore dropdown set.
        self.assertNotIn(".slice(0, 8)", self.home_js)

    def test_reset_notice_clears_on_next_interaction(self):
        self.assertIn("function clearBrowseMessage()", self.browse_js)
        self.assertIn("clearBrowseMessage();", self.browse_js)

    def test_filter_scope_explained(self):
        self.assertIn("등록된 공약이 있는 대상만 표시", self.promises)

    def test_static_asset_versions_bumped(self):
        self.assertIn("css/browse.css', v='20261221r7'", self.promises)
        self.assertIn("js/browse.js', v='20261222r12'", self.promises)
        self.assertIn("js/home.js', v='20261221r4'", self.index)


if __name__ == "__main__":
    unittest.main()
