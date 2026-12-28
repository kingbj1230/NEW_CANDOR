import io
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import app as app_module


REPO_ROOT = Path(__file__).resolve().parents[1]
REPORT_TYPE_REPORT = "신고"
REPORT_TYPE_OPINION = "의견"
STATUS_RECEIVED = "접수"
STATUS_REVIEWING = "검토중"
STATUS_RESOLVED = "처리완료"
STATUS_REJECTED = "반려"


class ReportFeatureKoreanTests(unittest.TestCase):
    """신고 기능이 깨진 한글(mojibake) 없이 정상 UTF-8로 동작하는지 검증한다."""

    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._rate_limit_store.clear()

    def _login(self, uid="u-1", email="u1@example.com"):
        with self.client.session_transaction() as sess:
            sess["user_id"] = uid
            sess["email"] = email

    def _fake_supabase(self, calls, *, candidates=None, pledges=None, duplicates=None, report_row=None, patch_pledges_note=None):
        def fake(method, table, query_params=None, payload=None, extra_headers=None):
            calls.append((method, table, dict(query_params or {}), payload))
            if method == "GET" and table == "candidates":
                return candidates if candidates is not None else [{"id": "c-1"}]
            if method == "GET" and table == "pledges":
                if (query_params or {}).get("select") == "id":
                    return pledges if pledges is not None else [{"id": "p-1"}]
                return pledges if pledges is not None else [{"id": "p-1", "title": "공약 제목", "status": "active"}]
            if method == "GET" and table == "reports":
                if report_row is not None:
                    return [report_row]
                return duplicates if duplicates is not None else []
            if method == "POST" and table == "reports":
                return {"id": "r-1"}
            if method == "PATCH" and table == "reports":
                return {"ok": True}
            if method == "PATCH" and table == "pledges":
                return {"ok": True}
            return []

        return fake

    # ---- POST /api/report -------------------------------------------------

    def test_report_create_stores_received_status_and_sin_go_type(self):
        self._login()
        calls = []
        with patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls)):
            resp = self.client.post(
                "/api/report",
                json={
                    "candidate_id": "c-1",
                    "reason": "부적합한 내용",
                    "report_type": REPORT_TYPE_REPORT,
                    "reason_category": "콘텐츠 신고",
                    "target_url": "https://www.candora.kr/politicians/c-1",
                },
            )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json(), {"ok": True, "status": STATUS_RECEIVED})
        post_calls = [c for c in calls if c[0] == "POST" and c[1] == "reports"]
        self.assertEqual(len(post_calls), 1)
        payload = post_calls[0][3]
        self.assertEqual(payload["status"], STATUS_RECEIVED)
        self.assertEqual(payload["report_type"], REPORT_TYPE_REPORT)
        self.assertEqual(payload["user_id"], "u-1")
        self.assertEqual(payload["candidate_id"], "c-1")
        dup_calls = [c for c in calls if c[0] == "GET" and c[1] == "reports"]
        self.assertEqual(dup_calls[0][2]["report_type"], "eq." + REPORT_TYPE_REPORT)
        self.assertEqual(dup_calls[0][2]["user_id"], "eq.u-1")
        self.assertEqual(dup_calls[0][2]["candidate_id"], "eq.c-1")

    def test_report_default_type_and_status_are_korean(self):
        self._login()
        calls = []
        with patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls)):
            resp = self.client.post("/api/report", json={"pledge_id": "p-1", "reason": "근거 부족"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json(), {"ok": True, "status": STATUS_RECEIVED})
        payload = [c for c in calls if c[0] == "POST" and c[1] == "reports"][0][3]
        self.assertEqual(payload["report_type"], REPORT_TYPE_REPORT)
        self.assertEqual(payload["status"], STATUS_RECEIVED)

    def test_sin_go_without_target_returns_korean_400(self):
        self._login()
        calls = []
        with patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls)):
            resp = self.client.post("/api/report", json={"reason": "내용", "report_type": REPORT_TYPE_REPORT})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["error"], "신고는 후보자 또는 공약 대상을 지정해야 합니다.")
        self.assertEqual([c for c in calls if c[0] == "POST"], [])

    def test_default_type_without_target_returns_korean_400(self):
        self._login()
        calls = []
        with patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls)):
            resp = self.client.post("/api/report", json={"reason": "내용"})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["error"], "신고는 후보자 또는 공약 대상을 지정해야 합니다.")

    def test_empty_reason_returns_400(self):
        self._login()
        calls = []
        with patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls)):
            resp = self.client.post("/api/report", json={"reason": "   ", "report_type": REPORT_TYPE_OPINION})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["error"], "reason is required")
        self.assertEqual([c for c in calls if c[0] == "POST"], [])

    def test_duplicate_open_report_returns_409_with_korean_message(self):
        for status in (STATUS_RECEIVED, STATUS_REVIEWING):
            with self.subTest(status=status):
                app_module._rate_limit_store.clear()
                self._login()
                calls = []
                with patch.object(
                    app_module,
                    "_supabase_request",
                    side_effect=self._fake_supabase(calls, duplicates=[{"id": "r-0", "status": status}]),
                ):
                    resp = self.client.post(
                        "/api/report",
                        json={"candidate_id": "c-1", "reason": "중복", "report_type": REPORT_TYPE_REPORT},
                    )
                self.assertEqual(resp.status_code, 409)
                self.assertEqual(resp.get_json()["error"], "이미 접수/검토중인 신고가 있습니다.")
                self.assertEqual([c for c in calls if c[0] == "POST"], [])

    def test_closed_report_does_not_block_new_report(self):
        self._login()
        calls = []
        with patch.object(
            app_module,
            "_supabase_request",
            side_effect=self._fake_supabase(calls, duplicates=[{"id": "r-0", "status": STATUS_RESOLVED}]),
        ):
            resp = self.client.post(
                "/api/report",
                json={"candidate_id": "c-1", "reason": "재신고", "report_type": REPORT_TYPE_REPORT},
            )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["status"], STATUS_RECEIVED)

    def test_opinion_without_target_is_accepted_with_received_status(self):
        self._login()
        calls = []
        with patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls)):
            resp = self.client.post(
                "/api/report",
                json={"reason": "개선 의견", "report_type": REPORT_TYPE_OPINION, "reason_category": "기능 개선"},
            )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json(), {"ok": True, "status": STATUS_RECEIVED})
        post_calls = [c for c in calls if c[0] == "POST" and c[1] == "reports"]
        self.assertEqual(len(post_calls), 1)
        self.assertEqual(post_calls[0][3]["report_type"], REPORT_TYPE_OPINION)
        self.assertEqual(post_calls[0][3]["status"], STATUS_RECEIVED)
        self.assertEqual([c for c in calls if c[0] == "GET" and c[1] == "reports"], [])

    def test_invalid_report_type_returns_400_listing_korean_choices(self):
        self._login()
        calls = []
        with patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls)):
            resp = self.client.post("/api/report", json={"reason": "x", "report_type": "기타"})
        self.assertEqual(resp.status_code, 400)
        message = resp.get_json()["error"]
        self.assertIn(REPORT_TYPE_REPORT, message)
        self.assertIn(REPORT_TYPE_OPINION, message)

    def test_report_requires_login(self):
        resp = self.client.post("/api/report", json={"reason": "x", "report_type": REPORT_TYPE_OPINION})
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.get_json()["error"], "login required")

    def test_report_unknown_target_returns_404(self):
        self._login()
        calls = []
        with patch.object(
            app_module,
            "_supabase_request",
            side_effect=self._fake_supabase(calls, candidates=[]),
        ):
            resp = self.client.post(
                "/api/report",
                json={"candidate_id": "missing", "reason": "x", "report_type": REPORT_TYPE_REPORT},
            )
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.get_json()["error"], "candidate not found")

    def test_report_response_has_no_store_cache_headers(self):
        self._login()
        calls = []
        with patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls)):
            resp = self.client.post(
                "/api/report",
                json={"candidate_id": "c-1", "reason": "x", "report_type": REPORT_TYPE_REPORT},
            )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("no-store", resp.headers.get("Cache-Control", ""))

    # ---- Admin list / PATCH ----------------------------------------------

    def test_admin_list_reports_labels_are_korean(self):
        self._login("admin-1", "admin@example.com")
        rows = [
            {"id": "r-1", "user_id": "u-1", "candidate_id": "c-1", "pledge_id": None, "status": STATUS_RECEIVED,
             "report_type": REPORT_TYPE_REPORT, "reason": "사유1", "created_at": "2026-12-28T00:00:00Z",
             "updated_at": "2026-12-28T00:00:00Z", "target_url": "https://www.candora.kr/politicians/c-1"},
            {"id": "r-2", "user_id": "u-2", "candidate_id": None, "pledge_id": "p-1", "status": STATUS_REVIEWING,
             "report_type": REPORT_TYPE_REPORT, "reason": "사유2", "created_at": "2026-12-28T00:00:00Z",
             "updated_at": "2026-12-28T00:00:00Z"},
            {"id": "r-3", "user_id": "u-3", "candidate_id": None, "pledge_id": None, "status": STATUS_RECEIVED,
             "report_type": REPORT_TYPE_OPINION, "reason": "의견", "created_at": "2026-12-28T00:00:00Z",
             "updated_at": "2026-12-28T00:00:00Z"},
        ]

        def fake(method, table, query_params=None, payload=None, extra_headers=None):
            if method == "GET" and table == "reports":
                return rows
            if method == "GET" and table == "candidates":
                return [{"id": "c-1", "name": "이재명"}]
            if method == "GET" and table == "pledges":
                return [{"id": "p-1", "title": "공약 제목", "status": "active"}]
            return []

        with (
            patch.object(app_module, "_is_admin", return_value=True),
            patch.object(app_module, "_supabase_request", side_effect=fake),
        ):
            resp = self.client.get("/api/mypage/reports")
        self.assertEqual(resp.status_code, 200)
        reports = resp.get_json()["reports"]
        self.assertEqual(len(reports), 3)
        self.assertEqual(reports[0]["target_type"], "정치인")
        self.assertEqual(reports[0]["target_name"], "이재명")
        self.assertEqual(reports[1]["target_type"], "공약")
        self.assertEqual(reports[1]["target_name"], "공약 제목")
        self.assertEqual(reports[1]["pledge_status"], "active")
        self.assertEqual(reports[2]["target_type"], "의견")
        self.assertEqual(reports[2]["target_name"], "일반 의견")
        self.assertIn("no-store", resp.headers.get("Cache-Control", ""))

    def test_admin_list_reports_requires_admin(self):
        self._login("u-1", "u1@example.com")
        with patch.object(app_module, "_is_admin", return_value=False):
            resp = self.client.get("/api/mypage/reports")
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.get_json()["error"], "admin required")

    def test_admin_patch_resolved_hides_pledge_and_sets_resolved_fields(self):
        self._login("admin-1", "admin@example.com")
        calls = []
        row = {"id": "r-1", "pledge_id": "p-1", "report_type": REPORT_TYPE_REPORT, "status": STATUS_RECEIVED}
        with (
            patch.object(app_module, "_is_admin", return_value=True),
            patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls, report_row=row)),
        ):
            resp = self.client.patch("/api/mypage/reports/r-1", json={"status": STATUS_RESOLVED, "admin_note": "확인 후 숨김"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json(), {"ok": True})
        report_patches = [c for c in calls if c[0] == "PATCH" and c[1] == "reports"]
        self.assertEqual(len(report_patches), 1)
        payload = report_patches[0][3]
        self.assertEqual(payload["status"], STATUS_RESOLVED)
        self.assertEqual(payload["admin_note"], "확인 후 숨김")
        self.assertEqual(payload["resolved_by"], "admin-1")
        self.assertTrue(payload.get("resolved_at"))
        pledge_patches = [c for c in calls if c[0] == "PATCH" and c[1] == "pledges"]
        self.assertEqual(len(pledge_patches), 1)
        self.assertEqual(pledge_patches[0][3], {"status": "hidden"})

    def test_admin_patch_rejected_restores_pledge_active(self):
        self._login("admin-1", "admin@example.com")
        calls = []
        row = {"id": "r-1", "pledge_id": "p-1", "report_type": REPORT_TYPE_REPORT, "status": STATUS_RECEIVED}
        with (
            patch.object(app_module, "_is_admin", return_value=True),
            patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls, report_row=row)),
        ):
            resp = self.client.patch("/api/mypage/reports/r-1", json={"status": STATUS_REJECTED})
        self.assertEqual(resp.status_code, 200)
        report_payload = [c for c in calls if c[0] == "PATCH" and c[1] == "reports"][0][3]
        self.assertEqual(report_payload["status"], STATUS_REJECTED)
        self.assertIsNone(report_payload["resolved_at"])
        self.assertIsNone(report_payload["resolved_by"])
        pledge_patches = [c for c in calls if c[0] == "PATCH" and c[1] == "pledges"]
        self.assertEqual(len(pledge_patches), 1)
        self.assertEqual(pledge_patches[0][3], {"status": "active"})

    def test_admin_patch_opinion_never_touches_pledge(self):
        self._login("admin-1", "admin@example.com")
        calls = []
        row = {"id": "r-1", "pledge_id": "p-1", "report_type": REPORT_TYPE_OPINION, "status": STATUS_RECEIVED}
        with (
            patch.object(app_module, "_is_admin", return_value=True),
            patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls, report_row=row)),
        ):
            resp = self.client.patch("/api/mypage/reports/r-1", json={"status": STATUS_RESOLVED})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([c for c in calls if c[0] == "PATCH" and c[1] == "pledges"], [])

    def test_admin_patch_invalid_status_returns_400_listing_korean_choices(self):
        self._login("admin-1", "admin@example.com")
        calls = []
        row = {"id": "r-1", "pledge_id": None, "report_type": REPORT_TYPE_REPORT, "status": STATUS_RECEIVED}
        with (
            patch.object(app_module, "_is_admin", return_value=True),
            patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls, report_row=row)),
        ):
            resp = self.client.patch("/api/mypage/reports/r-1", json={"status": "알수없음"})
        self.assertEqual(resp.status_code, 400)
        message = resp.get_json()["error"]
        for choice in (STATUS_RECEIVED, STATUS_REVIEWING, STATUS_RESOLVED, STATUS_REJECTED):
            self.assertIn(choice, message)
        self.assertEqual([c for c in calls if c[0] == "PATCH"], [])

    def test_admin_patch_requires_status_or_note(self):
        self._login("admin-1", "admin@example.com")
        calls = []
        row = {"id": "r-1", "pledge_id": None, "report_type": REPORT_TYPE_REPORT, "status": STATUS_RECEIVED}
        with (
            patch.object(app_module, "_is_admin", return_value=True),
            patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls, report_row=row)),
        ):
            resp = self.client.patch("/api/mypage/reports/r-1", json={})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["error"], "status or admin_note is required")

    def test_admin_patch_unknown_report_404(self):
        self._login("admin-1", "admin@example.com")
        calls = []
        with (
            patch.object(app_module, "_is_admin", return_value=True),
            patch.object(app_module, "_supabase_request", side_effect=self._fake_supabase(calls, report_row=None)),
        ):
            resp = self.client.patch("/api/mypage/reports/missing", json={"status": STATUS_RESOLVED})
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.get_json()["error"], "not found")


class MojibakeRestoredKoreanTests(unittest.TestCase):
    """깨진 한글(mojibake)로 남아 있던 사용자 노출 메시지가 UTF-8로 복구됐는지 검증한다."""

    def setUp(self):
        self.client = app_module.app.test_client()
        app_module._rate_limit_store.clear()

    def _login(self, uid="u-1", email="u1@example.com"):
        with self.client.session_transaction() as sess:
            sess["user_id"] = uid
            sess["email"] = email

    def test_upload_image_errors_are_clean_korean(self):
        self._login()
        cases = [
            ({"image": (io.BytesIO(b"whatever"), "bad.exe")}, 400, "잘못된 파일 확장자입니다."),
            ({"image": (io.BytesIO(b""), "empty.png")}, 400, "이미지 파일이 비어 있습니다."),
            ({"image": (io.BytesIO(b"not an image"), "fake.png")}, 400, "이미지 시그니처를 확인할 수 없는 파일입니다."),
            (
                {"image": (io.BytesIO(b"\xff\xd8\xff\xe0" + b"0" * 20), "fake.png")},
                400,
                "파일 확장자와 실제 이미지 형식이 일치하지 않습니다.",
            ),
        ]
        for data, expected_status, expected_error in cases:
            with self.subTest(error=expected_error):
                resp = self.client.post("/api/upload-image", data=data, content_type="multipart/form-data")
                self.assertEqual(resp.status_code, expected_status)
                self.assertEqual(resp.get_json()["error"], expected_error)

    def test_candidate_election_duplicate_and_term_errors_are_clean_korean(self):
        self._login()
        base_payload = {
            "candidate_id": "c-1",
            "election_id": "e-1",
            "party": "더불어민주당",
            "result": "낙선",
            "candidate_number": 1,
        }
        with patch.object(app_module, "_supabase_get_with_select_fallback", return_value=[{"id": "ce-1"}]):
            resp = self.client.post("/api/candidate-admin/candidate-elections", json=base_payload)
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.get_json()["error"], "이미 같은 후보자와 선거 조합이 등록되어 있습니다.")

        with patch.object(app_module, "_supabase_get_with_select_fallback", return_value=[]):
            resp = self.client.post(
                "/api/candidate-admin/candidate-elections",
                json={**base_payload, "term_position": "국회의원", "term_start": "2024-05-30"},
            )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["error"], "당선 결과일 때만 당선 경력을 입력할 수 있습니다.")

        with patch.object(app_module, "_supabase_get_with_select_fallback", return_value=[]):
            resp = self.client.post(
                "/api/candidate-admin/candidate-elections",
                json={**base_payload, "result": "당선", "term_start": "2024-05-30"},
            )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["error"], "당선 경력을 입력하시려면 직책과 임기 시작일이 필요합니다.")

    def test_empty_pledge_node_title_uses_clean_korean(self):
        from services.pledge_read_service import build_progress_node_context

        rows = [
            {"id": "n-1", "parent_id": None, "content": "이행 방법", "node_type": "goal", "level": 1, "sort_order": 1, "is_leaf": False},
            {"id": "n-2", "parent_id": "n-1", "content": "", "node_type": "promise", "level": 2, "sort_order": 1, "is_leaf": True},
        ]
        result = build_progress_node_context(
            rows,
            sorted_node_rows_fn=lambda items: sorted(items, key=lambda r: r.get("sort_order") or 0),
            is_leaf_node=lambda value: bool(value),
            is_execution_method_goal_text_fn=lambda text: text == "이행 방법",
        )
        titles = [node["text"] for node in result["all_nodes"]]
        self.assertIn("(내용 없음)", titles)
        self.assertNotIn("(?댁슜 ?놁쓬)", titles)

    def test_source_files_contain_no_mojibake_korean(self):
        scan_roots = [REPO_ROOT / "routes", REPO_ROOT / "services", REPO_ROOT / "templates", REPO_ROOT / "static"]
        suffixes = {".py", ".html", ".js", ".css"}
        bad = []
        for root in scan_roots:
            for path in sorted(root.rglob("*")):
                if path.suffix.lower() not in suffixes or not path.is_file():
                    continue
                text = path.read_text(encoding="utf-8")
                for idx, line in enumerate(text.splitlines(), 1):
                    if re.search(r"[\u0080-\u009f\ufffd]", line):
                        bad.append(f"{path.relative_to(REPO_ROOT)}:{idx}: control/replacement char")
                    if re.search(r"\?[\uac00-\ud7a3\u4e00-\u9fff]", line):
                        bad.append(f"{path.relative_to(REPO_ROOT)}:{idx}: ?+Hangul mojibake")
                    for match in re.finditer(r"[^\x00-\x7f]+", line):
                        seg = match.group(0)
                        if len(seg) < 2:
                            continue
                        try:
                            raw = seg.encode("cp949")
                            decoded = raw.decode("utf-8")
                        except Exception:
                            continue
                        if decoded != seg and re.search(r"[\uac00-\ud7a3]", decoded):
                            bad.append(f"{path.relative_to(REPO_ROOT)}:{idx}: {seg!r} -> {decoded!r}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
