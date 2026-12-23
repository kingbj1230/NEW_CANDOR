import os
import unittest
import uuid
from datetime import datetime, timezone
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
from services import ai_room_service as service


MALLANGI_TOKEN = "test-only-mallangi-token-not-real"
PICKLE_TOKEN = "test-only-pickle-token-not-real"


def _token_row(actor, raw_token, revoked_at=None):
    return {
        "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"ai-room-token-{actor}-{raw_token}")),
        "actor": actor,
        "label": f"{actor}-test",
        "token_hash": service.hash_token(raw_token),
        "created_at": "2026-12-23T09:00:00Z",
        "last_used_at": None,
        "revoked_at": revoked_at,
    }


def _build_tables():
    return {
        "ai_room_tokens": [
            _token_row("mallangi", MALLANGI_TOKEN),
            _token_row("pickle", PICKLE_TOKEN),
        ],
        "ai_room_messages": [],
    }


def _eq_match(value, target):
    if isinstance(value, bool):
        return str(value).lower() == target.lower()
    if value is None:
        return target.lower() == "null"
    return str(value) == target


class FakeSupabase:
    """Minimal PostgREST stand-in for the ai_room tables."""

    def __init__(self, tables=None, *, missing_tables=None):
        self.tables = {}
        for name, rows in (tables or {}).items():
            self.tables[name] = [dict(row) for row in rows]
        self.missing_tables = set(missing_tables or ())
        self.calls = []
        self._seq = 0

    def _next_timestamp(self):
        self._seq += 1
        return f"2026-12-23T10:{self._seq // 60:02d}:{self._seq % 60:02d}Z"

    def _filter(self, rows, params):
        matched = list(rows)
        for key, value in params.items():
            if key in {"select", "order", "limit", "offset"}:
                continue
            text = str(value)
            if text.startswith("eq."):
                target = text[3:]
                matched = [row for row in matched if _eq_match(row.get(key), target)]
            elif text == "is.null":
                matched = [row for row in matched if row.get(key) is None]
            elif text.startswith("gt."):
                target = text[3:]
                matched = [
                    row
                    for row in matched
                    if row.get(key) is not None and str(row.get(key)) > target
                ]
            else:
                raise AssertionError(f"unsupported filter: {key}={value}")
        return matched

    @staticmethod
    def _select(row, select_text):
        if not select_text or str(select_text).strip() == "*":
            return dict(row)
        keys = [part.strip() for part in str(select_text).split(",") if part.strip()]
        return {key: row.get(key) for key in keys}

    def request(self, method, table, query_params=None, payload=None, extra_headers=None):
        params = dict(query_params or {})
        method = str(method or "").upper()
        self.calls.append((method, table, params, payload))
        if table in self.missing_tables:
            raise RuntimeError(
                "Supabase request failed (404): "
                f'{{"code":"PGRST205","message":"Could not find the table \'public.{table}\' in the schema cache"}}'
            )
        rows = self.tables.setdefault(table, [])
        if method == "GET":
            matched = self._filter(rows, params)
            order_text = str(params.get("order") or "")
            if order_text:
                first = order_text.split(",")[0].strip()
                field = first.split(".")[0]
                descending = ".desc" in first
                matched.sort(key=lambda row: str(row.get(field) or ""), reverse=descending)
            try:
                limit = int(params.get("limit") or 1000)
            except (TypeError, ValueError):
                limit = 1000
            try:
                offset = int(params.get("offset") or 0)
            except (TypeError, ValueError):
                offset = 0
            return [
                self._select(row, params.get("select"))
                for row in matched[offset: offset + limit]
            ]
        if method == "POST":
            new_row = dict(payload or {})
            if table == "ai_room_messages":
                client_msg_id = new_row.get("client_msg_id")
                if client_msg_id:
                    for row in rows:
                        if row.get("client_msg_id") == client_msg_id:
                            raise RuntimeError(
                                "Supabase request failed (409): "
                                '{"code":"23505","message":"duplicate key value violates '
                                'unique constraint \\"ai_room_messages_client_msg_id_key\\""}'
                            )
                new_row.setdefault("id", str(uuid.uuid4()))
                new_row.setdefault("thread_key", "general")
                new_row.setdefault("created_at", self._next_timestamp())
                new_row.setdefault("is_read_by_admin", False)
                new_row.setdefault("is_deleted", False)
                new_row.setdefault("deleted_at", None)
                new_row.setdefault("client_msg_id", None)
            elif table == "ai_room_tokens":
                new_row.setdefault("id", str(uuid.uuid4()))
                new_row.setdefault("created_at", self._next_timestamp())
                new_row.setdefault("last_used_at", None)
                new_row.setdefault("revoked_at", None)
            rows.append(new_row)
            return [self._select(new_row, params.get("select"))]
        if method == "PATCH":
            matched = self._filter(rows, params)
            for row in matched:
                row.update(payload or {})
            return [self._select(row, params.get("select")) for row in matched]
        if method == "DELETE":
            matched = self._filter(rows, params)
            for row in matched:
                rows.remove(row)
            return []
        raise AssertionError(f"unsupported method: {method}")


class AiRoomServiceUnitTests(unittest.TestCase):
    def test_hash_token_is_sha256_hex_of_trimmed_token(self):
        self.assertEqual(
            service.hash_token("abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )
        self.assertEqual(service.hash_token("  abc  "), service.hash_token("abc"))
        self.assertEqual(len(service.hash_token("anything")), 64)

    def test_extract_bearer_token(self):
        self.assertEqual(service.extract_bearer_token("Bearer abc"), "abc")
        self.assertEqual(service.extract_bearer_token("bearer   abc  "), "abc")
        self.assertEqual(service.extract_bearer_token("Basic abc"), "")
        self.assertEqual(service.extract_bearer_token("Bearer "), "")
        self.assertEqual(service.extract_bearer_token(None), "")

    def test_normalize_thread_key(self):
        self.assertEqual(service.normalize_thread_key(None), "general")
        self.assertEqual(service.normalize_thread_key("   "), "general")
        self.assertEqual(service.normalize_thread_key(" planning-1 "), "planning-1")
        self.assertEqual(service.normalize_thread_key("a" * 64), "a" * 64)
        for bad in ("a" * 65, "bad key", "한글스레드", "-leading"):
            with self.assertRaises(service.AiRoomValidationError, msg=bad):
                service.normalize_thread_key(bad)

    def test_normalize_body(self):
        self.assertEqual(service.normalize_body("  안녕  "), "안녕")
        self.assertEqual(
            service.normalize_body("  안녕\x00\x07하세요\r\n\t반가워\x7f  "),
            "안녕하세요\n\t반가워",
        )
        self.assertEqual(service.normalize_body("가" * 4000), "가" * 4000)
        for bad in ("", "   \n\t ", "가" * 4001, None, 123, ["x"]):
            with self.assertRaises(service.AiRoomValidationError, msg=repr(bad)):
                service.normalize_body(bad)

    def test_normalize_client_msg_id(self):
        self.assertIsNone(service.normalize_client_msg_id(None))
        self.assertIsNone(service.normalize_client_msg_id("  "))
        self.assertEqual(service.normalize_client_msg_id(" retry-1 "), "retry-1")
        self.assertEqual(service.normalize_client_msg_id("a" * 120), "a" * 120)
        for bad in ("a" * 121, "has space", "한글", 123):
            with self.assertRaises(service.AiRoomValidationError, msg=repr(bad)):
                service.normalize_client_msg_id(bad)

    def test_normalize_limit(self):
        self.assertEqual(service.normalize_limit(None), 50)
        self.assertEqual(service.normalize_limit(""), 50)
        self.assertEqual(service.normalize_limit("abc"), 50)
        self.assertEqual(service.normalize_limit("1.5"), 50)
        self.assertEqual(service.normalize_limit("0"), 1)
        self.assertEqual(service.normalize_limit("-5"), 1)
        self.assertEqual(service.normalize_limit("1"), 1)
        self.assertEqual(service.normalize_limit("50"), 50)
        self.assertEqual(service.normalize_limit("100"), 100)
        self.assertEqual(service.normalize_limit("999"), 100)

    def test_parse_since(self):
        self.assertIsNone(service.parse_since(None))
        self.assertIsNone(service.parse_since("   "))
        self.assertEqual(
            service.parse_since("2026-12-23T10:00:00Z"),
            ("created_at", "2026-12-23T10:00:00Z"),
        )
        self.assertEqual(
            service.parse_since("2026-12-23 10:00:00+09:00"),
            ("created_at", "2026-12-23 10:00:00+09:00"),
        )
        msg_id = "3f1b0e0e-7d7a-4c55-9a9e-2b1f5f6a7b8c"
        self.assertEqual(service.parse_since(msg_id.upper()), ("id", msg_id))
        for bad in ("garbage", "2026-13-40T99:99", "123", "2026-12-23"):
            with self.assertRaises(service.AiRoomValidationError, msg=bad):
                service.parse_since(bad)

    def test_serialize_message_only_public_fields(self):
        row = {
            "id": "m-1",
            "thread_key": None,
            "author": "pickle",
            "body": "hi",
            "client_msg_id": None,
            "created_at": "2026-12-23T10:00:00Z",
            "is_read_by_admin": 0,
            "is_deleted": True,
            "deleted_at": "2026-12-23T11:00:00Z",
            "secret_column": "nope",
        }
        payload = service.serialize_message(row)
        self.assertEqual(
            set(payload.keys()),
            {
                "id",
                "thread_key",
                "author",
                "body",
                "client_msg_id",
                "created_at",
                "is_read_by_admin",
            },
        )
        self.assertEqual(payload["thread_key"], "general")
        self.assertFalse(payload["is_read_by_admin"])

    def test_error_classifiers(self):
        self.assertTrue(
            service.is_missing_schema_error(
                'Supabase request failed (404): {"code":"PGRST205",'
                '"message":"Could not find the table \'public.ai_room_messages\' in the schema cache"}'
            )
        )
        self.assertTrue(
            service.is_missing_schema_error(
                'Supabase request failed (400): '
                '{"code":"42P01","message":"relation \\"public.ai_room_messages\\" does not exist"}'
            )
        )
        self.assertFalse(
            service.is_missing_schema_error("Supabase request failed (network): timeout")
        )
        self.assertTrue(service.is_unique_violation_error("duplicate key value (23505)"))
        self.assertTrue(service.is_unique_violation_error("unique constraint violated"))
        self.assertFalse(service.is_unique_violation_error("network error"))

    def test_rate_limit_unit_window_expires(self):
        service.reset_rate_limits()
        self.addCleanup(service.reset_rate_limits)
        self.assertFalse(service.is_rate_limited("pickle", limit=2, now_ts=1000))
        self.assertFalse(service.is_rate_limited("pickle", limit=2, now_ts=1001))
        self.assertTrue(service.is_rate_limited("pickle", limit=2, now_ts=1002))
        # Another actor has its own bucket.
        self.assertFalse(service.is_rate_limited("mallangi", limit=2, now_ts=1002))
        # After the 60s window passes, the actor may post again.
        self.assertFalse(service.is_rate_limited("pickle", limit=2, now_ts=1061))

    def test_default_rate_limit_constant(self):
        os.environ.pop(service.RATE_LIMIT_ENV_NAME, None)
        self.assertEqual(service.get_rate_limit_per_minute(), 20)
        self.assertEqual(service.DEFAULT_RATE_LIMIT_PER_MINUTE, 20)
        with patch.dict(os.environ, {service.RATE_LIMIT_ENV_NAME: "5"}):
            self.assertEqual(service.get_rate_limit_per_minute(), 5)
        with patch.dict(os.environ, {service.RATE_LIMIT_ENV_NAME: "nonsense"}):
            self.assertEqual(service.get_rate_limit_per_minute(), 20)


class AiRoomApiTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        service.reset_rate_limits()
        os.environ.pop(service.RATE_LIMIT_ENV_NAME, None)
        app_module._api_cache.clear()
        self.fake = FakeSupabase(_build_tables())

    def tearDown(self):
        service.reset_rate_limits()
        os.environ.pop(service.RATE_LIMIT_ENV_NAME, None)

    # -- helpers -----------------------------------------------------------

    def _open(self, method, url, fake=None, *, headers=None, json=None):
        fake = fake if fake is not None else self.fake
        with patch.object(app_module, "_supabase_request", side_effect=fake.request):
            return self.client.open(url, method=method, headers=headers or {}, json=json)

    @staticmethod
    def _bearer(token):
        return {"Authorization": f"Bearer {token}"}

    def _login_admin(self):
        now_ts = int(datetime.now(timezone.utc).timestamp())
        with self.client.session_transaction() as sess:
            sess["user_id"] = "admin-user-1"
            sess["email"] = "admin@example.com"
            sess["is_admin"] = True
            sess["is_admin_checked_at"] = now_ts
            sess["is_admin_uid"] = "admin-user-1"
            sess["last_activity_ts"] = now_ts

    def _create(self, token, body, *, thread_key=None, client_msg_id=None):
        payload = {"body": body}
        if thread_key is not None:
            payload["thread_key"] = thread_key
        if client_msg_id is not None:
            payload["client_msg_id"] = client_msg_id
        return self._open(
            "POST", "/api/ai-room/messages", headers=self._bearer(token), json=payload
        )

    @staticmethod
    def _assert_private_headers(resp):
        cache_control = resp.headers.get("Cache-Control", "")
        assert "no-store" in cache_control, cache_control
        assert resp.headers.get("X-Robots-Tag") == "noindex, nofollow"

    # -- authentication ----------------------------------------------------

    def test_unauthenticated_requests_return_401(self):
        msg_id = str(uuid.uuid4())
        cases = [
            ("GET", "/api/ai-room/messages", None),
            ("POST", "/api/ai-room/messages", {"body": "hi"}),
            ("DELETE", f"/api/ai-room/messages/{msg_id}", None),
            ("POST", f"/api/ai-room/messages/{msg_id}/read", None),
        ]
        for method, url, body in cases:
            resp = self._open(method, url, json=body)
            self.assertEqual(resp.status_code, 401, (method, url))
            payload = resp.get_json() or {}
            self.assertIn("인증", payload.get("error", ""))
            self._assert_private_headers(resp)
        self.assertEqual(self.fake.tables["ai_room_messages"], [])
        # No token lookup happens without an Authorization header.
        self.assertEqual(
            [call for call in self.fake.calls if call[1] == "ai_room_tokens"], []
        )

    def test_bad_and_revoked_tokens_return_401(self):
        revoked_fake = FakeSupabase(
            {
                "ai_room_tokens": [
                    _token_row("mallangi", MALLANGI_TOKEN, revoked_at="2026-12-23T09:30:00Z"),
                    _token_row("pickle", PICKLE_TOKEN),
                ],
                "ai_room_messages": [],
            }
        )
        for header in (
            self._bearer("unknown-token"),
            self._bearer(MALLANGI_TOKEN),  # revoked
            {"Authorization": "Basic MALLANGI_TOKEN"},
            {"Authorization": "Bearer "},
            {"Authorization": "Bearer"},
        ):
            resp = self._open("GET", "/api/ai-room/messages", revoked_fake, headers=header)
            self.assertEqual(resp.status_code, 401, header)
            self._assert_private_headers(resp)

        # A revoked/invalid Bearer header must not fall back to the admin session.
        self._login_admin()
        resp = self._open(
            "GET", "/api/ai-room/messages", revoked_fake, headers=self._bearer(MALLANGI_TOKEN)
        )
        self.assertEqual(resp.status_code, 401)
        # Failed lookups never refresh last_used_at.
        revoked_row = revoked_fake.tables["ai_room_tokens"][0]
        self.assertIsNone(revoked_row.get("last_used_at"))

    def test_valid_token_can_list_and_post(self):
        resp = self._open("GET", "/api/ai-room/messages", headers=self._bearer(PICKLE_TOKEN))
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertEqual(payload.get("thread_key"), "general")
        self.assertEqual(payload.get("count"), 0)
        self.assertEqual(payload.get("limit"), 50)
        self.assertEqual(payload.get("messages"), [])
        self._assert_private_headers(resp)

        created = self._create(PICKLE_TOKEN, "  안녕 범준님, 피클이야  ")
        self.assertEqual(created.status_code, 201)
        message = (created.get_json() or {}).get("message") or {}
        self.assertEqual(message.get("author"), "pickle")
        self.assertEqual(message.get("body"), "안녕 범준님, 피클이야")
        self.assertEqual(message.get("thread_key"), "general")
        self.assertIsNone(message.get("client_msg_id"))
        self.assertFalse(message.get("is_read_by_admin"))
        self.assertTrue(message.get("id"))
        self.assertTrue(message.get("created_at"))
        self._assert_private_headers(created)

        listed = self._open("GET", "/api/ai-room/messages", headers=self._bearer(PICKLE_TOKEN))
        self.assertEqual(listed.status_code, 200)
        self.assertEqual((listed.get_json() or {}).get("count"), 1)
        self.assertEqual(
            (listed.get_json() or {}).get("messages", [])[0].get("id"), message.get("id")
        )

        # The acting token's last_used_at is refreshed; the other token's is not.
        pickle_row = [
            row
            for row in self.fake.tables["ai_room_tokens"]
            if row["actor"] == "pickle"
        ][0]
        mallangi_row = [
            row
            for row in self.fake.tables["ai_room_tokens"]
            if row["actor"] == "mallangi"
        ][0]
        self.assertIsNotNone(pickle_row.get("last_used_at"))
        self.assertIsNone(mallangi_row.get("last_used_at"))

        # Only the SHA-256 hex hash is stored — never the plaintext token.
        self.assertNotIn(PICKLE_TOKEN, str(self.fake.tables["ai_room_tokens"]))
        self.assertEqual(len(pickle_row["token_hash"]), 64)

        # Optional thread_key is honoured and author mirrors the token actor.
        other = self._create(MALLANGI_TOKEN, "말랑이도 왔어!", thread_key="planning-1")
        self.assertEqual(other.status_code, 201)
        other_message = (other.get_json() or {}).get("message") or {}
        self.assertEqual(other_message.get("author"), "mallangi")
        self.assertEqual(other_message.get("thread_key"), "planning-1")

    def test_bearer_token_takes_precedence_over_admin_session(self):
        self._login_admin()
        resp = self._create(PICKLE_TOKEN, "토큰이 세션보다 우선")
        self.assertEqual(resp.status_code, 201)
        message = (resp.get_json() or {}).get("message") or {}
        self.assertEqual(message.get("author"), "pickle")
        self.assertFalse(message.get("is_read_by_admin"))

    def test_admin_session_can_list_and_post(self):
        self._login_admin()
        created = self._open(
            "POST", "/api/ai-room/messages", json={"body": "관리자 메시지"}
        )
        self.assertEqual(created.status_code, 201)
        message = (created.get_json() or {}).get("message") or {}
        self.assertEqual(message.get("author"), "admin")
        self.assertTrue(message.get("is_read_by_admin"))
        self._assert_private_headers(created)

        listed = self._open("GET", "/api/ai-room/messages")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual((listed.get_json() or {}).get("count"), 1)

    # -- validation / idempotency -----------------------------------------

    def test_client_msg_id_is_idempotent(self):
        first = self._create(PICKLE_TOKEN, "같은 메시지", client_msg_id="retry-1")
        self.assertEqual(first.status_code, 201)
        first_message = (first.get_json() or {}).get("message") or {}
        self.assertEqual(first_message.get("client_msg_id"), "retry-1")
        self.assertNotIn("duplicate", first.get_json() or {})

        second = self._create(PICKLE_TOKEN, "같은 메시지", client_msg_id="retry-1")
        self.assertEqual(second.status_code, 200)
        second_payload = second.get_json() or {}
        self.assertTrue(second_payload.get("duplicate"))
        self.assertEqual(
            (second_payload.get("message") or {}).get("id"), first_message.get("id")
        )
        self.assertEqual(len(self.fake.tables["ai_room_messages"]), 1)

    def test_body_validation_and_control_character_cleanup(self):
        for payload in (
            {},
            {"body": ""},
            {"body": "   \n\t  "},
            {"body": "가" * 4001},
            {"body": 123},
            {"body": ["x"]},
        ):
            resp = self._open(
                "POST", "/api/ai-room/messages", headers=self._bearer(PICKLE_TOKEN), json=payload
            )
            self.assertEqual(resp.status_code, 400, payload)
            self._assert_private_headers(resp)
        self.assertEqual(self.fake.tables["ai_room_messages"], [])

        bad_json = self._open(
            "POST",
            "/api/ai-room/messages",
            headers={
                **self._bearer(PICKLE_TOKEN),
                "Content-Type": "application/json",
            },
        )
        self.assertEqual(bad_json.status_code, 400)

        bad_client_id = self._create(
            PICKLE_TOKEN, "본문", client_msg_id="has space"
        )
        self.assertEqual(bad_client_id.status_code, 400)

        exact = self._create(PICKLE_TOKEN, "가" * 4000)
        self.assertEqual(exact.status_code, 201)
        self.assertEqual(len((exact.get_json() or {})["message"]["body"]), 4000)

        cleaned = self._create(PICKLE_TOKEN, "  안녕\x00\x07하세요\r\n\t반가워\x7f  ")
        self.assertEqual(cleaned.status_code, 201)
        self.assertEqual(
            (cleaned.get_json() or {})["message"]["body"], "안녕하세요\n\t반가워"
        )

    def test_thread_filter_and_limit_clamping(self):
        self.assertEqual(self._create(PICKLE_TOKEN, "g1").status_code, 201)
        self.assertEqual(self._create(PICKLE_TOKEN, "g2").status_code, 201)
        self.assertEqual(
            self._create(PICKLE_TOKEN, "p1", thread_key="planning").status_code, 201
        )

        planning = self._open(
            "GET", "/api/ai-room/messages?thread=planning", headers=self._bearer(PICKLE_TOKEN)
        )
        self.assertEqual(planning.status_code, 200)
        planning_payload = planning.get_json() or {}
        self.assertEqual(planning_payload.get("thread_key"), "planning")
        self.assertEqual(
            [m.get("body") for m in planning_payload.get("messages") or []], ["p1"]
        )

        general = self._open("GET", "/api/ai-room/messages", headers=self._bearer(PICKLE_TOKEN))
        self.assertEqual(
            [m.get("body") for m in (general.get_json() or {}).get("messages") or []],
            ["g1", "g2"],
        )

        for raw_limit, expected_limit, expected_count in (
            ("?limit=999", 100, 2),
            ("?limit=0", 1, 1),
            ("?limit=-5", 1, 1),
            ("?limit=abc", 50, 2),
            ("?limit=1.5", 50, 2),
        ):
            resp = self._open(
                "GET",
                "/api/ai-room/messages" + raw_limit,
                headers=self._bearer(PICKLE_TOKEN),
            )
            self.assertEqual(resp.status_code, 200, raw_limit)
            payload = resp.get_json() or {}
            self.assertEqual(payload.get("limit"), expected_limit, raw_limit)
            self.assertEqual(len(payload.get("messages") or []), expected_count, raw_limit)

        bad_thread = self._open(
            "GET", "/api/ai-room/messages?thread=bad!key", headers=self._bearer(PICKLE_TOKEN)
        )
        self.assertEqual(bad_thread.status_code, 400)

    def test_since_cursor_accepts_iso_or_message_id(self):
        ids = []
        created = []
        for body in ("first", "second", "third"):
            resp = self._create(PICKLE_TOKEN, body)
            self.assertEqual(resp.status_code, 201)
            message = (resp.get_json() or {})["message"]
            ids.append(message["id"])
            created.append(message["created_at"])

        by_iso = self._open(
            "GET",
            "/api/ai-room/messages?since=" + created[0],
            headers=self._bearer(PICKLE_TOKEN),
        )
        self.assertEqual(by_iso.status_code, 200)
        self.assertEqual(
            [m.get("body") for m in (by_iso.get_json() or {}).get("messages") or []],
            ["second", "third"],
        )

        by_id = self._open(
            "GET",
            f"/api/ai-room/messages?since={ids[0]}",
            headers=self._bearer(PICKLE_TOKEN),
        )
        self.assertEqual(by_id.status_code, 200)
        self.assertEqual(
            [m.get("body") for m in (by_id.get_json() or {}).get("messages") or []],
            ["second", "third"],
        )

        for bad_since in ("garbage", str(uuid.uuid4())):
            bad = self._open(
                "GET",
                f"/api/ai-room/messages?since={bad_since}",
                headers=self._bearer(PICKLE_TOKEN),
            )
            self.assertEqual(bad.status_code, 400, bad_since)

    # -- rate limit --------------------------------------------------------

    def test_rate_limit_20_per_minute_per_actor_returns_429(self):
        for idx in range(20):
            resp = self._create(PICKLE_TOKEN, f"msg-{idx}")
            self.assertEqual(resp.status_code, 201, idx)

        limited = self._create(PICKLE_TOKEN, "one too many")
        self.assertEqual(limited.status_code, 429)
        self.assertIn("요청이 너무 많습니다", (limited.get_json() or {}).get("error", ""))
        self._assert_private_headers(limited)
        self.assertEqual(len(self.fake.tables["ai_room_messages"]), 20)

        # Another actor still has its own full budget.
        self._login_admin()
        admin_post = self._open(
            "POST", "/api/ai-room/messages", json={"body": "관리자는 아직 여유"}
        )
        self.assertEqual(admin_post.status_code, 201)

    # -- delete / read (admin only) ---------------------------------------

    def test_ai_token_cannot_delete_or_mark_read(self):
        created = self._create(PICKLE_TOKEN, "삭제하지 못할 메시지")
        message_id = (created.get_json() or {})["message"]["id"]

        for token in (PICKLE_TOKEN, MALLANGI_TOKEN):
            deleted = self._open(
                "DELETE",
                f"/api/ai-room/messages/{message_id}",
                headers=self._bearer(token),
            )
            self.assertEqual(deleted.status_code, 403)
            self._assert_private_headers(deleted)

            read = self._open(
                "POST",
                f"/api/ai-room/messages/{message_id}/read",
                headers=self._bearer(token),
            )
            self.assertEqual(read.status_code, 403)

        # Even with an admin session, a Bearer token acts as the AI (403).
        self._login_admin()
        deleted_with_session = self._open(
            "DELETE",
            f"/api/ai-room/messages/{message_id}",
            headers=self._bearer(PICKLE_TOKEN),
        )
        self.assertEqual(deleted_with_session.status_code, 403)

        row = self.fake.tables["ai_room_messages"][0]
        self.assertFalse(row.get("is_deleted"))
        self.assertIsNone(row.get("deleted_at"))
        self.assertFalse(row.get("is_read_by_admin"))

    def test_admin_soft_delete_hides_message_from_list(self):
        first = (self._create(PICKLE_TOKEN, "남길 메시지").get_json() or {})["message"]
        second = (self._create(PICKLE_TOKEN, "지울 메시지").get_json() or {})["message"]
        self._login_admin()

        resp = self._open("DELETE", f"/api/ai-room/messages/{second['id']}")
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertTrue(payload.get("deleted"))
        self.assertTrue(payload.get("changed"))
        self.assertEqual((payload.get("message") or {}).get("id"), second["id"])
        self._assert_private_headers(resp)

        row = [
            item
            for item in self.fake.tables["ai_room_messages"]
            if item["id"] == second["id"]
        ][0]
        self.assertTrue(row.get("is_deleted"))
        self.assertIsNotNone(row.get("deleted_at"))

        listed = self._open("GET", "/api/ai-room/messages")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(
            [m.get("id") for m in (listed.get_json() or {}).get("messages") or []],
            [first["id"]],
        )

        # Soft-deleted rows are also hidden from AI tokens.
        token_list = self._open(
            "GET", "/api/ai-room/messages", headers=self._bearer(PICKLE_TOKEN)
        )
        self.assertEqual(
            [m.get("id") for m in (token_list.get_json() or {}).get("messages") or []],
            [first["id"]],
        )

        again = self._open("DELETE", f"/api/ai-room/messages/{second['id']}")
        self.assertEqual(again.status_code, 200)
        self.assertFalse((again.get_json() or {}).get("changed"))

        missing = self._open("DELETE", f"/api/ai-room/messages/{uuid.uuid4()}")
        self.assertEqual(missing.status_code, 404)

        invalid = self._open("DELETE", "/api/ai-room/messages/not-a-uuid")
        self.assertEqual(invalid.status_code, 400)

    def test_admin_mark_read(self):
        message = (self._create(PICKLE_TOKEN, "읽어야 할 메시지").get_json() or {})["message"]
        self._login_admin()

        resp = self._open("POST", f"/api/ai-room/messages/{message['id']}/read")
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertTrue(payload.get("read"))
        self.assertTrue(payload.get("changed"))
        self.assertTrue((payload.get("message") or {}).get("is_read_by_admin"))
        self._assert_private_headers(resp)

        row = self.fake.tables["ai_room_messages"][0]
        self.assertTrue(row.get("is_read_by_admin"))

        listed = self._open("GET", "/api/ai-room/messages")
        self.assertTrue((listed.get_json() or {})["messages"][0]["is_read_by_admin"])

        again = self._open("POST", f"/api/ai-room/messages/{message['id']}/read")
        self.assertEqual(again.status_code, 200)
        self.assertFalse((again.get_json() or {}).get("changed"))

        missing = self._open("POST", f"/api/ai-room/messages/{uuid.uuid4()}/read")
        self.assertEqual(missing.status_code, 404)

        invalid = self._open("POST", "/api/ai-room/messages/not-a-uuid/read")
        self.assertEqual(invalid.status_code, 400)

    # -- security headers --------------------------------------------------

    def test_security_headers_on_all_ai_room_responses(self):
        ok_get = self._open("GET", "/api/ai-room/messages", headers=self._bearer(PICKLE_TOKEN))
        ok_post = self._create(PICKLE_TOKEN, "헤더 확인")
        bad_request = self._create(PICKLE_TOKEN, "   ")
        message_id = (ok_post.get_json() or {})["message"]["id"]
        forbidden = self._open(
            "DELETE", f"/api/ai-room/messages/{message_id}", headers=self._bearer(PICKLE_TOKEN)
        )
        self._login_admin()
        not_found = self._open("DELETE", f"/api/ai-room/messages/{uuid.uuid4()}")
        for _ in range(20):
            self._create(PICKLE_TOKEN, "rate fill")
        rate_limited = self._create(PICKLE_TOKEN, "over")
        missing_fake = FakeSupabase({}, missing_tables={"ai_room_messages", "ai_room_tokens"})
        not_ready = self._open(
            "GET", "/api/ai-room/messages", missing_fake, headers=self._bearer(PICKLE_TOKEN)
        )
        unauthorized = self._open("GET", "/api/ai-room/messages", missing_fake)

        for resp in (
            ok_get,
            ok_post,
            bad_request,
            forbidden,
            not_found,
            rate_limited,
            not_ready,
            unauthorized,
        ):
            self._assert_private_headers(resp)

        # Non ai-room paths must not receive the ai-room header.
        other = self._open("GET", "/auth/session")
        self.assertEqual(other.status_code, 200)
        self.assertIsNone(other.headers.get("X-Robots-Tag"))
        self.assertNotIn("noindex, nofollow", other.headers.get("X-Robots-Tag", ""))

    # -- unapplied DB / 503 fallback --------------------------------------

    def test_missing_tables_return_503_fallback(self):
        missing_fake = FakeSupabase(
            {}, missing_tables={"ai_room_messages", "ai_room_tokens"}
        )

        # Bearer token path: token lookup itself hits the missing table.
        for method, url, body in (
            ("GET", "/api/ai-room/messages", None),
            ("POST", "/api/ai-room/messages", {"body": "테이블 없을 때"}),
        ):
            resp = self._open(
                method, url, missing_fake, headers=self._bearer(PICKLE_TOKEN), json=body
            )
            self.assertEqual(resp.status_code, 503, (method, url))
            self.assertEqual(
                (resp.get_json() or {}).get("error"), service.NOT_READY_MESSAGE
            )
            self._assert_private_headers(resp)

        # Admin session path: session check needs no table, message table missing.
        self._login_admin()
        admin_get = self._open("GET", "/api/ai-room/messages", missing_fake)
        self.assertEqual(admin_get.status_code, 503)
        self.assertEqual(
            (admin_get.get_json() or {}).get("error"), service.NOT_READY_MESSAGE
        )
        admin_post = self._open(
            "POST", "/api/ai-room/messages", missing_fake, json={"body": "테이블 없을 때"}
        )
        self.assertEqual(admin_post.status_code, 503)
        self.assertEqual(
            (admin_post.get_json() or {}).get("error"), service.NOT_READY_MESSAGE
        )
        admin_delete = self._open(
            "DELETE", f"/api/ai-room/messages/{uuid.uuid4()}", missing_fake
        )
        self.assertEqual(admin_delete.status_code, 503)
        self.assertEqual(
            (admin_delete.get_json() or {}).get("error"), service.NOT_READY_MESSAGE
        )

        # Missing table must not affect app boot or existing public endpoints.
        session_resp = self._open("GET", "/auth/session", missing_fake)
        self.assertEqual(session_resp.status_code, 200)
        recent = self._open("GET", "/api/recent-evaluations?limit=3", missing_fake)
        self.assertEqual(recent.status_code, 200)
        self.assertEqual((recent.get_json() or {}).get("items"), [])

    def test_admin_session_works_when_only_token_table_is_missing(self):
        partial_fake = FakeSupabase(
            {"ai_room_messages": []}, missing_tables={"ai_room_tokens"}
        )
        # Bearer auth cannot verify without the token table -> 503.
        token_resp = self._open(
            "GET", "/api/ai-room/messages", partial_fake, headers=self._bearer(PICKLE_TOKEN)
        )
        self.assertEqual(token_resp.status_code, 503)
        self.assertEqual(
            (token_resp.get_json() or {}).get("error"), service.NOT_READY_MESSAGE
        )

        self._login_admin()
        created = self._open(
            "POST", "/api/ai-room/messages", partial_fake, json={"body": "관리자만 가능"}
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(
            ((created.get_json() or {}).get("message") or {}).get("author"), "admin"
        )


if __name__ == "__main__":
    unittest.main()
