"""Regression for filtered overview pagination before Assembly publication."""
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
from services import public_visibility_service as visibility
from services import progress_stats_service as stats
from test_public_presidential_only_guard import FakeSupabase

ROOT = Path(__file__).resolve().parents[1]

def fixture():
    elections = [
        {"id": f"p-{i}", "election_type": ["대통령", "대통령선거", "대통령 선거", None, "presidential"][i % 5],
         "title": i, "election_date": f"{1950+i:04d}-01-01"} for i in range(1,22)
    ] + [
        {"id": "asm", "election_type": "국회의원", "title": 22, "election_date": "2030-01-01"},
        {"id": "local", "election_type": "지방선거", "title": 9, "election_date": "2031-01-01"},
    ]
    links = [
        {"id": f"pc-{i}", "candidate_id": f"p-{i}", "election_id": f"p-{i}", "result": "당선"} for i in range(1,22)
    ] + [
        {"id": f"ac-{i:03d}", "candidate_id": f"a-{i:03d}", "election_id": "asm", "result": "당선", "district":"서울"}
        for i in range(300)
    ] + [{"id":"local-ce","candidate_id":"local-c","election_id":"local","result":"당선"}]
    tables = {"elections": elections, "candidate_elections": links,
              "candidates": [{"id": r["candidate_id"], "name": r["candidate_id"]} for r in links],
              "terms": [], "pledges": [], "pledge_nodes": [], "pledge_node_progress": [],
              stats.CE_STATS_VIEW: []}
    for index, (ce, status, rate) in enumerate([("pc-21","active",60),("ac-299","active",50),("ac-299","hidden",100)]):
        pid, goal, node = f"pledge-{index}", f"goal-{index}", f"node-{index}"
        tables["pledges"].append({"id":pid,"candidate_election_id":ce,"status":status})
        tables["pledge_nodes"].extend([
            {"id":goal,"pledge_id":pid,"parent_id":None,"name":"goal","node_type":"goal","content":"이행 방법","level":1},
            {"id":node,"pledge_id":pid,"parent_id":goal,"name":"promise","node_type":"strategy","content":"이행 항목","level":2},
        ])
        tables["pledge_node_progress"].append({"id":f"eval-{index}","pledge_node_id":node,"progress_rate":rate,
                                              "evaluation_date":"2026-12-30","created_at":"2026-12-30"})
    for ce, count, score, acount, ascore in [("pc-21",1,3,1,3),("ac-299",1,2.5,2,7.5)]:
        row = {"candidate_election_id":ce}
        for prefix,n,total in [("",count,score),("admin_",acount,ascore)]:
            row.update({prefix+"pledge_count":n,prefix+"stats_pledge_count":n,prefix+"target_count":n,
                        prefix+"evaluated_count":n,prefix+"score_sum":total})
        tables[stats.CE_STATS_VIEW].append(row)
    return tables


class ProgressOverviewPaginationTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        self.fake = FakeSupabase(fixture())
        app_module._api_cache.clear()

    def get(self, scope="", offset=0, admin=False):
        params = {"limit":200,"offset":offset}
        if scope:
            params["election_type"]=scope
        with patch.object(app_module,"_session_is_admin",return_value=admin), patch.object(
            app_module,"_supabase_request",side_effect=self.fake.request
        ):
            r=self.client.get("/api/progress-overview",query_string=params)
        self.assertEqual(r.status_code,200,r.get_json())
        return r.get_json()

    def test_filtered_pages_and_visibility_cache(self):
        with patch.dict(os.environ,{visibility.PUBLIC_ALLOWED_ELECTION_TYPES_ENV:"대통령,국회의원",stats.PRECOMPUTE_ENV:"0"}):
            default = self.get()
            self.assertEqual(default["total"],321)
            self.assertEqual(len(default["rows"]),200)
            self.assertTrue(all(row["election_id"]=="asm" for row in default["rows"]))
            pres = self.get("대통령")
            self.assertEqual(pres["total"],21)
            self.assertEqual({row["candidate_election_id"] for row in pres["rows"]},{f"pc-{i}" for i in range(1,22)})
            self.assertEqual(self.get("대통령 선거"),pres)
            first,second=self.get("국회의원"),self.get("국회의원",200)
            self.assertEqual((first["total"],len(first["rows"]),len(second["rows"])),(300,200,100))
            self.assertEqual(len({row["candidate_election_id"] for row in first["rows"]+second["rows"]}),300)
            self.assertEqual(self.get("국회 의원"),first)
            self.assertEqual(self.get("국회의원",300)["rows"],[])
            self.assertEqual(self.get("지방선거")["rows"],[])
            a = next(row for row in first["rows"]+second["rows"] if row["candidate_election_id"]=="ac-299")
            self.assertEqual((a["target_count"],a["evaluated_count"],a["avg_progress"]),(1,1,2.5))
            admin_rows=self.get("국회의원",admin=True)["rows"]+self.get("국회의원",200,admin=True)["rows"]
            a = next(row for row in admin_rows if row["candidate_election_id"]=="ac-299")
            self.assertEqual((a["target_count"],a["evaluated_count"],a["avg_progress"]),(2,2,3.75))
            self.assertEqual(self.get("대통령"),pres)
            self.assertEqual(self.get("국회의원",200),second)
        # Same server cache, switch OFF: hidden assembly does not leak.
        with patch.dict(os.environ,{visibility.PUBLIC_ALLOWED_ELECTION_TYPES_ENV:"대통령",stats.PRECOMPUTE_ENV:"0"}):
            self.assertEqual(self.get("국회의원")["rows"],[])
            self.assertEqual(self.get("국회의원",200)["rows"],[])
            self.assertEqual(self.get()["total"],21)
            self.assertEqual(self.get("대통령")["rows"],pres["rows"])
            self.assertEqual(self.get("국회의원",admin=True)["total"],300)

    def test_precomputed_and_live_scores_identical_for_filtered_pages(self):
        results={}
        for flag in ["0","1"]:
            app_module._api_cache.clear()
            with patch.dict(os.environ,{visibility.PUBLIC_ALLOWED_ELECTION_TYPES_ENV:"대통령,국회의원",stats.PRECOMPUTE_ENV:flag}):
                rows=self.get("대통령")["rows"]+self.get("국회의원")["rows"]+self.get("국회의원",200)["rows"]
                results[flag]={r["candidate_election_id"]:(r["target_count"],r["evaluated_count"],r["avg_progress"]) for r in rows}
        self.assertEqual(len(results["0"]),321)
        self.assertEqual(results["0"],results["1"])

    @unittest.skipUnless(shutil.which("node"),"Node required for client regression")
    def test_client_pagination_and_cache(self):
        subprocess.run(["node",str(ROOT/"tests/progress_overview_pagination.test.cjs")],cwd=ROOT,check=True)
