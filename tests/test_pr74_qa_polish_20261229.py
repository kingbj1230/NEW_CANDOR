"""PR #74 final QA polish (2026-12-29, Draft — merge forbidden).

Pins the last-round fixes before the v3 review:
- F1 quick search chip keeps the home search dropdown open
- F2 citation toast is short and wraps inside the viewport
- D1 the fixed feedback FAB is hidden at every width (PC included); the footer
  "의견 보내기" button opens the same modal
- D2 footer link columns stack vertically
- D4 "세부 항목 N개" stays on one line inside the featured card meta
- F5/F6/D8 the assembly tab label and empty-state copy are public-facing and no
  longer expose internal env var names or PDF sourcing notes
- D7 the 404 page keeps the .wrap gutter and vertical padding
- dead code cleanup: index.css only keeps the still-used home classes,
  v3.css has no rules for unused classes left, termLabel() is gone
"""
import os
import re
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8-sig") as fh:
        return fh.read()


class HomeSearchAndQuoteToastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home_js = _read("static", "js", "home.js")
        cls.quote_js = _read("static", "js", "v3-quote.js")
        cls.v3_css = _read("static", "css", "v3.css")

    def test_f1_quick_chip_click_is_exempt_from_document_close_handler(self):
        handler = self.home_js.split('document.addEventListener("click", function (ev) {', 1)[1].split("});", 1)[0]
        self.assertIn('ev.target.closest("[data-v3-quick]")', handler)
        self.assertIn("return;", handler)

    def test_f2_quote_toast_uses_short_message_not_the_full_quote(self):
        self.assertIn('"인용 문구를 복사했어요"', self.quote_js)
        self.assertNotIn('"인용 문구를 복사했어요: " + text', self.quote_js)
        toast_rule = self.v3_css.split("\n.toast{", 1)[1].split("}", 1)[0]
        self.assertIn("max-width:calc(100vw - 32px)", toast_rule)
        self.assertIn("white-space:normal", toast_rule)
        self.assertIn("word-break:keep-all", toast_rule)
        self.assertNotIn("white-space:nowrap", toast_rule)


class LayoutPolishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v3_css = _read("static", "css", "v3.css")
        cls.index = _read("templates", "index.html")
        cls.home_js = _read("static", "js", "home.js")
        cls.layout = _read("templates", "layout.html")
        cls.error_404 = _read("templates", "error_404.html")

    def test_d1_fixed_fab_hidden_for_pc_too_footer_button_stays(self):
        self.assertIn("\n.feedback-fab{display:none}\n", self.v3_css)
        self.assertNotIn("@media (max-width:899px){\n  .feedback-fab{display:none}", self.v3_css)
        foot = self.layout.split("<footer", 1)[1].split("</footer>", 1)[0]
        self.assertIn('class="foot-feedback-btn" data-feedback-open', foot)
        # feedback-widget.js still needs the element to bind its handlers
        self.assertIn('id="feedbackFabBtn"', self.layout)

    def test_d2_footer_columns_are_vertical_lists(self):
        self.assertIn(".v3-footer .foot-col a{min-height:36px; display:flex; align-items:center; width:fit-content}", self.v3_css)
        links_rule = self.v3_css.split(".v3-footer .app-footer-links{", 1)[1].split("}", 1)[0]
        self.assertIn("flex-direction:column", links_rule)
        self.assertIn("align-items:flex-start", links_rule)
        self.assertNotIn("display:inline-flex", self.v3_css.split(".v3-footer .app-footer-links a{", 1)[1].split("}", 1)[0])

    def test_d4_featured_card_meta_groups_sample_count(self):
        self.assertIn('<span class=\\"pcard-meta-keep\\">세부 항목 ', self.home_js)
        self.assertIn(".pcard-meta-keep{white-space:nowrap}", self.v3_css)

    def test_f5_assembly_tab_label_is_open_copy(self):
        self.assertIn('data-v3-tab="asm" role="tab" aria-selected="false">국회의원 <span>정원 300석</span>', self.index)
        self.assertNotIn("공개 준비 중", self.index)
        self.assertNotIn("공개 준비 중", self.home_js)
        self.assertNotIn("공개 준비 중", self.v3_css)

    def test_f6_d8_internal_env_name_and_pdf_note_removed(self):
        self.assertNotIn("PUBLIC_ALLOWED_ELECTION_TYPES", self.index)
        self.assertNotIn("PUBLIC_ALLOWED_ELECTION_TYPES", self.home_js)
        self.assertNotIn("1차 공약집", self.index)
        self.assertNotIn("공개 설정이", self.index)
        self.assertIn("국회의원 공약 데이터를 지역별로 확인할 수 있습니다", self.index)
        self.assertIn("국회의원 공약 데이터는 평가가 완료된 공약부터 차례로 공개됩니다", self.home_js)

    def test_d7_404_page_has_wrap_gutter_and_padding(self):
        self.assertIn('<div class="wrap error-404">', self.error_404)
        self.assertIn('aria-labelledby="errorNotFoundTitle"', self.error_404)
        self.assertIn(".error-404{padding-top:28px; padding-bottom:44px}", self.v3_css)
        self.assertIn(".error-404{padding-top:44px; padding-bottom:64px}", self.v3_css)


class DeadCodeCleanupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index_css = _read("static", "css", "index.css")
        cls.v3_css = _read("static", "css", "v3.css")
        cls.scorecard_js = _read("static", "js", "v3-scorecard.js")
        corpus = ""
        for base in ("templates", "static/js", "static/pages"):
            for dirpath, _dirs, files in os.walk(os.path.join(ROOT, base)):
                for name in files:
                    if name.endswith((".html", ".js")):
                        corpus += _read(os.path.relpath(os.path.join(dirpath, name), ROOT)) + "\n"
        cls.corpus = corpus

    def test_index_css_keeps_only_used_home_classes(self):
        classes = sorted(set(re.findall(r"\.(home-[A-Za-z0-9_-]+)", self.index_css)))
        self.assertEqual(
            classes,
            [
                "home-admin-panel", "home-avatar", "home-avatar-current", "home-avatar-empty",
                "home-avatar-rank", "home-cta-panel", "home-current-head", "home-current-loading",
                "home-current-main", "home-current-name", "home-current-score", "home-current-sub",
                "home-ranking-skeleton", "home-skeleton", "home-trust-grid", "home-trust-item",
                "home-unevaluated",
            ],
        )
        for name in classes:
            self.assertRegex(self.corpus, r"(?<![A-Za-z0-9_-])" + re.escape(name) + r"(?![A-Za-z0-9_-])")
        # old phase-B home rules are gone
        for dead in (".home-hero", ".home-metrics", ".home-rank-row", ".home-tracking-card", ".home-card-grid"):
            self.assertNotIn(dead, self.index_css)

    def test_v3_css_has_no_rules_for_unused_classes(self):
        css = re.sub(r"/\*.*?\*/", "", self.v3_css, flags=re.S)
        classes = sorted(set(re.findall(r"\.([A-Za-z_][A-Za-z0-9_-]*)", css)))
        unused = [c for c in classes
                  if not re.search(r"(?<![A-Za-z0-9_-])" + re.escape(c) + r"(?![A-Za-z0-9_-])", self.corpus)]
        self.assertEqual(unused, [])

    def test_v3_css_has_no_duplicate_selectors_per_context(self):
        # only the two :root variable blocks (different custom properties) may repeat
        self.assertEqual(self.v3_css.count("\n:root{"), 1)

    def test_term_label_helper_removed(self):
        self.assertNotIn("function termLabel", self.scorecard_js)
        self.assertNotIn("termLabel(", self.scorecard_js)
        self.assertIn("function termNo", self.scorecard_js)


if __name__ == "__main__":
    unittest.main()
