import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class ProgressPublicPageTests(unittest.TestCase):
    """The progress page must show real content to everyone.

    /api/progress-overview is already public (admin only adds hidden
    pledges), but the template used to lock the whole overview behind
    is_admin_user, so the home "이행현황 보기" button led to an empty
    "준비 중" page.
    """

    @classmethod
    def setUpClass(cls):
        cls.tpl = _read(os.path.join("templates", "progress.html"))
        cls.js = _read(os.path.join("static", "js", "progress-admin.js"))
        cls.hall = _read(os.path.join("templates", "hall_of_fame.html"))
        cls.layout = _read(os.path.join("templates", "layout.html"))

    def test_progress_overview_not_admin_gated(self):
        self.assertNotIn("is_admin_user", self.tpl)
        self.assertNotIn("이행현황 준비 중", self.tpl)
        self.assertIn('id="overviewList"', self.tpl)
        self.assertIn("js/progress-admin.js", self.tpl)

    def test_progress_sort_and_summary_controls(self):
        self.assertIn('id="overviewSort"', self.tpl)
        self.assertIn('id="overviewSummary"', self.tpl)
        self.assertIn("overviewSort", self.js)
        self.assertIn("평가 항목", self.js)

    def test_progress_score_scale_and_detail_label(self):
        self.assertIn("/5점", self.js)
        self.assertIn('"상세 보기"', self.js)
        self.assertNotIn("상세에서 평가 입력", self.js)

    def test_hall_of_fame_sets_expectations_and_links_onward(self):
        self.assertIn("준비 중", self.hall)
        self.assertIn('href="/progress"', self.hall)
        self.assertIn("명예의 전당 (준비 중)", self.layout)

    def test_static_asset_versions_bumped(self):
        # 1-year immutable cache: changed js needs a fresh ?v= value.
        self.assertIn("css/progress.css', v='20261221r5'", self.tpl)
        self.assertIn("js/progress-admin.js', v='20261221r5'", self.tpl)


if __name__ == "__main__":
    unittest.main()
