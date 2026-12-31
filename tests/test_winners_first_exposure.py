import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class WinnersFirstExposureTests(unittest.TestCase):
    """Winners-first default exposure (2026-12-21 user direction).

    - Politician list and pledge explore default to winners only.
    - Selecting an election shows everyone who ran in it.
    - A 전체 보기 scope keeps losing candidates reachable.
    - Home topic counts are winner-only so they match the list.
    """

    @classmethod
    def setUpClass(cls):
        cls.politicians = _read(os.path.join("templates", "politicians.html"))
        cls.promises = _read(os.path.join("templates", "promises.html"))
        cls.index = _read(os.path.join("templates", "index.html"))
        cls.browse_js = _read(os.path.join("static", "js", "browse.js"))
        cls.home_js = _read(os.path.join("static", "js", "home.js"))

    def test_scope_toggle_present_and_defaults_to_winners(self):
        for tpl, field in ((self.politicians, "politicianScopeFilter"),
                           (self.promises, "promiseScopeFilter")):
            self.assertIn(f'id="{field}"', tpl)
            self.assertIn('<option value="winners" selected>당선자만</option>', tpl)
            self.assertIn('<option value="all">전체 보기</option>', tpl)

    def test_winner_detection_uses_result_field(self):
        self.assertIn("function isWinnerResultValue(value)", self.browse_js)
        self.assertIn('normalized.includes("당선")', self.browse_js)
        # Pledge rows carry result directly; politician rows are
        # confirmed through the overview candidate-election rows.
        self.assertIn("isWinnerResultValue(row.result)", self.browse_js)
        self.assertIn("function politicianIsWinner(row)", self.browse_js)
        self.assertIn('CandoraOverview.fetchAll("")', self.browse_js)

    def test_election_selection_shows_all_candidates(self):
        # Politicians: election selection lifts the winners scope and
        # matches every candidate-election row of that election.
        self.assertIn("const scopeMatched = Boolean(election) || scope === \"all\"", self.browse_js)
        self.assertIn("electionCandidateIds.has(String(c.id || \"\"))", self.browse_js)
        # Promises: election (or a specific politician) lifts it too.
        self.assertIn('const scopeMatched = scope === "all" || Boolean(electionId) || Boolean(candidateId)',
                      self.browse_js)

    def test_principle_explained_in_ui_copy(self):
        self.assertIn("기본으로 당선된 정치인만 표시합니다", self.politicians)
        self.assertIn("선거를 선택하면 해당 선거에 나온 후보 전체를 볼 수 있습니다", self.politicians)
        self.assertIn("기본으로 당선된 정치인의 공약만 표시합니다", self.promises)
        self.assertIn("선거를 선택하면 해당 선거 후보 전체의 공약을 볼 수 있습니다", self.promises)

    def test_home_topic_counts_are_winner_only(self):
        self.assertNotIn("renderTopics", self.home_js)
        self.assertNotIn("homeTopics", self.index)
        self.assertIn("당선인 기준", self.index)

    def test_static_asset_versions_bumped(self):
        self.assertIn("js/browse.js', v='20261228r2'", self.politicians)
        self.assertIn("js/browse.js', v='20261228r2'", self.promises)
        self.assertIn("js/home.js', v='20261229r4'", self.index)


if __name__ == "__main__":
    unittest.main()
