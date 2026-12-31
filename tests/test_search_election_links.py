"""User entrypoint regressions: /api/politicians and JS search/election pages."""
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
from test_public_presidential_only_guard import FakeSupabase

ROOT = Path(__file__).resolve().parents[1]


class SearchElectionLinksTests(unittest.TestCase):
    def setUp(self):
        app_module._api_cache.clear()
        self.client = app_module.app.test_client()

    def test_pol_history_index_visible_all_21_without_any_pledges(self):
        elections = [
            {"id": i, "title": i, "election_type": "대통령", "election_date": f"{1947+i}-01-01"}
            for i in range(1, 22)
        ]
        elections.append({"id": 100, "title": 22, "election_type": "국회의원", "election_date": "2024-04-10"})
        links = [
            {"id": 100+i, "candidate_id": "person", "election_id": i,
             "result": "당선" if i==4 else "낙선", "party": "민주당" if i==4 else "사례"}
            for i in range(1,22)
        ]
        links.append({"id": 999, "candidate_id": "person", "election_id": 100, "result": "당선", "party": "숨김"})
        links.append({"id": 998, "candidate_id":"hidden", "election_id":100,"result":"당선"})
        fake=FakeSupabase({"elections":elections,"candidate_elections":links,
                          "candidates":[{"id":"person","name":"윤보선"},{"id":"hidden","name":"숨김표본"}],
                          "terms":[], "pledges":[]})
        with patch.dict(os.environ, {"PUBLIC_ALLOWED_ELECTION_TYPES":"대통령"}), \
             patch.object(app_module,"_supabase_request",side_effect=fake.request):
            response=self.client.get("/api/politicians")
        self.assertEqual(response.status_code, 200)
        rows=response.get_json()["politicians"]
        self.assertEqual(len(rows),1)
        first=rows[0]
        self.assertEqual(first["representative_election"]["candidate_election_id"],104)
        self.assertEqual(first["election_title"],"제21대 대통령 선거")
        self.assertEqual(len(first["search_election_history"]),21)
        self.assertEqual({e["election_id"] for e in first["search_election_history"]},set(range(1,22)))
        self.assertEqual({e["election_type"] for e in first["search_election_history"]},{"대통령"})
        self.assertNotIn("숨김",response.get_data(as_text=True))

        with patch.dict(os.environ,{"PUBLIC_ALLOWED_ELECTION_TYPES":"대통령,국회의원"}),\
             patch.object(app_module,"_supabase_request",side_effect=fake.request):
            opened=self.client.get("/api/politicians")
        self.assertEqual(opened.status_code,200)
        rows=opened.get_json()["politicians"]
        self.assertEqual(len(rows),2)
        self.assertIn(100,{e["election_id"] for e in next(p for p in rows if p["id"]=="person")["search_election_history"]})

    @unittest.skipUnless(shutil.which("node"), "Node required for frontend execution")
    def test_search_and_elections_user_entrypoints(self):
        subprocess.run(["node",str(ROOT/"tests/search_election_links.test.cjs")],cwd=ROOT,check=True)
