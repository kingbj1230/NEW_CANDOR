import os
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module


def _in_filter_values(raw_filter):
    text = str(raw_filter or "")
    if not text.startswith("in.(") or not text.endswith(")"):
        return set()
    inner = text[4:-1]
    return {part.strip().strip('"') for part in inner.split(",") if part.strip()}


def _page(rows, query_params, max_rows=1000):
    params = dict(query_params or {})
    try:
        limit = int(params.get("limit") or max_rows)
    except (TypeError, ValueError):
        limit = max_rows
    try:
        offset = max(0, int(params.get("offset") or 0))
    except (TypeError, ValueError):
        offset = 0
    size = min(limit, max_rows)
    return [dict(row) for row in rows[offset: offset + size]]


class _ProgressFixture:
    goal = {"id": "g-1", "pledge_id": "p-1", "parent_id": None, "content": "이행 방법"}
    promise = {"id": "pr-1", "pledge_id": "p-1", "parent_id": "g-1", "content": "약속 1"}

    @classmethod
    def leaf(cls, index, *, progress_rate=None, with_progress=True):
        node = {
            "id": f"l-{index}",
            "pledge_id": "p-1",
            "parent_id": "pr-1",
            "content": f"세부 {index}",
        }
        if with_progress:
            if progress_rate is None:
                node["progress"] = []
            else:
                node["progress"] = [
                    {
                        "id": f"pg-{index}",
                        "pledge_node_id": f"l-{index}",
                        "progress_rate": progress_rate,
                        "evaluation_date": "2026-01-01",
                        "created_at": f"2026-01-01T00:00:{index % 60:02d}Z",
                    }
                ]
        return node


class ProgressOverviewEmbeddedTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def test_overview_uses_embedded_snapshot_for_target_and_progress_counts(self):
        calls = []
        pledge_nodes = [
            dict(_ProgressFixture.goal),
            dict(_ProgressFixture.promise),
            _ProgressFixture.leaf(1, progress_rate=100),
            _ProgressFixture.leaf(2, progress_rate=80),
            _ProgressFixture.leaf(3, progress_rate=40),
            _ProgressFixture.leaf(4, with_progress=False),
            _ProgressFixture.leaf(5, with_progress=False),
        ]

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            calls.append((method, table, dict(query_params or {})))
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": "c-1", "name": "이재명", "image": None}]
            if table == "candidate_elections":
                return [
                    {
                        "id": "ce-1",
                        "candidate_id": "c-1",
                        "election_id": "e-1",
                        "party": "더불어민주당",
                        "result": "당선",
                        "candidate_number": 1,
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ]
            if table == "elections":
                return [
                    {
                        "id": "e-1",
                        "election_type": "대통령",
                        "title": 21,
                        "election_date": "2025-06-03",
                    }
                ]
            if table == "pledges":
                return [
                    {
                        "id": "p-1",
                        "candidate_election_id": "ce-1",
                        "status": "active",
                        "pledge_nodes": pledge_nodes,
                    }
                ]
            if table == "pledge_nodes":
                return []
            if table == "pledge_node_progress":
                return []
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.get("/api/progress-overview?limit=200&offset=0")

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        row = (payload.get("rows") or [])[0]
        self.assertEqual(row["candidate_name"], "이재명")
        self.assertEqual(row["target_count"], 5)
        self.assertEqual(row["evaluated_count"], 3)
        self.assertEqual(row["avg_progress"], 3.67)
        # The fix: no separate pledge_nodes query (which was capped at 1,000 rows);
        # the pledge tree and progress come from the PostgREST embed.
        self.assertFalse([call for call in calls if call[1] == "pledge_nodes"])
        embedded_pledge_calls = [
            call for call in calls
            if call[1] == "pledges" and "pledge_nodes" in str(call[2].get("select") or "")
        ]
        self.assertTrue(embedded_pledge_calls)

    def test_overview_hides_hidden_pledges_for_public_but_shows_for_admin(self):
        visible_nodes = [
            dict(_ProgressFixture.goal),
            dict(_ProgressFixture.promise),
            _ProgressFixture.leaf(1, progress_rate=100),
        ]

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": "c-1", "name": "이재명", "image": None}]
            if table == "candidate_elections":
                return [
                    {
                        "id": "ce-1",
                        "candidate_id": "c-1",
                        "election_id": "e-1",
                        "party": "당",
                        "result": "당선",
                        "candidate_number": 1,
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ]
            if table == "elections":
                return [{"id": "e-1", "election_type": "대통령", "title": 21, "election_date": "2025-06-03"}]
            if table == "pledges":
                return [
                    {
                        "id": "p-1",
                        "candidate_election_id": "ce-1",
                        "status": "active",
                        "pledge_nodes": visible_nodes,
                    },
                    {
                        "id": "p-hidden",
                        "candidate_election_id": "ce-1",
                        "status": "hidden",
                        "pledge_nodes": [
                            {"id": "g-h", "pledge_id": "p-hidden", "parent_id": None, "content": "이행 방법"},
                            {"id": "pr-h", "pledge_id": "p-hidden", "parent_id": "g-h", "content": "숨김 약속"},
                            {
                                "id": "l-h",
                                "pledge_id": "p-hidden",
                                "parent_id": "pr-h",
                                "content": "숨김 세부",
                                "progress": [
                                    {
                                        "id": "pg-h",
                                        "pledge_node_id": "l-h",
                                        "progress_rate": 100,
                                        "evaluation_date": "2026-01-01",
                                        "created_at": "2026-01-01T00:00:00Z",
                                    }
                                ],
                            },
                        ],
                    },
                ]
            return []

        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake_supabase_request
        ):
            public_resp = self.client.get("/api/progress-overview?limit=200")

        public_row = (public_resp.get_json() or {}).get("rows")[0]
        self.assertEqual(public_row["target_count"], 1)

        app_module._api_cache.clear()
        with patch.object(app_module, "_session_is_admin", return_value=True), patch.object(
            app_module, "_supabase_request", side_effect=fake_supabase_request
        ):
            admin_resp = self.client.get("/api/progress-overview?limit=200")

        admin_row = (admin_resp.get_json() or {}).get("rows")[0]
        self.assertEqual(admin_row["target_count"], 2)


class ProgressOverviewFallbackPaginationTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def test_fallback_paginates_pledge_nodes_and_progress_past_1000_row_cap(self):
        leaf_count = 1205
        all_nodes = [
            {"id": "g-1", "pledge_id": "p-1", "parent_id": None, "content": "이행 방법", "node_type": "goal", "name": "goal", "level": 1, "sort_order": 0},
            {"id": "pr-1", "pledge_id": "p-1", "parent_id": "g-1", "content": "약속 1", "node_type": "strategy", "name": "promise", "level": 2, "sort_order": 0},
        ]
        for idx in range(1, leaf_count + 1):
            all_nodes.append(
                {
                    "id": f"l-{idx}",
                    "pledge_id": "p-1",
                    "parent_id": "pr-1",
                    "content": f"세부 {idx}",
                    "node_type": "action",
                    "name": "item",
                    "level": 3,
                    "sort_order": idx,
                }
            )
        all_progress = [
            {
                "id": f"pg-{idx}",
                "pledge_node_id": f"l-{idx}",
                "progress_rate": 100,
                "evaluation_date": "2026-01-01",
                "created_at": "2026-01-01T00:00:00Z",
            }
            for idx in range(1, 1001)
        ]
        seen_offsets = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            params = dict(query_params or {})
            select_text = str(params.get("select") or "")
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": "c-1", "name": "이재명", "image": None}]
            if table == "candidate_elections":
                return [
                    {
                        "id": "ce-1",
                        "candidate_id": "c-1",
                        "election_id": "e-1",
                        "party": "당",
                        "result": "당선",
                        "candidate_number": 1,
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ]
            if table == "elections":
                return [{"id": "e-1", "election_type": "대통령", "title": 21, "election_date": "2025-06-03"}]
            if table == "pledges":
                if "pledge_nodes" in select_text:
                    raise RuntimeError(
                        'Supabase request failed (400): {"code":"PGRST200","message":"Could not find a relationship in the schema cache"}'
                    )
                return _page([
                    {"id": "p-1", "candidate_election_id": "ce-1", "status": "active", "created_at": "2026-01-01T00:00:00Z"}
                ], params)
            if table == "pledge_nodes":
                seen_offsets.append(params.get("offset"))
                return _page(all_nodes, params)
            if table == "pledge_node_progress":
                # Simulate the caller passing node-id chunks; filtering is not
                # needed for this fixture because every row belongs to a leaf.
                return _page(all_progress, params)
            return []

        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake_supabase_request
        ):
            resp = self.client.get("/api/progress-overview?limit=200")

        self.assertEqual(resp.status_code, 200)
        row = (resp.get_json() or {}).get("rows")[0]
        self.assertEqual(row["target_count"], leaf_count)
        self.assertEqual(row["evaluated_count"], 1000)
        self.assertEqual(row["avg_progress"], 5.0)
        self.assertIn("1000", seen_offsets)


class PublicApiCacheTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def _politicians_fake(self, calls):
        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            calls.append((method, table, dict(query_params or {})))
            if method != "GET":
                return []
            if table == "candidates":
                return [
                    {"id": "c-1", "name": "윤보선", "image": None},
                    {"id": "c-2", "name": "김대중", "image": None},
                    {"id": "c-3", "name": "강지원", "image": None},
                ]
            if table == "candidate_elections":
                return [
                    {"id": "ce-1", "candidate_id": "c-1", "election_id": "e-old", "party": "Old", "result": "당선", "created_at": "1960-01-01T00:00:00Z"},
                    {"id": "ce-2", "candidate_id": "c-1", "election_id": "e-new", "party": "New", "result": "낙선", "created_at": "1967-01-01T00:00:00Z"},
                    {"id": "ce-3", "candidate_id": "c-2", "election_id": "e-old", "party": "P", "result": "당선", "created_at": "1997-01-01T00:00:00Z"},
                    {"id": "ce-4", "candidate_id": "c-3", "election_id": "e-new", "party": "P2", "result": "낙선", "created_at": "2022-01-01T00:00:00Z"},
                ]
            if table == "terms":
                return []
            if table == "elections":
                return [
                    {"id": "e-old", "title": 4, "election_date": "1960-03-15"},
                    {"id": "e-new", "title": 6, "election_date": "1967-05-03"},
                ]
            return []

        return fake_supabase_request

    def test_politicians_includes_ever_elected_and_public_cdn_cache_header(self):
        calls = []
        fake = self._politicians_fake(calls)

        with patch.object(app_module, "_supabase_request", side_effect=fake):
            resp = self.client.get("/api/politicians")

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        by_name = {row["name"]: row for row in payload.get("politicians") or []}
        self.assertEqual(by_name["윤보선"]["result"], "낙선")
        self.assertTrue(by_name["윤보선"]["ever_elected"])
        self.assertTrue(by_name["김대중"]["ever_elected"])
        self.assertFalse(by_name["강지원"]["ever_elected"])
        self.assertIn("public", resp.headers.get("Cache-Control", ""))
        self.assertIn("s-maxage=1800", resp.headers.get("Cache-Control", ""))
        self.assertIn("stale-while-revalidate=86400", resp.headers.get("Cache-Control", ""))
        # Vercel CDN will not store a response that varies on Cookie.
        self.assertNotIn("Cookie", resp.headers.get("Vary", ""))

        call_count_after_first = len(calls)
        with patch.object(app_module, "_supabase_request", side_effect=fake):
            second = self.client.get("/api/politicians")
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.get_json(), payload)
        self.assertEqual(len(calls), call_count_after_first)

    def test_authenticated_requests_are_never_public_cached(self):
        calls = []
        fake = self._politicians_fake(calls)
        with patch.object(app_module, "_supabase_request", side_effect=fake):
            self.client.get("/api/politicians")

        with self.client.session_transaction() as sess:
            sess["user_id"] = "user-1"
            sess["email"] = "user@example.com"

        with patch.object(app_module, "_supabase_request", side_effect=fake):
            resp = self.client.get("/api/politicians")
        cache_control = resp.headers.get("Cache-Control", "")
        self.assertIn("no-store", cache_control)
        self.assertNotIn("public", cache_control)

    def test_other_public_apis_get_cdn_cache_only_when_anonymous(self):
        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method != "GET":
                return []
            return []

        # /api/promises empty
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake_supabase_request
        ):
            promises = self.client.get("/api/promises")
        self.assertEqual(promises.status_code, 200)
        self.assertIn("s-maxage=1800", promises.headers.get("Cache-Control", ""))

        app_module._api_cache.clear()
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake_supabase_request
        ):
            overview = self.client.get("/api/progress-overview?limit=200")
        self.assertEqual(overview.status_code, 200)
        self.assertIn("s-maxage=1800", overview.headers.get("Cache-Control", ""))

        # Authenticated /api/promises stays no-store.
        app_module._api_cache.clear()
        with self.client.session_transaction() as sess:
            sess["user_id"] = "user-1"
            sess["email"] = "user@example.com"
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake_supabase_request
        ):
            authed = self.client.get("/api/promises")
        self.assertIn("no-store", authed.headers.get("Cache-Control", ""))
        self.assertNotIn("public", authed.headers.get("Cache-Control", ""))

        # Non-listed API endpoints remain no-store for anonymous callers too.
        from flask import Response
        from services import http_security_service

        response = Response("{}", mimetype="application/json")
        http_security_service.apply_cache_policy(
            response,
            method="GET",
            path="/api/politicians/abc",
            endpoint="api_politician_detail",
            status_code=200,
            query_v=None,
            has_user_session=False,
            response_mimetype="application/json",
            sensitive_prefixes=app_module.SENSITIVE_CACHE_PATH_PREFIXES,
            static_versioned_max_age_seconds=0,
            static_default_max_age_seconds=0,
            public_page_cache_max_age_seconds=0,
            public_page_cache_s_maxage_seconds=0,
            public_api_cache_paths=app_module.PUBLIC_API_CACHE_PATHS,
            public_api_cache_path_prefixes=app_module.PUBLIC_API_CACHE_PATH_PREFIXES,
            public_api_cache_s_maxage_seconds=1800,
            public_api_cache_swr_seconds=86400,
        )
        self.assertNotIn("public", response.headers.get("Cache-Control", ""))
        self.assertIn("no-store", response.headers.get("Cache-Control", ""))


if __name__ == "__main__":
    unittest.main()
