import unittest

from pc.calibration import search


class CalibrationTest(unittest.TestCase):
    def search(self, **fields):
        return search(fields)

    def test_finds_the_upstream_calibration_charm_outside_the_target_list(self):
        result = self.search(kind="weathered", skill1="Crisis", points1=4, skill2="回复量",
                             points2=2, slots=0, first=0, last=10_000)
        self.assertEqual(result, {
            "frames": [1725], "count": 1,
            "observed": {"category": "风化", "skills": "绝境4 回复量2", "slots": 0},
        })

    def test_returns_all_candidates_in_range_for_an_ambiguous_single_skill(self):
        result = self.search(kind="mystery", skill1="体力", points1=3, skill2="",
                             points2=None, slots=0, first=1000, last=2000)
        self.assertEqual(result, {
            "frames": [1248, 1885], "count": 2,
            "observed": {"category": "谜之", "skills": "体力3", "slots": 0},
        })

    def test_no_match_does_not_fabricate_a_frame(self):
        result = self.search(kind="weathered", skill1="绝境", points1=4, skill2="Rec Level",
                             points2=2, slots=0, first=0, last=1724)
        self.assertEqual(result, {
            "frames": [], "count": 0,
            "observed": {"category": "风化", "skills": "绝境4 回复量2", "slots": 0},
        })

    def test_finds_the_known_charm_with_a_start_above_one_hundred_thousand(self):
        result = self.search(kind="weathered", skill1="痛击", points1=6, skill2="达人",
                             points2=10, slots=3, first=296_260, last=296_260)
        self.assertEqual(result["frames"], [296_260])

    def test_global_search_finds_a_match_without_a_range(self):
        result = self.search(kind="weathered", skill1="痛击", points1=6, skill2="达人",
                             points2=10, slots=3, scope="global")
        self.assertIn(296_260, result["frames"])

    def test_candidate_pages_keep_the_total_and_return_later_matches(self):
        fields = dict(kind="mystery", skill1="体力", points1=3, slots=0, first=0, last=50_000)
        first = self.search(**fields)
        second = self.search(**fields, offset=len(first["frames"]))
        self.assertEqual(first["count"], second["count"])
        self.assertGreater(second["frames"][0], first["frames"][-1])

    def test_rejects_a_range_with_more_than_a_million_frames(self):
        with self.assertRaisesRegex(ValueError, "一次最多反查"):
            self.search(kind="weathered", skill1="Crisis", points1=4, skill2="回复量",
                        points2=2, slots=0, first=250_000, last=1_250_000)
