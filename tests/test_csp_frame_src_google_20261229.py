import os
import unittest


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

from services.http_security_service import build_csp_header


def _directives(nonce="abc123"):
    csp = build_csp_header(
        nonce,
        allow_frame_embed=False,
        is_production=True,
        csp_report_uri="",
        supabase_url="https://example.supabase.co",
    )
    return {
        part.strip().split(" ", 1)[0]: part.strip().split(" ", 1)[1]
        for part in csp.split(";")
        if " " in part.strip()
    }


class CspFrameSrcGoogleTests(unittest.TestCase):
    """AdSense frames https://www.google.com/ on every page.

    Only frame-src gets the exact https://www.google.com origin; other
    directives stay untouched (no https://*.google.com wildcard).
    """

    def test_frame_src_allows_exact_www_google_com(self):
        frame_tokens = _directives()["frame-src"].split()
        self.assertIn("https://www.google.com", frame_tokens)
        self.assertNotIn("https://*.google.com", frame_tokens)

    def test_other_directives_unchanged(self):
        directives = _directives()
        for directive in ("script-src", "connect-src"):
            tokens = directives[directive].split()
            self.assertNotIn("https://www.google.com", tokens, directive)
            self.assertNotIn("https://*.google.com", tokens, directive)
        self.assertEqual(directives["default-src"], "'self'")
        self.assertEqual(directives["object-src"], "'none'")
        self.assertEqual(directives["img-src"], "'self' data: https:")
        self.assertEqual(directives["frame-ancestors"], "'none'")
        self.assertIn("'self'", directives["frame-src"].split())
        self.assertIn("https://pagead2.googlesyndication.com", directives["frame-src"].split())

    def test_live_response_header_frame_src_only(self):
        import app as app_module

        client = app_module.app.test_client()
        resp = client.get("/healthz")
        self.assertEqual(resp.status_code, 200)
        csp = resp.headers.get("Content-Security-Policy", "")
        self.assertTrue(csp)
        self.assertTrue(
            any(
                part.strip().startswith("frame-src") and "https://www.google.com" in part.split()
                for part in csp.split(";")
            )
        )
        script_src = [part for part in csp.split(";") if part.strip().startswith("script-src")][0]
        self.assertNotIn("https://www.google.com", script_src.split())


if __name__ == "__main__":
    unittest.main()
