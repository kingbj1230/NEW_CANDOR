import os
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
import routes.candidate as candidate_routes
from services.http_security_service import build_csp_header
from services.pledge_read_service import (
    attach_pledge_tree_rows,
    correct_stale_planned_status,
    derive_progress_status_from_rate,
)


ADSENSE_HOSTS = (
    "https://*.googlesyndication.com",
    "https://*.doubleclick.net",
    "https://adservice.google.com",
    "https://ep1.adtrafficquality.google",
    "https://ep2.adtrafficquality.google",
    "https://fundingchoicesmessages.google.com",
)


class PromiseProgressRateRecomputeTests(unittest.TestCase):
    """P0: /api/promises progress_rate comes from real leaf evaluations."""

    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    @staticmethod
    def _embedded_fixture():
        return [
            {
                "id": "p-legacy",
                "pledge_nodes": [
                    {"id": "g-1", "pledge_id": "p-legacy", "parent_id": None, "content": "이행 방법"},
                    {"id": "pr-1", "pledge_id": "p-legacy", "parent_id": "g-1", "content": "약속 1"},
                    {
                        "id": "l-1",
                        "pledge_id": "p-legacy",
                        "parent_id": "pr-1",
                        "content": "세부 1",
                        "progress": [
                            {"id": "pg-1", "pledge_node_id": "l-1", "progress_rate": 70, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"}
                        ],
                    },
                    {
                        "id": "l-2",
                        "pledge_id": "p-legacy",
                        "parent_id": "pr-1",
                        "content": "세부 2",
                        "progress": [
                            {"id": "pg-2", "pledge_node_id": "l-2", "progress_rate": 90, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"}
                        ],
                    },
                ],
            },
            {
                "id": "p-legacy-score-scale",
                "pledge_nodes": [
                    {"id": "g-2", "pledge_id": "p-legacy-score-scale", "parent_id": None, "content": "이행 방법"},
                    {"id": "pr-2", "pledge_id": "p-legacy-score-scale", "parent_id": "g-2", "content": "약속 2"},
                    {
                        "id": "l-3",
                        "pledge_id": "p-legacy-score-scale",
                        "parent_id": "pr-2",
                        "content": "세부 3",
                        "progress": [
                            {"id": "pg-3", "pledge_node_id": "l-3", "progress_rate": 3.5, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"}
                        ],
                    },
                    {
                        "id": "l-4",
                        "pledge_id": "p-legacy-score-scale",
                        "parent_id": "pr-2",
                        "content": "세부 4",
                        "progress": [
                            {"id": "pg-4", "pledge_node_id": "l-4", "progress_rate": 4.0, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"}
                        ],
                    },
                ],
            },
            {
                "id": "p-real-zero",
                "pledge_nodes": [
                    {"id": "g-3", "pledge_id": "p-real-zero", "parent_id": None, "content": "이행 방안"},
                    {"id": "pr-3", "pledge_id": "p-real-zero", "parent_id": "g-3", "content": "약속 3"},
                    {
                        "id": "l-5",
                        "pledge_id": "p-real-zero",
                        "parent_id": "pr-3",
                        "content": "세부 5",
                        "progress": [
                            {"id": "pg-5", "pledge_node_id": "l-5", "progress_rate": 0, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"}
                        ],
                    },
                ],
            },
            {
                "id": "p-unevaluated",
                "pledge_nodes": [
                    {"id": "g-4", "pledge_id": "p-unevaluated", "parent_id": None, "content": "이행 방법"},
                    {"id": "pr-4", "pledge_id": "p-unevaluated", "parent_id": "g-4", "content": "약속 4"},
                    {"id": "l-6", "pledge_id": "p-unevaluated", "parent_id": "pr-4", "content": "세부 6", "progress": []},
                ],
            },
        ]

    @staticmethod
    def _base_fake(embedded_pledges):
        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            select_text = str((query_params or {}).get("select") or "")
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": "11111111-1111-4111-8111-111111111111", "name": "Alice"}]
            if table == "candidate_elections":
                return [
                    {
                        "id": 1,
                        "candidate_id": "11111111-1111-4111-8111-111111111111",
                        "election_id": 1,
                        "party": "Party A",
                        "result": "당선",
                        "candidate_number": 1,
                    }
                ]
            if table == "elections":
                return [{"id": 1, "election_type": "대통령", "title": 19, "election_date": "2017-05-09"}]
            if table == "pledges":
                if "pledge_nodes" in select_text:
                    return [dict(row) for row in embedded_pledges]
                return [
                    {"id": "p-legacy", "candidate_election_id": 1, "sort_order": 1, "title": "Legacy evaluated", "category": "경제", "status": "active", "created_at": "2026-01-04T00:00:00Z", "fulfillment_rate": 0},
                    {"id": "p-legacy-score-scale", "candidate_election_id": 1, "sort_order": 2, "title": "Legacy score scale", "category": "복지", "status": "active", "created_at": "2026-01-03T00:00:00Z", "fulfillment_rate": 0},
                    {"id": "p-real-zero", "candidate_election_id": 1, "sort_order": 3, "title": "Real zero", "category": "교육", "status": "active", "created_at": "2026-01-02T00:00:00Z", "fulfillment_rate": 0},
                    {"id": "p-unevaluated", "candidate_election_id": 1, "sort_order": 4, "title": "Unevaluated", "category": "국방", "status": "active", "created_at": "2026-01-01T00:00:00Z", "fulfillment_rate": 0},
                ]
            return []

        return fake_supabase_request

    def test_legacy_zero_fulfillment_rate_uses_real_leaf_average(self):
        fake = self._base_fake(self._embedded_fixture())
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake
        ):
            resp = self.client.get("/api/promises")

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        cards = {card["pledge_id"]: card for card in payload.get("promises") or []}

        legacy = cards["p-legacy"]
        self.assertEqual(legacy["evaluated_count"], 2)
        self.assertEqual(legacy["target_count"], 2)
        self.assertEqual(legacy["progress_rate"], 4.0)  # (3.5 + 4.5) / 2

        score_scale = cards["p-legacy-score-scale"]
        self.assertEqual(score_scale["evaluated_count"], 2)
        self.assertEqual(score_scale["progress_rate"], 3.75)  # (3.5 + 4.0) / 2

        real_zero = cards["p-real-zero"]
        self.assertEqual(real_zero["evaluated_count"], 1)
        self.assertEqual(real_zero["progress_rate"], 0.0)  # a genuine 0-point evaluation

        unevaluated = cards["p-unevaluated"]
        self.assertEqual(unevaluated["evaluated_count"], 0)
        self.assertEqual(unevaluated["progress_rate"], 0.0)  # old contract for unevaluated rows

        # Every evaluated card with a positive score reports a non-zero rate.
        for card in cards.values():
            if card["evaluated_count"] > 0 and card["pledge_id"] in {"p-legacy", "p-legacy-score-scale"}:
                self.assertGreater(card["progress_rate"], 0)

    def test_progress_rate_recomputed_via_paginated_fallback(self):
        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            select_text = str((query_params or {}).get("select") or "")
            if method != "GET":
                return []
            if table == "pledges":
                if "pledge_nodes" in select_text:
                    raise RuntimeError(
                        "Supabase request failed (400): "
                        "{\"code\":\"PGRST200\",\"message\":\"Could not find a relationship in the schema cache\"}"
                    )
                return [
                    {"id": "p-1", "candidate_election_id": 1, "sort_order": 1, "title": "Legacy", "category": "경제", "status": "active", "created_at": "2026-01-03T00:00:00Z", "fulfillment_rate": 0}
                ]
            if table == "candidates":
                return [{"id": "11111111-1111-4111-8111-111111111111", "name": "Alice"}]
            if table == "candidate_elections":
                return [{"id": 1, "candidate_id": "11111111-1111-4111-8111-111111111111", "election_id": 1, "party": "Party A", "result": "당선", "candidate_number": 1}]
            if table == "elections":
                return [{"id": 1, "election_type": "대통령", "title": 19, "election_date": "2017-05-09"}]
            if table == "pledge_nodes":
                return [
                    {"id": "g-1", "pledge_id": "p-1", "parent_id": None, "content": "이행 방법"},
                    {"id": "pr-1", "pledge_id": "p-1", "parent_id": "g-1", "content": "약속 1"},
                    {"id": "l-1", "pledge_id": "p-1", "parent_id": "pr-1", "content": "세부 1"},
                ]
            if table == "pledge_node_progress":
                return [
                    {"id": "pg-1", "pledge_node_id": "l-1", "progress_rate": 80, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"}
                ]
            return []

        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake_supabase_request
        ):
            resp = self.client.get("/api/promises")

        self.assertEqual(resp.status_code, 200)
        card = (resp.get_json() or {}).get("promises")[0]
        self.assertEqual(card["evaluated_count"], 1)
        self.assertEqual(card["progress_rate"], 4.0)


class CspAdsenseHostTests(unittest.TestCase):
    """P0: CSP allows the actual AdSense hosts per directive."""

    def _directives(self):
        csp = build_csp_header(
            "abc123",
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

    def test_adsense_hosts_added_to_required_directives(self):
        directives = self._directives()
        for directive in ("script-src", "connect-src", "frame-src"):
            tokens = directives[directive].split()
            for host in ADSENSE_HOSTS:
                self.assertIn(host, tokens, f"{host} missing from {directive}")
        # Existing hosts, nonce and sources stay.
        script_tokens = directives["script-src"].split()
        self.assertIn("'self'", script_tokens)
        self.assertIn("https://cdn.jsdelivr.net", script_tokens)
        self.assertIn("https://pagead2.googlesyndication.com", script_tokens)
        self.assertIn("'nonce-abc123'", script_tokens)
        self.assertNotIn("'strict-dynamic'", script_tokens)
        frame_tokens = directives["frame-src"].split()
        self.assertIn("'self'", frame_tokens)
        self.assertIn("https://googleads.g.doubleclick.net", frame_tokens)
        self.assertIn("https://tpc.googlesyndication.com", frame_tokens)
        self.assertEqual(directives["img-src"], "'self' data: https:")
        self.assertEqual(directives["default-src"], "'self'")
        self.assertEqual(directives["object-src"], "'none'")

    def test_live_response_header_contains_adsense_hosts(self):
        client = app_module.app.test_client()
        resp = client.get("/healthz")
        self.assertEqual(resp.status_code, 200)
        csp = resp.headers.get("Content-Security-Policy", "")
        self.assertTrue(csp)
        script_src = [part for part in csp.split(";") if part.strip().startswith("script-src")][0]
        for host in ADSENSE_HOSTS:
            self.assertIn(host, script_src)


class PlannedStatusDerivationTests(unittest.TestCase):
    """P1: legacy 'planned' rows with a score derive the PR #3 status on GET."""

    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()
        with candidate_routes._DETAIL_TREE_POSTPROCESS_CACHE_LOCK:
            candidate_routes._DETAIL_TREE_POSTPROCESS_CACHE.clear()

    def test_derive_rule_matches_save_path(self):
        self.assertEqual(derive_progress_status_from_rate(100), "completed")
        self.assertEqual(derive_progress_status_from_rate(5), "completed")
        self.assertEqual(derive_progress_status_from_rate(80), "in_progress")
        self.assertEqual(derive_progress_status_from_rate(3.5), "in_progress")
        self.assertEqual(derive_progress_status_from_rate(0), "planned")
        self.assertIsNone(derive_progress_status_from_rate(None))
        self.assertIsNone(derive_progress_status_from_rate("abc"))
        self.assertIsNone(derive_progress_status_from_rate(150))

    def test_only_planned_with_positive_score_is_corrected(self):
        self.assertEqual(correct_stale_planned_status(70, "planned"), "in_progress")
        self.assertEqual(correct_stale_planned_status(100, "planned"), "completed")
        self.assertEqual(correct_stale_planned_status(3.5, "planned"), "in_progress")
        self.assertEqual(correct_stale_planned_status(0, "planned"), "planned")
        self.assertEqual(correct_stale_planned_status(None, "planned"), "planned")
        self.assertEqual(correct_stale_planned_status(80, "in_progress"), "in_progress")
        self.assertEqual(correct_stale_planned_status(80, "failed"), "failed")
        self.assertEqual(correct_stale_planned_status(80, "suspended"), "suspended")
        self.assertIsNone(correct_stale_planned_status(None, None))

    def test_attach_pledge_tree_rows_corrects_progress_status(self):
        nodes = [
            {"id": "g-1", "pledge_id": "p-1", "parent_id": None, "node_type": "goal", "name": "goal", "content": "이행 방법", "level": 1, "sort_order": 0},
            {"id": "pr-1", "pledge_id": "p-1", "parent_id": "g-1", "node_type": "strategy", "name": "promise", "content": "약속", "level": 2, "sort_order": 0},
            {"id": "l-1", "pledge_id": "p-1", "parent_id": "pr-1", "node_type": "action", "name": "item", "content": "세부 1", "level": 3, "sort_order": 0},
            {"id": "l-2", "pledge_id": "p-1", "parent_id": "pr-1", "node_type": "action", "name": "item", "content": "세부 2", "level": 3, "sort_order": 1},
            {"id": "l-3", "pledge_id": "p-1", "parent_id": "pr-1", "node_type": "action", "name": "item", "content": "세부 3", "level": 3, "sort_order": 2},
            {"id": "l-4", "pledge_id": "p-1", "parent_id": "pr-1", "node_type": "action", "name": "item", "content": "세부 4", "level": 3, "sort_order": 3},
        ]
        progress_rows = [
            {"id": "pg-1", "pledge_node_id": "l-1", "progress_rate": 70, "status": "planned", "evaluation_date": "2026-12-15", "created_at": "2026-12-15T00:00:00Z"},
            {"id": "pg-2", "pledge_node_id": "l-2", "progress_rate": 100, "status": "planned", "evaluation_date": "2026-12-15", "created_at": "2026-12-15T00:00:00Z"},
            {"id": "pg-3", "pledge_node_id": "l-3", "progress_rate": 0, "status": "planned", "evaluation_date": "2026-12-15", "created_at": "2026-12-15T00:00:00Z"},
            {"id": "pg-4", "pledge_node_id": "l-4", "progress_rate": 80, "status": "failed", "evaluation_date": "2026-12-15", "created_at": "2026-12-15T00:00:00Z"},
        ]

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method != "GET":
                return []
            if table == "pledge_nodes":
                return [dict(row) for row in nodes]
            if table == "pledge_node_progress":
                return [dict(row) for row in progress_rows]
            return []

        pledges = [{"id": "p-1"}]
        attach_pledge_tree_rows(
            pledges,
            to_in_filter=app_module._to_in_filter,
            supabase_request=fake_supabase_request,
            fetch_node_source_rows=lambda _f: [],
            fetch_pledge_source_rows=lambda _f: [],
            safe_int=app_module._safe_int,
            is_leaf_node=app_module._is_leaf_node,
            is_missing_schema_runtime_error=app_module._is_missing_schema_runtime_error,
        )
        leaves = pledges[0]["goals"][0]["children"][0]["children"]
        self.assertEqual(leaves[0]["progress_status"], "in_progress")
        self.assertEqual(leaves[0]["progress_history"][0]["status"], "in_progress")
        self.assertEqual(leaves[1]["progress_status"], "completed")
        self.assertEqual(leaves[2]["progress_status"], "planned")  # genuine 0 score stays planned
        self.assertEqual(leaves[3]["progress_status"], "failed")  # non-planned status untouched
        self.assertEqual(leaves[0]["progress_rate"], 70)  # raw rate is not rewritten

    def _detail_fake(self):
        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            select_text = str((query_params or {}).get("select") or "")
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": "11111111-1111-4111-8111-111111111111", "name": "Moon", "image": None}]
            if table == "candidate_elections":
                if "election:elections" in select_text:
                    return [
                        {
                            "id": "ce-1",
                            "candidate_id": "11111111-1111-4111-8111-111111111111",
                            "election_id": "e-1",
                            "party": "Party",
                            "result": "당선",
                            "is_elect": True,
                            "candidate_number": 1,
                            "created_at": "2026-01-01T00:00:00Z",
                            "election": {"id": "e-1", "election_type": "대통령", "title": "19", "election_date": "2017-05-09"},
                            "pledges": [
                                {
                                    "id": "p-1",
                                    "candidate_election_id": "ce-1",
                                    "sort_order": 1,
                                    "title": "Pledge 1",
                                    "raw_text": "Body",
                                    "category": "경제",
                                    "status": "active",
                                    "created_at": "2026-01-02T00:00:00Z",
                                    "fulfillment_rate": 0,
                                }
                            ],
                        }
                    ]
                return [{"id": "ce-1"}]
            if table == "pledges":
                return [
                    {
                        "id": "p-1",
                        "candidate_election_id": "ce-1",
                        "sort_order": 1,
                        "title": "Pledge 1",
                        "raw_text": "Body",
                        "category": "경제",
                        "status": "active",
                        "created_at": "2026-01-02T00:00:00Z",
                        "fulfillment_rate": 0,
                    }
                ]
            if table == "pledge_nodes":
                return [
                    {"id": "g-1", "pledge_id": "p-1", "parent_id": None, "node_type": "goal", "name": "goal", "content": "이행 방법", "level": 1, "sort_order": 0, "created_at": "2026-01-01T00:00:00Z"},
                    {"id": "pr-1", "pledge_id": "p-1", "parent_id": "g-1", "node_type": "strategy", "name": "promise", "content": "약속", "level": 2, "sort_order": 0, "created_at": "2026-01-01T00:00:00Z"},
                    {"id": "l-1", "pledge_id": "p-1", "parent_id": "pr-1", "node_type": "action", "name": "item", "content": "세부 1", "level": 3, "sort_order": 0, "created_at": "2026-01-01T00:00:00Z"},
                    {"id": "l-2", "pledge_id": "p-1", "parent_id": "pr-1", "node_type": "action", "name": "item", "content": "세부 2", "level": 3, "sort_order": 1, "created_at": "2026-01-01T00:00:00Z"},
                ]
            if table == "pledge_node_progress":
                return [
                    {"id": "pg-1", "pledge_node_id": "l-1", "progress_rate": 70, "status": "planned", "reason": "이유", "evaluator": "평가자", "evaluation_date": "2026-12-15", "created_at": "2026-12-15T00:00:00Z"},
                    {"id": "pg-2", "pledge_node_id": "l-2", "progress_rate": 100, "status": "planned", "reason": "이유", "evaluator": "평가자", "evaluation_date": "2026-12-15", "created_at": "2026-12-15T00:00:00Z"},
                ]
            if table == "terms":
                return []
            return []

        return fake_supabase_request

    @staticmethod
    def _leaf_nodes(payload):
        leaves = []
        for pledge in payload.get("pledges") or []:
            for goal in pledge.get("goals") or []:
                for promise in goal.get("children") or []:
                    leaves.extend(promise.get("children") or [])
        return leaves

    def test_politician_detail_api_derives_planned_status(self):
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=self._detail_fake()
        ):
            resp = self.client.get("/api/politicians/11111111-1111-4111-8111-111111111111")

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        leaves = {leaf["id"]: leaf for leaf in self._leaf_nodes(payload)}
        self.assertEqual(leaves["l-1"]["progress_status"], "in_progress")
        self.assertEqual(leaves["l-2"]["progress_status"], "completed")
        for leaf in leaves.values():
            self.assertNotEqual(leaf["progress_status"], "planned")

    def test_pledge_detail_api_derives_planned_status(self):
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=self._detail_fake()
        ):
            resp = self.client.get("/api/politicians/11111111-1111-4111-8111-111111111111/pledges/p-1/detail")

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        leaves = {leaf["id"]: leaf for leaf in self._leaf_nodes({"pledges": [payload.get("pledge") or {}]})}
        self.assertEqual(leaves["l-1"]["progress_status"], "in_progress")
        self.assertEqual(leaves["l-2"]["progress_status"], "completed")


class SitemapPoliticianUrlsTests(unittest.TestCase):
    """P2: sitemap.xml lists the 58 politician detail URLs with a safe fallback."""

    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def test_sitemap_adds_politician_detail_urls(self):
        politicians = [{"id": f"00000000-0000-0000-0000-{index:012d}", "name": f"P{index}"} for index in range(1, 59)]

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method == "GET" and table == "candidates":
                return [dict(row) for row in politicians]
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.get("/sitemap.xml")

        self.assertEqual(resp.status_code, 200)
        self.assertIn("application/xml", resp.headers.get("Content-Type", ""))
        body = resp.get_data(as_text=True)
        self.assertEqual(body.count("<url>"), 10 + 58)
        for path in ("/", "/politicians", "/promises", "/progress", "/elections", "/static/pages/about.html", "/static/pages/terms.html"):
            self.assertIn(f"<loc>https://www.candora.kr{path}</loc>", body)
        for politician in politicians:
            self.assertIn(f"<loc>https://www.candora.kr/politicians/{politician['id']}</loc>", body)

    def test_sitemap_reuses_cached_politician_list(self):
        app_module._cache_set(
            "api_politicians:public",
            {"politicians": [{"id": "cached-1", "name": "Cached"}]},
            ttl_seconds=60,
        )

        def fail_supabase_request(*args, **kwargs):
            raise AssertionError("cached list should be used without a DB call")

        with patch.object(app_module, "_supabase_request", side_effect=fail_supabase_request):
            resp = self.client.get("/sitemap.xml")

        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertEqual(body.count("<url>"), 11)
        self.assertIn("<loc>https://www.candora.kr/politicians/cached-1</loc>", body)

    def test_sitemap_falls_back_to_static_urls_on_db_error(self):
        def failing_supabase_request(*args, **kwargs):
            raise RuntimeError("Supabase connection timeout")

        with patch.object(app_module, "_supabase_request", side_effect=failing_supabase_request):
            resp = self.client.get("/sitemap.xml")

        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertEqual(body.count("<url>"), 10)
        self.assertIn("<loc>https://www.candora.kr/</loc>", body)
        self.assertIn("<loc>https://www.candora.kr/promises</loc>", body)
        self.assertNotIn("/politicians/", body)

    def test_sitemap_skips_invalid_ids(self):
        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method == "GET" and table == "candidates":
                return [
                    {"id": "good-1", "name": "Good"},
                    {"id": "good-1", "name": "Duplicate"},
                    {"id": "", "name": "Empty"},
                    {"id": None, "name": "None"},
                    {"id": "null", "name": "Null string"},
                ]
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.get("/sitemap.xml")

        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertEqual(body.count("<url>"), 11)
        self.assertEqual(body.count("<loc>https://www.candora.kr/politicians/good-1</loc>"), 1)
        self.assertNotIn("/politicians/null", body)


if __name__ == "__main__":
    unittest.main()
