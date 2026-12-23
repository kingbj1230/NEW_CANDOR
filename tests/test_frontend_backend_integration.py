"""Frontend integration with backend Bundle 1-3 fields.

evaluated_count separates unevaluated pledges from evaluated zeros,
ever_elected drives winners-first exposure, BETA is gone after the
evaluation completion, and /election can create 국회의원 elections.
"""

import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8-sig")


class FrontendBackendIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browse = read("static/js/browse.js")
        cls.promises = read("templates/promises.html")
        cls.politicians = read("templates/politicians.html")
        cls.index = read("templates/index.html")
        cls.progress = read("templates/progress.html")
        cls.election = read("templates/election.html")
        cls.election_js = read("static/js/election-admin.js")

    def test_unevaluated_separated_from_zero(self):
        self.assertIn("function promiseIsEvaluated(row)", self.browse)
        self.assertIn('status === "unevaluated"', self.browse)
        self.assertIn('<option value="unevaluated">미평가</option>', self.promises)
        self.assertIn("미평가 공약은 0점과 구분해", self.promises)

    def test_ever_elected_drives_winners_first(self):
        self.assertIn("row?.ever_elected", self.browse)

    def test_beta_removed_and_static_summary(self):
        self.assertNotIn("BETA", self.index)
        self.assertIn("역대 대통령 선거 당선자의 공약과 이행 평가를 공개", self.index)
        self.assertIn("역대 대통령 당선 임기의 공약 이행 점수", self.index)

    def test_list_pages_have_static_summary(self):
        self.assertIn("역대 대통령 선거 당선자의 공약과 세부 항목별 이행 점수", self.promises)
        self.assertIn("당선된 정치인의 선거 이력과 공약 이행 평가", self.politicians)
        self.assertIn("불러오는 중", self.progress)
        self.assertNotIn('<span id="overviewCountLabel">0건</span>', self.progress)

    def test_election_type_selectable(self):
        self.assertIn('<select id="electionType"', self.election)
        self.assertIn('<option value="국회의원">국회의원</option>', self.election)
        self.assertIn("formatElectionTitle", self.election_js)
        self.assertIn('formData.get("election_type")', self.election_js)

    def test_district_input_ui(self):
        self.assertIn('id="linkDistrict" name="district"', self.election)
        self.assertIn('formData.get("district")', self.election_js)
        self.assertIn("row.district", self.election_js)

    def test_static_versions_bumped(self):
        self.assertIn("js/browse.js', v='20261222r12'", self.promises)
        self.assertIn("js/browse.js', v='20261222r12'", self.politicians)
        self.assertIn("js/election-admin.js', v='20261222r5'", self.election)


if __name__ == "__main__":
    unittest.main()
