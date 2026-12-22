"""Pickle GO/NO-GO P0/P1 regression checks (2026-12-22)."""

import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class PickleGoNoGoTest(unittest.TestCase):
    def test_p0_toggle_listener_uses_capture_phase(self):
        js = read("static/js/politicianDetail.js")
        self.assertIn('listEl?.addEventListener("toggle"', js)
        self.assertIn("}, true);", js)

    def test_p1_auth_nav_hidden_beats_bootstrap_d_flex(self):
        css = read("static/css/main.css")
        self.assertIn("[data-auth-nav][hidden]", css)
        self.assertIn("display: none !important", css)
        layout = read("templates/layout.html")
        self.assertIn("css/main.css', v='20261222r7'", layout)

    def test_p1_favicon_routes_and_links(self):
        pages = read("routes/pages.py")
        self.assertIn('@app.get("/favicon.ico")', pages)
        self.assertIn('@app.get("/favicon.png")', pages)
        layout = read("templates/layout.html")
        self.assertIn('rel="icon" href="/favicon.ico"', layout)
        for name in ("about", "contact", "privacy", "terms"):
            html = read(f"static/pages/{name}.html")
            self.assertIn('rel="icon" href="/favicon.ico"', html)
            self.assertIn("og-candora.png", html)

    def test_p1_pledge_detail_uses_history_latest(self):
        js = read("static/js/pledge-detail.js")
        self.assertIn("?history=latest", js)

    def test_p1_politician_meta_server_rendered(self):
        tpl = read("templates/politician_detail.html")
        self.assertIn("politician_name", tpl)
        route = read("routes/candidate.py")
        self.assertIn("politician_name=politician_name", route)


if __name__ == "__main__":
    unittest.main()
