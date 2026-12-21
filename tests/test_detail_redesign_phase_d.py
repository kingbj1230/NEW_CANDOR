import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


class DetailRedesignPhaseDTest(unittest.TestCase):
    """Redesign phase D: article-style pledge detail.

    Pickle review constraints: score box is "세부 항목별 점수" with the
    법률소비자연맹 single-score-per-item average wording (never
    "3항목 평균"), no timeline (DB has no timeline table) so sources
    render as a 출처·평가 근거 list, and office/district slots only
    appear when data exists (국회의원 expansion).
    """

    @classmethod
    def setUpClass(cls):
        cls.js = _read("static", "js", "politicianDetail.js")
        cls.css = _read("static", "css", "browse.css")
        cls.tpl = _read("templates", "politician_detail.html")

    def test_score_box_wording(self):
        self.assertIn("세부 항목별 점수", self.js)
        self.assertIn("법률소비자연맹 방식의 0~5점 단일 점수를 세부 이행항목별로 매긴 평균", self.js)
        self.assertNotIn("3항목 평균", self.js)
        self.assertNotIn("3항목 평균", self.tpl)

    def test_article_layout_and_score_box(self):
        self.assertIn("pledge-article-grid", self.js)
        self.assertIn("renderScoreSummaryBox", self.js)
        self.assertIn(".politician-page .pledge-article-grid", self.css)
        self.assertIn(".politician-page .pledge-score-box", self.css)
        self.assertIn("var(--candora-font-serif", self.css)

    def test_sources_evidence_list_not_timeline(self):
        self.assertIn("출처·평가 근거", self.js)
        self.assertIn("타임라인 테이블이 DB에 없어", self.js)

    def test_office_district_slots_hidden_without_data(self):
        self.assertIn("officeLabelFromElectionType", self.js)
        self.assertIn("districtSlotLabel", self.js)
        self.assertIn("국회의원", self.js)
        self.assertIn("비례대표", self.js)

    def test_existing_flows_preserved(self):
        # Card click target expansion, modal, unevaluated label, and
        # evaluator email masking must survive the redesign.
        self.assertIn("isTargetPledge", self.js)
        self.assertIn("open-progress-detail", self.js)
        self.assertIn("evaluatorDisplayLabel", self.js)
        self.assertIn("미평가", self.js)

    def test_static_versions_bumped(self):
        self.assertIn("css/browse.css', v='20261221r6'", self.tpl)
        self.assertIn("js/politicianDetail.js', v='20261221r4'", self.tpl)


if __name__ == "__main__":
    unittest.main()
