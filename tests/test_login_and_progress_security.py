import os
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module


class LoginFormSecurityTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

    def test_login_page_forms_use_post_action(self):
        resp = self.client.get("/login")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn('<form id="loginForm" method="post" action="/login"', html)
        self.assertIn('<form id="signupForm" method="post" action="/login"', html)

    def test_native_post_to_login_redirects_without_credentials_in_url(self):
        resp = self.client.post(
            "/login",
            data={"username": "user@example.com", "password": "super-secret-password"},
        )
        self.assertEqual(resp.status_code, 303)
        location = resp.headers.get("Location", "")
        self.assertTrue(location.endswith("/login"))
        self.assertNotIn("super-secret-password", location)
        self.assertNotIn("password=", location)


class ProgressOverviewSelectTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

    def test_pledge_nodes_select_does_not_reference_missing_is_leaf_column(self):
        captured_selects = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            query_params = dict(query_params or {})
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": "c-1", "name": "후보", "image": None}]
            if table == "candidate_elections":
                return [
                    {
                        "id": "ce-1",
                        "candidate_id": "c-1",
                        "election_id": "e-1",
                        "party": "정당",
                        "result": "당선",
                        "candidate_number": 1,
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ]
            if table == "elections":
                return [{"id": "e-1", "election_type": "대통령", "title": 21, "election_date": "2025-06-03"}]
            if table == "pledges":
                select_text = str(query_params.get("select") or "")
                if "pledge_nodes" in select_text:
                    captured_selects.append(select_text)
                return [
                    {
                        "id": "p-1",
                        "candidate_election_id": "ce-1",
                        "status": "active",
                        "created_at": "2026-01-01T00:00:00Z",
                        "pledge_nodes": [],
                    }
                ]
            if table == "pledge_nodes":
                captured_selects.append(str(query_params.get("select") or ""))
                return []
            if table == "pledge_node_progress":
                return []
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.get("/api/progress-overview?limit=10")

        self.assertEqual(resp.status_code, 200)
        self.assertTrue(captured_selects)
        for select_clause in captured_selects:
            self.assertNotIn("is_leaf", select_clause)


if __name__ == "__main__":
    unittest.main()
