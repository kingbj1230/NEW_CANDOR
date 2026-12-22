import os
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
import routes.candidate as candidate_routes
from services.pledge_read_service import attach_pledge_tree_rows
from services.public_privacy_service import (
    EVALUATOR_MASK_LABEL,
    mask_evaluator_value,
    sanitize_public_payload,
)


def _assert_no_internal_identifiers(testcase, value, path="root"):
    if isinstance(value, dict):
        for key, item in value.items():
            testcase.assertNotIn(key, {"created_by", "updated_by"}, f"{path}/{key}")
            if key in {"evaluator", "progress_evaluator"} and isinstance(item, str):
                testcase.assertNotIn("@", item, f"{path}/{key}")
            _assert_no_internal_identifiers(testcase, item, f"{path}/{key}")
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _assert_no_internal_identifiers(testcase, item, f"{path}[{idx}]")


class PublicPrivacySanitizerTests(unittest.TestCase):
    def test_mask_evaluator_value_only_masks_email_like_values(self):
        self.assertEqual(mask_evaluator_value("owner@example.com"), EVALUATOR_MASK_LABEL)
        self.assertEqual(mask_evaluator_value("평가위원회"), "평가위원회")
        self.assertIsNone(mask_evaluator_value(None))

    def test_sanitize_removes_ids_and_masks_evaluators_at_any_depth(self):
        payload = {
            "id": "11111111-1111-4111-8111-111111111111",
            "created_by": "u-1",
            "updated_by": "u-2",
            "terms": [{"id": "t-1", "created_by": "u-3"}],
            "pledges": [
                {
                    "id": "p-1",
                    "goals": [
                        {
                            "progress_evaluator": "owner@example.com",
                            "progress_history": [
                                {"evaluator": "owner@example.com", "reason": "근거"},
                                {"evaluator": "평가위원회"},
                            ],
                        }
                    ],
                }
            ],
        }

        cleaned = sanitize_public_payload(payload)

        self.assertNotIn("created_by", cleaned)
        self.assertNotIn("updated_by", cleaned)
        self.assertNotIn("created_by", cleaned["terms"][0])
        goal = cleaned["pledges"][0]["goals"][0]
        self.assertEqual(goal["progress_evaluator"], EVALUATOR_MASK_LABEL)
        self.assertEqual(goal["progress_history"][0]["evaluator"], EVALUATOR_MASK_LABEL)
        self.assertEqual(goal["progress_history"][1]["evaluator"], "평가위원회")
        self.assertEqual(payload["created_by"], "u-1")

    def test_attach_pledge_tree_rows_masks_evaluator_email(self):
        nodes = [
            {"id": "g-1", "pledge_id": "p-1", "parent_id": None, "node_type": "goal", "name": "goal", "content": "이행 방법", "level": 1, "sort_order": 0},
            {"id": "pr-1", "pledge_id": "p-1", "parent_id": "g-1", "node_type": "strategy", "name": "promise", "content": "약속", "level": 2, "sort_order": 0},
            {"id": "l-1", "pledge_id": "p-1", "parent_id": "pr-1", "node_type": "action", "name": "item", "content": "세부 과제", "level": 3, "sort_order": 0},
        ]
        progress_rows = [
            {
                "id": "pg-1",
                "pledge_node_id": "l-1",
                "progress_rate": 100,
                "status": "completed",
                "reason": "완료",
                "evaluator": "owner@example.com",
                "evaluation_date": "2026-01-01",
                "created_at": "2026-01-01T00:00:00Z",
            }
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

        leaf = pledges[0]["goals"][0]["children"][0]["children"][0]
        self.assertEqual(leaf["progress_evaluator"], EVALUATOR_MASK_LABEL)
        self.assertEqual(leaf["progress_history"][0]["evaluator"], EVALUATOR_MASK_LABEL)


class PoliticianApiFieldsTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()
        with candidate_routes._DETAIL_TREE_POSTPROCESS_CACHE_LOCK:
            candidate_routes._DETAIL_TREE_POSTPROCESS_CACHE.clear()

    def test_politicians_list_includes_latest_election_result(self):
        calls = []
        candidate_elections = [
            {"id": "ce-old", "candidate_id": "11111111-1111-4111-8111-111111111111", "election_id": "e-old", "party": "OldParty", "result": "낙선", "created_at": "2020-01-01T00:00:00Z"},
            {"id": "ce-new", "candidate_id": "11111111-1111-4111-8111-111111111111", "election_id": "e-new", "party": "NewParty", "result": "당선", "created_at": "2025-01-01T00:00:00Z"},
            {"id": "ce-2", "candidate_id": "c-2", "election_id": "e-new", "party": "Party B", "result": "낙선", "created_at": "2025-01-01T00:00:00Z"},
        ]
        elections = [
            {"id": "e-old", "title": 19, "election_date": "2017-05-09"},
            {"id": "e-new", "title": 21, "election_date": "2025-06-03"},
        ]

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            calls.append((table, str((query_params or {}).get("select") or "")))
            if method != "GET":
                return []
            if table == "candidates":
                return [
                    {"id": "11111111-1111-4111-8111-111111111111", "name": "Alice", "image": None, "created_by": "u-1", "updated_by": "u-2"},
                    {"id": "c-2", "name": "Bob", "image": None},
                ]
            if table == "candidate_elections":
                return [dict(row) for row in candidate_elections]
            if table == "terms":
                return []
            if table == "elections":
                return [dict(row) for row in elections]
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.get("/api/politicians")

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        by_id = {row["id"]: row for row in payload.get("politicians") or []}
        self.assertEqual(by_id["11111111-1111-4111-8111-111111111111"]["result"], "당선")
        self.assertEqual(by_id["11111111-1111-4111-8111-111111111111"]["party"], "NewParty")
        self.assertEqual(by_id["c-2"]["result"], "낙선")
        candidate_election_selects = [select for table, select in calls if table == "candidate_elections"]
        self.assertTrue(any("result" in select for select in candidate_election_selects))
        _assert_no_internal_identifiers(self, payload)

    def test_politician_detail_masks_evaluators_and_strips_internal_ids(self):
        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method != "GET":
                return []
            if table == "candidates":
                return [
                    {
                        "id": "11111111-1111-4111-8111-111111111111",
                        "name": "Alice",
                        "image": None,
                        "birth_date": "1970-01-01",
                        "created_at": "2026-01-01T00:00:00Z",
                        "created_by": "uid-candidate",
                        "updated_by": "uid-candidate-2",
                    }
                ]
            if table == "candidate_elections":
                return [
                    {
                        "id": "ce-1",
                        "candidate_id": "11111111-1111-4111-8111-111111111111",
                        "election_id": "e-1",
                        "party": "Party A",
                        "result": "당선",
                        "is_elect": True,
                        "candidate_number": 1,
                        "created_at": "2026-01-01T00:00:00Z",
                        "created_by": "uid-ce",
                        "election": {"id": "e-1", "election_type": "대통령", "title": "21", "election_date": "2025-06-03"},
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
                                "created_by": "uid-pledge",
                                "updated_by": "uid-pledge-2",
                            }
                        ],
                    }
                ]
            if table == "terms":
                return [
                    {
                        "id": "t-1",
                        "candidate_id": "11111111-1111-4111-8111-111111111111",
                        "election_id": "e-1",
                        "position": "President",
                        "term_start": "2025-06-04",
                        "term_end": "2030-06-03",
                        "created_at": "2025-06-04T00:00:00Z",
                        "created_by": "uid-term",
                    }
                ]
            return []

        def fake_attach_tree(pledges):
            for pledge in pledges:
                pledge["goals"] = [
                    {
                        "id": "g-1",
                        "text": "이행 방법",
                        "progress_evaluator": "owner@example.com",
                        "progress_history": [
                            {"id": "pg-1", "evaluator": "owner@example.com", "progress_rate": 80},
                            {"id": "pg-2", "evaluator": "평가위원회", "progress_rate": 60},
                        ],
                        "children": [],
                    }
                ]
                pledge["sources"] = []
            return pledges

        with (
            patch.object(app_module, "_session_is_admin", return_value=False),
            patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request),
            patch.object(app_module, "_attach_pledge_tree_rows", side_effect=fake_attach_tree),
        ):
            resp = self.client.get("/api/politicians/11111111-1111-4111-8111-111111111111")

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        _assert_no_internal_identifiers(self, payload)
        goal = payload["pledges"][0]["goals"][0]
        self.assertEqual(goal["progress_evaluator"], EVALUATOR_MASK_LABEL)
        self.assertEqual(goal["progress_history"][0]["evaluator"], EVALUATOR_MASK_LABEL)
        self.assertEqual(goal["progress_history"][1]["evaluator"], "평가위원회")
        self.assertNotIn("created_by", payload["candidate"])
        self.assertNotIn("created_by", payload["terms"][0])
        self.assertNotIn("created_by", payload["election_history"][0])


class PromiseCardProgressCountTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def _base_fake(self, embedded_pledges):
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
                return [{"id": 1, "election_type": "대통령", "title": 21, "election_date": "2025-06-03"}]
            if table == "pledges":
                if "pledge_nodes" in select_text:
                    return [dict(row) for row in embedded_pledges]
                return [
                    {"id": "p-1", "candidate_election_id": 1, "sort_order": 1, "title": "Evaluated pledge", "category": "경제", "status": "active", "created_at": "2026-01-03T00:00:00Z", "fulfillment_rate": 100, "created_by": "u-1"},
                    {"id": "p-2", "candidate_election_id": 1, "sort_order": 2, "title": "Unevaluated pledge", "category": "복지", "status": "active", "created_at": "2026-01-02T00:00:00Z", "fulfillment_rate": 0},
                    {"id": "p-3", "candidate_election_id": 1, "sort_order": 3, "title": "No target pledge", "category": "교육", "status": "active", "created_at": "2026-01-01T00:00:00Z", "fulfillment_rate": 0},
                    {"id": "p-hidden", "candidate_election_id": 1, "sort_order": 4, "title": "Hidden pledge", "category": "교육", "status": "hidden", "created_at": "2025-12-31T00:00:00Z", "fulfillment_rate": 0},
                ]
            return []

        return fake_supabase_request

    @staticmethod
    def _embedded_fixture():
        return [
            {
                "id": "p-1",
                "pledge_nodes": [
                    {"id": "g-1", "pledge_id": "p-1", "parent_id": None, "content": "이행 방법"},
                    {"id": "pr-1", "pledge_id": "p-1", "parent_id": "g-1", "content": "약속 1"},
                    {
                        "id": "l-1",
                        "pledge_id": "p-1",
                        "parent_id": "pr-1",
                        "content": "세부 1",
                        "progress": [{"id": "pg-1", "pledge_node_id": "l-1", "progress_rate": 100, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"}],
                    },
                    {"id": "l-2", "pledge_id": "p-1", "parent_id": "pr-1", "content": "세부 2", "progress": []},
                ],
            },
            {
                "id": "p-2",
                "pledge_nodes": [
                    {"id": "g-2", "pledge_id": "p-2", "parent_id": None, "content": "이행방안"},
                    {"id": "pr-2", "pledge_id": "p-2", "parent_id": "g-2", "content": "약속 2"},
                    {"id": "l-3", "pledge_id": "p-2", "parent_id": "pr-2", "content": "세부 3", "progress": []},
                ],
            },
            {
                "id": "p-3",
                "pledge_nodes": [
                    {"id": "g-3", "pledge_id": "p-3", "parent_id": None, "content": "목표"},
                    {"id": "l-4", "pledge_id": "p-3", "parent_id": "g-3", "content": "세부 4", "progress": []},
                ],
            },
        ]

    def test_promises_cards_include_evaluated_and_target_counts(self):
        fake = self._base_fake(self._embedded_fixture())
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake
        ):
            resp = self.client.get("/api/promises")

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        cards = {card["pledge_id"]: card for card in payload.get("promises") or []}
        self.assertNotIn("p-hidden", cards)
        self.assertEqual(cards["p-1"]["evaluated_count"], 1)
        self.assertEqual(cards["p-1"]["target_count"], 2)
        self.assertEqual(cards["p-1"]["progress_rate"], 5.0)
        self.assertEqual(cards["p-2"]["evaluated_count"], 0)
        self.assertEqual(cards["p-2"]["target_count"], 1)
        self.assertEqual(cards["p-3"]["evaluated_count"], 0)
        self.assertEqual(cards["p-3"]["target_count"], 0)
        for card in cards.values():
            self.assertIsInstance(card["evaluated_count"], int)
            self.assertIsInstance(card["target_count"], int)
        _assert_no_internal_identifiers(self, payload)

    def test_promises_cards_fall_back_when_progress_embed_unavailable(self):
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
                    {"id": "p-1", "candidate_election_id": 1, "sort_order": 1, "title": "Evaluated pledge", "category": "경제", "status": "active", "created_at": "2026-01-03T00:00:00Z", "fulfillment_rate": 100}
                ]
            if table == "candidates":
                return [{"id": "11111111-1111-4111-8111-111111111111", "name": "Alice"}]
            if table == "candidate_elections":
                return [{"id": 1, "candidate_id": "11111111-1111-4111-8111-111111111111", "election_id": 1, "party": "Party A", "result": "당선", "candidate_number": 1}]
            if table == "elections":
                return [{"id": 1, "election_type": "대통령", "title": 21, "election_date": "2025-06-03"}]
            if table == "pledge_nodes":
                return [
                    {"id": "g-1", "pledge_id": "p-1", "parent_id": None, "content": "이행 방법"},
                    {"id": "pr-1", "pledge_id": "p-1", "parent_id": "g-1", "content": "약속 1"},
                    {"id": "l-1", "pledge_id": "p-1", "parent_id": "pr-1", "content": "세부 1"},
                    {"id": "l-2", "pledge_id": "p-1", "parent_id": "pr-1", "content": "세부 2"},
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
        payload = resp.get_json() or {}
        card = (payload.get("promises") or [])[0]
        self.assertEqual(card["pledge_id"], "p-1")
        self.assertEqual(card["evaluated_count"], 1)
        self.assertEqual(card["target_count"], 2)


if __name__ == "__main__":
    unittest.main()
