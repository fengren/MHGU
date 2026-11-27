"""Serve the local MHGU charm workbench and ESP32 controls."""

import argparse
import json
import re
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from serial.tools.list_ports import comports

from pc import calibration
from pc.charm_runs import BusyError, Runs
from pc.charms import CATALOG, SOURCE, SOURCE_REVISION, calculate_plan, calibration_trial
from pc.controller import DeviceError

WEB = Path(__file__).with_name("web")
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/calibration.js": ("calibration.js", "text/javascript; charset=utf-8"),
    "/calibration-history.js": ("calibration-history.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/mark.svg": ("mark.svg", "image/svg+xml"),
}


class Workbench(ThreadingHTTPServer):
    def __init__(self, port: int, explicit_ports: list[str], runs: Runs | None = None) -> None:
        super().__init__(("127.0.0.1", port), RequestHandler)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.runs = runs if runs is not None else Runs()
        self.explicit_ports = explicit_ports

    def ports(self) -> dict[str, str]:
        usb = {port.device: "USB 转串口" for port in comports()
               if port.vid is not None or re.search(r"/(?:cu|tty)\.(?:usbserial|wchusbserial|SLAB_USB)", port.device)}
        return usb | {port: "指定串口" for port in self.explicit_ports if Path(port).exists()}


class RequestHandler(BaseHTTPRequestHandler):
    server: Workbench

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(5)

    def _send(self, status: int, body: bytes, mime: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, body: dict) -> None:
        self._send(status, json.dumps(body, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        if self.headers.get_all("Host") == [self.server.origin.removeprefix("http://")]:
            return True
        self._json(403, {"error": "请用终端显示的本机地址打开页面。"})
        return False

    def do_GET(self) -> None:
        if not self._host_ok():
            return
        if self.path in ASSETS:
            filename, mime = ASSETS[self.path]
            self._send(200, (WEB / filename).read_bytes(), mime)
        elif self.path == "/api/charms":
            self._json(200, {"source": SOURCE, "revision": SOURCE_REVISION,
                             "charms": [asdict(charm) for charm in CATALOG.values()]})
        elif self.path == "/api/calibration":
            self._json(200, calibration.catalog())
        elif self.path == "/api/ports":
            self._json(200, {"ports": [{"device": name, "description": label}
                                       for name, label in sorted(self.server.ports().items())]})
        elif self.path == "/api/run":
            self._json(200, self.server.runs.snapshot())
        else:
            self._json(404, {"error": "页面不存在。"})

    def _read_json(self) -> dict:
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1 or not lengths[0].isdigit() or len(lengths[0]) > 4:
            raise ValueError("请求长度无效。")
        size = int(lengths[0])
        if not 1 <= size <= 4096 or self.headers.get("Transfer-Encoding"):
            raise ValueError("请求长度无效。")
        try:
            payload = json.loads(self.rfile.read(size))
        except (UnicodeError, ValueError, RecursionError) as exc:
            raise ValueError("请求不是有效的 JSON。") from exc
        if not isinstance(payload, dict):
            raise ValueError("请求必须是一个对象。")
        return payload

    def _port(self, value) -> str:
        if not isinstance(value, str) or value not in self.server.ports():
            raise ValueError("请选择当前可用的 ESP32 串口。")
        return value

    def do_POST(self) -> None:
        if not self._host_ok():
            return
        if self.headers.get_all("Origin") != [self.server.origin]:
            self._json(403, {"error": "只能从本机工作台发送控制请求。"})
            return
        if self.headers.get_content_type() != "application/json":
            self._json(415, {"error": "控制请求必须使用 JSON。"})
            return
        try:
            payload = self._read_json()
            if self.path == "/api/check":
                self._json(200, self.server.runs.check(self._port(payload.get("port"))))
            elif self.path == "/api/plan":
                plan = calculate_plan(payload.get("charm_id"), payload.get("calibration"))
                self._json(200, {"delay_ms": plan.delay_ms})
            elif self.path == "/api/calibration/search":
                self._json(200, calibration.search(payload))
            elif self.path in ("/api/run", "/api/trial"):
                if payload.get("confirmed") is not True:
                    raise ValueError("请先确认 Switch 2 停在存档确认页。")
                plan = (calibration_trial(payload.get("wait_ms")) if self.path == "/api/trial"
                        else calculate_plan(payload.get("charm_id"), payload.get("calibration")))
                self._json(202, self.server.runs.start(self._port(payload.get("port")), plan))
            elif self.path == "/api/stop":
                self._json(200, self.server.runs.stop())
            else:
                self._json(404, {"error": "接口不存在。"})
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
        except BusyError as exc:
            self._json(409, {"error": str(exc)})
        except (OSError, DeviceError):
            self._json(503, {"error": "ESP32 串口无响应。请检查是否刷入串口固件，或关闭占用串口的程序。"})

    def log_request(self, code: int | str = HTTPStatus.OK, size: int | str = "-") -> None:
        if not isinstance(code, int) or code >= 400:
            super().log_request(code, size)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="local HTTP port")
    parser.add_argument("--serial-port", action="append", default=[], help="include a known USB-UART device")
    args = parser.parse_args()
    if any(not re.fullmatch(r"/dev/[A-Za-z0-9._-]+", port) for port in args.serial_port):
        parser.error("--serial-port must name a device under /dev")
    with Workbench(args.port, args.serial_port) as server:
        print(f"MHGU 护石工作台：{server.origin}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            server.runs.stop()


if __name__ == "__main__":
    main()
