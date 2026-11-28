import json
import threading
import time
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

from pc.charm_web import Workbench
from pc.serial_ports import explicit_port
from test_charm_web import web_call


class SimulatedSerial:
    def __init__(self, traffic):
        self.traffic = traffic

    def open(self):
        if self.port != "COM12":
            raise OSError(f"No device on {self.port}")

    def close(self):
        pass

    def write(self, data):
        request = json.loads(data)
        self.traffic.append(request)
        route = request["cmd"] == "RUN_MHXX_ROUTE"
        self.reply = {"id": request["id"], "ok": True, "connected": True, "streaming": True,
                      "route_v2": True, "route_retry": True, "route_wait_frames": True,
                      "run_id": request["id"] if route else 0, "outcome": "done" if route else "idle"}

    def read_until(self, size):
        return json.dumps(self.reply).encode() + b"\r\n"


@contextmanager
def windows_workbench():
    detected = [SimpleNamespace(device="COM10", vid=None), SimpleNamespace(device="COM11", vid=0x1A86)]
    traffic = []
    with (patch("pc.serial_ports.IS_WINDOWS", True),
          patch("pc.serial_ports.comports", return_value=detected),
          patch("pc.controller.serial.Serial", side_effect=lambda **_: SimulatedSerial(traffic)),
          Workbench(0, [explicit_port("com12")]) as server):
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server, traffic
        finally:
            server.runs.close()
            server.shutdown()
            worker.join()


class WindowsWorkbenchTest(unittest.TestCase):
    def test_com_ports_with_and_without_usb_metadata_and_manual_com_port(self):
        with windows_workbench() as (server, _):
            code, reply = web_call(server, "/api/ports")
            self.assertEqual(code, 200)
            self.assertEqual([port["device"] for port in reply["ports"]], ["COM10", "COM11", "COM12"])
            self.assertEqual(web_call(server, "/api/check", {"port": "COM99"})[0], 400)

    def test_com12_is_checked_and_receives_the_retry_command(self):
        with windows_workbench() as (server, traffic):
            code, checked = web_call(server, "/api/check", {"port": "COM12"})
            self.assertEqual(code, 200)
            self.assertTrue(checked["streaming"] and checked["retry_ready"])
            code, _ = web_call(server, "/api/retry", {"port": "COM12", "confirmed": True,
                               "wait_frames": 136, "continue_cycles": 4, "continue_wait_ms": 267})
            self.assertEqual(code, 202)
            deadline = time.monotonic() + 3
            while (run := web_call(server, "/api/run")[1])["state"] == "executing" and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(run["state"], "complete")
            self.assertEqual([item["cmd"] for item in traffic], ["STATUS", "STATUS", "RUN_MHXX_ROUTE"])
            sent = traffic[-1]
            self.assertEqual((sent["origin"], sent["num_continue"], sent["wait_frames"]), ("retry", 4, 136))
