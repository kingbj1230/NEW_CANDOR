from services.term_status_service import term_end_for_pair
import re

from routes_bootstrap import bind_core, build_pledge_patch_payload, runtime_error_response
from routes.admin_common import FOREIGN_KEY_DELETE_ERROR, NETWORK_DELETE_ERROR, _unlink_reports_from_pledge
from services import pledge_source_service as _pledge_source_service
from services import progress_aggregate_service as _progress_aggregate_service
from services import progress_stats_service as _progress_stats_service
from services import public_visibility_service as _public_visibility_service
from services.public_privacy_service import sanitize_public_payload

bind_core(globals())

def _normalize_source_target_path(value):
    text = str(value or "").strip().lower().replace(" ", "")
    if not text or text in {"__auto__", "auto", "default", "root"}:
        return None

    parts = [part for part in text.split("/") if part]
    if not parts:
        return None
    if len(parts) > 3:
        raise ValueError("source target_path is invalid")

    expected = ["g", "p", "i"]
    normalized_parts = []
    for idx, part in enumerate(parts):
        if ":" not in part:
            raise ValueError("source target_path is invalid")
        kind, order_text = part.split(":", 1)
        if idx >= len(expected) or kind != expected[idx]:
            raise ValueError("source target_path is invalid")
        try:
            order = int(order_text)
        except (TypeError, ValueError):
            raise ValueError("source target_path is invalid")
        if order < 1:
            raise ValueError("source target_path is invalid")
        normalized_parts.append(f"{kind}:{order}")

    return "/".join(normalized_parts)

def _normalize_source_link_scope(value):
    raw = str(value or "").strip()
    if not raw:
        return "pledge"
    compact = raw.lower().replace(" ", "").replace("_", "").replace("-", "")
    if compact in {"pledge", "pledges", "pledgeid", "공약"}:
        return "pledge"
    if compact in {"goal", "goals", "대항목"}:
        return "goal"
    if compact in {"node", "pledgenode", "pledgenodeid", "노드"}:
        # Backward compatibility: old node scope is treated as goal scope.
        return "goal"
    raise ValueError("source link_scope must be pledge or goal")

def _build_pledge_goal_target_map(node_rows):
    goal_map = {}
    rows = _sorted_node_rows(node_rows or [])
    if not rows:
        return goal_map

    root_rows = [
        row
        for row in rows
        if row.get("parent_id") is None
        and (
            str(row.get("node_type") or "").strip().lower() == "goal"
            or str(row.get("name") or "").strip().lower() == "goal"
        )
    ]
    goal_rows = _sorted_node_rows(root_rows)
    for goal_idx, goal_row in enumerate(goal_rows, start=1):
        goal_id = goal_row.get("id")
        if goal_id is None:
            continue
        goal_path = f"g:{goal_idx}"
        goal_map[goal_path] = {
            "node_id": str(goal_id),
            "title": str(goal_row.get("content") or "").strip(),
        }
    return goal_map

def _validate_goal_source_coverage(source_rows, goal_map):
    if not source_rows:
        return

    uses_goal_scope = any(str(row.get("link_scope") or "") == "goal" for row in source_rows)
    if not uses_goal_scope:
        return
    if not goal_map:
        raise ValueError("goal 연결 대상을 찾을 수 없습니다.")

    covered_paths = set()
    for row in source_rows:
        if str(row.get("link_scope") or "") != "goal":
            continue
        target_path = str(row.get("target_path") or "").strip()
        pledge_node_id = str(row.get("pledge_node_id") or "").strip()

        if target_path:
            if target_path not in goal_map:
                raise ValueError(f"goal target_path not found: {target_path}")
            covered_paths.add(target_path)
            continue

        if pledge_node_id:
            matched = None
            for path, info in goal_map.items():
                if str(info.get("node_id") or "") == pledge_node_id:
                    matched = path
                    break
            if not matched:
                raise ValueError("goal pledge_node_id is invalid")
            covered_paths.add(matched)
            continue

        raise ValueError("goal 연결 시 target_path가 필요합니다.")

    missing_paths = [path for path in goal_map.keys() if path not in covered_paths]
    if missing_paths:
        missing_labels = [str((goal_map.get(path) or {}).get("title") or path) for path in missing_paths]
        raise ValueError(f"goal 연결을 선택한 경우 모든 대항목(goal)에 출처가 필요합니다: {', '.join(missing_labels)}")

def _first_goal_node_id(goal_map):
    for info in (goal_map or {}).values():
        node_id = str((info or {}).get("node_id") or "").strip()
        if node_id:
            return node_id
    return None

def _is_not_null_constraint_error(exc, column_name=None):
    message = str(exc or "").lower()
    if "23502" not in message and "not-null constraint" not in message and "null value in column" not in message:
        return False
    if not column_name:
        return True
    return str(column_name or "").lower() in message

def _find_existing_source_by_url(url):
    source_url = str(url or "").strip()
    if not source_url:
        return None

    rows = _supabase_get_with_select_fallback(
        "sources",
        query_params={
            "url": f"eq.{source_url}",
            "limit": "5",
        },
        select_candidates=[
            "id,title,url,source_type,publisher,published_at,summary,note",
            "id,title,url,source_type,publisher,published_at,summary",
            "id,title,url,source_type,publisher,published_at",
            "id,title,url,source_type,publisher",
            "id,title,url,source_type",
            "id,title,url",
            "id,url",
            "*",
        ],
    ) or []

    for row in rows:
        if str(row.get("url") or "").strip() == source_url and row.get("id") is not None:
            return row
    return None

def _upsert_pledge_node_source_link(
    *,
    pledge_node_id,
    pledge_id,
    source_id,
    source_role,
    note,
    uid,
    now_iso,
):
    existing_rows = _supabase_get_with_select_fallback(
        NODE_SOURCE_TABLE,
        query_params={
            "pledge_node_id": f"eq.{pledge_node_id}",
            "source_id": f"eq.{source_id}",
            "limit": "1",
            "order": "id.desc",
        },
        select_candidates=[
            "id,pledge_node_id,pledge_id,source_id,source_role,note,created_at,created_by,updated_at,updated_by",
            "id,pledge_node_id,pledge_id,source_id,source_role,note,created_at,updated_at",
            "id,pledge_node_id,pledge_id,source_id,source_role,note,created_at",
            "id,pledge_node_id,pledge_id,source_id,source_role,note",
            "id,pledge_node_id,source_id,source_role,note",
            "id,pledge_node_id,source_id",
            "*",
        ],
    )
    existing = existing_rows[0] if existing_rows else None
    if existing and existing.get("id") is not None:
        link_id = existing.get("id")
        patched = _supabase_patch_with_optional_fields(
            NODE_SOURCE_TABLE,
            query_params={"id": f"eq.{link_id}"},
            payload={
                "pledge_id": pledge_id,
                "source_role": source_role,
                "note": note,
                "updated_at": now_iso,
                "updated_by": uid,
            },
            optional_fields={"pledge_id", "source_role", "note", "updated_at", "updated_by"},
        )
        merged = dict(existing)
        merged.update(patched)
        merged["id"] = link_id
        return merged

    return _insert_node_source_row(
        payload={
            "pledge_node_id": pledge_node_id,
            "pledge_id": pledge_id,
            "source_id": source_id,
            "source_role": source_role,
            "note": note,
            "created_at": now_iso,
            "created_by": uid,
            "updated_at": now_iso,
            "updated_by": uid,
        }
    )

def _upsert_pledge_source_link(
    *,
    pledge_id,
    source_id,
    source_role,
    note,
    uid,
    now_iso,
):
    existing_rows = _supabase_get_with_select_fallback(
        NODE_SOURCE_TABLE,
        query_params={
            "pledge_id": f"eq.{pledge_id}",
            "pledge_node_id": "is.null",
            "source_id": f"eq.{source_id}",
            "limit": "1",
            "order": "id.desc",
        },
        select_candidates=[
            "id,pledge_node_id,pledge_id,source_id,source_role,note,created_at,created_by,updated_at,updated_by",
            "id,pledge_node_id,pledge_id,source_id,source_role,note,created_at,updated_at",
            "id,pledge_node_id,pledge_id,source_id,source_role,note,created_at",
            "id,pledge_node_id,pledge_id,source_id,source_role,note",
            "id,pledge_node_id,pledge_id,source_id",
            "id,pledge_id,source_id",
            "*",
        ],
    )
    existing = existing_rows[0] if existing_rows else None
    if existing and existing.get("id") is not None:
        link_id = existing.get("id")
        patched = _supabase_patch_with_optional_fields(
            NODE_SOURCE_TABLE,
            query_params={"id": f"eq.{link_id}"},
            payload={
                "source_role": source_role,
                "note": note,
                "updated_at": now_iso,
                "updated_by": uid,
            },
            optional_fields={"source_role", "note", "updated_at", "updated_by"},
        )
        merged = dict(existing)
        merged.update(patched)
        merged["id"] = link_id
        return merged

    return _insert_node_source_row(
        payload={
            "pledge_node_id": None,
            "pledge_id": pledge_id,
            "source_id": source_id,
            "source_role": source_role,
            "note": note,
            "created_at": now_iso,
            "created_by": uid,
            "updated_at": now_iso,
            "updated_by": uid,
        }
    )

def _normalize_pledge_sources_payload(raw_sources):
    return _pledge_source_service.normalize_pledge_sources_payload(
        raw_sources,
        normalize_source_link_scope_fn=_normalize_source_link_scope,
        normalize_source_target_path_fn=_normalize_source_target_path,
        normalize_node_source_role_fn=_normalize_node_source_role,
        normalize_source_type_fn=_normalize_source_type,
    )

def _save_pledge_source_rows(pledge_id, source_rows, created_nodes, uid):
    return _pledge_source_service.save_pledge_source_rows(
        pledge_id,
        source_rows,
        created_nodes,
        uid,
        now_iso_fn=_now_iso,
        build_pledge_goal_target_map_fn=_build_pledge_goal_target_map,
        validate_goal_source_coverage_fn=_validate_goal_source_coverage,
        ensure_source_exists_fn=_ensure_source_exists,
        find_existing_source_by_url_fn=_find_existing_source_by_url,
        supabase_insert_with_optional_fields_fn=_supabase_insert_with_optional_fields,
        upsert_pledge_source_link_fn=_upsert_pledge_source_link,
        upsert_pledge_node_source_link_fn=_upsert_pledge_node_source_link,
        first_goal_node_id_fn=_first_goal_node_id,
        is_foreign_key_runtime_error_fn=_is_foreign_key_runtime_error,
        is_not_null_constraint_error_fn=_is_not_null_constraint_error,
    )

def _build_candidate_election_source_library(candidate_election_id):
    return _pledge_source_service.build_candidate_election_source_library(
        candidate_election_id,
        supabase_get_with_select_fallback_fn=_supabase_get_with_select_fallback,
        node_source_table=NODE_SOURCE_TABLE,
        to_in_filter_fn=_to_in_filter,
    )

@app.route("/api/pledges/source-library", methods=["GET"])
@api_login_required
def api_pledge_source_library():
    candidate_election_id = str(request.args.get("candidate_election_id") or "").strip()
    if not candidate_election_id:
        return jsonify({"error": "candidate_election_id is required"}), 400

    try:
        rows = _build_candidate_election_source_library(candidate_election_id)
    except RuntimeError as exc:
        if _is_missing_schema_runtime_error(exc):
            return jsonify({"candidate_election_id": candidate_election_id, "rows": [], "total": 0})
        app.logger.exception("Failed to load pledge source library (candidate_election_id=%s): %s", candidate_election_id, exc)
        return runtime_error_response(
            exc,
            default_message="출처 목록 조회에 실패했습니다.",
            network_message="데이터베이스 연결 문제로 출처 목록 조회에 실패했습니다.",
            schema_message="출처 관련 테이블 스키마를 확인해 주세요.",
            debug_prefix="source library fetch failed",
        )

    return jsonify(
        {
            "candidate_election_id": candidate_election_id,
            "rows": rows,
            "total": len(rows),
        }
    )

@app.route("/api/pledges", methods=["POST"])
def api_pledges():
    uid = _session_user_id()
    if not uid:
        return jsonify({"error": "login required"}), 401
    save_uid = uid

    payload = request.get_json(silent=True) or {}
    try:
        validated = _validate_pledge_payload(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    try:
        source_rows = _normalize_pledge_sources_payload(payload.get("sources"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    def _rollback_new_pledge(target_pledge_id):
        try:
            _delete_pledge_tree(target_pledge_id)
        except Exception as rollback_exc:
            app.logger.warning("Failed to rollback pledge tree %s: %s", target_pledge_id, rollback_exc)
        try:
            _supabase_request("DELETE", "pledges", query_params={"id": f"eq.{target_pledge_id}"})
        except Exception as rollback_exc:
            app.logger.warning("Failed to rollback pledge row %s: %s", target_pledge_id, rollback_exc)

    now = _now_iso()
    try:
        inserted = _supabase_insert_with_optional_fields(
            "pledges",
            payload={
                "candidate_election_id": validated["candidate_election_id"],
                "sort_order": validated["sort_order"],
                "title": validated["title"],
                "raw_text": validated["raw_text"],
                "category": validated["category"],
                "parse_type": validated["parse_type"],
                "structure_version": validated["structure_version"],
                "fulfillment_rate": validated["fulfillment_rate"],
                "status": validated["status"],
                "created_at": now,
                "created_by": save_uid,
                "updated_at": now,
                "updated_by": None,
            },
            optional_fields={"parse_type", "structure_version", "fulfillment_rate", "updated_by"},
        )
    except RuntimeError as exc:
        app.logger.exception("Pledge insert failed: %s", exc)
        return runtime_error_response(
            exc,
            default_message="공약 저장 중 오류가 발생했습니다.",
            network_message="데이터베이스 연결 문제로 공약 저장에 실패했습니다.",
            schema_message="pledges 테이블 스키마를 확인해 주세요.",
            debug_prefix="pledge insert failed",
        )
    pledge_id = inserted.get("id")
    if not pledge_id:
        return jsonify({"error": "pledge insert failed"}), 500

    try:
        _insert_pledge_tree(pledge_id, validated["raw_text"], save_uid)
    except ValueError as exc:
        _rollback_new_pledge(pledge_id)
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        _rollback_new_pledge(pledge_id)
        app.logger.exception("Pledge tree insert failed for pledge_id=%s: %s", pledge_id, exc)
        return runtime_error_response(
            exc,
            default_message="공약 구조 저장 중 오류가 발생했습니다.",
            network_message="데이터베이스 연결 문제로 공약 구조 저장에 실패했습니다.",
            schema_message="pledge_nodes 테이블 스키마를 확인해 주세요.",
            debug_prefix="pledge tree insert failed",
        )
    except Exception:
        _rollback_new_pledge(pledge_id)
        raise

    try:
        created_nodes = _fetch_pledge_nodes(pledge_id)
    except RuntimeError as exc:
        _rollback_new_pledge(pledge_id)
        app.logger.exception("Pledge node fetch failed for pledge_id=%s: %s", pledge_id, exc)
        return runtime_error_response(
            exc,
            default_message="공약 구조 조회 중 오류가 발생했습니다.",
            network_message="데이터베이스 연결 문제로 공약 구조 조회에 실패했습니다.",
            schema_message="pledge_nodes 테이블 스키마를 확인해 주세요.",
            debug_prefix="pledge node fetch failed",
        )
    saved_source_rows = []
    saved_source_links = []
    if source_rows:
        try:
            saved_source_rows, saved_source_links = _save_pledge_source_rows(
                pledge_id,
                source_rows,
                created_nodes,
                save_uid,
            )
        except ValueError as exc:
            _rollback_new_pledge(pledge_id)
            return jsonify({"error": str(exc)}), 400
        except RuntimeError as exc:
            app.logger.exception("Pledge source save failed for pledge_id=%s: %s", pledge_id, exc)
            _rollback_new_pledge(pledge_id)
            return runtime_error_response(
                exc,
                default_message="공약 출처 저장 중 오류가 발생했습니다.",
                network_message="데이터베이스 연결 문제로 공약 출처 저장에 실패했습니다.",
                foreign_key_message="공약 출처 연결 관계가 유효하지 않습니다. pledge_node_sources의 FK를 확인해 주세요.",
                schema_message="공약 출처 테이블 스키마를 확인해 주세요.",
                debug_prefix="pledge source save failed",
            )
        except Exception as exc:
            _rollback_new_pledge(pledge_id)
            app.logger.exception("Unexpected pledge source save error for pledge_id=%s: %s", pledge_id, exc)
            return jsonify({"error": str(exc) if not IS_PRODUCTION else "공약 출처 저장 중 알 수 없는 오류가 발생했습니다."}), 500

    _refresh_pledge_progress_stats(pledge_id)

    return jsonify(
        {
            "ok": True,
            "pledge_id": pledge_id,
            "nodes": created_nodes,
            "sources": saved_source_rows,
            "source_links": saved_source_links,
        }
    ), 201

@app.route("/pledge")
@admin_page_required  # v3.2 — 등록 페이지는 관리자(role=admin) 전용. 비로그인은 /login 으로, 일반 로그인 사용자는 404.
def pledge_page():
    return render_template("pledge.html")

@app.route("/promises")
def promises_page():
    # Legacy public index retired; keep existing URLs working without the old UI.
    return redirect("/scorecard", code=302)


_PROMISE_STATS_NODE_SELECT = "id,pledge_id,parent_id,content"
_PROMISE_STATS_PROGRESS_SELECT = "id,pledge_node_id,progress_rate,evaluation_date,created_at"


# Card-only fields kept by GET /api/promises?fields=compact. The compact view
# drops fields the promise list/card/filter UI never reads: the repeated
# template `content`, the duplicate `id` (= pledge_id), the always-null
# `promise_node_id`, the always-zero `promise_sort_order` and
# `candidate_number`. Everything the card shows or filters on stays.
_PROMISE_COMPACT_CARD_FIELDS = (
    "pledge_id",
    "candidate_id",
    "candidate_election_id",
    "promise_title",
    "progress_rate",
    "evaluated_count",
    "target_count",
    "category",
    "election_id",
    "election_type",
    "election_title",
    "election_date",
    "party",
    "result",
    "pledge_sort_order",
)


def _compact_promise_card(card):
    compact = {key: card.get(key) for key in _PROMISE_COMPACT_CARD_FIELDS if key in card}
    district = str(card.get("district") or "").strip()
    if district:
        compact["district"] = district
    return compact


def _promise_progress_from_fulfillment(value):
    try:
        rate = float(value)
    except (TypeError, ValueError):
        return None
    if rate < 0 or rate > 100:
        return None
    return round(rate / 20.0, 2)


def _promise_progress_rate_to_score(rate_value):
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


def _as_dict_rows(value):
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def _is_embed_unavailable_error(exc):
    message = str(exc or "").lower()
    markers = (
        "relationship",
        "could not find",
        "embed",
        "schema cache",
        "failed to parse select",
        "does not exist",
        "pgrst200",
        "pgrst204",
    )
    return any(marker in message for marker in markers)


def _fetch_rows_with_offset_pages(table_name, query_params, *, page_size=1000, max_pages=200):
    rows = []
    offset = 0
    size = max(1, int(page_size or 1))
    for _ in range(max_pages):
        params = dict(query_params or {})
        params["limit"] = str(size)
        params["offset"] = str(offset)
        page = _supabase_request("GET", table_name, query_params=params) or []
        if isinstance(page, dict):
            page = [page]
        if not page:
            break
        rows.extend(page)
        if len(page) < size:
            break
        offset += len(page)
    return rows


def _fetch_pledge_progress_snapshot_embedded(candidate_election_ids=None):
    _pledge_rows, nodes_by_pledge, progress_rows = _progress_aggregate_service.fetch_embedded_progress_snapshot(
        _supabase_request,
        candidate_election_ids,
    )
    return nodes_by_pledge, progress_rows


def _fetch_pledge_progress_snapshot_fallback(pledge_ids):
    nodes_by_pledge = {}
    for chunk in _chunk_ids_for_in_filter(pledge_ids):
        in_filter = _to_in_filter(chunk)
        if not in_filter:
            continue
        node_rows = _fetch_rows_with_offset_pages(
            "pledge_nodes",
            {
                "select": _PROMISE_STATS_NODE_SELECT,
                "pledge_id": in_filter,
                "order": "id.asc",
            },
        )
        for node_row in node_rows:
            pledge_id = str(node_row.get("pledge_id") or "")
            if not pledge_id:
                continue
            nodes_by_pledge.setdefault(pledge_id, []).append(dict(node_row))

    target_node_ids = []
    for node_rows in nodes_by_pledge.values():
        context = _build_progress_node_context(node_rows)
        for target in context.get("progress_targets") or []:
            target_id = target.get("id")
            if target_id is not None:
                target_node_ids.append(target_id)

    progress_rows = []
    for chunk in _chunk_ids_for_in_filter(target_node_ids):
        in_filter = _to_in_filter(chunk)
        if not in_filter:
            continue
        progress_rows.extend(
            _fetch_rows_with_offset_pages(
                "pledge_node_progress",
                {
                    "select": _PROMISE_STATS_PROGRESS_SELECT,
                    "pledge_node_id": in_filter,
                    "order": "id.asc",
                },
            )
        )
    return nodes_by_pledge, progress_rows


def _zero_pledge_progress_stats(pledge_ids):
    stats = {}
    for pledge_id in pledge_ids or []:
        if pledge_id is None:
            continue
        stats[str(pledge_id)] = {
            "target_count": 0,
            "evaluated_count": 0,
            "score_sum": 0.0,
            "score_count": 0,
        }
    return stats


def _build_pledge_progress_stats(pledge_ids, candidate_election_ids=None):
    stats = _zero_pledge_progress_stats(pledge_ids)
    if not stats:
        return stats

    if _progress_stats_service.precompute_enabled():
        # PROGRESS_STATS_PRECOMPUTE=1: read the per-pledge precomputed table
        # instead of loading every pledge tree. Any missing row (coverage < 100%)
        # or fetch failure falls back to the live calculation below, so an
        # incomplete table can never be served/cached as zero stats.
        try:
            precomputed = _progress_stats_service.fetch_pledge_stats(
                list(stats.keys()),
                supabase_request=_supabase_request,
            )
            missing = [pledge_id for pledge_id in stats if pledge_id not in precomputed]
            if not missing:
                for pledge_id in stats:
                    row = precomputed.get(pledge_id) or {}
                    evaluated_count = int(row.get("evaluated_count") or 0)
                    stats[pledge_id] = {
                        "target_count": int(row.get("target_count") or 0),
                        "evaluated_count": evaluated_count,
                        "score_sum": float(row.get("score_sum") or 0),
                        "score_count": evaluated_count,
                    }
                return stats
            app.logger.warning(
                "api_promises precompute coverage incomplete (%s missing of %s); falling back to live calculation",
                len(missing),
                len(stats),
            )
        except Exception as exc:
            app.logger.warning(
                "api_promises precompute fetch failed; falling back to live calculation: %s", exc
            )

    try:
        try:
            nodes_by_pledge, progress_rows = _fetch_pledge_progress_snapshot_embedded(candidate_election_ids)
        except RuntimeError as exc:
            if not _is_embed_unavailable_error(exc):
                raise
            app.logger.warning("api_promises progress embed unavailable; using paginated fallback: %s", exc)
            nodes_by_pledge, progress_rows = _fetch_pledge_progress_snapshot_fallback(list(stats.keys()))

        latest_progress_by_node = _latest_progress_row_map(progress_rows)
        for pledge_id, stat in stats.items():
            node_rows = nodes_by_pledge.get(pledge_id) or []
            if not node_rows:
                continue
            context = _build_progress_node_context(node_rows)
            target_ids = [
                target.get("id")
                for target in (context.get("progress_targets") or [])
                if target.get("id") is not None
            ]
            stat["target_count"] = len(target_ids)
            evaluated = 0
            score_sum = 0.0
            for target_id in target_ids:
                latest = latest_progress_by_node.get(str(target_id))
                if not latest:
                    continue
                score = _promise_progress_rate_to_score(latest.get("progress_rate"))
                if score is None:
                    continue
                evaluated += 1
                score_sum += score
            stat["evaluated_count"] = evaluated
            stat["score_sum"] = score_sum
            stat["score_count"] = evaluated
        return stats
    except Exception as exc:
        app.logger.warning("api_promises progress stats failed; using zero counts: %s", exc)
        return _zero_pledge_progress_stats(pledge_ids)


@app.route("/api/promises", methods=["GET"])
def api_promises():
    limit, offset = _pagination_params(default_limit=None, max_limit=500)
    fields_mode = str(request.args.get("fields") or "").strip().lower()
    compact_rows = fields_mode == "compact"
    is_admin = _session_is_admin()
    allowed_election_types = _public_visibility_service.public_allowed_for_request(is_admin)
    cache_key = f"api_promises:{_public_visibility_service.visibility_cache_variant(is_admin)}"
    cached = _cache_get(cache_key)
    candidates = []
    cards = []
    if cached:
        candidates = cached.get("candidates") or []
        cards = cached.get("cards") or []
    else:
        try:
            candidates = _supabase_fetch_all_rows(
                "candidates",
                {"select": "id,name", "order": "name.asc,id.asc"},
            )

            candidate_elections = _supabase_fetch_all_with_select_fallback(
                "candidate_elections",
                {"order": "id.asc"},
                [
                    "id,candidate_id,election_id,party,result,candidate_number,district",
                    "id,candidate_id,election_id,party,result,district",
                    "id,candidate_id,election_id,party,result,candidate_number",
                    "id,candidate_id,election_id,party,result",
                    "id,candidate_id,election_id",
                    "id",
                    "*",
                ],
            ) or []
            candidate_election_map = {
                str(row.get("id")): row
                for row in candidate_elections
                if row.get("id") is not None
            }

            election_ids = []
            for row in candidate_elections:
                election_id = row.get("election_id")
                if election_id is None:
                    continue
                election_id_str = str(election_id)
                if election_id_str not in election_ids:
                    election_ids.append(election_id_str)

            election_map = {}
            election_filter = _to_in_filter(election_ids)
            if election_filter:
                elections = _supabase_fetch_all_rows(
                    "elections",
                    {
                        "select": "id,election_type,title,election_date",
                        "id": election_filter,
                        "order": "id.asc",
                    },
                )
                election_map = {str(row.get("id")): row for row in elections if row.get("id") is not None}

            # Hidden/deleted pledges must be filtered in the database query, not
            # only in memory: Supabase caps each response at 1000 rows, and 22대
            # hidden pledges (newest created_at) filled 851 of the top 1000,
            # leaving only 149 of the 640 active pledges while the rest were cut
            # off past the cap. Filtering by status first and paging until the
            # last short page keeps every active pledge even past 1000 rows.
            pledge_status_filter = "not.in.(deleted)" if is_admin else "not.in.(hidden,deleted)"
            pledges = _supabase_fetch_all_rows(
                "pledges",
                {
                    "select": "id,candidate_election_id,sort_order,title,category,status,created_at,fulfillment_rate",
                    "order": "sort_order.asc.nullslast,created_at.desc,id.asc",
                    "status": pledge_status_filter,
                },
            )

            for pledge in pledges:
                candidate_election = candidate_election_map.get(str(pledge.get("candidate_election_id"))) or {}
                election = election_map.get(str(candidate_election.get("election_id"))) or {}
                pledge["candidate_id"] = candidate_election.get("candidate_id")
                pledge["election_id"] = candidate_election.get("election_id")
                pledge["party"] = candidate_election.get("party")
                pledge["result"] = candidate_election.get("result")
                pledge["candidate_number"] = candidate_election.get("candidate_number")
                pledge["district"] = str(candidate_election.get("district") or "").strip() or None
                pledge["election_type"] = election.get("election_type")
                pledge["election_title"] = _format_presidential_election_title(
                    election.get("title"), election.get("election_type")
                )
                pledge["election_date"] = election.get("election_date")

            pledges = [p for p in pledges if str(p.get("status") or "active") != "deleted"]
            if not is_admin:
                pledges = [p for p in pledges if str(p.get("status") or "active") != "hidden"]
            if allowed_election_types is not None:
                # Public visibility guard: hide pledges of non-public election
                # types and candidates whose every election link is hidden.
                pledges = [
                    p for p in pledges
                    if _public_visibility_service.is_election_type_allowed(
                        p.get("election_type"), allowed_election_types
                    )
                ]
                visible_candidate_elections = _public_visibility_service.filter_links_by_election_type(
                    candidate_elections, election_map, allowed_election_types
                )
                candidates = _public_visibility_service.filter_candidates_by_visible_links(
                    candidates, candidate_elections, visible_candidate_elections
                )

            progress_stats_by_pledge = _build_pledge_progress_stats(
                [p.get("id") for p in pledges],
                candidate_election_ids=[
                    p.get("candidate_election_id") for p in pledges if p.get("candidate_election_id") is not None
                ],
            )

            def _progress_from_fulfillment(value):
                return _promise_progress_from_fulfillment(value)

            def _progress_rate_for_card(pledge, stat):
                # Same 0-5 score scale as the detail tree and /api/progress-overview.
                # Recompute from the latest per-leaf scores so pledges whose stored
                # fulfillment_rate was never synced (legacy rows = 0) still show
                # their real average. Unevaluated pledges keep the stored value.
                score_count = int(stat.get("score_count") or 0)
                if score_count > 0:
                    return round(float(stat.get("score_sum") or 0) / score_count, 2)
                return _progress_from_fulfillment(pledge.get("fulfillment_rate"))

            cards = []
            for pledge in pledges:
                pledge_title = str(pledge.get("title") or "").strip()
                if not pledge_title:
                    continue

                category = str(pledge.get("category") or "").strip() or "미분류"
                content = f"{category} 분야 공약입니다. 상세 내용은 후보 상세 페이지에서 확인할 수 있습니다."
                pledge_progress_stat = progress_stats_by_pledge.get(str(pledge.get("id"))) or {}

                cards.append(
                    {
                        "id": str(pledge.get("id") or ""),
                        "candidate_id": pledge.get("candidate_id"),
                        "candidate_election_id": pledge.get("candidate_election_id"),
                        "pledge_id": pledge.get("id"),
                        "promise_node_id": None,
                        "promise_title": pledge_title,
                        "content": content,
                        "progress_rate": _progress_rate_for_card(pledge, pledge_progress_stat),
                        "evaluated_count": int(pledge_progress_stat.get("evaluated_count") or 0),
                        "target_count": int(pledge_progress_stat.get("target_count") or 0),
                        "category": pledge.get("category"),
                        "election_id": pledge.get("election_id"),
                        "election_type": pledge.get("election_type"),
                        "election_title": pledge.get("election_title"),
                        "election_date": pledge.get("election_date"),
                        "party": pledge.get("party"),
                        "result": pledge.get("result"),
                        "candidate_number": pledge.get("candidate_number"),
                        "pledge_sort_order": pledge.get("sort_order"),
                        "promise_sort_order": 0,
                    }
                )
                if pledge.get("district"):
                    cards[-1]["district"] = pledge.get("district")

            cards = sorted(
                cards,
                key=lambda row: (
                    str(row.get("election_date") or ""),
                    str(row.get("candidate_id") or ""),
                    _safe_int(row.get("pledge_sort_order"), 999999),
                    _safe_int(row.get("promise_sort_order"), 999999),
                ),
                reverse=True,
            )
            _cache_set(
                cache_key,
                {"candidates": candidates, "cards": cards},
                ttl_seconds=None if is_admin else PUBLIC_API_CACHE_TTL_SECONDS,
            )
        except RuntimeError as exc:
            app.logger.exception("api_promises lightweight load failed: %s", exc)
            candidates = []
            cards = []

    rows, total = _slice_rows(cards, limit, offset)
    if compact_rows:
        rows = [_compact_promise_card(row) for row in rows]
    return jsonify({"candidates": candidates, "promises": rows, "total": total, "limit": limit, "offset": offset})


_PLEDGE_DETAIL_INVALID_IDS = {"undefined", "null", "none", "nan"}
_PLEDGE_DETAIL_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_PLEDGE_DETAIL_SELECT_CANDIDATES = (
    "id,candidate_election_id,sort_order,title,raw_text,category,timeline_text,finance_text,parse_type,structure_version,fulfillment_rate,status,created_at",
    "id,candidate_election_id,sort_order,title,raw_text,category,status,created_at",
    "id,candidate_election_id,sort_order,title,raw_text,category,status",
    "id,candidate_election_id,title,raw_text,category,status",
    "id,candidate_election_id,title,raw_text",
    "*",
)


def _is_valid_pledge_detail_id(pledge_id):
    text = str(pledge_id or "").strip()
    if not text or text.lower() in _PLEDGE_DETAIL_INVALID_IDS:
        return False
    return bool(_PLEDGE_DETAIL_UUID_RE.match(text))


def _pledge_is_publicly_hidden(pledge, is_admin):
    status = str((pledge or {}).get("status") or "active").strip().lower()
    if status == "deleted":
        return True
    if status == "hidden" and not is_admin:
        return True
    if (pledge or {}).get("is_hidden") is True and not is_admin:
        return True
    return False


def _fetch_pledge_relation_context(pledge):
    """Candidate-election, candidate and election rows linked to one pledge."""
    context = {"candidate_election": {}, "candidate": {}, "election": {}}
    candidate_election_id = (pledge or {}).get("candidate_election_id")
    if candidate_election_id is None:
        return context

    try:
        rows = _supabase_get_with_select_fallback(
            "candidate_elections",
            query_params={"id": f"eq.{candidate_election_id}", "limit": "1"},
            select_candidates=[
                "id,candidate_id,election_id,party,result,candidate_number,district",
                "id,candidate_id,election_id,party,result,district",
                "id,candidate_id,election_id,party,result,candidate_number",
                "id,candidate_id,election_id,party,result",
                "id,candidate_id,election_id",
                "id",
                "*",
            ],
        ) or []
    except RuntimeError as exc:
        app.logger.warning("api_promise_detail candidate_election fetch failed: %s", exc)
        rows = []
    candidate_election = rows[0] if rows else {}
    context["candidate_election"] = candidate_election

    candidate_id = candidate_election.get("candidate_id")
    if candidate_id is not None:
        try:
            rows = _supabase_request(
                "GET",
                "candidates",
                query_params={"select": "id,name", "id": f"eq.{candidate_id}", "limit": "1"},
            ) or []
        except RuntimeError as exc:
            app.logger.warning("api_promise_detail candidate fetch failed: %s", exc)
            rows = []
        context["candidate"] = rows[0] if rows else {}

    election_id = candidate_election.get("election_id")
    if election_id is not None:
        try:
            rows = _supabase_get_with_select_fallback(
                "elections",
                query_params={"id": f"eq.{election_id}", "limit": "1"},
                select_candidates=[
                    "id,election_type,title,election_date",
                    "id,election_type,title",
                    "id,title,election_date",
                    "id,title",
                    "*",
                ],
            ) or []
        except RuntimeError as exc:
            app.logger.warning("api_promise_detail election fetch failed: %s", exc)
            rows = []
        context["election"] = rows[0] if rows else {}

    return context


def _flatten_pledge_goal_tree(goals):
    node_rows = []
    nodes_by_id = {}

    def _walk(items, parent_id):
        for node in items or []:
            if not isinstance(node, dict):
                continue
            children = node.get("children") or []
            node_id = node.get("id")
            node_rows.append(
                {
                    "id": node_id,
                    "parent_id": parent_id,
                    "node_type": node.get("node_type"),
                    "name": node.get("name"),
                    "content": node.get("text"),
                    "level": node.get("level"),
                    "sort_order": node.get("sort_order"),
                    "is_leaf": len(children) == 0,
                }
            )
            if node_id is not None:
                nodes_by_id[str(node_id)] = node
            _walk(children, node_id)

    _walk(goals if isinstance(goals, list) else [], None)
    return node_rows, nodes_by_id


def _build_pledge_progress_summary(pledge):
    """Same 0-5 score average and counts as /api/promises and /api/progress-overview."""
    node_rows, nodes_by_id = _flatten_pledge_goal_tree((pledge or {}).get("goals"))
    target_count = 0
    evaluated_count = 0
    score_sum = 0.0
    if node_rows:
        context = _build_progress_node_context(node_rows)
        targets = context.get("progress_targets") or []
        target_count = len(targets)
        for target in targets:
            node = nodes_by_id.get(str(target.get("id")))
            if not node:
                continue
            score = _promise_progress_rate_to_score(node.get("progress_rate"))
            if score is None:
                continue
            evaluated_count += 1
            score_sum += score
    if evaluated_count > 0:
        progress_rate = round(score_sum / evaluated_count, 2)
    else:
        progress_rate = _promise_progress_from_fulfillment((pledge or {}).get("fulfillment_rate"))
    return {
        "progress_rate": progress_rate,
        "evaluated_count": evaluated_count,
        "target_count": target_count,
    }


def _build_public_pledge_detail_payload(pledge, *, context, is_admin, warning=None):
    pledge = pledge or {}
    context = context or {}
    candidate_election = context.get("candidate_election") or {}
    candidate = context.get("candidate") or {}
    election = context.get("election") or {}
    summary = _build_pledge_progress_summary(pledge)

    candidate_id = candidate_election.get("candidate_id")
    if candidate_id is None:
        candidate_id = pledge.get("candidate_id")
    district = str(candidate_election.get("district") or "").strip()

    detail = {
        "id": pledge.get("id"),
        "pledge_id": pledge.get("id"),
        "candidate_election_id": pledge.get("candidate_election_id"),
        "candidate_id": candidate_id,
        "candidate_name": candidate.get("name"),
        "election_id": candidate_election.get("election_id"),
        "election_title": _format_presidential_election_title(
            election.get("title"), election.get("election_type")
        ),
        "election_type": election.get("election_type"),
        "election_date": election.get("election_date"),
        "term_end": context.get("term_end"),
        "party": candidate_election.get("party"),
        "result": candidate_election.get("result"),
        "candidate_number": candidate_election.get("candidate_number"),
        "sort_order": pledge.get("sort_order"),
        "title": pledge.get("title"),
        "category": pledge.get("category"),
        "raw_text": pledge.get("raw_text"),
        "timeline_text": pledge.get("timeline_text"),
        "finance_text": pledge.get("finance_text"),
        "parse_type": pledge.get("parse_type"),
        "structure_version": pledge.get("structure_version"),
        "fulfillment_rate": pledge.get("fulfillment_rate"),
        "status": pledge.get("status"),
        "created_at": pledge.get("created_at"),
        "progress_rate": summary.get("progress_rate"),
        "evaluated_count": summary.get("evaluated_count"),
        "target_count": summary.get("target_count"),
        "sources": pledge.get("sources") if isinstance(pledge.get("sources"), list) else [],
        "goals": pledge.get("goals") if isinstance(pledge.get("goals"), list) else [],
    }
    if district:
        detail["district"] = district
    if pledge.get("tree_fallback"):
        detail["tree_fallback"] = True

    payload = {
        "pledge_id": pledge.get("id"),
        "candidate_id": candidate_id,
        "is_admin": bool(is_admin),
        "pledge": detail,
    }
    if warning:
        payload["warning"] = warning
    return sanitize_public_payload(payload)


@app.route("/api/promises/<pledge_id>", methods=["GET"])
def api_promise_detail(pledge_id):
    """Public detail for one pledge by its own id (no politician_id needed).

    ?history=latest (alias: compact) keeps only the newest progress_history
    entry per node, adds progress_history_count, and drops the duplicate legacy
    alias keys promises/items (children keeps the full tree); the default
    response is unchanged.
    """
    pledge_id = str(pledge_id or "").strip()
    if not _is_valid_pledge_detail_id(pledge_id):
        return jsonify({"error": "not found"}), 404

    try:
        is_admin = _session_is_admin()
    except Exception as exc:
        app.logger.exception("api_promise_detail admin check failed: pledge_id=%s error=%s", pledge_id, exc)
        is_admin = False

    try:
        payload = _load_pledge_detail_payload(
            pledge_id,
            is_admin=is_admin,
            progress_history_limit=_pledge_detail_history_limit_from_request(),
        )
    except RuntimeError as exc:
        app.logger.exception("api_promise_detail pledge fetch failed: pledge_id=%s error=%s", pledge_id, exc)
        return runtime_error_response(
            exc,
            default_message="failed to load pledge detail",
            network_message="pledge detail fetch failed due to network issue",
            schema_message="pledge detail schema mismatch",
        )

    if payload is None:
        return jsonify({"error": "not found"}), 404
    return jsonify(payload)


def _pledge_detail_history_limit_from_request():
    """1 for ?history=latest|compact (slim progress_history), else None."""
    value = str(request.args.get("history") or "").strip().lower()
    if value in {"latest", "compact"}:
        return 1
    return None


def _load_pledge_detail_payload(pledge_id, *, is_admin=False, progress_history_limit=None):
    """Fetch and build the public single-pledge detail payload.

    Shared by GET /api/promises/<pledge_id> and the server-rendered
    /promises/<pledge_id> page so both reuse the same server cache. Returns
    None for an invalid, missing, hidden or deleted pledge. Supabase
    RuntimeError is left to the caller.
    """
    pledge_id = str(pledge_id or "").strip()
    if not _is_valid_pledge_detail_id(pledge_id):
        return None

    history_variant = "latest" if progress_history_limit else "full"
    cache_key = (
        f"api_promise_detail:{pledge_id}:{_public_visibility_service.visibility_cache_variant(is_admin)}:{history_variant}"
    )
    cached = _cache_get(cache_key)
    if isinstance(cached, dict) and isinstance(cached.get("pledge"), dict):
        return cached

    pledge_rows = _supabase_get_with_select_fallback(
        "pledges",
        query_params={"id": f"eq.{pledge_id}", "limit": "1"},
        select_candidates=list(_PLEDGE_DETAIL_SELECT_CANDIDATES),
    ) or []
    if not pledge_rows:
        return None

    pledge = dict(pledge_rows[0])
    if _pledge_is_publicly_hidden(pledge, is_admin):
        return None

    context = _fetch_pledge_relation_context(pledge)
    if not is_admin:
        election = context.get("election") or {}
        if not _public_visibility_service.is_election_type_public(election.get("election_type")):
            return None

    # Only after the existing visibility guard, and only for the selected
    # candidate/election. Optional metadata never blocks detail retrieval.
    candidate_election = context.get("candidate_election") or {}
    candidate_id = candidate_election.get("candidate_id")
    election_id = candidate_election.get("election_id")
    if candidate_id is not None and election_id is not None:
        try:
            terms = _fetch_terms_rows(candidate_id=candidate_id, limit="200")
            context["term_end"] = term_end_for_pair(terms, candidate_id, election_id)
        except RuntimeError as exc:
            app.logger.warning("pledge detail term dates unavailable: %s", exc)

    warning = None
    try:
        processed_rows = _attach_pledge_tree_rows(
            [pledge], progress_history_limit=progress_history_limit
        )
    except Exception as exc:
        app.logger.exception("api_promise_detail tree attach failed: pledge_id=%s error=%s", pledge_id, exc)
        processed_rows = [pledge]
        warning = "pledge_tree"
    try:
        from routes import candidate as _candidate_routes

        fallback_goal_count = _candidate_routes._hydrate_missing_pledge_goals(processed_rows)
    except Exception as exc:
        app.logger.warning("api_promise_detail goal fallback failed: pledge_id=%s error=%s", pledge_id, exc)
        fallback_goal_count = 0
    if fallback_goal_count and not warning:
        warning = "pledge_tree_fallback"
    pledge = dict(processed_rows[0]) if processed_rows else pledge

    payload = _build_public_pledge_detail_payload(
        pledge,
        context=context,
        is_admin=is_admin,
        warning=warning,
    )
    _cache_set(cache_key, payload, ttl_seconds=None if is_admin else PUBLIC_API_CACHE_TTL_SECONDS)
    return payload


_PLEDGE_PATCH_SYNC_CHUNK_SIZE = 180


def _chunk_ids_for_in_filter(values, chunk_size=_PLEDGE_PATCH_SYNC_CHUNK_SIZE):
    unique = []
    seen = set()
    for value in values or []:
        if value is None:
            continue
        key = str(value).strip()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(value)
    size = max(1, int(chunk_size or 1))
    for idx in range(0, len(unique), size):
        yield unique[idx:idx + size]


def _pledge_tree_needs_rebuild(validated, current_pledge):
    current_raw_text = str((current_pledge or {}).get("raw_text") or "").strip()
    new_raw_text = str((validated or {}).get("raw_text") or "").strip()
    return new_raw_text != current_raw_text


def _refresh_pledge_progress_stats(pledge_id):
    """Best-effort precomputed stats refresh for one pledge (never raises)."""
    pledge_id_text = str(pledge_id or "").strip()
    if not pledge_id_text:
        return False
    try:
        node_rows = _fetch_pledge_nodes(pledge_id_text) or []
        node_ids = [row.get("id") for row in node_rows if row.get("id") is not None]
        progress_rows = _fetch_progress_rows_for_node_ids(node_ids) if node_ids else []
    except Exception as exc:
        app.logger.warning(
            "pledge progress stats snapshot failed (pledge_id=%s): %s", pledge_id_text, exc
        )
        return False
    return _progress_stats_service.refresh_pledge_stats(
        pledge_id_text,
        node_rows=node_rows,
        progress_rows=progress_rows,
        supabase_request=_supabase_request,
        logger=app.logger,
    )


def _fetch_progress_rows_for_node_ids(node_ids):
    rows = []
    for chunk in _chunk_ids_for_in_filter(node_ids):
        in_filter = _to_in_filter(chunk)
        if not in_filter:
            continue
        try:
            chunk_rows = _supabase_get_with_select_fallback(
                "pledge_node_progress",
                query_params={"pledge_node_id": in_filter, "limit": "100000"},
                select_candidates=[
                    "id,pledge_node_id,progress_rate,status,reason,evaluator,evaluation_date,created_at,created_by,updated_at,updated_by",
                    "id,pledge_node_id,progress_rate,status,reason,evaluator,evaluation_date,created_at,updated_at",
                    "id,pledge_node_id,progress_rate,status,reason,evaluator,evaluation_date,created_at",
                    "id,pledge_node_id,progress_rate,status,reason,evaluator,evaluation_date",
                    "id,pledge_node_id,progress_rate,status,reason",
                    "id,pledge_node_id,progress_rate,status",
                    "*",
                ],
            ) or []
        except RuntimeError as exc:
            if _is_missing_schema_runtime_error(exc):
                continue
            raise
        rows.extend(chunk_rows)
    return rows


def _fetch_progress_source_links_for_progress_ids(progress_ids):
    rows = []
    for chunk in _chunk_ids_for_in_filter(progress_ids):
        in_filter = _to_in_filter(chunk)
        if not in_filter:
            continue
        try:
            chunk_rows = _supabase_get_with_select_fallback(
                "pledge_node_progress_sources",
                query_params={"pledge_node_progress_id": in_filter, "limit": "100000"},
                select_candidates=[
                    "id,pledge_node_progress_id,source_id,source_role,quoted_text,page_no,note,created_by,created_at",
                    "id,pledge_node_progress_id,source_id,source_role,quoted_text,page_no,note,created_at",
                    "id,pledge_node_progress_id,source_id,source_role,quoted_text,page_no,note",
                    "id,pledge_node_progress_id,source_id,source_role,quoted_text",
                    "id,pledge_node_progress_id,source_id,source_role",
                    "id,pledge_node_progress_id,source_id",
                    "*",
                ],
            ) or []
        except RuntimeError as exc:
            if _is_missing_schema_runtime_error(exc):
                continue
            raise
        rows.extend(chunk_rows)
    return rows


def _snapshot_pledge_tree_state(pledge_id):
    pledge_id_text = str(pledge_id or "").strip()
    snapshot = {
        "nodes": [],
        "source_links": [],
        "progress_rows": [],
        "progress_source_links": [],
    }
    if not pledge_id_text:
        return snapshot

    snapshot["nodes"] = _fetch_pledge_nodes(pledge_id_text) or []
    node_ids = [row.get("id") for row in snapshot["nodes"] if row.get("id") is not None]
    snapshot["source_links"] = _fetch_pledge_source_rows(_to_in_filter([pledge_id_text])) or []
    snapshot["progress_rows"] = _fetch_progress_rows_for_node_ids(node_ids)
    progress_ids = [row.get("id") for row in snapshot["progress_rows"] if row.get("id") is not None]
    snapshot["progress_source_links"] = _fetch_progress_source_links_for_progress_ids(progress_ids)
    return snapshot


def _build_node_identity_map(node_rows):
    rows = [row for row in (node_rows or []) if row.get("id") is not None]
    children_by_parent = {}
    for row in rows:
        parent_key = str(row.get("parent_id")) if row.get("parent_id") is not None else "__root__"
        children_by_parent.setdefault(parent_key, []).append(row)
    identity_by_id = {}

    def _walk(parent_key, parent_path):
        siblings = _sorted_node_rows(children_by_parent.get(parent_key, []))
        occurrence = {}
        for row in siblings:
            node_id = row.get("id")
            node_key = str(node_id)
            content = str(row.get("content") or row.get("name") or "").strip()
            occ = occurrence.get(content, 0)
            occurrence[content] = occ + 1
            path_key = parent_path + ((content, occ),)
            identity_by_id[node_key] = path_key
            _walk(node_key, path_key)

    _walk("__root__", ())
    return identity_by_id


def _restore_pledge_tree_state(pledge_id, snapshot, uid):
    snapshot = snapshot or {}
    source_links = snapshot.get("source_links") or []
    progress_rows = snapshot.get("progress_rows") or []
    progress_source_links = snapshot.get("progress_source_links") or []
    summary = {
        "restored_source_links": 0,
        "restored_progress": 0,
        "restored_progress_source_links": 0,
        "failed": 0,
    }
    if not source_links and not progress_rows and not progress_source_links:
        return summary

    new_nodes = _fetch_pledge_nodes(pledge_id) or []
    old_identity = _build_node_identity_map(snapshot.get("nodes") or [])
    new_identity = _build_node_identity_map(new_nodes)
    new_id_by_key = {}
    for new_node_id, key in new_identity.items():
        new_id_by_key[key] = new_node_id
    old_to_new = {}
    for old_node_id, key in old_identity.items():
        new_node_id = new_id_by_key.get(key)
        if new_node_id:
            old_to_new[old_node_id] = new_node_id

    fallback_goal_id = _first_goal_node_id(_build_pledge_goal_target_map(new_nodes))
    now = _now_iso()

    def _insert_source_link(link_row, target_node_id):
        source_id = link_row.get("source_id")
        if source_id is None:
            return False
        try:
            source_role = _normalize_node_source_role(link_row.get("source_role") or "reference")
        except ValueError:
            source_role = "참고출처"
        payload = {
            "pledge_node_id": target_node_id,
            "pledge_id": pledge_id,
            "source_id": source_id,
            "source_role": source_role,
            "note": link_row.get("note"),
            "created_at": now,
            "created_by": uid,
            "updated_at": now,
            "updated_by": uid,
        }
        try:
            _insert_node_source_row(payload=payload)
            return True
        except RuntimeError as exc:
            can_fallback = target_node_id is None and fallback_goal_id and (
                _is_foreign_key_runtime_error(exc) or _is_not_null_constraint_error(exc, "pledge_node_id")
            )
            if not can_fallback:
                app.logger.warning(
                    "preserved source link restore failed: pledge_id=%s source_id=%s error=%s",
                    pledge_id,
                    source_id,
                    exc,
                )
                return False
            payload["pledge_node_id"] = fallback_goal_id
            try:
                _insert_node_source_row(payload=payload)
                return True
            except RuntimeError as retry_exc:
                app.logger.warning(
                    "preserved source link restore failed: pledge_id=%s source_id=%s error=%s",
                    pledge_id,
                    source_id,
                    retry_exc,
                )
                return False

    for link_row in source_links:
        old_node_id = link_row.get("pledge_node_id")
        if old_node_id in (None, "", "null"):
            target_node_id = None
        else:
            target_node_id = old_to_new.get(str(old_node_id)) or fallback_goal_id
            if target_node_id is None:
                summary["failed"] += 1
                continue
        if _insert_source_link(link_row, target_node_id):
            summary["restored_source_links"] += 1
        else:
            summary["failed"] += 1

    old_progress_to_new = {}
    progress_optional_fields = {
        "status",
        "reason",
        "evaluator",
        "evaluation_date",
        "created_at",
        "created_by",
        "updated_at",
        "updated_by",
    }
    for row in progress_rows:
        old_node_id = row.get("pledge_node_id")
        new_node_id = old_to_new.get(str(old_node_id)) if old_node_id is not None else None
        if not new_node_id:
            summary["failed"] += 1
            continue
        payload = {
            "pledge_node_id": new_node_id,
            "progress_rate": row.get("progress_rate"),
            "status": row.get("status"),
            "reason": row.get("reason"),
            "evaluator": row.get("evaluator"),
            "evaluation_date": row.get("evaluation_date"),
            "created_at": row.get("created_at") or now,
            "created_by": row.get("created_by") or uid,
            "updated_at": row.get("updated_at") or now,
            "updated_by": row.get("updated_by") or uid,
        }
        try:
            inserted = _supabase_insert_with_optional_fields(
                "pledge_node_progress",
                payload=payload,
                optional_fields=progress_optional_fields,
            )
        except RuntimeError as exc:
            app.logger.warning(
                "preserved progress restore failed: pledge_id=%s old_progress_id=%s error=%s",
                pledge_id,
                row.get("id"),
                exc,
            )
            summary["failed"] += 1
            continue
        new_progress_id = (inserted or {}).get("id")
        if new_progress_id and row.get("id") is not None:
            old_progress_to_new[str(row.get("id"))] = new_progress_id
            summary["restored_progress"] += 1
        else:
            summary["failed"] += 1

    progress_source_optional_fields = {
        "source_role",
        "page_no",
        "note",
        "created_at",
        "created_by",
    }
    for link_row in progress_source_links:
        old_progress_id = link_row.get("pledge_node_progress_id")
        new_progress_id = old_progress_to_new.get(str(old_progress_id)) if old_progress_id is not None else None
        source_id = link_row.get("source_id")
        if not new_progress_id or source_id is None:
            summary["failed"] += 1
            continue
        try:
            source_role = _normalize_progress_source_role(link_row.get("source_role") or "primary")
        except ValueError:
            source_role = "주요근거"
        payload = {
            "pledge_node_progress_id": new_progress_id,
            "source_id": source_id,
            "source_role": source_role,
            # quoted_text is NOT NULL in DB; restored rows should carry it, but never send None.
            "quoted_text": str(link_row.get("quoted_text") or ""),
            "page_no": link_row.get("page_no"),
            "note": link_row.get("note"),
            "created_at": link_row.get("created_at") or now,
            "created_by": link_row.get("created_by") or uid,
        }
        try:
            _supabase_insert_with_optional_fields(
                "pledge_node_progress_sources",
                payload=payload,
                optional_fields=progress_source_optional_fields,
            )
            summary["restored_progress_source_links"] += 1
        except RuntimeError as exc:
            app.logger.warning(
                "preserved progress source restore failed: pledge_id=%s source_id=%s error=%s",
                pledge_id,
                source_id,
                exc,
            )
            summary["failed"] += 1

    return summary


def _pledge_tree_error_warning(exc):
    if _is_missing_schema_runtime_error(exc):
        return "pledge_tree_unavailable"
    if _is_network_runtime_error(exc):
        return "pledge_tree_sync_network_error"
    if _is_foreign_key_runtime_error(exc):
        return "pledge_tree_sync_foreign_key"
    return "pledge_tree_sync_failed"


@app.route("/api/mypage/pledges/<pledge_id>", methods=["PATCH"])
@api_login_required
def api_mypage_pledge_update(pledge_id):
    uid = _session_user_id()
    payload = request.get_json(silent=True) or {}

    try:
        current_pledge = _get_pledge_row(pledge_id)
    except RuntimeError as exc:
        app.logger.exception("Failed to load pledge %s before update: %s", pledge_id, exc)
        return runtime_error_response(
            exc,
            default_message="failed to load pledge",
            network_message="database connection issue while loading pledge",
        )

    if not current_pledge:
        return jsonify({"error": "not found"}), 404
    if str(current_pledge.get("created_by") or "") != str(uid):
        return jsonify({"error": "forbidden"}), 403

    try:
        validated = _validate_pledge_payload(payload, current_pledge=current_pledge)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    has_explicit_sources = "sources" in payload
    explicit_source_rows = []
    if has_explicit_sources:
        try:
            explicit_source_rows = _normalize_pledge_sources_payload(payload.get("sources"))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    needs_rebuild = _pledge_tree_needs_rebuild(validated, current_pledge)
    snapshot = None
    if needs_rebuild and not has_explicit_sources:
        try:
            snapshot = _snapshot_pledge_tree_state(pledge_id)
        except RuntimeError as exc:
            app.logger.exception("Failed to snapshot pledge tree before update (pledge_id=%s): %s", pledge_id, exc)
            return runtime_error_response(
                exc,
                default_message="failed to update pledge",
                network_message="database connection issue while updating pledge",
            )

    now = _now_iso()
    try:
        _supabase_patch_with_optional_fields(
            "pledges",
            query_params={"id": f"eq.{pledge_id}", "created_by": f"eq.{uid}"},
            payload=build_pledge_patch_payload(validated, now),
            optional_fields={"updated_by"},
        )
    except RuntimeError as exc:
        app.logger.exception("Failed to patch pledge %s: %s", pledge_id, exc)
        return runtime_error_response(
            exc,
            default_message="failed to update pledge",
            network_message="database connection issue while updating pledge",
        )

    patch_result = {"ok": True, "tree_rebuilt": needs_rebuild}
    if needs_rebuild:
        try:
            _delete_pledge_tree(pledge_id, cleanup_orphan_sources=bool(has_explicit_sources))
            _insert_pledge_tree(pledge_id, validated["raw_text"], uid)
            if has_explicit_sources:
                new_nodes = _fetch_pledge_nodes(pledge_id)
                _save_pledge_source_rows(pledge_id, explicit_source_rows, new_nodes, uid)
            else:
                restore_summary = _restore_pledge_tree_state(pledge_id, snapshot, uid)
                patch_result.update(
                    {
                        "restored_source_links": restore_summary.get("restored_source_links", 0),
                        "restored_progress": restore_summary.get("restored_progress", 0),
                        "restored_progress_source_links": restore_summary.get("restored_progress_source_links", 0),
                    }
                )
                if restore_summary.get("failed"):
                    patch_result["warning"] = "pledge_patch_restore_partial"
            _refresh_pledge_progress_stats(pledge_id)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except RuntimeError as exc:
            app.logger.exception("Pledge tree rebuild failed after update (pledge_id=%s): %s", pledge_id, exc)
            return jsonify({"ok": True, "warning": _pledge_tree_error_warning(exc)}), 200
    elif has_explicit_sources:
        try:
            _safe_delete_rows(NODE_SOURCE_TABLE, {"pledge_id": f"eq.{pledge_id}"})
            current_nodes = _fetch_pledge_nodes(pledge_id)
            _save_pledge_source_rows(pledge_id, explicit_source_rows, current_nodes, uid)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except RuntimeError as exc:
            app.logger.exception("Pledge source update failed (pledge_id=%s): %s", pledge_id, exc)
            return jsonify({"ok": True, "warning": _pledge_tree_error_warning(exc)}), 200

    return jsonify(patch_result)

@app.route("/api/admin/pledges/<pledge_id>", methods=["PATCH", "DELETE"])
@api_admin_required
def api_admin_pledge(pledge_id):
    pledge_id = str(pledge_id or "").strip()
    if not pledge_id:
        return jsonify({"error": "invalid pledge_id"}), 400

    if request.method == "PATCH":
        payload = request.get_json(silent=True) or {}
        uid = _session_user_id()

        if "raw_text" in payload or "candidate_election_id" in payload:
            try:
                current_pledge = _get_pledge_row(pledge_id)
            except RuntimeError as exc:
                app.logger.exception("Failed to load pledge %s before patch: %s", pledge_id, exc)
                return runtime_error_response(
                    exc,
                    default_message="failed to load pledge",
                    network_message="database connection issue while loading pledge",
                )

            if not current_pledge:
                return jsonify({"error": "not found"}), 404

            try:
                validated = _validate_pledge_payload(payload, current_pledge=current_pledge)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400

            has_explicit_sources = "sources" in payload
            explicit_source_rows = []
            if has_explicit_sources:
                try:
                    explicit_source_rows = _normalize_pledge_sources_payload(payload.get("sources"))
                except ValueError as exc:
                    return jsonify({"error": str(exc)}), 400

            needs_rebuild = _pledge_tree_needs_rebuild(validated, current_pledge)
            snapshot = None
            if needs_rebuild and not has_explicit_sources:
                try:
                    snapshot = _snapshot_pledge_tree_state(pledge_id)
                except RuntimeError as exc:
                    app.logger.exception("Failed to snapshot pledge tree before admin patch (pledge_id=%s): %s", pledge_id, exc)
                    return runtime_error_response(
                        exc,
                        default_message="failed to update pledge",
                        network_message="database connection issue while updating pledge",
                    )

            try:
                _supabase_patch_with_optional_fields(
                    "pledges",
                    query_params={"id": f"eq.{pledge_id}"},
                    payload=build_pledge_patch_payload(validated, _now_iso()),
                    optional_fields={"updated_by"},
                )
            except RuntimeError as exc:
                app.logger.exception("Failed to patch pledge %s: %s", pledge_id, exc)
                return runtime_error_response(
                    exc,
                    default_message="failed to update pledge",
                    network_message="database connection issue while updating pledge",
                )

            patch_result = {"ok": True, "tree_rebuilt": needs_rebuild}
            if needs_rebuild:
                try:
                    _delete_pledge_tree(pledge_id, cleanup_orphan_sources=bool(has_explicit_sources))
                    _insert_pledge_tree(pledge_id, validated["raw_text"], uid)
                    if has_explicit_sources:
                        new_nodes = _fetch_pledge_nodes(pledge_id)
                        _save_pledge_source_rows(pledge_id, explicit_source_rows, new_nodes, uid)
                    else:
                        restore_summary = _restore_pledge_tree_state(pledge_id, snapshot, uid)
                        patch_result.update(
                            {
                                "restored_source_links": restore_summary.get("restored_source_links", 0),
                                "restored_progress": restore_summary.get("restored_progress", 0),
                                "restored_progress_source_links": restore_summary.get("restored_progress_source_links", 0),
                            }
                        )
                        if restore_summary.get("failed"):
                            patch_result["warning"] = "pledge_patch_restore_partial"
                    _refresh_pledge_progress_stats(pledge_id)
                except ValueError as exc:
                    return jsonify({"error": str(exc)}), 400
                except RuntimeError as exc:
                    app.logger.exception("Pledge tree rebuild failed after admin patch (pledge_id=%s): %s", pledge_id, exc)
                    return jsonify({"ok": True, "warning": _pledge_tree_error_warning(exc)}), 200
            elif has_explicit_sources:
                try:
                    _safe_delete_rows(NODE_SOURCE_TABLE, {"pledge_id": f"eq.{pledge_id}"})
                    current_nodes = _fetch_pledge_nodes(pledge_id)
                    _save_pledge_source_rows(pledge_id, explicit_source_rows, current_nodes, uid)
                except ValueError as exc:
                    return jsonify({"error": str(exc)}), 400
                except RuntimeError as exc:
                    app.logger.exception("Pledge source update failed (pledge_id=%s): %s", pledge_id, exc)
                    return jsonify({"ok": True, "warning": _pledge_tree_error_warning(exc)}), 200

            return jsonify(patch_result)

        simple_payload = dict(payload or {})
        simple_payload.pop("timeline_text", None)
        simple_payload.pop("finance_text", None)
        simple_payload.pop("sources", None)

        try:
            _supabase_patch_with_optional_fields(
                "pledges",
                query_params={"id": f"eq.{pledge_id}"},
                payload=simple_payload,
                optional_fields={"updated_by"},
            )
        except RuntimeError as exc:
            app.logger.exception("Failed to patch pledge %s (simple payload): %s", pledge_id, exc)
            return runtime_error_response(
                exc,
                default_message="failed to update pledge",
                network_message="database connection issue while updating pledge",
            )

        if "sources" in payload:
            try:
                explicit_source_rows = _normalize_pledge_sources_payload(payload.get("sources"))
                _safe_delete_rows(NODE_SOURCE_TABLE, {"pledge_id": f"eq.{pledge_id}"})
                current_nodes = _fetch_pledge_nodes(pledge_id)
                _save_pledge_source_rows(pledge_id, explicit_source_rows, current_nodes, uid)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            except RuntimeError as exc:
                app.logger.exception("Pledge source update failed (pledge_id=%s): %s", pledge_id, exc)
                return jsonify({"ok": True, "warning": _pledge_tree_error_warning(exc)}), 200

        return jsonify({"ok": True})

    try:
        current_pledge = _get_pledge_row(pledge_id)
    except RuntimeError as exc:
        app.logger.exception("Failed to load pledge %s before deletion: %s", pledge_id, exc)
        return runtime_error_response(
            exc,
            default_message="failed to load pledge",
            network_message="database connection issue while loading pledge",
        )

    if not current_pledge:
        return jsonify({"error": "not found"}), 404

    delete_error = None
    try:
        _unlink_reports_from_pledge(pledge_id)
        _safe_delete_rows("reports", {"pledge_id": f"eq.{pledge_id}"})
        _delete_pledge_tree(pledge_id)
        _supabase_request("DELETE", "pledges", query_params={"id": f"eq.{pledge_id}"})
        return jsonify({"ok": True})
    except RuntimeError as exc:
        delete_error = exc
        app.logger.exception("Failed to delete pledge %s: %s", pledge_id, exc)

    # Fallback 1: direct delete without relationship cleanup.
    try:
        _supabase_request("DELETE", "pledges", query_params={"id": f"eq.{pledge_id}"})
        return jsonify({"ok": True, "warning": "cleanup_partial"}), 200
    except RuntimeError as delete_exc:
        if not _is_foreign_key_runtime_error(delete_error):
            delete_error = delete_exc
        app.logger.exception("Fallback direct delete failed for pledge %s: %s", pledge_id, delete_exc)

    return runtime_error_response(
        delete_error,
        default_message="failed to delete pledge",
        network_message=NETWORK_DELETE_ERROR,
        foreign_key_message=FOREIGN_KEY_DELETE_ERROR,
        schema_message="schema mismatch blocked pledge deletion",
        debug_prefix="pledge delete failed",
    )
