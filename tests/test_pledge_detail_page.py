"""Stage-2 restructure: per-pledge URL, initial HTML, admin design tokens."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


class PledgeDetailPageTest(unittest.TestCase):
    def test_route_and_sitemap_winner_pledges(self):
        pages = read("routes/pages.py")
        self.assertIn('@app.route("/promises/<pledge_id>")', pages)
        self.assertIn("_sitemap_winner_pledge_ids", pages)
        self.assertIn("/promises/{quote(pledge_id", pages)

    def test_detail_page_uses_single_pledge_api_and_unevaluated_rule(self):
        js = read("static/js/pledge-detail.js")
        self.assertIn('"/api/promises/" + encodeURIComponent(pledgeId)', js)
        self.assertIn("evaluatedCount > 0", js)
        self.assertIn("미평가", js)
        self.assertIn("링크 복사", js)
        template = read("templates/pledge_detail.html")
        self.assertIn("pledge-detail.js", template)
        self.assertIn("0점과 구분", template)

    def test_leaf_percentage_scores_normalized_to_five_point_scale(self):
        # Leaf progress_rate is a percentage (70 -> 3.5/5), summary is
        # already the 0-5 average (3.75). Both must render on 0-5 scale.
        js = read("static/js/pledge-detail.js")
        self.assertIn("n > 5 ? n / 20 : n", js)
        self.assertIn("Math.max(0, Math.min(5, score))", js)
        template = read("templates/pledge_detail.html")
        self.assertIn("css/pledge-detail.css', v='20261231v32clean1'", template)
        self.assertIn("js/pledge-detail.js', v='20261231v32clean1'", template)

    def test_mobile_no_horizontal_overflow_guards(self):
        css = read("static/css/pledge-detail.css")
        self.assertIn("overflow-x: clip", css)
        self.assertIn(".pledge-detail-leaf-head span { flex: 1 1 auto; min-width: 0;", css)
        self.assertIn("overflow-wrap: anywhere", css)

    def test_cards_link_to_pledge_detail_and_compact_list(self):
        browse = read("static/js/browse.js")
        self.assertIn("/api/promises?fields=compact", browse)
        self.assertIn("`/promises/${encodeURIComponent(pledgeId)}`", browse)
        detail = read("static/js/politicianDetail.js")
        self.assertIn("공약 고유 링크", detail)

    def test_initial_html_and_canonical(self):
        self.assertIn('rel="canonical"', read("templates/layout.html"))
        index = read("templates/index.html")
        self.assertIn("대표 성적표", index)
        self.assertIn("최근 평가 피드", index)
        self.assertNotIn("homeCurrentPresident", index)
        self.assertNotIn("homeTopics", index)

    def test_admin_css_uses_tokens(self):
        for path in ("static/css/pledge.css", "static/css/candidate.css"):
            css = read(path)
            self.assertIn("var(--candora-accent)", css)
            self.assertNotIn("linear-gradient", css)
        self.assertIn("css/pledge.css', v='20261222r4'", read("templates/pledge.html"))
        self.assertIn("css/candidate.css', v='20261222r4'", read("templates/candidate.html"))


if __name__ == "__main__":
    unittest.main()
