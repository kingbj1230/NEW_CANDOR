"""Detail count labels: whole-tree count vs evaluation-target count.

The pledge header counts every tree node (goals, methods, leaves), while
the score box only counts leaf items under the execution-method goal.
The labels must say so, and the evaluation modal must not repeat the
unevaluated message in both the score chip and the summary line.
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class DetailCountLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail_js = (ROOT / "static/js/politicianDetail.js").read_text(encoding="utf-8")
        cls.detail_tpl = (ROOT / "templates/politician_detail.html").read_text(encoding="utf-8")

    def test_header_count_is_whole_tree(self):
        self.assertIn("전체 구성 항목 ${nodeCount}개", self.detail_js)
        self.assertNotIn("`세부 항목 ${nodeCount}개`", self.detail_js)

    def test_score_box_count_is_evaluation_targets(self):
        self.assertIn("평가 대상 ${targets.length}개 중 ${evaluated.length}개 평가", self.detail_js)
        self.assertIn("말단 항목만 대상으로", self.detail_js)
        self.assertIn("전체 구성 항목 수와 다를 수 있습니다", self.detail_js)

    def test_modal_summary_does_not_repeat_unevaluated_label(self):
        self.assertIn("progressDetailSummaryEl.hidden = summaryParts.length === 0", self.detail_js)
        self.assertNotIn(
            "summaryParts.length ? summaryParts.join(\" · \") : UNEVALUATED_LABEL",
            self.detail_js,
        )
        self.assertIn(
            '<p id="progressDetailSummary" class="progress-detail-summary" hidden></p>',
            self.detail_tpl,
        )

    def test_static_asset_version_bumped(self):
        self.assertIn("js/politicianDetail.js', v='20261225r1'", self.detail_tpl)


if __name__ == "__main__":
    unittest.main()
