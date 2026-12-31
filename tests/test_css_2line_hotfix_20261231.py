"""2026-12-31 CSS 2-line hotfix from the 438-check live QA (live_full_qa_20261231).

BUG-1 (desktop >=900px): the featured scorecards become a static 4-col grid, but the
mobile swipe hint (`#featuredHint` / `.h-scroll-hint`, "옆으로 넘기면 더 많은
성적표가 있어요") stayed visible. The hint must be hidden inside the >=900px media
query while the mobile base rule keeps it visible.

BUG-2 (mobile + desktop): featured scorecard cards are full-card anchors
(`<a class="pcard">`) and `.pcard` did not reset the browser default link
decoration, so every text line rendered underlined. Same residual as `.rank-row`
in PR #82. Also resets the scorecard back link (`.back-btn`) underline.

Cache-bust: v3.css rev bumped to 20261231r2 in templates/layout.html.
"""
import os
import unittest


def _read(*parts):
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(base, *parts), encoding="utf-8") as fh:
        return fh.read()


class Css2LineHotfixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v3_css = _read("static", "css", "v3.css")
        cls.layout = _read("templates", "layout.html")

    def test_pcard_rule_removes_link_underline(self):
        self.assertIn("\n.pcard{", self.v3_css)
        rule = self.v3_css.split("\n.pcard{", 1)[1].split("}", 1)[0]
        self.assertIn("text-decoration:none", rule)
        self.assertNotIn("text-decoration:underline", rule)

    def test_back_btn_rule_removes_link_underline(self):
        self.assertIn("\n.back-btn{", self.v3_css)
        rule = self.v3_css.split("\n.back-btn{", 1)[1].split("}", 1)[0]
        self.assertIn("text-decoration:none", rule)

    def test_desktop_media_query_hides_h_scroll_hint(self):
        marker = "@media (min-width:900px){"
        self.assertIn(marker, self.v3_css)
        # The horizontal-scroll block is the media query that hides .h-scroll-dots.
        block = self.v3_css.split(".h-scroll-dots{display:none}", 1)[1].split("}", 1)[0]
        self.assertIn(".h-scroll-hint{display:none}", block + "}")

    def test_mobile_hint_rule_stays_visible_outside_media_query(self):
        base_rule = self.v3_css.split("\n.h-scroll-hint{", 1)[1].split("}", 1)[0]
        self.assertIn("display:flex", base_rule)
        self.assertNotIn("display:none", base_rule)

    def test_hint_markup_present_on_home(self):
        index = _read("templates", "index.html")
        self.assertIn('class="h-scroll-hint" id="featuredHint"', index)
        self.assertIn("옆으로 넘기면 더 많은 성적표가 있어요", index)

    def test_v3_css_cache_busting_rev_bumped(self):
        self.assertIn("css/v3.css', v='20261229r4', rev='20261231v32clean2'", self.layout)


if __name__ == "__main__":
    unittest.main()
