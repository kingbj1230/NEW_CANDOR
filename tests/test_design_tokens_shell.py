import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class DesignTokensShellTests(unittest.TestCase):
    """Redesign phase A: design tokens + header/footer shell.

    Tokens live in design-tokens.css and are loaded before page
    styles; the shell keeps the existing menu structure (hall of fame, locked 등록 chip) and stays office-neutral so
    국회의원 entries can slot in later without a shell change.
    """

    @classmethod
    def setUpClass(cls):
        cls.tokens = _read(os.path.join("static", "css", "design-tokens.css"))
        cls.main_css = _read(os.path.join("static", "css", "main.css"))
        cls.static_css = _read(os.path.join("static", "css", "v3-policy.css"))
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
        self.assertIn("css/main.css', v='20261222r7'", self.layout)
        self.assertLess(
            self.layout.index("design-tokens.css"),
            self.layout.index("css/main.css"),
        )
        self.assertIn("Noto+Serif+KR", self.layout)

    def test_shell_uses_tokens_and_keeps_menu_structure(self):
        self.assertIn("var(--candora-paper)", self.main_css)
        self.assertIn("var(--candora-font-serif)", self.main_css)
        self.assertNotIn("명예의 전당", self.layout)
        # v3.2 — + 등록 버튼은 관리자 전용 게이트(기본 hidden, data-admin-only)로 바뀌었다.
        self.assertIn("data-admin-only", self.layout)
        self.assertIn('id="btnAdminRegister"', self.layout)
        self.assertIn("hidden", self.layout.split('id="btnAdminRegister"', 1)[1].split(">", 1)[0])
        for href in ('href="/"', 'href="/scorecard"', 'href="/compare"', 'href="/methodology"'):
            self.assertIn(href, self.layout)
        for href in ('href="/promises"', 'href="/politicians"', 'href="/progress"', 'href="/elections"'):
            self.assertNotIn(href, self.layout)

    def test_static_pages_share_tokens_and_shell(self):
        for page in (self.about, self.privacy, self.contact):
            self.assertIn("../css/design-tokens.css?v=20261221r1", page)
            self.assertIn("../css/v3.css?v=20261231v32clean2", page)
            self.assertIn("../css/v3-policy.css?v=20261231r1", page)
            self.assertIn("Noto+Serif+KR", page)
        self.assertIn("var(--bg)", self.static_css)
        self.assertIn("var(--sans)", self.static_css)


if __name__ == "__main__":
    unittest.main()
