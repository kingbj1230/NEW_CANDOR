import os
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8-sig") as f:
        return f.read()


class PoliticianListExploreToolsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browse = _read("static", "js", "browse.js")
        cls.css = _read("static", "css", "browse.css")
        cls.politicians = _read("templates", "politicians.html")
        cls.promises = _read("templates", "promises.html")
        cls.detail = _read("templates", "politician_detail.html")

    def test_election_party_filters_and_sort_controls(self):
        self.assertIn('id="politicianElectionFilter"', self.politicians)
        self.assertIn('id="politicianPartyFilter"', self.politicians)
        self.assertIn('id="politicianSortSelect"', self.politicians)
        self.assertIn('<option value="name" selected>이름순</option>', self.politicians)
        self.assertIn('id="politicianFilterResetBtn"', self.politicians)
        self.assertIn('id="politicianResultCount"', self.politicians)
        self.assertIn("function populatePoliticianElectionFilter", self.browse)
        self.assertIn("function populatePoliticianPartyFilter", self.browse)
        self.assertIn("function sortPoliticians", self.browse)
        self.assertIn('sortMode === "recent"', self.browse)
        self.assertIn('sortMode === "party"', self.browse)
        self.assertIn("전체 ${cachedPoliticians.length}명 중", self.browse)

    def test_party_basis_is_latest_election(self):
        # party comes from the most recent election link, not current party.
        self.assertIn("정당 (최근 선거 기준)", self.politicians)
        self.assertIn("정당 필터는 최근 선거 당시 정당 기준", self.politicians)
        self.assertIn("정당 (표시 선거)", self.browse)

    def test_report_button_is_quiet_text_button(self):
        self.assertIn("report-btn report-btn-quiet", self.browse)
        self.assertIn("정보 신고", self.browse)
        self.assertIn(".report-btn-quiet", self.css)
        self.assertIn("background: transparent", self.css)

    def test_action_chips_have_large_touch_area(self):
        self.assertIn("min-height: 44px", self.css)
        self.assertIn("min-width: 52px", self.css)

    def test_static_asset_versions_bumped(self):
        for tpl in (self.politicians, self.promises):
            self.assertIn("css/browse.css', v='20261225r1'", tpl)
            self.assertIn("js/browse.js', v='20261228r2'", tpl)
        self.assertIn("css/browse.css', v='20261225r1'", self.detail)


if __name__ == "__main__":
    unittest.main()
