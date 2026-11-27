import json
import os
import pty
import threading
import unittest

from pc.controller import Controller, DeviceError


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
