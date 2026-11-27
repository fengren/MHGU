import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from pc.charm_web import Workbench


class CalibrationTest(unittest.TestCase):
    def setUp(self):
        self.server = Workbench(0, [])
        self.addCleanup(self.server.server_close)
        worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)

    def search(self, **fields):
        request = Request(self.server.origin + "/api/calibration/search", json.dumps(fields).encode(),
                          {"Origin": self.server.origin, "Content-Type": "application/json"})
        with urlopen(request, timeout=3) as response:
            return json.load(response)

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

    def test_rejects_an_unbounded_search(self):
        with self.assertRaises(HTTPError) as response:
            self.search(kind="weathered", skill1="Crisis", points1=4, skill2="回复量",
                        points2=2, slots=0, first=0, last=100_001)
        with response.exception as error:
            self.assertEqual(error.code, 400)
