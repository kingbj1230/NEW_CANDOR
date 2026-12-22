from routes_bootstrap import bind_core
from services import recent_evaluations_service as _recent_evaluations_service

bind_core(globals())


@app.route("/api/recent-evaluations", methods=["GET"])
def api_recent_evaluations():
    limit = _recent_evaluations_service.normalize_recent_limit(request.args.get("limit"))
    cache_key = f"api_recent_evaluations:public:{limit}"
    cached = _cache_get(cache_key)
    if cached:
        return jsonify(cached)

    try:
        payload = _recent_evaluations_service.build_recent_evaluations_payload(
            limit=limit,
            supabase_request=_supabase_request,
        )
    except RuntimeError as exc:
        app.logger.exception("recent evaluations fetch failed: %s", exc)
        return jsonify({"error": "최근 평가 데이터를 불러오는 중 연결 문제가 발생했습니다."}), 503
    except Exception as exc:
        app.logger.exception("unexpected recent evaluations error: %s", exc)
        return jsonify({"error": "failed to load recent evaluations"}), 500

    _cache_set(cache_key, payload, ttl_seconds=PUBLIC_API_CACHE_TTL_SECONDS)
    return jsonify(payload)
