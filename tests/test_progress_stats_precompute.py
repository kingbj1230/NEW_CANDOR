"""Tests for the precomputed progress stats rollout (PROGRESS_STATS_PRECOMPUTE).

Covers:
- progress_stats_service rules match the live calculation (targets, latest row,
  0~100 / 0~5 score conversion, rounding).
- PROGRESS_STATS_PRECOMPUTE defaults OFF; read endpoints keep the live path.
- When ON: /api/progress-overview reads candidate_election_progress_stats and
  /api/promises reads pledge_progress_stats, and both fall back to the live
  calculation when coverage is incomplete or the lookup fails.
- Write hooks (progress save/delete fulfillment sync, pledge create, pledge
  tree rebuild) upsert pledge_progress_stats best-effort without breaking the
  main save when the stats write fails.
- scripts/reconcile_progress_stats.py detects and repairs missing/mismatched
  rows (--apply semantics through reconcile()).
"""
import copy
import os
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
import routes.pledge as pledge_routes
import routes.progress as progress_routes
from scripts import reconcile_progress_stats as reconcile_module
from services import progress_stats_service as stats_service


def _in_values(raw):
    text = str(raw or "")
    if not text.startswith("in.(") or not text.endswith(")"):
        return set()
    return {part.strip().strip('"') for part in text[4:-1].split(",") if part.strip()}


def tearDownModule():
    # Endpoint tests patch app_module globals that Flask's before_request hook
    # copies into route modules; restore the originals so later test modules
    # that call route helpers directly do not see a stale mock binding.
    app_module._api_cache.clear()
    os.environ.pop(stats_service.PRECOMPUTE_ENV, None)
    app_module._sync_route_module_bindings()


class _FakeTables:
    """Minimal PostgREST stand-in with eq/in filters, paging and upsert."""

    def __init__(self, tables):
        self.tables = {name: [dict(row) for row in rows] for name, rows in (tables or {}).items()}
        self.calls = []

    def request(self, method, table, query_params=None, payload=None, extra_headers=None):
        params = dict(query_params or {})
        self.calls.append((method, table, params, payload, extra_headers))
        if method == "GET":
            rows = list(self.tables.get(table) or [])
            for key, value in params.items():
                if key in {"select", "order", "limit", "offset"}:
                    continue
                text = str(value)
                if text.startswith("in.("):
                    allowed = _in_values(text)
                    rows = [row for row in rows if str(row.get(key)) in allowed]
                elif text.startswith("eq."):
                    rows = [row for row in rows if str(row.get(key)) == text[3:]]
            offset = int(params.get("offset") or 0)
            limit = min(int(params.get("limit") or 1000), 1000)
            return [copy.deepcopy(row) for row in rows[offset: offset + limit]]
        if method == "POST" and table == stats_service.PLEDGE_STATS_TABLE:
            incoming = payload if isinstance(payload, list) else [payload or {}]
            existing = {str(row.get("pledge_id")): row for row in self.tables.setdefault(table, [])}
            for row in incoming:
                existing[str(row.get("pledge_id"))] = dict(row)
            self.tables[table] = list(existing.values())
            return []
        return []


# ── shared fixture: goal "이행 방법" -> promise A (3 leaves) + promise B (no children)
def _sample_nodes():
    return [
        {"id": "g1", "pledge_id": "p-1", "parent_id": None, "content": "이행 방법", "node_type": "goal", "sort_order": 1, "created_at": "2026-01-01T00:00:00Z"},
        {"id": "pr1", "pledge_id": "p-1", "parent_id": "g1", "content": "약속 A", "node_type": "strategy", "sort_order": 1, "created_at": "2026-01-01T00:00:00Z"},
        {"id": "i1", "pledge_id": "p-1", "parent_id": "pr1", "content": "세부 1", "node_type": "action", "sort_order": 1, "created_at": "2026-01-01T00:00:00Z"},
        {"id": "i2", "pledge_id": "p-1", "parent_id": "pr1", "content": "세부 2", "node_type": "action", "sort_order": 2, "created_at": "2026-01-01T00:00:00Z"},
        {"id": "i3", "pledge_id": "p-1", "parent_id": "pr1", "content": "세부 3", "node_type": "action", "sort_order": 3, "created_at": "2026-01-01T00:00:00Z"},
        {"id": "pr2", "pledge_id": "p-1", "parent_id": "g1", "content": "약속 B (항목 없음)", "node_type": "strategy", "sort_order": 2, "created_at": "2026-01-01T00:00:00Z"},
        {"id": "g2", "pledge_id": "p-1", "parent_id": None, "content": "목표", "node_type": "goal", "sort_order": 2, "created_at": "2026-01-01T00:00:00Z"},
        {"id": "x1", "pledge_id": "p-1", "parent_id": "g2", "content": "목표 아래 항목", "node_type": "action", "sort_order": 1, "created_at": "2026-01-01T00:00:00Z"},
    ]


def _sample_progress_rows():
    return [
        # i1 has an older 40 (->2.0) and a newer 100 (->5.0); latest must win.
        {"id": "pg-1a", "pledge_node_id": "i1", "progress_rate": 40, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"},
        {"id": "pg-1b", "pledge_node_id": "i1", "progress_rate": 100, "evaluation_date": "2026-02-01", "created_at": "2026-02-01T00:00:00Z"},
        # i2 stored on the legacy 0~5 score scale (3.5 -> 3.5).
        {"id": "pg-2", "pledge_node_id": "i2", "progress_rate": 3.5, "evaluation_date": "2026-01-15", "created_at": "2026-01-15T00:00:00Z"},
        # i3 latest rate is out of range (120 -> 6.0 > 5) -> invalid, counted as target only.
        {"id": "pg-3", "pledge_node_id": "i3", "progress_rate": 120, "evaluation_date": "2026-01-15", "created_at": "2026-01-15T00:00:00Z"},
        # childless promise B is itself a target (80 -> 4.0).
        {"id": "pg-4", "pledge_node_id": "pr2", "progress_rate": 80, "evaluation_date": "2026-01-15", "created_at": "2026-01-15T00:00:00Z"},
        # node under the non-execution goal must be ignored.
        {"id": "pg-5", "pledge_node_id": "x1", "progress_rate": 100, "evaluation_date": "2026-01-15", "created_at": "2026-01-15T00:00:00Z"},
    ]


def _embed_progress_rows(node_id, rows):
    return [
        {
            "id": row["id"],
            "pledge_node_id": node_id,
            "progress_rate": row["progress_rate"],
            "evaluation_date": row["evaluation_date"],
            "created_at": row["created_at"],
        }
        for row in rows
        if row["pledge_node_id"] == node_id
    ]


def _sample_embed_pledge():
    progress_rows = _sample_progress_rows()
    nodes = []
    for node in _sample_nodes():
        embedded = dict(node)
        embedded["progress"] = _embed_progress_rows(node["id"], progress_rows)
        nodes.append(embedded)
    return {
        "id": "p-1",
        "candidate_election_id": "ce-1",
        "status": "active",
        "pledge_nodes": nodes,
    }


class PrecomputeFlagTests(unittest.TestCase):
    def test_default_off(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(stats_service.PRECOMPUTE_ENV, None)
            self.assertFalse(stats_service.precompute_enabled())

    def test_truthy_and_falsy_values(self):
        for raw in ("1", "true", "TRUE", "yes", "on", " 1 "):
            with patch.dict(os.environ, {stats_service.PRECOMPUTE_ENV: raw}):
                self.assertTrue(stats_service.precompute_enabled(), raw)
        for raw in ("0", "false", "", "no", "off"):
            with patch.dict(os.environ, {stats_service.PRECOMPUTE_ENV: raw}):
                self.assertFalse(stats_service.precompute_enabled(), raw)


class ComputePledgeStatsTests(unittest.TestCase):
    def test_compute_matches_live_rules(self):
        nodes = _sample_nodes()
        progress_rows = _sample_progress_rows()
        latest = stats_service.latest_progress_row_map(progress_rows)

        # Same latest-row map as app._latest_progress_row_map.
        self.assertEqual(
            {key: row["id"] for key, row in latest.items()},
            {key: row["id"] for key, row in app_module._latest_progress_row_map(progress_rows).items()},
        )
        self.assertEqual(latest["i1"]["id"], "pg-1b")

        stat = stats_service.compute_pledge_stats(nodes, latest)
        # targets: i1, i2, i3, pr2 -> 4; evaluated: i1(5.0), i2(3.5), pr2(4.0) -> 3; sum 12.5
        self.assertEqual(stat, {"target_count": 4, "evaluated_count": 3, "score_sum": 12.5})

        # Live fulfillment helper uses the same targets/scores: avg 12.5/3 -> *20 -> 83.
        self.assertEqual(progress_routes._calculate_pledge_fulfillment_rate(nodes, latest), 83)
        self.assertEqual(round(stat["score_sum"] / stat["evaluated_count"], 2), 4.17)

    def test_score_conversion_matches_both_live_helpers(self):
        for raw in (0, 10, 50, 100, 5, 2.5, 0.0, -1, 120, None, "bad"):
            self.assertEqual(
                stats_service.progress_rate_to_score(raw),
                progress_routes._db_progress_rate_to_score(raw),
                raw,
            )
            self.assertEqual(
                stats_service.progress_rate_to_score(raw),
                pledge_routes._promise_progress_rate_to_score(raw),
                raw,
            )

    def test_latest_map_orders_nulls_last_and_tiebreaks_by_created_at_then_id(self):
        rows = [
            {"id": "a", "pledge_node_id": "n1", "progress_rate": 20, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"},
            {"id": "b", "pledge_node_id": "n1", "progress_rate": 40, "evaluation_date": "2026-01-01", "created_at": "2026-01-02T00:00:00Z"},
            {"id": "c", "pledge_node_id": "n2", "progress_rate": 60, "evaluation_date": None, "created_at": "2026-01-02T00:00:00Z"},
            {"id": "d", "pledge_node_id": "n2", "progress_rate": 80, "evaluation_date": "2025-12-31", "created_at": "2025-12-31T00:00:00Z"},
        ]
        latest = stats_service.latest_progress_row_map(rows)
        self.assertEqual(latest["n1"]["id"], "b")
        self.assertEqual(latest["n2"]["id"], "d")
        self.assertEqual(
            {k: v["id"] for k, v in latest.items()},
            {k: v["id"] for k, v in app_module._latest_progress_row_map(rows).items()},
        )

    def test_pledge_without_nodes_or_targets_is_zero(self):
        self.assertEqual(stats_service.compute_pledge_stats([], {}), {"target_count": 0, "evaluated_count": 0, "score_sum": 0.0})
        only_plain_goal = [{"id": "g", "pledge_id": "p", "parent_id": None, "content": "목표"}]
        self.assertEqual(stats_service.compute_pledge_stats(only_plain_goal, {}), {"target_count": 0, "evaluated_count": 0, "score_sum": 0.0})


class ProgressOverviewPrecomputeTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def _fake(self, *, view_rows=None, view_error=None, calls=None):
        view_rows = view_rows or []
        calls = calls if calls is not None else []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            params = dict(query_params or {})
            calls.append((method, table, params))
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": "c-1", "name": "이재명", "image": None}]
            if table == "candidate_elections":
                return [
                    {
                        "id": "ce-1",
                        "candidate_id": "c-1",
                        "election_id": "e-1",
                        "party": "더불어민주당",
                        "result": "당선",
                        "candidate_number": 1,
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ]
            if table == "elections":
                return [{"id": "e-1", "election_type": "대통령", "title": 21, "election_date": "2025-06-03"}]
            if table == stats_service.CE_STATS_VIEW:
                if view_error:
                    raise RuntimeError(view_error)
                return [dict(row) for row in view_rows]
            if table == "pledges":
                if "pledge_nodes" in str(params.get("select") or ""):
                    return [_sample_embed_pledge()]
                return []
            return []

        return fake_supabase_request

    @staticmethod
    def _view_row(**overrides):
        row = {
            "candidate_election_id": "ce-1",
            "pledge_count": 1,
            "stats_pledge_count": 1,
            "target_count": 4,
            "evaluated_count": 3,
            "score_sum": 12.5,
            "admin_pledge_count": 1,
            "admin_stats_pledge_count": 1,
            "admin_target_count": 4,
            "admin_evaluated_count": 3,
            "admin_score_sum": 12.5,
        }
        row.update(overrides)
        return row

    def test_flag_on_reads_rollup_view_and_skips_embed(self):
        calls = []
        fake = self._fake(view_rows=[self._view_row()], calls=calls)
        with patch.dict(os.environ, {stats_service.PRECOMPUTE_ENV: "1"}), patch.object(
            app_module, "_session_is_admin", return_value=False
        ), patch.object(app_module, "_supabase_request", side_effect=fake):
            resp = self.client.get("/api/progress-overview?limit=200")

        self.assertEqual(resp.status_code, 200)
        row = (resp.get_json() or {}).get("rows")[0]
        self.assertEqual(row["target_count"], 4)
        self.assertEqual(row["evaluated_count"], 3)
        self.assertEqual(row["avg_progress"], 4.17)
        self.assertIsNone(row["latest_evaluation_date"])
        view_calls = [call for call in calls if call[1] == stats_service.CE_STATS_VIEW]
        self.assertEqual(len(view_calls), 1)
        self.assertNotIn("admin_", str(view_calls[0][2].get("select") or ""))
        embed_calls = [call for call in calls if call[1] == "pledges" and "pledge_nodes" in str(call[2].get("select") or "")]
        self.assertEqual(embed_calls, [])

    def test_flag_on_admin_reads_admin_columns(self):
        calls = []
        fake = self._fake(
            view_rows=[self._view_row(admin_target_count=6, admin_evaluated_count=2, admin_score_sum=8.5)],
            calls=calls,
        )
        with patch.dict(os.environ, {stats_service.PRECOMPUTE_ENV: "1"}), patch.object(
            app_module, "_session_is_admin", return_value=True
        ), patch.object(app_module, "_supabase_request", side_effect=fake):
            resp = self.client.get("/api/progress-overview?limit=200")

        self.assertEqual(resp.status_code, 200)
        row = (resp.get_json() or {}).get("rows")[0]
        self.assertEqual(row["target_count"], 6)
        self.assertEqual(row["evaluated_count"], 2)
        self.assertEqual(row["avg_progress"], 4.25)
        view_calls = [call for call in calls if call[1] == stats_service.CE_STATS_VIEW]
        self.assertIn("admin_pledge_count", str(view_calls[0][2].get("select") or ""))

    def test_flag_on_incomplete_coverage_falls_back_to_live(self):
        calls = []
        fake = self._fake(
            view_rows=[self._view_row(pledge_count=2, stats_pledge_count=1)],
            calls=calls,
        )
        with patch.dict(os.environ, {stats_service.PRECOMPUTE_ENV: "1"}), patch.object(
            app_module, "_session_is_admin", return_value=False
        ), patch.object(app_module, "_supabase_request", side_effect=fake):
            resp = self.client.get("/api/progress-overview?limit=200")

        self.assertEqual(resp.status_code, 200)
        row = (resp.get_json() or {}).get("rows")[0]
        self.assertEqual(row["target_count"], 4)
        self.assertEqual(row["evaluated_count"], 3)
        self.assertEqual(row["avg_progress"], 4.17)
        self.assertEqual(row["latest_evaluation_date"], "2026-02-01")
        embed_calls = [call for call in calls if call[1] == "pledges" and "pledge_nodes" in str(call[2].get("select") or "")]
        self.assertEqual(len(embed_calls), 1)

    def test_flag_on_view_error_falls_back_to_live(self):
        calls = []
        fake = self._fake(
            view_error='Supabase request failed (404): {"code":"42P01","message":"relation \\"public.candidate_election_progress_stats\\" does not exist"}',
            calls=calls,
        )
        with patch.dict(os.environ, {stats_service.PRECOMPUTE_ENV: "1"}), patch.object(
            app_module, "_session_is_admin", return_value=False
        ), patch.object(app_module, "_supabase_request", side_effect=fake):
            resp = self.client.get("/api/progress-overview?limit=200")

        self.assertEqual(resp.status_code, 200)
        row = (resp.get_json() or {}).get("rows")[0]
        self.assertEqual((row["target_count"], row["evaluated_count"], row["avg_progress"]), (4, 3, 4.17))
        embed_calls = [call for call in calls if call[1] == "pledges" and "pledge_nodes" in str(call[2].get("select") or "")]
        self.assertEqual(len(embed_calls), 1)

    def test_flag_off_never_queries_view(self):
        calls = []
        fake = self._fake(view_rows=[self._view_row()], calls=calls)
        with patch.dict(os.environ, {}, clear=False), patch.object(
            app_module, "_session_is_admin", return_value=False
        ), patch.object(app_module, "_supabase_request", side_effect=fake):
            os.environ.pop(stats_service.PRECOMPUTE_ENV, None)
            resp = self.client.get("/api/progress-overview?limit=200")

        self.assertEqual(resp.status_code, 200)
        row = (resp.get_json() or {}).get("rows")[0]
        self.assertEqual((row["target_count"], row["evaluated_count"], row["avg_progress"]), (4, 3, 4.17))
        self.assertEqual(row["latest_evaluation_date"], "2026-02-01")
        self.assertFalse([call for call in calls if call[1] == stats_service.CE_STATS_VIEW])


class SelectedEvaluationDatesTests(unittest.TestCase):
    def setUp(self):
        app_module._api_cache.clear()
        self.client = app_module.app.test_client()

    @staticmethod
    def _fixture():
        active = _sample_embed_pledge()
        active["candidate_election_id"] = 1
        # Freshly registered backdated history does not replace the latest
        # effective evaluation; the same date with newer created_at does.
        i1 = next(n for n in active["pledge_nodes"] if n["id"] == "i1")
        i1["progress"].extend([
            {"id": "old-new-write", "pledge_node_id": "i1", "progress_rate": 0,
             "created_at": "2026-12-29T00:00:00Z", "evaluation_date": "2026-01-01"},
            {"id": "same-date", "pledge_node_id": "i1", "progress_rate": 40,
             "created_at": "2026-02-02T00:00:00Z", "evaluation_date": "2026-02-01"},
        ])
        # A newer invalid score and non-target cannot advance the date.
        for n in active["pledge_nodes"]:
            if n["id"] in {"i3", "x1"}:
                n["progress"][0]["evaluation_date"] = "2026-12-29"
        def other(ce_id, status, date, suffix):
            pledge = copy.deepcopy(_sample_embed_pledge())
            pledge.update(id="p-" + suffix, candidate_election_id=ce_id, status=status)
            for n in pledge["pledge_nodes"]:
                n["id"] += "-" + suffix
                n["pledge_id"] = pledge["id"]
                if n["parent_id"]:
                    n["parent_id"] += "-" + suffix
                for progress in n["progress"]:
                    progress["id"] += "-" + suffix
                    progress["pledge_node_id"] = n["id"]
                    progress["evaluation_date"] = date
            return pledge
        return {
            "candidates": [{"id": 1, "name": "공개"}],
            "candidate_elections": [
                {"id": 1, "candidate_id": 1, "election_id": 1, "result": "당선"},
                {"id": 2, "candidate_id": 1, "election_id": 2, "result": "당선"},
                {"id": 3, "candidate_id": 1, "election_id": 1, "result": "낙선"},
                {"id": 4, "candidate_id": 1, "election_id": 4, "result": "당선"},
            ],
            "elections": [{"id": 1, "title": 21, "election_type": "대통령선거"},
                          {"id": 2, "title": 22, "election_type": "국회의원"}],
            "pledges": [
                active, other(1, "hidden", "2026-12-20", "hidden"),
                other(1, "deleted", "2026-12-30", "deleted"),
                other(2, "active", "2026-12-31", "assembly"),
                other(3, "active", "2026-12-31", "losing"),
            ],
            stats_service.CE_STATS_VIEW: [
                dict(ProgressOverviewPrecomputeTests._view_row(
                    candidate_election_id=1, score_sum=9.5
                )),
            ],
        }

    def _request(self, fake, path, *, precompute="1", is_admin=False):
        with patch.dict(os.environ, {
            stats_service.PRECOMPUTE_ENV: precompute,
            "PUBLIC_ALLOWED_ELECTION_TYPES": "대통령",
        }), patch.object(app_module, "_session_is_admin", return_value=is_admin), patch.object(
            app_module, "_supabase_request", side_effect=fake.request
        ):
            return self.client.get(path)

    def test_selected_date_matches_live_and_keeps_default_rollup_fast(self):
        fake = _FakeTables(self._fixture())
        # Verify the targeted endpoint matches a forced live calculation
        # independently of the precompute feature switch.
        for flag in ("0", "1"):
            app_module._api_cache.clear()
            fake.calls.clear()
            response = self._request(fake, "/api/progress-evaluation-dates?ce=1", precompute=flag)
            self.assertEqual(response.status_code, 200)
            row = response.get_json()["rows"][0]
            self.assertEqual(row, {
                "candidate_election_id": "1", "target_count": 4,
                "evaluated_count": 3, "avg_progress": 3.17,
                "latest_evaluation_date": "2026-02-01",
            })
            self.assertIn("no-store", response.headers.get("Cache-Control", ""))
            self.assertFalse(any(c[1] == stats_service.CE_STATS_VIEW for c in fake.calls))
            pledge_calls = [c for c in fake.calls if c[1] == "pledges"]
            self.assertEqual(len(pledge_calls), 1)
            self.assertEqual(_in_values(pledge_calls[0][2]["candidate_election_id"]), {"1"})
        app_module._api_cache.clear()
        response = self._request(fake, "/api/progress-overview?election_type=대통령", precompute="0")
        live = next(r for r in response.get_json()["rows"] if r["candidate_election_id"] == 1)
        self.assertEqual(live["latest_evaluation_date"], row["latest_evaluation_date"])
        self.assertEqual(live["avg_progress"], row["avg_progress"])
        self.assertEqual(live["evaluated_count"], row["evaluated_count"])

    def test_visibility_and_admin_cache_separation(self):
        fake = _FakeTables(self._fixture())
        for query in ("ce=2", "ce=3", "ce=4", "ce=999"):
            fake.calls.clear()
            self.assertEqual(self._request(fake, "/api/progress-evaluation-dates?" + query).get_json(), {"rows": []})
            self.assertFalse(any(c[1] == "pledges" for c in fake.calls))
        path = "/api/progress-evaluation-dates?ce=1"
        admin = self._request(fake, path, is_admin=True).get_json()["rows"][0]
        self.assertEqual(admin["latest_evaluation_date"], "2026-12-20")
        public = self._request(fake, path).get_json()["rows"][0]
        self.assertEqual(public["latest_evaluation_date"], "2026-02-01")
        self.assertEqual(admin["evaluated_count"], 6)
        self.assertEqual(public["evaluated_count"], 3)

    def test_two_selected_terms_use_one_scoped_snapshot_and_repeat_is_cached(self):
        tables = self._fixture()
        tables["candidate_elections"][3].update(id=4, election_id=4)
        tables["elections"].append({"id": 4, "election_type": "대통령"})
        other = tables["pledges"][-1]
        other["candidate_election_id"] = 4
        fake = _FakeTables(tables)
        path = "/api/progress-evaluation-dates?ce=4&ce=1"
        response = self._request(fake, path)
        rows = response.get_json()["rows"]
        self.assertEqual({r["candidate_election_id"]: r["latest_evaluation_date"] for r in rows},
                         {"1": "2026-02-01", "4": "2026-12-31"})
        pledge_calls = [c for c in fake.calls if c[1] == "pledges"]
        self.assertEqual(len(pledge_calls), 1)
        self.assertEqual(_in_values(pledge_calls[0][2]["candidate_election_id"]), {"1", "4"})
        fake.calls.clear()
        self.assertEqual(self._request(fake, "/api/progress-evaluation-dates?ce=1&ce=4").get_json(),
                         response.get_json())
        self.assertEqual(fake.calls, [])

    def test_scope_rejects_invalid_or_too_many_ids_without_io(self):
        fake = _FakeTables(self._fixture())
        for query in ("", "ce=1&ce=2&ce=3", "ce=0", "ce=1%29", "ce=9223372036854775808"):
            self.assertEqual(self._request(fake, "/api/progress-evaluation-dates?" + query).status_code, 400)
        self.assertEqual(fake.calls, [])

    def test_scoped_live_fallback_when_embed_missing(self):
        tables = self._fixture()
        nodes, progress = [], []
        for pledge in tables["pledges"]:
            for embedded in pledge.pop("pledge_nodes"):
                progress.extend(embedded.pop("progress"))
                nodes.append(embedded)
        tables.update(pledge_nodes=nodes, pledge_node_progress=progress)
        fake = _FakeTables(tables)

        class Fallback:
            def request(self, method, table, query_params=None, **kw):
                if table == "pledges" and "pledge_nodes(" in str((query_params or {}).get("select")):
                    raise RuntimeError("PGRST200 missing relationship")
                return fake.request(method, table, query_params, **kw)
        response = self._request(Fallback(), "/api/progress-evaluation-dates?ce=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["rows"][0]["latest_evaluation_date"], "2026-02-01")


class PromisesPrecomputeTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    @staticmethod
    def _pledge_rows():
        return [
            {"id": "p-1", "candidate_election_id": "ce-1", "sort_order": 1, "title": "공약 1", "category": "경제", "status": "active", "created_at": "2026-01-01T00:00:00Z", "fulfillment_rate": 0},
            {"id": "p-2", "candidate_election_id": "ce-1", "sort_order": 2, "title": "공약 2", "category": "복지", "status": "active", "created_at": "2026-01-01T00:00:00Z", "fulfillment_rate": 80},
        ]

    def _fake(self, *, stats_rows=None, stats_error=None, calls=None):
        stats_rows = stats_rows or []
        calls = calls if calls is not None else []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            params = dict(query_params or {})
            calls.append((method, table, params))
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": "c-1", "name": "이재명"}]
            if table == "candidate_elections":
                return [
                    {
                        "id": "ce-1",
                        "candidate_id": "c-1",
                        "election_id": "e-1",
                        "party": "더불어민주당",
                        "result": "당선",
                        "candidate_number": 1,
                        "district": None,
                    }
                ]
            if table == "elections":
                return [{"id": "e-1", "election_type": "대통령", "title": 21, "election_date": "2025-06-03"}]
            if table == "pledges":
                select_text = str(params.get("select") or "")
                if "pledge_nodes" in select_text:
                    # Live fallback embed snapshot: p-1 has 2 leaves (100, 50), p-2 has 1 leaf (40).
                    return [
                        {
                            "id": "p-1",
                            "candidate_election_id": "ce-1",
                            "status": "active",
                            "pledge_nodes": [
                                {"id": "g1", "pledge_id": "p-1", "parent_id": None, "content": "이행 방법"},
                                {"id": "pr1", "pledge_id": "p-1", "parent_id": "g1", "content": "약속"},
                                {"id": "l1", "pledge_id": "p-1", "parent_id": "pr1", "content": "세부 1", "progress": [{"id": "pg1", "pledge_node_id": "l1", "progress_rate": 100, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"}]},
                                {"id": "l2", "pledge_id": "p-1", "parent_id": "pr1", "content": "세부 2", "progress": [{"id": "pg2", "pledge_node_id": "l2", "progress_rate": 50, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"}]},
                            ],
                        },
                        {
                            "id": "p-2",
                            "candidate_election_id": "ce-1",
                            "status": "active",
                            "pledge_nodes": [
                                {"id": "g2", "pledge_id": "p-2", "parent_id": None, "content": "이행 방법"},
                                {"id": "pr2", "pledge_id": "p-2", "parent_id": "g2", "content": "약속 2", "progress": [{"id": "pg3", "pledge_node_id": "pr2", "progress_rate": 40, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"}]},
                            ],
                        },
                    ]
                return [dict(row) for row in self._pledge_rows()]
            if table == stats_service.PLEDGE_STATS_TABLE:
                if stats_error:
                    raise RuntimeError(stats_error)
                allowed = _in_values(params.get("pledge_id"))
                return [dict(row) for row in stats_rows if str(row.get("pledge_id")) in allowed]
            return []

        return fake_supabase_request

    @staticmethod
    def _cards(resp):
        payload = resp.get_json() or {}
        return {row["pledge_id"]: row for row in payload.get("promises") or []}

    def test_flag_on_reads_pledge_stats_table_and_skips_embed(self):
        calls = []
        stats_rows = [
            {"pledge_id": "p-1", "target_count": 2, "evaluated_count": 2, "score_sum": 7.5},
            {"pledge_id": "p-2", "target_count": 1, "evaluated_count": 0, "score_sum": 0},
        ]
        fake = self._fake(stats_rows=stats_rows, calls=calls)
        with patch.dict(os.environ, {stats_service.PRECOMPUTE_ENV: "1"}), patch.object(
            app_module, "_session_is_admin", return_value=False
        ), patch.object(app_module, "_supabase_request", side_effect=fake):
            resp = self.client.get("/api/promises?fields=compact")

        self.assertEqual(resp.status_code, 200)
        cards = self._cards(resp)
        self.assertEqual(cards["p-1"]["progress_rate"], 3.75)
        self.assertEqual(cards["p-1"]["evaluated_count"], 2)
        self.assertEqual(cards["p-1"]["target_count"], 2)
        # p-2 has no evaluated target -> progress falls back to fulfillment_rate/20 = 4.0.
        self.assertEqual(cards["p-2"]["progress_rate"], 4.0)
        self.assertEqual(cards["p-2"]["evaluated_count"], 0)
        self.assertEqual(cards["p-2"]["target_count"], 1)
        stats_calls = [call for call in calls if call[1] == stats_service.PLEDGE_STATS_TABLE]
        self.assertEqual(len(stats_calls), 1)
        embed_calls = [call for call in calls if call[1] == "pledges" and "pledge_nodes" in str(call[2].get("select") or "")]
        self.assertEqual(embed_calls, [])

    def test_flag_on_missing_stats_row_falls_back_to_live(self):
        calls = []
        # p-2 missing -> coverage < 100% -> live calculation for the whole request.
        stats_rows = [{"pledge_id": "p-1", "target_count": 99, "evaluated_count": 99, "score_sum": 99}]
        fake = self._fake(stats_rows=stats_rows, calls=calls)
        with patch.dict(os.environ, {stats_service.PRECOMPUTE_ENV: "1"}), patch.object(
            app_module, "_session_is_admin", return_value=False
        ), patch.object(app_module, "_supabase_request", side_effect=fake):
            resp = self.client.get("/api/promises?fields=compact")

        self.assertEqual(resp.status_code, 200)
        cards = self._cards(resp)
        self.assertEqual(cards["p-1"]["progress_rate"], 3.75)
        self.assertEqual((cards["p-1"]["target_count"], cards["p-1"]["evaluated_count"]), (2, 2))
        self.assertEqual(cards["p-2"]["progress_rate"], 2.0)
        self.assertEqual((cards["p-2"]["target_count"], cards["p-2"]["evaluated_count"]), (1, 1))
        embed_calls = [call for call in calls if call[1] == "pledges" and "pledge_nodes" in str(call[2].get("select") or "")]
        self.assertEqual(len(embed_calls), 1)

    def test_flag_on_stats_error_falls_back_to_live(self):
        calls = []
        fake = self._fake(stats_error='relation "public.pledge_progress_stats" does not exist', calls=calls)
        with patch.dict(os.environ, {stats_service.PRECOMPUTE_ENV: "1"}), patch.object(
            app_module, "_session_is_admin", return_value=False
        ), patch.object(app_module, "_supabase_request", side_effect=fake):
            resp = self.client.get("/api/promises")

        self.assertEqual(resp.status_code, 200)
        cards = self._cards(resp)
        self.assertEqual(cards["p-1"]["progress_rate"], 3.75)
        self.assertEqual(cards["p-2"]["progress_rate"], 2.0)
        embed_calls = [call for call in calls if call[1] == "pledges" and "pledge_nodes" in str(call[2].get("select") or "")]
        self.assertEqual(len(embed_calls), 1)

    def test_flag_off_never_queries_stats_table(self):
        calls = []
        fake = self._fake(stats_rows=[], calls=calls)
        with patch.dict(os.environ, {}, clear=False), patch.object(
            app_module, "_session_is_admin", return_value=False
        ), patch.object(app_module, "_supabase_request", side_effect=fake):
            os.environ.pop(stats_service.PRECOMPUTE_ENV, None)
            resp = self.client.get("/api/promises?fields=compact")

        self.assertEqual(resp.status_code, 200)
        cards = self._cards(resp)
        self.assertEqual(cards["p-1"]["progress_rate"], 3.75)
        self.assertFalse([call for call in calls if call[1] == stats_service.PLEDGE_STATS_TABLE])


class WriteHookTests(unittest.TestCase):
    def test_fulfillment_sync_upserts_precomputed_stats(self):
        captured = []

        def fake_request(method, table, query_params=None, payload=None, extra_headers=None):
            captured.append((method, table, dict(query_params or {}), payload, extra_headers))
            if method == "GET" and table == "pledge_node_progress":
                return [
                    {"id": "pr-1", "pledge_node_id": "i1", "progress_rate": 100, "evaluation_date": "2026-03-01"},
                    {"id": "pr-2", "pledge_node_id": "i2", "progress_rate": 50, "evaluation_date": "2026-03-01"},
                ]
            return []

        nodes = [
            {"id": "g1", "pledge_id": "p-1", "parent_id": None, "content": "이행 방법", "sort_order": 1},
            {"id": "pr1", "pledge_id": "p-1", "parent_id": "g1", "content": "약속", "sort_order": 1},
            {"id": "i1", "pledge_id": "p-1", "parent_id": "pr1", "content": "세부 1", "sort_order": 1},
            {"id": "i2", "pledge_id": "p-1", "parent_id": "pr1", "content": "세부 2", "sort_order": 2},
        ]
        with (
            patch.object(progress_routes, "_fetch_pledge_nodes", return_value=nodes),
            patch.object(progress_routes, "_supabase_request", side_effect=fake_request),
            patch.object(app_module, "_supabase_request", side_effect=fake_request),
        ):
            rate = progress_routes._sync_pledge_fulfillment_rate("p-1", now="2026-03-02T00:00:00Z")

        self.assertEqual(rate, 75)
        patch_calls = [call for call in captured if call[0] == "PATCH" and call[1] == "pledges"]
        self.assertEqual(len(patch_calls), 1)
        self.assertEqual((patch_calls[0][3] or {}).get("fulfillment_rate"), 75)

        upsert_calls = [call for call in captured if call[0] == "POST" and call[1] == stats_service.PLEDGE_STATS_TABLE]
        self.assertEqual(len(upsert_calls), 1)
        payload = upsert_calls[0][3]
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["pledge_id"], "p-1")
        self.assertEqual(payload[0]["target_count"], 2)
        self.assertEqual(payload[0]["evaluated_count"], 2)
        self.assertEqual(payload[0]["score_sum"], 7.5)
        self.assertEqual(payload[0]["algorithm_version"], 1)
        self.assertIn("resolution=merge-duplicates", (upsert_calls[0][4] or {}).get("Prefer", ""))
        self.assertIn("computed_at", payload[0])

    def test_fulfillment_sync_still_succeeds_when_stats_upsert_fails(self):
        captured = []

        def fake_request(method, table, query_params=None, payload=None, extra_headers=None):
            captured.append((method, table))
            if method == "GET" and table == "pledge_node_progress":
                return [{"id": "pr-1", "pledge_node_id": "i1", "progress_rate": 100, "evaluation_date": "2026-03-01"}]
            if method == "POST" and table == stats_service.PLEDGE_STATS_TABLE:
                raise RuntimeError("Supabase request failed (500): boom")
            return []

        nodes = [
            {"id": "g1", "pledge_id": "p-1", "parent_id": None, "content": "이행 방법", "sort_order": 1},
            {"id": "pr1", "pledge_id": "p-1", "parent_id": "g1", "content": "약속", "sort_order": 1},
            {"id": "i1", "pledge_id": "p-1", "parent_id": "pr1", "content": "세부 1", "sort_order": 1},
        ]
        with (
            patch.object(progress_routes, "_fetch_pledge_nodes", return_value=nodes),
            patch.object(progress_routes, "_supabase_request", side_effect=fake_request),
            patch.object(app_module, "_supabase_request", side_effect=fake_request),
        ):
            rate = progress_routes._sync_pledge_fulfillment_rate("p-1", now="2026-03-02T00:00:00Z")

        self.assertEqual(rate, 100)
        self.assertIn(("PATCH", "pledges"), captured)

    def test_refresh_pledge_progress_stats_helper_upserts_and_swallows_errors(self):
        captured = []

        def fake_request(method, table, query_params=None, payload=None, extra_headers=None):
            captured.append((method, table, payload, extra_headers))
            return []

        with (
            patch.object(pledge_routes, "_fetch_pledge_nodes", return_value=_sample_nodes()),
            patch.object(pledge_routes, "_fetch_progress_rows_for_node_ids", return_value=_sample_progress_rows()),
            patch.object(pledge_routes, "_supabase_request", side_effect=fake_request),
        ):
            self.assertTrue(pledge_routes._refresh_pledge_progress_stats("p-1"))

        upsert_calls = [call for call in captured if call[0] == "POST" and call[1] == stats_service.PLEDGE_STATS_TABLE]
        self.assertEqual(len(upsert_calls), 1)
        row = upsert_calls[0][2][0]
        self.assertEqual((row["pledge_id"], row["target_count"], row["evaluated_count"], row["score_sum"]), ("p-1", 4, 3, 12.5))

        with patch.object(pledge_routes, "_fetch_pledge_nodes", side_effect=RuntimeError("network down")):
            self.assertFalse(pledge_routes._refresh_pledge_progress_stats("p-1"))

    def test_pledge_create_calls_stats_refresh(self):
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as sess:
            sess["user_id"] = "u-1"
            sess["email"] = "u1@example.com"

        def fake_insert_with_optional_fields(table, payload, optional_fields):
            if table == "pledges":
                return {"id": "pledge-1", **(payload or {})}
            self.fail(f"unexpected insert table: {table}")

        validated = {
            "candidate_election_id": "ce-1",
            "sort_order": 1,
            "title": "공약",
            "raw_text": "원문",
            "category": "경제",
            "parse_type": None,
            "structure_version": None,
            "fulfillment_rate": 0,
            "status": "active",
        }
        with (
            patch.object(app_module, "_validate_pledge_payload", return_value=validated),
            patch.object(app_module, "_insert_pledge_tree"),
            patch.object(app_module, "_fetch_pledge_nodes", return_value=[]),
            patch.object(app_module, "_supabase_insert_with_optional_fields", side_effect=fake_insert_with_optional_fields),
            patch.object(pledge_routes, "_refresh_pledge_progress_stats") as refresh_mock,
        ):
            resp = self.client.post("/api/pledges", json={"raw_text": "원문"})

        self.assertEqual(resp.status_code, 201)
        refresh_mock.assert_called_once_with("pledge-1")

    def test_tree_rebuild_calls_stats_refresh(self):
        client = app_module.app.test_client()
        with client.session_transaction() as sess:
            sess["user_id"] = "admin-1"
            sess["email"] = "admin@example.com"

        current = {
            "id": "p-1",
            "candidate_election_id": "ce-1",
            "sort_order": 1,
            "title": "공약",
            "raw_text": "예전 원문",
            "category": "경제",
            "parse_type": None,
            "structure_version": None,
            "fulfillment_rate": 40,
            "status": "active",
            "created_by": "u-1",
        }
        validated = dict(current, raw_text="바뀐 원문")
        snapshot = {"nodes": [], "source_links": [], "progress_rows": [], "progress_source_links": []}
        restore_summary = {"restored_source_links": 0, "restored_progress": 0, "restored_progress_source_links": 0, "failed": 0}

        with (
            patch.object(app_module, "_is_admin", return_value=True),
            patch.object(app_module, "_get_pledge_row", return_value=current),
            patch.object(app_module, "_validate_pledge_payload", return_value=validated),
            patch.object(pledge_routes, "_snapshot_pledge_tree_state", return_value=snapshot),
            patch.object(app_module, "_delete_pledge_tree"),
            patch.object(app_module, "_insert_pledge_tree"),
            patch.object(pledge_routes, "_restore_pledge_tree_state", return_value=restore_summary),
            patch.object(app_module, "_supabase_patch_with_optional_fields"),
            patch.object(pledge_routes, "_refresh_pledge_progress_stats") as refresh_mock,
        ):
            resp = client.patch("/api/admin/pledges/p-1", json={"raw_text": "바뀐 원문"})

        self.assertEqual(resp.status_code, 200)
        self.assertTrue((resp.get_json() or {}).get("tree_rebuilt"))
        refresh_mock.assert_called_once_with("p-1")


class ReconcileScriptTests(unittest.TestCase):
    @staticmethod
    def _tables():
        nodes = [
            {"id": "g1", "pledge_id": "p-1", "parent_id": None, "content": "이행 방법", "sort_order": 1, "created_at": "2026-01-01T00:00:00Z"},
            {"id": "pr1", "pledge_id": "p-1", "parent_id": "g1", "content": "약속", "sort_order": 1, "created_at": "2026-01-01T00:00:00Z"},
            {"id": "i1", "pledge_id": "p-1", "parent_id": "pr1", "content": "세부 1", "sort_order": 1, "created_at": "2026-01-01T00:00:00Z"},
            {"id": "i2", "pledge_id": "p-1", "parent_id": "pr1", "content": "세부 2", "sort_order": 2, "created_at": "2026-01-01T00:00:00Z"},
            {"id": "g2", "pledge_id": "p-2", "parent_id": None, "content": "이행 방법", "sort_order": 1, "created_at": "2026-01-01T00:00:00Z"},
            {"id": "pr2", "pledge_id": "p-2", "parent_id": "g2", "content": "약속 2", "sort_order": 1, "created_at": "2026-01-01T00:00:00Z"},
        ]
        progress = [
            {"id": "pg1", "pledge_node_id": "i1", "progress_rate": 100, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"},
            {"id": "pg2", "pledge_node_id": "i2", "progress_rate": 50, "evaluation_date": "2026-01-01", "created_at": "2026-01-01T00:00:00Z"},
        ]
        return {
            "pledges": [{"id": "p-1"}, {"id": "p-3"}, {"id": "p-2"}],
            "pledge_nodes": list(reversed(nodes)),
            "pledge_node_progress": list(reversed(progress)),
            "pledge_progress_stats": [
                {"pledge_id": "p-1", "target_count": 2, "evaluated_count": 2, "score_sum": 7.5},
                {"pledge_id": "p-3", "target_count": 1, "evaluated_count": 0, "score_sum": 0},
            ],
        }

    def test_detects_missing_and_mismatched_then_apply_repairs(self):
        fake = _FakeTables(self._tables())
        report = reconcile_module.reconcile(fake.request, apply=False)
        self.assertFalse(report["ok"])
        self.assertEqual(report["pledges_total"], 3)
        self.assertEqual([item["pledge_id"] for item in report["missing"]], ["p-2"])
        self.assertEqual(report["missing"][0], {"pledge_id": "p-2", "target_count": 1, "evaluated_count": 0, "score_sum": 0.0})
        self.assertEqual([item["pledge_id"] for item in report["mismatched"]], ["p-3"])
        self.assertEqual(report["mismatched"][0]["expected"], {"target_count": 0, "evaluated_count": 0, "score_sum": 0.0})
        self.assertEqual(report["mismatched"][0]["stored"], {"target_count": 1, "evaluated_count": 0, "score_sum": 0.0})
        self.assertEqual(report["expected_totals"], {"target_count": 3, "evaluated_count": 2, "score_sum": 7.5})
        self.assertEqual(report["applied"], 0)

        # --apply: p-2 (missing) + p-3 (mismatched) are upserted, then verified.
        tables = self._tables()
        fake = _FakeTables(tables)
        report = reconcile_module.reconcile(fake.request, apply=True)
        self.assertTrue(report["ok"])
        self.assertEqual(report["missing_count_before"], 1)
        self.assertEqual(report["mismatched_count_before"], 1)
        self.assertEqual(report["applied"], 2)
        self.assertEqual(report["missing_count"], 0)
        self.assertEqual(report["mismatched_count"], 0)

        stored = {row["pledge_id"]: row for row in fake.tables["pledge_progress_stats"]}
        self.assertEqual((stored["p-2"]["target_count"], stored["p-2"]["evaluated_count"], stored["p-2"]["score_sum"]), (1, 0, 0.0))
        self.assertEqual((stored["p-3"]["target_count"], stored["p-3"]["evaluated_count"], stored["p-3"]["score_sum"]), (0, 0, 0.0))
        upsert_calls = [call for call in fake.calls if call[0] == "POST" and call[1] == "pledge_progress_stats"]
        self.assertEqual(len(upsert_calls), 1)
        self.assertIn("resolution=merge-duplicates", (upsert_calls[0][4] or {}).get("Prefer", ""))

    def test_all_matching_reports_ok(self):
        tables = self._tables()
        tables["pledge_progress_stats"] = [
            {"pledge_id": "p-1", "target_count": 2, "evaluated_count": 2, "score_sum": 7.5},
            {"pledge_id": "p-2", "target_count": 1, "evaluated_count": 0, "score_sum": 0},
            {"pledge_id": "p-3", "target_count": 0, "evaluated_count": 0, "score_sum": 0},
        ]
        fake = _FakeTables(tables)
        report = reconcile_module.reconcile(fake.request, apply=False)
        self.assertTrue(report["ok"])
        self.assertEqual(report["missing_count"], 0)
        self.assertEqual(report["mismatched_count"], 0)


if __name__ == "__main__":
    unittest.main()
