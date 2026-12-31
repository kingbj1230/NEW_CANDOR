import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class FrontendPerformanceTests(unittest.TestCase):
    """공개 페이지 로딩: defer, 중복 폰트 제거, preconnect, API preload."""

    @classmethod
    def setUpClass(cls):
        cls.layout = _read(os.path.join("templates", "layout.html"))
        cls.index = _read(os.path.join("templates", "index.html"))

    def test_layout_scripts_deferred(self):
        self.assertIn('<script defer src="https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2">', self.layout)
        self.assertIn("filename='js/userAuth.js'", self.layout)
        self.assertIn('<script defer src="{{ url_for(\'static\', filename=\'js/userAuth.js\'', self.layout)
        self.assertIn('<script defer src="{{ url_for(\'static\', filename=\'js/feedback-widget.js\'', self.layout)

    def test_jsdelivr_preconnect(self):
        self.assertIn('<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>', self.layout)

    def test_no_duplicate_suit_font(self):
        for page in ("politicians.html", "politician_detail.html"):
            html = _read(os.path.join("templates", page))
            self.assertNotIn("family=SUIT", html)

    def test_page_scripts_deferred(self):
        expectations = {
            "promises.html": "browse.js",
            "politicians.html": "browse.js",
            "progress.html": "progress-admin.js",
            "login.html": "login-ui.js",
            "politician_detail.html": "politicianDetail.js",
        }
        for page, script in expectations.items():
            html = _read(os.path.join("templates", page))
            self.assertIn(f"<script defer src=\"{{{{ url_for('static', filename='js/{script}'", html)

    def test_home_api_preload(self):
        self.assertIn('<link rel="preload" as="fetch" href="/api/progress-overview?limit=200&amp;offset=0&amp;election_type=%EB%8C%80%ED%86%B5%EB%A0%B9"', self.index)
        self.assertIn('<link rel="preload" as="fetch" href="/api/politicians"', self.index)


if __name__ == "__main__":
    unittest.main()
