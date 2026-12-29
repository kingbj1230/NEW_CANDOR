#!/usr/bin/env python3
"""Reconcile public.pledge_progress_stats against the live pledge data.

Reads every pledge, pledge node and progress row through the Supabase REST API
(service role, same as the app), recomputes the expected
(target_count, evaluated_count, score_sum) for every pledge with the exact app
rules in ``services/progress_stats_service.py``, and compares them with the
stored precomputed rows.

Why: write hooks in the app keep the table fresh for API-driven changes, but
bulk SQL seeds / direct console edits bypass the app. Run this after such
work (or periodically) to detect and repair missing or stale rows.

Usage:
    SUPABASE_URL=https://<ref>.supabase.co \
    SUPABASE_SERVICE_ROLE_KEY=<service role key> \
        python3 scripts/reconcile_progress_stats.py            # read-only check
        python3 scripts/reconcile_progress_stats.py --apply    # upsert diffs
        python3 scripts/reconcile_progress_stats.py --json     # JSON report

Exit code: 0 = every pledge matches, 1 = missing/mismatched rows (or error).
A read-only run is always safe.  ``--apply`` only upserts rows for existing
pledges (pledge_progress_stats has FK ON DELETE CASCADE to pledges).
"""

import argparse
import json
import os
import sys

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

try:  # optional local .env support
    from dotenv import load_dotenv

    load_dotenv(os.path.join(_REPO_ROOT, ".env"))
except Exception:
    pass

from services import progress_stats_service as stats_service
from services import supabase_service


PAGE_SIZE = 1000
MAX_PAGES = 1000

PLEDGE_SELECT = "id"
NODE_SELECT = "id,pledge_id,parent_id,content,sort_order,created_at"
PROGRESS_SELECT = "id,pledge_node_id,progress_rate,evaluation_date,created_at"
STATS_SELECT = "pledge_id,target_count,evaluated_count,score_sum"


def fetch_all_rows(supabase_request, table, select, *, order, page_size=PAGE_SIZE, max_pages=MAX_PAGES):
    rows = []
    offset = 0
    for _ in range(max_pages):
        page = supabase_request(
            "GET",
            table,
            query_params={
                "select": select,
                "order": order,
                "limit": str(page_size),
                "offset": str(offset),
            },
        ) or []
        if isinstance(page, dict):
            page = [page]
        if not page:
            break
        rows.extend(page)
        if len(page) < page_size:
            break
        offset += len(page)
    return rows


def compute_expected_stats(pledge_rows, node_rows, progress_rows):
    nodes_by_pledge = {}
    for row in node_rows:
        key = str(row.get("pledge_id") or "")
        if key:
            nodes_by_pledge.setdefault(key, []).append(row)
    latest_by_node = stats_service.latest_progress_row_map(progress_rows)
    expected = {}
    for pledge in pledge_rows:
        pledge_id = str(pledge.get("id") or "").strip()
        if not pledge_id:
            continue
        expected[pledge_id] = stats_service.compute_pledge_stats(
            nodes_by_pledge.get(pledge_id) or [],
            latest_by_node,
        )
    return expected


def _normalize_stat(row):
    try:
        target_count = int(row.get("target_count") or 0)
    except (TypeError, ValueError):
        target_count = 0
    try:
        evaluated_count = int(row.get("evaluated_count") or 0)
    except (TypeError, ValueError):
        evaluated_count = 0
    try:
        score_sum = round(float(row.get("score_sum") or 0), 2)
    except (TypeError, ValueError):
        score_sum = 0.0
    return {
        "target_count": target_count,
        "evaluated_count": evaluated_count,
        "score_sum": score_sum,
    }


def _load_stored_stats(supabase_request):
    stored_rows = fetch_all_rows(
        supabase_request,
        stats_service.PLEDGE_STATS_TABLE,
        STATS_SELECT,
        order="pledge_id.asc",
    )
    stored = {}
    for row in stored_rows:
        pledge_id = str(row.get("pledge_id") or "").strip()
        if pledge_id:
            stored[pledge_id] = _normalize_stat(row)
    return stored


def _diff(expected, stored):
    missing = []
    mismatched = []
    for pledge_id in sorted(expected):
        want = expected[pledge_id]
        if pledge_id not in stored:
            missing.append({"pledge_id": pledge_id, **want})
            continue
        got = stored[pledge_id]
        if got != want:
            mismatched.append({"pledge_id": pledge_id, "expected": want, "stored": got})
    extra = sorted(set(stored) - set(expected))
    return missing, mismatched, extra


def _totals(rows_by_id):
    target = 0
    evaluated = 0
    score_sum = 0.0
    for stat in rows_by_id.values():
        target += int(stat.get("target_count") or 0)
        evaluated += int(stat.get("evaluated_count") or 0)
        score_sum += float(stat.get("score_sum") or 0)
    return {
        "target_count": target,
        "evaluated_count": evaluated,
        "score_sum": round(score_sum, 2),
    }


def reconcile(supabase_request, *, apply=False):
    """Compare precomputed stats with a fresh recomputation. Returns a report."""
    pledge_rows = fetch_all_rows(supabase_request, "pledges", PLEDGE_SELECT, order="id.asc")
    node_rows = fetch_all_rows(supabase_request, "pledge_nodes", NODE_SELECT, order="id.asc")
    progress_rows = fetch_all_rows(
        supabase_request, "pledge_node_progress", PROGRESS_SELECT, order="id.asc"
    )
    expected = compute_expected_stats(pledge_rows, node_rows, progress_rows)
    stored = _load_stored_stats(supabase_request)

    missing, mismatched, extra = _diff(expected, stored)
    report = {
        "pledges_total": len(expected),
        "stored_rows_before": len(stored),
        "missing_count_before": len(missing),
        "mismatched_count_before": len(mismatched),
        "extra_count_before": len(extra),
        "expected_totals": _totals(expected),
        "stored_totals_before": _totals(stored),
        "missing": missing,
        "mismatched": mismatched,
        "extra_pledge_ids": extra,
        "applied": 0,
    }

    if apply and (missing or mismatched):
        to_apply = {}
        for item in missing:
            to_apply[item["pledge_id"]] = expected[item["pledge_id"]]
        for item in mismatched:
            to_apply[item["pledge_id"]] = expected[item["pledge_id"]]
        report["applied"] = stats_service.upsert_pledge_stats(
            to_apply, supabase_request=supabase_request
        )
        stored = _load_stored_stats(supabase_request)
        missing, mismatched, extra = _diff(expected, stored)

    report.update(
        {
            "missing_count": len(missing),
            "mismatched_count": len(mismatched),
            "extra_count": len(extra),
            "stored_rows_after": len(stored),
            "stored_totals_after": _totals(stored),
            "remaining_missing": missing,
            "remaining_mismatched": mismatched,
            "ok": not missing and not mismatched and not extra,
        }
    )
    return report


def build_supabase_request():
    supabase_url = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    service_role_key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY") or ""
    ).strip()
    if not supabase_url or not service_role_key:
        raise SystemExit(
            "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY (or SUPABASE_SERVICE_KEY) must be set."
        )
    rest_base = f"{supabase_url}/rest/v1"

    def _request(method, table, query_params=None, payload=None, extra_headers=None):
        return supabase_service.supabase_request(
            method,
            table,
            rest_base=rest_base,
            service_role_key=service_role_key,
            query_params=query_params,
            payload=payload,
            extra_headers=extra_headers,
        )

    return _request


def _print_report(report):
    print(f"pledges_total={report['pledges_total']} stored_rows={report['stored_rows_before']}")
    print(
        "before: "
        f"missing={report['missing_count_before']} "
        f"mismatched={report['mismatched_count_before']} "
        f"extra={report['extra_count_before']}"
    )
    exp_t = report["expected_totals"]
    got_t = report["stored_totals_before"]
    print(
        "totals expected: "
        f"target={exp_t['target_count']} evaluated={exp_t['evaluated_count']} score_sum={exp_t['score_sum']}"
    )
    print(
        "totals stored:   "
        f"target={got_t['target_count']} evaluated={got_t['evaluated_count']} score_sum={got_t['score_sum']}"
    )
    for item in report["missing"][:50]:
        print(
            "  MISSING "
            f"{item['pledge_id']} expected=({item['target_count']},{item['evaluated_count']},{item['score_sum']})"
        )
    if len(report["missing"]) > 50:
        print(f"  ... and {len(report['missing']) - 50} more missing")
    for item in report["mismatched"][:50]:
        exp = item["expected"]
        got = item["stored"]
        print(
            f"  MISMATCH {item['pledge_id']} "
            f"expected=({exp['target_count']},{exp['evaluated_count']},{exp['score_sum']}) "
            f"stored=({got['target_count']},{got['evaluated_count']},{got['score_sum']})"
        )
    if len(report["mismatched"]) > 50:
        print(f"  ... and {len(report['mismatched']) - 50} more mismatched")
    if report["extra_pledge_ids"]:
        print(f"  EXTRA (no matching pledge): {report['extra_pledge_ids'][:50]}")
    if report["applied"]:
        print(
            f"applied={report['applied']} -> "
            f"missing={report['missing_count']} mismatched={report['mismatched_count']} extra={report['extra_count']}"
        )
    print("OK: all rows match" if report["ok"] else "MISMATCH: reconciliation found differences")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="upsert missing/mismatched rows")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)

    supabase_request = build_supabase_request()
    report = reconcile(supabase_request, apply=args.apply)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_report(report)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
