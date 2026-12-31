"""2026-12-31 hotfix: home ranking rows (scored + unscored 윤보선 row) underline.

The ranking rows are anchors (`<a class="rank-row">`) and v3.css did not reset
the browser default link decoration, so every text line (name, meta, sample,
미평가) rendered underlined. The fix adds `text-decoration:none` to `.rank-row`
and keeps the existing subtle hover background identical for scored rows and
unscored rows.
"""
import os
import unittest


def _read(*parts):
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(base, *parts), encoding="utf-8") as fh:
        return fh.read()


class RankRowUnderlineHotfixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v3_css = _read("static", "css", "v3.css")
        cls.layout = _read("templates", "layout.html")
        cls.home_js = _read("static", "js", "home.js")

    def test_rank_row_rule_removes_link_underline(self):
        self.assertIn("\n.rank-row{", self.v3_css)
        rule = self.v3_css.split("\n.rank-row{", 1)[1].split("}", 1)[0]
        self.assertIn("text-decoration:none", rule)
        self.assertNotIn("text-decoration:underline", rule)

    def test_rank_row_hover_state_preserved(self):
        self.assertIn(".rank-row:hover{background:#FAF9F5}", self.v3_css)

    def test_unscored_row_is_rank_row_anchor(self):
        self.assertIn("'<a class=\"rank-row\" href=\"/politicians/'", self.home_js)
        self.assertIn('<span class="rank-val"><small>미평가</small></span></a>', self.home_js)

    def test_v3_css_cache_busting_rev_bumped(self):
        self.assertIn("css/v3.css', v='20261229r4', rev='20261231v32clean2'", self.layout)


if __name__ == "__main__":
    unittest.main()
