import http.client
import json
import os
import pty
import select
import sys
import threading
import time
import unittest
from contextlib import contextmanager

from pc.charm_web import Workbench


@contextmanager
def serial_fixture(http_port=0):
    """Expose a real pyserial PTY whose peer implements the board protocol."""
    master, slave = pty.openpty()
    port = os.ttyname(slave)
    closing = threading.Event()
    traffic = []

    def peer():
        pending = b""
        outcome, run_id, deadline = "idle", 0, 0
        while not closing.is_set():
            readable, _, _ = select.select([master], [], [], 0.1)
            if not readable:
                continue
            pending += os.read(master, 2048)
            while b"\n" in pending:
                line, pending = pending.split(b"\n", 1)
                request = json.loads(line)
                traffic.append(request)
                if outcome == "running" and time.monotonic() >= deadline:
                    outcome = "done"
                match request["cmd"]:
                    case "RUN_SEQUENCE":
                        outcome, run_id = "running", request["id"]
                        deadline = time.monotonic() + request["steps"][0]["wait_ms"] / 1000 + 0.14
                    case "STOP":
                        outcome = "stopped"
                reply = {"id": request["id"], "ok": True, "connected": True, "streaming": True,
                         "outcome": outcome, "run_id": run_id}
                os.write(master, json.dumps(reply).encode() + b"\n")

    device = threading.Thread(target=peer, daemon=True)
    device.start()
    try:
        with Workbench(http_port, [port]) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                yield server, port, traffic
            finally:
                server.runs.stop()
                server.shutdown()
                worker.join()
    finally:
        closing.set()
        device.join(1)
        os.close(slave)
        os.close(master)


def web_call(server, path, payload=None, origin=None):
    headers = {"Origin": origin or server.origin, "Content-Type": "application/json"}
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    try:
        connection.request("GET" if payload is None else "POST", path,
                           None if payload is None else json.dumps(payload), headers)
        reply = connection.getresponse()
        return reply.status, json.loads(reply.read())
    finally:
        connection.close()


class WorkbenchTest(unittest.TestCase):
    def test_trial_without_any_baseline_reports_time_only_after_press(self):
        with serial_fixture() as (server, port, traffic):
            payload = {"port": port, "wait_ms": 2000, "confirmed": True}
            self.assertEqual(web_call(server, "/api/trial", payload | {"confirmed": False})[0], 400)
            self.assertEqual(web_call(server, "/api/trial", payload | {"wait_ms": 100})[0], 400)
            self.assertEqual(traffic, [])
            status, started = web_call(server, "/api/trial", payload)
            self.assertEqual(status, 202)
            self.assertIsNone(started["target"])
            self.assertNotIn("timed_wait_ms", started)
            for _ in range(80):
                _, result = web_call(server, "/api/run")
                if result["state"] == "complete":
                    break
                self.assertIn(result["state"], ("waiting", "executing"))
                time.sleep(0.05)
            self.assertEqual(result["state"], "complete")
            self.assertEqual(result["timed_wait_ms"], 2000)
            sequences = [request for request in traffic if request["cmd"] == "RUN_SEQUENCE"]
            self.assertEqual(len(sequences), 1)
            self.assertEqual(sequences[0]["steps"][1], {"button": "A", "hold_ms": 80})

    def test_target_timing_reaches_serial_and_web_stop_reaches_active_board(self):
        with serial_fixture() as (server, port, traffic):
            def call(path, payload=None, origin=None):
                return web_call(server, path, payload, origin)
            payload = {"port": port, "charm_id": "weathered-4723", "confirmed": True,
                       "calibration": {"reference_frame": 4723, "reference_ms": 3000, "fps": 30, "offset_ms": 0}}
            self.assertEqual(call("/api/run", payload, origin="http://example.invalid")[0], 403)
            self.assertEqual(call("/api/run", payload | {"confirmed": False})[0], 400)
            self.assertEqual(traffic, [])
            self.assertEqual(call("/api/plan", payload), (200, {"delay_ms": 3000}))
            self.assertTrue(call("/api/check", {"port": port})[1]["streaming"])

            def wait_for(state):
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline:
                    run = call("/api/run")[1]
                    if run["state"] == state:
                        return run
                    time.sleep(0.025)
                self.fail(f"expected {state}, got {run}")

            self.assertEqual(call("/api/run", payload)[0], 202)
            self.assertEqual(call("/api/run", payload)[0], 409)
            call("/api/stop", {})
            wait_for("stopped")
            self.assertNotIn("RUN_SEQUENCE", [command["cmd"] for command in traffic])

            self.assertEqual(call("/api/run", payload)[0], 202)
            wait_for("executing")
            dispatched = time.monotonic() + 0.75
            while not any(request["cmd"] == "RUN_SEQUENCE" for request in traffic):
                if time.monotonic() >= dispatched:
                    self.fail("ESP32 did not receive the timed sequence")
                time.sleep(0.01)
            call("/api/stop", {})
            run = wait_for("stopped")
            self.assertNotIn("timed_wait_ms", run)
            self.assertEqual(run["target"]["frame"], 4723)
            inputs = [request for request in traffic if request["cmd"] in ("RUN_SEQUENCE", "STOP")]
            self.assertEqual([request["cmd"] for request in inputs], ["RUN_SEQUENCE", "STOP"])
            self.assertTrue(900 <= inputs[0]["steps"][0]["wait_ms"] <= 1200)
            self.assertEqual(inputs[0]["steps"][1], {"button": "A", "hold_ms": 80})


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "serve":
        with serial_fixture(int(sys.argv[2])) as (server, _, _):
            print(server.origin, flush=True)
            threading.Event().wait()
    else:
        unittest.main()
