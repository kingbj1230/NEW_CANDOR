import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class AdsensePreSubmitFixesTests(unittest.TestCase):
    """Small pre-submission fixes (2026-12-22 audit).

    - Button skin and Bootstrap primary buttons use design tokens,
      not the old blue gradient.
    - candidate/pledge CSS has no broken background declarations and
      no SUIT @import.
    - Static policy pages share the main menu order and carry a
      canonical; short policy URLs redirect to them.
    - Hall of fame (hidden from menu/sitemap) is noindex.
    """

    def test_button_skin_and_bootstrap_primary_use_tokens(self):
        skin = _read(os.path.join("static", "css", "button-theme.css"))
        self.assertNotIn("linear-gradient", skin)
        self.assertNotIn("#2563eb", skin)
        self.assertIn("var(--candora-ink)", skin)
        main = _read(os.path.join("static", "css", "main.css"))
        self.assertIn(".btn-primary", main)
        self.assertIn("var(--candora-accent)", main)
        layout = _read(os.path.join("templates", "layout.html"))
        self.assertIn("css/button-theme.css', v='20261222r4'", layout)
        self.assertIn("css/main.css', v='20261222r7'", layout)

    def test_admin_css_backgrounds_valid_and_no_suit_import(self):
        for name in ("candidate.css", "pledge.css"):
            css = _read(os.path.join("static", "css", name))
            self.assertNotIn("@import", css)
            self.assertNotIn('"SUIT"', css)
            self.assertNotIn("background: var(--candora-accent));", css)
            self.assertNotRegex(css, r"background: var\(--candora-[a-z-]+\) \d")
            self.assertIn("font-family: var(--candora-font-sans)", css)

    def test_policy_pages_menu_order_and_canonical(self):
        for page in ("about", "privacy", "terms", "contact"):
            html = _read(os.path.join("static", "pages", f"{page}.html"))
            import re
            nav = re.search(r'<nav class="topnav"[^>]*>(.*?)</nav>', html, re.S).group(1)
            self.assertEqual(re.findall(r'href="([^"]+)"', nav), ["/", "/scorecard", "/compare", "/methodology"])
            self.assertIn(
                f'<link rel="canonical" href="https://www.candora.kr/static/pages/{page}.html">',
                html,
            )

    def test_short_policy_urls_redirect_to_static_pages(self):
        pages = _read(os.path.join("routes", "pages.py"))
        for page in ("about", "privacy", "terms", "contact"):
            self.assertIn(f'@app.route("/{page}")', pages)
            self.assertIn(f'"/{page}": "/static/pages/{page}.html"', pages)
        self.assertIn("code=301", pages)

    def test_hall_of_fame_noindex(self):
        hall = _read(os.path.join("templates", "hall_of_fame.html"))
        self.assertIn("meta_robots", hall)
        self.assertIn('content="noindex, follow"', hall)

    def test_mypage_core_colors_tokenized(self):
        css = _read(os.path.join("static", "css", "mypage.css"))
        self.assertNotIn("#1d4ed8", css)
        self.assertNotIn("radial-gradient", css)
        self.assertIn("var(--candora-paper-raised)", css)
        mypage = _read(os.path.join("templates", "mypage.html"))
        self.assertIn("css/mypage.css', v='20261222r4'", mypage)


if __name__ == "__main__":
    unittest.main()
