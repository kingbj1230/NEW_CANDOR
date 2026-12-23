import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class AdsenseApplicationPrepTests(unittest.TestCase):
    """AdSense application prep, round 2 (apply within the week).

    Terms are published, the privacy policy discloses ad cookies,
    major pages carry description/OG metadata, and the hall of fame
    no longer advertises itself as under construction in the menu.
    BETA wording stays until evaluations are finished.
    """

    @classmethod
    def setUpClass(cls):
        cls.layout = _read(os.path.join("templates", "layout.html"))
        cls.index = _read(os.path.join("templates", "index.html"))
        cls.hall = _read(os.path.join("templates", "hall_of_fame.html"))
        cls.pages = _read(os.path.join("routes", "pages.py"))
        cls.app = _read("app.py")
        cls.terms = _read(os.path.join("static", "pages", "terms.html"))
        cls.privacy = _read(os.path.join("static", "pages", "privacy.html"))
        cls.about = _read(os.path.join("static", "pages", "about.html"))
        cls.contact = _read(os.path.join("static", "pages", "contact.html"))

    def test_terms_published_with_effective_date_and_footer_link(self):
        self.assertIn("이용약관", self.terms)
        self.assertIn("시행일: 2026-12-21", self.terms)
        self.assertIn("candor.support@gmail.com", self.terms)
        self.assertNotIn("검토용 초안", self.terms)
        self.assertNotIn("게시 시 확정", self.terms)
        self.assertIn("pages/terms.html", self.layout)
        self.assertIn('"/static/pages/terms.html"', self.pages)
        self.assertIn('"terms": {"filename": "terms.html", "label": "이용약관"}', self.app)

    def test_terms_cover_account_deletion_and_report_handling(self):
        self.assertIn("계정 삭제를 원하는 이용자", self.terms)
        self.assertIn("본인 확인 절차", self.terms)
        self.assertIn("임시로 비공개될 수 있습니다", self.terms)
        self.assertIn("복원, 수정, 비공개 또는 삭제", self.terms)

    def test_privacy_discloses_ad_cookies_and_opt_out(self):
        self.assertIn("쿠키와 광고", self.privacy)
        self.assertIn("Google AdSense를 비롯한 제3자 광고 업체", self.privacy)
        self.assertIn("https://adssettings.google.com/", self.privacy)
        self.assertIn("브라우저 설정에서 쿠키 저장을 거부", self.privacy)
        self.assertIn("시행일: 2026-12-24", self.privacy)

    def test_hall_of_fame_menu_hidden_before_adsense(self):
        self.assertNotIn(">명예의 전당</a>", self.layout)
        self.assertNotIn('href="/hall-of-fame"', self.layout)
        self.assertNotIn("명예의 전당 (준비 중)", self.layout)
        self.assertNotIn("준비 중", self.hall)
        sitemap_paths = self.pages.split("_PUBLIC_SITEMAP_PATHS")[1].split(")")[0]
        self.assertNotIn('"/hall-of-fame"', sitemap_paths)

    def test_major_pages_have_description_and_og_metadata(self):
        for marker in (
            'name="description"',
            'property="og:title"',
            'property="og:description"',
            'property="og:url"',
            'name="twitter:card"',
        ):
            self.assertIn(marker, self.layout)
        for page in (self.about, self.privacy, self.contact, self.terms):
            self.assertIn('name="description"', page)
            self.assertIn('property="og:title"', page)
            self.assertIn('property="og:description"', page)

    def test_home_core_copy_is_server_rendered_and_beta_kept(self):
        self.assertIn("지금 누가 무엇을 약속했고", self.index)
        self.assertIn("법률소비자연맹 방식의 0~5점 단일 점수", self.index)
        self.assertIn("평가를 믿을 수 있게", self.index)
        self.assertIn("<noscript>", self.index)
        self.assertIn("BETA", self.index)


if __name__ == "__main__":
    unittest.main()
