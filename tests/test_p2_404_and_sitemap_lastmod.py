"""P2 polish: Korean 404 pages/noindex, 404 JSON for bad ids, sitemap lastmod."""
import os
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
import routes.pages as pages_routes


EXISTING_ID = "aa39482d-8231-4523-841c-952e83fdc559"
MISSING_ID = "11111111-1111-4111-8111-111111111111"
PLEDGE_WIN_ID = "22222222-2222-4222-8222-222222222222"
PLEDGE_LOSE_ID = "33333333-3333-4333-8333-333333333333"

SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


class NotFoundPageTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def test_invalid_politician_id_is_korean_404_without_db_call(self):
        def fail_db(*args, **kwargs):
            raise AssertionError("invalid id must not query the database")

        for bad_id in ("not-a-uuid", "undefined", "null", "123"):
            with patch.object(app_module, "_supabase_request", side_effect=fail_db):
                resp = self.client.get(f"/politicians/{bad_id}")
            self.assertEqual(resp.status_code, 404, bad_id)
            html = resp.get_data(as_text=True)
            self.assertIn("정치인을 찾을 수 없습니다", html)
            self.assertIn('<meta name="robots" content="noindex, follow">', html)
            self.assertIn('href="/politicians"', html)
            self.assertIn('href="/"', html)
            self.assertIn("404", html)
            self.assertIn("no-store", resp.headers.get("Cache-Control", ""))

    def test_missing_valid_politician_uuid_is_korean_404(self):
        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method == "GET" and table == "candidates":
                return []
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.get(f"/politicians/{MISSING_ID}")

        self.assertEqual(resp.status_code, 404)
        html = resp.get_data(as_text=True)
        self.assertIn("정치인을 찾을 수 없습니다", html)
        self.assertIn("noindex, follow", html)
        self.assertNotIn("politicianDetail.js", html)

    def test_existing_politician_uuid_still_renders_200(self):
        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method == "GET" and table == "candidates":
                return [{"id": EXISTING_ID, "name": "홍길동"}]
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.get(f"/politicians/{EXISTING_ID}")

        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("홍길동", html)
        self.assertIn("v32-person-evidence.js", html)
        self.assertNotIn("noindex, follow", html)

    def test_politician_page_db_failure_keeps_client_fallback_shell(self):
        def failing_supabase_request(*args, **kwargs):
            raise RuntimeError("Supabase request failed (network): timeout")

        with patch.object(app_module, "_supabase_request", side_effect=failing_supabase_request):
            resp = self.client.get(f"/politicians/{EXISTING_ID}")

        # Temporary DB failure is not a definitive "missing" signal.
        self.assertEqual(resp.status_code, 200)
        self.assertIn("v32-person-evidence.js", resp.get_data(as_text=True))

    def test_unknown_page_gets_korean_404(self):
        resp = self.client.get("/no-such-page-test")
        self.assertEqual(resp.status_code, 404)
        html = resp.get_data(as_text=True)
        self.assertIn("페이지를 찾을 수 없습니다", html)
        self.assertIn('<meta name="robots" content="noindex, follow">', html)
        self.assertIn('href="/"', html)
        self.assertIn('href="/politicians"', html)
        self.assertIn('href="/promises"', html)
        self.assertIn("no-store", resp.headers.get("Cache-Control", ""))

    def test_unknown_api_path_stays_json_404(self):
        resp = self.client.get("/api/no-such-endpoint")
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.get_json(), {"error": "not found"})
        self.assertIn("no-store", resp.headers.get("Cache-Control", ""))


class PoliticianApiNotFoundTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def test_invalid_uuid_returns_404_json_without_db_call(self):
        def fail_db(*args, **kwargs):
            raise AssertionError("invalid id must not query the database")

        for bad_id in ("not-a-uuid", "undefined", "null", "123"):
            with patch.object(app_module, "_supabase_request", side_effect=fail_db):
                resp = self.client.get(f"/api/politicians/{bad_id}")
            self.assertEqual(resp.status_code, 404, bad_id)
            self.assertEqual(resp.get_json(), {"error": "not found"})
            cache_control = resp.headers.get("Cache-Control", "")
            self.assertIn("no-store", cache_control)
            self.assertNotIn("public", cache_control)

    def test_missing_valid_uuid_returns_404_json_no_store(self):
        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            return []

        with (
            patch.object(app_module, "_session_is_admin", return_value=False),
            patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request),
        ):
            resp = self.client.get(f"/api/politicians/{MISSING_ID}")

        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.get_json(), {"error": "not found"})
        self.assertIn("no-store", resp.headers.get("Cache-Control", ""))

    def test_valid_existing_uuid_contract_unchanged(self):
        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": EXISTING_ID, "name": "홍길동", "image": None}]
            return []

        with (
            patch.object(app_module, "_session_is_admin", return_value=False),
            patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request),
            patch.object(app_module, "_attach_pledge_tree_rows", side_effect=lambda rows: rows),
        ):
            resp = self.client.get(f"/api/politicians/{EXISTING_ID}")

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertEqual((payload.get("candidate") or {}).get("name"), "홍길동")
        self.assertIn("pledges", payload)


class SitemapLastmodTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def test_date_helper_normalizes_to_kst_date(self):
        self.assertEqual(pages_routes._sitemap_date_only("2026-12-21T16:30:00+00:00"), "2026-12-22")
        self.assertEqual(pages_routes._sitemap_date_only("2026-12-21T14:59:59Z"), "2026-12-21")
        self.assertEqual(pages_routes._sitemap_date_only("2026-12-20"), "2026-12-20")
        self.assertEqual(pages_routes._sitemap_date_only(""), "")
        self.assertEqual(pages_routes._sitemap_date_only("not-a-date"), "")
        self.assertEqual(pages_routes._sitemap_date_only("2026-02-30"), "")

    @staticmethod
    def _fake_supabase():
        def fake(method, table, query_params=None, payload=None, extra_headers=None):
            if method != "GET":
                return []
            if table == "candidates":
                return [
                    {
                        "id": EXISTING_ID,
                        "name": "홍길동",
                        "updated_at": "2026-12-19T03:00:00+00:00",
                        "created_at": "2026-12-01T00:00:00+00:00",
                    },
                    {
                        "id": MISSING_ID,
                        "name": "김철수",
                        "updated_at": None,
                        "created_at": "2026-12-05T01:00:00+00:00",
                    },
                ]
            if table == "candidate_elections":
                return [
                    {
                        "id": 11,
                        "candidate_id": EXISTING_ID,
                        "result": "당선",
                        "updated_at": "2026-12-18T00:00:00+00:00",
                        "created_at": "2026-11-01T00:00:00+00:00",
                    },
                    {
                        "id": 12,
                        "candidate_id": MISSING_ID,
                        "result": "낙선",
                        "updated_at": None,
                        "created_at": "2026-11-02T00:00:00+00:00",
                    },
                ]
            if table == "pledges":
                return [
                    {
                        "id": PLEDGE_WIN_ID,
                        "candidate_election_id": 11,
                        "status": "active",
                        "updated_at": "2026-12-20T18:30:00+00:00",
                        "created_at": "2026-11-10T00:00:00+00:00",
                    },
                    {
                        "id": PLEDGE_LOSE_ID,
                        "candidate_election_id": 12,
                        "status": "active",
                        "updated_at": "2026-12-10T00:00:00+00:00",
                        "created_at": "2026-11-10T00:00:00+00:00",
                    },
                ]
            return []

        return fake

    def test_sitemap_adds_real_lastmod_and_stays_valid_xml(self):
        with patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase()):
            resp = self.client.get("/sitemap.xml")

        self.assertEqual(resp.status_code, 200)
        self.assertIn("application/xml", resp.headers.get("Content-Type", ""))
        body = resp.get_data(as_text=True)
        root = ET.fromstring(body)
        urls = root.findall("sm:url", SITEMAP_NS)
        # 10 static pages (incl. /methodology) + 1 winner pledge (loser excluded) + 2 politicians
        self.assertEqual(len(urls), 10 + 1 + 2)

        lastmod_by_loc = {
            url.findtext("sm:loc", default="", namespaces=SITEMAP_NS): url.findtext(
                "sm:lastmod", default="", namespaces=SITEMAP_NS
            )
            for url in urls
        }
        # Static pages have no honest DB date -> no lastmod tag.
        self.assertEqual(lastmod_by_loc["https://www.candora.kr/"], "")
        self.assertEqual(lastmod_by_loc["https://www.candora.kr/politicians"], "")
        # Winner pledge: 2026-12-20T18:30Z -> 2026-12-21 KST.
        self.assertEqual(lastmod_by_loc[f"https://www.candora.kr/promises/{PLEDGE_WIN_ID}"], "2026-12-21")
        self.assertNotIn(f"https://www.candora.kr/promises/{PLEDGE_LOSE_ID}", lastmod_by_loc)
        # Politician: latest of candidate/link/pledge dates (pledge wins).
        self.assertEqual(lastmod_by_loc[f"https://www.candora.kr/politicians/{EXISTING_ID}"], "2026-12-21")
        # Politician without updated_at still takes the newest of created_at,
        # link dates and (losing) pledge updates.
        self.assertEqual(lastmod_by_loc[f"https://www.candora.kr/politicians/{MISSING_ID}"], "2026-12-10")
        for loc, lastmod in lastmod_by_loc.items():
            if lastmod:
                self.assertRegex(lastmod, r"^\d{4}-\d{2}-\d{2}$", loc)

    def test_sitemap_rows_without_dates_omit_lastmod(self):
        def fake(method, table, query_params=None, payload=None, extra_headers=None):
            if method == "GET" and table == "candidates":
                return [{"id": EXISTING_ID, "name": "홍길동"}]
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake):
            resp = self.client.get("/sitemap.xml")

        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertEqual(body.count("<url>"), 11)
        self.assertNotIn("<lastmod>", body)
        ET.fromstring(body)


if __name__ == "__main__":
    unittest.main()
