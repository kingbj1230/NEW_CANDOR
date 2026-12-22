import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class AdsenseTechPrepTests(unittest.TestCase):
    """AdSense technical preparation (Pickle review, 2026-12-21).

    - robots.txt / sitemap.xml / ads.txt served at the site root.
    - CSP allows only Google's ad hosts; no blanket script opening.
    - Scope label never contradicts an election-selected list.
    - BETA wording removed after evaluations finished.
    """

    @classmethod
    def setUpClass(cls):
        cls.pages = _read(os.path.join("routes", "pages.py"))
        cls.security = _read(os.path.join("services", "http_security_service.py"))
        cls.browse_js = _read(os.path.join("static", "js", "browse.js"))
        cls.politicians = _read(os.path.join("templates", "politicians.html"))
        cls.promises = _read(os.path.join("templates", "promises.html"))
        cls.index = _read(os.path.join("templates", "index.html"))

    def test_discovery_routes_exist(self):
        self.assertIn('@app.get("/robots.txt")', self.pages)
        self.assertIn('@app.get("/sitemap.xml")', self.pages)
        self.assertIn('@app.get("/ads.txt")', self.pages)

    def test_robots_allows_public_and_excludes_private(self):
        self.assertIn('"Allow: /"', self.pages)
        for path in ("/admin/", "/api/", "/auth/", "/mypage", "/pledge"):
            self.assertIn(f'"Disallow: {path}"', self.pages)
        self.assertIn("Sitemap: https://www.candora.kr/sitemap.xml", self.pages)

    def test_sitemap_lists_public_pages_only(self):
        for path in ("/", "/politicians", "/promises", "/progress",
                     "/static/pages/about.html", "/static/pages/privacy.html",
                     "/static/pages/contact.html"):
            self.assertIn(f'"{path}"', self.pages)
        self.assertNotIn('"/mypage"', self.pages.split("_PUBLIC_SITEMAP_PATHS")[1].split(")")[0])

    def test_ads_txt_has_no_fake_publisher_id(self):
        self.assertIn("publisher record will be added after approval", self.pages)
        self.assertNotIn("ca-pub-", self.pages)
        self.assertNotIn("pub-0000", self.pages)

    def test_csp_allows_only_google_ad_hosts(self):
        from services.http_security_service import build_csp_header

        self.assertIn("https://pagead2.googlesyndication.com", self.security)
        self.assertIn("https://googleads.g.doubleclick.net", self.security)
        self.assertIn("https://tpc.googlesyndication.com", self.security)
        adsense_hosts = (
            "https://*.googlesyndication.com",
            "https://*.doubleclick.net",
            "https://adservice.google.com",
            "https://ep1.adtrafficquality.google",
            "https://ep2.adtrafficquality.google",
            "https://fundingchoicesmessages.google.com",
        )
        for host in adsense_hosts:
            self.assertIn(f'"{host}"', self.security)

        csp = build_csp_header(
            "abc123",
            allow_frame_embed=False,
            is_production=True,
            csp_report_uri="",
            supabase_url="https://example.supabase.co",
        )
        directives = {
            part.strip().split(" ", 1)[0]: part.strip().split(" ", 1)[1]
            for part in csp.split(";")
            if " " in part.strip()
        }
        self.assertIn("'self'", directives["frame-src"])
        for directive in ("script-src", "connect-src", "frame-src"):
            for host in adsense_hosts:
                self.assertIn(host, directives[directive].split())
        self.assertIn("'nonce-abc123'", directives["script-src"])
        self.assertIn("https://cdn.jsdelivr.net", directives["script-src"])
        self.assertEqual(directives["img-src"], "'self' data: https:")
        # No blanket openings were introduced for ads and no strict-dynamic
        # that would drop the existing self/jsDelivr script scripts.
        self.assertNotIn("'strict-dynamic'", directives["script-src"])
        self.assertNotIn("script-src *", self.security)
        self.assertNotIn("'unsafe-eval'", self.security)

    def test_scope_note_explains_election_override(self):
        self.assertIn('id="politicianScopeNote"', self.politicians)
        self.assertIn('id="promiseScopeNote"', self.promises)
        self.assertIn("선택한 선거 후보 전체 (낙선·사퇴 포함)", self.browse_js)
        self.assertIn("선택한 선거 후보 전체의 공약 (낙선·사퇴 포함)", self.browse_js)
        self.assertIn("updatePoliticianScopeNote();", self.browse_js)
        self.assertIn("updatePromiseScopeNote();", self.browse_js)

    def test_beta_wording_kept_and_asset_version_bumped(self):
        self.assertNotIn("BETA", self.index)
        self.assertIn("js/browse.js', v='20261222r12'", self.politicians)
        self.assertIn("js/browse.js', v='20261222r12'", self.promises)


if __name__ == "__main__":
    unittest.main()
