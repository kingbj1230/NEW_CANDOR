import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


class ElectionsPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = read("templates", "layout.html")
        cls.pages = read("routes", "pages.py")
        cls.tpl = read("templates", "elections.html")
        cls.js = read("static", "js", "elections.js")
        cls.progress = read("templates", "progress.html")

    def test_menu_names(self):
        for label in ("현 대통령", "성적표", "비교", "평가 기준"):
            self.assertIn(label, self.layout)
        # 역대 이행률 is hidden from the menu for now (page stays by direct link).
        self.assertNotIn('href="/progress">역대 이행률</a>', self.layout)
        for page in ("about", "contact", "privacy", "terms"):
            html = read("static", "pages", f"{page}.html")
            self.assertNotIn('<a href="/progress">역대 이행률</a>', html)
        self.assertNotIn(">공약 살펴보기</a>", self.layout)
        self.assertNotIn('href="/elections"', self.layout)

    def test_elections_route_and_sitemap(self):
        self.assertIn('@app.route("/elections")', self.pages)
        self.assertIn('"/elections"', self.pages)
        self.assertIn('"Allow: /elections"', self.pages)

    def test_elections_page_static_summary_and_assets(self):
        self.assertIn("선거 확인", self.tpl)
        self.assertIn("제1대부터 제21대까지", self.tpl)
        self.assertIn("css/elections.css', v='20261222r2'", self.tpl)
        self.assertIn("js/elections.js', v='20261224r1'", self.tpl)

    def test_elections_js_grouping_and_detail_link(self):
        self.assertIn('CandoraOverview.fetchAll(scope)', self.js)
        self.assertIn('params.get("type") || "대통령"', self.js)
        self.assertIn("?ce=", self.js)
        self.assertIn("미평가", self.js)
        self.assertIn("공약 기록 없음", self.js)

    def test_elections_sorted_newest_first_candidates_by_number(self):
        # Elections: newest (제21대) first.
        self.assertIn(
            'String(b.head.election_date || "").localeCompare(String(a.head.election_date || ""))',
            self.js,
        )
        # Candidates: ballot number ascending, missing numbers last, winner badge kept.
        self.assertIn("candidate_number", self.js)
        self.assertIn("if (aHas !== bHas) return aHas ? -1 : 1;", self.js)
        self.assertIn("if (aHas && an !== bn) return an - bn;", self.js)
        self.assertIn("기호 ", self.js)
        self.assertIn("당선", self.js)
        self.assertIn("제21대 대통령 선거부터 최신순", self.tpl)

    def test_progress_winners_only_default_with_all_toggle(self):
        self.assertIn('id="overviewScope"', self.progress)
        self.assertIn('<option value="winners" selected>당선 임기만</option>', self.progress)
        self.assertIn("전체 보기 (낙선·사퇴 포함)", self.progress)
        js = read("static", "js", "progress-admin.js")
        self.assertIn('scope !== "all"', js)
        self.assertIn('String(row?.result || "").includes("당선")', js)
        self.assertIn("js/progress-admin.js', v='20261224r1'", self.progress)

    def test_progress_renamed(self):
        self.assertIn("{% block title %}역대 이행률{% endblock %}", self.progress)
        self.assertIn("<h1>역대 이행률</h1>", self.progress)


if __name__ == "__main__":
    unittest.main()
