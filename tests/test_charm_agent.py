import json
import subprocess
import sys
import time
import unittest

from test_charm_web import pty, serial_fixture, web_call
from test_windows_workbench import windows_workbench


class CharmAgentTest(unittest.TestCase):
    def command(self, server, *args, expected=0):
        proc = subprocess.run(
            [sys.executable, "-m", "pc.charm_agent", "--http-port", str(server.server_port), *args],
            capture_output=True, text=True, encoding="utf-8", timeout=8,
        )
        self.assertEqual(proc.returncode, expected, proc.stderr)
        return json.loads(proc.stdout if expected == 0 else proc.stderr)

    @unittest.skipUnless(pty is not None, "requires a POSIX pseudo-terminal")
    def test_agent_searches_and_preview_matches_workbench_without_touching_serial(self):
        with serial_fixture(continue_pins={"weathered-4723": 3}) as (server, _, traffic):
            matches = self.command(server, "charms", "连击4 痛击5")["charms"]
            self.assertEqual([item["id"] for item in matches], ["weathered-4723"])
            plan = self.command(server, "plan", "4723")["timing"]
            self.assertEqual(plan, web_call(server, "/api/charms")[1]["initial_timing"]["weathered-4723"])
            self.assertEqual((plan["wait_ms"], plan["continue_cycles"]), (28533, 3))
            self.assertIn("error", self.command(server, "start", "4723", expected=1))
            self.assertIn("error", self.command(server, "start", "unknown", "--confirm-screen", expected=1))
            self.assertEqual(traffic, [])

    @unittest.skipUnless(pty is not None, "requires a POSIX pseudo-terminal")
    def test_agent_and_web_share_the_run_and_stop(self):
        with serial_fixture() as (server, port, traffic):
            self.assertEqual(self.command(server, "ports")["ports"][0]["device"], port)
            self.assertTrue(self.command(server, "check", "--serial-port", port)["streaming"])
            run = self.command(server, "start", "4723", "--confirm-screen")
            self.assertEqual(run["target"]["id"], "weathered-4723")
            deadline = time.monotonic() + 3
            while not any(row["cmd"] == "RUN_MHXX_ROUTE" for row in traffic) and time.monotonic() < deadline:
                time.sleep(0.01)
            sent = next(row for row in traffic if row["cmd"] == "RUN_MHXX_ROUTE")
            self.assertEqual((sent["origin"], sent["num_continue"], sent["wait_ms"]), ("home", 4, 4600))
            self.assertEqual(web_call(server, "/api/run")[1]["id"], run["id"])
            self.assertIn("error", self.command(server, "retry", "4723", "--confirm-screen", expected=1))
            self.command(server, "stop")
            deadline = time.monotonic() + 3
            while web_call(server, "/api/run")[1]["state"] != "stopped" and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(self.command(server, "status")["state"], "stopped")
            self.assertIn("STOP", [row["cmd"] for row in traffic])

    def test_agent_can_retry_on_windows_port_with_measured_parameters(self):
        with windows_workbench() as (server, traffic):
            self.command(server, "retry", "weathered-4723", "--serial-port", "COM12", "--confirm-screen",
                         "--timing-ms", "267", "4", "4566")
            deadline = time.monotonic() + 3
            while web_call(server, "/api/run")[1]["state"] == "executing" and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(self.command(server, "status")["state"], "complete")
            sent = next(row for row in traffic if row["cmd"] == "RUN_MHXX_ROUTE")
            self.assertEqual((sent["origin"], sent["continue_wait_ms"], sent["num_continue"], sent["wait_ms"]),
                             ("retry", 267, 4, 4566))
