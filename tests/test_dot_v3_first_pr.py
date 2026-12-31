"""Regression coverage for v3 representative election and score annotations."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module

ROOT = Path(__file__).resolve().parents[1]

class DotV3FirstPRTests(unittest.TestCase):
    def test_representative_elected_term_does_not_replace_latest_api_fields(self):
        links = [
            {"id": 81, "candidate_id": 1, "election_id": 4, "result": "당선", "is_elect": True, "party": "민주당"},
            {"id": 78, "candidate_id": 1, "election_id": 5, "result": "낙선", "is_elect": False, "party": "민정당"},
            {"id": 73, "candidate_id": 1, "election_id": 6, "result": "낙선", "is_elect": False, "party": "신민당"},
            {"id": 90, "candidate_id": 2, "election_id": 6, "result": "낙선", "is_elect": False, "party": "기타"},
        ]
        elections = [
            {"id": 4, "title": 4, "election_type": "대통령선거", "election_date": "1960-08-12"},
            {"id": 5, "title": 5, "election_type": "대통령선거", "election_date": "1963-10-15"},
            {"id": 6, "title": 6, "election_type": "대통령선거", "election_date": "1967-05-03"},
        ]
        with patch.object(app_module, "_supabase_fetch_all_with_select_fallback", return_value=links), \
             patch.object(app_module, "_fetch_terms_rows", return_value=[]), \
             patch.object(app_module, "_supabase_request", return_value=elections):
            first, second = app_module._enrich_candidates_with_latest([{"id": 1}, {"id": 2}])
        self.assertEqual(first["party"], "신민당")
        self.assertEqual(first["result"], "낙선")
        self.assertEqual(first["representative_election"]["candidate_election_id"], 81)
        self.assertEqual(first["representative_election"]["party"], "민주당")
        self.assertEqual(second["representative_election"]["candidate_election_id"], 90)

    def test_home_and_methodology_copy_separate_metrics_and_offices(self):
        home = (ROOT / "templates/index.html").read_text()
        method = (ROOT / "templates/methodology.html").read_text()
        self.assertIn("평가 완료율", home)
        self.assertIn("공약 이행률이 아닙니다", home)
        self.assertIn("대통령 0~5점 평가 기준", method)
        self.assertIn("제22대 평가 기준: v1.1", method)
        self.assertIn("기준 확정일 2026-12-30", method)
        self.assertIn("미평가", method)

    def test_latest_evaluation_date_only_counts_visible_scored_targets(self):
        import routes.progress as progress
        pledges = [
            {"id": "public", "candidate_election_id": "ce", "status": "active"},
            {"id": "hidden", "candidate_election_id": "ce", "status": "hidden"},
        ]
        nodes = {"public": [{"id": "ok"}, {"id": "bad"}], "hidden": [{"id": "private"}]}
        evaluations = [
            {"id": "1", "pledge_node_id": "ok", "progress_rate": 0, "evaluation_date": "2026-01-10"},
            {"id": "2", "pledge_node_id": "ok", "progress_rate": 2, "evaluation_date": "2025-01-10"},
            {"id": "3", "pledge_node_id": "bad", "progress_rate": None, "evaluation_date": "2026-12-20"},
            {"id": "4", "pledge_node_id": "private", "progress_rate": 3, "evaluation_date": "2026-12-30"},
        ]
        with patch.object(progress._progress_stats_service, "precompute_enabled", return_value=False), \
             patch.object(progress._progress_aggregate_service, "fetch_embedded_progress_snapshot",
                          return_value=(pledges, nodes, evaluations)), \
             patch.object(progress, "_build_progress_node_context",
                          side_effect=lambda rows: {"progress_targets": rows}):
            stats = progress._build_progress_stats_for_candidate_elections(["ce"], is_admin=False)
        self.assertEqual(stats["ce"]["latest_evaluation_date"], "2026-01-10")
        self.assertEqual(stats["ce"]["evaluated_count"], 1)
        self.assertEqual(stats["ce"]["rate_sum"], 0)

    def test_term_end_pair_matching_uses_real_dates_only(self):
        from services.term_status_service import term_end_for_pair
        terms = [
            {"id": 1, "candidate_id": 7, "election_id": 10, "term_start": "1960-08-13", "term_end": "1962-03-24"},
            {"id": 2, "candidate_id": 8, "election_id": 10, "term_start": "1963-01-01", "term_end": "1966-01-01"},
            {"id": 3, "candidate_id": 7, "election_id": 11, "term_start": "1967-01-01", "term_end": "1970-01-01"},
        ]
        self.assertEqual(term_end_for_pair(terms, 7, 10), "1962-03-24")
        self.assertIsNone(term_end_for_pair(terms, 7, 12))
        self.assertIsNone(term_end_for_pair([{"candidate_id": 7, "election_id": 10, "term_end": "2026-02-30"}], 7, 10))

    @unittest.skipUnless(shutil.which("node"), "Node is required for frontend execution")
    def test_share_render_and_export_coordinates(self):
        subprocess.run(["node", str(ROOT / "tests/dot_v3_share.test.cjs")], check=True, cwd=ROOT)
