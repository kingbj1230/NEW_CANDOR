"""AdSense launch sweep (2026-12-24): pre-submit fixes.

Covers the pledge-detail source rendering fix, no-JS fallback content for
politician pages, policy/CTA wording cleanup and winner-scoped evaluation
counts.
"""
import os
import re
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class PledgeDetailSourceRenderingTests(unittest.TestCase):
    """progress_sources rows nest the source under .source; the detail page
    must unwrap them instead of claiming the source is missing."""

    @classmethod
    def setUpClass(cls):
        cls.js = _read("static/js/pledge-detail.js")
        cls.css = _read("static/css/pledge-detail.css")
        cls.tpl = _read("templates/pledge_detail.html")

    def test_source_items_unwraps_nested_source_rows(self):
        self.assertIn("row.source && typeof row.source === \"object\" ? row.source : row", self.js)
        self.assertIn("src.publisher", self.js)
        self.assertIn("src.published_at", self.js)
        self.assertIn("pledge-detail-source-meta", self.js)

    def test_source_meta_style_and_versions_bumped(self):
        self.assertIn(".pledge-detail-source-meta", self.css)
        self.assertIn("css/pledge-detail.css', v='20261231v32clean1'", self.tpl)
        self.assertIn("js/pledge-detail.js', v='20261231v32clean1'", self.tpl)


class NoJsFallbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.route = _read("routes/candidate.py")
        cls.tpl = _read("templates/politician_detail.html")

    def test_politician_page_has_noscript_summary(self):
        self.assertIn("_build_politician_ssr_sections", self.route)
        self.assertIn("ssr_sections=ssr_sections", self.route)
        self.assertIn("<noscript>", self.tpl)
        self.assertIn("{{ section.election_title", self.tpl)
        self.assertIn('href="/promises/{{ pledge.id }}"', self.tpl)

    def test_page_route_renders_noscript_pledges_with_stubbed_db(self):
        import app as app_module

        candidate_id = "aa39482d-8231-4523-841c-952e83fdc559"
        app_module._api_cache.clear()

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method == "GET" and table == "candidates":
                return [{"id": candidate_id, "name": "홍길동"}]
            if method == "GET" and table == "candidate_elections":
                return [
                    {
                        "id": 7,
                        "candidate_id": candidate_id,
                        "election_id": 1,
                        "party": "테스트당",
                        "result": "당선",
                        "is_elect": True,
                        "candidate_number": 1,
                        "created_at": "2026-01-01T00:00:00+00:00",
                        "election": {"id": 1, "election_type": "대통령", "title": "제21대 대통령 선거", "election_date": "2025-06-03"},
                        "pledges": [
                            {"id": "pledge-1", "candidate_election_id": 7, "sort_order": 1, "title": "첫 번째 공약", "category": "경제", "status": "active", "created_at": "2026-01-01T00:00:00+00:00"},
                        ],
                    }
                ]
            return []

        client = app_module.app.test_client()
        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = client.get(f"/politicians/{candidate_id}")

        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("<noscript>", html)
        self.assertIn("제21대 대통령 선거", html)
        self.assertIn("첫 번째 공약", html)
        self.assertIn('href="/promises/pledge-1"', html)
        app_module._api_cache.clear()

    def test_page_route_survives_ssr_db_failure(self):
        import app as app_module

        candidate_id = "aa39482d-8231-4523-841c-952e83fdc559"
        app_module._api_cache.clear()

        def fake_supabase_request(method, table, query_params=None, payload=None, extra_headers=None):
            if method == "GET" and table == "candidates":
                return [{"id": candidate_id, "name": "홍길동"}]
            raise RuntimeError("Supabase request failed (network): timeout")

        client = app_module.app.test_client()
        with patch.object(app_module, "_supabase_request", side_effect=fake_supabase_request):
            resp = client.get(f"/politicians/{candidate_id}")

        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("v32-person-evidence.js", html)
        self.assertIn("v32PersonPending", html)
        self.assertIn("<noscript>", html)
        app_module._api_cache.clear()


class WordingAndPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = _read("templates/index.html")
        cls.about = _read("static/pages/about.html")
        cls.privacy = _read("static/pages/privacy.html")
        cls.terms = _read("static/pages/terms.html")
        cls.hall = _read("templates/hall_of_fame.html")

    def test_no_upcoming_or_under_construction_wording(self):
        for text in (self.index, self.about, self.hall):
            self.assertNotIn("추가될 예정입니다", text)
            self.assertNotIn("표시할 예정입니다", text)
        self.assertNotIn("준비 중", self.hall)

    def test_about_has_sources_and_editorial_principles(self):
        self.assertIn("편집 원칙", self.about)
        self.assertIn("중앙선거관리위원회", self.about)
        self.assertIn("최종 업데이트: 2026-12-24", self.about)

    def test_privacy_has_overseas_transfer_and_officer(self):
        self.assertIn("국외 이전", self.privacy)
        self.assertIn("Supabase", self.privacy)
        self.assertIn("Vercel", self.privacy)
        self.assertIn("Google LLC", self.privacy)
        self.assertIn("개인정보 보호책임자", self.privacy)
        self.assertIn("aboutads.info", self.privacy)
        self.assertIn("보관 기간", self.privacy)

    def test_home_cta_is_participation_tone(self):
        self.assertNotIn("데이터 관리 기능이 필요하신가요?", self.index)
        self.assertNotIn("직접 참여할 수 있어요", self.index)
        self.assertIn("관리 작업", self.index)


class WinnerScopedCountsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = _read("templates/index.html")
        cls.home_js = _read("static/js/home.js")
        cls.elections_js = _read("static/js/elections.js")
        cls.progress_js = _read("static/js/progress-admin.js")
        cls.browse_js = _read("static/js/browse.js")
        cls.elections_tpl = _read("templates/elections.html")
        cls.progress_tpl = _read("templates/progress.html")
        cls.politicians_tpl = _read("templates/politicians.html")
        cls.promises_tpl = _read("templates/promises.html")

    def test_home_metric_scopes_denominator_to_winners(self):
        self.assertIn("평가 항목 (당선인 기준)", self.index)
        self.assertIn("presidentRows.filter(isWinnerRow)", self.home_js)
        self.assertIn("metricRows.reduce", self.home_js)
        self.assertIn("js/home.js', v='20261229r4'", self.index)

    def test_elections_card_labels_winner_evaluation_count(self):
        self.assertIn("당선인 공약 평가 ", self.elections_js)
        self.assertIn("winnerEvaluated", self.elections_js)
        self.assertIn("js/elections.js', v='20261224r1'", self.elections_tpl)

    def test_progress_counts_formatted_and_zero_target_labelled(self):
        self.assertIn("function progressCountText", self.progress_js)
        self.assertIn("평가 대상 없음", self.progress_js)
        self.assertIn("totalEvaluated.toLocaleString", self.progress_js)
        self.assertIn("js/progress-admin.js', v='20261224r1'", self.progress_tpl)

    def test_browse_does_not_duplicate_scope_banner(self):
        self.assertNotIn('setBrowseMessage("기본으로 당선된 정치인의 공약만 표시합니다', self.browse_js)
        self.assertIn("js/browse.js', v='20261228r2'", self.politicians_tpl)
        self.assertIn("js/browse.js', v='20261228r2'", self.promises_tpl)


if __name__ == "__main__":
    unittest.main()
