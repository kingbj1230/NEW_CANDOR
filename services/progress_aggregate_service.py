from concurrent.futures import ThreadPoolExecutor


# PostgREST embeds the pledge tree and its progress rows in one request.
# Supabase caps each response at db-max-rows (1000): the top-level pledges are
# paged with limit/offset, and the embedded resources are capped per parent
# row (1000), which is far above any single pledge's node/progress count.
PROGRESS_EMBED_SELECT = (
    "id,candidate_election_id,status,"
    "pledge_nodes("
    "id,pledge_id,parent_id,content,"
    "progress:pledge_node_progress(id,pledge_node_id,progress_rate,evaluation_date,created_at)"
    ")"
)

PROGRESS_EMBED_PAGE_SIZE = 1000
PROGRESS_EMBED_MAX_PAGES = 50
# Split the candidate_election filter into chunks so large snapshots can be
# fetched by a few parallel PostgREST requests instead of one slow query.
# Keep each in.(...) filter well under PostgREST's ~25KB header/URL limit.
PROGRESS_EMBED_CE_CHUNK_SIZE = 24
PROGRESS_EMBED_MAX_WORKERS = 4


def _unique_values(values):
    ordered = []
    seen = set()
    for value in values or []:
        if value is None:
            continue
        text = str(value).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        ordered.append(value)
    return ordered


def _chunks(values, size):
    rows = list(values or [])
    step = max(1, int(size or 1))
    for idx in range(0, len(rows), step):
        yield rows[idx: idx + step]


def _as_dict_rows(value):
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def _fetch_embedded_chunk(supabase_request, candidate_election_ids):
    query_base = {
        "select": PROGRESS_EMBED_SELECT,
        "order": "id.asc",
    }
    if candidate_election_ids:
        query_base["candidate_election_id"] = f"in.({','.join(str(v) for v in candidate_election_ids)})"

    rows = []
    offset = 0
    for _ in range(PROGRESS_EMBED_MAX_PAGES):
        params = dict(query_base)
        params["limit"] = str(PROGRESS_EMBED_PAGE_SIZE)
        params["offset"] = str(offset)
        page = supabase_request("GET", "pledges", query_params=params) or []
        if isinstance(page, dict):
            page = [page]
        if not page:
            break
        rows.extend(page)
        if len(page) < PROGRESS_EMBED_PAGE_SIZE:
            break
        offset += len(page)
    return rows


def _collect_embedded_rows(rows, pledge_rows, nodes_by_pledge, progress_rows):
    for pledge_row in rows:
        if not isinstance(pledge_row, dict):
            continue
        pledge_id = str(pledge_row.get("id") or "")
        if not pledge_id:
            continue
        pledge_rows.append(
            {
                "id": pledge_row.get("id"),
                "candidate_election_id": pledge_row.get("candidate_election_id"),
                "status": pledge_row.get("status"),
            }
        )
        for embedded_node in _as_dict_rows(pledge_row.get("pledge_nodes")):
            node_row = dict(embedded_node)
            embedded_progress = node_row.pop("progress", None)
            if node_row.get("pledge_id") in (None, ""):
                node_row["pledge_id"] = pledge_id
            nodes_by_pledge.setdefault(pledge_id, []).append(node_row)
            for embedded_progress_row in _as_dict_rows(embedded_progress):
                progress_row = dict(embedded_progress_row)
                if progress_row.get("pledge_node_id") in (None, ""):
                    progress_row["pledge_node_id"] = node_row.get("id")
                progress_rows.append(progress_row)


def fetch_embedded_progress_snapshot(
    supabase_request,
    candidate_election_ids=None,
    *,
    max_workers=PROGRESS_EMBED_MAX_WORKERS,
):
    """Fetch pledge nodes and progress rows via PostgREST embeds.

    Returns (pledge_rows, nodes_by_pledge, progress_rows). Raises RuntimeError
    from Supabase on failure so callers can detect an unavailable embed and
    fall back to individually paginated queries.
    """
    unique_ce_ids = _unique_values(candidate_election_ids)
    if candidate_election_ids is not None and not unique_ce_ids:
        return [], {}, []

    chunks = list(_chunks(unique_ce_ids, PROGRESS_EMBED_CE_CHUNK_SIZE)) if unique_ce_ids else [None]

    if len(chunks) == 1:
        results = [_fetch_embedded_chunk(supabase_request, chunks[0])]
    else:
        workers = max(1, min(int(max_workers or 1), len(chunks)))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(_fetch_embedded_chunk, supabase_request, chunk)
                for chunk in chunks
            ]
            results = [future.result() for future in futures]

    pledge_rows = []
    nodes_by_pledge = {}
    progress_rows = []
    for rows in results:
        _collect_embedded_rows(rows, pledge_rows, nodes_by_pledge, progress_rows)
    return pledge_rows, nodes_by_pledge, progress_rows
