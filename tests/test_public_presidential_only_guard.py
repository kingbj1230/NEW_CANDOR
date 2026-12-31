"""Public presidential-only visibility guard.

Until the National Assembly (국회의원) data is public, public screens, public
APIs and sitemap.xml must expose 대통령 elections only. Admin sessions keep
full access, and PUBLIC_ALLOWED_ELECTION_TYPES opens more types without a
code change.
"""
import copy
import os
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
import routes.candidate as candidate_routes
from services import public_visibility_service as visibility
from test_recent_evaluations_api import apply_feed_scope


LEE_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
YOON_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
ASSEMBLY_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"

P1 = "11111111-1111-4111-8111-111111111111"  # 이재명 대통령 공약
P2 = "22222222-2222-4222-8222-222222222222"  # 이재명 국회의원 공약
P3 = "33333333-3333-4333-8333-333333333333"  # 윤석열 대통령 공약
P4 = "44444444-4444-4444-8444-444444444444"  # 김국회 국회의원 공약

E_PRES = "e-21"
E_ASSEMBLY = "e-22"

CE_LEE_PRES = "ce-1"
CE_LEE_ASSEMBLY = "ce-2"
CE_YOON_PRES = "ce-3"
CE_ASSEMBLY_ONLY = "ce-4"


def _in_values(raw):
    text = str(raw or "")
    if not text.startswith("in.(") or not text.endswith(")"):
        return None
    values = set()
    for part in text[4:-1].split(","):
        part = part.strip()
        if part.startswith('"') and part.endswith('"'):
            part = part[1:-1]
        if part:
            values.add(part)
    return values


class FakeSupabase:
    """Small PostgREST stand-in with candidate_elections / pledges embeds."""

    def __init__(self, tables):
        self.tables = tables

    def _embedded_election(self, election_id):
        for row in self.tables.get("elections", []):
            if str(row.get("id")) == str(election_id):
                return copy.deepcopy(row)
        return None

    def request(self, method, table, query_params=None, payload=None, extra_headers=None):
        params = dict(query_params or {})
        if method != "GET":
            return []
        select_text = str(params.get("select") or "")
        rows = copy.deepcopy(self.tables.get(table) or [])

        if table == "candidate_elections":
            if "election:elections" in select_text:
                for row in rows:
                    row["election"] = self._embedded_election(row.get("election_id"))
            if "pledges:pledges" in select_text:
                for row in rows:
                    row["pledges"] = [
                        copy.deepcopy(p)
                        for p in (self.tables.get("pledges") or [])
                        if str(p.get("candidate_election_id")) == str(row.get("id"))
                    ]
        if table == "pledges" and "pledge_nodes" in select_text:
            nodes_by_pledge = {}
            for node in self.tables.get("pledge_nodes") or []:
                node_row = copy.deepcopy(node)
                node_row["progress"] = [
                    copy.deepcopy(pg)
                    for pg in (self.tables.get("pledge_node_progress") or [])
                    if str(pg.get("pledge_node_id")) == str(node.get("id"))
                ]
                nodes_by_pledge.setdefault(str(node.get("pledge_id")), []).append(node_row)
            for row in rows:
                row["pledge_nodes"] = nodes_by_pledge.get(str(row.get("id")), [])

        if table == "pledge_node_progress":
            rows = apply_feed_scope(rows, params, self.tables)
        for key, value in params.items():
            if key.startswith("feed_node.") or key in {"select", "order", "limit", "offset"}:
                continue
            text = str(value)
            if text.startswith("eq."):
                target = text[3:]
                rows = [row for row in rows if str(row.get(key)) == target]
            elif text.startswith("in.("):
                values = _in_values(text)
                rows = [row for row in rows if str(row.get(key)) in values]

        order_text = str(params.get("order") or "")
        if order_text:
            first = order_text.split(",")[0].strip()
            field = first.split(".")[0]
            descending = ".desc" in first
            non_null = [row for row in rows if row.get(field) is not None]
            nulls = [row for row in rows if row.get(field) is None]
            non_null.sort(key=lambda row: str(row.get(field)), reverse=descending)
            rows = non_null + nulls

        try:
            limit = int(params.get("limit") or 1000)
        except (TypeError, ValueError):
            limit = 1000
        try:
            offset = int(params.get("offset") or 0)
        except (TypeError, ValueError):
            offset = 0
        return rows[offset: offset + limit]


def build_mixed_tables():
    """대통령 + 국회의원 data: 이재명 is mixed, 윤석열 대통령 only, 김국회 국회의원 only."""
    return {
        "elections": [
            {"id": E_PRES, "election_type": "대통령", "title": 21, "election_date": "2025-06-03"},
            # Later date than the presidential one so an unguarded "latest" would pick it.
            {"id": E_ASSEMBLY, "election_type": "국회의원", "title": 22, "election_date": "2030-04-10"},
        ],
        "candidates": [
            {"id": LEE_ID, "name": "이재명", "image": None, "birth_date": "1963-12-08"},
            {"id": YOON_ID, "name": "윤석열", "image": None, "birth_date": "1960-12-18"},
            {"id": ASSEMBLY_ID, "name": "김국회", "image": None, "birth_date": "1970-01-01"},
        ],
        "candidate_elections": [
            {
                "id": CE_LEE_PRES,
                "candidate_id": LEE_ID,
                "election_id": E_PRES,
                "party": "더불어민주당",
                "result": "당선",
                "is_elect": True,
                "candidate_number": 1,
                "created_at": "2025-05-01T00:00:00Z",
            },
            {
                "id": CE_LEE_ASSEMBLY,
                "candidate_id": LEE_ID,
                "election_id": E_ASSEMBLY,
                "party": "더불어민주당",
                "result": "당선",
                "is_elect": True,
                "candidate_number": 1,
                "district": "인천 계양구 을",
                "created_at": "2030-03-01T00:00:00Z",
            },
            {
                "id": CE_YOON_PRES,
                "candidate_id": YOON_ID,
                "election_id": E_PRES,
                "party": "국민의힘",
                "result": "낙선",
                "is_elect": False,
                "candidate_number": 2,
                "created_at": "2025-05-01T00:00:00Z",
            },
            {
                "id": CE_ASSEMBLY_ONLY,
                "candidate_id": ASSEMBLY_ID,
                "election_id": E_ASSEMBLY,
                "party": "국민의힘",
                "result": "당선",
                "is_elect": True,
                "candidate_number": 3,
                "district": "서울 강남구 갑",
                "created_at": "2030-03-01T00:00:00Z",
            },
        ],
        "pledges": [
            {
                "id": P1,
                "candidate_election_id": CE_LEE_PRES,
                "sort_order": 1,
                "title": "대통령 공약 하나",
                "raw_text": "목표\n대통령 약속",
                "category": "경제",
                "fulfillment_rate": 0,
                "status": "active",
                "created_at": "2025-06-01T00:00:00Z",
            },
            {
                "id": P2,
                "candidate_election_id": CE_LEE_ASSEMBLY,
                "sort_order": 1,
                "title": "국회의원 공약 하나",
                "raw_text": "목표\n국회의원 약속",
                "category": "지역",
                "fulfillment_rate": 0,
                "status": "active",
                "created_at": "2030-04-01T00:00:00Z",
            },
            {
                "id": P3,
                "candidate_election_id": CE_YOON_PRES,
                "sort_order": 2,
                "title": "대통령 공약 둘",
                "raw_text": "목표\n대통령 약속 둘",
                "category": "외교",
                "fulfillment_rate": 0,
                "status": "active",
                "created_at": "2025-06-02T00:00:00Z",
            },
            {
                "id": P4,
                "candidate_election_id": CE_ASSEMBLY_ONLY,
                "sort_order": 1,
                "title": "국회의원 공약 둘",
                "raw_text": "목표\n국회의원 약속 둘",
                "category": "지역",
                "fulfillment_rate": 0,
                "status": "active",
                "created_at": "2030-04-02T00:00:00Z",
            },
        ],
        "terms": [
            {
                "id": "t-1",
                "candidate_id": LEE_ID,
                "election_id": E_PRES,
                "position": "대통령",
                "term_start": "2025-06-04",
                "term_end": "2030-06-03",
                "created_at": "2025-06-04T00:00:00Z",
            },
            {
                "id": "t-2",
                "candidate_id": LEE_ID,
                "election_id": E_ASSEMBLY,
                "position": "국회의원",
                "term_start": "2030-05-30",
                "term_end": "2034-05-29",
                "created_at": "2030-05-30T00:00:00Z",
            },
        ],
        "pledge_nodes": [
            {"id": "n-1", "pledge_id": P1, "parent_id": None, "content": "이행 방법", "level": 1, "sort_order": 0},
            {"id": "n-2", "pledge_id": P1, "parent_id": "n-1", "content": "약속 세부", "level": 2, "sort_order": 0},
            {"id": "n-3", "pledge_id": P2, "parent_id": None, "content": "이행 방법", "level": 1, "sort_order": 0},
            {"id": "n-4", "pledge_id": P2, "parent_id": "n-3", "content": "국회 세부", "level": 2, "sort_order": 0},
            {"id": "n-5", "pledge_id": P3, "parent_id": None, "content": "이행 방법", "level": 1, "sort_order": 0},
            {"id": "n-6", "pledge_id": P3, "parent_id": "n-5", "content": "대통령 세부", "level": 2, "sort_order": 0},
            {"id": "n-7", "pledge_id": P4, "parent_id": None, "content": "이행 방법", "level": 1, "sort_order": 0},
            {"id": "n-8", "pledge_id": P4, "parent_id": "n-7", "content": "국회 세부 둘", "level": 2, "sort_order": 0},
        ],
        "pledge_node_progress": [
            # 국회의원 evaluations are newest: the public feed must still skip them.
            {
                "id": "pg-1",
                "pledge_node_id": "n-2",
                "progress_rate": 80,
                "status": "in_progress",
                "reason": "대통령 평가",
                "evaluator": "평가자",
                "evaluation_date": "2026-12-26",
                "created_at": "2026-12-26T01:00:00Z",
                "updated_at": "2026-12-26T02:00:00Z",
            },
            {
                "id": "pg-2",
                "pledge_node_id": "n-4",
                "progress_rate": 90,
                "status": "in_progress",
                "reason": "국회의원 평가",
                "evaluator": "평가자",
                "evaluation_date": "2026-12-27",
                "created_at": "2026-12-27T01:00:00Z",
                "updated_at": "2026-12-27T02:00:00Z",
            },
            {
                "id": "pg-3",
                "pledge_node_id": "n-6",
                "progress_rate": 60,
                "status": "in_progress",
                "reason": "대통령 평가 둘",
                "evaluator": "평가자",
                "evaluation_date": "2026-12-25",
                "created_at": "2026-12-25T01:00:00Z",
                "updated_at": "2026-12-25T02:00:00Z",
            },
            {
                "id": "pg-4",
                "pledge_node_id": "n-8",
                "progress_rate": 70,
                "status": "in_progress",
                "reason": "국회의원 평가 둘",
                "evaluator": "평가자",
                "evaluation_date": "2026-12-27",
                "created_at": "2026-12-27T03:00:00Z",
                "updated_at": "2026-12-27T04:00:00Z",
            },
        ],
    }


def build_presidential_only_tables():
    tables = build_mixed_tables()
    hidden_ce_ids = {CE_LEE_ASSEMBLY, CE_ASSEMBLY_ONLY}
    tables["candidate_elections"] = [
        row for row in tables["candidate_elections"] if row["id"] not in hidden_ce_ids
    ]
    tables["pledges"] = [
        row for row in tables["pledges"] if row["candidate_election_id"] not in hidden_ce_ids
    ]
    tables["candidates"] = [row for row in tables["candidates"] if row["id"] != ASSEMBLY_ID]
    tables["terms"] = [row for row in tables["terms"] if row["election_id"] == E_PRES]
    return tables


def _passthrough_attach(rows, **kwargs):
    return rows


class GuardTestBase(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()
        with candidate_routes._DETAIL_TREE_POSTPROCESS_CACHE_LOCK:
            candidate_routes._DETAIL_TREE_POSTPROCESS_CACHE.clear()

    def _get(self, path, *, is_admin=False, tables=None):
        fake = FakeSupabase(tables or build_mixed_tables())
        with (
            patch.object(app_module, "_session_is_admin", return_value=is_admin),
            patch.object(app_module, "_supabase_request", side_effect=fake.request),
            patch.object(app_module, "_attach_pledge_tree_rows", side_effect=_passthrough_attach),
        ):
            return self.client.get(path)


class VisibilityServiceTests(unittest.TestCase):
    def test_default_allows_presidential_only(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(visibility.PUBLIC_ALLOWED_ELECTION_TYPES_ENV, None)
            self.assertEqual(visibility.public_allowed_election_types(), frozenset({"대통령"}))
            self.assertEqual(visibility.visibility_cache_variant(False), "public")
            self.assertEqual(visibility.visibility_cache_variant(True), "admin")
            self.assertTrue(visibility.is_election_type_public("대통령"))
            self.assertTrue(visibility.is_election_type_public("presidential"))
            self.assertTrue(visibility.is_election_type_public(""))
            self.assertTrue(visibility.is_election_type_public(None))
            self.assertFalse(visibility.is_election_type_public("국회의원"))
            self.assertFalse(visibility.is_election_type_public("지방선거"))

    def test_switch_env_opens_types_and_changes_public_cache_variant(self):
        with patch.dict(os.environ, {visibility.PUBLIC_ALLOWED_ELECTION_TYPES_ENV: " 대통령 ; 국회의원 "}):
            self.assertEqual(
                visibility.public_allowed_election_types(), frozenset({"대통령", "국회의원"})
            )
            self.assertEqual(
                visibility.visibility_cache_variant(False), "public:국회의원,대통령"
            )
            self.assertEqual(visibility.visibility_cache_variant(True), "admin")
            self.assertTrue(visibility.is_election_type_public("국회의원"))
        with patch.dict(os.environ, {visibility.PUBLIC_ALLOWED_ELECTION_TYPES_ENV: "   "}):
            self.assertEqual(visibility.public_allowed_election_types(), frozenset({"대통령"}))

    def test_candidate_visibility_rule(self):
        links = [{"id": "ce-1"}, {"id": "ce-2"}]
        self.assertTrue(visibility.is_candidate_publicly_visible([], []))  # legacy orphan
        self.assertFalse(visibility.is_candidate_publicly_visible([], links))
        self.assertTrue(visibility.is_candidate_publicly_visible([links[0]], links))


class PublicListEndpointGuardTests(GuardTestBase):
    def test_politicians_list_hides_assembly_only_and_uses_presidential_latest(self):
        resp = self._get("/api/politicians")
        self.assertEqual(resp.status_code, 200)
        rows = {row["id"]: row for row in (resp.get_json() or {}).get("politicians") or []}
        self.assertEqual(set(rows.keys()), {LEE_ID, YOON_ID})
        self.assertNotIn(ASSEMBLY_ID, rows)
        lee = rows[LEE_ID]
        self.assertEqual(lee["election_title"], "제21대 대통령 선거")
        self.assertEqual(lee["party"], "더불어민주당")
        self.assertNotIn("district", lee)
        self.assertEqual(rows[YOON_ID]["election_title"], "제21대 대통령 선거")
        self.assertNotIn("국회의원", resp.get_data(as_text=True))

    def test_promises_list_only_shows_presidential_pledges_and_candidates(self):
        for query in ("", "?fields=compact"):
            app_module._api_cache.clear()
            resp = self._get(f"/api/promises{query}")
            self.assertEqual(resp.status_code, 200)
            payload = resp.get_json() or {}
            self.assertEqual(payload.get("total"), 2, query)
            pledge_ids = {row["pledge_id"] for row in payload.get("promises") or []}
            self.assertEqual(pledge_ids, {P1, P3})
            candidate_ids = {row["id"] for row in payload.get("candidates") or []}
            self.assertEqual(candidate_ids, {LEE_ID, YOON_ID})
            body = resp.get_data(as_text=True)
            self.assertNotIn("국회의원", body)
            self.assertNotIn("김국회", body)

    def test_progress_overview_only_shows_presidential_rows(self):
        resp = self._get("/api/progress-overview?limit=200")
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertEqual(payload.get("total"), 2)
        self.assertEqual({row["election_type"] for row in payload.get("rows") or []}, {"대통령"})
        self.assertEqual(
            {row["candidate_election_id"] for row in payload.get("rows") or []},
            {CE_LEE_PRES, CE_YOON_PRES},
        )

    def test_progress_overview_election_type_query_cannot_bypass_guard(self):
        for query in ("?election_type=국회의원", "?limit=200&election_type=%EA%B5%AD%ED%9A%8C%EC%9D%98%EC%9B%90"):
            resp = self._get(f"/api/progress-overview{query}")
            self.assertEqual(resp.status_code, 200, query)
            payload = resp.get_json() or {}
            self.assertEqual(payload.get("rows"), [], query)
            self.assertEqual(payload.get("total"), 0, query)

    def test_recent_evaluations_skips_assembly_pledges(self):
        resp = self._get("/api/recent-evaluations?limit=10")
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        items = payload.get("items") or []
        self.assertTrue(items)
        self.assertEqual({item["pledge_id"] for item in items}, {P1, P3})
        self.assertEqual({item["election_title"] for item in items}, {"제21대 대통령 선거"})
        self.assertNotIn("국회의원", resp.get_data(as_text=True))

    def test_sitemap_only_lists_presidential_politicians_and_pledges(self):
        resp = self._get("/sitemap.xml")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertEqual(body.count("<url>"), 10 + 1 + 2)
        self.assertIn(f"/politicians/{LEE_ID}", body)
        self.assertIn(f"/politicians/{YOON_ID}", body)
        self.assertIn(f"/promises/{P1}", body)
        self.assertNotIn(f"/politicians/{ASSEMBLY_ID}", body)
        self.assertNotIn(f"/promises/{P2}", body)
        self.assertNotIn(f"/promises/{P3}", body)
        self.assertNotIn(f"/promises/{P4}", body)


class PublicDetailEndpointGuardTests(GuardTestBase):
    def test_assembly_only_politician_is_404_everywhere_public(self):
        for path in (
            f"/api/politicians/{ASSEMBLY_ID}",
            f"/politicians/{ASSEMBLY_ID}",
            f"/api/politicians/{ASSEMBLY_ID}/pledges/{P4}/detail",
        ):
            app_module._api_cache.clear()
            resp = self._get(path)
            self.assertEqual(resp.status_code, 404, path)
        self.assertEqual(self._get(f"/api/politicians/{ASSEMBLY_ID}").get_json(), {"error": "not found"})

    def test_mixed_politician_detail_shows_presidential_history_only(self):
        resp = self._get(f"/api/politicians/{LEE_ID}")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertNotIn("국회의원", body)
        self.assertNotIn("김국회", body)
        payload = resp.get_json() or {}
        self.assertEqual([row["pledge_id"] if "pledge_id" in row else row["id"] for row in payload.get("pledges") or []], [P1])
        self.assertEqual([section["candidate_election_id"] for section in payload.get("election_sections") or []], [CE_LEE_PRES])
        self.assertEqual([row["id"] for row in payload.get("election_history") or []], [CE_LEE_PRES])
        self.assertEqual(payload["election_sections"][0]["election"]["title"], "제21대 대통령 선거")
        # 국회의원 term (later term_start) must not become the public position.
        self.assertEqual([row["id"] for row in payload.get("terms") or []], ["t-1"])
        self.assertEqual(payload["candidate"].get("position"), "대통령")
        self.assertNotIn("district", payload["candidate"])

    def test_mixed_politician_page_ssr_shows_presidential_only(self):
        resp = self._get(f"/politicians/{LEE_ID}")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("이재명", html)
        self.assertIn("제21대 대통령 선거", html)
        self.assertIn("대통령 공약 하나", html)
        self.assertNotIn("국회의원", html)
        self.assertNotIn("국회의원 공약 하나", html)

    def test_assembly_pledge_detail_is_404_public(self):
        api_resp = self._get(f"/api/promises/{P2}")
        self.assertEqual(api_resp.status_code, 404)
        app_module._api_cache.clear()
        page_resp = self._get(f"/promises/{P2}")
        self.assertEqual(page_resp.status_code, 404)
        # A hidden-election pledge reached through the mixed politician route too.
        app_module._api_cache.clear()
        mixed_resp = self._get(f"/api/politicians/{LEE_ID}/pledges/{P2}/detail")
        self.assertEqual(mixed_resp.status_code, 404)

    def test_presidential_pledge_detail_stays_public(self):
        api_resp = self._get(f"/api/promises/{P1}")
        self.assertEqual(api_resp.status_code, 200)
        self.assertEqual(api_resp.get_json()["pledge"]["election_title"], "제21대 대통령 선거")
        app_module._api_cache.clear()
        page_resp = self._get(f"/promises/{P1}")
        self.assertEqual(page_resp.status_code, 200)
        self.assertIn("대통령 공약 하나", page_resp.get_data(as_text=True))


class AdminFullAccessTests(GuardTestBase):
    def test_admin_sees_all_election_types_on_every_public_read(self):
        resp = self._get("/api/politicians", is_admin=True)
        rows = {row["id"]: row for row in (resp.get_json() or {}).get("politicians") or []}
        self.assertEqual(set(rows.keys()), {LEE_ID, YOON_ID, ASSEMBLY_ID})
        self.assertEqual(rows[LEE_ID]["election_title"], "제22대 국회의원 선거")
        self.assertEqual(rows[LEE_ID]["district"], "인천 계양구 을")

        app_module._api_cache.clear()
        promises = self._get("/api/promises", is_admin=True).get_json() or {}
        self.assertEqual(promises.get("total"), 4)
        self.assertEqual({row["id"] for row in promises.get("candidates") or []}, {LEE_ID, YOON_ID, ASSEMBLY_ID})

        app_module._api_cache.clear()
        overview = self._get("/api/progress-overview?limit=200", is_admin=True).get_json() or {}
        self.assertEqual(overview.get("total"), 4)
        self.assertEqual({row["election_type"] for row in overview.get("rows") or []}, {"대통령", "국회의원"})

        app_module._api_cache.clear()
        recent = self._get("/api/recent-evaluations?limit=10", is_admin=True).get_json() or {}
        self.assertEqual({item["pledge_id"] for item in recent.get("items") or []}, {P1, P2, P3, P4})

    def test_admin_detail_routes_show_assembly_data(self):
        resp = self._get(f"/api/politicians/{LEE_ID}", is_admin=True)
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertTrue(payload.get("is_admin"))
        self.assertEqual(
            {row["id"] for row in payload.get("election_history") or []},
            {CE_LEE_PRES, CE_LEE_ASSEMBLY},
        )
        self.assertEqual(
            {row["id"] for row in payload.get("pledges") or []}, {P1, P2}
        )
        self.assertEqual({row["id"] for row in payload.get("terms") or []}, {"t-1", "t-2"})

        app_module._api_cache.clear()
        assembly_detail = self._get(f"/api/politicians/{ASSEMBLY_ID}", is_admin=True)
        self.assertEqual(assembly_detail.status_code, 200)

        app_module._api_cache.clear()
        pledge_detail = self._get(f"/api/promises/{P2}", is_admin=True)
        self.assertEqual(pledge_detail.status_code, 200)

        app_module._api_cache.clear()
        pledge_page = self._get(f"/promises/{P2}", is_admin=True)
        self.assertEqual(pledge_page.status_code, 200)


class SwitchOpenTests(GuardTestBase):
    ENV = {visibility.PUBLIC_ALLOWED_ELECTION_TYPES_ENV: "대통령,국회의원"}

    def test_switch_opens_assembly_data_to_public_immediately(self):
        tables = build_mixed_tables()
        with patch.dict(os.environ, self.ENV):
            resp = self._get("/api/politicians", tables=tables)
            self.assertEqual(
                {row["id"] for row in (resp.get_json() or {}).get("politicians") or []},
                {LEE_ID, YOON_ID, ASSEMBLY_ID},
            )

            app_module._api_cache.clear()
            promises = self._get("/api/promises", tables=tables).get_json() or {}
            self.assertEqual(promises.get("total"), 4)

            app_module._api_cache.clear()
            overview = self._get("/api/progress-overview?limit=200", tables=tables).get_json() or {}
            self.assertEqual(overview.get("total"), 4)

            app_module._api_cache.clear()
            assembly_only = self._get(
                "/api/progress-overview?limit=200&election_type=국회의원", tables=tables
            ).get_json() or {}
            self.assertEqual(assembly_only.get("total"), 2)

            app_module._api_cache.clear()
            recent = self._get("/api/recent-evaluations?limit=10", tables=tables).get_json() or {}
            self.assertEqual({item["pledge_id"] for item in recent.get("items") or []}, {P1, P2, P3, P4})

            app_module._api_cache.clear()
            detail = self._get(f"/api/politicians/{ASSEMBLY_ID}", tables=tables)
            self.assertEqual(detail.status_code, 200)

            app_module._api_cache.clear()
            pledge = self._get(f"/api/promises/{P2}", tables=tables)
            self.assertEqual(pledge.status_code, 200)

            app_module._api_cache.clear()
            sitemap = self._get("/sitemap.xml", tables=tables).get_data(as_text=True)
            self.assertIn(f"/politicians/{ASSEMBLY_ID}", sitemap)
            self.assertIn(f"/promises/{P2}", sitemap)
            self.assertIn(f"/promises/{P4}", sitemap)


class PresidentialOnlyDatasetUnchangedTests(GuardTestBase):
    def test_presidential_only_data_matches_previous_behaviour(self):
        tables = build_presidential_only_tables()
        politicians = self._get("/api/politicians", tables=tables).get_json() or {}
        self.assertEqual(
            {row["id"] for row in politicians.get("politicians") or []}, {LEE_ID, YOON_ID}
        )
        app_module._api_cache.clear()
        promises = self._get("/api/promises", tables=tables).get_json() or {}
        self.assertEqual(promises.get("total"), 2)
        app_module._api_cache.clear()
        overview = self._get("/api/progress-overview?limit=200", tables=tables).get_json() or {}
        self.assertEqual(overview.get("total"), 2)
        app_module._api_cache.clear()
        detail = self._get(f"/api/politicians/{LEE_ID}", tables=tables)
        self.assertEqual(detail.status_code, 200)
        payload = detail.get_json() or {}
        self.assertEqual([row["id"] for row in payload.get("pledges") or []], [P1])
        app_module._api_cache.clear()
        sitemap = self._get("/sitemap.xml", tables=tables).get_data(as_text=True)
        self.assertEqual(sitemap.count("<url>"), 10 + 1 + 2)


if __name__ == "__main__":
    unittest.main()
