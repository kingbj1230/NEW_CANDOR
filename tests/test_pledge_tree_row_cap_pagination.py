import os
import re
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
from services.pledge_read_service import attach_pledge_tree_rows


_QUOTED_RE = re.compile(r'"([^"]+)"')
SERVER_MAX_ROWS = 1000


def _filter_values(query_params, key):
    raw = str((query_params or {}).get(key) or "")
    if not raw.startswith("in.("):
        return None
    return _QUOTED_RE.findall(raw)


def _make_node_id(index):
    return f"10000000-0000-4000-8000-{index:012d}"


def _build_fixture():
    # 1202 nodes across two pledges: exceeds PostgREST's 1000-row response cap.
    nodes = []
    index = 1
    layout = {"p-1": 599, "p-2": 601}
    for pledge_id, leaf_count in layout.items():
        goal_id = _make_node_id(index)
        nodes.append(
            {
                "id": goal_id,
                "pledge_id": pledge_id,
                "node_type": "goal",
                "name": "목표",
                "content": "목표",
                "level": 1,
                "sort_order": 0,
                "parent_id": None,
            }
        )
        index += 1
        for order in range(leaf_count):
            nodes.append(
                {
                    "id": _make_node_id(index),
                    "pledge_id": pledge_id,
                    "node_type": "action",
                    "name": "item",
                    "content": f"세부 과제 {index}",
                    "level": 2,
                    "sort_order": order,
                    "parent_id": goal_id,
                }
            )
            index += 1
    return nodes, layout


class PledgeTreeRowCapPaginationTests(unittest.TestCase):
    def test_attach_pledge_tree_rows_pages_past_server_row_cap(self):
        nodes, layout = _build_fixture()
        self.assertGreater(len(nodes), SERVER_MAX_ROWS)
        page_requests = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            query_params = dict(query_params or {})
            if table == "pledge_nodes":
                select_clause = str(query_params.get("select") or "")
                if "is_leaf" in select_clause:
                    raise RuntimeError("column pledge_nodes.is_leaf does not exist")
                wanted = _filter_values(query_params, "pledge_id")
                matched = nodes if wanted is None else [row for row in nodes if row["pledge_id"] in set(wanted)]
                offset = int(query_params.get("offset") or 0)
                limit = int(query_params.get("limit") or SERVER_MAX_ROWS)
                limit = min(limit, SERVER_MAX_ROWS)
                page_requests.append((offset, limit))
                return [dict(row) for row in matched[offset:offset + limit]]
            return []

        def fetch_node_source_rows(node_filter):
            return fake_supabase_request(
                "GET",
                "pledge_node_sources",
                query_params={"pledge_node_id": node_filter, "limit": "1000"},
            )

        pledges = [{"id": "p-1"}, {"id": "p-2"}]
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

        self.assertGreaterEqual(len(page_requests), 2)
        self.assertEqual(page_requests[0], (0, SERVER_MAX_ROWS))
        self.assertEqual(page_requests[1][0], SERVER_MAX_ROWS)

        by_id = {pledge["id"]: pledge for pledge in result}
        for pledge_id, leaf_count in layout.items():
            goals = by_id[pledge_id]["goals"]
            self.assertEqual(len(goals), 1)
            self.assertEqual(len(goals[0]["children"]), leaf_count)

        total_nodes = sum(len(pledge["goals"][0]["children"]) for pledge in result)
        self.assertEqual(total_nodes, sum(layout.values()))

    def test_delete_pledge_tree_pages_past_server_row_cap(self):
        node_count = 1202
        nodes = [
            {
                "id": _make_node_id(1),
                "pledge_id": "p-big",
                "parent_id": None,
            }
        ]
        for index in range(2, node_count + 1):
            nodes.append(
                {
                    "id": _make_node_id(index),
                    "pledge_id": "p-big",
                    "parent_id": _make_node_id(1),
                }
            )

        page_requests = []
        deleted_node_ids = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            query_params = dict(query_params or {})
            if method == "DELETE":
                if table == "pledge_nodes":
                    values = _filter_values(query_params, "id")
                    if values is not None:
                        deleted_node_ids.extend(values)
                return []
            if method != "GET":
                return []
            if table == "pledge_nodes" and str(query_params.get("pledge_id") or "").startswith("eq."):
                offset = int(query_params.get("offset") or 0)
                limit = min(int(query_params.get("limit") or SERVER_MAX_ROWS), SERVER_MAX_ROWS)
                page_requests.append((offset, limit))
                return [dict(row) for row in nodes[offset:offset + limit]]
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            app_module._delete_pledge_tree("p-big")

        self.assertGreaterEqual(len(page_requests), 2)
        self.assertEqual(page_requests[0], (0, SERVER_MAX_ROWS))
        self.assertEqual(page_requests[1][0], SERVER_MAX_ROWS)
        self.assertEqual(set(deleted_node_ids), {row["id"] for row in nodes})
        self.assertEqual(len(deleted_node_ids), node_count)


if __name__ == "__main__":
    unittest.main()
