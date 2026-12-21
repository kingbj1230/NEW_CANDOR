import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class UnevaluatedLabelAndEditButtonTests(unittest.TestCase):
    """P0 #3/#4: unevaluated pledges must not read as a 0-point score,
    scores show the 5-point scale, and the evaluation edit button is
    hidden for logged-out visitors.

    Root cause of "이행률 0": Number(null) and Number("") are 0, so a
    missing progress_rate was rendered as a real zero score.
    """

    @classmethod
    def setUpClass(cls):
        cls.browse = _read(os.path.join("static", "js", "browse.js"))
        cls.detail = _read(os.path.join("static", "js", "politicianDetail.js"))

    def test_browse_missing_score_is_unevaluated(self):
        self.assertIn(
            'if (value === null || value === undefined || String(value).trim() === "") return null;',
            self.browse,
        )
        self.assertIn('if (n === null) return "미평가";', self.browse)

    def test_detail_missing_score_is_unevaluated(self):
        self.assertIn(
            'if (rateValue === null || rateValue === undefined || String(rateValue).trim() === "") return null;',
            self.detail,
        )
        self.assertIn(': "미평가";', self.detail)
        self.assertNotIn(': "대기";', self.detail)

    def test_scores_show_five_point_scale(self):
        self.assertIn("return `${text}/5점`;", self.browse)
        self.assertIn("`이행률 ${text}/5점`", self.detail)
        self.assertIn("`${formatScoreText(bar.numeric)}/5점`", self.detail)

    def test_edit_button_hidden_when_logged_out(self):
        self.assertIn(
            "progressDetailOpenEditorBtn.hidden = !canEditProgress || !isLoggedIn;",
            self.detail,
        )
        self.assertIn("canEditProgress && isLoggedIn", self.detail)

    def test_static_asset_versions_bumped_for_immutable_cache(self):
        # Versioned static assets are served with a 1-year immutable
        # cache; changing browse.js / politicianDetail.js without
        # bumping ?v= leaves returning browsers on the old files.
        promises = _read(os.path.join("templates", "promises.html"))
        politicians = _read(os.path.join("templates", "politicians.html"))
        detail_tpl = _read(os.path.join("templates", "politician_detail.html"))
        self.assertIn("js/browse.js', v='20261221r10'", promises)
        self.assertIn("js/browse.js', v='20261221r10'", politicians)
        self.assertIn("js/politicianDetail.js', v='20261221r5'", detail_tpl)


if __name__ == "__main__":
    unittest.main()
