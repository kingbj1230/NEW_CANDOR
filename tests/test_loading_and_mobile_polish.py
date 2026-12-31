import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class LoadingAndMobilePolishTests(unittest.TestCase):
    """P1 loading experience + mobile polish + UI performance.

    Lists used to paint blank until the API returned, the detail page
    showed the same loading sentence twice, and the green "loaded"
    banner stayed on screen forever. The home hero also lost its
    horizontal gutter on mobile, and the floating feedback button
    covered the footer contact link.
    """

    @classmethod
    def setUpClass(cls):
        cls.browse_js = _read(os.path.join("static", "js", "browse.js"))
        cls.detail_js = _read(os.path.join("static", "js", "politicianDetail.js"))
        cls.browse_css = _read(os.path.join("static", "css", "browse.css"))
        cls.index_css = _read(os.path.join("static", "css", "index.css"))
        cls.main_css = _read(os.path.join("static", "css", "main.css"))
        cls.layout = _read(os.path.join("templates", "layout.html"))
        cls.index_tpl = _read(os.path.join("templates", "index.html"))
        cls.politicians_tpl = _read(os.path.join("templates", "politicians.html"))
        cls.promises_tpl = _read(os.path.join("templates", "promises.html"))
        cls.detail_tpl = _read(os.path.join("templates", "politician_detail.html"))

    def test_list_templates_ship_skeleton_cards(self):
        for tpl in (self.politicians_tpl, self.promises_tpl):
            self.assertIn("browse-skeleton-card", tpl)
            self.assertIn("browse-loading-label", tpl)

    def test_browse_js_renders_skeleton_while_loading(self):
        self.assertIn("function renderBrowseSkeleton", self.browse_js)
        self.assertIn('renderBrowseSkeleton("politicianList"', self.browse_js)
        self.assertIn('renderBrowseSkeleton("promiseList"', self.browse_js)
        self.assertIn(".browse-skeleton-card {", self.browse_css)
        self.assertIn("@keyframes browse-skeleton-shimmer", self.browse_css)

    def test_success_banner_auto_dismisses(self):
        self.assertIn("browseMessageTimer", self.browse_js)
        self.assertIn("detailMessageTimer", self.detail_js)
        self.assertIn('type === "success"', self.browse_js)
        self.assertIn('type === "success"', self.detail_js)

    def test_detail_loading_message_not_duplicated(self):
        # The loading card already says it; the banner must not repeat it.
        self.assertNotIn('setMessage("정치인 정보를 불러오는 중입니다..."', self.detail_js)
        self.assertIn("politicianDetailLoading", self.detail_tpl)

    def test_detail_requests_run_in_parallel(self):
        self.assertIn("Promise.all([syncLoginState(), reloadData()])", self.detail_js)

    def test_home_hero_keeps_horizontal_gutter(self):
        # v3 home (2026-12-29): the phase-B hero rules were cleaned out of index.css;
        # the v3 shell now owns the side gutter (.wrap) and keep-all copy.
        v3_css = _read(os.path.join("static", "css", "v3.css"))
        self.assertIn(".wrap{max-width:1200px; margin:0 auto; padding:0 16px}", v3_css)
        self.assertIn(".wrap{padding:0 32px}", v3_css)
        self.assertIn("word-break:keep-all", v3_css)

    def test_feedback_fab_does_not_cover_footer(self):
        self.assertIn('class="bg-white border-top app-footer"', self.layout)
        # Bootstrap py-4 padding is !important and would override the
        # footer bottom clearance, letting the FAB cover the links.
        self.assertNotIn("py-4 app-footer", self.layout)
        self.assertIn(".app-footer {", self.main_css)
        self.assertIn("padding-bottom: calc(5rem + env(safe-area-inset-bottom, 0px));", self.main_css)
        self.assertIn("env(safe-area-inset-bottom", self.main_css)

    def test_promise_list_banner_is_persistent_info_not_success(self):
        # The promises page intentionally shows a persistent info banner
        # explaining the random-10 default, unlike the politicians page
        # success banner that auto-dismisses.
        self.assertIn(
            'setBrowseMessage("최근 선거 공약부터 표시됩니다. 검색과 필터로 좁혀 보세요.", "info")',
            self.browse_js,
        )

    def test_render_blocking_reduced(self):
        # Bootstrap bundle no longer blocks parsing in <head>.
        self.assertIn("<script defer src=\"https://cdn.jsdelivr.net/npm/bootstrap@", self.layout)
        # SUIT font moved out of the CSS @import chain into <link> tags
        # that load in parallel with the page stylesheet.
        self.assertNotIn("@import", self.browse_css)
        for tpl in (self.politicians_tpl, self.promises_tpl, self.detail_tpl):
            self.assertIn("family=SUIT", tpl)

    def test_politician_images_lazy_load(self):
        self.assertIn('loading="lazy" decoding="async"', self.browse_js)

    def test_static_asset_versions_bumped(self):
        # 1-year immutable cache: changed css/js need a fresh ?v= value.
        self.assertIn("css/main.css', v='20261221r3'", self.layout)
        self.assertIn("css/index.css', v='20261229r1'", self.index_tpl)
        for tpl in (self.politicians_tpl, self.promises_tpl, self.detail_tpl):
            self.assertIn("css/browse.css', v='20261225r1'", tpl)
        self.assertIn("js/browse.js', v='20261228r2'", self.politicians_tpl)
        self.assertIn("js/browse.js', v='20261228r2'", self.promises_tpl)
        self.assertIn("js/politicianDetail.js', v='20261228r2'", self.detail_tpl)


if __name__ == "__main__":
    unittest.main()
