import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class DesignTokensShellTests(unittest.TestCase):
    """Redesign phase A: design tokens + header/footer shell.

    Tokens live in design-tokens.css and are loaded before page
    styles; the shell keeps the existing menu structure (hall of
    fame 준비 중, locked 등록 chip) and stays office-neutral so
    국회의원 entries can slot in later without a shell change.
    """

    @classmethod
    def setUpClass(cls):
        cls.tokens = _read(os.path.join("static", "css", "design-tokens.css"))
        cls.main_css = _read(os.path.join("static", "css", "main.css"))
        cls.static_css = _read(os.path.join("static", "css", "static-pages.css"))
        cls.layout = _read(os.path.join("templates", "layout.html"))
        cls.about = _read(os.path.join("static", "pages", "about.html"))
        cls.privacy = _read(os.path.join("static", "pages", "privacy.html"))
        cls.contact = _read(os.path.join("static", "pages", "contact.html"))

    def test_tokens_defined(self):
        for name in (
            "--candora-paper",
            "--candora-ink",
            "--candora-rule",
            "--candora-accent",
            "--candora-font-sans",
            "--candora-font-serif",
        ):
            self.assertIn(name, self.tokens)

    def test_layout_loads_tokens_before_main_and_bumps_version(self):
        self.assertIn("css/design-tokens.css', v='20261221r1'", self.layout)
        self.assertIn("css/main.css', v='20261221r3'", self.layout)
        self.assertLess(
            self.layout.index("design-tokens.css"),
            self.layout.index("css/main.css"),
        )
        self.assertIn("Noto+Serif+KR", self.layout)

    def test_shell_uses_tokens_and_keeps_menu_structure(self):
        self.assertIn("var(--candora-paper)", self.main_css)
        self.assertIn("var(--candora-font-serif)", self.main_css)
        self.assertIn("명예의 전당 (준비 중)", self.layout)
        self.assertIn("app-nav-lock-chip", self.layout)
        self.assertIn("로그인 필요", self.layout)
        for href in ('href="/promises"', 'href="/politicians"', 'href="/progress"'):
            self.assertIn(href, self.layout)

    def test_static_pages_share_tokens_and_shell(self):
        for page in (self.about, self.privacy, self.contact):
            self.assertIn("../css/design-tokens.css?v=20261221r1", page)
            self.assertIn("../css/static-pages.css?v=20261221r2", page)
            self.assertIn("Noto+Serif+KR", page)
        self.assertIn("var(--candora-paper)", self.static_css)
        self.assertIn("var(--candora-font-serif)", self.static_css)


if __name__ == "__main__":
    unittest.main()
