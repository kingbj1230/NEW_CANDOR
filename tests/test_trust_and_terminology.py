import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class TrustAndTerminologyTests(unittest.TestCase):
    """P2 trust/terminology polish.

    The about page must explain who operates the service and how pledges
    are scored, static pages keep the main navigation, and public labels
    use 정치인/세부 항목 instead of 후보/노드 internal wording.
    """

    @classmethod
    def setUpClass(cls):
        cls.about = _read(os.path.join("static", "pages", "about.html"))
        cls.privacy = _read(os.path.join("static", "pages", "privacy.html"))
        cls.contact = _read(os.path.join("static", "pages", "contact.html"))
        cls.static_css = _read(os.path.join("static", "css", "v3-policy.css"))
        cls.layout = _read(os.path.join("templates", "layout.html"))
        cls.promises = _read(os.path.join("templates", "promises.html"))
        cls.politicians = _read(os.path.join("templates", "politicians.html"))
        cls.progress = _read(os.path.join("templates", "progress.html"))
        cls.home = _read(os.path.join("templates", "index.html"))
        cls.hall = _read(os.path.join("templates", "hall_of_fame.html"))
        cls.progress_js = _read(os.path.join("static", "js", "progress-admin.js"))
        cls.browse_js = _read(os.path.join("static", "js", "browse.js"))
        cls.detail_js = _read(os.path.join("static", "js", "politicianDetail.js"))

    def test_about_explains_operator_and_evaluation_criteria(self):
        self.assertIn("운영 주체", self.about)
        self.assertIn('id="evaluation-criteria"', self.about)
        self.assertIn("5점 만점", self.about)
        self.assertIn("미평가", self.about)
        self.assertIn('href="/methodology"', self.about)
        self.assertIn("공식 판정이 아닙니다", self.about)

    def test_static_pages_keep_main_navigation(self):
        for page in (self.about, self.privacy, self.contact):
            self.assertIn('class="topbar v3-topbar"', page)
            for route in ("/", "/scorecard", "/compare", "/methodology"):
                self.assertIn(f'href="{route}"', page)
            for route in ("/promises", "/politicians", "/progress", "/elections"):
                self.assertNotIn(f'href="{route}"', page)
            self.assertIn("v3-policy.css?v=20270101r1", page)
        self.assertIn(".policy-nav", self.static_css)

    def test_progress_links_to_evaluation_criteria(self):
        self.assertIn("/static/pages/about.html#evaluation-criteria", self.progress)
        self.assertIn("평가 기준 보기", self.progress)

    def test_public_labels_use_politician_not_candidate(self):
        self.assertIn("전체 정치인", self.promises)
        self.assertIn("정치인 이름순", self.promises)
        self.assertNotIn("전체 후보", self.promises)
        self.assertNotIn("후보 이름순", self.promises)
        self.assertIn("전체 정치인", self.browse_js)
        self.assertIn("정치인 정보 없음", self.browse_js)
        self.assertIn("정치인·선거별 역대 이행률", self.progress)
        # Home / hall / progress summary use 정치인 too; registration
        # wording (후보자 등록) intentionally stays.
        self.assertIn("정치인·공약·지역구 검색", self.home)
        self.assertIn("후보자 등록", self.home)
        self.assertNotIn("후보 상세", self.home)
        self.assertNotIn("후보와 선거", self.home)
        self.assertIn("정치인별 평균 점수", self.hall)
        self.assertNotIn("후보별 평균 점수", self.hall)
        self.assertIn("평가가 있는 정치인·선거", self.progress_js)
        self.assertNotIn("후보·선거", self.progress_js)

    def test_internal_node_wording_replaced(self):
        self.assertIn("전체 구성 항목 ${nodeCount}개", self.detail_js)
        self.assertNotIn("노드 ${nodeCount}개", self.detail_js)
        self.assertNotIn('"노드 없음"', self.detail_js)

    def test_locked_registration_menu_explains_login(self):
        # v3.2 — 등록 진입은 로그인 잠금 배너 대신 관리자(role=admin) 전용 게이트로 숨긴다.
        self.assertIn("data-admin-only", self.layout)
        self.assertIn('id="btnAdminRegister"', self.layout)
        self.assertNotIn("app-nav-lock-chip", self.layout)
        self.assertNotIn("data-locked-nav-link", self.layout)


if __name__ == "__main__":
    unittest.main()
