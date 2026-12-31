"""Read-only feed of the most recently evaluated or updated pledges.

Backs the additive public endpoint GET /api/recent-evaluations (issue #8
agreement with the web/UI assistant). It reads pledge_node_progress newest
first (updated_at, then created_at), keeps the latest evaluation per pledge,
skips hidden/deleted pledges, masks evaluator emails and returns only public
source links (title/url, at most 3 per item).
"""

from services.pledge_read_service import (
    PLEDGE_NODE_IN_CHUNK_SIZE,
    correct_stale_planned_status,
    derive_progress_status_from_rate,
    fetch_paginated_rows,
)
from services.public_privacy_service import (
    mask_evaluator_value,
    sanitize_public_payload,
)
from services.public_visibility_service import is_election_type_allowed
from utils.app_value_utils import (
    _format_presidential_election_title,
    _sanitize_target_url,
    _to_in_filter,
)


DEFAULT_LIMIT = 15
MIN_LIMIT = 1
MAX_LIMIT = 50
SOURCE_NOTE = "평가·수정된 최신 공약 항목 기준"
MAX_SOURCES_PER_ITEM = 3
NODE_TEXT_MAX_CHARS = 120
REASON_MAX_CHARS = 200
SOURCE_TITLE_MAX_CHARS = 200
PROGRESS_PAGE_SIZE_MAX = 500
PROGRESS_SCAN_ROWS_MAX = 2000
LEGACY_UNSCOPED_MAX_PAGES = 200
IN_CHUNK_SIZE = PLEDGE_NODE_IN_CHUNK_SIZE

_HIDDEN_PLEDGE_STATUSES = {"hidden", "deleted"}

_PROGRESS_SELECT_BASE = (
    "id,pledge_node_id,progress_rate,status,reason,evaluator,evaluation_date,created_at"
)
_PROGRESS_PAGE_ATTEMPTS = (
    (_PROGRESS_SELECT_BASE + ",updated_at", "updated_at.desc.nullslast,created_at.desc,id.desc"),
    (_PROGRESS_SELECT_BASE, "created_at.desc,id.desc"),
    (
        "id,pledge_node_id,progress_rate,status,reason,evaluator,evaluation_date",
        "created_at.desc,id.desc",
    ),
    ("id,pledge_node_id,progress_rate,status,reason,evaluator,evaluation_date", None),
    ("id,pledge_node_id,progress_rate,status,reason", None),
    ("id,pledge_node_id,progress_rate", None),
    ("*", None),
)

_NODE_ATTEMPTS = (
    ("id,pledge_id,content,name", "id.asc"),
    ("id,pledge_id,content", "id.asc"),
    ("id,pledge_id,name", "id.asc"),
    ("id,pledge_id", "id.asc"),
)

_PLEDGE_ATTEMPTS = (
    ("id,title,status,candidate_election_id", "id.asc"),
    ("id,title,status", "id.asc"),
    ("id,title", "id.asc"),
    ("id", "id.asc"),
)

_CANDIDATE_ELECTION_ATTEMPTS = (
    ("id,candidate_id,election_id,district", "id.asc"),
    ("id,candidate_id,election_id", "id.asc"),
    ("id,candidate_id,election_id", None),
    ("id", None),
)

_CANDIDATE_ATTEMPTS = (
    ("id,name", "id.asc"),
    ("id,name", None),
    ("id", None),
)

_ELECTION_ATTEMPTS = (
    ("id,election_type,title,election_date", "id.asc"),
    ("id,election_type,title", "id.asc"),
    ("id,title", "id.asc"),
    ("id", "id.asc"),
    ("id", None),
)

_PROGRESS_SOURCE_LINK_ATTEMPTS = (
    (
        "id,pledge_node_progress_id,source_id,source_role,quoted_text,page_no,note,created_at",
        "id.asc",
    ),
    (
        "id,pledge_node_progress_id,source_id,source_role,quoted_text,page_no,note",
        "id.asc",
    ),
    ("id,pledge_node_progress_id,source_id,source_role,quoted_text", "id.asc"),
    ("id,pledge_node_progress_id,source_id,source_role", "id.asc"),
    ("id,pledge_node_progress_id,source_id", "id.asc"),
    ("id,pledge_node_progress_id,source_id", None),
    ("id,pledge_node_progress_id", None),
)

_SOURCE_ATTEMPTS = (
    ("id,title,url,source_type,publisher,published_at", "id.asc"),
    ("id,title,url,source_type,publisher", "id.asc"),
    ("id,title,url", "id.asc"),
    ("id,title,url", None),
    ("id,title", None),
    ("id", None),
)


def normalize_recent_limit(raw_value):
    """Default 15; invalid values fall back to 15; integers clamp to 1..50."""
    text = str(raw_value if raw_value is not None else "").strip()
    if not text:
        return DEFAULT_LIMIT
    try:
        value = int(text)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return max(MIN_LIMIT, min(MAX_LIMIT, value))


def concise_text(value, max_chars):
    text = " ".join(str(value or "").split())
    if not text:
        return ""
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip() + "…"


def parse_progress_rate(value):
    """Return the stored progress rate (0-100 scale; legacy 0-5 rows accepted)."""
    try:
        rate = float(value)
    except (TypeError, ValueError):
        return None
    if rate < 0 or rate > 100:
        return None
    return round(rate, 2)


def progress_rate_to_score(rate):
    """Convert a stored progress rate to the public 0-5 point score scale."""
    if rate is None:
        return None
    score = (rate / 20.0) if rate > 5 else rate
    if score < 0 or score > 5:
        return None
    return round(score, 2)


def _as_rows(value):
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def _is_missing_schema_error(exc):
    message = str(exc or "").lower()
    markers = (
        "does not exist",
        "could not find",
        "schema cache",
        "pgrst204",
        "42703",
        "pgrst200",
        "relationship",
    )
    return any(marker in message for marker in markers)


def _fetch_rows_with_attempts(supabase_request, table, base_query, attempts):
    last_error = None
    for select_text, order_text in attempts:
        params = dict(base_query or {})
        params["select"] = select_text
        if order_text:
            params["order"] = order_text
        else:
            params.pop("order", None)
        try:
            return _as_rows(supabase_request("GET", table, query_params=params))
        except RuntimeError as exc:
            if _is_missing_schema_error(exc):
                last_error = exc
                continue
            raise
    if last_error is not None:
        raise last_error
    return []


def _unique_values(values):
    seen = set()
    ordered = []
    for value in values or []:
        if value is None:
            continue
        key = str(value).strip()
        if not key or key in seen:
            continue
        seen.add(key)
        ordered.append(value)
    return ordered


def _chunked(values, size=IN_CHUNK_SIZE):
    rows = list(values or [])
    step = max(1, int(size or 1))
    for idx in range(0, len(rows), step):
        yield rows[idx: idx + step]


def _fetch_in_chunks(supabase_request, table, in_column, values, attempts, *, extra_query=None):
    unique_values = _unique_values(values)
    rows = []
    if not unique_values:
        return rows
    for chunk in _chunked(unique_values):
        in_filter = _to_in_filter(chunk)
        if not in_filter:
            continue
        base_query = dict(extra_query or {})
        base_query[in_column] = in_filter
        last_error = None
        for select_text, order_text in attempts:
            params = dict(base_query)
            params["select"] = select_text
            if order_text:
                params["order"] = order_text
            else:
                params.pop("order", None)
            try:
                rows.extend(fetch_paginated_rows(supabase_request, table, params))
                last_error = None
                break
            except RuntimeError as exc:
                if _is_missing_schema_error(exc):
                    last_error = exc
                    continue
                raise
        if last_error is not None:
            raise last_error
    return rows


def _progress_sort_key(row):
    updated = str(row.get("updated_at") or "")
    created = str(row.get("created_at") or "")
    stamp = updated if updated >= created else created
    return (stamp, created, str(row.get("id") or ""))


def _is_public_pledge(pledge):
    status = str((pledge or {}).get("status") or "active").strip().lower()
    if status in _HIDDEN_PLEDGE_STATUSES:
        return False
    if (pledge or {}).get("is_hidden") is True:
        return False
    return True


def _build_progress_scope(supabase_request, allowed_election_types):
    """Return a PostgREST inner-embed filter, applied before LIMIT/OFFSET.

    Normalize election types in Python exactly as the other public APIs do.
    A NULL/missing election link still follows the legacy 대통령 fallback.
    Admins ignore election types, but the recent feed never shows hidden or
    deleted pledges (including casing/whitespace variants).
    """
    pledge_fields = "id"
    params = {
        "feed_node.feed_pledge.or": (
            '(status.is.null,status.not.imatch."^[[:space:]]*(hidden|deleted)[[:space:]]*$")'
        ),
    }

    if allowed_election_types is not None:
        # The elections table is small and paginated; using IDs avoids
        # guessing which raw string aliases should map to the same type.
        elections = None
        for select_text, order_text in (("id,election_type", "id.asc"), ("id", "id.asc")):
            try:
                elections = fetch_paginated_rows(
                    supabase_request, "elections", {"select": select_text, "order": order_text}
                )
                break
            except RuntimeError as exc:
                if not _is_missing_schema_error(exc):
                    raise
        if elections is None:
            raise RuntimeError("could not load election scope")

        fallback_visible = is_election_type_allowed(None, allowed_election_types)
        scope_ids = _unique_values([
            row.get("id") for row in elections
            if is_election_type_allowed(row.get("election_type"), allowed_election_types)
            != fallback_visible
        ])
        in_filter = _to_in_filter(scope_ids)
        if fallback_visible and in_filter:
            # Anti-join: exclude known forbidden elections, preserve legacy
            # NULL links. Both outer embeds must be inner so the predicate
            # filters the progress rows rather than only nested JSON.
            pledge_fields += ",excluded:candidate_elections(election_id)"
            params["feed_node.feed_pledge.excluded.election_id"] = in_filter
            params["feed_node.feed_pledge.excluded"] = "is.null"
        elif not fallback_visible:
            if not in_filter:
                return None
            pledge_fields += ",included:candidate_elections!inner(election_id)"
            params["feed_node.feed_pledge.included.election_id"] = in_filter

    embedding = f"feed_node:pledge_nodes!inner(feed_pledge:pledges!inner({pledge_fields}))"
    return embedding, params


def _fetch_progress_page(supabase_request, page_size, offset, scope):
    base_query = {"limit": str(page_size), "offset": str(offset)}
    attempts = _PROGRESS_PAGE_ATTEMPTS
    if scope:
        embedding, params = scope
        base_query.update(params)
        attempts = tuple((select_text + "," + embedding, order_text) for select_text, order_text in attempts)
    return _fetch_rows_with_attempts(
        supabase_request,
        "pledge_node_progress",
        base_query,
        attempts,
    )


def _build_progress_sources_map(supabase_request, progress_ids):
    links = _fetch_in_chunks(
        supabase_request,
        "pledge_node_progress_sources",
        "pledge_node_progress_id",
        progress_ids,
        _PROGRESS_SOURCE_LINK_ATTEMPTS,
    )
    links_by_progress = {}
    source_ids = []
    for link in links:
        progress_key = str(link.get("pledge_node_progress_id") or "")
        source_id = link.get("source_id")
        if not progress_key or source_id is None:
            continue
        links_by_progress.setdefault(progress_key, []).append(link)
        source_ids.append(source_id)

    source_ids = _unique_values(source_ids)
    sources = _fetch_in_chunks(supabase_request, "sources", "id", source_ids, _SOURCE_ATTEMPTS)
    source_map = {str(row.get("id")): row for row in sources if row.get("id") is not None}

    result = {}
    for progress_key, link_rows in links_by_progress.items():
        public_sources = []
        seen_keys = set()
        for link in link_rows:
            source = source_map.get(str(link.get("source_id")))
            if not source:
                continue
            title = concise_text(source.get("title"), SOURCE_TITLE_MAX_CHARS)
            url = _sanitize_target_url(source.get("url"))
            if not title and not url:
                continue
            dedupe_key = url or title
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)
            public_sources.append({"title": title, "url": url})
            if len(public_sources) >= MAX_SOURCES_PER_ITEM:
                break
        result[progress_key] = public_sources
    return result


def build_recent_evaluations_payload(*, limit, supabase_request, allowed_election_types=None):
    effective_limit = normalize_recent_limit(limit)
    selected = []
    seen_pledges = set()
    scanned = 0
    offset = 0
    page_size = min(max(effective_limit * 4, 60), PROGRESS_PAGE_SIZE_MAX)

    # Small per-call caches so candidate_elections / elections rows fetched
    # while checking election-type visibility are reused for the final items.
    ce_cache = {}
    election_cache = {}

    def _candidate_election_map(ce_ids):
        ids = _unique_values(ce_ids)
        missing = [cid for cid in ids if str(cid) not in ce_cache]
        if missing:
            for row in _fetch_in_chunks(
                supabase_request, "candidate_elections", "id", missing, _CANDIDATE_ELECTION_ATTEMPTS
            ):
                if row.get("id") is not None:
                    ce_cache[str(row.get("id"))] = row
        return {str(cid): ce_cache[str(cid)] for cid in ids if str(cid) in ce_cache}

    def _election_map(election_ids):
        ids = _unique_values(election_ids)
        missing = [eid for eid in ids if str(eid) not in election_cache]
        if missing:
            for row in _fetch_in_chunks(supabase_request, "elections", "id", missing, _ELECTION_ATTEMPTS):
                if row.get("id") is not None:
                    election_cache[str(row.get("id"))] = row
        return {str(eid): election_cache[str(eid)] for eid in ids if str(eid) in election_cache}

    def _filter_public_election_pledges(pledge_rows):
        """Drop pledges whose election type is not public (None = show all)."""
        if allowed_election_types is None:
            return pledge_rows
        ce_map = _candidate_election_map(
            [pledge.get("candidate_election_id") for pledge in pledge_rows]
        )
        el_map = _election_map([ce.get("election_id") for ce in ce_map.values()])
        visible = []
        for pledge in pledge_rows:
            ce = ce_map.get(str(pledge.get("candidate_election_id"))) or {}
            election = el_map.get(str(ce.get("election_id"))) or {}
            if is_election_type_allowed(election.get("election_type"), allowed_election_types):
                visible.append(pledge)
        return visible

    scope = _build_progress_scope(supabase_request, allowed_election_types)
    legacy_unscoped = False
    pages = 0
    while scope is not None and len(selected) < effective_limit and scanned < PROGRESS_SCAN_ROWS_MAX:
        try:
            rows = _fetch_progress_page(supabase_request, page_size, offset, scope)
        except RuntimeError as exc:
            if not legacy_unscoped and offset == 0 and _is_missing_schema_error(exc):
                # Older installations may lack the relationship/column
                # needed for the embed. Retain the guarded legacy reader,
                # but count only eligible rows against its scan budget.
                # A safety cap fails without caching a partial/empty feed.
                scope = ()
                legacy_unscoped = True
                rows = _fetch_progress_page(supabase_request, page_size, offset, scope)
            else:
                raise
        if not rows:
            break
        pages += 1
        if not legacy_unscoped:
            scanned += len(rows)
        offset += len(rows)

        normalized = []
        seen_progress_in_page = set()
        for row in rows:
            progress_id = str(row.get("id") or "").strip()
            node_id = str(row.get("pledge_node_id") or "").strip()
            if not progress_id or not node_id or progress_id in seen_progress_in_page:
                continue
            rate = parse_progress_rate(row.get("progress_rate"))
            if rate is None:
                continue
            seen_progress_in_page.add(progress_id)
            normalized.append((row, rate))

        normalized.sort(key=lambda pair: _progress_sort_key(pair[0]), reverse=True)

        nodes = _fetch_in_chunks(
            supabase_request,
            "pledge_nodes",
            "id",
            [row.get("pledge_node_id") for row, _ in normalized],
            _NODE_ATTEMPTS,
        )
        node_map = {str(node.get("id")): node for node in nodes if node.get("id") is not None}

        pledge_ids = []
        for row, _ in normalized:
            node = node_map.get(str(row.get("pledge_node_id")))
            if not node:
                continue
            pledge_id = str(node.get("pledge_id") or "").strip()
            if pledge_id and pledge_id not in seen_pledges:
                pledge_ids.append(pledge_id)

        pledges = _fetch_in_chunks(
            supabase_request,
            "pledges",
            "id",
            pledge_ids,
            _PLEDGE_ATTEMPTS,
        )
        pledge_map = {
            str(pledge.get("id")): pledge
            for pledge in _filter_public_election_pledges(pledges)
            if pledge.get("id") is not None and _is_public_pledge(pledge)
        }
        if legacy_unscoped:
            scanned += sum(
                1 for row, _ in normalized
                if str((node_map.get(str(row.get("pledge_node_id"))) or {}).get("pledge_id")) in pledge_map
            )

        for row, rate in normalized:
            if len(selected) >= effective_limit:
                break
            node = node_map.get(str(row.get("pledge_node_id")))
            if not node:
                continue
            pledge_id = str(node.get("pledge_id") or "").strip()
            if not pledge_id or pledge_id in seen_pledges:
                continue
            pledge = pledge_map.get(pledge_id)
            if not pledge or not _is_public_pledge(pledge):
                continue
            seen_pledges.add(pledge_id)
            selected.append({"progress": row, "rate": rate, "node": node, "pledge": pledge})

        if len(rows) < page_size:
            break
        if legacy_unscoped and pages >= LEGACY_UNSCOPED_MAX_PAGES and len(selected) < effective_limit:
            raise RuntimeError("recent evaluations legacy scan safety cap reached")

    candidate_election_ids = _unique_values(
        [entry["pledge"].get("candidate_election_id") for entry in selected]
    )
    candidate_election_map = _candidate_election_map(candidate_election_ids)

    candidate_ids = _unique_values(
        [ce.get("candidate_id") for ce in candidate_election_map.values()]
    )
    candidates = _fetch_in_chunks(
        supabase_request,
        "candidates",
        "id",
        candidate_ids,
        _CANDIDATE_ATTEMPTS,
    )
    candidate_map = {str(row.get("id")): row for row in candidates if row.get("id") is not None}

    election_ids = _unique_values(
        [ce.get("election_id") for ce in candidate_election_map.values()]
    )
    election_map = _election_map(election_ids)

    progress_ids = [
        entry["progress"].get("id")
        for entry in selected
        if entry["progress"].get("id") is not None
    ]
    progress_sources_by_progress = _build_progress_sources_map(supabase_request, progress_ids)

    items = []
    for entry in selected:
        progress = entry["progress"]
        node = entry["node"]
        pledge = entry["pledge"]
        rate = entry["rate"]
        progress_id = progress.get("id")
        pledge_id = str(pledge.get("id") or "")
        candidate_election = (
            candidate_election_map.get(str(pledge.get("candidate_election_id"))) or {}
        )
        candidate_id = candidate_election.get("candidate_id")
        candidate = candidate_map.get(str(candidate_id)) or {}
        election_id = candidate_election.get("election_id")
        election = election_map.get(str(election_id)) or {}
        politician_id = str(candidate_id) if candidate_id is not None else None

        status_value = correct_stale_planned_status(
            progress.get("progress_rate"), progress.get("status")
        )
        if not status_value:
            status_value = derive_progress_status_from_rate(progress.get("progress_rate"))

        items.append(
            {
                "progress_id": progress_id,
                "pledge_id": pledge_id,
                "pledge_title": pledge.get("title"),
                "pledge_url": f"/promises/{pledge_id}" if pledge_id else None,
                "politician_id": politician_id,
                "politician_name": candidate.get("name"),
                "politician_url": f"/politicians/{politician_id}" if politician_id else None,
                "election_title": _format_presidential_election_title(
                    election.get("title"), election.get("election_type")
                )
                if election
                else None,
                "node_text": concise_text(node.get("content") or node.get("name"), NODE_TEXT_MAX_CHARS),
                "progress_rate": rate,
                "score": progress_rate_to_score(rate),
                "status": status_value,
                "reason": concise_text(progress.get("reason"), REASON_MAX_CHARS) or None,
                "evaluator": mask_evaluator_value(progress.get("evaluator")),
                "evaluation_date": progress.get("evaluation_date"),
                "updated_at": progress.get("updated_at"),
                "created_at": progress.get("created_at"),
                "sources": progress_sources_by_progress.get(str(progress_id), []),
            }
        )

    payload = {
        "items": items,
        "count": len(items),
        "limit": effective_limit,
        "source_note": SOURCE_NOTE,
    }
    return sanitize_public_payload(payload)
