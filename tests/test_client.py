import contextlib
import io
import json
import os
import threading
import unittest

try:
    import pty
except ImportError:
    pty = None

from pc import mhxx_route
from pc.controller import Controller, DeviceError


@unittest.skipUnless(pty is not None, "requires a POSIX pseudo-terminal")
class RouteSerialTest(unittest.TestCase):
    def test_meld_dispatches_both_batches_over_serial(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        traffic = []

        def device():
            with os.fdopen(os.dup(master), "rb") as stream:
                for _ in range(3):
                    request = json.loads(stream.readline())
                    traffic.append(request)
                    reply = {"id": request["id"], "ok": True, "streaming": True, "route_v1": True,
                             "run_id": request["id"], "outcome": "done"}
                    os.write(master, json.dumps(reply).encode() + b"\n")

        worker = threading.Thread(target=device, daemon=True)
        worker.start()
        with contextlib.redirect_stdout(io.StringIO()):
            code = mhxx_route.main(["--port", os.ttyname(slave), "--stage", "meld",
                                    "--execute", "--confirm-screen"])
        worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(code, 0)
        self.assertEqual([req["cmd"] for req in traffic], ["STATUS", "RUN_SEQUENCE", "RUN_SEQUENCE"])
        self.assertEqual(traffic[1]["steps"][0], {"button": "R", "stick": "LEFT", "x": -26, "y": 100,
                                                 "hold_ms": 3300, "gap_ms": 0})
        self.assertEqual(traffic[2]["steps"][-1]["button"], "B")


@unittest.skipUnless(pty is not None, "requires a POSIX pseudo-terminal")
class SerialClientTest(unittest.TestCase):
    def setUp(self):
        self.master, self.slave = pty.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, self.slave)
        self.client = Controller(os.ttyname(self.slave))
        self.addCleanup(self.client.close)

    def test_discards_unrelated_acknowledgement_and_reads_split_frame(self):
        def device():
            request = json.loads(os.read(self.master, 2048))
            send = lambda msg: os.write(self.master, json.dumps(msg).encode() + b"\n")
            send({"id": 0, "ok": False, "error": "invalid_request"})
            os.write(self.master, b"diagnostic output\n")
            os.write(self.master, b'{"ok":true,')
            threading.Event().wait(0.15)
            os.write(self.master, f'"id":{request["id"]},"outcome":"idle"}}\n'.encode())

        worker = threading.Thread(target=device, daemon=True)
        worker.start()
        self.assertEqual(self.client.request("STATUS")["outcome"], "idle")
        worker.join(1)
        self.assertFalse(worker.is_alive())

    def test_waits_for_completion_by_renewing_lease(self):
        commands = []

        def device():
            run_id = None
            while len(commands) < 2:
                request = json.loads(os.read(self.master, 2048))
                commands.append(request["cmd"])
                if run_id is None:
                    run_id = request["id"]
                response = {
                    "id": request["id"],
                    "ok": True,
                    "run_id": run_id,
                    "outcome": "running" if len(commands) == 1 else "done",
                }
                os.write(self.master, json.dumps(response).encode() + b"\n")

        worker = threading.Thread(target=device, daemon=True)
        worker.start()
        self.assertEqual(self.client.run("BUTTON", button="A", hold_ms=80)["outcome"], "done")
        worker.join(1)
        self.assertEqual(commands, ["BUTTON", "PING"])

    def test_accepts_heartbeat_after_colored_firmware_log(self):
        commands = []

        def device():
            with os.fdopen(os.dup(self.master), "rb") as stream:
                start = json.loads(stream.readline())
                commands.append(start["cmd"])
                os.write(self.master, json.dumps({"id": start["id"], "run_id": start["id"],
                                                  "ok": True, "outcome": "running"}).encode() + b"\n")
                ping = json.loads(stream.readline())
                commands.append(ping["cmd"])
                os.write(self.master, b"\x1b[32m[Switch2Pro/I]: LINK CHANGE\r\n\x1b[0m" +
                         json.dumps({"id": ping["id"], "run_id": start["id"],
                                     "ok": True, "outcome": "done"}).encode() + b"\r\n")

        worker = threading.Thread(target=device, daemon=True)
        worker.start()
        self.assertEqual(self.client.run("RUN_MHXX_ROUTE")["outcome"], "done")
        worker.join(1)
        self.assertEqual(commands, ["RUN_MHXX_ROUTE", "PING"])

    def test_retries_a_lost_heartbeat_without_replaying_the_input(self):
        commands = []

        def device():
            with os.fdopen(os.dup(self.master), "rb") as stream:
                first = json.loads(stream.readline())
                commands.append(first["cmd"])
                os.write(self.master, json.dumps({"id": first["id"], "run_id": first["id"],
                                                  "ok": True, "outcome": "running"}).encode() + b"\n")
                lost = json.loads(stream.readline())
                retry = json.loads(stream.readline())
                commands.extend((lost["cmd"], retry["cmd"]))
                os.write(self.master, json.dumps({"id": retry["id"], "run_id": first["id"],
                                                  "ok": True, "outcome": "done"}).encode() + b"\n")

        worker = threading.Thread(target=device, daemon=True)
        worker.start()
        self.assertEqual(self.client.run("BUTTON", button="A", hold_ms=80)["outcome"], "done")
        worker.join(1)
        self.assertEqual(commands, ["BUTTON", "PING", "PING"])

    def test_recovers_when_first_status_request_goes_unanswered(self):
        def device():
            first = json.loads(os.read(self.master, 2048))
            second = json.loads(os.read(self.master, 2048))
            for request, outcome in ((first, "running"), (second, "idle")):
                os.write(self.master, json.dumps({
                    "id": request["id"], "ok": True, "outcome": outcome,
                }).encode() + b"\n")

        worker = threading.Thread(target=device, daemon=True)
        worker.start()
        self.assertEqual(self.client.request("STATUS")["outcome"], "idle")
        worker.join(1)
        self.assertFalse(worker.is_alive())

    def test_preserves_device_error(self):
        def device():
            request = json.loads(os.read(self.master, 2048))
            os.write(self.master, json.dumps({
                "id": request["id"], "ok": False, "error": "not_streaming",
            }).encode() + b"\n")

        worker = threading.Thread(target=device, daemon=True)
        worker.start()
        with self.assertRaisesRegex(DeviceError, "not_streaming"):
            self.client.run("BUTTON", button="A", hold_ms=80)
        worker.join(1)
        self.assertFalse(worker.is_alive())


if __name__ == "__main__":
    unittest.main()
