"""Serve the local MHGU charm workbench and ESP32 controls."""

import argparse
import json
import re
import webbrowser
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pc.calibration import KINDS, MAX_FRAME, charm_at
from pc.calibration import catalog as calibration_catalog, search as search_calibration
from pc.charm_runs import BusyError, Runs
from pc.charm_timing import FIRST_REACHABLE_FRAME, LAST_REACHABLE_FRAME, initial_timing
from pc.charms import CATALOG, SOURCE, SOURCE_REVISION, Charm
from pc.controller import DeviceError
from pc.mhxx_route import DEFAULT_CONTINUE_WAIT_MS, MAX_CONTINUE_CYCLES, native_parameters
from pc.serial_ports import explicit_port, workbench_ports

WEB = Path(__file__).with_name("web")
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/charm-picker.js": ("charm-picker.js", "text/javascript; charset=utf-8"),
    "/skill-select.js": ("skill-select.js", "text/javascript; charset=utf-8"),
    "/charm-history.js": ("charm-history.js", "text/javascript; charset=utf-8"),
    "/charm-timing.js": ("charm-timing.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/mark.svg": ("mark.svg", "image/svg+xml"),
}


def resolve_target(charm_id: object) -> Charm:
    if isinstance(charm_id, str):
        if charm_id in CATALOG:
            return CATALOG[charm_id]
        match = re.fullmatch(r"([a-z]+)-(0|[1-9][0-9]{0,7})", charm_id)
        if match and match[1] in KINDS and int(match[2]) <= MAX_FRAME:
            return charm_at(match[1], int(match[2]))
    raise ValueError("请选择清单或搜索结果中的护石。")


class Workbench(ThreadingHTTPServer):
    def __init__(self, port: int, explicit_ports: list[str], runs: Runs | None = None, *,
                 continue_pins: dict[str, int] | None = None) -> None:
        super().__init__(("127.0.0.1", port), RequestHandler)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.runs = runs if runs is not None else Runs()
        self.explicit_ports = explicit_ports
        self.continue_pins = dict(continue_pins or {})

    def ports(self) -> dict[str, str]:
        return workbench_ports(self.explicit_ports)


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

    def _reject_source(self, code: str, reason: str) -> None:
        self.log_error("Local request rejected: %s", code)
        self._json(403, {"code": code, "error": (
            f"{reason}请在运行工作台的电脑上，用浏览器地址栏直接打开 {self.server.origin}/ 后重试。"
        )})

    def _host_ok(self) -> bool:
        if self.headers.get_all("Host") == [self.server.origin.removeprefix("http://")]:
            return True
        self._reject_source("host_untrusted", "访问地址与工作台地址不一致。")
        return False

    def do_GET(self) -> None:
        if not self._host_ok():
            return
        if self.path in ASSETS:
            filename, mime = ASSETS[self.path]
            self._send(200, (WEB / filename).read_bytes(), mime)
        elif self.path == "/api/charms":
            self._json(200, {"source": SOURCE, "revision": SOURCE_REVISION,
                             "continue_pins": self.server.continue_pins,
                             "initial_timing": {charm.id: initial_timing(charm.frame, self.server.continue_pins.get(charm.id))
                                                for charm in CATALOG.values()},
                             "charms": [asdict(charm) for charm in CATALOG.values()]})
        elif self.path == "/api/result-skills":
            self._json(200, calibration_catalog())
        elif self.path.startswith("/api/target/"):
            try:
                target = resolve_target(self.path.removeprefix("/api/target/"))
            except ValueError as exc:
                self._json(404, {"error": str(exc)})
            else:
                self._json(200, self._target(target))
        elif self.path == "/api/ports":
            self._json(200, {"ports": [{"device": name, "description": label}
                                       for name, label in sorted(self.server.ports().items())]})
        elif self.path == "/api/run":
            self._json(200, self.server.runs.snapshot())
        else:
            self._json(404, {"error": "页面不存在。"})

    def _target(self, charm: Charm) -> dict:
        pin = self.server.continue_pins.get(charm.id)
        return {"target": asdict(charm), "timing": initial_timing(charm.frame, pin), "continue_pin": pin}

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
        origins = self.headers.get_all("Origin")
        if origins != [self.server.origin]:
            if not origins:
                self._reject_source("origin_missing", "浏览器未发送页面来源。")
            elif origins == ["null"]:
                self._reject_source("origin_opaque", "浏览器未提供可识别的页面来源。")
            else:
                self._reject_source("origin_untrusted", "页面来源与工作台地址不一致。")
            return
        if self.headers.get_content_type() != "application/json":
            self._json(415, {"error": "控制请求必须使用 JSON。"})
            return
        try:
            payload = self._read_json()
            if self.path == "/api/check":
                self._json(200, self.server.runs.check(self._port(payload.get("port"))))
            elif self.path == "/api/result-search":
                self._json(200, search_calibration(payload))
            elif self.path == "/api/target-search":
                result = search_calibration(payload, target_range=(FIRST_REACHABLE_FRAME, min(LAST_REACHABLE_FRAME, MAX_FRAME)))
                self._json(200, {"count": result["count"],
                                 "matches": [self._target(charm_at(payload["kind"], frame)) for frame in result["frames"]]})
            elif self.path in ("/api/route", "/api/retry"):
                retry = self.path == "/api/retry"
                if payload.get("confirmed") is not True:
                    raise ValueError("请在游戏仍打开时使用「退出重试」。" if retry else
                                     "请先退出游戏，在 Switch 主界面选中游戏图标。")
                if payload.keys() - {"confirmed", "port", "charm_id", "wait_ms", "wait_frames",
                                     "continue_wait_ms", "continue_cycles"}:
                    raise ValueError("请刷新工作台。自动炼金只使用页面设置的参数。")
                if ("wait_ms" in payload) == ("wait_frames" in payload) or (
                    "wait_frames" in payload and payload["wait_frames"] is None
                ):
                    raise ValueError("读档前等待请填写秒数或帧数，两者选一。")
                port = self._port(payload.get("port"))
                charm_id = payload.get("charm_id")
                target = resolve_target(charm_id) if charm_id is not None else None
                cycles = self.server.continue_pins.get(charm_id, payload.get("continue_cycles", 0))
                route = native_parameters(wait_ms=payload.get("wait_ms", 0), wait_frames=payload.get("wait_frames"),
                                          continue_wait_ms=payload.get("continue_wait_ms", DEFAULT_CONTINUE_WAIT_MS),
                                          num_continue=cycles)
                if retry:
                    route["origin"] = "retry"
                self._json(202, self.server.runs.start_route(port, route, target=target))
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


def parse_continue_pin(value: str) -> tuple[str, int]:
    charm_id, _, count = value.partition("=")
    if charm_id not in CATALOG or not re.fullmatch(r"[0-9]{1,5}", count) or int(count) > MAX_CONTINUE_CYCLES:
        raise argparse.ArgumentTypeError("use CHARM_ID=COUNT with a known charm and 0–10000 A/B cycles")
    return charm_id, int(count)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="local HTTP port")
    parser.add_argument("--serial-port", action="append", default=[], help="include a known USB-UART device")
    parser.add_argument("--open-browser", action="store_true", help="open the workbench in the default browser")
    parser.add_argument("--pin-continue", type=parse_continue_pin, action="append", default=[],
                        metavar="CHARM_ID=COUNT", help="fix the A/B cycle count for this target")
    args = parser.parse_args()
    try:
        ports = [explicit_port(port) for port in args.serial_port]
    except ValueError as exc:
        parser.error(str(exc))
    with Workbench(args.port, ports, continue_pins=dict(args.pin_continue)) as server:
        print(f"MHGU 护石工作台：{server.origin}", flush=True)
        if args.open_browser:
            try:
                webbrowser.open(server.origin + "/")
            except OSError:
                pass  # The user can still open the printed address manually.
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            server.runs.close()


if __name__ == "__main__":
    main()
