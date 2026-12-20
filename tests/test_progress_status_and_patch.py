import os
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
import routes.pledge as pledge_routes
import routes.progress as progress_routes


def _execution_nodes():
    return [
        {
            "id": "goal-1",
            "pledge_id": "pledge-1",
            "node_type": "goal",
            "name": "goal",
            "content": "이행 방법",
            "parent_id": None,
            "sort_order": 1,
            "created_at": "2026-01-01T00:00:00Z",
        },
        {
            "id": "promise-1",
            "pledge_id": "pledge-1",
            "node_type": "strategy",
            "name": "promise",
            "content": "세부 약속",
            "parent_id": "goal-1",
            "sort_order": 1,
            "created_at": "2026-01-01T00:00:00Z",
        },
    ]


def _fulfillment_nodes():
    return [
        {
            "id": "goal-1",
            "pledge_id": "pledge-1",
            "node_type": "goal",
            "name": "goal",
            "content": "이행 방법",
            "parent_id": None,
            "sort_order": 1,
            "created_at": "2026-01-01T00:00:00Z",
        },
        {
            "id": "promise-1",
            "pledge_id": "pledge-1",
            "node_type": "strategy",
            "name": "promise",
            "content": "세부 약속",
            "parent_id": "goal-1",
            "sort_order": 1,
            "created_at": "2026-01-01T00:00:00Z",
        },
        {
            "id": "leaf-1",
            "pledge_id": "pledge-1",
            "node_type": "action",
            "name": "item",
            "content": "세부 과제 1",
            "parent_id": "promise-1",
            "sort_order": 1,
            "created_at": "2026-01-01T00:00:00Z",
        },
        {
            "id": "leaf-2",
            "pledge_id": "pledge-1",
            "node_type": "action",
            "name": "item",
            "content": "세부 과제 2",
            "parent_id": "promise-1",
            "sort_order": 2,
            "created_at": "2026-01-01T00:00:00Z",
        },
        {
            "id": "leaf-3",
            "pledge_id": "pledge-1",
            "node_type": "action",
            "name": "item",
            "content": "세부 과제 3",
            "parent_id": "promise-1",
            "sort_order": 3,
            "created_at": "2026-01-01T00:00:00Z",
        },
    ]


class ProgressStatusAndSourceRoleTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

    def _set_login_session(self, user_id="u-1", email="u1@example.com"):
        with self.client.session_transaction() as sess:
            sess["user_id"] = user_id
            sess["email"] = email

    def _post_progress(self, payload, insert_capture=None):
        self._set_login_session()

        def fake_insert(table, payload, optional_fields):
            if insert_capture is not None:
                insert_capture.append((table, dict(payload or {}), set(optional_fields or [])))
            if table == "pledge_node_progress":
                return {"id": "progress-1", **(payload or {})}
            if table == "sources":
                return {"id": "source-1", **(payload or {})}
            if table == "pledge_node_progress_sources":
                return {"id": "link-1", **(payload or {})}
            self.fail(f"unexpected insert table: {table}")

        with (
            patch.object(app_module, "_get_pledge_node", return_value={"id": "promise-1", "pledge_id": "pledge-1"}),
            patch.object(app_module, "_fetch_pledge_nodes", return_value=_execution_nodes()),
            patch.object(app_module, "_fetch_latest_progress_row", return_value=None),
            patch.object(app_module, "_fetch_latest_progress_source_link", return_value=None),
            patch.object(app_module, "_supabase_insert_with_optional_fields", side_effect=fake_insert),
            patch.object(progress_routes, "_sync_pledge_fulfillment_rate"),
        ):
            return self.client.post("/api/progress-admin/record", json=payload)

    def test_source_role_is_normalized_to_korean_db_value(self):
        captured = []
        resp = self._post_progress(
            {
                "pledge_node_id": "promise-1",
                "progress_rate": 4,
                "status": "in_progress",
                "evaluation_date": "2026-03-15",
                "source_title": "보도자료",
                "source_url": "https://example.com/a",
                "source_role": "primary",
            },
            insert_capture=captured,
        )
        self.assertEqual(resp.status_code, 201)
        links = [payload for table, payload, _ in captured if table == "pledge_node_progress_sources"]
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0].get("source_role"), "주요근거")

    def test_source_role_supporting_maps_to_korean_value(self):
        captured = []
        resp = self._post_progress(
            {
                "pledge_node_id": "promise-1",
                "progress_rate": 4,
                "status": "in_progress",
                "evaluation_date": "2026-03-15",
                "source_title": "보도자료",
                "source_role": "supporting",
            },
            insert_capture=captured,
        )
        self.assertEqual(resp.status_code, 201)
        links = [payload for table, payload, _ in captured if table == "pledge_node_progress_sources"]
        self.assertEqual(links[0].get("source_role"), "보조근거")

    def test_invalid_source_role_returns_400(self):
        resp = self._post_progress(
            {
                "pledge_node_id": "promise-1",
                "progress_rate": 4,
                "status": "in_progress",
                "evaluation_date": "2026-03-15",
                "source_title": "보도자료",
                "source_role": "not-a-role",
            }
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("source_role", (resp.get_json() or {}).get("error", ""))

    def test_missing_status_is_derived_from_progress_rate(self):
        self.assertEqual(progress_routes._derive_progress_status_from_rate(100), "completed")
        self.assertEqual(progress_routes._derive_progress_status_from_rate(50), "in_progress")
        self.assertEqual(progress_routes._derive_progress_status_from_rate(0), "planned")

        captured = []
        resp = self._post_progress(
            {
                "pledge_node_id": "promise-1",
                "progress_rate": 5,
                "evaluation_date": "2026-03-15",
            },
            insert_capture=captured,
        )
        self.assertEqual(resp.status_code, 201)
        progress_payloads = [payload for table, payload, _ in captured if table == "pledge_node_progress"]
        self.assertEqual(progress_payloads[0].get("status"), "completed")

        captured = []
        resp = self._post_progress(
            {
                "pledge_node_id": "promise-1",
                "progress_rate": 2.5,
                "evaluation_date": "2026-03-15",
            },
            insert_capture=captured,
        )
        self.assertEqual(resp.status_code, 201)
        progress_payloads = [payload for table, payload, _ in captured if table == "pledge_node_progress"]
        self.assertEqual(progress_payloads[0].get("status"), "in_progress")


class FulfillmentRateSyncTests(unittest.TestCase):
    def test_calculate_average_of_evaluated_targets(self):
        nodes = _fulfillment_nodes()
        latest = {
            "leaf-1": {"progress_rate": 100},
            "leaf-2": {"progress_rate": 50},
        }
        self.assertEqual(progress_routes._calculate_pledge_fulfillment_rate(nodes, latest), 75)
        self.assertEqual(progress_routes._calculate_pledge_fulfillment_rate(nodes, {}), 0)

    def test_calculate_rounds_average_and_handles_legacy_score_scale(self):
        nodes = _fulfillment_nodes()
        latest = {
            "leaf-1": {"progress_rate": 100},
            "leaf-2": {"progress_rate": 50},
            "leaf-3": {"progress_rate": 20},
        }
        self.assertEqual(progress_routes._calculate_pledge_fulfillment_rate(nodes, latest), 57)

        legacy_latest = {"leaf-1": {"progress_rate": 3.5}}
        self.assertEqual(progress_routes._calculate_pledge_fulfillment_rate(nodes, legacy_latest), 70)

    def test_sync_updates_pledges_fulfillment_rate(self):
        captured = []

        def fake_app_request(method, table, query_params=None, payload=None, extra_headers=None):
            query_params = dict(query_params or {})
            captured.append((method, table, query_params, payload))
            if method == "GET" and table == "pledge_node_progress":
                return [
                    {"id": "pr-1", "pledge_node_id": "leaf-1", "progress_rate": 100, "evaluation_date": "2026-03-01"},
                    {"id": "pr-2", "pledge_node_id": "leaf-2", "progress_rate": 50, "evaluation_date": "2026-03-01"},
                ]
            return []

        with (
            patch.object(progress_routes, "_fetch_pledge_nodes", return_value=_fulfillment_nodes()),
            patch.object(progress_routes, "_supabase_request", side_effect=fake_app_request),
            patch.object(app_module, "_supabase_request", side_effect=fake_app_request),
        ):
            rate = progress_routes._sync_pledge_fulfillment_rate("pledge-1", now="2026-03-02T00:00:00Z")

        self.assertEqual(rate, 75)
        patch_calls = [call for call in captured if call[0] == "PATCH" and call[1] == "pledges"]
        self.assertEqual(len(patch_calls), 1)
        self.assertEqual(patch_calls[0][2].get("id"), "eq.pledge-1")
        self.assertEqual((patch_calls[0][3] or {}).get("fulfillment_rate"), 75)


class PledgePatchPreservationTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

    def _set_login_session(self, user_id="u-1", email="u1@example.com"):
        with self.client.session_transaction() as sess:
            sess["user_id"] = user_id
            sess["email"] = email

    @staticmethod
    def _current_pledge(raw_text="원문 그대로"):
        return {
            "id": "p-1",
            "candidate_election_id": "ce-1",
            "sort_order": 1,
            "title": "기존 제목",
            "raw_text": raw_text,
            "category": "경제",
            "parse_type": None,
            "structure_version": None,
            "fulfillment_rate": 40,
            "status": "active",
            "created_by": "u-1",
        }

    @staticmethod
    def _validated(raw_text="원문 그대로"):
        return {
            "candidate_election_id": "ce-1",
            "sort_order": 1,
            "title": "수정 제목",
            "raw_text": raw_text,
            "category": "경제",
            "parse_type": None,
            "structure_version": None,
            "fulfillment_rate": 40,
            "status": "active",
        }

    def test_metadata_only_patch_skips_tree_rebuild(self):
        self._set_login_session()
        with (
            patch.object(app_module, "_get_pledge_row", return_value=self._current_pledge()),
            patch.object(app_module, "_validate_pledge_payload", return_value=self._validated()),
            patch.object(app_module, "_supabase_patch_with_optional_fields") as patch_mock,
            patch.object(app_module, "_delete_pledge_tree") as delete_mock,
            patch.object(app_module, "_insert_pledge_tree") as insert_mock,
        ):
            resp = self.client.patch(
                "/api/mypage/pledges/p-1",
                json={
                    "candidate_election_id": "ce-1",
                    "sort_order": 1,
                    "title": "수정 제목",
                    "raw_text": "원문 그대로",
                    "category": "경제",
                    "status": "active",
                },
            )

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertTrue(payload.get("ok"))
        self.assertFalse(payload.get("tree_rebuilt"))
        delete_mock.assert_not_called()
        insert_mock.assert_not_called()
        patch_mock.assert_called_once()

    def test_raw_text_change_preserves_sources_and_progress_without_orphan_cleanup(self):
        self._set_login_session(user_id="admin-1", email="admin@example.com")
        snapshot = {"nodes": [], "source_links": [], "progress_rows": [], "progress_source_links": []}
        restore_summary = {
            "restored_source_links": 2,
            "restored_progress": 1,
            "restored_progress_source_links": 1,
            "failed": 0,
        }
        with (
            patch.object(app_module, "_is_admin", return_value=True),
            patch.object(app_module, "_get_pledge_row", return_value=self._current_pledge("예전 원문")),
            patch.object(app_module, "_validate_pledge_payload", return_value=self._validated("바뀐 원문")),
            patch.object(pledge_routes, "_snapshot_pledge_tree_state", return_value=snapshot) as snapshot_mock,
            patch.object(app_module, "_delete_pledge_tree") as delete_mock,
            patch.object(app_module, "_insert_pledge_tree") as insert_mock,
            patch.object(pledge_routes, "_restore_pledge_tree_state", return_value=restore_summary) as restore_mock,
            patch.object(app_module, "_supabase_patch_with_optional_fields"),
        ):
            resp = self.client.patch(
                "/api/admin/pledges/p-1",
                json={
                    "candidate_election_id": "ce-1",
                    "sort_order": 1,
                    "title": "수정 제목",
                    "raw_text": "바뀐 원문",
                    "category": "경제",
                    "status": "active",
                },
            )

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertTrue(payload.get("ok"))
        self.assertTrue(payload.get("tree_rebuilt"))
        self.assertEqual(payload.get("restored_source_links"), 2)
        self.assertEqual(payload.get("restored_progress"), 1)
        self.assertEqual(payload.get("restored_progress_source_links"), 1)
        snapshot_mock.assert_called_once_with("p-1")
        delete_mock.assert_called_once_with("p-1", cleanup_orphan_sources=False)
        insert_mock.assert_called_once_with("p-1", "바뀐 원문", "admin-1")
        restore_mock.assert_called_once_with("p-1", snapshot, "admin-1")

    def test_explicit_sources_on_patch_replace_old_links(self):
        self._set_login_session(user_id="admin-1", email="admin@example.com")
        with (
            patch.object(app_module, "_is_admin", return_value=True),
            patch.object(app_module, "_get_pledge_row", return_value=self._current_pledge("예전 원문")),
            patch.object(app_module, "_validate_pledge_payload", return_value=self._validated("바뀐 원문")),
            patch.object(pledge_routes, "_snapshot_pledge_tree_state") as snapshot_mock,
            patch.object(app_module, "_delete_pledge_tree") as delete_mock,
            patch.object(app_module, "_insert_pledge_tree"),
            patch.object(app_module, "_fetch_pledge_nodes", return_value=[]),
            patch.object(pledge_routes, "_save_pledge_source_rows") as save_mock,
            patch.object(app_module, "_supabase_patch_with_optional_fields"),
        ):
            resp = self.client.patch(
                "/api/admin/pledges/p-1",
                json={
                    "candidate_election_id": "ce-1",
                    "sort_order": 1,
                    "title": "수정 제목",
                    "raw_text": "바뀐 원문",
                    "category": "경제",
                    "status": "active",
                    "sources": [
                        {
                            "title": "새 출처",
                            "url": "https://example.com/new",
                            "link_scope": "pledge",
                        }
                    ],
                },
            )

        self.assertEqual(resp.status_code, 200)
        snapshot_mock.assert_not_called()
        delete_mock.assert_called_once_with("p-1", cleanup_orphan_sources=True)
        save_mock.assert_called_once()

    def test_restore_remaps_sources_progress_and_progress_sources_to_new_nodes(self):
        old_nodes = [
            {"id": "old-goal", "parent_id": None, "node_type": "goal", "content": "목표", "sort_order": 1},
            {"id": "old-promise", "parent_id": "old-goal", "node_type": "strategy", "content": "약속", "sort_order": 1},
            {"id": "old-leaf", "parent_id": "old-promise", "node_type": "action", "content": "세부 과제", "sort_order": 1},
        ]
        new_nodes = [
            {"id": "new-goal", "parent_id": None, "node_type": "goal", "content": "목표", "sort_order": 1},
            {"id": "new-promise", "parent_id": "new-goal", "node_type": "strategy", "content": "약속", "sort_order": 1},
            {"id": "new-leaf", "parent_id": "new-promise", "node_type": "action", "content": "세부 과제", "sort_order": 1},
        ]
        snapshot = {
            "nodes": old_nodes,
            "source_links": [
                {"pledge_node_id": "old-leaf", "source_id": "src-1", "source_role": "참고출처", "note": "메모"}
            ],
            "progress_rows": [
                {
                    "id": "old-progress",
                    "pledge_node_id": "old-leaf",
                    "progress_rate": 100,
                    "status": "completed",
                    "evaluator": "ev@example.com",
                    "evaluation_date": "2026-03-01",
                }
            ],
            "progress_source_links": [
                {
                    "pledge_node_progress_id": "old-progress",
                    "source_id": "src-1",
                    "source_role": "primary",
                    "quoted_text": "인용",
                }
            ],
        }

        node_link_payloads = []
        optional_inserts = []

        def fake_insert_node_source_row(payload):
            node_link_payloads.append(dict(payload))
            return {"id": "new-link"}

        def fake_optional_insert(table, payload, optional_fields):
            optional_inserts.append((table, dict(payload)))
            if table == "pledge_node_progress":
                return {"id": "new-progress"}
            if table == "pledge_node_progress_sources":
                return {"id": "new-progress-link"}
            return {"id": "unexpected"}

        with (
            patch.object(pledge_routes, "_fetch_pledge_nodes", return_value=new_nodes),
            patch.object(pledge_routes, "_insert_node_source_row", side_effect=fake_insert_node_source_row),
            patch.object(
                pledge_routes,
                "_supabase_insert_with_optional_fields",
                side_effect=fake_optional_insert,
            ),
        ):
            summary = pledge_routes._restore_pledge_tree_state("p-1", snapshot, "u-1")

        self.assertEqual(
            summary,
            {
                "restored_source_links": 1,
                "restored_progress": 1,
                "restored_progress_source_links": 1,
                "failed": 0,
            },
        )
        self.assertEqual(node_link_payloads[0].get("pledge_node_id"), "new-leaf")
        self.assertEqual(node_link_payloads[0].get("source_id"), "src-1")

        progress_inserts = [payload for table, payload in optional_inserts if table == "pledge_node_progress"]
        self.assertEqual(progress_inserts[0].get("pledge_node_id"), "new-leaf")
        self.assertEqual(progress_inserts[0].get("progress_rate"), 100)
        self.assertEqual(progress_inserts[0].get("status"), "completed")

        progress_source_inserts = [
            payload for table, payload in optional_inserts if table == "pledge_node_progress_sources"
        ]
        self.assertEqual(progress_source_inserts[0].get("pledge_node_progress_id"), "new-progress")
        self.assertEqual(progress_source_inserts[0].get("source_role"), "주요근거")

    def test_delete_pledge_tree_can_skip_orphan_source_cleanup(self):
        calls = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            query_params = dict(query_params or {})
            calls.append((method, table, query_params))
            if method == "GET" and table == "pledge_nodes":
                return [{"id": "n-1", "parent_id": None}]
            if method == "GET" and table == "pledge_node_sources":
                return [{"id": 1, "source_id": "s-orphan"}]
            if method == "GET" and table == "pledge_node_progress":
                return []
            if method == "GET" and table == "pledge_node_progress_sources":
                return []
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            app_module._delete_pledge_tree("p-1", cleanup_orphan_sources=False)

        source_deletes = [call for call in calls if call[0] == "DELETE" and call[1] == "sources"]
        self.assertEqual(source_deletes, [])


if __name__ == "__main__":
    unittest.main()
