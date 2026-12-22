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
        for label in ("현 대통령", "역대 이행률", "선거 확인", "정치인"):
            self.assertIn(label, self.layout)
        self.assertNotIn(">공약 살펴보기</a>", self.layout)
        self.assertIn('href="/elections"', self.layout)

    def test_elections_route_and_sitemap(self):
        self.assertIn('@app.route("/elections")', self.pages)
        self.assertIn('"/elections"', self.pages)
        self.assertIn('"Allow: /elections"', self.pages)

    def test_elections_page_static_summary_and_assets(self):
        self.assertIn("선거 확인", self.tpl)
        self.assertIn("제1대부터 제21대까지", self.tpl)
        self.assertIn("css/elections.css', v='20261222r1'", self.tpl)
        self.assertIn("js/elections.js', v='20261222r1'", self.tpl)

    def test_elections_js_grouping_and_detail_link(self):
        self.assertIn("/api/progress-overview?limit=200&offset=0", self.js)
        self.assertIn("?ce=", self.js)
        self.assertIn("미평가", self.js)
        self.assertIn("공약 기록 없음", self.js)

    def test_progress_renamed(self):
        self.assertIn("{% block title %}역대 이행률{% endblock %}", self.progress)
        self.assertIn("<h1>역대 이행률</h1>", self.progress)


if __name__ == "__main__":
    unittest.main()
