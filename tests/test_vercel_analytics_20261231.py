import base64
import hashlib
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
INLINE = "window.va=window.va||function(){(window.vaq=window.vaq||[]).push(arguments);};"
SCRIPT = '<script defer src="/_vercel/insights/script.js"></script>'
PAGES = [
    "templates/layout.html",
    "static/pages/about.html",
    "static/pages/contact.html",
    "static/pages/privacy.html",
    "static/pages/terms.html",
]


class VercelAnalyticsTest(unittest.TestCase):
    def test_snippet_in_layout_and_static_pages(self):
        for rel in PAGES:
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn(f"<script>{INLINE}</script>", text, rel)
            self.assertIn(SCRIPT, text, rel)
            self.assertLess(text.index(SCRIPT), text.index("</head>"), rel)
            self.assertEqual(text.count("/_vercel/insights/script.js"), 1, rel)

    def test_layout_excludes_private_pages(self):
        text = (ROOT / "templates/layout.html").read_text(encoding="utf-8")
        for path in ["/login", "/mypage", "/candidate", "/election", "/pledge"]:
            self.assertIn(f"'{path}'", text)
        self.assertIn("startswith('/admin/')", text)
        self.assertIn("startswith('/auth/')", text)

    def test_csp_allows_self_and_queue_hash(self):
        text = (ROOT / "services/http_security_service.py").read_text(encoding="utf-8")
        digest = base64.b64encode(hashlib.sha256(INLINE.encode()).digest()).decode()
        self.assertIn(f"'sha256-{digest}'", text)
        self.assertIn('"\'self\'"', text)

    def test_privacy_notice(self):
        text = (ROOT / "static/pages/privacy.html").read_text(encoding="utf-8")
        self.assertIn("Vercel Web Analytics", text)
        self.assertIn("쿠키를 사용하지 않는 익명 방문 통계", text)


if __name__ == "__main__":
    unittest.main()
