"""Private AI chat room API routes (issue #8 prep, additive only).

Endpoints (all require a valid Bearer AI token or an admin session):
* GET    /api/ai-room/messages?thread=general&since=<iso_or_id>&limit=50
* POST   /api/ai-room/messages                      {body, thread_key?, client_msg_id?}
* DELETE /api/ai-room/messages/<msg_id>            admin session only (soft delete)
* POST   /api/ai-room/messages/<msg_id>/read       admin session only (read mark)

Every response under /api/ai-room/* carries Cache-Control: no-store and
X-Robots-Tag: noindex, nofollow. The SQL tables are not applied to production
yet: when they are missing, only these endpoints answer 503 NOT_READY_MESSAGE.
"""

from routes_bootstrap import bind_core
from services import ai_room_service as _ai_room_service

bind_core(globals())


def _ai_room_actor():
    return _ai_room_service.authenticate_request(
        request.headers.get("Authorization"),
        is_admin_session_fn=lambda: bool(_session_is_admin(strict=True)),
        supabase_request=_supabase_request,
        now_iso_fn=_now_iso,
        logger=app.logger,
    )


def _ai_room_unauthorized():
    return jsonify({"error": "인증이 필요합니다."}), 401


def _ai_room_admin_only_error(actor):
    if actor.get("actor") == "admin":
        return None
    return jsonify({"error": "관리자만 할 수 있습니다."}), 403


def _ai_room_runtime_error_response(exc, fallback_message):
    if _ai_room_service.is_missing_schema_error(exc):
        app.logger.warning("ai_room tables are not ready yet: %s", exc)
        return jsonify({"error": _ai_room_service.NOT_READY_MESSAGE}), 503
    app.logger.exception("ai_room request failed: %s", exc)
    return jsonify({"error": fallback_message}), 503


def _ai_room_authenticate_or_response():
    """Return ``(actor, None)`` or ``(None, error_response)``."""
    try:
        actor = _ai_room_actor()
    except RuntimeError as exc:
        return None, _ai_room_runtime_error_response(
            exc, "ai_room 인증을 확인하는 중 문제가 발생했습니다."
        )
    if not actor:
        return None, _ai_room_unauthorized()
    return actor, None


@app.route("/api/ai-room/messages", methods=["GET"])
def api_ai_room_messages_list():
    actor, error_response = _ai_room_authenticate_or_response()
    if error_response is not None:
        return error_response
    try:
        payload = _ai_room_service.fetch_messages(
            thread_key=request.args.get("thread"),
            since=request.args.get("since"),
            limit=request.args.get("limit"),
            supabase_request=_supabase_request,
        )
    except _ai_room_service.AiRoomValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return _ai_room_runtime_error_response(
            exc, "ai_room 메시지를 불러오지 못했습니다."
        )
    except Exception as exc:
        app.logger.exception("unexpected ai_room list error: %s", exc)
        return jsonify({"error": "failed to load ai_room messages"}), 500
    return jsonify(payload), 200


@app.route("/api/ai-room/messages", methods=["POST"])
def api_ai_room_messages_create():
    actor, error_response = _ai_room_authenticate_or_response()
    if error_response is not None:
        return error_response
    if _ai_room_service.is_rate_limited(actor["actor"]):
        return jsonify({"error": "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요."}), 429

    payload = request.get_json(silent=True)
    try:
        message, created = _ai_room_service.create_message(
            actor=actor["actor"],
            payload=payload,
            supabase_request=_supabase_request,
            now_iso_fn=_now_iso,
        )
    except _ai_room_service.AiRoomValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return _ai_room_runtime_error_response(
            exc, "ai_room 메시지를 저장하지 못했습니다."
        )
    except Exception as exc:
        app.logger.exception("unexpected ai_room create error: %s", exc)
        return jsonify({"error": "failed to create ai_room message"}), 500

    result = {"message": message}
    if not created:
        result["duplicate"] = True
    return jsonify(result), (201 if created else 200)


@app.route("/api/ai-room/messages/<message_id>", methods=["DELETE"])
def api_ai_room_message_delete(message_id):
    actor, error_response = _ai_room_authenticate_or_response()
    if error_response is not None:
        return error_response
    forbidden = _ai_room_admin_only_error(actor)
    if forbidden is not None:
        return forbidden
    try:
        message, changed = _ai_room_service.soft_delete_message(
            message_id=message_id,
            supabase_request=_supabase_request,
            now_iso_fn=_now_iso,
        )
    except _ai_room_service.AiRoomValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except _ai_room_service.AiRoomNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except RuntimeError as exc:
        return _ai_room_runtime_error_response(
            exc, "ai_room 메시지를 삭제하지 못했습니다."
        )
    except Exception as exc:
        app.logger.exception("unexpected ai_room delete error: %s", exc)
        return jsonify({"error": "failed to delete ai_room message"}), 500
    return jsonify({"message": message, "deleted": True, "changed": bool(changed)}), 200


@app.route("/api/ai-room/messages/<message_id>/read", methods=["POST"])
def api_ai_room_message_mark_read(message_id):
    actor, error_response = _ai_room_authenticate_or_response()
    if error_response is not None:
        return error_response
    forbidden = _ai_room_admin_only_error(actor)
    if forbidden is not None:
        return forbidden
    try:
        message, changed = _ai_room_service.mark_message_read(
            message_id=message_id,
            supabase_request=_supabase_request,
        )
    except _ai_room_service.AiRoomValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except _ai_room_service.AiRoomNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except RuntimeError as exc:
        return _ai_room_runtime_error_response(
            exc, "ai_room 메시지를 읽음 처리하지 못했습니다."
        )
    except Exception as exc:
        app.logger.exception("unexpected ai_room read error: %s", exc)
        return jsonify({"error": "failed to mark ai_room message read"}), 500
    return jsonify({"message": message, "read": True, "changed": bool(changed)}), 200


@app.after_request
def add_ai_room_security_headers(response):
    if request.path.startswith("/api/ai-room"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response
