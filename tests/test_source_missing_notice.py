import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class SourceMissingNoticeTests(unittest.TestCase):
    """Evaluated pledges without sources must show a visible caution.

    Older evaluations may have no source (or a title only). The detail
    modal used to show a muted grey line that was easy to miss, and it
    looked the same as the not-yet-evaluated state.
    """

    @classmethod
    def setUpClass(cls):
        cls.js = _read(os.path.join("static", "js", "politicianDetail.js"))
        cls.css = _read(os.path.join("static", "css", "browse.css"))
        cls.detail_tpl = _read(os.path.join("templates", "politician_detail.html"))

    def test_evaluated_without_source_shows_caution(self):
        self.assertIn("progress-detail-source-missing", self.js)
        self.assertIn("등록된 출처가 없습니다. 이 평가는 근거 출처 없이", self.js)
        # caution only when an evaluation actually exists
        self.assertIn("if (isEvaluationCompleted(node))", self.js)

    def test_unevaluated_state_is_distinct_and_neutral(self):
        self.assertIn("아직 평가가 없어 연결된 출처도 없습니다.", self.js)

    def test_title_only_source_marks_missing_link(self):
        # detail modal + pledge-level source list
        self.assertGreaterEqual(self.js.count("(원문 링크 없음)"), 2)
        self.assertIn("source-no-link", self.css)

    def test_source_with_url_stays_clickable(self):
        self.assertIn('target="_blank" rel="noopener noreferrer"', self.js)

    def test_pledge_sources_empty_state_is_visible(self):
        self.assertIn("출처·평가 근거 (없음)", self.js)
        self.assertIn("pledge-sources-empty is-missing", self.js)
        self.assertIn(".pledge-sources-empty.is-missing", self.css)

    def test_caution_style_exists(self):
        self.assertIn(".progress-detail-source-missing {", self.css)

    def test_static_asset_versions_bumped(self):
        # 1-year immutable cache: changed css/js need a fresh ?v= value.
        self.assertIn("css/browse.css', v='20261221r7'", self.detail_tpl)
        self.assertIn("js/politicianDetail.js', v='20261221r4'", self.detail_tpl)
        for page in ("politicians.html", "promises.html"):
            tpl = _read(os.path.join("templates", page))
            self.assertIn("css/browse.css', v='20261221r7'", tpl)


if __name__ == "__main__":
    unittest.main()
