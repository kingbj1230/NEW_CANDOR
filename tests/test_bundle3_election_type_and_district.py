import os
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module
import routes.candidate as candidate_routes


SELECT_MISSING_DISTRICT_ERROR = (
    "Supabase request failed (400): "
    '{"code":"42703","message":"column candidate_elections.district does not exist"}'
)
WRITE_MISSING_DISTRICT_ERROR = (
    "Supabase request failed (400): "
    '{"code":"PGRST204","message":"Could not find the \'district\' column of '
    "'candidate_elections' in the schema cache\"}"
)


def _admin_session(client):
    with client.session_transaction() as sess:
        sess["user_id"] = "admin-1"
        sess["email"] = "admin@example.com"


def _login_session(client):
    with client.session_transaction() as sess:
        sess["user_id"] = "user-1"
        sess["email"] = "user@example.com"


class ElectionTitleFormatterTests(unittest.TestCase):
    def test_presidential_titles_are_unchanged(self):
        self.assertEqual(app_module._format_presidential_election_title("21"), "제21대 대통령 선거")
        self.assertEqual(app_module._format_presidential_election_title(21, "대통령"), "제21대 대통령 선거")
        self.assertEqual(app_module._format_presidential_election_title("22", "presidential"), "제22대 대통령 선거")

    def test_other_election_types_use_their_own_title(self):
        self.assertEqual(app_module._format_presidential_election_title("22", "국회의원"), "제22대 국회의원 선거")
        self.assertEqual(app_module._format_presidential_election_title(22, "국회의원"), "제22대 국회의원 선거")
        self.assertEqual(app_module._format_presidential_election_title("8", "지방선거"), "제8회 지방선거")
        self.assertEqual(app_module._format_presidential_election_title("3", "교육감"), "제3대 교육감 선거")

    def test_non_numeric_and_blank_titles_are_unchanged(self):
        self.assertEqual(app_module._format_presidential_election_title("2024 재보선", "국회의원"), "2024 재보선")
        self.assertEqual(app_module._format_presidential_election_title("", "국회의원"), "선거 정보 없음")

    def test_election_type_normalizer_allows_known_and_unknown_labels(self):
        self.assertEqual(app_module._normalize_election_type("국회의원"), "국회의원")
        self.assertEqual(app_module._normalize_election_type(" 지방선거 "), "지방선거")
        self.assertEqual(app_module._normalize_election_type("재보궐선거"), "재보궐선거")

    def test_election_type_normalizer_rejects_blank_and_non_strings(self):
        for invalid in ("", "   ", 22, ["국회의원"], {"type": "국회의원"}, True):
            with self.assertRaises(ValueError):
                app_module._normalize_election_type(invalid)


class ElectionTypeAdminApiTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()

    def _post_election(self, payload):
        _login_session(self.client)
        calls = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            calls.append((method, table, query_params, dict(payload) if isinstance(payload, dict) else payload))
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.post("/api/candidate-admin/elections", json=payload)
        inserts = [call for call in calls if call[0] == "POST" and call[1] == "elections"]
        return resp, inserts

    def test_create_election_defaults_to_president(self):
        resp, inserts = self._post_election({"title": 22, "election_date": "2024-04-10"})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(inserts[0][3]["election_type"], "대통령")

    def test_create_election_accepts_other_types(self):
        for election_type, title in (("국회의원", 22), ("지방선거", 8)):
            resp, inserts = self._post_election(
                {"title": title, "election_date": "2024-04-10", "election_type": election_type}
            )
            self.assertEqual(resp.status_code, 201)
            self.assertEqual(inserts[0][3]["election_type"], election_type)

    def test_create_election_rejects_blank_or_non_string_type(self):
        for bad in ("", "   ", 22, ["국회의원"]):
            resp, inserts = self._post_election(
                {"title": 22, "election_date": "2024-04-10", "election_type": bad}
            )
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(inserts, [])

    def _patch_election(self, payload):
        _admin_session(self.client)
        calls = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            calls.append((method, table, query_params, dict(payload) if isinstance(payload, dict) else payload))
            if method == "GET" and table == "elections":
                return [{"id": "e-1", "election_type": "국회의원", "title": 22, "election_date": "2024-04-10"}]
            return []

        with (
            patch.object(app_module, "_is_admin", return_value=True),
            patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request),
        ):
            resp = self.client.patch("/api/admin/elections/e-1", json=payload)
        patches = [call for call in calls if call[0] == "PATCH" and call[1] == "elections"]
        return resp, patches

    def test_patch_title_does_not_overwrite_election_type_with_president(self):
        resp, patches = self._patch_election({"title": 23})
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("election_type", patches[0][3])
        self.assertEqual(patches[0][3]["title"], 23)

    def test_patch_can_change_election_type(self):
        resp, patches = self._patch_election({"election_type": "지방선거"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(patches[0][3]["election_type"], "지방선거")

    def test_patch_rejects_blank_election_type(self):
        resp, patches = self._patch_election({"election_type": "  "})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(patches, [])


class DistrictOptionalColumnTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()
        with candidate_routes._DETAIL_TREE_POSTPROCESS_CACHE_LOCK:
            candidate_routes._DETAIL_TREE_POSTPROCESS_CACHE.clear()

    def test_admin_create_candidate_election_sends_district_when_present(self):
        _login_session(self.client)
        calls = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            calls.append((method, table, query_params, dict(payload) if isinstance(payload, dict) else payload))
            if method == "GET":
                return []
            if method == "POST" and table == "candidate_elections":
                return [{"id": "ce-1", **dict(payload or {})}]
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.post(
                "/api/candidate-admin/candidate-elections",
                json={
                    "candidate_id": "11111111-1111-4111-8111-111111111111",
                    "election_id": "e-1",
                    "party": "더불어민주당",
                    "result": "당선",
                    "candidate_number": 1,
                    "district": "인천 계양구 을",
                },
            )

        self.assertEqual(resp.status_code, 201)
        inserts = [call for call in calls if call[0] == "POST" and call[1] == "candidate_elections"]
        self.assertEqual(len(inserts), 1)
        self.assertEqual(inserts[0][3]["district"], "인천 계양구 을")

    def test_admin_create_candidate_election_omits_blank_district(self):
        _login_session(self.client)
        calls = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            calls.append((method, table, query_params, dict(payload) if isinstance(payload, dict) else payload))
            if method == "GET":
                return []
            if method == "POST" and table == "candidate_elections":
                return [{"id": "ce-1"}]
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.post(
                "/api/candidate-admin/candidate-elections",
                json={
                    "candidate_id": "11111111-1111-4111-8111-111111111111",
                    "election_id": "e-1",
                    "party": "개혁신당",
                    "result": "낙선",
                    "candidate_number": 2,
                    "district": "   ",
                },
            )

        self.assertEqual(resp.status_code, 201)
        inserts = [call for call in calls if call[0] == "POST" and call[1] == "candidate_elections"]
        self.assertNotIn("district", inserts[0][3])

    def test_admin_create_candidate_election_falls_back_when_district_column_missing(self):
        _login_session(self.client)
        calls = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            calls.append((method, table, query_params, dict(payload) if isinstance(payload, dict) else payload))
            if method == "GET":
                return []
            if method == "POST" and table == "candidate_elections":
                if "district" in (payload or {}):
                    raise RuntimeError(WRITE_MISSING_DISTRICT_ERROR)
                return [{"id": "ce-1"}]
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.post(
                "/api/candidate-admin/candidate-elections",
                json={
                    "candidate_id": "11111111-1111-4111-8111-111111111111",
                    "election_id": "e-1",
                    "party": "더불어민주당",
                    "result": "당선",
                    "candidate_number": 1,
                    "district": "인천 계양구 을",
                },
            )

        self.assertEqual(resp.status_code, 201)
        inserts = [call for call in calls if call[0] == "POST" and call[1] == "candidate_elections"]
        self.assertEqual(len(inserts), 2)
        self.assertEqual(inserts[0][3]["district"], "인천 계양구 을")
        self.assertNotIn("district", inserts[1][3])

    def test_admin_create_candidate_election_rejects_non_string_district(self):
        _login_session(self.client)
        calls = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            calls.append((method, table, query_params, dict(payload) if isinstance(payload, dict) else payload))
            return []

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.post(
                "/api/candidate-admin/candidate-elections",
                json={
                    "candidate_id": "11111111-1111-4111-8111-111111111111",
                    "election_id": "e-1",
                    "party": "더불어민주당",
                    "result": "당선",
                    "candidate_number": 1,
                    "district": 123,
                },
            )

        self.assertEqual(resp.status_code, 400)
        self.assertEqual([c for c in calls if c[0] == "POST"], [])

    def test_admin_list_candidate_elections_falls_back_without_district_column(self):
        _login_session(self.client)
        selects = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method != "GET" or table != "candidate_elections":
                return []
            select_text = str((query_params or {}).get("select") or "")
            selects.append(select_text)
            if "district" in select_text:
                raise RuntimeError(SELECT_MISSING_DISTRICT_ERROR)
            return [{"id": "ce-1", "candidate_id": "11111111-1111-4111-8111-111111111111", "election_id": "e-1", "party": "당", "result": "당선"}]

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.get("/api/candidate-admin/candidate-elections")

        self.assertEqual(resp.status_code, 200)
        rows = (resp.get_json() or {}).get("rows") or []
        self.assertEqual(rows[0]["id"], "ce-1")
        self.assertTrue(selects[0].find("district") >= 0)
        self.assertNotIn("district", selects[-1])

    def test_admin_list_candidate_elections_reads_district_when_column_exists(self):
        _login_session(self.client)
        selects = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method != "GET" or table != "candidate_elections":
                return []
            select_text = str((query_params or {}).get("select") or "")
            selects.append(select_text)
            if "district" not in select_text:
                raise AssertionError("district should be selected first when available")
            return [{"id": "ce-1", "candidate_id": "11111111-1111-4111-8111-111111111111", "election_id": "e-1", "district": "비례대표"}]

        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = self.client.get("/api/candidate-admin/candidate-elections")

        self.assertEqual(resp.status_code, 200)
        rows = (resp.get_json() or {}).get("rows") or []
        self.assertEqual(rows[0]["district"], "비례대표")
        self.assertEqual(len(selects), 1)

    def _patch_candidate_election(self, payload, *, district_column_exists):
        _admin_session(self.client)
        calls = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            calls.append((method, table, query_params, dict(payload) if isinstance(payload, dict) else payload))
            if table == "candidate_elections" and method == "GET":
                return [
                    {
                        "id": "ce-1",
                        "candidate_id": "11111111-1111-4111-8111-111111111111",
                        "election_id": "e-1",
                        "party": "국민의힘",
                        "result": "당선",
                        "is_elect": 1,
                        "candidate_number": 1,
                    }
                ]
            if table == "candidate_elections" and method == "PATCH":
                if not district_column_exists and "district" in (payload or {}):
                    raise RuntimeError(WRITE_MISSING_DISTRICT_ERROR)
                return []
            return []

        with (
            patch.object(app_module, "_is_admin", return_value=True),
            patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request),
        ):
            resp = self.client.patch(f"/api/admin/candidate-elections/ce-1", json=payload)
        patches = [c for c in calls if c[0] == "PATCH" and c[1] == "candidate_elections"]
        return resp, patches

    def test_admin_patch_candidate_election_updates_district(self):
        resp, patches = self._patch_candidate_election(
            {"district": "경기 성남시분당구 갑"}, district_column_exists=True
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(patches), 1)
        self.assertEqual(patches[0][3]["district"], "경기 성남시분당구 갑")

    def test_admin_patch_candidate_election_clears_district_with_null(self):
        resp, patches = self._patch_candidate_election({"district": None}, district_column_exists=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(patches[0][3]["district"])

    def test_admin_patch_candidate_election_falls_back_when_district_column_missing(self):
        resp, patches = self._patch_candidate_election(
            {"district": "비례대표"}, district_column_exists=False
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(patches), 2)
        self.assertEqual(patches[0][3]["district"], "비례대표")
        self.assertNotIn("district", patches[1][3])

    def test_admin_patch_candidate_election_without_district_keeps_old_payload(self):
        resp, patches = self._patch_candidate_election({"party": "새 정당"}, district_column_exists=False)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(patches), 1)
        self.assertNotIn("district", patches[0][3])
        self.assertEqual(patches[0][3]["party"], "새 정당")

    def test_admin_patch_candidate_election_rejects_non_string_district(self):
        resp, patches = self._patch_candidate_election({"district": 7}, district_column_exists=True)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(patches, [])


class PublicApiElectionGeneralizationTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._api_cache.clear()
        with candidate_routes._DETAIL_TREE_POSTPROCESS_CACHE_LOCK:
            candidate_routes._DETAIL_TREE_POSTPROCESS_CACHE.clear()

    def _fake_supabase(self, *, election, district_available):
        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            select_text = str((query_params or {}).get("select") or "")
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": "11111111-1111-4111-8111-111111111111", "name": "이재명", "image": None}]
            if table == "candidate_elections":
                if "district" in select_text and not district_available:
                    raise RuntimeError(SELECT_MISSING_DISTRICT_ERROR)
                row = {
                    "id": "ce-1",
                    "candidate_id": "11111111-1111-4111-8111-111111111111",
                    "election_id": "e-1",
                    "party": "더불어민주당",
                    "result": "당선",
                    "is_elect": 1,
                    "candidate_number": 1,
                    "created_at": "2026-01-01T00:00:00Z",
                }
                if "district" in select_text:
                    row["district"] = "인천 계양구 을"
                return [row]
            if table == "elections":
                return [dict(election)]
            if table == "terms":
                return []
            if table == "pledges":
                if "pledge_nodes" in select_text:
                    raise RuntimeError(
                        'Supabase request failed (400): {"code":"PGRST200","message":"Could not find a relationship in the schema cache"}'
                    )
                return [
                    {
                        "id": "p-1",
                        "candidate_election_id": "ce-1",
                        "sort_order": 1,
                        "title": "공약 1",
                        "category": "경제",
                        "status": "active",
                        "created_at": "2026-01-03T00:00:00Z",
                        "fulfillment_rate": 0,
                    }
                ]
            return []

        return fake_supabase_request

    def test_presidential_public_api_responses_stay_identical_without_district_column(self):
        election = {"id": "e-1", "election_type": "대통령", "title": 21, "election_date": "2025-06-03"}
        fake = self._fake_supabase(election=election, district_available=False)

        with patch.object(app_module, "_session_is_admin", return_value=False), patch.object(
            app_module, "_supabase_request", side_effect=fake
        ):
            overview = self.client.get("/api/progress-overview?limit=200")
            politicians = self.client.get("/api/politicians")
            promises = self.client.get("/api/promises")

        self.assertEqual(overview.status_code, 200)
        self.assertEqual(politicians.status_code, 200)
        self.assertEqual(promises.status_code, 200)

        overview_row = (overview.get_json() or {})["rows"][0]
        self.assertEqual(overview_row["election_title"], "제21대 대통령 선거")
        self.assertNotIn("district", overview_row)

        politician_row = (politicians.get_json() or {})["politicians"][0]
        self.assertEqual(politician_row["election_title"], "제21대 대통령 선거")
        self.assertNotIn("district", politician_row)

        promise_row = (promises.get_json() or {})["promises"][0]
        self.assertEqual(promise_row["election_title"], "제21대 대통령 선거")
        self.assertNotIn("district", promise_row)

    def test_general_election_public_apis_use_election_type_and_district(self):
        # 국회의원 is opt-in for the public: the switch opens the same
        # election_type/district fields that 대통령 uses.
        election = {"id": "e-1", "election_type": "국회의원", "title": 22, "election_date": "2024-04-10"}
        fake = self._fake_supabase(election=election, district_available=True)

        with patch.dict(os.environ, {"PUBLIC_ALLOWED_ELECTION_TYPES": "대통령,국회의원"}), patch.object(
            app_module, "_session_is_admin", return_value=False
        ), patch.object(app_module, "_supabase_request", side_effect=fake):
            overview = self.client.get("/api/progress-overview?limit=200&election_type=국회의원")
            filtered_out = self.client.get("/api/progress-overview?limit=200&election_type=대통령")
            politicians = self.client.get("/api/politicians")
            promises = self.client.get("/api/promises")

        self.assertEqual(overview.status_code, 200)
        self.assertEqual(filtered_out.status_code, 200)
        self.assertEqual(politicians.status_code, 200)
        self.assertEqual(promises.status_code, 200)

        overview_row = (overview.get_json() or {})["rows"][0]
        self.assertEqual(overview_row["election_type"], "국회의원")
        self.assertEqual(overview_row["election_title"], "제22대 국회의원 선거")
        self.assertEqual(overview_row["district"], "인천 계양구 을")
        self.assertEqual((filtered_out.get_json() or {})["total"], 0)

        politician_row = (politicians.get_json() or {})["politicians"][0]
        self.assertEqual(politician_row["election_title"], "제22대 국회의원 선거")
        self.assertEqual(politician_row["district"], "인천 계양구 을")

        promise_row = (promises.get_json() or {})["promises"][0]
        self.assertEqual(promise_row["election_title"], "제22대 국회의원 선거")
        self.assertEqual(promise_row["district"], "인천 계양구 을")

    def test_politician_detail_reads_district_and_general_election_title(self):
        detail_selects = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            select_text = str((query_params or {}).get("select") or "")
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": "11111111-1111-4111-8111-111111111111", "name": "이재명", "image": None, "birth_date": "1963-12-08"}]
            if table == "candidate_elections":
                detail_selects.append(select_text)
                if "district" not in select_text:
                    raise AssertionError("joined fast path should request district first")
                return [
                    {
                        "id": "ce-1",
                        "candidate_id": "11111111-1111-4111-8111-111111111111",
                        "election_id": "e-1",
                        "party": "더불어민주당",
                        "result": "당선",
                        "is_elect": 1,
                        "candidate_number": 1,
                        "district": "인천 계양구 을",
                        "created_at": "2026-01-01T00:00:00Z",
                        "election": {
                            "id": "e-1",
                            "election_type": "국회의원",
                            "title": "22",
                            "election_date": "2024-04-10",
                        },
                        "pledges": [],
                    }
                ]
            if table == "terms":
                return []
            return []

        with (
            patch.dict(os.environ, {"PUBLIC_ALLOWED_ELECTION_TYPES": "대통령,국회의원"}),
            patch.object(app_module, "_session_is_admin", return_value=False),
            patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request),
            patch.object(app_module, "_attach_pledge_tree_rows", side_effect=lambda rows: rows),
        ):
            resp = self.client.get("/api/politicians/11111111-1111-4111-8111-111111111111")

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json() or {}
        self.assertEqual(detail_selects[0].find("district") >= 0, True)
        self.assertEqual(payload["candidate"]["district"], "인천 계양구 을")
        section = payload["election_sections"][0]
        self.assertEqual(section["district"], "인천 계양구 을")
        self.assertEqual(section["election"]["title"], "제22대 국회의원 선거")
        self.assertEqual(payload["election_history"][0]["district"], "인천 계양구 을")

    def test_politician_detail_joined_path_falls_back_when_district_column_missing(self):
        detail_selects = []

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            select_text = str((query_params or {}).get("select") or "")
            if method != "GET":
                return []
            if table == "candidates":
                return [{"id": "11111111-1111-4111-8111-111111111111", "name": "이재명", "image": None}]
            if table == "candidate_elections":
                detail_selects.append(select_text)
                if "district" in select_text:
                    raise RuntimeError(SELECT_MISSING_DISTRICT_ERROR)
                return [
                    {
                        "id": "ce-1",
                        "candidate_id": "11111111-1111-4111-8111-111111111111",
                        "election_id": "e-1",
                        "party": "더불어민주당",
                        "result": "당선",
                        "is_elect": 1,
                        "candidate_number": 1,
                        "created_at": "2026-01-01T00:00:00Z",
                        "election": {
                            "id": "e-1",
                            "election_type": "대통령",
                            "title": "21",
                            "election_date": "2025-06-03",
                        },
                        "pledges": [],
                    }
                ]
            if table == "terms":
                return []
            return []

        with (
            patch.object(app_module, "_session_is_admin", return_value=False),
            patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request),
            patch.object(app_module, "_attach_pledge_tree_rows", side_effect=lambda rows: rows),
        ):
            resp = self.client.get("/api/politicians/11111111-1111-4111-8111-111111111111")

        self.assertEqual(resp.status_code, 200)
        self.assertIn("district", detail_selects[0])
        self.assertNotIn("district", detail_selects[1])
        payload = resp.get_json() or {}
        self.assertEqual(payload["candidate"]["election_title"], "제21대 대통령 선거")
        self.assertNotIn("district", payload["candidate"])
        self.assertNotIn("district", payload["election_sections"][0])


if __name__ == "__main__":
    unittest.main()
