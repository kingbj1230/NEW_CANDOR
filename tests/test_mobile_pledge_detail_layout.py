import os
import re
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class MobilePledgeDetailLayoutTests(unittest.TestCase):
    """Mobile pledge detail must not squeeze text into a vertical column.

    The score control used to keep a ~320px fixed width in the auto grid
    column of .level-line, leaving almost no room for the pledge text on
    phones. Long source URLs also overflowed the detail modal.
    """

    @classmethod
    def setUpClass(cls):
        cls.css = _read(os.path.join("static", "css", "browse.css"))
        match = re.search(r"@media \(max-width: 640px\) \{(.*?)\n\}\n", cls.css, re.S)
        cls.mobile = match.group(1) if match else ""

    def test_mobile_media_block_exists(self):
        self.assertTrue(self.mobile, "missing @media (max-width: 640px) block")

    def test_level_line_stacks_on_mobile(self):
        self.assertIn(".politician-page .level-line", self.mobile)
        self.assertIn("grid-template-columns: minmax(0, 1fr);", self.mobile)

    def test_score_control_flexes_on_mobile(self):
        self.assertIn(".politician-page .score-bar", self.mobile)
        self.assertIn("flex: 1 1 auto;", self.mobile)
        self.assertIn("width: 100%;", self.mobile)

    def test_level_text_can_shrink_and_wrap(self):
        self.assertIn("overflow-wrap: break-word;", self.css)

    def test_long_source_urls_wrap(self):
        # pledge sources block + progress detail modal source list
        self.assertGreaterEqual(self.css.count("overflow-wrap: anywhere;"), 4)

    def test_modal_panel_uses_border_box(self):
        self.assertRegex(
            self.css,
            r"\.progress-modal-panel \{\s+position: relative;\s+box-sizing: border-box;",
        )



    def test_static_asset_versions_bumped_for_immutable_cache(self):
        # Versioned static assets are served with a 1-year immutable cache,
        # so changing browse.css / politicianDetail.js without bumping the
        # ?v= query leaves returning browsers on the old files (PR #9/#10).
        detail = _read(os.path.join("templates", "politician_detail.html"))
        self.assertIn("css/browse.css', v='20261221r3'", detail)
        self.assertIn("js/politicianDetail.js', v='20261221r1'", detail)
        for tpl in ("politicians.html", "promises.html"):
            page = _read(os.path.join("templates", tpl))
            self.assertIn("css/browse.css', v='20261221r3'", page)

if __name__ == "__main__":
    unittest.main()
