"""Send explicit Switch 2 controller commands to the ESP32 over USB-UART."""

import argparse
import json
import re
import secrets
import sys
import time
from contextlib import suppress
from pathlib import Path
from threading import Event
from typing import Any, Callable

import serial
from serial.tools.list_ports import comports

MAX_LINE = 2048
MAX_ID = (1 << 31) - 1
LEADING_LOG_COLORS = re.compile(rb"^(?:\x1b\[[0-9;]*m)+")
BUTTONS = ("A", "B", "X", "Y", "UP", "DOWN", "LEFT", "RIGHT", "L", "R", "L_R", "PLUS")


class DeviceError(RuntimeError):
    """The ESP32 rejected a command."""


class RunInterrupted(RuntimeError):
    """The run was cancelled before dispatch or confirmed stopped by the ESP32."""


class Controller:
    def __init__(self, port: str) -> None:
        self._next_id = secrets.randbelow(MAX_ID) + 1
        self._buffer = bytearray()
        self._discarding = False
        self.serial = serial.Serial(
            baudrate=115200, timeout=0.1, write_timeout=1, exclusive=True,
        )
        self.serial.port = port
        # Keep pyserial's paired DTR/RTS defaults. Clearing them in sequence
        # pulses EN on the tested WCH bridge and interrupts the BLE connection.
        self.serial.open()

    def close(self) -> None:
        self.serial.close()

    def request(self, cmd: str, **fields: Any) -> dict[str, Any]:
        timeout = 0.55 if cmd == "PING" else 1
        if cmd in ("STATUS", "PING"):
            try:
                return self._request(cmd, response_timeout=timeout, **fields)
            except TimeoutError:
                # Retry an isolated lost status/heartbeat within the board's 2 s lease.
                # Never repeat a request that dispatches input.
                pass
        return self._request(cmd, response_timeout=timeout, **fields)

    def _request(self, cmd: str, *, response_timeout: float, **fields: Any) -> dict[str, Any]:
        request_id = self._next_id
        self._next_id = request_id % MAX_ID + 1
        payload = json.dumps({"id": request_id, "cmd": cmd, **fields}, separators=(",", ":"))
        if len(payload) > MAX_LINE:
            raise ValueError(f"request exceeds {MAX_LINE} bytes")
        self.serial.write(payload.encode("ascii") + b"\n")

        deadline = time.monotonic() + response_timeout
        while time.monotonic() < deadline:
            chunk = self.serial.read_until(size=MAX_LINE + 1)
            if not chunk:
                continue
            final = chunk.endswith(b"\n")
            if not self._discarding:
                self._buffer.extend(chunk)
                self._discarding = len(self._buffer) > MAX_LINE + 1
            if not final:
                continue
            line = bytes(self._buffer) if not self._discarding else b""
            self._buffer.clear()
            self._discarding = False
            try:
                # Firmware logs and replies share UART. The logger's terminal
                # color reset can land after its newline, before the next reply.
                reply = json.loads(LEADING_LOG_COLORS.sub(b"", line, count=1))
            except (UnicodeError, json.JSONDecodeError):
                continue
            if not isinstance(reply, dict) or reply.get("id") != request_id:
                continue
            if reply.get("ok") is not True:
                raise DeviceError(str(reply.get("error", "invalid_response")))
            return reply
        raise TimeoutError(f"{cmd}: ESP32 did not respond")

    def run(self, cmd: str, *, cancel: Event | None = None, timeout: float = 32,
            progress: Callable[[dict], None] | None = None, **fields: Any) -> dict[str, Any]:
        """Wait for a terminal outcome; the ESP32 owns all input timing."""
        if cancel is not None and cancel.is_set():
            raise RunInterrupted("input run cancelled before dispatch")
        may_be_running = True
        try:
            try:
                reply = self.request(cmd, **fields)
            except (DeviceError, ValueError, TypeError):
                may_be_running = False  # Validation failure or a rejection.
                raise
            run_id = reply["id"]
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if reply.get("run_id") != run_id:
                    raise RuntimeError("ESP32 reported a different run")
                outcome = reply.get("outcome")
                if progress is not None:
                    progress(reply)
                if outcome in ("done", "stopped", "disconnected", "timed_out"):
                    may_be_running = False
                    if outcome == "stopped":
                        raise RunInterrupted("input run stopped")
                    if outcome != "done":
                        raise RuntimeError(f"input run ended: {outcome}")
                    return reply
                if outcome != "running":
                    raise RuntimeError(f"invalid run outcome: {outcome!r}")
                if cancel is None:
                    time.sleep(0.2)
                elif cancel.wait(0.2):
                    reply = self.request("STOP")
                    if reply.get("run_id") != run_id or reply.get("outcome") != "stopped":
                        raise RuntimeError("ESP32 did not confirm stop")
                    may_be_running = False
                    if progress is not None:
                        progress(reply)
                    raise RunInterrupted("input run stopped")
                reply = self.request("PING")
            raise TimeoutError(f"{cmd}: 未能在 {timeout:g} 秒内确认任务结束")
        finally:
            if may_be_running:
                with suppress(Exception):
                    self.request("STOP")


def load_sequence(path: Path) -> list[dict[str, Any]]:
    with path.open("rb") as file:
        data = file.read(8193)
    if len(data) > 8192:
        raise ValueError("sequence file exceeds 8 KiB")
    steps = json.loads(data)
    if not isinstance(steps, list) or not (1 <= len(steps) <= 16):
        raise ValueError("sequence must be a JSON array with 1–16 steps")
    if not all(isinstance(step, dict) for step in steps):
        raise ValueError("each sequence step must be an object")
    return steps


def hold_duration(value: str) -> int:
    duration = int(value)
    if not 40 <= duration <= 5000:
        raise argparse.ArgumentTypeError("hold must be 40–5000 ms")
    return duration


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="ESP32 USB-UART port, e.g. COM5 or /dev/cu.usbserial-0001")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("ports", "ping", "status", "stop", "release-all"):
        commands.add_parser(name)
    press = commands.add_parser("press")
    press.add_argument("button", choices=BUTTONS)
    press.add_argument("--hold-ms", type=hold_duration, default=100, metavar="40–5000")
    sequence = commands.add_parser("sequence")
    sequence.add_argument("path", type=Path)
    for action in (press, sequence):
        action.add_argument(
            "--confirm-screen", action="store_true", required=True,
            help="confirm the Switch 2 is on the expected screen before sending input",
        )
    args = parser.parse_args()
    if args.command == "ports":
        for port in sorted(comports()):
            print(f"{port.device}: {port.description}")
        return 0
    if not args.port:
        parser.error("--port is required for this command")
    try:
        steps = load_sequence(args.path) if args.command == "sequence" else None
        client = Controller(args.port)
        try:
            if args.command == "press":
                reply = client.run("BUTTON", button=args.button, hold_ms=args.hold_ms)
            elif args.command == "sequence":
                reply = client.run("RUN_SEQUENCE", steps=steps)
            else:
                reply = client.request(args.command.upper().replace("-", "_"))
            print(json.dumps(reply, ensure_ascii=False))
        finally:
            client.close()
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"mhgu: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
