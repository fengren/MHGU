import contextlib
import io
import json
import unittest
from unittest.mock import patch

from pc import mhxx_route
from pc.controller import RunInterrupted


class RouteTest(unittest.TestCase):
    def test_manual_game_entry_skips_inputs_for_earlier_screens(self):
        from_continue = mhxx_route.make_route("all", start_from="continue")
        self.assertEqual(from_continue[0].steps[0]["button"], "X")
        self.assertNotIn("B", [step.get("button") for step in from_continue[0].steps])
        from_village = mhxx_route.make_route("all", start_from="village")
        self.assertEqual([s.name for s in from_village], ["meld", "quest", "appraise"])
        self.assertEqual(from_village[0].steps[0]["button"], "R")

    def test_default_start_keeps_both_confirm_pairs_in_one_board_batch(self):
        start, = mhxx_route.make_route("start")
        self.assertEqual(start.steps[0], {"wait_ms": 50})
        buttons = [step["button"] for step in start.steps if "button" in step]
        self.assertEqual(buttons, ["B"] * 10 + ["A"] * 40 + ["X"] * 2 + ["A"] * 4)
        self.assertEqual([step["button"] for step in start.batches[-1] if "button" in step][-4:], ["A"] * 4)

    def test_configurable_wait_and_continue_cycles_preserve_board_timing(self):
        start, = mhxx_route.make_route("start", num_continue=2, wait_ms=1200)
        steps = start.steps
        wait_index = steps.index({"wait_ms": 1200})
        self.assertEqual([s["button"] for s in steps[wait_index - 6:wait_index]], ["A", "B", "A", "B", "A", "A"])
        self.assertEqual(steps[wait_index + 1]["button"], "A")
        self.assertTrue(any({"wait_ms": 1200} in batch and len(batch) >= 5 for batch in start.batches))

    def test_complete_route_preserves_sprint_and_menu_key_within_firmware_limits(self):
        stages = mhxx_route.make_route("all", num_continue=400, wait_ms=30960)
        self.assertEqual([stage.name for stage in stages], ["start", "meld", "quest", "appraise"])
        meld, quest = stages[1:3]
        self.assertEqual(meld.steps[0], {"button": "R", "stick": "LEFT", "x": -26, "y": 100,
                                         "hold_ms": 3300, "gap_ms": 0})
        self.assertEqual(meld.steps[1], {"button": "R", "hold_ms": 100, "gap_ms": 40})
        menu = next(i for i, step in enumerate(quest.steps) if step.get("button") == "PLUS")
        self.assertEqual(quest.steps[menu + 1]["button"], "A")
        for stage in stages:
            self.assertTrue(stage.batches)
            for batch in stage.batches:
                self.assertLessEqual(len(batch), 16)
                self.assertLessEqual(sum(mhxx_route.step_ms(s) for s in batch), 30000)
                self.assertLess(len(json.dumps({"id": 2147483647, "cmd": "RUN_SEQUENCE", "steps": batch})), 2048)

    def test_preview_and_unconfirmed_execution_never_open_serial_port(self):
        output = io.StringIO()
        with patch.object(mhxx_route, "Controller") as controller, contextlib.redirect_stdout(output):
            self.assertEqual(mhxx_route.main(["--stage", "meld"]), 0)
            self.assertIn("炼金", output.getvalue())
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                mhxx_route.main(["--execute", "--stage", "meld", "--port", "COM5"])
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                mhxx_route.main(["--execute", "--port", "COM5", "--confirm-screen"])
            controller.assert_not_called()

    def test_missing_firmware_capability_aborts_before_sending_input(self):
        with patch.object(mhxx_route, "Controller") as controller, contextlib.redirect_stdout(io.StringIO()):
            board = controller.return_value
            board.request.return_value = {"streaming": True, "outcome": "idle"}
            with contextlib.redirect_stderr(io.StringIO()) as error:
                self.assertEqual(mhxx_route.main(["--execute", "--stage", "all", "--port", "COM5", "--confirm-screen"]), 1)
            self.assertIn("固件", error.getvalue())
            board.run.assert_not_called()
            board.close.assert_called_once()

    def test_stopped_batch_does_not_send_any_further_inputs(self):
        with patch.object(mhxx_route, "Controller") as controller, contextlib.redirect_stdout(io.StringIO()):
            board = controller.return_value
            board.request.return_value = {"route_v1": True, "streaming": True, "outcome": "idle"}
            board.run.side_effect = RunInterrupted()
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(mhxx_route.main(["--execute", "--stage", "all", "--port", "COM5", "--confirm-screen"]), 130)
            board.run.assert_called_once()
            board.close.assert_called_once()
