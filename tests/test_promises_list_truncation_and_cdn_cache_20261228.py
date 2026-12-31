"""2026-12-28 hotfix: /api/promises 640→149 truncation + CDN cache TTL raise.

Supabase/PostgREST caps every response at 1000 rows. The 22대 국회의원 pledges
were loaded as status='hidden' (1,500 rows, newest created_at, sort_order 1~5)
before the 640 active 대통령 pledges, so the old /api/promises query
(limit=1000, no status filter) returned 851 hidden + only 149 active rows and
dropped the other 491 active pledges in memory.

Fixes verified here:
- Public list endpoints filter hidden/deleted pledges in the query itself and
  page with limit/offset past the 1000 row cap (pledges, candidates,
  candidate_elections, sitemap).
- Public CDN cache TTL: s-maxage=1800, stale-while-revalidate=86400, mirrored
  in CDN-Cache-Control; private/mutating paths stay no-store.
- /elections (public page) is no longer swallowed by the /election sensitive
  path prefix.
"""
import copy
import os
import unittest
from unittest.mock import patch

from flask import Response


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
from services import http_security_service


E_PRES = "1"
E_ASSEMBLY = "2"
CE_PRES_1 = "ce-p1"
CE_PRES_2 = "ce-p2"
C_PRES_1 = "11111111-1111-4111-8111-111111111111"
C_PRES_2 = "22222222-2222-4222-8222-222222222222"


def _in_values(text):
    return {part.strip().strip('"') for part in text.split(",") if part.strip()}


def _matches(row, key, value):
    text = str(value)
    if text.startswith("eq."):
        return str(row.get(key)) == text[3:]
    if text.startswith("neq."):
        return str(row.get(key)) != text[4:]
    if text.startswith("not.in.(") and text.endswith(")"):
        return str(row.get(key)) not in _in_values(text[8:-1])
    if text.startswith("in.(") and text.endswith(")"):
        return str(row.get(key)) in _in_values(text[4:-1])
    if text == "is.null":
        return row.get(key) is None
    return True


class FakePostgREST:
    """Minimal PostgREST stand-in: eq/in/not.in filters, order, 1000 row cap."""

    def __init__(self, tables):
        self.tables = tables
        self.calls = []

    @staticmethod
    def _order_rows(rows, order_text):
        specs = []
        for part in str(order_text or "").split(","):
            part = part.strip()
            if not part:
                continue
            tokens = part.split(".")
            specs.append((tokens[0], "desc" in tokens[1:]))
        for field, desc in reversed(specs):
            non_null = [row for row in rows if row.get(field) is not None]
            nulls = [row for row in rows if row.get(field) is None]
            non_null.sort(key=lambda row: str(row.get(field)), reverse=desc)
            rows = non_null + nulls
        return rows

    def request(self, method, table, query_params=None, payload=None, extra_headers=None):
        params = dict(query_params or {})
        self.calls.append((method, table, copy.deepcopy(params)))
        if method != "GET":
            return []
        rows = copy.deepcopy(self.tables.get(table) or [])
        for key, value in params.items():
            if key in {"select", "order", "limit", "offset"}:
                continue
            rows = [row for row in rows if _matches(row, key, value)]
        rows = self._order_rows(rows, params.get("order"))
        try:
            limit = min(int(params.get("limit") or 1000), 1000)  # PostgREST db-max-rows
        except (TypeError, ValueError):
            limit = 1000
        try:
            offset = int(params.get("offset") or 0)
        except (TypeError, ValueError):
            offset = 0
        return rows[offset: offset + limit]


def build_large_tables(active_count=640, hidden_count=1500, deleted_count=2):
    """640 active 대통령 pledges + 1,500 newest hidden 국회의원 pledges."""
    elections = [
        {"id": E_PRES, "election_type": "대통령", "title": 21, "election_date": "2025-06-03"},
        {"id": E_ASSEMBLY, "election_type": "국회의원", "title": 22, "election_date": "2030-04-10"},
    ]
    candidates = [
        {"id": C_PRES_1, "name": "이재명", "image": None},
        {"id": C_PRES_2, "name": "윤석열", "image": None},
    ]
    candidate_elections = [
        {"id": CE_PRES_1, "candidate_id": C_PRES_1, "election_id": E_PRES, "party": "더불어민주당", "result": "당선", "candidate_number": 1, "created_at": "2025-05-01T00:00:00Z"},
        {"id": CE_PRES_2, "candidate_id": C_PRES_2, "election_id": E_PRES, "party": "국민의힘", "result": "당선", "candidate_number": 2, "created_at": "2025-05-01T00:00:00Z"},
    ]
    pledges = []
    # Active 대통령 pledges (older created_at, sort_order 1..5).
    for idx in range(active_count):
        leader = 1 if idx % 2 == 0 else 2
        pledges.append({
            "id": f"active-{idx:05d}",
            "candidate_election_id": CE_PRES_1 if leader == 1 else CE_PRES_2,
            "sort_order": (idx % 5) + 1,
            "title": f"대통령 공약 {idx}",
            "category": "경제",
            "status": "active",
            "created_at": "2026-01-01T00:00:00Z",
            "fulfillment_rate": 0,
        })
    # Deleted 행 (공개·관리자 모두에서 제외되어야 함).
    for idx in range(deleted_count):
        pledges.append({
            "id": f"deleted-{idx:03d}",
            "candidate_election_id": CE_PRES_1,
            "sort_order": 1,
            "title": f"삭제 공약 {idx}",
            "category": "경제",
            "status": "deleted",
            "created_at": "2026-12-28T12:00:00Z",
            "fulfillment_rate": 0,
        })
    # 22대 국회의원 hidden pledges: newest created_at, sort_order 1..5.
    assembly_links = 300
    for c_idx in range(assembly_links):
        cid = f"33333333-3333-4333-8333-{c_idx:012d}"
        ce_id = f"ce-a{c_idx:03d}"
        candidates.append({"id": cid, "name": f"국회의원{c_idx}", "image": None})
        candidate_elections.append({
            "id": ce_id,
            "candidate_id": cid,
            "election_id": E_ASSEMBLY,
            "party": "국민의힘",
            "result": "당선",
            "candidate_number": 1,
            "district": f"지역구{c_idx}",
            "created_at": "2030-03-01T00:00:00Z",
        })
    for idx in range(hidden_count):
        link_idx = idx // 5
        pledges.append({
            "id": f"hidden-{idx:05d}",
            "candidate_election_id": f"ce-a{link_idx:03d}",
            "sort_order": (idx % 5) + 1,
            "title": f"국회의원 공약 {idx}",
            "category": "지역",
            "status": "hidden",
            "created_at": "2026-12-28T10:00:00Z",
            "fulfillment_rate": 0,
        })
    return {
        "elections": elections,
        "candidates": candidates,
        "candidate_elections": candidate_elections,
        "pledges": pledges,
        "terms": [],
        "pledge_nodes": [],
        "pledge_node_progress": [],
    }


class PromiseListTruncationTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def _get(self, path, fake, *, is_admin=False):
        with patch.object(app_module, "_session_is_admin", return_value=is_admin), patch.object(
            app_module, "_supabase_request", side_effect=fake.request
        ):
            return self.client.get(path)

    def test_public_promises_returns_all_640_active_with_1500_newest_hidden(self):
        fake = FakePostgREST(build_large_tables())
        active_ids = {f"active-{idx:05d}" for idx in range(640)}

        for query in ("", "?fields=compact"):
            app_module._api_cache.clear()
            resp = self._get(f"/api/promises{query}", fake)
            self.assertEqual(resp.status_code, 200, query)
            payload = resp.get_json() or {}
            self.assertEqual(payload.get("total"), 640, query)
            items = payload.get("promises") or []
            self.assertEqual(len(items), 640, query)
            returned_ids = {row["pledge_id"] for row in items}
            self.assertEqual(returned_ids, active_ids, query)
            # 후보 목록도 대통령 후보 2명만, 국회의원 후보는 0명.
            self.assertEqual({row["id"] for row in payload.get("candidates") or []}, {C_PRES_1, C_PRES_2}, query)
            body = resp.get_data(as_text=True)
            self.assertNotIn("hidden-", body)
            self.assertNotIn("국회의원", body)
            self.assertNotIn("deleted-", body)

        pledge_calls = [params for method, table, params in fake.calls if table == "pledges" and "pledge_nodes" not in str(params.get("select"))]
        self.assertTrue(pledge_calls)
        for params in pledge_calls:
            self.assertEqual(params.get("status"), "not.in.(hidden,deleted)")
            self.assertLessEqual(int(params.get("limit") or 0), 1000)

    def test_public_promises_paginates_past_1000_active_rows(self):
        tables = {
            "elections": [{"id": E_PRES, "election_type": "대통령", "title": 21, "election_date": "2025-06-03"}],
            "candidates": [{"id": C_PRES_1, "name": "이재명", "image": None}],
            "candidate_elections": [{"id": CE_PRES_1, "candidate_id": C_PRES_1, "election_id": E_PRES, "party": "더불어민주당", "result": "당선", "candidate_number": 1, "created_at": "2025-05-01T00:00:00Z"}],
            "pledges": [
                {"id": f"active-{idx:05d}", "candidate_election_id": CE_PRES_1, "sort_order": (idx % 5) + 1, "title": f"공약 {idx}", "category": "경제", "status": "active", "created_at": "2026-01-01T00:00:00Z", "fulfillment_rate": 0}
                for idx in range(1200)
            ],
        }
        fake = FakePostgREST(tables)
        resp = self._get("/api/promises?fields=compact", fake)
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertEqual(payload.get("total"), 1200)
        self.assertEqual(len(payload.get("promises") or []), 1200)
        offsets = [str(params.get("offset")) for _, table, params in fake.calls if table == "pledges" and "pledge_nodes" not in str(params.get("select"))]
        self.assertIn("0", offsets)
        self.assertIn("1000", offsets)

    def test_admin_promises_still_sees_hidden_but_not_deleted(self):
        fake = FakePostgREST(build_large_tables(active_count=10, hidden_count=12, deleted_count=2))
        resp = self._get("/api/promises", fake, is_admin=True)
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        # admin: active 10 + hidden 12 (deleted 2 excluded)
        self.assertEqual(payload.get("total"), 22)
        pledge_calls = [params for _, table, params in fake.calls if table == "pledges" and "pledge_nodes" not in str(params.get("select"))]
        self.assertTrue(pledge_calls)
        self.assertEqual(pledge_calls[0].get("status"), "not.in.(deleted)")

    def test_politicians_list_paginates_past_1000_candidates(self):
        tables = {
            "elections": [
                {"id": E_PRES, "election_type": "대통령", "title": 21, "election_date": "2025-06-03"},
                {"id": E_ASSEMBLY, "election_type": "국회의원", "title": 22, "election_date": "2030-04-10"},
            ],
            "candidates": (
                [{"id": C_PRES_1, "name": "가나다", "image": None}, {"id": C_PRES_2, "name": "하하하", "image": None}]
                + [{"id": f"44444444-4444-4444-8444-{idx:012d}", "name": f"국회{idx:04d}", "image": None} for idx in range(1150)]
            ),
            "candidate_elections": [
                {"id": "ce-p1", "candidate_id": C_PRES_1, "election_id": E_PRES, "party": "A", "result": "당선", "is_elect": True, "created_at": "2025-05-01T00:00:00Z"},
                {"id": "ce-p2", "candidate_id": C_PRES_2, "election_id": E_PRES, "party": "B", "result": "낙선", "is_elect": False, "created_at": "2025-05-01T00:00:00Z"},
            ] + [
                {"id": f"ce-a{idx:04d}", "candidate_id": f"44444444-4444-4444-8444-{idx:012d}", "election_id": E_ASSEMBLY, "party": "C", "result": "당선", "is_elect": True, "created_at": "2030-03-01T00:00:00Z"}
                for idx in range(1150)
            ],
            "terms": [],
        }
        fake = FakePostgREST(tables)
        resp = self._get("/api/politicians", fake)
        self.assertEqual(resp.status_code, 200)
        rows = (resp.get_json() or {}).get("politicians") or []
        self.assertEqual({row["id"] for row in rows}, {C_PRES_1, C_PRES_2})
        self.assertNotIn("국회0", resp.get_data(as_text=True))

    def test_progress_overview_paginates_past_1000_candidate_elections(self):
        candidates = [{"id": C_PRES_1, "name": "이재명", "image": None}]
        ce_rows = [{"id": CE_PRES_1, "candidate_id": C_PRES_1, "election_id": E_PRES, "party": "더불어민주당", "result": "당선", "is_elect": True, "candidate_number": 1, "created_at": "2025-05-01T00:00:00Z"}]
        for idx in range(1050):
            candidates.append({"id": f"55555555-5555-4555-8555-{idx:012d}", "name": f"국회{idx}", "image": None})
            ce_rows.append({"id": f"ce-x{idx:04d}", "candidate_id": f"55555555-5555-4555-8555-{idx:012d}", "election_id": E_ASSEMBLY, "party": "C", "result": "당선", "is_elect": True, "candidate_number": 1, "created_at": "2026-12-28T10:00:00Z"})
        tables = {
            "elections": [
                {"id": E_PRES, "election_type": "대통령", "title": 21, "election_date": "2025-06-03"},
                {"id": E_ASSEMBLY, "election_type": "국회의원", "title": 22, "election_date": "2030-04-10"},
            ],
            "candidates": candidates,
            "candidate_elections": ce_rows,
            "pledges": [],
            "pledge_nodes": [],
            "pledge_node_progress": [],
        }
        fake = FakePostgREST(tables)
        resp = self._get("/api/progress-overview?limit=200", fake)
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertEqual(payload.get("total"), 1)
        rows = payload.get("rows") or []
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["candidate_election_id"], CE_PRES_1)
        self.assertEqual(rows[0]["election_type"], "대통령")

    def test_sitemap_paginates_past_hidden_and_never_lists_hidden_pledges(self):
        tables = build_large_tables(active_count=640, hidden_count=1500, deleted_count=2)
        fake = FakePostgREST(tables)
        resp = self._get("/sitemap.xml", fake)
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        # 10 static (incl. /methodology) + 2 대통령 politicians + 640 active winner pledges
        self.assertEqual(body.count("<url>"), 10 + 2 + 640)
        self.assertNotIn("hidden-", body)
        self.assertNotIn("deleted-", body)
        self.assertNotIn("국회의원", body)


class CdnCacheHeaderTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def test_defaults_raised(self):
        self.assertEqual(app_module.PUBLIC_API_CACHE_S_MAXAGE_SECONDS, 1800)
        self.assertEqual(app_module.PUBLIC_API_CACHE_STALE_WHILE_REVALIDATE_SECONDS, 86400)

    def test_public_api_headers_have_long_ttl_and_cdn_cache_control(self):
        fake = FakePostgREST(build_large_tables(active_count=4, hidden_count=4, deleted_count=0))
        expected_cache = "public, max-age=0, s-maxage=1800, stale-while-revalidate=86400"
        expected_cdn = "public, s-maxage=1800, stale-while-revalidate=86400"
        for path in ("/api/politicians", "/api/promises", "/api/promises?fields=compact", "/api/progress-overview?limit=200"):
            app_module._api_cache.clear()
            with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
                app_module, "_supabase_request", side_effect=fake.request
            ):
                resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, path)
            self.assertEqual(resp.headers.get("Cache-Control"), expected_cache, path)
            self.assertEqual(resp.headers.get("CDN-Cache-Control"), expected_cdn, path)
            self.assertNotIn("Cookie", resp.headers.get("Vary", ""), path)

    def test_authenticated_and_non_public_paths_never_get_public_or_cdn_cache(self):
        fake = FakePostgREST(build_large_tables(active_count=2, hidden_count=0, deleted_count=0))
        with self.client.session_transaction() as sess:
            sess["user_id"] = "user-1"
            sess["email"] = "user@example.com"
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake.request
        ):
            authed = self.client.get("/api/politicians")
        self.assertEqual(authed.status_code, 200)
        self.assertIn("no-store", authed.headers.get("Cache-Control", ""))
        self.assertNotIn("public", authed.headers.get("Cache-Control", ""))
        self.assertNotIn("CDN-Cache-Control", authed.headers)

        # Non-listed API paths stay no-store for anonymous callers too.
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake.request
        ):
            detail = self.client.get(f"/api/politicians/{C_PRES_1}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn("no-store", detail.headers.get("Cache-Control", ""))
        self.assertNotIn("public", detail.headers.get("Cache-Control", ""))
        self.assertNotIn("CDN-Cache-Control", detail.headers)

        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake.request
        ):
            for path in ("/api/mypage/profile", "/api/admin/pledges/x", "/api/pledges/source-library"):
                resp = self.client.get(path)
                self.assertIn("no-store", resp.headers.get("Cache-Control", ""), path)
                self.assertNotIn("CDN-Cache-Control", resp.headers, path)

    def test_mutating_methods_and_error_statuses_stay_no_store(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            response = Response("{}", mimetype="application/json")
            http_security_service.apply_cache_policy(
                response,
                method=method,
                path="/api/politicians",
                endpoint="test",
                status_code=200,
                query_v=None,
                has_user_session=False,
                response_mimetype="application/json",
                sensitive_prefixes=app_module.SENSITIVE_CACHE_PATH_PREFIXES,
                static_versioned_max_age_seconds=0,
                static_default_max_age_seconds=0,
                public_page_cache_max_age_seconds=120,
                public_page_cache_s_maxage_seconds=1800,
                public_api_cache_paths=app_module.PUBLIC_API_CACHE_PATHS,
                public_api_cache_path_prefixes=app_module.PUBLIC_API_CACHE_PATH_PREFIXES,
                public_api_cache_s_maxage_seconds=app_module.PUBLIC_API_CACHE_S_MAXAGE_SECONDS,
                public_api_cache_swr_seconds=app_module.PUBLIC_API_CACHE_STALE_WHILE_REVALIDATE_SECONDS,
                public_page_cache_swr_seconds=86400,
            )
            self.assertIn("no-store", response.headers.get("Cache-Control", ""), method)
            self.assertNotIn("public", response.headers.get("Cache-Control", ""), method)
            self.assertNotIn("CDN-Cache-Control", response.headers, method)

        error_response = Response("{}", mimetype="application/json")
        http_security_service.apply_cache_policy(
            error_response,
            method="GET",
            path="/api/politicians",
            endpoint="test",
            status_code=503,
            query_v=None,
            has_user_session=False,
            response_mimetype="application/json",
            sensitive_prefixes=app_module.SENSITIVE_CACHE_PATH_PREFIXES,
            static_versioned_max_age_seconds=0,
            static_default_max_age_seconds=0,
            public_page_cache_max_age_seconds=120,
            public_page_cache_s_maxage_seconds=1800,
            public_api_cache_paths=app_module.PUBLIC_API_CACHE_PATHS,
            public_api_cache_path_prefixes=app_module.PUBLIC_API_CACHE_PATH_PREFIXES,
            public_api_cache_s_maxage_seconds=app_module.PUBLIC_API_CACHE_S_MAXAGE_SECONDS,
            public_api_cache_swr_seconds=app_module.PUBLIC_API_CACHE_STALE_WHILE_REVALIDATE_SECONDS,
            public_page_cache_swr_seconds=86400,
        )
        self.assertIn("no-store", error_response.headers.get("Cache-Control", ""))
        self.assertNotIn("CDN-Cache-Control", error_response.headers)

    def test_public_html_pages_use_long_swr_and_elections_is_not_sensitive(self):
        self.assertFalse(http_security_service.is_sensitive_cache_path("/elections", app_module.SENSITIVE_CACHE_PATH_PREFIXES))
        self.assertFalse(http_security_service.is_sensitive_cache_path("/promises/abc", app_module.SENSITIVE_CACHE_PATH_PREFIXES))
        for sensitive in ("/election", "/election/step2", "/pledge", "/pledge/paste-guide", "/candidate", "/mypage", "/login", "/admin/x", "/api/x"):
            self.assertTrue(http_security_service.is_sensitive_cache_path(sensitive, app_module.SENSITIVE_CACHE_PATH_PREFIXES), sensitive)

        with patch.object(app_module, "PUBLIC_PAGE_CACHE_MAX_AGE_SECONDS", 120), patch.object(
            app_module, "PUBLIC_PAGE_CACHE_S_MAXAGE_SECONDS", 1800
        ), patch.object(app_module, "PUBLIC_PAGE_CACHE_STALE_WHILE_REVALIDATE_SECONDS", 86400):
            for path in ("/", "/scorecard", "/compare", "/methodology"):
                app_module._api_cache.clear()
                resp = self.client.get(path)
                self.assertEqual(resp.status_code, 200, path)
                self.assertEqual(
                    resp.headers.get("Cache-Control"),
                    "public, max-age=120, s-maxage=1800, stale-while-revalidate=86400",
                    path,
                )
                self.assertEqual(
                    resp.headers.get("CDN-Cache-Control"),
                    "public, s-maxage=1800, stale-while-revalidate=86400",
                    path,
                )
                self.assertIn("Accept-Encoding", resp.headers.get("Vary", ""), path)
                self.assertNotIn("Cookie", resp.headers.get("Vary", ""), path)

        for path, dest in (("/elections", "/"), ("/promises", "/scorecard")):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response.headers["Location"], dest)

        # Sensitive pages keep no-store even with the public page policy on.
        with patch.object(app_module, "PUBLIC_PAGE_CACHE_MAX_AGE_SECONDS", 120), patch.object(
            app_module, "PUBLIC_PAGE_CACHE_S_MAXAGE_SECONDS", 1800
        ), patch.object(app_module, "PUBLIC_PAGE_CACHE_STALE_WHILE_REVALIDATE_SECONDS", 86400):
            resp = self.client.get("/pledge/paste-guide")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("no-store", resp.headers.get("Cache-Control", ""))
            self.assertNotIn("CDN-Cache-Control", resp.headers)

    def test_promise_ssr_html_cache_policy_direct(self):
        response = Response("<html>ok</html>", mimetype="text/html")
        http_security_service.apply_cache_policy(
            response,
            method="GET",
            path="/promises/2c0d2fd4-c399-40ae-9ad4-98998002b129",
            endpoint="pledge_detail_page",
            status_code=200,
            query_v=None,
            has_user_session=False,
            response_mimetype="text/html",
            sensitive_prefixes=app_module.SENSITIVE_CACHE_PATH_PREFIXES,
            static_versioned_max_age_seconds=31536000,
            static_default_max_age_seconds=3600,
            public_page_cache_max_age_seconds=120,
            public_page_cache_s_maxage_seconds=1800,
            public_api_cache_paths=app_module.PUBLIC_API_CACHE_PATHS,
            public_api_cache_path_prefixes=app_module.PUBLIC_API_CACHE_PATH_PREFIXES,
            public_api_cache_s_maxage_seconds=1800,
            public_api_cache_swr_seconds=86400,
            public_page_cache_swr_seconds=86400,
        )
        self.assertEqual(
            response.headers.get("Cache-Control"),
            "public, max-age=120, s-maxage=1800, stale-while-revalidate=86400",
        )
        self.assertEqual(
            response.headers.get("CDN-Cache-Control"),
            "public, s-maxage=1800, stale-while-revalidate=86400",
        )


if __name__ == "__main__":
    unittest.main()
