import os
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
from services import recent_evaluations_service as service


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


def apply_feed_scope(rows, params, tables):
    """Emulate the inner embeds and anti/inner election join before pagination."""
    if "feed_node:pledge_nodes!inner(" not in str(params.get("select") or ""):
        return rows
    assert "feed_pledge:pledges!inner(" in params["select"]
    assert params.get("feed_node.feed_pledge.or") == (
        '(status.is.null,status.not.imatch."^[[:space:]]*(hidden|deleted)[[:space:]]*$")'
    )
    excluded = _in_values(params.get("feed_node.feed_pledge.excluded.election_id"))
    included = _in_values(params.get("feed_node.feed_pledge.included.election_id"))
    if excluded is not None:
        assert "excluded:candidate_elections(" in params["select"]
        assert params.get("feed_node.feed_pledge.excluded") == "is.null"
    if included is not None:
        assert "included:candidate_elections!inner(" in params["select"]
    nodes = {str(row["id"]): row for row in tables.get("pledge_nodes", [])}
    pledges = {str(row["id"]): row for row in tables.get("pledges", [])}
    links = {str(row["id"]): row for row in tables.get("candidate_elections", [])}
    visible = []
    for row in rows:
        node = nodes.get(str(row.get("pledge_node_id"))) or {}
        pledge = pledges.get(str(node.get("pledge_id")))
        if not pledge or str(pledge.get("status") or "active").strip().lower() in {"hidden", "deleted"}:
            continue
        election_id = str((links.get(str(pledge.get("candidate_election_id"))) or {}).get("election_id"))
        if excluded is not None and election_id in excluded:
            continue
        if included is not None and election_id not in included:
            continue
        visible.append(row)
    return visible


class FakeSupabase:
    """Small PostgREST stand-in: eq / in filters, limit-offset paging, simple order."""

    def __init__(self, tables=None, *, missing_columns=None):
        self.tables = tables or {}
        self.calls = []
        self.missing_columns = set(missing_columns or ())

    def request(self, method, table, query_params=None, payload=None, extra_headers=None):
        params = dict(query_params or {})
        self.calls.append((method, table, params))
        if method != "GET":
            return []
        select_text = str(params.get("select") or "")
        for missing in self.missing_columns:
            if missing in select_text:
                raise RuntimeError(
                    "Supabase request failed (400): "
                    '{"code":"42703","message":"column %s does not exist"}' % missing
                )
        order_text = str(params.get("order") or "")
        for missing in self.missing_columns:
            if missing in order_text:
                raise RuntimeError(
                    "Supabase request failed (400): "
                    '{"code":"42703","message":"column %s does not exist"}' % missing
                )

        rows = [dict(row) for row in (self.tables.get(table) or [])]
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

        if order_text:
            for term in reversed(order_text.split(",")):
                field = term.split(".")[0]
                descending = ".desc" in term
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


def build_fixture_tables():
    long_node_text = "가" * 150
    return {
        "pledge_node_progress": [
            {
                "id": "pg-01",
                "pledge_node_id": "n-1",
                "progress_rate": 70,
                "status": "planned",
                "reason": "  이행\t중간 점검  ",
                "evaluator": "gimbeomjun64@gmail.com",
                "evaluation_date": "2026-12-21",
                "created_at": "2026-12-21T01:00:00Z",
                "updated_at": "2026-12-22T10:00:00Z",
            },
            {
                "id": "pg-02",
                "pledge_node_id": "n-2",
                "progress_rate": 80,
                "status": "in_progress",
                "reason": "최신 평가 이유",
                "evaluator": "owner@example.com",
                "evaluation_date": "2026-12-22",
                "created_at": "2026-12-21T02:00:00Z",
                "updated_at": "2026-12-22T11:00:00Z",
            },
            {
                "id": "pg-03",
                "pledge_node_id": "n-3",
                "progress_rate": 90,
                "status": "completed",
                "reason": "숨김 공약 평가",
                "evaluator": "hidden@example.com",
                "evaluation_date": "2026-12-22",
                "created_at": "2026-12-21T03:00:00Z",
                "updated_at": "2026-12-22T09:00:00Z",
            },
            {
                "id": "pg-04",
                "pledge_node_id": "n-4",
                "progress_rate": 5,
                "status": "completed",
                "reason": "5점 환산 레거시",
                "evaluator": "법률소비자연맹",
                "evaluation_date": "2026-12-20",
                "created_at": "2026-12-20T04:00:00Z",
                "updated_at": "2026-12-22T08:00:00Z",
            },
            {
                "id": "pg-05",
                "pledge_node_id": "n-5",
                "progress_rate": 40,
                "status": "planned",
                "reason": "삭제 공약 평가",
                "evaluator": None,
                "evaluation_date": "2026-12-20",
                "created_at": "2026-12-20T05:00:00Z",
                "updated_at": "2026-12-22T07:00:00Z",
            },
            {
                "id": "pg-06",
                "pledge_node_id": "n-6",
                "progress_rate": 0,
                "status": "planned",
                "reason": "착수 전",
                "evaluator": "평가위원회",
                "evaluation_date": "2026-12-19",
                "created_at": "2026-12-19T06:00:00Z",
                "updated_at": None,
            },
            {
                "id": "pg-07",
                "pledge_node_id": "n-7",
                "progress_rate": None,
                "status": "planned",
                "reason": "미평가 행",
                "evaluator": None,
                "evaluation_date": "2026-12-18",
                "created_at": "2026-12-18T01:00:00Z",
                "updated_at": "2026-12-22T12:00:00Z",
            },
            {
                "id": "pg-08",
                "pledge_node_id": "n-missing",
                "progress_rate": 60,
                "status": "in_progress",
                "reason": "노드 없는 평가",
                "evaluator": None,
                "evaluation_date": "2026-12-18",
                "created_at": "2026-12-18T02:00:00Z",
                "updated_at": "2026-12-22T12:30:00Z",
            },
            {
                "id": "pg-09",
                "pledge_node_id": "n-8",
                "progress_rate": 70,
                "status": "planned",
                "reason": "옛 상태 보정 대상",
                "evaluator": "평가자",
                "evaluation_date": "2026-12-19",
                "created_at": "2026-12-19T03:00:00Z",
                "updated_at": "2026-12-22T06:00:00Z",
            },
        ],
        "pledge_nodes": [
            {"id": "n-1", "pledge_id": "p-1", "content": "목표 공약 이행 방법", "name": "item"},
            {"id": "n-2", "pledge_id": "p-1", "content": "  최신   평가된\n세부 항목  ", "name": "item"},
            {"id": "n-3", "pledge_id": "p-2", "content": "숨김 항목", "name": "item"},
            {"id": "n-4", "pledge_id": "p-3", "content": long_node_text, "name": "item"},
            {"id": "n-5", "pledge_id": "p-4", "content": "삭제 항목", "name": "item"},
            {"id": "n-6", "pledge_id": "p-5", "content": "착수 전 항목", "name": "item"},
            {"id": "n-7", "pledge_id": "p-1", "content": "미평가 항목", "name": "item"},
            {"id": "n-8", "pledge_id": "p-6", "content": "옛 상태 항목", "name": "item"},
        ],
        "pledges": [
            {"id": "p-1", "title": "공약 하나", "status": "active", "candidate_election_id": "ce-1"},
            {"id": "p-2", "title": "숨김 공약", "status": "hidden", "candidate_election_id": "ce-2"},
            {"id": "p-3", "title": "공약 셋", "status": "active", "candidate_election_id": "ce-2"},
            {"id": "p-4", "title": "삭제 공약", "status": "deleted", "candidate_election_id": "ce-3"},
            {"id": "p-5", "title": "공약 다섯", "status": "active", "candidate_election_id": "ce-3"},
            {"id": "p-6", "title": "공약 여섯", "status": "active", "candidate_election_id": "ce-1"},
        ],
        "candidate_elections": [
            {"id": "ce-1", "candidate_id": "c-1", "election_id": "e-1"},
            {"id": "ce-2", "candidate_id": "c-2", "election_id": "e-1"},
            {"id": "ce-3", "candidate_id": "c-3", "election_id": "e-1"},
        ],
        "candidates": [
            {"id": "c-1", "name": "이재명"},
            {"id": "c-2", "name": "김대중"},
            {"id": "c-3", "name": "윤석열"},
        ],
        "elections": [
            {"id": "e-1", "title": 21, "election_type": "대통령", "election_date": "2025-06-03"},
        ],
        "sources": [
            {"id": "s-1", "title": "출처 1", "url": "https://example.go.kr/1"},
            {"id": "s-2", "title": "출처 2", "url": "https://example.go.kr/2"},
            {"id": "s-3", "title": "출처 3", "url": "https://example.go.kr/3"},
            {"id": "s-4", "title": "출처 4", "url": "https://example.go.kr/4"},
            {"id": "s-bad", "title": "악성 출처", "url": "javascript:alert(1)"},
        ],
        "pledge_node_progress_sources": [
            {"id": "ps-01", "pledge_node_progress_id": "pg-02", "source_id": "s-1"},
            {"id": "ps-02", "pledge_node_progress_id": "pg-02", "source_id": "s-2"},
            {"id": "ps-03", "pledge_node_progress_id": "pg-02", "source_id": "s-3"},
            {"id": "ps-04", "pledge_node_progress_id": "pg-02", "source_id": "s-4"},
            {"id": "ps-05", "pledge_node_progress_id": "pg-04", "source_id": "s-missing"},
            {"id": "ps-06", "pledge_node_progress_id": "pg-06", "source_id": "s-bad"},
        ],
    }


class RecentEvaluationsServiceTests(unittest.TestCase):
    def test_normalize_recent_limit(self):
        self.assertEqual(service.normalize_recent_limit(None), 15)
        self.assertEqual(service.normalize_recent_limit(""), 15)
        self.assertEqual(service.normalize_recent_limit("abc"), 15)
        self.assertEqual(service.normalize_recent_limit("1.5"), 15)
        self.assertEqual(service.normalize_recent_limit("0"), 1)
        self.assertEqual(service.normalize_recent_limit("-5"), 1)
        self.assertEqual(service.normalize_recent_limit("1"), 1)
        self.assertEqual(service.normalize_recent_limit("15"), 15)
        self.assertEqual(service.normalize_recent_limit("50"), 50)
        self.assertEqual(service.normalize_recent_limit("999"), 50)

    def test_progress_rate_to_score(self):
        self.assertEqual(service.progress_rate_to_score(80), 4.0)
        self.assertEqual(service.progress_rate_to_score(100), 5.0)
        self.assertEqual(service.progress_rate_to_score(70), 3.5)
        self.assertEqual(service.progress_rate_to_score(0), 0.0)
        self.assertEqual(service.progress_rate_to_score(5), 5.0)
        self.assertEqual(service.progress_rate_to_score(2.5), 2.5)
        self.assertIsNone(service.progress_rate_to_score(None))

    def test_concise_text_collapses_and_truncates(self):
        self.assertEqual(service.concise_text("  a\n\tb   c ", 20), "a b c")
        shortened = service.concise_text("가" * 150, 120)
        self.assertEqual(len(shortened), 120)
        self.assertTrue(shortened.endswith("…"))
        self.assertEqual(service.concise_text(None, 10), "")


class RecentEvaluationsApiTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def _get_with_db(self, url, fake):
        with patch.object(app_module, "_supabase_request", side_effect=fake.request):
            return self.client.get(url)

    def test_feed_structure_privacy_dedupe_and_sources(self):
        fake = FakeSupabase(build_fixture_tables())
        resp = self._get_with_db("/api/recent-evaluations?limit=4", fake)

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertEqual(payload.get("source_note"), "평가·수정된 최신 공약 항목 기준")
        self.assertEqual(payload.get("limit"), 4)
        items = payload.get("items") or []
        self.assertEqual(payload.get("count"), len(items))
        self.assertEqual([item.get("progress_id") for item in items], ["pg-02", "pg-04", "pg-09", "pg-06"])

        first = items[0]
        self.assertEqual(first.get("pledge_id"), "p-1")
        self.assertEqual(first.get("pledge_title"), "공약 하나")
        self.assertEqual(first.get("pledge_url"), "/promises/p-1")
        self.assertEqual(first.get("politician_id"), "c-1")
        self.assertEqual(first.get("politician_name"), "이재명")
        self.assertEqual(first.get("politician_url"), "/politicians/c-1")
        self.assertEqual(first.get("election_title"), "제21대 대통령 선거")
        self.assertEqual(first.get("node_text"), "최신 평가된 세부 항목")
        self.assertEqual(first.get("progress_rate"), 80.0)
        self.assertEqual(first.get("score"), 4.0)
        self.assertEqual(first.get("status"), "in_progress")
        self.assertEqual(first.get("reason"), "최신 평가 이유")
        self.assertEqual(first.get("evaluator"), "평가자")
        self.assertEqual(first.get("evaluation_date"), "2026-12-22")
        self.assertEqual(first.get("updated_at"), "2026-12-22T11:00:00Z")
        self.assertEqual(first.get("created_at"), "2026-12-21T02:00:00Z")
        self.assertEqual(
            first.get("sources"),
            [
                {"title": "출처 1", "url": "https://example.go.kr/1"},
                {"title": "출처 2", "url": "https://example.go.kr/2"},
                {"title": "출처 3", "url": "https://example.go.kr/3"},
            ],
        )
        for source in first.get("sources"):
            self.assertEqual(set(source.keys()), {"title", "url"})

        legacy = items[1]
        self.assertEqual(legacy.get("progress_id"), "pg-04")
        self.assertEqual(legacy.get("progress_rate"), 5.0)
        self.assertEqual(legacy.get("score"), 5.0)
        self.assertEqual(legacy.get("status"), "completed")
        self.assertEqual(legacy.get("evaluator"), "법률소비자연맹")
        self.assertEqual(legacy.get("politician_name"), "김대중")
        self.assertEqual(len(legacy.get("node_text")), service.NODE_TEXT_MAX_CHARS)
        self.assertTrue(legacy.get("node_text").endswith("…"))
        self.assertEqual(legacy.get("sources"), [])

        stale = items[2]
        self.assertEqual(stale.get("progress_id"), "pg-09")
        self.assertEqual(stale.get("status"), "in_progress")
        self.assertEqual(stale.get("progress_rate"), 70.0)
        self.assertEqual(stale.get("score"), 3.5)

        zero = items[3]
        self.assertEqual(zero.get("progress_id"), "pg-06")
        self.assertEqual(zero.get("progress_rate"), 0.0)
        self.assertEqual(zero.get("score"), 0.0)
        self.assertEqual(zero.get("status"), "planned")
        self.assertIsNone(zero.get("updated_at"))
        self.assertEqual(zero.get("evaluator"), "평가위원회")
        self.assertEqual(zero.get("sources"), [{"title": "악성 출처", "url": ""}])

        body = resp.get_data(as_text=True)
        self.assertNotIn("@", body)
        self.assertNotIn("created_by", body)
        self.assertNotIn("updated_by", body)
        self.assertNotIn("숨김 공약", body)
        self.assertNotIn("삭제 공약", body)
        self.assertNotIn("gimbeomjun64", body)

    def test_limit_defaults_and_clamps(self):
        for raw, expected in (
            ("", 15),
            ("?limit=abc", 15),
            ("?limit=0", 1),
            ("?limit=-3", 1),
            ("?limit=999", 50),
            ("?limit=7", 7),
        ):
            app_module._api_cache.clear()
            fake = FakeSupabase({})
            url = "/api/recent-evaluations" + raw
            resp = self._get_with_db(url, fake)
            self.assertEqual(resp.status_code, 200)
            payload = resp.get_json() or {}
            self.assertEqual(payload.get("limit"), expected, raw)
            self.assertEqual(payload.get("items"), [])
            self.assertEqual(payload.get("count"), 0)
            self.assertEqual(payload.get("source_note"), "평가·수정된 최신 공약 항목 기준")

    def test_public_cdn_headers_and_in_memory_cache(self):
        fake = FakeSupabase(build_fixture_tables())
        resp = self._get_with_db("/api/recent-evaluations?limit=3", fake)
        self.assertEqual(resp.status_code, 200)
        cache_control = resp.headers.get("Cache-Control", "")
        self.assertIn("public", cache_control)
        self.assertIn("s-maxage=1800", cache_control)
        self.assertIn("stale-while-revalidate=86400", cache_control)
        self.assertNotIn("Cookie", resp.headers.get("Vary", ""))

        calls_after_first = len(fake.calls)
        self.assertGreater(calls_after_first, 0)
        second = self._get_with_db("/api/recent-evaluations?limit=3", fake)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(fake.calls), calls_after_first)
        self.assertEqual(second.get_json(), resp.get_json())

        # Different limit is a separate cache entry.
        third = self._get_with_db("/api/recent-evaluations?limit=2", fake)
        self.assertEqual(third.status_code, 200)
        self.assertGreater(len(fake.calls), calls_after_first)

        # Authenticated requests keep no-store even when the payload is cached.
        with self.client.session_transaction() as sess:
            sess["user_id"] = "user-1"
            sess["email"] = "user@example.com"
        authed = self._get_with_db("/api/recent-evaluations?limit=3", fake)
        self.assertEqual(authed.status_code, 200)
        authed_cache = authed.headers.get("Cache-Control", "")
        self.assertIn("no-store", authed_cache)
        self.assertNotIn("public", authed_cache)

    def test_supabase_runtime_errors_return_503_json(self):
        for message in (
            "Supabase request failed (network): timeout",
            "Supabase request failed (500): internal error",
        ):
            app_module._api_cache.clear()

            def failing_request(*args, **kwargs):
                raise RuntimeError(message)

            with patch.object(app_module, "_supabase_request", side_effect=failing_request):
                resp = self.client.get("/api/recent-evaluations?limit=5")
            self.assertEqual(resp.status_code, 503)
            payload = resp.get_json() or {}
            self.assertIn("연결 문제", payload.get("error", ""))
            self.assertIn("no-store", resp.headers.get("Cache-Control", ""))

    def test_progress_page_falls_back_when_updated_at_column_missing(self):
        tables = build_fixture_tables()
        for row in tables["pledge_node_progress"]:
            row.pop("updated_at", None)
        fake = FakeSupabase(tables, missing_columns=["updated_at"])
        resp = self._get_with_db("/api/recent-evaluations?limit=1", fake)
        self.assertEqual(resp.status_code, 200)
        items = (resp.get_json() or {}).get("items") or []
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].get("progress_id"), "pg-02")
        self.assertIsNone(items[0].get("updated_at"))

    def test_newer_nonpublic_rows_cannot_exhaust_the_public_scan(self):
        tables = build_fixture_tables()
        tables["elections"].append({"id": "e-a", "election_type": "국회의원", "title": 1})
        tables["candidate_elections"].append(
            {"id": "ce-a", "candidate_id": "c-1", "election_id": "e-a"}
        )
        for idx in range(2100):
            # Mix embargoed active pledges with hidden/deleted pledges in
            # public elections; the latter must stay hidden from admins too.
            pledge_id, node_id = f"p-new-{idx}", f"n-new-{idx}"
            is_assembly = idx % 3 == 0
            status = "active" if is_assembly else (" Hidden " if idx % 3 == 1 else "deleted")
            tables["pledges"].append({
                "id": pledge_id, "title": "synthetic", "candidate_election_id": "ce-a" if is_assembly else "ce-1",
                "status": status,
            })
            tables["pledge_nodes"].append({"id": node_id, "pledge_id": pledge_id, "content": "synthetic"})
            tables["pledge_node_progress"].append({
                "id": f"pg-new-{idx:04d}", "pledge_node_id": node_id, "progress_rate": 50,
                "created_at": "2026-12-30T10:00:00Z", "updated_at": "2026-12-30T11:00:00Z",
            })

        fake = FakeSupabase(tables)
        path = "/api/recent-evaluations?limit=4"
        with patch.dict(os.environ, {"PUBLIC_ALLOWED_ELECTION_TYPES": "대통령"}):
            resp = self._get_with_db(path, fake)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual([row["progress_id"] for row in resp.get_json()["items"]],
                             ["pg-02", "pg-04", "pg-09", "pg-06"])
        progress_calls = [params for _, table, params in fake.calls if table == "pledge_node_progress"]
        self.assertEqual(len(progress_calls), 1)
        self.assertEqual(progress_calls[0].get("offset"), "0")
        with patch.dict(os.environ, {"PUBLIC_ALLOWED_ELECTION_TYPES": "대통령,국회의원"}):
            resp = self._get_with_db(path, fake)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual([row["progress_id"] for row in resp.get_json()["items"]],
                             ["pg-new-2097", "pg-new-2094", "pg-new-2091", "pg-new-2088"])
        with patch.dict(os.environ, {"PUBLIC_ALLOWED_ELECTION_TYPES": "국회의원"}):
            resp = self._get_with_db(path, fake)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual([row["progress_id"] for row in resp.get_json()["items"]],
                             ["pg-new-2097", "pg-new-2094", "pg-new-2091", "pg-new-2088"])
        with patch.dict(os.environ, {"PUBLIC_ALLOWED_ELECTION_TYPES": "대통령"}):
            with patch.object(app_module, "_session_is_admin", return_value=True):
                resp = self._get_with_db(path, fake)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual([row["progress_id"] for row in resp.get_json()["items"]],
                                 ["pg-new-2097", "pg-new-2094", "pg-new-2091", "pg-new-2088"])
            self.assertEqual(self._get_with_db(path, fake).get_json()["items"][0]["progress_id"], "pg-02")

    def test_election_alias_null_and_missing_link_keep_legacy_visibility(self):
        for election_type in ("  PRESIDENTIAL ", None, "  "):
            with self.subTest(election_type=election_type):
                tables = build_fixture_tables()
                tables["elections"][0]["election_type"] = election_type
                tables["candidate_elections"][2]["election_id"] = None
                tables["pledges"][-1]["candidate_election_id"] = None
                tables["pledges"][0]["status"] = None
                app_module._api_cache.clear()
                fake = FakeSupabase(tables)
                with patch.dict(os.environ, {"PUBLIC_ALLOWED_ELECTION_TYPES": "대통령"}):
                    resp = self._get_with_db("/api/recent-evaluations?limit=4", fake)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual([item["progress_id"] for item in resp.get_json()["items"]],
                                 ["pg-02", "pg-04", "pg-09", "pg-06"])

    def test_visible_duplicate_first_page_still_pages_to_other_pledges(self):
        tables = build_fixture_tables()
        for idx in range(60):
            tables["pledge_node_progress"].append({
                "id": f"pg-dup-{idx:02d}", "pledge_node_id": "n-2", "progress_rate": 80,
                "created_at": "2026-12-30T10:00:00Z", "updated_at": "2026-12-30T11:00:00Z",
            })
        fake = FakeSupabase(tables)
        resp = self._get_with_db("/api/recent-evaluations?limit=2", fake)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([item["progress_id"] for item in resp.get_json()["items"]],
                         ["pg-dup-59", "pg-04"])
        offsets = [params.get("offset") for _, table, params in fake.calls if table == "pledge_node_progress"]
        self.assertEqual(offsets, ["0", "60"])

    def test_legacy_embed_failure_keeps_existing_fallback_and_filters(self):
        class NoEmbedFake(FakeSupabase):
            def request(self, method, table, query_params=None, **kwargs):
                if table == "pledge_node_progress" and "feed_node:" in str((query_params or {}).get("select")):
                    raise RuntimeError("PGRST200 relationship not found")
                return super().request(method, table, query_params, **kwargs)
        fake = NoEmbedFake(build_fixture_tables())
        resp = self._get_with_db("/api/recent-evaluations?limit=4", fake)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([item["progress_id"] for item in resp.get_json()["items"]],
                         ["pg-02", "pg-04", "pg-09", "pg-06"])

    def test_pages_until_limit_unique_public_pledges_are_found(self):
        tables = {"pledge_node_progress": [], "pledge_nodes": [], "pledges": []}
        for idx in range(60):
            tables["pledge_node_progress"].append(
                {
                    "id": f"pg-h{idx:02d}",
                    "pledge_node_id": f"n-h{idx:02d}",
                    "progress_rate": 80,
                    "status": "in_progress",
                    "reason": "숨김",
                    "evaluator": None,
                    "evaluation_date": "2026-12-22",
                    "created_at": "2026-12-22T00:00:00Z",
                    "updated_at": f"2026-12-22T12:{idx:02d}:00Z",
                }
            )
            tables["pledge_nodes"].append(
                {"id": f"n-h{idx:02d}", "pledge_id": "p-hidden", "content": "숨김", "name": "item"}
            )
        tables["pledges"].append(
            {"id": "p-hidden", "title": "숨김 공약", "status": "hidden", "candidate_election_id": "ce-1"}
        )
        for idx, pledge_id in enumerate(("p-a", "p-b")):
            tables["pledge_node_progress"].append(
                {
                    "id": f"pg-pub-{idx}",
                    "pledge_node_id": f"n-pub-{idx}",
                    "progress_rate": 60,
                    "status": "in_progress",
                    "reason": "공개",
                    "evaluator": None,
                    "evaluation_date": "2026-12-21",
                    "created_at": "2026-12-21T00:00:00Z",
                    "updated_at": f"2026-12-22T01:0{idx}:00Z",
                }
            )
            tables["pledge_nodes"].append(
                {"id": f"n-pub-{idx}", "pledge_id": pledge_id, "content": "공개 항목", "name": "item"}
            )
            tables["pledges"].append(
                {"id": pledge_id, "title": f"공개 공약 {idx}", "status": "active", "candidate_election_id": "ce-1"}
            )
        fake = FakeSupabase(tables)
        resp = self._get_with_db("/api/recent-evaluations?limit=2", fake)
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertEqual([item.get("pledge_id") for item in payload.get("items") or []], ["p-b", "p-a"])
        offsets = [
            params.get("offset")
            for method, table, params in fake.calls
            if table == "pledge_node_progress"
        ]
        self.assertEqual(offsets, ["0"])


if __name__ == "__main__":
    unittest.main()
