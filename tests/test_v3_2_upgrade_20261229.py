"""Candora v3.2 upgrade ported into Draft PR #74 (2026-12-29).

Covers the four v3.2 items approved by the user (merge stays forbidden):
1. 역대 대통령 인물별 1장 묶기 (15개 평가 완료 임기 → 12명, 대표 임기 = 가장 최신)
   + 상단 통계 바 21회 / 12명 · 15개 임기 / 640건 · 세부 1,588항목 / 100%
2. 상세 성적표·맞비교 [제N대 00.0%] 임기 전환 칩 (다임기 인물만, 정중앙 정렬, 클릭 시 즉시 전환·인용 ce 갱신)
3. `+ 등록` 버튼 관리자 전용 게이트 (비로그인·일반 사용자 hidden, role=admin 로그인 시만 노출)
   + 등록 페이지(/candidate, /election, /pledge) 서버 측 관리자 가드
4. 푸터 숨은 C 체크 엠블럼 SVG (24px) + 기존 정책 링크·의견 보내기·FAB 유지
"""
import os
import time
import unittest
from unittest.mock import patch


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8-sig") as fh:
        return fh.read()


class V32PersonGroupingTests(unittest.TestCase):
    """1) 인물별 1장 묶기 (15개 임기 → 12명) + 통계 바 정합."""

    @classmethod
    def setUpClass(cls):
        cls.home_js = _read("static", "js", "home.js")
        cls.index = _read("templates", "index.html")

    def test_home_groups_terms_by_person_with_latest_primary(self):
        # 인물 키(후보자 id 우선)로 묶고, 대표 임기는 대선일 오름차순의 마지막 = 가장 최신
        self.assertIn("function personKeyOf(row)", self.home_js)
        self.assertIn("function groupPersons(rows)", self.home_js)
        self.assertIn("function evaluatedPersons()", self.home_js)
        self.assertIn("p.primary = p.terms[p.terms.length - 1];", self.home_js)
        self.assertIn("p.rangeShort = nos.length", self.home_js)
        # 카드·랭킹·검색은 인물(person.primary) 기준으로 그린다
        self.assertIn("function featuredPersons()", self.home_js)
        self.assertIn("var list = evaluatedPersons();", self.home_js)
        self.assertIn('"명 보기"', self.home_js)
        self.assertIn('kind: "대통령"', self.home_js)
        self.assertIn("label: person.name + \" · \" + person.range + \" 대통령\"", self.home_js)
        # 1명당 1건 — 같은 인물이 검색·랭킹에 두 번 나오지 않게 seenPersons 로 막는다
        self.assertIn("seenPersons[person.key] = true;", self.home_js)

    def test_featured_and_chart_use_primary_term_range_not_election_title(self):
        # 대표 카드 메타: 임기 범위(예: 제5~7대) · 정당
        self.assertIn("escapeHtml(person.range) + (row.party ? \" · \" + escapeHtml(row.party) : \"\")", self.home_js)
        self.assertIn('escapeHtml(person.name) + " " + escapeHtml(person.range)', self.home_js)
        self.assertIn('<span class="rank-sample">', self.home_js)

    def test_stat_bar_matches_v32_preview_and_is_api_driven(self):
        # 21회 역대 대선 / 12명 대통령 당선인 · 15개 임기 / 640건 공약 · 세부 1,588항목 / 100% 평가 항목
        for marker in ('data-metric="elections"', 'data-metric="persons"', 'data-metric="promises"',
                       'data-metric="evaluated"', 'data-metric-sub="terms"', 'data-metric-sub="target"',
                       'data-metric-sub="evaluatedRatio"', "대통령 당선인 · ", "역대 대선"):
            self.assertIn(marker, self.index)
        self.assertNotIn("당선인 평가 완료", self.index)
        for literal in ("21회", "12명", "15개 임기", "640건", "1,588"):
            self.assertNotIn(literal, self.index)  # numbers come from the public APIs only
        self.assertIn('setMetric("persons", formatInt(Object.keys(personKeys).length), "명")', self.home_js)
        self.assertIn('setMetricSub("terms", formatInt(completedTermRows.length))', self.home_js)


class V32TermChipTests(unittest.TestCase):
    """2) 상세 성적표·맞비교 임기 전환 칩 (다임기 인물만, 정중앙 정렬)."""

    @classmethod
    def setUpClass(cls):
        cls.scorecard_tpl = _read("templates", "scorecard.html")
        cls.scorecard_js = _read("static", "js", "v3-scorecard.js")
        cls.v3_css = _read("static", "css", "v3.css")

    def test_scorecard_template_has_termbar_at_top_of_card(self):
        card = self.scorecard_tpl.split('id="scCard"', 1)[1].split('<div class="sc-id">', 1)[0]
        self.assertIn('class="sc-termbar" id="scTermbar" hidden', card)
        self.assertIn('aria-label="임기 전환"', card)
        self.assertIn("js/v3-scorecard.js', v='20261229r3'", self.scorecard_tpl)

    def test_scorecard_js_groups_persons_and_renders_chips_only_for_multi_term(self):
        self.assertIn("model.persons = persons;", self.scorecard_js)
        self.assertIn("model.personByTermCe = personByTermCe;", self.scorecard_js)
        self.assertIn("p.primary = p.terms[p.terms.length - 1];", self.scorecard_js)
        self.assertIn("p.multi = p.terms.length > 1;", self.scorecard_js)
        # 단임 인물은 termbar hidden 유지
        self.assertIn("if (person && person.multi) {", self.scorecard_js)
        self.assertIn("termbar.hidden = true;", self.scorecard_js)
        # [제N대 NN.N%] 칩 + 클릭 시 해당 임기로 전환 (인용 ?ce= 는 term.ce 로 갱신)
        self.assertIn('class="stb-label">임기</span><div class="term-chips"', self.scorecard_js)
        self.assertIn('data-term-switch="', self.scorecard_js)
        self.assertIn("<b>제' + esc(no) + '대</b><span>' + x.pct.toFixed(1) + \"%</span></button>\"", self.scorecard_js)
        self.assertIn('function switchTerm(ce)', self.scorecard_js)
        self.assertIn('window.history.replaceState(null, "", "/scorecard?ce=" + encodeURIComponent(term.ce))', self.scorecard_js)
        # 인물 스트립도 1명당 1칩 (rangeShort)
        self.assertIn("(model.persons || []).map(function (p) {", self.scorecard_js)
        self.assertIn("esc(p.rangeShort", self.scorecard_js)

    def test_compare_selects_and_hero_chips_are_person_level(self):
        # A/B 선택기: 인물 1명당 1개 옵션, value = 대표 임기 ce
        self.assertIn("(model.persons || []).map(function (p) {", self.scorecard_js)
        self.assertIn("esc(p.name + \" · \" + p.range)", self.scorecard_js)
        # 다임기 인물만 히어로 카드에 [제N대] 칩
        self.assertIn("var termChips = (p && p.multi)", self.scorecard_js)
        self.assertIn('class="ch-term ', self.scorecard_js)
        self.assertIn('data-cmp-term="', self.scorecard_js)
        self.assertIn("compareState.a = ce;", self.scorecard_js)
        self.assertIn("compareState.b = ce;", self.scorecard_js)
        # 같은 인물끼리 맞비교되지 않게 다른 인물로 보정
        self.assertIn("function otherPersonPrimaryCe(key)", self.scorecard_js)
        self.assertIn("if (personKeyOfCe(compareState.a) === personKeyOfCe(compareState.b))", self.scorecard_js)

    def test_term_chip_css_centered_exactly_like_v32(self):
        # v3.2 확정 정렬: display:inline-flex; align-items:center; justify-content:center;
        # white-space:nowrap; height:34px; line-height:1; (세로 오프셋 0px 수준)
        self.assertIn(
            ".term-chip{flex:none; display:inline-flex; align-items:center; justify-content:center; white-space:nowrap; height:34px; line-height:1;",
            self.v3_css,
        )
        self.assertIn(".term-chip b{display:inline-flex; align-items:center; font-weight:800; line-height:1;", self.v3_css)
        self.assertIn(".term-chip span{display:inline-flex; align-items:center; font-size:11px; font-weight:600; line-height:1;", self.v3_css)
        self.assertIn(".scorecard.has-terms{grid-template-areas:\"term term\" \"id gauge\" \"metrics metrics\"}", self.v3_css)
        self.assertIn(".cmp-hero .ch-terms{display:flex; flex-wrap:wrap; justify-content:center;", self.v3_css)


class V32AdminGateTests(unittest.TestCase):
    """3) `+ 등록` 버튼 관리자 전용 게이트 + 등록 페이지 서버 가드."""

    @classmethod
    def setUpClass(cls):
        cls.layout = _read("templates", "layout.html")
        cls.v3_auth = _read("static", "js", "v3-auth.js")
        cls.v3_css = _read("static", "css", "v3.css")
        cls.index = _read("templates", "index.html")
        cls.mypage = _read("templates", "mypage.html")
        cls.app_py = _read("app.py")

    def test_header_register_button_is_hidden_by_default_and_admin_only(self):
        self.assertIn('id="btnAdminRegister"', self.layout)
        tag = self.layout.split('id="btnAdminRegister"', 1)[1].split(">", 1)[0]
        self.assertIn("data-admin-only", tag)
        self.assertIn("hidden", tag)
        self.assertIn('aria-hidden="true"', tag)
        # 로그인 여부만으로 열려서는 안 된다 — data-auth-nav 를 주지 않는다
        self.assertNotIn("data-auth-nav", tag)
        # 예전 로그인 잠금 등록 링크/로그인 사용자 등록 링크는 헤더에서 제거
        header = self.layout.split("<header", 1)[1].split("</header>", 1)[0]
        self.assertNotIn("app-nav-lock-chip", header)
        self.assertNotIn("data-locked-nav-link", header)
        self.assertNotIn('href="/pledge"', header)
        self.assertNotIn('href="/election"', header)

    def test_v3_auth_applies_admin_gate_from_server_flag_and_profile(self):
        self.assertIn("function setAdminGate(flag)", self.v3_auth)
        self.assertIn('document.querySelectorAll("[data-admin-only]")', self.v3_auth)
        self.assertIn("el.hidden = !admin;", self.v3_auth)
        self.assertIn("setAdminGate(ctx.isAdmin === true);", self.v3_auth)
        self.assertIn('payload.is_admin === true || role === "admin"', self.v3_auth)
        self.assertIn(".tb-link[hidden], [data-admin-only][hidden]{display:none !important}", self.v3_css)

    def test_home_admin_panel_and_mypage_register_links_are_admin_only(self):
        self.assertIn("{% if is_admin_user %}\n    <section class=\"home-cta-v3 home-admin-panel\">", self.index)
        self.assertNotIn('{% if session.get("user_id") %}\n    <section class="home-cta-v3 home-admin-panel">', self.index)
        my_actions = self.mypage.split("mypage-hero-actions", 1)[1].split("</div>", 1)[0]
        self.assertIn("{% if is_admin_user %}", my_actions)
        self.assertLess(my_actions.index("{% if is_admin_user %}"), my_actions.index('href="/candidate"'))
        self.assertLess(my_actions.index('href="/pledge"'), my_actions.rindex("{% endif %}"))

    def test_registration_pages_have_server_side_admin_guard(self):
        self.assertIn("def admin_page_required(view):", self.app_py)
        self.assertIn("if not _session_is_admin(strict=True):\n            abort(404)", self.app_py)
        for rel in ("routes/candidate.py", "routes/election.py", "routes/pledge.py"):
            src = _read(*rel.split("/"))
            self.assertIn("@admin_page_required", src, rel)

    def _client(self):
        import app as app_module
        return app_module.app.test_client(), app_module

    def test_anonymous_registration_page_redirects_to_login(self):
        client, _ = self._client()
        for path in ("/candidate", "/election", "/pledge"):
            resp = client.get(path)
            self.assertIn(resp.status_code, (301, 302), path)
            self.assertIn("/login", resp.headers.get("Location", ""), path)

    def test_logged_in_non_admin_gets_404_on_registration_pages(self):
        client, _ = self._client()
        now = int(time.time())
        with client.session_transaction() as sess:
            sess["user_id"] = "user-1"
            sess["email"] = "u1@example.com"
            sess["last_activity_ts"] = now
            sess["is_admin"] = False
            sess["is_admin_uid"] = "user-1"
            sess["is_admin_checked_at"] = now
        for path in ("/candidate", "/election", "/pledge"):
            resp = client.get(path)
            self.assertEqual(resp.status_code, 404, path)

    def test_admin_session_can_open_registration_pages(self):
        client, _ = self._client()
        now = int(time.time())
        with client.session_transaction() as sess:
            sess["user_id"] = "admin-1"
            sess["email"] = "admin@example.com"
            sess["last_activity_ts"] = now
            sess["is_admin"] = True
            sess["is_admin_uid"] = "admin-1"
            sess["is_admin_checked_at"] = now
        for path in ("/candidate", "/election", "/pledge"):
            resp = client.get(path)
            self.assertEqual(resp.status_code, 200, path)

    def test_home_html_marks_admin_flag_for_client_gate(self):
        import app as app_module
        client = app_module.app.test_client()
        html = client.get("/").get_data(as_text=True)
        self.assertIn("isAdmin: false", html)
        self.assertIn('id="btnAdminRegister"', html)
        with patch.object(app_module, "_session_is_admin", return_value=True):
            html_admin = client.get("/").get_data(as_text=True)
        self.assertIn("isAdmin: true", html_admin)


class V32FooterEmblemTests(unittest.TestCase):
    """4) 푸터 숨은 C 체크 엠블럼 SVG + 정책 링크·의견 보내기·FAB 유지."""

    @classmethod
    def setUpClass(cls):
        cls.layout = _read("templates", "layout.html")
        cls.v3_css = _read("static", "css", "v3.css")

    def test_footer_brand_has_24px_emblem_symbol(self):
        footer = self.layout.split("<footer", 1)[1].split("</footer>", 1)[0]
        brand = footer.split('class="foot-brand"', 1)[1]
        self.assertIn('class="foot-brand-row"', brand)
        self.assertIn('<svg class="emblem" width="24" height="24" aria-hidden="true"><use href="#cd-emblem"></use></svg>', brand)
        self.assertIn('<symbol id="cd-emblem"', self.layout)
        self.assertIn(".foot-brand-row{display:inline-flex; align-items:center; gap:7px}", self.v3_css)
        self.assertIn(".foot-brand-row .emblem{width:24px; height:24px; border-radius:7px; flex:none}", self.v3_css)

    def test_footer_keeps_policy_links_feedback_button_and_fab(self):
        footer = self.layout.split("<footer", 1)[1].split("</footer>", 1)[0]
        for page in ("about", "privacy", "terms", "contact"):
            self.assertIn(f"pages/{page}.html", footer)
        self.assertIn('href="/methodology"', footer)
        self.assertIn('class="foot-feedback-btn" data-feedback-open', footer)
        self.assertIn('id="feedbackFabBtn"', self.layout)
        self.assertIn('id="feedbackModal"', self.layout)


class V32PreservationTests(unittest.TestCase):
    """보존 항목 — v3.2 이식 중 깨지면 안 되는 것들."""

    def test_preserved_contracts_stay(self):
        layout = _read("templates", "layout.html")
        self.assertIn("ca-pub-3089186928715025", layout)
        self.assertIn('name="theme-color" content="#F5F4EF"', layout)
        self.assertIn("css/v3.css', v='20261229r4'", layout)
        self.assertIn("js/v3-auth.js', v='20261229r2'", layout)
        self.assertIn('id="feedbackFabBtn"', layout)
        self.assertIn("href=\"#cd-emblem\"", layout)


if __name__ == "__main__":
    unittest.main()
