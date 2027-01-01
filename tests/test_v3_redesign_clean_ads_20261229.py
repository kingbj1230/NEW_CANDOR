"""Candora v3 redesign integration PR (2026-12-29) — draft, not merged.

Covers:
- v3 design system & brand (offwhite #F5F4EF / navy #0F2440 / cobalt #1F5BD8,
  hidden C check emblem), v3 shell with login button / avatar / dropdown / modal
- /methodology page: 0~5 scale, A+~D grade bands, source/correction principles,
  data limits, citation guide
- /scorecard + /compare pages: one-page scorecard, head-to-head compare, SNS
  share card, quote button
- Clean AdSense slots: exactly 3 in-flow positions when ADSENSE_INPAGE=1 +
  slot ids; zero ad DOM when off (no blank gap); never anchor/popup/rail
- Malangi review 5 items (#candora seq 114):
  1 honest recent-feed labels (no 실시간/LIVE vs snapshot contradiction)
  2 term-in-progress vs finished warning + sample counts
  3 A+~D grade band table public
  4 bottom nav 성적표 icon clip fixed
  5 featured horizontal scroll hint (fade + dots)
- preservation: sitemap keeps every existing URL and only appends /methodology,
  ads.txt identical, AdSense ownership snippet identical, CSP frame-src
  https://www.google.com kept, CDN s-maxage=1800 / swr=86400 kept,
  PUBLIC_ALLOWED_ELECTION_TYPES default 대통령 only (국회의원 tab switch-safe)
"""
import os
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET


os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8-sig") as fh:
        return fh.read()


SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
ADSENSE_CLIENT = "ca-pub-3089186928715025"
ADS_TXT_LINE = "google.com, pub-3089186928715025, DIRECT, f08c47fec0942fa0"


class V3DesignSystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = _read("templates", "layout.html")
        cls.index = _read("templates", "index.html")
        cls.v3_css = _read("static", "css", "v3.css")
        cls.home_js = _read("static", "js", "home.js")
        cls.auth_js = _read("static", "js", "v3-auth.js")
        cls.mypage = _read("templates", "mypage.html")

    def test_v3_tokens_offwhite_navy_cobalt(self):
        for token in ("--bg:#F5F4EF", "--navy:#0F2440", "--accent:#1F5BD8"):
            self.assertIn(token, self.v3_css)
        self.assertIn('name="theme-color" content="#F5F4EF"', self.layout)
        self.assertIn("css/v3.css", self.layout)

    def test_hidden_c_check_emblem_inline_svg(self):
        self.assertIn('<symbol id="cd-emblem"', self.layout)
        self.assertIn('fill="#0F2440"', self.layout)
        self.assertIn('stroke="#6EA0FF"', self.layout)  # cobalt check
        self.assertIn('<use href="#cd-emblem">', self.layout)
        self.assertIn('class="brand"', self.layout)

    def test_v3_shell_has_login_button_avatar_dropdown_and_modal(self):
        # top-right login button (logged out) + avatar/dropdown (logged in)
        self.assertIn('id="btnOpenLogin"', self.layout)
        self.assertIn('data-auth-nav="out"', self.layout)
        self.assertIn('data-auth-nav="in"', self.layout)
        self.assertIn('id="btnAcctMenu"', self.layout)
        self.assertIn('id="acctMenu"', self.layout)
        self.assertIn('href="/mypage"', self.layout)
        self.assertIn("data-supabase-logout", self.layout)
        # modal with login/signup tabs wired to existing auth handlers
        self.assertIn('id="authModalBackdrop"', self.layout)
        self.assertIn('id="v3LoginForm"', self.layout)
        self.assertIn('id="v3SignupForm"', self.layout)
        self.assertIn("window.supabaseAuth", self.auth_js)
        self.assertIn("handleSignIn", self.auth_js)
        self.assertIn("handleSignUp", self.auth_js)
        # existing endpoints/contract untouched
        self.assertNotIn("/api/auth/", self.layout)
        self.assertIn("/auth/callback", _read("routes", "auth.py"))

    def test_v3_uses_existing_auth_endpoints_not_new_contract(self):
        auth_py = _read("routes", "auth.py")
        for route in ('"/auth/login"', '"/auth/logout"', '"/auth/session"', '"/auth/callback"'):
            self.assertIn(route, auth_py)
        # quiet option added to the existing handlers without dropping alerts
        self.assertIn("options = {}", _read("static", "js", "userAuth.js"))
        self.assertIn("if (!quiet) alert(AUTH_SIGNUP_ALREADY_REGISTERED_MESSAGE);", _read("static", "js", "userAuth.js"))

    def test_mypage_v3_skin_keeps_existing_ids(self):
        self.assertIn("mypage-shell v3-my", self.mypage)
        for keep in ('id="profileNickname"', 'id="profileNicknameForm"', 'id="mypagePanelProfile"', 'id="adminReportList"'):
            self.assertIn(keep, self.mypage)
        self.assertIn("css/mypage.css', v='20261222r4'", self.mypage)


class V3HomeStructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = _read("templates", "index.html")
        cls.home_js = _read("static", "js", "home.js")
        cls.sido = _read("static", "js", "sido-geo.js")
        cls.v3_css = _read("static", "css", "v3.css")

    def test_home_has_editorial_hero_tabs_and_real_metric_hooks(self):
        self.assertIn("약속은 기록되고", self.index)
        self.assertIn("data-v3-tab=\"pres\"", self.index)
        self.assertIn("data-v3-tab=\"asm\"", self.index)
        self.assertIn('id="homeMetrics"', self.index)
        for metric in ("politicians", "promises", "elections", "evaluated"):
            self.assertIn(f'data-metric="{metric}"', self.index)
        self.assertIn("js/home.js', v='20261229r4'", self.index)
        self.assertIn("js/sido-geo.js", self.index)

    def test_home_title_and_social_titles_use_evaluation_phrase_once(self):
        import app as app_module
        html = app_module.app.test_client().get("/").get_data(as_text=True)
        self.assertIn("<title>Candora · 정치인 공약 이행 평가</title>", html)
        self.assertIn('<meta property="og:title" content="Candora · 정치인 공약 이행 평가">', html)
        self.assertIn('<meta name="twitter:title" content="Candora · 정치인 공약 이행 평가">', html)
        self.assertNotIn("Candora Candora", html)
        self.assertNotIn("Candora 현 대통령", html)

    def test_home_numbers_come_from_public_apis(self):
        for api in ("/api/progress-overview", "/api/politicians", "/api/promises?fields=compact", "/api/recent-evaluations?limit=12"):
            self.assertIn(api, self.home_js)
        # no hard-coded example scores/counts in the template
        for example in ("3.71", "74.1", "1,588", "640건", "21회"):
            self.assertNotIn(example, self.index)

    def test_assembly_map_is_sgis_cc_by_and_switch_compatible(self):
        self.assertIn("CANDORA_SIDO_GEO", self.sido)
        self.assertEqual(len(__import__("json").loads(self.sido.split("=", 1)[1].strip().rstrip(";"))["regions"]), 17)
        self.assertIn("통계청 SGIS", self.index)
        self.assertIn("CC BY 4.0", self.index)
        self.assertIn('data-office-section="국회의원" hidden', self.index)
        # assembly members are only what the public API returned (no static 300 roster)
        self.assertIn("isAssemblyType", self.home_js)
        self.assertNotIn("members_v2", self.home_js)
        # the public-visibility switch stays server-side only — the template no longer names the env var
        self.assertNotIn("PUBLIC_ALLOWED_ELECTION_TYPES", self.index)

    def test_public_visibility_default_still_presidential_only(self):
        from services import public_visibility_service as vis
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(vis.PUBLIC_ALLOWED_ELECTION_TYPES_ENV, None)
            self.assertEqual(set(vis.public_allowed_election_types()), {"대통령"})
            self.assertTrue(vis.is_election_type_allowed("대통령", vis.public_allowed_election_types()))
            self.assertFalse(vis.is_election_type_allowed("국회의원", vis.public_allowed_election_types()))
        with patch.dict(os.environ, {vis.PUBLIC_ALLOWED_ELECTION_TYPES_ENV: "대통령,국회의원"}):
            self.assertEqual(set(vis.public_allowed_election_types()), {"대통령", "국회의원"})


class MethodologyPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = None
        cls.method = _read("templates", "methodology.html")

    def test_methodology_route_renders_and_is_public(self):
        import app as app_module
        client = app_module.app.test_client()
        resp = client.get("/methodology")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("평가 기준", html)
        self.assertIn('name="description"', html)
        self.assertIn('property="og:title"', html)
        self.assertNotIn("noindex", html)

    def test_methodology_has_scale_grade_sources_limits_and_citation(self):
        for text in (
            "0~5점 평가 기준",
            "법률소비자연맹 방식",
            "미평가는 0점과 다릅니다",
            'id="grades"',
            "등급 A+~D 구간표",
            "80% 이상",
            "40% 미만",
            "임기 중 vs 종료 임기 비교 주의",
            "출처 검증·정정 이력 원칙",
            "1차 출처 우선",
            "정정 이력 보존",
            "접수 → 검토 중 → 반영 완료",
            "데이터 한계",
            "참고 지표입니다",
            "국회의원 데이터",
            "인용 방법",
            "이 수치 인용하기",
            "출처: Candora(candora.kr)",
            "CC BY 4.0",
        ):
            self.assertIn(text, self.method, text)
        # the 11-step scale rows from the site's official criteria table
        for score in ("5.0", "4.5", "4.0", "3.5", "3.0", "2.5", "2.0", "1.5", "1.0", "0.0"):
            self.assertIn(">" + score + "<", self.method)


class ScorecardCompareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scorecard_tpl = _read("templates", "scorecard.html")
        cls.scorecard_js = _read("static", "js", "v3-scorecard.js")

    def test_scorecard_page_renders_with_one_page_structure(self):
        import app as app_module
        client = app_module.app.test_client()
        resp = client.get("/scorecard")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        for marker in ('id="scCard"', 'id="scGauge"', 'id="scMetrics"', 'id="pledgeList"',
                       'id="scGrade"', "이 수치 인용하기", 'id="scQuoteBtn"', 'id="personStrip"',
                       'href="/methodology#grades"'):
            self.assertIn(marker, html)
        self.assertIn("js/v3-scorecard.js", html)
        self.assertIn("평가 기준", html)

    def test_compare_page_renders_with_share_card_and_caution(self):
        import app as app_module
        client = app_module.app.test_client()
        resp = client.get("/compare")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        for marker in ('id="cmpA"', 'id="cmpB"', 'id="cmpHeroes"', 'id="cmpTable"',
                       'id="hubChart"', 'id="shareStage"', 'id="shareSave"', 'id="shareCopy"',
                       'id="shapeSeg"', "SNS 공유 카드", "비교 주의", 'id="cmpQuoteBtn"',
                       "이 비교 인용하기"):
            self.assertIn(marker, html)

    def test_scorecard_js_uses_public_apis_only(self):
        self.assertIn('CandoraOverview.fetchAll("대통령")', self.scorecard_js)
        self.assertIn("/api/promises?fields=compact", self.scorecard_js)
        # no invented figures baked into the script
        for hard in ("3.71", "2026-12-29, 이재명"):
            self.assertNotIn(hard, self.scorecard_js)

    def test_quote_button_present_on_scorecard_and_detail_screens(self):
        detail = _read("templates", "politician_detail.html")
        quote_js = _read("static", "js", "v3-quote.js")
        self.assertIn("이 수치 인용하기", detail)
        self.assertIn('data-v3-quote="politician"', detail)
        for text in ("출처: Candora(candora.kr)", "기준일", "pledgeDetail", "buildPoliticianQuote", "buildPledgeDetailQuote"):
            self.assertIn(text, quote_js)
        # scorecard quote distinguishes 조회일 and the latest evaluated target date.
        self.assertIn("출처: Candora(candora.kr)", self.scorecard_js)
        self.assertIn('"조회일 " + today()', self.scorecard_js)
        self.assertIn("shareEvaluationDate(t)", self.scorecard_js)
        self.assertIn("공약 ", self.scorecard_js)
        self.assertIn("세부 항목 ", self.scorecard_js)
        self.assertIn("/scorecard?ce=", self.scorecard_js)
        self.assertIn("/compare?a=", self.scorecard_js)


class CleanAdsenseSlotsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = _read("templates", "layout.html")
        cls.index = _read("templates", "index.html")
        cls.v3_css = _read("static", "css", "v3.css")
        cls.app_py = _read("app.py")
        cls.ads_js = _read("static", "js", "v3-ads.js")

    def _home_html(self, env):
        import app as app_module
        client = app_module.app.test_client()
        with patch.dict(os.environ, env, clear=False):
            return client.get("/").get_data(as_text=True)

    def test_flag_off_renders_zero_ad_dom_and_no_blank_gap(self):
        html = self._home_html({"ADSENSE_INPAGE": "0"})
        self.assertNotIn('<ins class="adsbygoogle"', html)
        self.assertNotIn("ad-slot ad-slot--", html)
        self.assertNotIn("data-ad-slot=", html)

    def test_flag_on_with_slot_ids_renders_exactly_three_in_flow_slots(self):
        env = {
            "ADSENSE_INPAGE": "1",
            "ADSENSE_SLOT_TOP": "900001",
            "ADSENSE_SLOT_MID": "900002",
            "ADSENSE_SLOT_BOTTOM": "900003",
        }
        html = self._home_html(env)
        self.assertEqual(html.count('<ins class="adsbygoogle"'), 3)
        top = html.index("ad-slot--top")
        mid = html.index("ad-slot--mid")
        bottom = html.index("ad-slot--bottom")
        self.assertLess(top, mid)
        self.assertLess(mid, bottom)
        for slot_id in ("900001", "900002", "900003"):
            self.assertIn(f'data-ad-slot="{slot_id}"', html)
        self.assertIn(f'data-ad-client="{ADSENSE_CLIENT}"', html)
        # ① directly after the stat strip, ③ right before the footer (in flow)
        self.assertLess(html.index('id="homeMetrics"'), top)
        self.assertLess(bottom, html.index("<footer"))
        self.assertNotIn("adsbygoogle.push({})", html)

    def test_flag_on_without_slot_ids_renders_nothing(self):
        env = {"ADSENSE_INPAGE": "1", "ADSENSE_SLOT_TOP": "", "ADSENSE_SLOT_MID": "", "ADSENSE_SLOT_BOTTOM": ""}
        html = self._home_html(env)
        self.assertEqual(html.count('<ins class="adsbygoogle"'), 0)
        self.assertNotIn("data-ad-slot=", html)

    def test_slot_sizes_mobile_and_pc_match_clean_layout(self):
        # mobile 320x100 / 300x250 / 320x100, PC 728x90
        self.assertIn(".ad-slot--top .adsbygoogle, .ad-slot--bottom .adsbygoogle{width:320px; height:100px}", self.v3_css)
        self.assertIn(".ad-slot--mid .adsbygoogle{width:300px; height:250px}", self.v3_css)
        self.assertIn(".ad-slot--top .adsbygoogle, .ad-slot--mid .adsbygoogle, .ad-slot--bottom .adsbygoogle{width:728px; height:90px}", self.v3_css)

    def test_no_anchor_popup_or_pc_rail_ad_code(self):
        for forbidden in ("ad-anchor", "ad-popup", "ad-rail", "ad-sticky", "sidebar-ad", "skyscraper"):
            self.assertNotIn(forbidden, self.v3_css)
            self.assertNotIn(forbidden, self.layout)
            self.assertNotIn(forbidden, self.index)
        self.assertNotIn("position:fixed", self.v3_css.split("AdSense clean slots")[1].split("horizontal scroll hint")[0])

    def test_ads_script_only_pushes_server_rendered_units(self):
        self.assertIn(".ad-slot .adsbygoogle", self.ads_js)
        self.assertIn("if (!units.length) return;", self.ads_js)
        self.assertIn("window.adsbygoogle.push({})", self.ads_js)

    def test_adsense_ownership_snippet_and_ads_txt_unchanged(self):
        snippet = "adsbygoogle.js?client=" + ADSENSE_CLIENT
        for rel in ("templates/layout.html", "static/pages/about.html", "static/pages/contact.html", "static/pages/privacy.html", "static/pages/terms.html"):
            text = _read(*rel.split("/"))
            self.assertIn(snippet, text, rel)
            self.assertLess(text.index(snippet), text.index("</head>"), rel)
        ads = _read("routes", "pages.py")
        self.assertIn(ADS_TXT_LINE + "\\n", ads)
        # live response body is byte-identical
        import app as app_module
        client = app_module.app.test_client()
        self.assertEqual(client.get("/ads.txt").get_data(as_text=True), ADS_TXT_LINE + "\n")


class MalangiReviewFiveTests(unittest.TestCase):
    """#candora seq 114 — the five review items from 말랑이."""

    @classmethod
    def setUpClass(cls):
        cls.index = _read("templates", "index.html")
        cls.home_js = _read("static", "js", "home.js")
        cls.layout = _read("templates", "layout.html")
        cls.v3_css = _read("static", "css", "v3.css")
        cls.method = _read("templates", "methodology.html")
        cls.scorecard_js = _read("static", "js", "v3-scorecard.js")

    def test_review1_feed_label_is_honest_snapshot_not_live(self):
        # no misleading 실시간 / LIVE wording in the feed template or script
        self.assertNotIn("실시간", self.index)
        self.assertNotIn("LIVE", self.index)
        self.assertNotIn("실시간", self.home_js)
        self.assertNotIn('"LIVE"', self.home_js)
        # label is based on the actual API fetch time + list snapshot
        self.assertIn("API 조회", self.index)
        self.assertIn("API 조회", self.home_js)
        self.assertIn("조회 시점 스냅샷", self.home_js)
        self.assertIn("fetch(\"/api/recent-evaluations?limit=12\"", self.home_js)
        self.assertIn("recentFetchedAt", self.home_js)

    def test_review2_term_in_progress_vs_finished_caution_and_sample_counts(self):
        self.assertIn("비교 주의", self.index)
        self.assertIn("임기 중", self.index)
        self.assertIn("종료 임기", self.index)
        self.assertIn("표본 수", self.index)
        self.assertIn("공약·세부 항목 수", self.index)
        # sample counts displayed per term on cards/rows/scorecard
        self.assertIn("공약 \" + formatInt(st.pledgeCount)", self.home_js)
        self.assertIn("세부 항목 \" + formatInt(st.evaluated)", self.home_js)
        self.assertIn("표본: 공약", self.scorecard_js)
        self.assertIn("임기 중 vs 종료 임기 비교 주의", self.method)

    def test_review3_grade_band_table_public(self):
        for band in ("A+", "80% 이상", "70%", "B+", "60%", "50%", "40% 미만", "D"):
            self.assertIn(band, self.method)
        # home explains the thresholds and links to the public table
        self.assertIn("A+ 80% 이상", self.home_js)
        self.assertIn("D 40% 미만", self.home_js)
        self.assertIn('href="/methodology#grades"', self.index)
        self.assertIn("등급 기준(이행률 = 평균점수÷5×100)", self.home_js)
        self.assertIn("등급 구간표", self.index)

    def test_review4_bottom_nav_scorecard_icon_not_clipped(self):
        tabbar = self.layout.split('<nav class="tabbar"', 1)[1].split("</nav>", 1)[0]
        self.assertIn('aria-label="성적표"', tabbar)
        self.assertIn('href="/scorecard"', tabbar)
        # gauge icon stays inside the 24 viewBox and strokes are never clipped
        self.assertIn('<path d="M3.5 16.5a8.5 8.5 0 1 1 17 0"/>', tabbar)
        self.assertIn('<circle cx="12" cy="16.5" r="1.4"', tabbar)
        self.assertIn("overflow:visible", self.v3_css)
        rule = self.v3_css.split(".tabbar a svg, .tabbar button svg{", 1)[1].split("}", 1)[0]
        self.assertIn("overflow:visible", rule)
        self.assertNotIn("overflow:hidden", rule)

    def test_review5_featured_horizontal_scroll_hint(self):
        self.assertIn('class="h-scroll" id="featuredScroll"', self.index)
        self.assertIn('class="h-scroll-hint"', self.index)
        self.assertIn('id="featuredDots"', self.index)
        self.assertIn("옆으로 넘기면", self.index)
        self.assertIn(".h-scroll::after", self.v3_css)
        self.assertIn("linear-gradient(90deg, rgba(245,244,239,0)", self.v3_css)
        self.assertIn("scroll-snap-type:x mandatory", self.v3_css)
        self.assertIn("function setupScrollHint", self.home_js)
        self.assertIn("can-scroll", self.home_js)


class PreservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = _read("routes", "pages.py")
        cls.layout = _read("templates", "layout.html")
        cls.app_py = _read("app.py")

    def test_sitemap_keeps_all_existing_public_paths_and_appends_methodology(self):
        paths = self.pages.split("_PUBLIC_SITEMAP_PATHS = (", 1)[1].split(")", 1)[0]
        for existing in ('"/"', '"/politicians"', '"/promises"', '"/progress"', '"/elections"',
                         '"/static/pages/about.html"', '"/static/pages/privacy.html"',
                         '"/static/pages/contact.html"', '"/static/pages/terms.html"'):
            self.assertIn(existing, paths)
        self.assertIn('"/methodology"', paths)
        self.assertNotIn('"/hall-of-fame"', paths)
        self.assertNotIn('"/mypage"', paths)
        # no route conflict: /methodology is a real page route
        self.assertIn('@app.route("/methodology")', self.pages)

    def test_sitemap_live_response_contains_all_existing_static_urls(self):
        import app as app_module
        client = app_module.app.test_client()
        with patch.object(app_module, "_supabase_request", side_effect=RuntimeError("offline")):
            resp = client.get("/sitemap.xml")
        self.assertEqual(resp.status_code, 200)
        root = ET.fromstring(resp.get_data(as_text=True))
        locs = [u.findtext("sm:loc", default="", namespaces=SITEMAP_NS) for u in root.findall("sm:url", SITEMAP_NS)]
        for path in ("/", "/politicians", "/promises", "/progress", "/elections",
                     "/static/pages/about.html", "/static/pages/privacy.html",
                     "/static/pages/contact.html", "/static/pages/terms.html",
                     "/methodology"):
            self.assertIn("https://www.candora.kr" + path, locs)

    def test_policy_redirect_routes_still_work(self):
        import app as app_module
        client = app_module.app.test_client()
        for short, target in (("/about", "/static/pages/about.html"), ("/privacy", "/static/pages/privacy.html"),
                              ("/contact", "/static/pages/contact.html"), ("/terms", "/static/pages/terms.html")):
            resp = client.get(short)
            self.assertEqual(resp.status_code, 301, short)
            self.assertTrue(resp.headers.get("Location", "").endswith(target), short)
        for page in ("about", "privacy", "contact", "terms"):
            self.assertEqual(client.get("/static/pages/" + page + ".html").status_code, 200)

    def test_csp_frame_src_google_and_cdn_cache_policy_unchanged(self):
        csp_src = _read("services", "http_security_service.py")
        self.assertIn('"https://www.google.com",', csp_src)
        self.assertIn("frame-ancestors {frame_ancestors}", csp_src)
        self.assertIn('PUBLIC_API_CACHE_S_MAXAGE_SECONDS = max(0, _env_int("PUBLIC_API_CACHE_S_MAXAGE_SECONDS", 1800))', self.app_py)
        self.assertIn('"PUBLIC_API_CACHE_STALE_WHILE_REVALIDATE_SECONDS", 86400', self.app_py)
        import app as app_module
        client = app_module.app.test_client()
        csp = client.get("/healthz").headers.get("Content-Security-Policy", "")
        self.assertTrue(any(p.strip().startswith("frame-src") and "https://www.google.com" in p.split() for p in csp.split(";")))

    def test_hidden_pledge_block_and_public_api_untouched(self):
        # pledges.status='hidden' exclusion is still in the visibility / read paths
        self.assertIn("not.in.(hidden,deleted)", self.pages)
        imports = _read("services", "recent_evaluations_service.py")
        self.assertIn('_HIDDEN_PLEDGE_STATUSES = {"hidden", "deleted"}', imports)


class StatBarAndFeedbackFabPolishTests(unittest.TestCase):
    """2026-12-29 polish: v3 preview stat bar (1 row × 4 cols, number+unit baseline)
    and mobile feedback FAB overlap removed."""

    @classmethod
    def setUpClass(cls):
        cls.index = _read("templates", "index.html")
        cls.layout = _read("templates", "layout.html")
        cls.home_js = _read("static", "js", "home.js")
        cls.feedback_js = _read("static", "js", "feedback-widget.js")
        cls.v3_css = _read("static", "css", "v3.css")

    def test_stat_strip_is_single_row_four_cells_like_v3_preview(self):
        self.assertIn('id="homeMetrics"', self.index)
        for metric in ("elections", "persons", "promises", "evaluated"):
            self.assertIn(f'data-metric="{metric}"', self.index)
        # legacy 2×2 / dt-dd stacked markup is gone
        self.assertNotIn('<dt>정치인</dt>', self.index)
        self.assertNotIn('<dt>평가 항목 (당선인 기준)</dt>', self.index)
        # labels of the preview bar (numbers are filled from the APIs at runtime)
        for label in ("역대 대선", "대통령 당선인 · ", 'data-metric-sub="terms"',
                      'data-metric-sub="target"', 'data-metric-sub="evaluatedRatio"'):
            self.assertIn(label, self.index)
        self.assertNotIn("1,588", self.index)
        # CSS: one row of 4 columns everywhere, number + unit share one baseline
        self.assertIn("grid-template-columns:repeat(4,minmax(0,1fr)); overflow:hidden", self.v3_css)
        self.assertIn(".stat-val{order:1; margin:0; display:flex; align-items:baseline;", self.v3_css)
        self.assertNotIn(".stat-strip{grid-template-columns:repeat(2,minmax(0,1fr))}", self.v3_css)

    def test_stat_bar_values_come_from_public_apis(self):
        self.assertIn('setMetric("elections", formatInt(Object.keys(elections).length), "회")', self.home_js)
        # v3.2 — 15개 임기 → 인물 12명으로 묶어 세고, 라벨에 15개 임기를 함께 표시
        self.assertIn('setMetric("persons", formatInt(Object.keys(personKeys).length), "명")', self.home_js)
        self.assertIn('setMetricSub("terms", formatInt(completedTermRows.length))', self.home_js)
        self.assertIn('setMetric("promises", formatInt(promises.length), "건")', self.home_js)
        self.assertIn('setMetric("evaluated", formatInt(completionRate), "%")', self.home_js)
        self.assertIn('setMetricSub("target", formatInt(targetSum))', self.home_js)
        self.assertIn('setMetricSub("evaluatedRatio", formatInt(evaluatedSum) + " / " + formatInt(targetSum))', self.home_js)
        self.assertIn("function setMetricSub", self.home_js)

    def test_mobile_feedback_fab_hidden_and_footer_button_opens_modal(self):
        # D1 (2026-12-29): the fixed FAB is hidden at every width, PC included; footer button only
        self.assertIn("\n.feedback-fab{display:none}\n", self.v3_css)
        self.assertNotIn("@media (max-width:899px){\n  .feedback-fab{display:none}", self.v3_css)
        foot = self.layout.split("<footer", 1)[1].split("</footer>", 1)[0]
        self.assertIn('class="foot-feedback-btn" data-feedback-open', foot)
        # policy pages stay linked from the v3 footer
        for page in ("about", "privacy", "terms", "contact"):
            self.assertIn(f"pages/{page}.html", foot)
        self.assertIn('document.querySelectorAll("[data-feedback-open]")', self.feedback_js)


if __name__ == "__main__":
    unittest.main()
