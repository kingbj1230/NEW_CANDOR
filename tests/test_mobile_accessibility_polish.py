import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class MobileAccessibilityPolishTests(unittest.TestCase):
    """모바일 터치 타깃(44px)·키보드 포커스·iOS 입력 확대 방지."""

    @classmethod
    def setUpClass(cls):
        cls.main_css = _read(os.path.join("static", "css", "main.css"))
        cls.static_css = _read(os.path.join("static", "css", "static-pages.css"))
        cls.progress_css = _read(os.path.join("static", "css", "progress.css"))
        cls.layout = _read(os.path.join("templates", "layout.html"))
        cls.progress_tpl = _read(os.path.join("templates", "progress.html"))

    def test_global_focus_visible(self):
        self.assertIn("a:focus-visible", self.main_css)
        self.assertIn("button:focus-visible", self.main_css)
        self.assertIn("a:focus-visible", self.static_css)

    def test_touch_targets_at_least_44px(self):
        # 의견 보내기 플로팅 버튼(모바일 포함), 닫기·전송 버튼, 푸터 링크
        self.assertNotIn("height: 36px", self.main_css)
        self.assertNotIn("height: 40px", self.main_css)
        self.assertIn("min-height: 44px", self.main_css)
        self.assertIn("min-height: 44px", self.static_css)
        self.assertIn("min-height: 44px", self.progress_css)

    def test_footer_links_have_44px_hit_area(self):
        self.assertIn(".app-footer-links", self.main_css)
        footer_rule = self.main_css.split(".app-footer a {", 1)[1].split("}", 1)[0]
        self.assertIn("min-width: 44px", footer_rule)
        self.assertIn("min-height: 44px", footer_rule)
        self.assertIn("padding: 0.65rem 0.5rem", footer_rule)
        self.assertIn('class="app-footer-links"', self.layout)

    def test_inputs_16px_to_avoid_ios_zoom(self):
        self.assertIn("font-size: 16px", self.main_css)
        self.assertIn("font-size: 16px", self.progress_css)

    def test_korean_toggler_label_and_versions(self):
        self.assertIn('aria-label="메뉴 열기/닫기"', self.layout)
        self.assertIn("css/main.css', v='20261222r7'", self.layout)
        self.assertIn("css/progress.css', v='20261222r3'", self.progress_tpl)
        for page in ("about", "privacy", "contact", "terms"):
            html = _read(os.path.join("static", "pages", f"{page}.html"))
            self.assertIn("../css/static-pages.css?v=20261222r1", html)


if __name__ == "__main__":
    unittest.main()
