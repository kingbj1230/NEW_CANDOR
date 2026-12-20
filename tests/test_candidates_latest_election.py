import os
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module


class EnrichCandidatesLatestElectionTests(unittest.TestCase):
    def test_latest_link_uses_election_date_not_created_at(self):
        candidate_elections = [
            {
                "id": "link-old-20",
                "candidate_id": "c-1",
                "election_id": "e-20",
                "party": "옛 정당",
                "created_at": "2026-03-01T00:00:00Z",
            },
            {
                "id": "link-new-21",
                "candidate_id": "c-1",
                "election_id": "e-21",
                "party": "새 정당",
                "created_at": "2026-01-01T00:00:00Z",
            },
        ]
        elections = [
            {"id": "e-20", "title": 20, "election_date": "2022-03-09"},
            {"id": "e-21", "title": 21, "election_date": "2025-06-03"},
        ]

        def fake_get_with_select_fallback(table, query_params, select_candidates):
            if table == "candidate_elections":
                return list(candidate_elections)
            return []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method == "GET" and table == "terms":
                return [
                    {
                        "id": "term-1",
                        "candidate_id": "c-1",
                        "election_id": "e-21",
                        "position": "대통령",
                        "term_start": "2025-06-04",
                        "term_end": "2030-06-03",
                    }
                ]
            if method == "GET" and table == "elections":
                return list(elections)
            return []

        rows = [{"id": "c-1", "name": "이재명"}]
        with (
            patch.object(app_module, "_supabase_get_with_select_fallback", side_effect=fake_get_with_select_fallback),
            patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request),
        ):
            enriched = app_module._enrich_candidates_with_latest(rows)

        self.assertEqual(enriched[0].get("election_title"), "제21대 대통령 선거")
        self.assertEqual(enriched[0].get("election_year"), 2025)
        self.assertEqual(enriched[0].get("party"), "새 정당")

    def test_latest_link_tie_breaks_with_created_at_and_id(self):
        candidate_elections = [
            {
                "id": "link-a",
                "candidate_id": "c-1",
                "election_id": "e-a",
                "party": "A당",
                "created_at": "2025-01-01T00:00:00Z",
            },
            {
                "id": "link-b",
                "candidate_id": "c-1",
                "election_id": "e-b",
                "party": "B당",
                "created_at": "2025-02-01T00:00:00Z",
            },
        ]
        elections = [
            {"id": "e-a", "title": 21, "election_date": "2025-06-03"},
            {"id": "e-b", "title": 22, "election_date": "2025-06-03"},
        ]

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method == "GET" and table == "elections":
                return list(elections)
            return []

        rows = [{"id": "c-1", "name": "후보"}]
        with (
            patch.object(app_module, "_supabase_get_with_select_fallback", return_value=list(candidate_elections)),
            patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request),
        ):
            enriched = app_module._enrich_candidates_with_latest(rows)

        self.assertEqual(enriched[0].get("party"), "B당")
        self.assertEqual(enriched[0].get("election_title"), "제22대 대통령 선거")


if __name__ == "__main__":
    unittest.main()
