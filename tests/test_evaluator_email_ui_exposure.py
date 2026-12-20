import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class EvaluatorEmailUiExposureTests(unittest.TestCase):
    """The public UI must not render evaluator email addresses.

    API-side masking is handled separately; these checks pin the display
    layer so a raw evaluator value cannot slip back into the DOM.
    """

    @classmethod
    def setUpClass(cls):
        cls.js = _read(os.path.join("static", "js", "politicianDetail.js"))
        cls.template = _read(os.path.join("templates", "politician_detail.html"))

    def test_display_label_masks_email_like_values(self):
        self.assertIn("function evaluatorDisplayLabel(value)", self.js)
        self.assertIn('if (raw.includes("@")) return "평가자";', self.js)

    def test_tooltip_and_summary_use_display_label(self):
        self.assertIn("evaluatorDisplayLabel(node?.progress_evaluator)", self.js)
        self.assertIn(
            "evaluatorDisplayLabel((latest || node)?.evaluator || node?.progress_evaluator)",
            self.js,
        )
        self.assertNotIn("평가 ${evaluator}`", self.js.replace("evaluatorDisplayLabel", ""))

    def test_dom_does_not_embed_raw_evaluator(self):
        self.assertIn('data-current-evaluator=""', self.js)
        self.assertNotIn("data-current-evaluator=\"${escapeHtml(node?.progress_evaluator", self.js)

    def test_editor_input_never_shows_email(self):
        self.assertNotIn("progressEditorEvaluatorInput.value = sessionEmail();", self.js)
        self.assertNotIn("sessionEmail() || currentEvaluator", self.js)
        self.assertIn("평가자 (로그인 계정)", self.js)
        self.assertNotIn("로그인한 Gmail 계정", self.template)


if __name__ == "__main__":
    unittest.main()
