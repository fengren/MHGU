import http.client
import json
import os
import select
import sys
import threading
import time
import unittest
from contextlib import contextmanager

try:
    import pty
except ImportError:
    pty = None

from pc.charm_web import Workbench


@contextmanager
def serial_fixture(http_port=0, *, fast_route=False, route_ready=True, continue_pins=None):
    """Expose a real pyserial PTY whose peer implements the board protocol."""
    master, slave = pty.openpty()
    port = os.ttyname(slave)
    closing = threading.Event()
    traffic = []

    def peer():
        pending = b""
        outcome, run_id, deadline = "idle", 0, 0
        route_started = None
        opening_ms = 100
        wait_frames = None
        continue_cycles = 0
        phases = ("opening", "continue_wait", "selecting", "confirm_wait", "loading", "meld", "quest", "appraise")
        active_phases = phases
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
                        route_started = None
                        outcome, run_id = "running", request["id"]
                        duration = 0.25 if fast_route else request["steps"][0].get("wait_ms", 0) / 1000 + 0.14
                        deadline = time.monotonic() + duration
                    case "RUN_MHXX_ROUTE":
                        outcome, run_id = "running", request["id"]
                        route_started = time.monotonic()
                        origin = request["origin"]
                        opening_ms = 1500 if origin == "retry" else 100
                        deadline = route_started + (2.75 if origin == "retry" else 1.25)
                        active_phases = phases[{"home": 0, "retry": 0, "continue": 1, "confirm": 3, "village": 5}[origin]:]
                        wait_frames = request.get("wait_frames")
                        continue_cycles = request["num_continue"]
                    case "STOP":
                        outcome = "stopped"
                elapsed = time.monotonic() - route_started if route_started is not None else -1
                elapsed_ms = int(elapsed * 1000)
                if elapsed < 0:
                    phase = "idle"
                elif opening_ms == 1500 and elapsed_ms < opening_ms:
                    phase = "closing"
                else:
                    phase_ms = elapsed_ms - (opening_ms if opening_ms == 1500 else 0)
                    phase = active_phases[min(phase_ms // 250, len(active_phases) - 1)]
                reply = {"id": request["id"], "ok": True, "connected": True, "streaming": True,
                         "outcome": outcome, "run_id": run_id, "route_v1": True,
                         "route_v2": route_ready, "route_confirm": route_ready,
                         "route_retry": route_ready, "route_wait_frames": route_ready,
                         "route_phase": phase, "route_remaining_ms": 600 if phase == "confirm_wait" else 0,
                         "route_remaining_frames": min(3, wait_frames)
                         if phase == "confirm_wait" and wait_frames is not None else -1,
                         "route_open_age_ms": max(-1, elapsed_ms - opening_ms),
                         "route_meld_age_ms": max(-1, elapsed_ms - opening_ms - 750),
                         "route_continue_presses": min(continue_cycles + 1, max(0, (elapsed_ms - opening_ms - 300) // 100 + 1))}
                os.write(master, json.dumps(reply).encode() + b"\n")

    device = threading.Thread(target=peer, daemon=True)
    device.start()
    try:
        with Workbench(http_port, [port], continue_pins=continue_pins) as server:
            server.ports = lambda: {port: "模拟串口"}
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


def web_call(server, path, payload=None, origin=None, extra_headers=None):
    headers = {"Content-Type": "application/json"}
    if origin != "":
        headers["Origin"] = origin if origin is not None else server.origin
    headers.update(extra_headers or {})
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    try:
        connection.request("GET" if payload is None else "POST", path,
                           None if payload is None else json.dumps(payload), headers)
        reply = connection.getresponse()
        return reply.status, json.loads(reply.read())
    finally:
        connection.close()


@unittest.skipUnless(pty is not None, "requires a POSIX pseudo-terminal")
class WorkbenchTest(unittest.TestCase):
    def test_custom_search_target_survives_service_restart_and_can_run(self):
        charm_id = "weathered-1725"
        with serial_fixture() as (server, _, traffic):
            code, result = web_call(server, "/api/target-search", {
                "kind": "weathered", "skill1": "绝境", "points1": 4, "skill2": "回复量", "points2": 2, "slots": 0,
            })
            self.assertEqual(code, 200)
            match = next(item for item in result["matches"] if item["target"]["id"] == charm_id)
            self.assertEqual(match["target"]["skills"], "绝境4 回复量2")
            self.assertEqual(match["target"]["slots"], 0)
            self.assertEqual(match["timing"]["wait_ms"], 400)
            self.assertEqual(traffic, [])

        # A stored favorite contains only its ID. It must work in a fresh workbench.
        with serial_fixture(fast_route=True) as (server, port, traffic):
            self.assertEqual(web_call(server, f"/api/target/{charm_id}"), (200, match))
            self.assertEqual(web_call(server, "/api/target/weathered-10000001")[0], 404)
            payload = {"port": port, "confirmed": True, "charm_id": charm_id,
                       "wait_ms": match["timing"]["wait_ms"], "continue_wait_ms": 267}
            self.assertEqual(web_call(server, "/api/route", payload | {"charm_id": "missing-1725"})[0], 400)
            self.assertEqual(traffic, [])
            code, run = web_call(server, "/api/route", payload)
            self.assertEqual(code, 202)
            self.assertEqual(run["target"], match["target"])
            deadline = time.monotonic() + 3
            while not any(row["cmd"] == "RUN_MHXX_ROUTE" for row in traffic) and time.monotonic() < deadline:
                time.sleep(0.025)
            sent, = [row for row in traffic if row["cmd"] == "RUN_MHXX_ROUTE"]
            self.assertEqual(sent["wait_ms"], 400)

    def test_continue_pin_overrides_a_stale_browser_for_both_launch_buttons(self):
        charm = "weathered-4723"
        with serial_fixture(fast_route=True, continue_pins={charm: 4}) as (server, port, traffic):
            self.assertEqual(web_call(server, "/api/charms")[1]["continue_pins"], {charm: 4})
            payload = {"port": port, "charm_id": charm, "confirmed": True, "wait_frames": 136,
                       "continue_wait_ms": 267, "continue_cycles": 5}
            for path, origin in (("/api/route", "home"), ("/api/retry", "retry")):
                with self.subTest(origin=origin):
                    code, started = web_call(server, path, payload)
                    self.assertEqual(code, 202)
                    self.assertEqual(started["continue_cycles"], 4)
                    deadline = time.monotonic() + 7
                    while (run := web_call(server, "/api/run")[1])["state"] == "executing" and time.monotonic() < deadline:
                        time.sleep(0.025)
                    self.assertEqual(run["state"], "complete")
                    self.assertEqual(run["frame_clock"]["continue_presses"], 5)
                    sent = [item for item in traffic if item["cmd"] == "RUN_MHXX_ROUTE"][-1]
                    self.assertEqual((sent["origin"], sent["num_continue"], sent["continue_wait_ms"], sent["wait_frames"]),
                                     (origin, 4, 267, 136))

    def test_route_sends_the_entered_wait_without_needing_calibration(self):
        with serial_fixture(fast_route=True) as (server, port, traffic):
            payload = {"port": port, "confirmed": True, "charm_id": "weathered-4723",
                       "wait_ms": 3251}
            for invalid in (None, True, "3251", 1.5, -1, 900001):
                with self.subTest(wait_ms=invalid):
                    self.assertEqual(web_call(server, "/api/route", payload | {"wait_ms": invalid})[0], 400)
            self.assertEqual(web_call(server, "/api/route", {k: v for k, v in payload.items() if k != "wait_ms"})[0], 400)
            self.assertEqual(web_call(server, "/api/route", payload | {"start_from": "confirm"})[0], 400)
            self.assertEqual(web_call(server, "/api/route", payload | {"num_continue": 2})[0], 400)
            self.assertEqual(traffic, [])
            self.assertEqual(web_call(server, "/api/route", payload)[0], 202)
            for _ in range(100):
                result = web_call(server, "/api/run")[1]
                if result["state"] in {"complete", "error"}:
                    break
                time.sleep(0.025)
            self.assertEqual(result["state"], "complete")
            self.assertEqual(result["target"]["id"], "weathered-4723")
            self.assertEqual(result["script_wait_ms"], 3251)
            request, = [item for item in traffic if item["cmd"].startswith("RUN_")]
            self.assertEqual((request["origin"], request["num_continue"], request["continue_wait_ms"]), ("home", 0, 14900))
            self.assertEqual(request["wait_ms"], 3251)

    def test_retry_waits_on_board_and_measures_only_from_opening_to_meld(self):
        with serial_fixture(fast_route=True) as (server, port, traffic):
            payload = {"port": port, "confirmed": True, "wait_frames": 8, "continue_cycles": 4}
            self.assertEqual(web_call(server, "/api/retry", payload | {"wait_ms": 267})[0], 400)
            self.assertEqual(traffic, [])
            started_status, started = web_call(server, "/api/retry", payload)
            self.assertEqual(started_status, 202)
            self.assertEqual(started["script_wait_ms"], 267)
            self.assertIsNone(started["frame_clock"]["elapsed_ms"])
            closing = False
            for _ in range(160):
                run = web_call(server, "/api/run")[1]
                if "正在关闭游戏" in run["message"]:
                    closing = True
                    self.assertIsNone(run["frame_clock"]["elapsed_ms"])
                    self.assertEqual(run["frame_clock"]["continue_presses"], 0)
                if run["state"] in {"error", "complete"}:
                    break
                time.sleep(0.025)
            self.assertTrue(closing)
            self.assertEqual(run["state"], "complete")
            self.assertEqual(run["frame_clock"]["meld_ms"], 750)
            self.assertEqual(run["frame_clock"]["elapsed_ms"], 750)
            self.assertEqual(run["frame_clock"]["continue_presses"], 5)
            request, = [item for item in traffic if item["cmd"] == "RUN_MHXX_ROUTE"]
            self.assertEqual(request["origin"], "retry")
            self.assertEqual(request["wait_frames"], 8)
            self.assertNotIn("wait_ms", request)

    def test_one_click_route_runs_once_to_appraisal_and_can_be_stopped(self):
        with serial_fixture(fast_route=True) as (server, port, traffic):
            payload = {"port": port, "confirmed": True, "wait_ms": 0}
            self.assertEqual(web_call(server, "/api/route", payload | {"confirmed": False})[0], 400)
            self.assertEqual(web_call(server, "/api/route", payload | {"wait_ms": True})[0], 400)
            self.assertEqual(traffic, [])
            self.assertTrue(web_call(server, "/api/check", {"port": port})[1]["route_ready"])

            def wait_until(predicate):
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    run = web_call(server, "/api/run")[1]
                    if predicate(run):
                        return run
                    time.sleep(0.025)
                self.fail(f"unexpected run state: {run}")

            def sequences():
                return [request for request in traffic if request["cmd"].startswith("RUN_")]

            started_status, started = web_call(server, "/api/route", payload)
            self.assertEqual(started_status, 202)
            self.assertEqual(started["kind"], "route")
            self.assertEqual(web_call(server, "/api/route", payload)[0], 409)
            wait_until(lambda _: bool(sequences()))
            self.assertEqual(web_call(server, "/api/stop", {})[0], 200)
            wait_until(lambda run: run["state"] == "stopped")
            self.assertEqual(len(sequences()), 1)
            self.assertEqual(traffic[-1]["cmd"], "STOP")

            self.assertEqual(web_call(server, "/api/route", payload)[0], 202)
            timed = wait_until(lambda run: run["frame_clock"]["meld_ms"] is not None)
            result = wait_until(lambda run: run["state"] in {"error", "complete"})
            self.assertEqual(result["state"], "complete")
            self.assertEqual(timed["state"], "executing")
            self.assertEqual(result["frame_clock"]["meld_ms"], timed["frame_clock"]["meld_ms"])
            self.assertEqual(result["stage"], result["stage_count"])
            self.assertNotIn("timed_wait_ms", result)
            command, = sequences()[1:]
            self.assertEqual(command["cmd"], "RUN_MHXX_ROUTE")
            self.assertEqual((command["origin"], command["continue_wait_ms"], command["wait_ms"]), ("home", 14900, 0))

    def test_route_rejects_old_board_before_sending_any_input(self):
        with serial_fixture(route_ready=False) as (server, port, traffic):
            code, _ = web_call(server, "/api/route", {"port": port, "confirmed": True, "wait_ms": 0})
            self.assertEqual(code, 202)
            for _ in range(50):
                run = web_call(server, "/api/run")[1]
                if run["state"] == "error":
                    break
                time.sleep(0.025)
            self.assertEqual(run["state"], "error")
            self.assertIn("新版固件", run["message"])
            self.assertEqual([req["cmd"] for req in traffic], ["STATUS"])

    def test_check_explains_rejected_browser_requests_without_touching_serial(self):
        with serial_fixture() as (server, port, traffic):
            payload = {"port": port}
            for origin, host, reason in (
                ("", None, "origin_missing"),
                ("null", None, "origin_opaque"),
                ("http://example.invalid", None, "origin_untrusted"),
                (server.origin, "example.invalid", "host_untrusted"),
            ):
                with self.subTest(reason=reason, origin=origin):
                    headers = {"Host": host} if host else None
                    status, reply = web_call(server, "/api/check", payload, origin, headers)
                    self.assertEqual(status, 403)
                    self.assertEqual(reply.get("code"), reason)
                    self.assertIn(server.origin + "/", reply["error"])
            self.assertEqual(traffic, [])
            status, reply = web_call(server, "/api/check", payload)
            self.assertEqual(status, 200)
            self.assertTrue(reply["streaming"])
            self.assertEqual([request["cmd"] for request in traffic], ["STATUS"])


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "serve":
        if pty is None:
            sys.exit("The simulated serial server requires a POSIX pseudo-terminal.")
        from pc.charm_web import parse_continue_pin

        pins = dict(map(parse_continue_pin, sys.argv[3:]))
        with serial_fixture(int(sys.argv[2]), fast_route=True, continue_pins=pins) as (server, _, _):
            print(server.origin, flush=True)
            threading.Event().wait()
    else:
        unittest.main()
