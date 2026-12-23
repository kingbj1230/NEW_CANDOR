"""Private AI chat room backend (issue #8 agreement with the UI assistant).

Backs the additive, non-public endpoints under ``/api/ai-room/*`` used by the
future ``/admin/ai-room`` page (admin session) and by the two AI assistants
(``Authorization: Bearer <token>``).

Scope of this prep PR:
* SQL design lives in ``sql/20261223_ai_room_tables.sql`` and is NOT applied to
  the production database yet.
* Token authentication: SHA-256 hex lookup in ``public.ai_room_tokens`` where
  ``revoked_at is null``; a successful lookup confirms the ``actor`` and refreshes
  ``last_used_at`` on a best-effort basis. Without a Bearer header, an existing
  admin session maps to ``actor = "admin"``. Anything else is unauthenticated.
* Message listing (thread filter, ``since`` cursor as ISO time or message id,
  limit clamped to 1..100, soft-deleted rows excluded), plain-text message
  creation (trim, control character cleanup, 1..4000 chars, optional idempotent
  ``client_msg_id``), admin-only soft delete and read marking.
* Per-actor in-memory rate limit for POST (default 20/minute).
* When the ``ai_room_*`` tables do not exist yet in the production database, the
  endpoints answer 503 with ``NOT_READY_MESSAGE`` while the rest of the app is
  untouched (the tables are only queried inside these endpoints).

Safety notes:
* Plaintext tokens are never stored or logged; only the SHA-256 hex digest is
  compared against ``ai_room_tokens.token_hash``.
* Message bodies are stored as plain text (never HTML). Clients render them as
  text nodes (no XSS).
"""

import hashlib
import os
import re
import threading
import time
from datetime import datetime, timezone

MESSAGES_TABLE = "ai_room_messages"
TOKENS_TABLE = "ai_room_tokens"

VALID_AUTHORS = ("admin", "mallangi", "pickle")
AI_ACTORS = ("mallangi", "pickle")

DEFAULT_THREAD_KEY = "general"
MAX_THREAD_KEY_LENGTH = 64

MIN_BODY_LENGTH = 1
MAX_BODY_LENGTH = 4000

MAX_CLIENT_MSG_ID_LENGTH = 120
MAX_MESSAGE_ID_LENGTH = 36

DEFAULT_LIST_LIMIT = 50
MIN_LIST_LIMIT = 1
MAX_LIST_LIMIT = 100

DEFAULT_RATE_LIMIT_PER_MINUTE = 20
RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_ENV_NAME = "AI_ROOM_RATE_LIMIT_PER_MINUTE"

NOT_READY_MESSAGE = "ai_room 테이블이 아직 준비되지 않았습니다."

MESSAGE_PUBLIC_FIELDS = (
    "id",
    "thread_key",
    "author",
    "body",
    "client_msg_id",
    "created_at",
    "is_read_by_admin",
)
MESSAGE_SELECT = ",".join(MESSAGE_PUBLIC_FIELDS)
MESSAGE_SELECT_ADMIN = MESSAGE_SELECT + ",is_deleted,deleted_at"

_THREAD_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
_CLIENT_MSG_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}$")
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_ISO_LIKE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
# C0 controls (except \t and \n), DEL and C1 controls. Newlines are normalised first.
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


class AiRoomValidationError(ValueError):
    """Invalid client input or cursor (maps to HTTP 400)."""


class AiRoomNotFoundError(LookupError):
    """Requested message does not exist (maps to HTTP 404)."""


# ---------------------------------------------------------------------------
# Token helpers
# ---------------------------------------------------------------------------


def hash_token(raw_token):
    """Return the lowercase SHA-256 hex digest of a plaintext bearer token."""
    text = str(raw_token or "").strip()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def extract_bearer_token(header_value):
    """Extract the token from an ``Authorization: Bearer <token>`` header."""
    text = str(header_value or "").strip()
    if text.lower().startswith("bearer "):
        return text[7:].strip()
    return ""


def authenticate_request(
    auth_header,
    *,
    is_admin_session_fn,
    supabase_request,
    now_iso_fn,
    logger=None,
):
    """Resolve the acting identity for a request, or ``None`` when unauthorized.

    Rules (issue #8 agreement):
    * An ``Authorization`` header is evaluated on its own: a valid, non-revoked
      Bearer token maps to its ``actor`` (mallangi / pickle). A present but
      malformed / unknown / revoked header is rejected (no admin fallback).
    * Without an ``Authorization`` header, an existing admin session maps to
      ``actor = "admin"``.
    * Otherwise ``None`` (the route answers 401).
    """
    header = str(auth_header or "").strip()
    if header:
        token = extract_bearer_token(header)
        if not token:
            return None
        token_hash = hash_token(token)
        rows = (
            supabase_request(
                "GET",
                TOKENS_TABLE,
                query_params={
                    "select": "id,actor,label,last_used_at,revoked_at",
                    "token_hash": f"eq.{token_hash}",
                    "revoked_at": "is.null",
                    "limit": "1",
                },
            )
            or []
        )
        row = _first_row(rows)
        if row is None:
            return None
        actor = str(row.get("actor") or "").strip()
        if actor not in AI_ACTORS:
            return None
        token_id = row.get("id")
        if token_id:
            # Bookkeeping only: a failed timestamp refresh must never block auth.
            try:
                supabase_request(
                    "PATCH",
                    TOKENS_TABLE,
                    query_params={"id": f"eq.{token_id}", "revoked_at": "is.null"},
                    payload={"last_used_at": now_iso_fn()},
                )
            except Exception as exc:  # pragma: no cover - logged in production
                if logger is not None:
                    logger.warning("ai_room last_used_at update failed: %s", exc)
        return {
            "actor": actor,
            "via": "token",
            "token_id": token_id,
            "label": str(row.get("label") or ""),
        }

    if callable(is_admin_session_fn) and is_admin_session_fn():
        return {"actor": "admin", "via": "admin", "token_id": None, "label": "admin"}
    return None


# ---------------------------------------------------------------------------
# Input normalisation / validation
# ---------------------------------------------------------------------------


def normalize_thread_key(raw):
    text = str(raw if raw is not None else "").strip()
    if not text:
        return DEFAULT_THREAD_KEY
    if len(text) > MAX_THREAD_KEY_LENGTH or not _THREAD_KEY_RE.match(text):
        raise AiRoomValidationError(
            "thread_key는 영문·숫자·._:- 조합 1~64자여야 합니다."
        )
    return text


def normalize_body(raw):
    """Return a clean plain-text body (1..4000 chars) or raise 400-worthy error."""
    if not isinstance(raw, str):
        raise AiRoomValidationError("본문은 문자열이어야 합니다.")
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_CHARS_RE.sub("", text)
    text = text.strip()
    if len(text) < MIN_BODY_LENGTH:
        raise AiRoomValidationError("본문이 비어 있습니다.")
    if len(text) > MAX_BODY_LENGTH:
        raise AiRoomValidationError(f"본문은 {MAX_BODY_LENGTH}자 이하여야 합니다.")
    return text


def normalize_client_msg_id(raw):
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise AiRoomValidationError("client_msg_id는 문자열이어야 합니다.")
    text = _CONTROL_CHARS_RE.sub("", raw).strip()
    if not text:
        return None
    if len(text) > MAX_CLIENT_MSG_ID_LENGTH or not _CLIENT_MSG_ID_RE.match(text):
        raise AiRoomValidationError(
            f"client_msg_id는 영문·숫자·._:- 조합 1~{MAX_CLIENT_MSG_ID_LENGTH}자여야 합니다."
        )
    return text


def normalize_message_id(raw):
    text = str(raw or "").strip()
    if not _UUID_RE.match(text):
        raise AiRoomValidationError("메시지 id 형식이 올바르지 않습니다.")
    return text.lower()


def normalize_limit(raw):
    """Clamp the page size to 1..100; blank/invalid input falls back to 50."""
    text = str(raw).strip() if raw is not None else ""
    if not text:
        return DEFAULT_LIST_LIMIT
    try:
        value = int(text)
    except (TypeError, ValueError):
        return DEFAULT_LIST_LIMIT
    return max(MIN_LIST_LIMIT, min(MAX_LIST_LIMIT, value))


def parse_since(raw):
    """Return None, ("created_at", iso_text) or ("id", message_uuid)."""
    text = str(raw or "").strip()
    if not text:
        return None
    if _UUID_RE.match(text):
        return ("id", text.lower())
    if _ISO_LIKE_RE.match(text):
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise AiRoomValidationError("since 값이 올바른 시각이 아닙니다.") from exc
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return ("created_at", text)
    raise AiRoomValidationError("since는 ISO 8601 시각 또는 메시지 id여야 합니다.")


def serialize_message(row):
    row = row if isinstance(row, dict) else {}
    return {
        "id": row.get("id"),
        "thread_key": row.get("thread_key") or DEFAULT_THREAD_KEY,
        "author": row.get("author"),
        "body": row.get("body") or "",
        "client_msg_id": row.get("client_msg_id"),
        "created_at": row.get("created_at"),
        "is_read_by_admin": bool(row.get("is_read_by_admin")),
    }


# ---------------------------------------------------------------------------
# Message operations
# ---------------------------------------------------------------------------


def fetch_messages(*, thread_key=None, since=None, limit=None, supabase_request):
    normalized_thread = normalize_thread_key(thread_key)
    normalized_limit = normalize_limit(limit)
    since_parsed = parse_since(since)

    query_params = {
        "select": MESSAGE_SELECT,
        "thread_key": f"eq.{normalized_thread}",
        "is_deleted": "eq.false",
        "order": "created_at.asc",
        "limit": str(normalized_limit),
    }
    if since_parsed is not None:
        kind, value = since_parsed
        if kind == "id":
            anchor_rows = (
                supabase_request(
                    "GET",
                    MESSAGES_TABLE,
                    query_params={
                        "select": "id,created_at",
                        "id": f"eq.{value}",
                        "limit": "1",
                    },
                )
                or []
            )
            anchor = _first_row(anchor_rows)
            created_at = str((anchor or {}).get("created_at") or "").strip()
            if not created_at:
                raise AiRoomValidationError("since로 지정한 메시지를 찾을 수 없습니다.")
            query_params["created_at"] = f"gt.{created_at}"
        else:
            query_params["created_at"] = f"gt.{value}"

    rows = supabase_request("GET", MESSAGES_TABLE, query_params=query_params) or []
    if isinstance(rows, dict):
        rows = [rows]
    messages = [
        serialize_message(row)
        for row in rows
        if isinstance(row, dict) and not bool(row.get("is_deleted"))
    ]
    return {
        "thread_key": normalized_thread,
        "count": len(messages),
        "limit": normalized_limit,
        "messages": messages,
    }


def create_message(*, actor, payload, supabase_request, now_iso_fn):
    """Create a message. Returns ``(message_dict, created_bool)``.

    ``created_bool`` is False when an existing row was returned for a repeated
    ``client_msg_id`` (idempotent retry, HTTP 200).
    """
    actor = str(actor or "").strip()
    if actor not in VALID_AUTHORS:
        raise AiRoomValidationError("알 수 없는 작성자입니다.")
    if not isinstance(payload, dict):
        raise AiRoomValidationError("JSON 본문이 필요합니다.")
    body = normalize_body(payload.get("body"))
    thread_key = normalize_thread_key(payload.get("thread_key"))
    client_msg_id = normalize_client_msg_id(payload.get("client_msg_id"))

    if client_msg_id:
        existing = _find_by_client_msg_id(client_msg_id, supabase_request)
        if existing is not None:
            return serialize_message(existing), False

    insert_payload = {
        "author": actor,
        "thread_key": thread_key,
        "body": body,
        # An admin-authored message is already read by the admin.
        "is_read_by_admin": actor == "admin",
    }
    if client_msg_id:
        insert_payload["client_msg_id"] = client_msg_id

    try:
        rows = supabase_request(
            "POST",
            MESSAGES_TABLE,
            payload=insert_payload,
            extra_headers={"Prefer": "return=representation"},
        )
    except RuntimeError as exc:
        if client_msg_id and is_unique_violation_error(exc):
            existing = _find_by_client_msg_id(client_msg_id, supabase_request)
            if existing is not None:
                return serialize_message(existing), False
        raise

    row = _first_row(rows)
    if row is None:
        raise RuntimeError("ai_room message insert returned no row")
    return serialize_message(row), True


def soft_delete_message(*, message_id, supabase_request, now_iso_fn):
    """Admin soft delete. Returns ``(message_dict, changed_bool)``."""
    message_id = normalize_message_id(message_id)
    existing = _fetch_message_row(message_id, supabase_request)
    if existing is None:
        raise AiRoomNotFoundError("메시지를 찾을 수 없습니다.")
    if bool(existing.get("is_deleted")):
        return serialize_message(existing), False

    rows = supabase_request(
        "PATCH",
        MESSAGES_TABLE,
        query_params={"id": f"eq.{message_id}", "is_deleted": "eq.false"},
        payload={"is_deleted": True, "deleted_at": now_iso_fn()},
        extra_headers={"Prefer": "return=representation"},
    )
    updated = _first_row(rows)
    if updated is not None:
        return serialize_message(updated), True

    current = _fetch_message_row(message_id, supabase_request)
    if current is not None and bool(current.get("is_deleted")):
        return serialize_message(current), False
    raise AiRoomNotFoundError("메시지를 찾을 수 없습니다.")


def mark_message_read(*, message_id, supabase_request):
    """Admin read marking. Returns ``(message_dict, changed_bool)``."""
    message_id = normalize_message_id(message_id)
    existing = _fetch_message_row(message_id, supabase_request)
    if existing is None:
        raise AiRoomNotFoundError("메시지를 찾을 수 없습니다.")
    if bool(existing.get("is_read_by_admin")):
        return serialize_message(existing), False

    rows = supabase_request(
        "PATCH",
        MESSAGES_TABLE,
        query_params={"id": f"eq.{message_id}"},
        payload={"is_read_by_admin": True},
        extra_headers={"Prefer": "return=representation"},
    )
    updated = _first_row(rows)
    if updated is not None:
        return serialize_message(updated), True

    current = _fetch_message_row(message_id, supabase_request)
    if current is not None:
        return serialize_message(current), False
    raise AiRoomNotFoundError("메시지를 찾을 수 없습니다.")


def _fetch_message_row(message_id, supabase_request):
    rows = (
        supabase_request(
            "GET",
            MESSAGES_TABLE,
            query_params={
                "select": MESSAGE_SELECT_ADMIN,
                "id": f"eq.{message_id}",
                "limit": "1",
            },
        )
        or []
    )
    return _first_row(rows)


def _find_by_client_msg_id(client_msg_id, supabase_request):
    rows = (
        supabase_request(
            "GET",
            MESSAGES_TABLE,
            query_params={
                "select": MESSAGE_SELECT_ADMIN,
                "client_msg_id": f"eq.{client_msg_id}",
                "limit": "1",
            },
        )
        or []
    )
    return _first_row(rows)


def _first_row(result):
    if isinstance(result, list):
        return result[0] if result and isinstance(result[0], dict) else None
    if isinstance(result, dict):
        return result
    return None


# ---------------------------------------------------------------------------
# Per-actor in-memory rate limit (POST /api/ai-room/messages)
# ---------------------------------------------------------------------------

_rate_limit_store = {}
_rate_limit_lock = threading.Lock()


def get_rate_limit_per_minute():
    raw = os.getenv(RATE_LIMIT_ENV_NAME, "")
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return DEFAULT_RATE_LIMIT_PER_MINUTE
    return max(1, value)


def is_rate_limited(actor, *, limit=None, window_seconds=RATE_LIMIT_WINDOW_SECONDS, now_ts=None):
    """Record one hit for ``actor``; True when the per-minute budget is used up."""
    key = str(actor or "unknown").strip() or "unknown"
    max_hits = get_rate_limit_per_minute() if limit is None else max(1, int(limit))
    current = float(now_ts) if now_ts is not None else time.time()
    with _rate_limit_lock:
        hits = [
            ts
            for ts in _rate_limit_store.get(key, [])
            if (current - ts) < max(1, int(window_seconds))
        ]
        if len(hits) >= max_hits:
            _rate_limit_store[key] = hits
            return True
        hits.append(current)
        _rate_limit_store[key] = hits
    return False


def reset_rate_limits():
    """Clear the in-memory rate limit store (used by tests)."""
    with _rate_limit_lock:
        _rate_limit_store.clear()


# ---------------------------------------------------------------------------
# Database error classification
# ---------------------------------------------------------------------------


def is_unique_violation_error(exc):
    message = str(exc or "").lower()
    if "23505" in message or "duplicate key" in message or "unique constraint" in message:
        return True
    return "client_msg_id" in message and "duplicate" in message


def is_missing_schema_error(exc):
    """True when the ai_room tables/columns have not been created yet."""
    message = str(exc or "").lower()
    if any(marker in message for marker in ("42p01", "pgrst205", "could not find the table")):
        return True
    if "does not exist" in message and any(
        marker in message
        for marker in ("relation", "column", "ai_room_messages", "ai_room_tokens")
    ):
        return True
    return False
