"""Precomputed per-pledge progress statistics (public.pledge_progress_stats).

The progress pages (``/api/progress-overview`` and ``/api/promises``) normally
read every pledge tree and progress row and recompute the score in Python on
each cache miss.  ``public.pledge_progress_stats`` stores the three numbers
that calculation produces per pledge (target_count, evaluated_count,
score_sum) so a request only needs a small table lookup.

Rollout switch
--------------
Reads are gated by the environment variable ``PROGRESS_STATS_PRECOMPUTE``
(default OFF).  While it is off the read endpoints behave exactly as before.
Writes (best-effort upserts after a progress save/delete, pledge creation or
pledge tree rebuild) always run so the table stays fresh before the read
switch is turned on.

Safety
------
Every helper here uses the *same* rules as the live calculation:
  * ``services.pledge_read_service.build_progress_node_context`` decides the
    progress target leaves (이행방법/이행방안/실천방안/추진전략 goal roots).
  * ``latest_progress_row_map`` picks the latest evaluation row per node with
    the same (evaluation_date, created_at, id) string ordering as
    ``app._latest_progress_row_map``.
  * ``progress_rate_to_score`` converts 0~100 / 0~5 ``progress_rate`` values
    to a 0~5 score exactly like routes/progress.py and routes/pledge.py.

Averages are never stored: callers compute ``round(score_sum / evaluated_count,
2)`` themselves, keeping Python's rounding identical to the live path.
"""

import os

from services.pledge_read_service import (
    build_progress_node_context,
    is_execution_method_goal_text,
    sorted_node_rows,
)
from utils.app_common_utils import now_iso_utc
from utils.app_value_utils import _is_leaf_node, _safe_int, _to_in_filter


ALGORITHM_VERSION = 1
PRECOMPUTE_ENV = "PROGRESS_STATS_PRECOMPUTE"
PLEDGE_STATS_TABLE = "pledge_progress_stats"
CE_STATS_VIEW = "candidate_election_progress_stats"
# Matches PROGRESS_OVERVIEW_IN_CHUNK_SIZE / _PLEDGE_PATCH_SYNC_CHUNK_SIZE so
# every ``in.(...)`` URL stays well below PostgREST's header limit.
STATS_IN_CHUNK_SIZE = 180

_TRUE_VALUES = {"1", "true", "yes", "on"}


def precompute_enabled():
    """True only when PROGRESS_STATS_PRECOMPUTE is explicitly turned on."""
    raw = os.getenv(PRECOMPUTE_ENV)
    if raw is None:
        return False
    return str(raw).strip().lower() in _TRUE_VALUES


def progress_rate_to_score(rate_value):
    """0~100(%) / 0~5(점) progress_rate -> 0~5 score (2 decimals) or None."""
    try:
        rate = float(rate_value)
    except (TypeError, ValueError):
        return None
    if rate < 0:
        return None
    score = (rate / 20.0) if rate > 5 else rate
    if score < 0 or score > 5:
        return None
    return round(score, 2)


def latest_progress_row_map(progress_rows):
    """Latest evaluation row per node: (evaluation_date, created_at, id) desc."""
    latest = {}
    for row in sorted(
        progress_rows or [],
        key=lambda x: (
            str(x.get("evaluation_date") or ""),
            str(x.get("created_at") or ""),
            str(x.get("id") or ""),
        ),
        reverse=True,
    ):
        key = str(row.get("pledge_node_id"))
        if key and key not in latest:
            latest[key] = row
    return latest


def _build_context(node_rows):
    return build_progress_node_context(
        node_rows or [],
        sorted_node_rows_fn=lambda rows: sorted_node_rows(rows, safe_int=_safe_int),
        is_leaf_node=_is_leaf_node,
        is_execution_method_goal_text_fn=is_execution_method_goal_text,
    )


def compute_pledge_stats(node_rows, latest_progress_by_node):
    """Compute {target_count, evaluated_count, score_sum} for one pledge."""
    context = _build_context(node_rows)
    target_count = 0
    evaluated_count = 0
    score_sum = 0.0
    for target in context.get("progress_targets") or []:
        node_id = target.get("id")
        if node_id is None:
            continue
        target_count += 1
        latest = (latest_progress_by_node or {}).get(str(node_id))
        if not latest:
            continue
        score = progress_rate_to_score(latest.get("progress_rate"))
        if score is None:
            continue
        evaluated_count += 1
        score_sum += score
    return {
        "target_count": target_count,
        "evaluated_count": evaluated_count,
        "score_sum": round(score_sum, 2),
    }


def _unique_ids(values):
    ordered = []
    seen = set()
    for value in values or []:
        if value is None:
            continue
        text = str(value).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        ordered.append(text)
    return ordered


def _chunks(values, size):
    step = max(1, int(size or 1))
    for idx in range(0, len(values), step):
        yield values[idx: idx + step]


def _as_rows(value):
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def upsert_pledge_stats(stats_by_pledge_id, *, supabase_request):
    """UPSERT one row per pledge (POST + Prefer: resolution=merge-duplicates)."""
    now = now_iso_utc()
    rows = []
    for pledge_id, stat in (stats_by_pledge_id or {}).items():
        pledge_key = str(pledge_id or "").strip()
        if not pledge_key:
            continue
        stat = stat or {}
        rows.append(
            {
                "pledge_id": pledge_key,
                "target_count": int(stat.get("target_count") or 0),
                "evaluated_count": int(stat.get("evaluated_count") or 0),
                "score_sum": round(float(stat.get("score_sum") or 0), 2),
                "algorithm_version": ALGORITHM_VERSION,
                "computed_at": now,
            }
        )
    if not rows:
        return 0
    supabase_request(
        "POST",
        PLEDGE_STATS_TABLE,
        payload=rows,
        extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
    )
    return len(rows)


def refresh_pledge_stats(
    pledge_id,
    *,
    node_rows,
    progress_rows=None,
    latest_progress_by_node=None,
    supabase_request,
    logger=None,
):
    """Best-effort upsert for one pledge. Never raises; logs a warning on failure."""
    pledge_key = str(pledge_id or "").strip()
    if not pledge_key:
        return False
    try:
        if latest_progress_by_node is None:
            latest_progress_by_node = latest_progress_row_map(progress_rows or [])
        stat = compute_pledge_stats(node_rows or [], latest_progress_by_node)
        upsert_pledge_stats({pledge_key: stat}, supabase_request=supabase_request)
        return True
    except Exception as exc:
        if logger is not None:
            logger.warning("pledge progress stats refresh failed (pledge_id=%s): %s", pledge_key, exc)
        return False


def fetch_pledge_stats(pledge_ids, *, supabase_request):
    """Fetch precomputed stats for pledge ids. Returns {pledge_id: stat}."""
    ids = _unique_ids(pledge_ids)
    stats = {}
    if not ids:
        return stats
    select = "pledge_id,target_count,evaluated_count,score_sum"
    for chunk in _chunks(ids, STATS_IN_CHUNK_SIZE):
        in_filter = _to_in_filter(chunk)
        if not in_filter:
            continue
        rows = _as_rows(
            supabase_request(
                "GET",
                PLEDGE_STATS_TABLE,
                query_params={
                    "select": select,
                    "pledge_id": in_filter,
                    "limit": "1000",
                },
            )
        )
        for row in rows:
            pledge_key = str(row.get("pledge_id") or "").strip()
            if not pledge_key:
                continue
            stats[pledge_key] = {
                "target_count": int(row.get("target_count") or 0),
                "evaluated_count": int(row.get("evaluated_count") or 0),
                "score_sum": float(row.get("score_sum") or 0),
            }
    return stats


def fetch_candidate_election_stats(candidate_election_ids, *, is_admin, supabase_request):
    """Fetch the candidate_election rollup view rows. Returns {ce_id: stat}.

    Public callers read the public columns (hidden/deleted excluded); admin
    callers read the admin_* columns (only deleted excluded).
    """
    ids = _unique_ids(candidate_election_ids)
    stats = {}
    if not ids:
        return stats
    prefix = "admin_" if is_admin else ""
    select = ",".join(
        [
            "candidate_election_id",
            f"{prefix}pledge_count",
            f"{prefix}stats_pledge_count",
            f"{prefix}target_count",
            f"{prefix}evaluated_count",
            f"{prefix}score_sum",
        ]
    )
    for chunk in _chunks(ids, STATS_IN_CHUNK_SIZE):
        in_filter = _to_in_filter(chunk)
        if not in_filter:
            continue
        rows = _as_rows(
            supabase_request(
                "GET",
                CE_STATS_VIEW,
                query_params={
                    "select": select,
                    "candidate_election_id": in_filter,
                    "limit": "1000",
                },
            )
        )
        for row in rows:
            ce_key = str(row.get("candidate_election_id") or "").strip()
            if not ce_key:
                continue
            stats[ce_key] = {
                "pledge_count": int(row.get(f"{prefix}pledge_count") or 0),
                "stats_pledge_count": int(row.get(f"{prefix}stats_pledge_count") or 0),
                "target_count": int(row.get(f"{prefix}target_count") or 0),
                "evaluated_count": int(row.get(f"{prefix}evaluated_count") or 0),
                "score_sum": float(row.get(f"{prefix}score_sum") or 0),
            }
    return stats


def overview_stats_cover_all(candidate_election_ids, fetched_stats):
    """True when every pledge of every requested candidate_election has a stats row.

    A candidate_election missing from the view has no pledges (0 = 0), which is
    complete.  Any row whose stats_pledge_count < pledge_count is incomplete and
    makes the caller fall back to the live calculation.
    """
    for ce_id in _unique_ids(candidate_election_ids):
        row = (fetched_stats or {}).get(str(ce_id))
        if not row:
            continue
        if int(row.get("pledge_count") or 0) != int(row.get("stats_pledge_count") or 0):
            return False
    return True
