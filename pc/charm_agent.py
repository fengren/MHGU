"""用命令行控制本机 MHGU 护石工作台。"""

import argparse
import http.client
import json
import sys
import unicodedata
from contextlib import closing


class WorkbenchError(Exception):
    pass


def request(port: int, path: str, payload: dict | None = None) -> dict:
    origin = f"http://127.0.0.1:{port}"
    headers = {} if payload is None else {"Origin": origin, "Content-Type": "application/json"}
    with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=8)) as conn:
        conn.request("GET" if payload is None else "POST", f"/api/{path}",
                     None if payload is None else json.dumps(payload), headers)
        response = conn.getresponse()
        try:
            result = json.loads(response.read())
        except (ValueError, UnicodeError) as exc:
            raise WorkbenchError(f"{origin} 没有返回工作台 JSON。请确认端口。") from exc
        if not isinstance(result, dict):
            raise WorkbenchError("工作台返回的状态无效。")
        if not 200 <= response.status < 300:
            raise WorkbenchError(result.get("error") or f"工作台请求失败（HTTP {response.status}）。")
        return result


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).strip().casefold()


def resolve_target(charms: list[dict], value: str) -> dict:
    value = normalize(value).replace(",", "")
    matches = [charm for charm in charms if value in (charm["id"], str(charm["frame"]))]
    if len(matches) != 1:
        raise WorkbenchError("请先用 charms 查找目标，再提供唯一护石 ID 或目标帧。")
    return matches[0]


def choose_port(args: argparse.Namespace) -> str:
    if args.serial_port:
        return args.serial_port
    ports = request(args.http_port, "ports")["ports"]
    if len(ports) != 1:
        raise WorkbenchError("请先用 ports 查看串口，再通过 --serial-port 指定一个设备。")
    return ports[0]["device"]


def target_plan(args: argparse.Namespace, catalog: dict, charm: dict) -> dict:
    if args.timing_ms is None:
        plans = catalog.get("initial_timing")
        if not plans or charm["id"] not in plans:
            raise WorkbenchError("当前服务未提供首轮计划，请用新版源码重启工作台。")
        return plans[charm["id"]]
    menu, cycles, wait = args.timing_ms
    if not (0 <= menu <= 900_000 and 0 <= wait <= 900_000 and 0 <= cycles <= 10_000):
        raise WorkbenchError("两段等待须为 0–900000 毫秒，A/B 次数须为 0–10000。")
    pin = catalog.get("continue_pins", {}).get(charm["id"])
    if pin is not None and cycles != pin:
        raise WorkbenchError(f"工作台固定此目标 A/B {pin} 次，请使用相同次数。")
    return {"source": "manual", "continue_wait_ms": menu, "continue_cycles": cycles, "wait_ms": wait, "reason": ""}


def run(args: argparse.Namespace) -> dict:
    command = args.command
    port = args.http_port
    if command in ("ports", "status", "stop"):
        return request(port, {"ports": "ports", "status": "run", "stop": "stop"}[command],
                       {} if command == "stop" else None)
    if command == "check":
        return request(port, "check", {"port": choose_port(args)})
    if command in ("start", "retry") and not args.confirm_screen:
        start_screen = "游戏已关闭，Switch HOME 高亮游戏图标" if command == "start" else "游戏仍在前台，本轮进度可以放弃"
        raise WorkbenchError(f"请确认「{start_screen}」后再使用 --confirm-screen。")

    catalog = request(port, "charms")
    if command == "charms":
        query = normalize(args.query).split()
        matches = []
        for charm in catalog["charms"]:
            text = normalize(f'{charm["id"]} {charm["skills"]} {charm["name"]} {charm["category"]}护石 '
                             f'{charm["slots"]}孔 {charm["frame"]:,}')
            if all(word in text for word in query):
                matches.append(charm)
        return {"charms": matches}
    charm = resolve_target(catalog["charms"], args.target)
    timing = target_plan(args, catalog, charm)
    if command == "plan":
        return {"target": charm, "timing": timing}
    if timing["reason"]:
        raise WorkbenchError(timing["reason"])
    payload = {key: timing[key] for key in ("continue_wait_ms", "continue_cycles", "wait_ms")}
    payload.update(port=choose_port(args), charm_id=charm["id"], confirmed=True)
    return request(port, "route" if command == "start" else "retry", payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http-port", type=int, default=8765, help="本机工作台的 HTTP 端口")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("charms", help="查找护石").add_argument("query", nargs="?", default="")
    sub.add_parser("ports", help="列出串口")
    sub.add_parser("check", help="检测 ESP32 和蓝牙连接").add_argument("--serial-port")
    sub.add_parser("status", help="查看本轮进度")
    sub.add_parser("stop", help="停止当前轮次")
    for name, help_text in (("plan", "预览目标的等待和 A/B 次数"),
                            ("start", "从 Switch HOME 开始一轮"), ("retry", "关闭当前游戏并重跑一轮")):
        action = sub.add_parser(name, help=help_text)
        action.add_argument("target", help="护石 ID 或唯一目标帧")
        action.add_argument("--timing-ms", type=int, nargs=3, metavar=("MENU_MS", "CYCLES", "CONFIRM_MS"),
                            help="手动使用指定的 Continue 等待毫秒、A/B 次数、选人等待毫秒")
        if name != "plan":
            action.add_argument("--serial-port")
            action.add_argument("--confirm-screen", action="store_true", help="已确认对应的 Switch 起始画面")
    args = parser.parse_args(argv)
    if not 1 <= args.http_port <= 65535:
        parser.error("--http-port 必须在 1–65535 之间")
    try:
        result = run(args)
    except WorkbenchError as exc:
        error = str(exc)
    except (OSError, http.client.HTTPException):
        error = (f"无法完成 127.0.0.1:{args.http_port} 的请求。请确认工作台已启动；"
                 "开始或重试结果不明时，先查 status。")
    else:
        print(json.dumps(result, ensure_ascii=False))
        return 0
    print(json.dumps({"error": error}, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
