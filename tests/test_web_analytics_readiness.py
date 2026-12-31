import os
import unittest
from unittest.mock import patch
from services.web_analytics_service import analytics_script_path
os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

class WebAnalyticsReadinessTests(unittest.TestCase):
    configured = {
        "CANDORA_WEB_ANALYTICS": "1",
        "CANDORA_WEB_ANALYTICS_SCRIPT_PATH": "/fixture-path/script.js",
        "VERCEL_ENV": "preview",
    }
    base = dict(page_path="/", query_string=b"", signed_in=False, nonce="abc")

    def check(self, env=None, **kwargs):
        return analytics_script_path(self.configured if env is None else env, **(self.base | kwargs))

    def test_default_off_and_no_production_tracking(self):
        self.assertEqual(self.check({}), "")
        self.assertEqual(self.check(self.configured | {"CANDORA_WEB_ANALYTICS":"0"}), "")
        self.assertEqual(self.check(self.configured | {"VERCEL_ENV":"production"}), "")
        self.assertEqual(self.check(self.configured | {"VERCEL_ENV":""}), "")

    def test_public_exact_paths_only(self):
        for page in ("/", "/politicians", "/promises", "/elections", "/progress", "/scorecard", "/compare", "/methodology", "/hall-of-fame"):
            self.assertEqual(self.check(page_path=page), "/fixture-path/script.js")
        for page in ("/politicians/id", "/promises/id", "/api/promises", "/mypage", "/login", "/admin", "/contact", "/scorecard/"):
            self.assertEqual(self.check(page_path=page), "")

    def test_private_or_unconfigured_context_skips(self):
        self.assertEqual(self.check(query_string=b"search=example"), "")
        self.assertEqual(self.check(signed_in=True), "")
        self.assertEqual(self.check(nonce=""), "")
        for path in ("", "https://evil.test/script.js", "//evil.test/script.js", "/foo/script.js?x", "/foo/script.js\n", "/../script.js", "/foo/bar/script.js"):
            self.assertEqual(self.check(self.configured | {"CANDORA_WEB_ANALYTICS_SCRIPT_PATH":path}), "")
        self.assertEqual(self.check(self.configured | {"CANDORA_WEB_ANALYTICS_SCRIPT_PATH":"/_vercel/insights/script.js"}), "/_vercel/insights/script.js")

    def test_actual_flask_template_default_and_enabled(self):
        from app import app
        app.config["TESTING"] = True
        client = app.test_client()
        with patch.dict(os.environ, {"CANDORA_WEB_ANALYTICS":"0"}, clear=False):
            self.assertNotIn(b"candora-analytics.js", client.get("/").data)
        with patch.dict(os.environ, self.configured, clear=False):
            public = client.get("/")
            self.assertIn(b"candora-analytics.js", public.data)
            self.assertIn(b'data-analytics-path="/fixture-path/script.js"', public.data)
            self.assertNotIn(b"candora-analytics.js", client.get("/?search=private").data)
            self.assertNotIn(b"candora-analytics.js", client.get("/login").data)
