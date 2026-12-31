import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


class Stage3Tests(unittest.TestCase):
    def test_politician_detail_uses_initial_and_lazy_detail(self):
        js = read("static", "js", "politicianDetail.js")
        self.assertIn("?view=initial", js)
        self.assertIn("/pledges/${encodeURIComponent(id)}/detail", js)
        self.assertIn("detail_loaded: false", js)
        tpl = read("templates", "politician_detail.html")
        self.assertIn("js/politicianDetail.js', v='20261228r2'", tpl)

    def test_header_auth_rendered_client_side(self):
        layout = read("templates", "layout.html")
        self.assertIn('data-auth-nav="in"', layout)
        self.assertIn('data-auth-nav="out"', layout)
        self.assertIn("theme-color", layout)
        self.assertIn("og:image", layout)
        auth = read("static", "js", "userAuth.js")
        self.assertIn("renderAuthNav", auth)

    def test_home_current_president_and_compact(self):
        tpl = read("templates", "index.html")
        self.assertNotIn("homeCurrentPresident", tpl)
        self.assertIn("secFeatured", tpl)
        js = read("static", "js", "home.js")
        self.assertIn("/api/promises?fields=compact", js)
        self.assertNotIn("renderCurrentPresident", js)
        self.assertIn("미평가", js)

    def test_pledge_share_and_beta_wording(self):
        js = read("static", "js", "pledge-detail.js")
        self.assertIn("navigator.share", js)
        for name in ("about.html", "terms.html"):
            self.assertNotIn("베타", read("static", "pages", name))


if __name__ == "__main__":
    unittest.main()
