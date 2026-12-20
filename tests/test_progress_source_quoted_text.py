import os
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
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


class ProgressSourceQuotedTextNotNullTests(unittest.TestCase):
    """pledge_node_progress_sources.quoted_text is text NOT NULL (no default).

    Saving a progress evaluation with a source but a blank/missing quote must send "" and never None,
    otherwise Supabase rejects the insert with 23502.
    """

    def setUp(self):
        self.client = app_module.app.test_client()

    def tearDown(self):
        # A request copies app.py globals into route modules (refresh_route_module_bindings); after the patched
        # request ends, re-sync so restored app globals replace the mock references left on route modules.
        app_module._sync_route_module_bindings()

    def _set_login_session(self, user_id="u-1", email="u1@example.com"):
        with self.client.session_transaction() as sess:
            sess["user_id"] = user_id
            sess["email"] = email

    def _post_progress(self, payload, insert_capture=None, patch_capture=None, existing_link=None):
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

        def fake_patch(table, query_params, payload, optional_fields):
            if patch_capture is not None:
                patch_capture.append((table, dict(query_params or {}), dict(payload or {}), set(optional_fields or [])))
            return dict(payload or {})

        existing_progress = {"id": "progress-1", "pledge_node_id": "promise-1", "progress_rate": 3} if existing_link is not None else None

        with (
            patch.object(app_module, "_get_pledge_node", return_value={"id": "promise-1", "pledge_id": "pledge-1"}),
            patch.object(app_module, "_fetch_pledge_nodes", return_value=_execution_nodes()),
            patch.object(app_module, "_fetch_latest_progress_row", return_value=existing_progress),
            patch.object(app_module, "_fetch_latest_progress_source_link", return_value=existing_link),
            patch.object(app_module, "_supabase_insert_with_optional_fields", side_effect=fake_insert),
            patch.object(app_module, "_supabase_patch_with_optional_fields", side_effect=fake_patch),
            patch.object(progress_routes, "_sync_pledge_fulfillment_rate"),
        ):
            return self.client.post("/api/progress-admin/record", json=payload)

    @staticmethod
    def _base_payload(**overrides):
        payload = {
            "pledge_node_id": "promise-1",
            "progress_rate": 3,
            "status": "in_progress",
            "evaluation_date": "2026-12-20",
            "source_title": "보도자료",
            "source_url": "https://example.com/a",
            "source_role": "primary",
        }
        payload.update(overrides)
        return payload

    def _link_inserts(self, captured):
        return [payload for table, payload, _ in captured if table == "pledge_node_progress_sources"]

    def test_blank_quoted_text_inserts_empty_string_not_none(self):
        captured = []
        resp = self._post_progress(self._base_payload(quoted_text=""), insert_capture=captured)
        self.assertEqual(resp.status_code, 201)
        links = self._link_inserts(captured)
        self.assertEqual(len(links), 1)
        self.assertIsNotNone(links[0].get("quoted_text"))
        self.assertEqual(links[0].get("quoted_text"), "")

    def test_missing_quoted_text_key_inserts_empty_string(self):
        captured = []
        resp = self._post_progress(self._base_payload(), insert_capture=captured)
        self.assertEqual(resp.status_code, 201)
        links = self._link_inserts(captured)
        self.assertEqual(len(links), 1)
        self.assertIn("quoted_text", links[0])
        self.assertEqual(links[0].get("quoted_text"), "")

    def test_whitespace_only_quoted_text_inserts_empty_string(self):
        captured = []
        resp = self._post_progress(self._base_payload(quoted_text="   \n\t "), insert_capture=captured)
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(self._link_inserts(captured)[0].get("quoted_text"), "")

    def test_non_blank_quoted_text_is_trimmed_and_preserved(self):
        captured = []
        resp = self._post_progress(self._base_payload(quoted_text="  핵심 문장  "), insert_capture=captured)
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(self._link_inserts(captured)[0].get("quoted_text"), "핵심 문장")

    def test_link_insert_payload_has_no_missing_updated_columns(self):
        captured = []
        resp = self._post_progress(self._base_payload(quoted_text=""), insert_capture=captured)
        self.assertEqual(resp.status_code, 201)
        table, payload, optional_fields = [
            item for item in captured if item[0] == "pledge_node_progress_sources"
        ][0]
        self.assertNotIn("updated_at", payload)
        self.assertNotIn("updated_by", payload)
        self.assertNotIn("updated_at", optional_fields)
        self.assertNotIn("updated_by", optional_fields)
        self.assertEqual(payload.get("source_role"), "주요근거")

    def test_existing_link_patch_with_blank_quote_sends_empty_string_and_no_updated_columns(self):
        patch_capture = []
        resp = self._post_progress(
            self._base_payload(quoted_text=""),
            patch_capture=patch_capture,
            existing_link={"id": "link-existing"},
        )
        self.assertEqual(resp.status_code, 201)
        link_patches = [
            (query_params, payload, optional_fields)
            for table, query_params, payload, optional_fields in patch_capture
            if table == "pledge_node_progress_sources"
        ]
        self.assertEqual(len(link_patches), 1)
        query_params, payload, optional_fields = link_patches[0]
        self.assertEqual(query_params.get("id"), "eq.link-existing")
        self.assertEqual(payload.get("quoted_text"), "")
        self.assertNotIn("updated_at", payload)
        self.assertNotIn("updated_by", payload)
        self.assertNotIn("updated_at", optional_fields)
        self.assertNotIn("updated_by", optional_fields)

    def test_fulfillment_rate_warning_and_response_survive_blank_quote_save(self):
        captured = []
        resp = self._post_progress(self._base_payload(quoted_text=""), insert_capture=captured)
        self.assertEqual(resp.status_code, 201)
        body = resp.get_json() or {}
        self.assertTrue(body.get("ok"))
        self.assertNotIn("warning", body)


class ProgressSourceSelectCandidatesTests(unittest.TestCase):
    def test_fetch_latest_progress_source_link_never_selects_updated_at(self):
        captured = []

        def fake_get_with_select_fallback(table, query_params=None, select_candidates=None):
            captured.append((table, list(select_candidates or [])))
            return []

        with patch.object(app_module, "_supabase_get_with_select_fallback", side_effect=fake_get_with_select_fallback):
            app_module._fetch_latest_progress_source_link("progress-1")

        self.assertEqual(len(captured), 1)
        table, candidates = captured[0]
        self.assertEqual(table, "pledge_node_progress_sources")
        self.assertTrue(candidates)
        for candidate in candidates:
            columns = [col.strip() for col in candidate.split(",")]
            self.assertNotIn("updated_at", columns)
            self.assertNotIn("updated_by", columns)

    def test_extractor_ignores_not_null_violation_23502(self):
        for message in (
            'Supabase request failed (400): {"code":"23502","message":"null value in column \\"quoted_text\\" of relation \\"pledge_node_progress_sources\\" violates not-null constraint"}',
            'null value in column "quoted_text" of relation "pledge_node_progress_sources" violates not-null constraint',
        ):
            self.assertIsNone(app_module._extract_missing_column_from_runtime_message(message))

    def test_insert_helper_does_not_drop_quoted_text_on_not_null_error(self):
        calls = []

        def fake_insert_returning(table, payload):
            calls.append(dict(payload))
            raise RuntimeError(
                "Supabase request failed (400): "
                '{"code":"23502","message":"null value in column \\"quoted_text\\" of relation '
                '\\"pledge_node_progress_sources\\" violates not-null constraint"}'
            )

        with patch.object(app_module, "_supabase_insert_returning", side_effect=fake_insert_returning):
            with self.assertRaises(RuntimeError):
                app_module._supabase_insert_with_optional_fields(
                    "pledge_node_progress_sources",
                    {"source_id": "s-1", "quoted_text": ""},
                    optional_fields={"quoted_text", "page_no"},
                )

        self.assertEqual(len(calls), 1)
        self.assertIn("quoted_text", calls[0])


if __name__ == "__main__":
    unittest.main()
