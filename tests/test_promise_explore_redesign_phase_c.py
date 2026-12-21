import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class PromiseExploreRedesignPhaseCTests(unittest.TestCase):
    """Redesign phase C: promise explore.

    Pins the phase C contracts:
    - Filter hierarchy 직책 → 선거 → 지역구(숨김) → 정당 → 주제 → 상태,
      with the office axis derived from election_type so 국회의원 data
      slots in without restructuring.
    - Home topic counts and the list topic filter share one predicate;
      the topic travels via ?topic= instead of a keyword search.
    - The status filter is score bands and the UI honestly says
      미평가/0점 cannot be separated in list data yet.
    - Existing behaviour (count, reset, card click, back-restore,
      cache) is untouched.
    """

    @classmethod
    def setUpClass(cls):
        cls.promises = _read(os.path.join("templates", "promises.html"))
        cls.browse_js = _read(os.path.join("static", "js", "browse.js"))
        cls.browse_css = _read(os.path.join("static", "css", "browse.css"))
        cls.home_js = _read(os.path.join("static", "js", "home.js"))

    def test_filter_hierarchy_and_office_axis(self):
        for field_id in (
            "promiseOfficeFilter",
            "promiseElectionFilter",
            "promiseDistrictFilter",
            "promisePartyFilter",
            "promiseCategoryFilter",
            "promiseStatusFilter",
            "promiseCandidateFilter",
            "promiseSortSelect",
        ):
            self.assertIn(f'id="{field_id}"', self.promises)
        # District stays hidden until the data column exists.
        self.assertIn('id="promiseDistrictField" hidden', self.promises)
        self.assertIn("function promiseOfficeLabel(row)", self.browse_js)
        self.assertIn('type.includes("국회")', self.browse_js)
        self.assertIn('return "국회의원"', self.browse_js)
        self.assertIn("populateOfficeFilter", self.browse_js)
        self.assertIn("populatePartyFilter", self.browse_js)

    def test_topic_groups_shared_predicate_with_home(self):
        self.assertIn("PROMISE_TOPIC_GROUPS", self.browse_js)
        self.assertIn("function promiseMatchesTopic(row, label)", self.browse_js)
        self.assertIn("category.includes(keyword)", self.browse_js)
        # Home count uses the same category-keyword predicate and hands
        # the topic over in the URL, not as a title keyword search.
        self.assertIn("category.indexOf(keyword)", self.home_js)
        self.assertIn('"/promises?topic="', self.home_js)
        self.assertNotIn("data-home-topic", self.home_js)
        self.assertIn('get("topic")', self.browse_js)
        # Topic options show the same counts as the home entry.
        self.assertIn("전체 주제", self.promises)
        self.assertIn("건)</option>", self.browse_js)

    def test_status_filter_score_bands_and_honest_note(self):
        for value in ("high", "mid-high", "mid-low", "low"):
            self.assertIn(f'value="{value}"', self.promises)
        self.assertIn("function promiseMatchesStatus(row, status)", self.browse_js)
        self.assertIn("미평가와 0점이 구분되지 않아", self.promises)
        self.assertIn("법률소비자연맹 방식 0~5점 단일 점수", self.promises)
        self.assertNotIn("3항목 평균", self.promises)
        self.assertIn("score-desc", self.promises)
        self.assertIn("score-asc", self.browse_js)

    def test_table_like_ruled_list(self):
        self.assertIn("promise-table-head", self.promises)
        self.assertIn("promise-row clickable", self.browse_js)
        self.assertIn(".promise-page .promise-row", self.browse_css)
        self.assertIn("var(--candora-rule", self.browse_css)
        self.assertIn("var(--candora-font-serif", self.browse_css)

    def test_existing_behaviour_kept(self):
        # Count, reset, card click flow, back-restore, cache.
        self.assertIn("조건에 맞는 공약 ${matchedCount}개 중 ${shownCount}개 표시", self.browse_js)
        self.assertIn("promiseFilterResetBtn", self.browse_js)
        self.assertIn('query.set("pledge", pledgeId)', self.browse_js)
        self.assertIn("restorePromiseListState", self.browse_js)
        self.assertIn("promise_cards_cache_v20260325", self.browse_js)
        self.assertIn("최근 선거 공약부터 10개", self.promises)

    def test_static_asset_versions_bumped(self):
        self.assertIn("css/browse.css', v='20261221r6'", self.promises)
        self.assertIn("js/browse.js', v='20261221r8'", self.promises)


if __name__ == "__main__":
    unittest.main()
