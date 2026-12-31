import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class HomeRedesignPhaseBTests(unittest.TestCase):
    """Redesign phase B: home recomposed around live data.

    Pickle review constraints pinned here:
    - Evaluation wording is the 법률소비자연맹 single 0-5 score averaged
      over 세부 이행항목; never a "3항목 평균".
    - Ranking/numbers come from the existing APIs at runtime; no
      hard-coded scores or example figures in template/JS.
    - No recent-evaluation timeline (no such table/API); the home uses
      progress-overview aggregates instead.
    - Office sections stay separate so 국회의원 data can slot in
      without mixing rankings.
    """

    @classmethod
    def setUpClass(cls):
        cls.index = _read(os.path.join("templates", "index.html"))
        cls.home_js = _read(os.path.join("static", "js", "home.js"))
        cls.index_css = _read(os.path.join("static", "css", "index.css"))

    def test_home_leads_with_who_promised_what(self):
        self.assertIn("지금 누가 무엇을 약속했고", self.index)
        self.assertIn('id="homeMetrics"', self.index)
        for metric in ("politicians", "promises", "elections", "evaluated"):
            self.assertIn(f'data-metric="{metric}"', self.index)

    def test_evaluation_wording_matches_db_model(self):
        self.assertIn("법률소비자연맹 방식", self.index)
        self.assertIn("세부 이행항목별로 매긴 평균", self.index)
        self.assertNotIn("3항목 평균", self.index)
        self.assertNotIn("3항목 평균", self.home_js)
        self.assertIn("미평가와 0점 구분", self.index)

    def test_numbers_come_from_existing_apis_not_hardcoded(self):
        for api in ("/api/progress-overview", "/api/politicians", "/api/promises"):
            self.assertIn(api, self.home_js)
        # /api/overview does not exist yet; the home must not call it.
        self.assertNotIn('"/api/overview"', self.home_js)
        for example in ("265", "2,225", "3.485", "3.71"):
            self.assertNotIn(example, self.index)
            self.assertNotIn(example, self.home_js)

    def test_ranking_is_evaluated_winners_sorted_by_api_score(self):
        self.assertIn('String(row?.result || "") === "당선"', self.home_js)
        self.assertIn("Number(row?.evaluated_count || 0) > 0", self.home_js)
        # v3.2 — 15개 임기 → 인물 12명 묶음, 대표(최신) 임기 점수순 정렬
        self.assertIn("function groupPersons", self.home_js)
        self.assertIn("function evaluatedPersons", self.home_js)
        self.assertIn("Number(b.primary.avg_progress) - Number(a.primary.avg_progress)", self.home_js)
        self.assertIn("미평가입니다", self.home_js)

    def test_office_sections_separate_and_assembly_hidden_until_data(self):
        self.assertIn('data-office-section="대통령"', self.index)
        self.assertIn('data-office-section="국회의원"', self.index)
        self.assertIn("hidden", self.index)
        self.assertIn("isAssemblyType", self.home_js)
        self.assertIn("assemblySection.hidden = false", self.home_js)

    def test_cache_first_rendering_shared_with_list_pages(self):
        for key in (
            'overviewScope: "대통령"',
            'overviewScope: "국회의원"',
            "politician_list_cache_v20261222",
            "promise_cards_cache_v20261222",
        ):
            self.assertIn(key, self.home_js)
        self.assertIn("home-skeleton", self.index)
        self.assertIn("home-ranking-skeleton", self.index)

    def test_topic_entry_hands_keyword_to_promise_list(self):
        self.assertIn('id="homeTopics"', self.index)
        # Phase C: the topic travels via ?topic= so the list applies
        # the same predicate the home count used.
        self.assertIn('"/promises?topic="', self.home_js)

    def test_existing_home_links_and_admin_panel_kept(self):
        for href in ('href="/promises"', 'href="/politicians"', 'href="/progress"',
                     'href="/candidate"', 'href="/election"', 'href="/pledge"', 'href="/login"'):
            self.assertIn(href, self.index)

    def test_static_asset_versions_bumped(self):
        self.assertIn("css/index.css', v='20261229r1'", self.index)
        self.assertIn("js/home.js', v='20261229r4'", self.index)
        self.assertIn("var(--candora-paper,", self.index_css)
        self.assertIn("var(--candora-font-serif,", self.index_css)


if __name__ == "__main__":
    unittest.main()
