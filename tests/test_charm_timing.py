import unittest

from pc.charm_timing import initial_timing


class CharmTimingTest(unittest.TestCase):
    def test_first_run_depends_on_target_frame(self):
        for frame, cycles, wait in ((1716, 0, 100), (4723, 4, 4600)):
            with self.subTest(frame=frame):
                plan = initial_timing(frame)
                self.assertEqual((plan["continue_cycles"], plan["wait_ms"], plan["reason"]), (cycles, wait, ""))

    def test_initial_wait_adapts_to_console_pin(self):
        plan = initial_timing(4723, 3)
        self.assertEqual((plan["continue_cycles"], plan["wait_ms"], plan["reason"]), (3, 28533, ""))

    def test_initial_plan_splits_long_waits_and_reports_unreachable_targets(self):
        plan = initial_timing(40_000, 0)
        self.assertEqual(plan["reason"], "")
        self.assertEqual(plan["wait_ms"], 900_000)
        self.assertTrue(267 < plan["continue_wait_ms"] < 900_000)
        self.assertTrue(initial_timing(4723, 5)["reason"])
        self.assertTrue(initial_timing(58_161_487)["reason"])
