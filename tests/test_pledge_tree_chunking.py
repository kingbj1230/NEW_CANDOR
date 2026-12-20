import os
import re
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
from services.pledge_read_service import attach_pledge_tree_rows


HEADER_LIMIT_UUIDS = 558
_QUOTED_RE = re.compile(r'"([^"]+)"')


def _filter_values(query_params, key):
    raw = str((query_params or {}).get(key) or "")
    if not raw.startswith("in.("):
        return None
    return _QUOTED_RE.findall(raw)


def _assert_filter_fits(values):
    if values is not None and len(values) > HEADER_LIMIT_UUIDS:
        raise RuntimeError(
            "Supabase request failed (500): PGRSTX00 Warp: Request headers too large, possible memory attack detected"
        )


def _make_node_id(index):
    return f"00000000-0000-4000-8000-{index:012d}"


def _build_large_fixture(node_count=650):
    goal_id = _make_node_id(1)
    promise_id = _make_node_id(2)
    nodes = [
        {
            "id": goal_id,
            "pledge_id": "p-big",
            "node_type": "goal",
            "name": "goal",
            "content": "목표",
            "level": 1,
            "sort_order": 1,
            "parent_id": None,
            "created_at": "2026-01-01T00:00:00Z",
        },
        {
            "id": promise_id,
            "pledge_id": "p-big",
            "node_type": "strategy",
            "name": "promise",
            "content": "이행 방법",
            "level": 2,
            "sort_order": 1,
            "parent_id": goal_id,
            "created_at": "2026-01-01T00:00:00Z",
        },
    ]
    leaf_ids = []
    for idx in range(3, node_count + 1):
        node_id = _make_node_id(idx)
        leaf_ids.append(node_id)
        nodes.append(
            {
                "id": node_id,
                "pledge_id": "p-big",
                "node_type": "action",
                "name": "item",
                "content": f"세부 과제 {idx}",
                "level": 3,
                "sort_order": idx - 2,
                "parent_id": promise_id,
                "created_at": "2026-01-01T00:00:00Z",
            }
        )

    progress_rows = []
    progress_source_rows = []
    node_source_rows = []
    source_rows = []
    for idx, leaf_id in enumerate(leaf_ids, start=1):
        progress_id = f"pr-{idx:012d}"
        source_id = f"src-{idx:012d}"
        progress_rows.append(
            {
                "id": progress_id,
                "pledge_node_id": leaf_id,
                "progress_rate": 60,
                "status": "in_progress",
                "reason": "근거",
                "evaluator": "tester@example.com",
                "evaluation_date": "2026-03-01",
                "created_at": "2026-03-01T00:00:00Z",
                "updated_at": "2026-03-01T00:00:00Z",
            }
        )
        progress_source_rows.append(
            {
                "id": f"ps-{idx:012d}",
                "pledge_node_progress_id": progress_id,
                "source_id": source_id,
                "source_role": "주요근거",
                "quoted_text": "인용",
                "page_no": "1",
                "note": "메모",
                "created_at": "2026-03-01T00:00:00Z",
            }
        )
        node_source_rows.append(
            {
                "id": f"ns-{idx:012d}",
                "pledge_node_id": leaf_id,
                "source_id": source_id,
                "source_role": "참고출처",
                "note": "노트",
                "created_at": "2026-03-01T00:00:00Z",
            }
        )
        source_rows.append(
            {
                "id": source_id,
                "title": f"출처 {idx}",
                "url": f"https://example.com/{idx}",
                "source_type": "언론",
                "publisher": "테스트",
                "published_at": "2026-02-01",
                "summary": "요약",
            }
        )

    return {
        "nodes": nodes,
        "leaf_ids": leaf_ids,
        "progress_rows": progress_rows,
        "progress_source_rows": progress_source_rows,
        "node_source_rows": node_source_rows,
        "source_rows": source_rows,
    }


class PledgeReadChunkingTests(unittest.TestCase):
    def test_attach_pledge_tree_rows_chunks_large_in_filters(self):
        fixture = _build_large_fixture(650)
        max_chunk_seen = {"count": 0}
        requested_tables = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            query_params = dict(query_params or {})
            requested_tables.append(table)
            select_clause = str(query_params.get("select") or "")
            if table == "pledge_nodes" and "is_leaf" in select_clause:
                raise RuntimeError("column pledge_nodes.is_leaf does not exist")

            filter_key = None
            for candidate in ("pledge_node_id", "pledge_node_progress_id", "pledge_id", "id"):
                if candidate in query_params:
                    filter_key = candidate
                    break
            values = _filter_values(query_params, filter_key) if filter_key else None
            if values is not None:
                max_chunk_seen["count"] = max(max_chunk_seen["count"], len(values))
                _assert_filter_fits(values)

            if table == "pledge_nodes":
                return list(fixture["nodes"])
            if table == "pledge_node_progress":
                if values is None:
                    return list(fixture["progress_rows"])
                wanted = set(values)
                return [row for row in fixture["progress_rows"] if row["pledge_node_id"] in wanted]
            if table == "pledge_node_sources":
                wanted = set(values or [])
                return [row for row in fixture["node_source_rows"] if row["pledge_node_id"] in wanted]
            if table == "pledge_node_progress_sources":
                wanted = set(values or [])
                return [row for row in fixture["progress_source_rows"] if row["pledge_node_progress_id"] in wanted]
            if table == "sources":
                wanted = set(values or [])
                return [row for row in fixture["source_rows"] if row["id"] in wanted]
            return []

        def fetch_node_source_rows(node_filter):
            return fake_supabase_request(
                "GET",
                "pledge_node_sources",
                query_params={
                    "select": "id,pledge_node_id,source_id,source_role,note,created_at",
                    "pledge_node_id": node_filter,
                    "limit": "100000",
                },
            )

        pledges = [{"id": "p-big"}]
        result = attach_pledge_tree_rows(
            pledges,
            to_in_filter=app_module._to_in_filter,
            supabase_request=fake_supabase_request,
            fetch_node_source_rows=fetch_node_source_rows,
            fetch_pledge_source_rows=lambda _pf: [],
            safe_int=app_module._safe_int,
            is_leaf_node=app_module._is_leaf_node,
            is_missing_schema_runtime_error=app_module._is_missing_schema_runtime_error,
        )

        self.assertLessEqual(max_chunk_seen["count"], 180)
        self.assertGreater(max_chunk_seen["count"], 0)

        pledge = result[0]
        self.assertEqual(len(pledge["goals"]), 1)
        goal = pledge["goals"][0]
        self.assertEqual(len(goal["children"]), 1)
        promise = goal["children"][0]
        self.assertEqual(len(promise["children"]), len(fixture["leaf_ids"]))
        self.assertEqual(len(promise["children"]), 648)

        leaves_by_id = {leaf["id"]: leaf for leaf in promise["children"]}
        for leaf_id in fixture["leaf_ids"]:
            leaf = leaves_by_id[leaf_id]
            self.assertEqual(leaf["progress_rate"], 60)
            self.assertEqual(leaf["progress_status"], "in_progress")
            self.assertEqual(len(leaf["sources"]), 1)
            self.assertIsNotNone(leaf["sources"][0]["source"])
            self.assertEqual(len(leaf["progress_sources"]), 1)
            self.assertEqual(leaf["progress_sources"][0]["source_role"], "주요근거")
            self.assertIsNotNone(leaf["progress_sources"][0]["source"])


class PledgeTreeDeleteChunkingTests(unittest.TestCase):
    def test_delete_pledge_tree_chunks_large_node_filters(self):
        node_count = 650
        nodes = [
            {"id": _make_node_id(1), "parent_id": None},
        ]
        for idx in range(2, node_count + 1):
            nodes.append({"id": _make_node_id(idx), "parent_id": _make_node_id(1)})

        progress_rows = [
            {"id": f"pr-{idx}", "pledge_node_id": node["id"]}
            for idx, node in enumerate(nodes)
        ]
        progress_source_rows = [
            {"id": f"ps-{idx}", "pledge_node_progress_id": row["id"], "source_id": f"src-{idx}"}
            for idx, row in enumerate(progress_rows)
        ]
        node_source_rows = [
            {"id": f"ns-{idx}", "pledge_node_id": node["id"], "source_id": f"src-{idx}"}
            for idx, node in enumerate(nodes)
        ]

        max_chunk_seen = {"count": 0}
        deleted_node_ids = []
        delete_tables = []

        def record_chunk(values):
            if values is None:
                return
            _assert_filter_fits(values)
            max_chunk_seen["count"] = max(max_chunk_seen["count"], len(values))

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            query_params = dict(query_params or {})
            if method == "DELETE":
                delete_tables.append(table)
                for key in ("id", "pledge_node_id", "pledge_node_progress_id"):
                    record_chunk(_filter_values(query_params, key))
                values = _filter_values(query_params, "id")
                if table == "pledge_nodes" and values is not None:
                    deleted_node_ids.extend(values)
                return []

            if table == "pledge_nodes":
                return list(nodes)
            if table == "pledge_node_sources":
                values = _filter_values(query_params, "pledge_node_id")
                if values is None:
                    return []
                record_chunk(values)
                wanted = set(values)
                return [row for row in node_source_rows if row["pledge_node_id"] in wanted]
            if table == "pledge_node_progress":
                values = _filter_values(query_params, "pledge_node_id")
                record_chunk(values)
                wanted = set(values or [])
                return [row for row in progress_rows if row["pledge_node_id"] in wanted]
            if table == "pledge_node_progress_sources":
                values = _filter_values(query_params, "pledge_node_progress_id")
                record_chunk(values)
                wanted = set(values or [])
                return [row for row in progress_source_rows if row["pledge_node_progress_id"] in wanted]
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            app_module._delete_pledge_tree("p-big")

        self.assertLessEqual(max_chunk_seen["count"], 180)
        self.assertGreater(max_chunk_seen["count"], 0)
        self.assertEqual(len(deleted_node_ids), node_count)
        self.assertEqual(set(deleted_node_ids), {node["id"] for node in nodes})
        self.assertIn("pledge_node_progress", delete_tables)
        self.assertIn("pledge_node_sources", delete_tables)
        self.assertIn("pledge_node_progress_sources", delete_tables)


if __name__ == "__main__":
    unittest.main()
