"""Run the user-provided MHXX route through the ESP32-S3 serial controller."""

import argparse
import sys
from dataclasses import dataclass

from pc.controller import Controller, RunInterrupted

MAX_STEPS = 16
MAX_BATCH_MS = 30_000
MAX_WAIT_MS = 900_000
WAIT_FPS = 30
MAX_WAIT_FRAMES = MAX_WAIT_MS // 1000 * WAIT_FPS
MAX_CONTINUE_CYCLES = 10_000
DEFAULT_CONTINUE_WAIT_MS = 14_900
START_SCREENS = {
    "start": ("启动与读档", "Switch 主界面选中已完全退出的游戏图标"),
    "meld": ("炼金", "刚读档、角色在可可特村原始位置，准备好三颗护石"),
    "quest": ("任务与返回", "已炼金并结束与炼金婆婆的对话，角色在婆婆处"),
    "appraise": ("鉴定", "任务结束后已返回可可特村，角色在返回位置"),
}


def step_ms(step: dict) -> int:
    return step["wait_ms"] if "wait_ms" in step else step["hold_ms"] + step["gap_ms"]


def waits(ms: int) -> list[dict]:
    return [{"wait_ms": min(5000, ms - elapsed)} for elapsed in range(0, ms, 5000)]


def key(button: str, hold: int, gap: int) -> dict:
    return {"button": button, "hold_ms": hold, "gap_ms": gap}


def taps(button: str, delay: int = 0, repeat: int = 1) -> list[dict]:
    # The original helper holds for 100 ms and adds 100 ms after the last tap.
    return [key(button, 100, max(40, delay + (100 if i == repeat - 1 else 0)))
            for i in range(repeat)]


def keep_awake(ms: int) -> list[dict]:
    if ms <= 10_000:
        return waits(ms)
    cycles, remainder = divmod(ms, 5000)
    return [key("X", 100, 4900) for _ in range(cycles)] + waits(remainder)


@dataclass(frozen=True)
class Stage:
    name: str
    batches: list[list[dict]]

    @property
    def steps(self) -> list[dict]:
        return [step for batch in self.batches for step in batch]


class Route:
    def __init__(self, name: str):
        self.stage = Stage(name, [])
        self.duration = 0

    @staticmethod
    def fits(steps: list[dict]) -> bool:
        return len(steps) <= MAX_STEPS and sum(map(step_ms, steps)) <= MAX_BATCH_MS

    def add(self, *steps: dict) -> None:
        if not steps:
            return
        duration = sum(map(step_ms, steps))
        if len(steps) > MAX_STEPS or duration > MAX_BATCH_MS:
            raise ValueError("同一批动作超过固件时长或步数上限。")
        batches = self.stage.batches
        if (not batches or len(batches[-1]) + len(steps) > MAX_STEPS
                or self.duration + duration > MAX_BATCH_MS):
            batches.append([])
            self.duration = 0
        batches[-1].extend(steps)
        self.duration += duration

    def tap(self, button: str, delay: int = 0, repeat: int = 1) -> None:
        for step in taps(button, delay, repeat):
            self.add(step)

    def wait(self, ms: int) -> None:
        for step in waits(ms):
            self.add(step)

    def stick(self, x: int, y: int, ms: int, gap: int = 100) -> None:
        self.add({"stick": "LEFT", "x": x, "y": y, "hold_ms": ms, "gap_ms": gap})

    def sprint(self, *moves: tuple[int, int, int]) -> None:
        steps = []
        for i, (x, y, ms) in enumerate(moves):
            steps.append(key("R", ms, 0) | {"stick": "LEFT", "x": x, "y": y})
            steps.append(key("R", 100, 40 if i == len(moves) - 1 else 0))
        self.add(*steps)  # Never break a continuous R hold across serial batches.


def start(route: Route, num_continue: int, continue_wait_ms: int, wait_ms: int, *, launch: bool) -> None:
    if launch:
        route.wait(50)
        route.tap("B", 500, 10)
        route.tap("A", 200, 40)
    for step in keep_awake(continue_wait_ms):
        route.add(step)
    for _ in range(num_continue):
        route.add(key("A", 150, 150), key("B", 150, 150))
    select, confirm = taps("A", 250, 2), taps("A", 250, 2)
    idle = keep_awake(wait_ms)
    if Route.fits(select + idle + confirm):
        route.add(*select, *idle, *confirm)
    else:
        route.add(*select)
        while not Route.fits(idle + confirm):
            route.add(idle.pop(0))
        route.add(*idle, *confirm)
    route.wait(11_000)


def meld(route: Route) -> None:
    route.sprint((-26, 100, 3300))  # Match the board's approach to the melder.
    route.tap("A", 100)
    route.tap("B", 250, 6)
    route.tap("A", 100)
    route.tap("UP")
    route.tap("A", 10)
    for i in range(3):
        if i:
            route.tap("DOWN", 10)
        route.tap("A", 10)
    route.tap("A", 100, 2)
    route.wait(350)
    route.tap("A", 100)  # Dismiss the confirmation shown after submitting the charms.
    route.tap("B", 100, 5)


def quest(route: Route) -> None:
    route.wait(800)  # Let the melder's dialog close before moving.
    route.sprint((100, 100, 1500))
    route.tap("A", 250, 3)
    route.tap("B", 250, 4)
    route.wait(100)
    route.tap("UP")
    route.tap("A", 100)
    route.tap("DOWN")
    route.tap("A", 100)
    route.tap("DOWN", 50, 3)
    route.tap("A", 50, 5)
    route.tap("B", 250, 4)
    route.sprint((-100, 0, 800), (0, 100, 2300))
    route.tap("A", 50, 5)
    route.wait(16_000)
    route.tap("PLUS", 250)
    route.tap("A", 250, 2)
    route.tap("DOWN", 50, 2)
    route.tap("A", 250)
    route.tap("RIGHT")
    route.tap("A", 250, 4)
    route.wait(37_000)
    route.tap("UP")
    route.tap("A", 250)
    route.tap("LEFT")
    route.tap("A", 250, 5)
    route.tap("B", 250)
    route.tap("A", 250)
    route.wait(10_000)


def appraise(route: Route) -> None:
    route.tap("X", 250)
    route.tap("A", 250, 2)
    route.wait(3000)
    route.stick(100, 0, 700)
    route.tap("A", 250, 2)
    route.tap("B", 250, 2)
    route.wait(100)
    route.tap("A", 250)
    route.tap("DOWN", 50, 3)
    route.tap("A", 250)
    route.tap("DOWN", 50)
    route.tap("A", 1100, 3)  # 给鉴定和结果画面留出切换时间。


def frame_wait_ms(frames: int) -> int:
    if type(frames) is not int or not 0 <= frames <= MAX_WAIT_FRAMES:
        raise ValueError("选人等待帧数必须是 0–27000 的整数。")
    return (frames * 1000 + WAIT_FPS - 1) // WAIT_FPS


def native_parameters(*, num_continue: int = 0, continue_wait_ms: int = DEFAULT_CONTINUE_WAIT_MS,
                      wait_ms: int = 0, wait_frames: int | None = None, start_from: str = "home") -> dict:
    if start_from not in ("home", "continue", "confirm", "village"):
        raise ValueError("请选择有效的游戏起点。")
    if type(num_continue) is not int or not 0 <= num_continue <= MAX_CONTINUE_CYCLES:
        raise ValueError("Continue 连打次数必须是 0–10000 的整数。")
    if wait_frames is not None:
        if wait_ms != 0 or start_from == "village":
            raise ValueError("只能设置一种选人等待，且须从读档前开始。")
        wait_ms = frame_wait_ms(wait_frames)
    if not all(type(ms) is int and 0 <= ms <= MAX_WAIT_MS for ms in (wait_ms, continue_wait_ms)):
        raise ValueError("等待时间必须是 0–900000 之间的整数毫秒。")
    if start_from == "confirm" and wait_ms < 2000:
        raise ValueError("从存档确认页开始，须等待至少 2 秒。")
    wait = {"wait_ms": wait_ms} if wait_frames is None else {"wait_frames": wait_frames}
    return {"origin": start_from, "num_continue": num_continue,
            "continue_wait_ms": continue_wait_ms, **wait}


def make_route(stage: str, *, num_continue: int = 0, continue_wait_ms: int = DEFAULT_CONTINUE_WAIT_MS,
               wait_ms: int = 0, start_from: str = "home") -> list[Stage]:
    native_parameters(num_continue=num_continue, continue_wait_ms=continue_wait_ms,
                      wait_ms=wait_ms, start_from=start_from)
    stages = []
    names = tuple(START_SCREENS) if stage == "all" else (stage,)
    if stage == "all" and start_from == "village":
        names = names[1:]
    for name in names:
        route = Route(name)
        if name == "start" and start_from == "confirm":
            route.wait(wait_ms)
            route.tap("A", 250)
            route.wait(11000)
        elif name == "start":
            start(route, num_continue, continue_wait_ms, wait_ms, launch=start_from == "home")
        else:
            {"meld": meld, "quest": quest, "appraise": appraise}[name](route)
        stages.append(route.stage)
    return stages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="预览或执行 MHXX 护石炼金路线，默认只预览。")
    parser.add_argument("--stage", choices=("all", *START_SCREENS),
                        help="指定阶段；默认预览完整路线，实际运行须明确选择。")
    parser.add_argument("--num-continue", type=int, default=0, help="Continue 的 A/B 循环次数。")
    parser.add_argument("--continue-wait-ms", type=int, default=DEFAULT_CONTINUE_WAIT_MS, help="Continue 菜单停留毫秒数。")
    parser.add_argument("--wait-ms", type=int, default=0, help="选人是/否画面的额外等待毫秒数。")
    parser.add_argument("--port", help="ESP32 的串口，如 COM5。")
    parser.add_argument("--execute", action="store_true", help="实际发送按键。")
    parser.add_argument("--confirm-screen", action="store_true", help="确认主机已停在所选阶段的起始画面。")
    args = parser.parse_args(argv)
    if args.execute and not (args.port and args.stage and args.confirm_screen):
        parser.error("实际运行需要同时指定 --port、--stage 和 --confirm-screen。")
    if args.stage is None:
        args.stage = "all"
    try:
        stages = make_route(args.stage, num_continue=args.num_continue,
                            continue_wait_ms=args.continue_wait_ms, wait_ms=args.wait_ms)
    except ValueError as exc:
        parser.error(str(exc))

    if not args.execute:
        print("只预览，不连接 ESP32。以下时间只计设备端动作和等待。")
    if args.stage in ("all", "start"):
        print(f"Continue 循环 {args.num_continue} 次；菜单等待 {args.continue_wait_ms} ms；"
              f"是/否等待 {args.wait_ms} ms。")
    for stage in stages:
        title, screen = START_SCREENS[stage.name]
        duration = sum(map(step_ms, stage.steps)) / 1000
        print(f"{stage.name} · {title}：{duration:.2f} 秒 / {len(stage.batches)} 批。起点：{screen}。")
    if not args.execute:
        return 0

    try:
        board = Controller(args.port)
        try:
            status = board.request("STATUS")
            if status.get("route_v1") is not True:
                raise RuntimeError("当前 ESP32 固件不支持炼金路线，请先刷入新版。")
            if status.get("streaming") is not True or status.get("outcome") == "running":
                raise RuntimeError("手柄未就绪，或 ESP32 正在执行其他任务。")
            for stage in stages:
                print(f"正在执行：{START_SCREENS[stage.name][0]}（Ctrl+C 停止）", flush=True)
                for batch in stage.batches:
                    board.run("RUN_SEQUENCE", steps=batch)
            print("路线指令已执行完毕，请在游戏里核对画面和护石结果。")
        finally:
            board.close()
    except (KeyboardInterrupt, RunInterrupted):
        print("已停止，不会发送后续步骤。", file=sys.stderr)
        return 130
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"路线中止：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
