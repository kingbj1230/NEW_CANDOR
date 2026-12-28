import json
import os
import unittest
from unittest.mock import patch

from flask import Response


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
from services import http_security_service


PLEDGE_ID = "11111111-1111-4111-8111-111111111111"
MISSING_PLEDGE_ID = "22222222-2222-4222-8222-222222222222"


def _iter_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _iter_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_keys(item)


class PromiseDetailApiTests(unittest.TestCase):
    """GET /api/promises/<pledge_id>: public single-pledge detail endpoint."""

    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def _fake_supabase(
        self,
        *,
        pledge_overrides=None,
        ce_overrides=None,
        progress_rows=None,
        nodes=None,
        pledge_exists=True,
        calls=None,
    ):
        pledge_row = {
            "id": PLEDGE_ID,
            "candidate_election_id": 7,
            "sort_order": 2,
            "title": "일자리를 책임지는 대한민국",
            "raw_text": "목표\n일자리\n이행 방법\n약속 1",
            "category": "경제",
            "timeline_text": "임기 내",
            "finance_text": "재정 조달",
            "parse_type": "type2",
            "structure_version": 2,
            "fulfillment_rate": 0,
            "status": "active",
            "created_at": "2026-01-01T00:00:00Z",
            "created_by": "uid-created",
            "updated_by": "uid-updated",
        }
        pledge_row.update(pledge_overrides or {})
        ce_row = {
            "id": 7,
            "candidate_id": "c-1",
            "election_id": 3,
            "party": "더불어민주당",
            "result": "당선",
            "candidate_number": 1,
            "district": "종로구 을",
        }
        ce_row.update(ce_overrides or {})
        if nodes is None:
            nodes = [
                {"id": "g-1", "pledge_id": PLEDGE_ID, "parent_id": None, "node_type": "goal", "name": "goal", "content": "이행 방법", "level": 1, "sort_order": 0, "created_at": "2026-01-01T00:00:00Z", "created_by": "uid-1"},
                {"id": "pr-1", "pledge_id": PLEDGE_ID, "parent_id": "g-1", "node_type": "strategy", "name": "promise", "content": "약속 1", "level": 2, "sort_order": 0, "created_at": "2026-01-01T00:00:00Z"},
                {"id": "l-1", "pledge_id": PLEDGE_ID, "parent_id": "pr-1", "node_type": "action", "name": "item", "content": "세부 1", "level": 3, "sort_order": 0, "created_at": "2026-01-01T00:00:00Z"},
                {"id": "l-2", "pledge_id": PLEDGE_ID, "parent_id": "pr-1", "node_type": "action", "name": "item", "content": "세부 2", "level": 3, "sort_order": 1, "created_at": "2026-01-01T00:00:00Z"},
            ]
        if progress_rows is None:
            progress_rows = [
                {
                    "id": "pg-1",
                    "pledge_node_id": "l-1",
                    "progress_rate": 70,
                    "status": "planned",
                    "reason": "이유 1",
                    "evaluator": "gimbeomjun64@gmail.com",
                    "evaluation_date": "2026-12-15",
                    "created_at": "2026-12-15T00:00:00Z",
                    "created_by": "uid-eval",
                    "updated_by": "uid-eval",
                },
                {
                    "id": "pg-2",
                    "pledge_node_id": "l-2",
                    "progress_rate": 100,
                    "status": "planned",
                    "reason": "이유 2",
                    "evaluator": "평가자",
                    "evaluation_date": "2026-12-15",
                    "created_at": "2026-12-15T00:00:00Z",
                },
            ]

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            params = dict(query_params or {})
            if calls is not None:
                calls.append((method, table, params))
            if method != "GET":
                return []
            if table == "pledges":
                if pledge_exists and params.get("id") == f"eq.{PLEDGE_ID}":
                    return [dict(pledge_row)]
                return []
            if table == "candidate_elections":
                if params.get("id") == f"eq.{ce_row['id']}":
                    return [dict(ce_row)]
                return []
            if table == "candidates":
                if params.get("id") == f"eq.{ce_row['candidate_id']}":
                    return [{"id": "c-1", "name": "홍길동"}]
                return []
            if table == "elections":
                if params.get("id") == f"eq.{ce_row['election_id']}":
                    return [{"id": 3, "election_type": "대통령", "title": 19, "election_date": "2017-05-09"}]
                return []
            if table == "pledge_nodes":
                return [dict(node) for node in nodes]
            if table == "pledge_node_progress":
                return [dict(row) for row in progress_rows]
            return []

        return fake_supabase_request

    def test_detail_returns_progress_stats_relation_fields_and_tree(self):
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=self._fake_supabase()
        ):
            resp = self.client.get(f"/api/promises/{PLEDGE_ID}")

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertEqual(payload.get("pledge_id"), PLEDGE_ID)
        self.assertEqual(payload.get("candidate_id"), "c-1")
        self.assertIs(payload.get("is_admin"), False)

        pledge = payload.get("pledge") or {}
        self.assertEqual(pledge.get("id"), PLEDGE_ID)
        self.assertEqual(pledge.get("title"), "일자리를 책임지는 대한민국")
        self.assertEqual(pledge.get("raw_text"), "목표\n일자리\n이행 방법\n약속 1")
        self.assertEqual(pledge.get("candidate_id"), "c-1")
        self.assertEqual(pledge.get("candidate_name"), "홍길동")
        self.assertEqual(pledge.get("candidate_election_id"), 7)
        self.assertEqual(pledge.get("election_id"), 3)
        self.assertEqual(pledge.get("election_title"), "제19대 대통령 선거")
        self.assertEqual(pledge.get("election_type"), "대통령")
        self.assertEqual(pledge.get("election_date"), "2017-05-09")
        self.assertEqual(pledge.get("party"), "더불어민주당")
        self.assertEqual(pledge.get("result"), "당선")
        self.assertEqual(pledge.get("district"), "종로구 을")

        # Real leaf average: (70/20 + 100/20) / 2 = (3.5 + 5) / 2 = 4.25
        self.assertEqual(pledge.get("progress_rate"), 4.25)
        self.assertEqual(pledge.get("evaluated_count"), 2)
        self.assertEqual(pledge.get("target_count"), 2)

        goals = pledge.get("goals") or []
        self.assertEqual(len(goals), 1)
        strategy = goals[0]["children"][0]
        leaves = {leaf["id"]: leaf for leaf in strategy["children"]}
        self.assertEqual(leaves["l-1"]["progress_status"], "in_progress")
        self.assertEqual(leaves["l-2"]["progress_status"], "completed")

    def test_masks_evaluator_email_and_removes_internal_ids(self):
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=self._fake_supabase()
        ):
            resp = self.client.get(f"/api/promises/{PLEDGE_ID}")

        self.assertEqual(resp.status_code, 200)
        text = resp.get_data(as_text=True)
        self.assertNotIn("gimbeomjun64@gmail.com", text)
        payload = resp.get_json() or {}
        keys = set(_iter_keys(payload))
        self.assertNotIn("created_by", keys)
        self.assertNotIn("updated_by", keys)
        pledge = payload.get("pledge") or {}
        leaves = {
            leaf["id"]: leaf
            for goal in pledge.get("goals") or []
            for promise in goal.get("children") or []
            for leaf in promise.get("children") or []
        }
        self.assertEqual(leaves["l-1"]["progress_evaluator"], "평가자")
        self.assertEqual(leaves["l-1"]["progress_history"][0]["evaluator"], "평가자")
        self.assertEqual(leaves["l-2"]["progress_evaluator"], "평가자")

    def test_unevaluated_pledge_returns_zero_counts(self):
        fake = self._fake_supabase(progress_rows=[], pledge_overrides={"fulfillment_rate": 0})
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake
        ):
            resp = self.client.get(f"/api/promises/{PLEDGE_ID}")

        self.assertEqual(resp.status_code, 200)
        pledge = (resp.get_json() or {}).get("pledge") or {}
        self.assertEqual(pledge.get("evaluated_count"), 0)
        self.assertEqual(pledge.get("target_count"), 2)
        self.assertEqual(pledge.get("progress_rate"), 0.0)

    def test_district_key_omitted_when_empty(self):
        fake = self._fake_supabase(ce_overrides={"district": ""})
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake
        ):
            resp = self.client.get(f"/api/promises/{PLEDGE_ID}")

        self.assertEqual(resp.status_code, 200)
        pledge = (resp.get_json() or {}).get("pledge") or {}
        self.assertNotIn("district", pledge)

    def test_hidden_pledge_returns_404_for_anonymous_with_no_store(self):
        fake = self._fake_supabase(pledge_overrides={"status": "hidden"})
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake
        ):
            resp = self.client.get(f"/api/promises/{PLEDGE_ID}")

        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.get_json(), {"error": "not found"})
        self.assertIn("no-store", resp.headers.get("Cache-Control", ""))
        self.assertNotIn("public", resp.headers.get("Cache-Control", ""))

    def test_deleted_pledge_returns_404(self):
        fake = self._fake_supabase(pledge_overrides={"status": "deleted"})
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake
        ):
            resp = self.client.get(f"/api/promises/{PLEDGE_ID}")

        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.get_json(), {"error": "not found"})

    def test_missing_pledge_returns_clean_json_404(self):
        fake = self._fake_supabase()
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake
        ):
            resp = self.client.get(f"/api/promises/{MISSING_PLEDGE_ID}")

        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.get_json(), {"error": "not found"})

    def test_invalid_pledge_id_returns_json_404_without_db_call(self):
        calls = []
        fake = self._fake_supabase(calls=calls)
        for bad_id in ("undefined", "null", "not-a-uuid", "123"):
            with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
                app_module, "_supabase_request", side_effect=fake
            ):
                resp = self.client.get(f"/api/promises/{bad_id}")
            self.assertEqual(resp.status_code, 404, bad_id)
            self.assertEqual(resp.get_json(), {"error": "not found"})
        self.assertEqual(calls, [])

    def test_anonymous_response_has_long_cdn_cache_header(self):
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=self._fake_supabase()
        ):
            resp = self.client.get(f"/api/promises/{PLEDGE_ID}")

        self.assertEqual(resp.status_code, 200)
        cache_control = resp.headers.get("Cache-Control", "")
        self.assertIn("public", cache_control)
        self.assertIn("max-age=0", cache_control)
        self.assertIn("s-maxage=1800", cache_control)
        self.assertIn("stale-while-revalidate=86400", cache_control)
        self.assertNotIn("Cookie", resp.headers.get("Vary", ""))

    def test_authenticated_request_is_never_public_cached(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = "user-1"
            sess["email"] = "user@example.com"
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=self._fake_supabase()
        ):
            resp = self.client.get(f"/api/promises/{PLEDGE_ID}")

        self.assertEqual(resp.status_code, 200)
        cache_control = resp.headers.get("Cache-Control", "")
        self.assertIn("no-store", cache_control)
        self.assertNotIn("public", cache_control)

    def test_repeat_anonymous_request_is_served_from_server_cache(self):
        calls = []
        fake = self._fake_supabase(calls=calls)
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake
        ):
            first = self.client.get(f"/api/promises/{PLEDGE_ID}")
            first_call_count = len(calls)
            second = self.client.get(f"/api/promises/{PLEDGE_ID}")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.get_json(), first.get_json())
        self.assertEqual(len(calls), first_call_count)


class PromiseCompactAndCdnCacheTests(unittest.TestCase):
    """?fields=compact keeps the default response intact and CDN TTLs are raised."""

    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    @staticmethod
    def _embedded_pledges():
        return [
            {
                "id": "p-1",
                "candidate_election_id": 1,
                "pledge_nodes": [
                    {"id": "g-1", "pledge_id": "p-1", "parent_id": None, "content": "이행 방법"},
                    {"id": "pr-1", "pledge_id": "p-1", "parent_id": "g-1", "content": "약속 1"},
                    {
                        "id": "l-1",
                        "pledge_id": "p-1",
                        "parent_id": "pr-1",
                        "content": "세부 1",
                        "progress": [
                            {"id": "pg-1", "pledge_node_id": "l-1", "progress_rate": 80, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"}
                        ],
                    },
                ],
            },
            {
                "id": "p-2",
                "candidate_election_id": 1,
                "pledge_nodes": [
                    {"id": "g-2", "pledge_id": "p-2", "parent_id": None, "content": "이행 방법"},
                    {"id": "pr-2", "pledge_id": "p-2", "parent_id": "g-2", "content": "약속 2"},
                    {"id": "l-2", "pledge_id": "p-2", "parent_id": "pr-2", "content": "세부 2", "progress": []},
                ],
            },
            {
                "id": "p-3",
                "candidate_election_id": 1,
                "pledge_nodes": [],
            },
        ]

    @staticmethod
    def _promises_fake():
        embedded = PromiseCompactAndCdnCacheTests._embedded_pledges()

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            select_text = str((query_params or {}).get("select") or "")
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": "c-1", "name": "홍길동"}]
            if table == "candidate_elections":
                if "candidate_id" in str((query_params or {}).get("id") or ""):
                    return []
                return [
                    {
                        "id": 1,
                        "candidate_id": "c-1",
                        "election_id": 1,
                        "party": "당 A",
                        "result": "당선",
                        "candidate_number": 1,
                        "district": "종로구 을",
                    }
                ]
            if table == "elections":
                return [{"id": 1, "election_type": "대통령", "title": 19, "election_date": "2017-05-09"}]
            if table == "pledges":
                if "pledge_nodes" in select_text:
                    return [dict(row) for row in embedded]
                return [
                    {"id": "p-1", "candidate_election_id": 1, "sort_order": 1, "title": "공약 하나", "category": "경제", "status": "active", "created_at": "2026-01-03T00:00:00Z", "fulfillment_rate": 0},
                    {"id": "p-2", "candidate_election_id": 1, "sort_order": 2, "title": "공약 둘", "category": "복지", "status": "active", "created_at": "2026-01-02T00:00:00Z", "fulfillment_rate": 0},
                    {"id": "p-3", "candidate_election_id": 1, "sort_order": 3, "title": "공약 셋", "category": "교육", "status": "active", "created_at": "2026-01-01T00:00:00Z", "fulfillment_rate": 0},
                ]
            return []

        return fake_supabase_request

    def _get(self, query=""):
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=self._promises_fake()
        ):
            return self.client.get(f"/api/promises{query}")

    def test_default_response_is_unchanged(self):
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertEqual(set(payload.keys()), {"candidates", "promises", "total", "limit", "offset"})
        self.assertEqual(payload.get("total"), 3)
        self.assertEqual(len(payload.get("promises") or []), 3)
        card = {row["id"]: row for row in payload.get("promises") or []}["p-1"]
        # Default response keeps every legacy card field.
        for key in (
            "id",
            "pledge_id",
            "candidate_id",
            "candidate_election_id",
            "promise_node_id",
            "promise_title",
            "content",
            "progress_rate",
            "evaluated_count",
            "target_count",
            "category",
            "election_id",
            "election_type",
            "election_title",
            "election_date",
            "party",
            "result",
            "candidate_number",
            "pledge_sort_order",
            "promise_sort_order",
            "district",
        ):
            self.assertIn(key, card, key)
        self.assertEqual(card["progress_rate"], 4.0)
        self.assertEqual(card["evaluated_count"], 1)
        self.assertEqual(card["target_count"], 1)
        self.assertIn("분야 공약입니다", card["content"])

    def test_compact_fields_and_smaller_payload(self):
        default_resp = self._get()
        app_module._api_cache.clear()
        compact_resp = self._get("?fields=compact")

        self.assertEqual(default_resp.status_code, 200)
        self.assertEqual(compact_resp.status_code, 200)
        default_payload = default_resp.get_json() or {}
        compact_payload = compact_resp.get_json() or {}

        self.assertEqual(
            set(compact_payload.keys()),
            {"candidates", "promises", "total", "limit", "offset"},
        )
        self.assertEqual(compact_payload.get("total"), 3)
        compact_cards = {row["pledge_id"]: row for row in compact_payload.get("promises") or []}
        self.assertEqual(set(compact_cards.keys()), {"p-1", "p-2", "p-3"})

        card = compact_cards["p-1"]
        self.assertEqual(
            set(card.keys()),
            {
                "pledge_id",
                "candidate_id",
                "candidate_election_id",
                "promise_title",
                "progress_rate",
                "evaluated_count",
                "target_count",
                "category",
                "election_id",
                "election_type",
                "election_title",
                "election_date",
                "party",
                "result",
                "pledge_sort_order",
                "district",
            },
        )
        for dropped in ("id", "content", "promise_node_id", "promise_sort_order", "candidate_number"):
            self.assertNotIn(dropped, card)
        # Values the card/filters rely on are identical to the default response.
        default_card = {row["id"]: row for row in default_payload["promises"]}["p-1"]
        for key in ("pledge_id", "candidate_id", "promise_title", "progress_rate", "evaluated_count", "target_count", "election_title", "party", "result", "district"):
            self.assertEqual(card[key], default_card[key], key)

        default_bytes = len(json.dumps(default_payload, ensure_ascii=True, separators=(",", ":")).encode())
        compact_bytes = len(json.dumps(compact_payload, ensure_ascii=True, separators=(",", ":")).encode())
        self.assertLess(compact_bytes, default_bytes)
        self.assertEqual(compact_resp.headers.get("Cache-Control"), default_resp.headers.get("Cache-Control"))

    def test_compact_keeps_pagination_and_ordering(self):
        resp = self._get("?fields=compact&limit=1&offset=1")
        payload = resp.get_json() or {}
        self.assertEqual(payload.get("limit"), 1)
        self.assertEqual(payload.get("offset"), 1)
        self.assertEqual(payload.get("total"), 3)
        self.assertEqual(len(payload.get("promises") or []), 1)
        self.assertEqual(payload["promises"][0]["pledge_id"], "p-2")

    def test_unknown_fields_value_keeps_default_shape(self):
        resp = self._get("?fields=full")
        payload = resp.get_json() or {}
        card = payload["promises"][0]
        self.assertIn("content", card)
        self.assertIn("id", card)

    def test_public_api_cdn_headers_raised_and_scoped(self):
        # /api/politicians
        with patch.object(app_module, "_supabase_request", side_effect=lambda *a, **k: []):
            politicians = self.client.get("/api/politicians")
        self.assertEqual(politicians.status_code, 200)
        self.assertIn("s-maxage=1800", politicians.headers.get("Cache-Control", ""))
        self.assertIn("stale-while-revalidate=86400", politicians.headers.get("Cache-Control", ""))
        self.assertNotIn("Cookie", politicians.headers.get("Vary", ""))

        # /api/promises
        promises = self._get()
        self.assertIn("s-maxage=1800", promises.headers.get("Cache-Control", ""))
        self.assertIn("stale-while-revalidate=86400", promises.headers.get("Cache-Control", ""))
        self.assertNotIn("Cookie", promises.headers.get("Vary", ""))

        # /api/progress-overview
        app_module._api_cache.clear()
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=lambda *a, **k: []
        ):
            overview = self.client.get("/api/progress-overview?limit=200")
        self.assertEqual(overview.status_code, 200)
        self.assertIn("s-maxage=1800", overview.headers.get("Cache-Control", ""))
        self.assertIn("stale-while-revalidate=86400", overview.headers.get("Cache-Control", ""))

    def test_cdn_policy_does_not_open_other_api_paths(self):
        def _apply(path, has_user_session=False):
            response = Response("{}", mimetype="application/json")
            http_security_service.apply_cache_policy(
                response,
                method="GET",
                path=path,
                endpoint="test",
                status_code=200,
                query_v=None,
                has_user_session=has_user_session,
                response_mimetype="application/json",
                sensitive_prefixes=app_module.SENSITIVE_CACHE_PATH_PREFIXES,
                static_versioned_max_age_seconds=0,
                static_default_max_age_seconds=0,
                public_page_cache_max_age_seconds=0,
                public_page_cache_s_maxage_seconds=0,
                public_api_cache_paths=app_module.PUBLIC_API_CACHE_PATHS,
                public_api_cache_path_prefixes=app_module.PUBLIC_API_CACHE_PATH_PREFIXES,
                public_api_cache_s_maxage_seconds=app_module.PUBLIC_API_CACHE_S_MAXAGE_SECONDS,
                public_api_cache_swr_seconds=app_module.PUBLIC_API_CACHE_STALE_WHILE_REVALIDATE_SECONDS,
            )
            return response.headers.get("Cache-Control", "")

        # New single-pledge path is public-cacheable.
        detail_cache = _apply(f"/api/promises/{PLEDGE_ID}")
        self.assertIn("s-maxage=1800", detail_cache)
        self.assertIn("stale-while-revalidate=86400", detail_cache)
        # Authenticated/admin session keep no-store even on that path.
        authed_cache = _apply(f"/api/promises/{PLEDGE_ID}", has_user_session=True)
        self.assertIn("no-store", authed_cache)
        self.assertNotIn("public", authed_cache)
        # Other API paths stay no-store.
        for path in ("/api/politicians/abc", "/api/pledges/source-library", "/api/admin/pledges/x", "/api/promises-other"):
            cache_control = _apply(path)
            self.assertIn("no-store", cache_control, path)
            self.assertNotIn("public", cache_control, path)


if __name__ == "__main__":
    unittest.main()
