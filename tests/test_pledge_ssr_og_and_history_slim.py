"""PR #52: /promises/<pledge_id> SSR + dynamic OG, and ?history=latest slim API."""
import json
import os
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module


PLEDGE_ID = "11111111-1111-4111-8111-111111111111"
MISSING_PLEDGE_ID = "22222222-2222-4222-8222-222222222222"


def _iter_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _iter_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_keys(item)


def _leaf_map(payload):
    pledge = (payload or {}).get("pledge") or {}
    leaves = {}
    for goal in pledge.get("goals") or []:
        for promise in goal.get("children") or []:
            for leaf in promise.get("children") or []:
                leaves[leaf["id"]] = leaf
    return leaves


class _FakeSupabaseMixin:
    def _make_fake(
        self,
        *,
        pledge_overrides=None,
        progress_rows=None,
        nodes=None,
        pledge_exists=True,
        calls=None,
    ):
        pledge_row = {
            "id": PLEDGE_ID,
            "candidate_election_id": 7,
            "sort_order": 2,
            "title": "일자리를 책임지는 대한민국",
            "raw_text": "목표\n일자리\n이행 방법\n약속 1",
            "category": "경제",
            "timeline_text": "임기 내",
            "finance_text": "재정 조달",
            "parse_type": "type2",
            "structure_version": 2,
            "fulfillment_rate": 0,
            "status": "active",
            "created_at": "2026-01-01T00:00:00Z",
            "created_by": "uid-created",
            "updated_by": "uid-updated",
        }
        pledge_row.update(pledge_overrides or {})
        ce_row = {
            "id": 7,
            "candidate_id": "c-1",
            "election_id": 3,
            "party": "더불어민주당",
            "result": "당선",
            "candidate_number": 1,
            "district": "종로구 을",
        }
        if nodes is None:
            nodes = [
                {"id": "g-1", "pledge_id": PLEDGE_ID, "parent_id": None, "node_type": "goal", "name": "goal", "content": "이행 방법", "level": 1, "sort_order": 0, "created_at": "2026-01-01T00:00:00Z"},
                {"id": "pr-1", "pledge_id": PLEDGE_ID, "parent_id": "g-1", "node_type": "strategy", "name": "promise", "content": "약속 1", "level": 2, "sort_order": 0, "created_at": "2026-01-01T00:00:00Z"},
                {"id": "l-1", "pledge_id": PLEDGE_ID, "parent_id": "pr-1", "node_type": "action", "name": "item", "content": "세부 1", "level": 3, "sort_order": 0, "created_at": "2026-01-01T00:00:00Z"},
                {"id": "l-2", "pledge_id": PLEDGE_ID, "parent_id": "pr-1", "node_type": "action", "name": "item", "content": "세부 2", "level": 3, "sort_order": 1, "created_at": "2026-01-01T00:00:00Z"},
            ]
        if progress_rows is None:
            progress_rows = [
                {
                    "id": "pg-1",
                    "pledge_node_id": "l-1",
                    "progress_rate": 70,
                    "status": "planned",
                    "reason": "이유 1",
                    "evaluator": "gimbeomjun64@gmail.com",
                    "evaluation_date": "2026-12-15",
                    "created_at": "2026-12-15T00:00:00Z",
                    "created_by": "uid-eval",
                    "updated_by": "uid-eval",
                },
                {
                    "id": "pg-2",
                    "pledge_node_id": "l-2",
                    "progress_rate": 100,
                    "status": "planned",
                    "reason": "이유 2",
                    "evaluator": "평가자",
                    "evaluation_date": "2026-12-15",
                    "created_at": "2026-12-15T00:00:00Z",
                },
            ]

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            params = dict(query_params or {})
            if calls is not None:
                calls.append((method, table, params))
            if method != "GET":
                return []
            if table == "pledges":
                if pledge_exists and params.get("id") == f"eq.{PLEDGE_ID}":
                    return [dict(pledge_row)]
                return []
            if table == "candidate_elections":
                if params.get("id") == f"eq.{ce_row['id']}":
                    return [dict(ce_row)]
                return []
            if table == "candidates":
                if params.get("id") == f"eq.{ce_row['candidate_id']}":
                    return [{"id": "c-1", "name": "홍길동"}]
                return []
            if table == "elections":
                if params.get("id") == f"eq.{ce_row['election_id']}":
                    return [{"id": 3, "election_type": "대통령", "title": 19, "election_date": "2017-05-09"}]
                return []
            if table == "pledge_nodes":
                return [dict(node) for node in nodes]
            if table == "pledge_node_progress":
                return [dict(row) for row in progress_rows]
            return []

        return fake_supabase_request


class PledgeSsrOgTests(_FakeSupabaseMixin, unittest.TestCase):
    """/promises/<pledge_id> raw HTML (before JS): title, OG/description, summary."""

    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def _get(self, pledge_id=PLEDGE_ID, **fake_kwargs):
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=self._make_fake(**fake_kwargs)
        ):
            return self.client.get(f"/promises/{pledge_id}")

    def test_ssr_renders_title_og_description_canonical_and_initial_body(self):
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)

        self.assertIn(
            "<title>Candora 일자리를 책임지는 대한민국 — 홍길동 (제19대 대통령 선거)</title>",
            html,
        )
        self.assertIn(
            '<meta property="og:title" content="Candora 일자리를 책임지는 대한민국 — 홍길동 (제19대 대통령 선거)">',
            html,
        )
        self.assertIn(
            '<meta name="twitter:title" content="Candora 일자리를 책임지는 대한민국 — 홍길동 (제19대 대통령 선거)">',
            html,
        )
        expected_stat = "홍길동 · 제19대 대통령 선거 공약 이행 평가 4.25/5점 (2/2개 항목 평가)"
        description_meta = f'<meta name="description" content="{expected_stat}. 목표 일자리 이행 방법 약속 1">'
        self.assertIn(description_meta, html)
        self.assertIn(
            f'<meta property="og:description" content="{expected_stat}. 목표 일자리 이행 방법 약속 1">',
            html,
        )
        self.assertIn(
            f'<meta name="twitter:description" content="{expected_stat}. 목표 일자리 이행 방법 약속 1">',
            html,
        )
        self.assertIn(f'<link rel="canonical" href="http://localhost/promises/{PLEDGE_ID}">', html)
        self.assertIn(f'<meta property="og:url" content="http://localhost/promises/{PLEDGE_ID}">', html)

        # Initial body summary (readable without JS).
        self.assertIn('<p class="pledge-detail-kicker">경제</p>', html)
        self.assertIn("<h1>일자리를 책임지는 대한민국</h1>", html)
        self.assertIn("홍길동 · 제19대 대통령 선거 · 더불어민주당 · 당선 · 종로구 을", html)
        self.assertIn('<p class="pledge-detail-scorebox-value">4.25/5점</p>', html)
        self.assertIn("평가 대상 2개 중 2개 평가", html)
        self.assertIn("목표 일자리 이행 방법 약속 1", html)
        self.assertIn("이행 방법 › 약속 1", html)
        self.assertIn("<span>세부 1</span>", html)
        self.assertIn("3.5/5점", html)
        self.assertIn("<span>세부 2</span>", html)
        self.assertIn("5.0/5점", html)
        self.assertNotIn('name="robots"', html)
        self.assertNotIn("gimbeomjun64@gmail.com", html)

    def test_ssr_unevaluated_pledge_uses_unevaluated_wording(self):
        resp = self._get(progress_rows=[], pledge_overrides={"fulfillment_rate": 0})
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("홍길동 · 제19대 대통령 선거 공약 (미평가, 대상 2개 항목)", html)
        self.assertIn('<p class="pledge-detail-scorebox-value is-unevaluated">미평가</p>', html)
        self.assertIn("0점과 다릅니다", html)
        self.assertIn("<span>세부 1</span>", html)
        self.assertNotIn("0.0/5점", html)

    def test_ssr_hidden_deleted_missing_invalid_return_404_with_noindex(self):
        hidden = self._get(pledge_overrides={"status": "hidden"})
        self.assertEqual(hidden.status_code, 404)
        html = hidden.get_data(as_text=True)
        self.assertIn('<meta name="robots" content="noindex, follow">', html)
        self.assertIn("공약을 찾을 수 없습니다", html)
        self.assertIn("no-store", hidden.headers.get("Cache-Control", ""))
        self.assertNotIn("public", hidden.headers.get("Cache-Control", ""))

        deleted = self._get(pledge_overrides={"status": "deleted"})
        self.assertEqual(deleted.status_code, 404)
        self.assertIn('<meta name="robots" content="noindex, follow">', deleted.get_data(as_text=True))

        missing = self._get(pledge_id=MISSING_PLEDGE_ID)
        self.assertEqual(missing.status_code, 404)
        self.assertIn('<meta name="robots" content="noindex, follow">', missing.get_data(as_text=True))

        calls = []
        invalid = self._get(pledge_id="not-a-uuid", calls=calls)
        self.assertEqual(invalid.status_code, 404)
        self.assertIn('<meta name="robots" content="noindex, follow">', invalid.get_data(as_text=True))
        self.assertEqual(calls, [])

    def test_ssr_escapes_unsafe_title_and_raw_text(self):
        resp = self._get(
            pledge_overrides={
                "title": '<script>alert("x")</script> 악성 제목',
                "raw_text": '<img src=x onerror=alert(1)> 본문',
            }
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertNotIn("<script>alert", html)
        self.assertNotIn("<img src=x onerror", html)
        self.assertIn("&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt; 악성 제목", html)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt; 본문", html)

    def test_ssr_shares_api_server_cache(self):
        calls = []
        fake = self._make_fake(calls=calls)
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake
        ):
            api_resp = self.client.get(f"/api/promises/{PLEDGE_ID}")
            self.assertEqual(api_resp.status_code, 200)
            calls_after_api = len(calls)
            page_resp = self.client.get(f"/promises/{PLEDGE_ID}")
        self.assertEqual(page_resp.status_code, 200)
        self.assertEqual(len(calls), calls_after_api)
        self.assertIn("일자리를 책임지는 대한민국", page_resp.get_data(as_text=True))

    def test_ssr_db_failure_falls_back_to_client_shell(self):
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=RuntimeError("boom")
        ):
            resp = self.client.get(f"/promises/{PLEDGE_ID}")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("pledge-detail.js", html)
        self.assertIn("공약 상세를 불러오는 중입니다", html)


class PledgeHistorySlimTests(_FakeSupabaseMixin, unittest.TestCase):
    """GET /api/promises/<pledge_id>?history=latest keeps only the newest entry."""

    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    @staticmethod
    def _multi_history_progress_rows(reason_length=20):
        reason = "평가 이유 " + ("가" * reason_length)
        rows = []
        for leaf_id in ("l-1", "l-2"):
            for idx, (rate, date) in enumerate(
                ((70, "2026-12-15"), (50, "2026-12-10"), (30, "2026-12-01")),
                start=1,
            ):
                rows.append(
                    {
                        "id": f"pg-{leaf_id}-{idx}",
                        "pledge_node_id": leaf_id,
                        "progress_rate": rate,
                        "status": "planned",
                        "reason": f"{reason} ({leaf_id} #{idx})",
                        "evaluator": "gimbeomjun64@gmail.com",
                        "evaluation_date": date,
                        "created_at": f"{date}T00:00:00Z",
                        "created_by": "uid-eval",
                        "updated_by": "uid-eval",
                    }
                )
        return rows

    def _get(self, query="", **fake_kwargs):
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=self._make_fake(**fake_kwargs)
        ):
            return self.client.get(f"/api/promises/{PLEDGE_ID}{query}")

    def test_default_response_unchanged_full_history(self):
        resp = self._get(progress_rows=self._multi_history_progress_rows())
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        leaves = _leaf_map(payload)
        for leaf_id in ("l-1", "l-2"):
            history = leaves[leaf_id]["progress_history"]
            self.assertEqual(len(history), 3, leaf_id)
            self.assertEqual(
                [entry["evaluation_date"] for entry in history],
                ["2026-12-15", "2026-12-10", "2026-12-01"],
            )
        keys = set(_iter_keys(payload))
        self.assertNotIn("progress_history_count", keys)

    def test_history_latest_keeps_newest_entry_and_count(self):
        resp = self._get("?history=latest", progress_rows=self._multi_history_progress_rows())
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        leaves = _leaf_map(payload)
        for leaf_id in ("l-1", "l-2"):
            leaf = leaves[leaf_id]
            self.assertEqual(len(leaf["progress_history"]), 1, leaf_id)
            self.assertEqual(leaf["progress_history"][0]["evaluation_date"], "2026-12-15")
            self.assertEqual(leaf["progress_history"][0]["progress_rate"], 70)
            self.assertEqual(leaf["progress_history_count"], 3, leaf_id)
            # Latest summary fields stay intact.
            self.assertEqual(leaf["progress_rate"], 70)
            self.assertEqual(leaf["progress_status"], "in_progress")
            self.assertEqual(leaf["progress_evaluator"], "평가자")
            self.assertEqual(leaf["progress_history"][0]["evaluator"], "평가자")
        text = resp.get_data(as_text=True)
        self.assertNotIn("gimbeomjun64@gmail.com", text)
        self.assertNotIn('"planned"', text)
        pledge = payload.get("pledge") or {}
        self.assertEqual(pledge.get("progress_rate"), 3.5)
        self.assertEqual(pledge.get("evaluated_count"), 2)
        self.assertEqual(pledge.get("target_count"), 2)

    def test_history_latest_drops_duplicate_alias_keys_but_keeps_children(self):
        default = self._get(progress_rows=self._multi_history_progress_rows()).get_json() or {}
        app_module._api_cache.clear()
        slim = self._get("?history=latest", progress_rows=self._multi_history_progress_rows()).get_json() or {}

        default_goal = default["pledge"]["goals"][0]
        default_strategy = default_goal["children"][0]
        self.assertIn("promises", default_goal)
        self.assertIn("items", default_strategy)

        slim_goal = slim["pledge"]["goals"][0]
        slim_strategy = slim_goal["children"][0]
        self.assertNotIn("promises", slim_goal)
        self.assertNotIn("items", slim_strategy)
        # children still carries the full tree in the same order.
        self.assertEqual(
            [child["id"] for child in slim_goal["children"]],
            [child["id"] for child in default_goal["children"]],
        )
        self.assertEqual(
            [child["id"] for child in slim_strategy["children"]],
            [child["id"] for child in default_strategy["children"]],
        )

    def test_history_compact_alias_and_unknown_value(self):
        rows = self._multi_history_progress_rows()
        compact = self._get("?history=compact", progress_rows=rows)
        self.assertEqual(compact.status_code, 200)
        self.assertEqual(len(_leaf_map(compact.get_json())["l-1"]["progress_history"]), 1)

        app_module._api_cache.clear()
        unknown = self._get("?history=full", progress_rows=rows)
        payload = unknown.get_json() or {}
        self.assertEqual(len(_leaf_map(payload)["l-1"]["progress_history"]), 3)
        self.assertNotIn("progress_history_count", set(_iter_keys(payload)))

    def test_history_latest_shrinks_payload_and_cache_is_not_poisoned(self):
        rows = self._multi_history_progress_rows(reason_length=400)
        latest = self._get("?history=latest", progress_rows=rows)
        default = self._get("", progress_rows=rows)
        self.assertEqual(latest.status_code, 200)
        self.assertEqual(default.status_code, 200)

        # Requesting latest first must not poison the default response cache.
        self.assertEqual(len(_leaf_map(default.get_json())["l-1"]["progress_history"]), 3)

        full_bytes = len(json.dumps(default.get_json(), ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        slim_bytes = len(json.dumps(latest.get_json(), ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        self.assertLess(slim_bytes, full_bytes)
        self.assertLess(slim_bytes, full_bytes * 0.5)

    def test_history_latest_keeps_cdn_cache_headers(self):
        default = self._get(progress_rows=self._multi_history_progress_rows())
        app_module._api_cache.clear()
        slim = self._get("?history=latest", progress_rows=self._multi_history_progress_rows())
        self.assertEqual(slim.status_code, 200)
        for resp in (default, slim):
            cache_control = resp.headers.get("Cache-Control", "")
            self.assertIn("public", cache_control)
            self.assertIn("s-maxage=1800", cache_control)
            self.assertIn("stale-while-revalidate=86400", cache_control)
            self.assertNotIn("Cookie", resp.headers.get("Vary", ""))
        self.assertEqual(slim.headers.get("Cache-Control"), default.headers.get("Cache-Control"))

    def test_history_latest_404_for_hidden_missing_invalid(self):
        hidden = self._get("?history=latest", pledge_overrides={"status": "hidden"})
        self.assertEqual(hidden.status_code, 404)
        self.assertEqual(hidden.get_json(), {"error": "not found"})
        self.assertIn("no-store", hidden.headers.get("Cache-Control", ""))

        calls = []
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=self._make_fake(calls=calls)
        ):
            invalid = self.client.get("/api/promises/not-a-uuid?history=latest")
        self.assertEqual(invalid.status_code, 404)
        self.assertEqual(calls, [])

        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=self._make_fake()
        ):
            missing = self.client.get(f"/api/promises/{MISSING_PLEDGE_ID}?history=latest")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.get_json(), {"error": "not found"})

    def test_authenticated_history_latest_stays_no_store(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = "user-1"
            sess["email"] = "user@example.com"
        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=self._make_fake(progress_rows=self._multi_history_progress_rows())
        ):
            resp = self.client.get(f"/api/promises/{PLEDGE_ID}?history=latest")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("no-store", resp.headers.get("Cache-Control", ""))
        self.assertNotIn("public", resp.headers.get("Cache-Control", ""))


if __name__ == "__main__":
    unittest.main()
