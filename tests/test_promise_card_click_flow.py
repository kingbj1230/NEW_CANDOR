import os
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8-sig") as f:
        return f.read()


class PromiseCardClickFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browse = _read("static", "js", "browse.js")
        cls.detail_js = _read("static", "js", "politicianDetail.js")
        cls.promises = _read("templates", "promises.html")
        cls.politicians = _read("templates", "politicians.html")
        cls.detail_tpl = _read("templates", "politician_detail.html")

    def test_card_click_sends_ce_and_pledge_params(self):
        self.assertIn('query.set("ce", candidateElectionId)', self.browse)
        self.assertIn('query.set("pledge", pledgeId)', self.browse)

    def test_detail_reads_target_params(self):
        self.assertIn("new URLSearchParams(window.location.search", self.detail_js)
        self.assertIn('detailUrlParams.get("ce")', self.detail_js)
        self.assertIn('detailUrlParams.get("pledge")', self.detail_js)

    def test_target_pledge_and_section_open(self):
        self.assertIn("function isTargetPledge", self.detail_js)
        self.assertIn("sectionMatchesTarget", self.detail_js)
        # Target pledge card renders open; without a target the latest
        # elected section opens, falling back to first when there is no winner.
        self.assertIn("hasTarget ? sectionMatchesTarget : representative ? section === representative : index === 0", self.detail_js)

    def test_target_pledge_scrolls_into_view(self):
        self.assertIn("function scrollToTargetPledge", self.detail_js)
        self.assertIn("scrollIntoView", self.detail_js)
        self.assertIn("scrollToTargetPledge();", self.detail_js)

    def test_list_state_saved_and_restored(self):
        self.assertIn("PROMISE_LIST_STATE_KEY", self.browse)
        self.assertIn("function savePromiseListState", self.browse)
        self.assertIn("function restorePromiseListState", self.browse)
        self.assertIn("restorePromiseListState();", self.browse)
        # Scroll is only restored on back/forward navigation.
        self.assertIn('"back_forward"', self.browse)

    def test_static_versions_bumped(self):
        self.assertIn("js/browse.js', v='20261228r2'", self.promises)
        self.assertIn("js/browse.js', v='20261228r2'", self.politicians)
        self.assertIn("js/politicianDetail.js', v='20261228r2'", self.detail_tpl)


if __name__ == "__main__":
    unittest.main()
