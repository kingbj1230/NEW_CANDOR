"""정치인 사진 + 점수 막대 (2026-12-23, 프론트/UI만).

- 홈 현 대통령·역대 랭킹: candidate_image 썸네일, 없으면 이니셜 자리
- 정치인 상세 헤더: 사진 크게, 임기(선거)별 점수 막대 + 평가 n/N
- 사진 톤은 CSS grayscale로 통일, loading=lazy + width/height
- 미평가는 막대 없이 '미평가' 라벨 (0으로 그리지 않음)
- 정적 파일 ?v= 버전 범프 (1년 immutable 캐시)
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


class PhotoScoreBarsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home_js = read("static", "js", "home.js")
        cls.index_css = read("static", "css", "index.css")
        cls.index_tpl = read("templates", "index.html")
        cls.detail_js = read("static", "js", "politicianDetail.js")
        cls.browse_css = read("static", "css", "browse.css")
        cls.detail_tpl = read("templates", "politician_detail.html")

    def test_home_uses_candidate_image_with_lazy_sized_avatar(self):
        self.assertIn("candidate_image", self.home_js)
        self.assertIn("home-avatar", self.home_js)
        self.assertIn('loading="lazy"', self.home_js)
        self.assertIn('width="', self.home_js)
        self.assertIn("home-avatar-empty", self.home_js)  # 이니셜 자리

    def test_home_current_and_ranking_both_show_photo(self):
        self.assertNotIn("home-avatar-current", self.home_js)
        self.assertIn("renderFeatured", self.home_js)
        self.assertIn("home-avatar-rank", self.home_js)

    def test_photo_tone_unified_grayscale(self):
        self.assertIn("grayscale(85%)", self.index_css)
        self.assertIn("grayscale(85%)", self.browse_css)

    def test_unevaluated_has_no_bar(self):
        # 홈: 미평가면 막대 대신 라벨
        unranked = self.home_js.split("var unrankedRows", 1)[1].split("var cohortNote", 1)[0]
        self.assertIn("미평가", unranked)
        self.assertNotIn("scoreBarMarkup", unranked)
        self.assertIn("미평가", self.home_js)
        # 상세: 세부 항목 미평가도 width:0 막대를 그리지 않는다
        self.assertNotIn("score-bar-fill pending", self.detail_js)
        self.assertIn("term-unevaluated", self.detail_js)

    def test_detail_header_photo_large_lazy(self):
        self.assertIn("politician-photo", self.detail_js)
        self.assertIn('width="120"', self.detail_js)
        self.assertIn('loading="lazy"', self.detail_js)
        self.assertIn("120px", self.browse_css)

    def test_detail_term_score_bar_with_counts(self):
        self.assertIn("termScoreMarkup", self.detail_js)
        self.assertIn("data-term-score", self.detail_js)
        self.assertIn("candidate_election_id", self.detail_js)
        self.assertIn("CandoraOverview.fetchAll(scope)", self.detail_js)
        self.assertIn("term-score-bar", self.browse_css)
        # 평가 건수 n/N 병기
        self.assertIn("evaluated_count", self.detail_js)
        self.assertIn("target_count", self.detail_js)

    def test_static_versions_bumped(self):
        self.assertIn("css/index.css', v='20261229r1'", self.index_tpl)
        self.assertIn("js/home.js', v='20261229r4'", self.index_tpl)
        self.assertIn("css/browse.css', v='20261225r1'", self.detail_tpl)
        self.assertIn("js/politicianDetail.js', v='20261228r2'", self.detail_tpl)
        for tpl in ("politicians.html", "promises.html"):
            self.assertIn("css/browse.css', v='20261225r1'", read("templates", tpl))


if __name__ == "__main__":
    unittest.main()
