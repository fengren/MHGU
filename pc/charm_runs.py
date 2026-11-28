"""Run the original alchemy route on the ESP32."""

import logging
from dataclasses import asdict, dataclass, field
from threading import Event, Lock, Thread
from time import monotonic
from uuid import uuid4

from pc.charms import Charm
from pc.controller import Controller, DeviceError, RunInterrupted
from pc.mhxx_route import frame_wait_ms

ACTIVE_STATES = {"executing", "stopping"}
ROUTE_PHASES = {
    "closing": (1, "正在关闭游戏，准备开始下一轮。"),
    "opening": (1, "正在打开游戏，按原脚本连按进入菜单。"),
    "continue_wait": (1, "正在执行 Continue 菜单等待。"),
    "selecting": (1, "正在执行 Continue 连按和选人。"),
    "confirm_wait": (1, "正在执行选人确认等待，等待结束后才发送确认按键。"),
    "loading": (1, "已进入读档步骤；原脚本留有 11 秒加载时间。"),
    "meld": (2, "正在与炼金婆婆交互并提交护石。"),
    "quest": (3, "正在执行鹿角任务并返回村落。"),
    "appraise": (4, "正在回家并鉴定护石。"),
}


class BusyError(RuntimeError):
    """A run is already active."""


class _DispatchError(RuntimeError):
    """A message shown when the route cannot be sent to the board."""


@dataclass
class Run:
    port: str
    route: dict
    target: Charm | None
    stage: int = 0
    route_remaining_ms: int = 0
    id: str = field(default_factory=lambda: uuid4().hex)
    cancel: Event = field(default_factory=Event)
    state: str = "executing"
    message: str = "正在确认手柄状态，准备启动游戏。"
    opened_at: float | None = None
    ended_at: float | None = None
    meld_elapsed_ms: int | None = None
    has_frame_clock: bool | None = None
    continue_presses: int | None = None

    def elapsed_ms(self) -> int | None:
        if self.meld_elapsed_ms is not None:
            return self.meld_elapsed_ms
        if self.opened_at is None:
            return None
        end = self.ended_at if self.ended_at is not None else monotonic()
        return max(0, round((end - self.opened_at) * 1000))

    @property
    def wait_ms(self) -> int:
        return frame_wait_ms(self.route["wait_frames"]) if "wait_frames" in self.route else self.route["wait_ms"]


class Runs:
    def __init__(self, controller_factory=Controller) -> None:
        self._make_controller = controller_factory
        self._lock = Lock()
        self._run: Run | None = None
        self._worker: Thread | None = None

    def snapshot(self) -> dict:
        with self._lock:
            return self._snapshot()

    def _snapshot(self) -> dict:
        run = self._run
        if run is None:
            return {"state": "idle", "remaining_ms": 0}
        return {"id": run.id, "state": run.state, "remaining_ms": run.route_remaining_ms
                if run.state == "executing" else 0, "kind": "route",
                "stage": run.stage, "stage_count": 4, "script_wait_ms": run.wait_ms,
                "script_wait_frames": run.route.get("wait_frames"),
                "continue_wait_ms": run.route["continue_wait_ms"], "continue_cycles": run.route["num_continue"],
                "target": asdict(run.target) if run.target is not None else None,
                "frame_clock": {"elapsed_ms": run.elapsed_ms(), "meld_ms": run.meld_elapsed_ms,
                                "supported": run.has_frame_clock, "continue_presses": run.continue_presses},
                "message": run.message}

    def check(self, port: str) -> dict:
        with self._lock:
            if self._run is not None and self._run.state in ACTIVE_STATES:
                raise BusyError("请先停止当前任务。")
            return self._check(port)

    def _check(self, port: str) -> dict:
        client = self._make_controller(port)
        try:
            status = client.request("STATUS")
            return {"connected": status.get("connected") is True,
                    "streaming": status.get("streaming") is True,
                    "route_ready": status.get("route_v2") is True,
                    "retry_ready": status.get("route_retry") is True,
                    "frame_wait_ready": status.get("route_wait_frames") is True,
                    "busy": status.get("outcome") == "running"}
        finally:
            client.close()

    def start_route(self, port: str, route: dict, *, target: Charm | None) -> dict:
        run = Run(port, route, target)
        with self._lock:
            if self._run is not None and self._run.state in ACTIVE_STATES:
                raise BusyError("已经有一个任务在运行。")
            self._run = run
            self._worker = Thread(target=self._execute, args=(run,), daemon=True)
            self._worker.start()
            return self._snapshot()

    def stop(self) -> dict:
        with self._lock:
            if self._run is not None and self._run.state in ACTIVE_STATES:
                self._run.cancel.set()
                self._run.state = "stopping"
                self._run.message = "正在停止…"
            return self._snapshot()

    def close(self) -> None:
        self.stop()
        if self._worker is not None:
            self._worker.join(timeout=3)

    def _execute(self, run: Run) -> None:
        client = None
        try:
            if run.cancel.is_set():
                raise RunInterrupted()
            client = self._make_controller(run.port)
            self._execute_route(client, run)
            state, message = "complete", "一轮自动炼金指令已完成。请在游戏中核对鉴定结果。"
        except RunInterrupted:
            state, message = "stopped", "本轮已停止。"
        except DeviceError as exc:
            state, message = "error", {
                "not_streaming": "Switch 2 手柄连接已断开。",
                "busy": "ESP32 正在执行另一个动作。",
            }.get(str(exc), "ESP32 拒绝了操作。")
        except TimeoutError as exc:
            logging.getLogger(__name__).warning("ESP32 timeout during run: %s", exc)
            state, message = "error", "ESP32 未及时确认当前动作，本轮已中止。请先核对游戏画面，再检测手柄。"
        except OSError:
            state, message = "error", "ESP32 串口无响应。请检查连接后重新开始。"
        except _DispatchError as exc:
            state, message = "error", str(exc)
        except RuntimeError:
            state, message = "error", "未能确认手柄动作完成。请检查设备连接和游戏画面。"
        finally:
            if client is not None:
                client.close()
        with self._lock:
            run.ended_at = monotonic()
            run.state, run.message = state, message

    def _execute_route(self, client: Controller, run: Run) -> None:
        status = client.request("STATUS")
        if status.get("route_v2") is not True:
            raise _DispatchError("ESP32 不支持板载自动路线，请刷入新版固件。")
        if run.route["origin"] == "retry" and status.get("route_retry") is not True:
            raise _DispatchError("当前固件不支持退出重试，请更新固件后重新检测。")
        if "wait_frames" in run.route and status.get("route_wait_frames") is not True:
            raise _DispatchError("当前固件不支持按帧等待，请更新固件后重新检测。")
        if status.get("streaming") is not True:
            raise _DispatchError("请先在 Switch 2 上配对 ESP32 手柄，再开始自动炼金。")
        if status.get("outcome") == "running":
            raise DeviceError("busy")
        with self._lock:
            run.has_frame_clock = "route_open_age_ms" in status and "route_meld_age_ms" in status

        def progress(reply: dict) -> None:
            phase = ROUTE_PHASES.get(reply.get("route_phase"))
            open_age = reply.get("route_open_age_ms")
            meld_age = reply.get("route_meld_age_ms")
            presses = reply.get("route_continue_presses")
            with self._lock:
                if type(presses) is int and 0 <= presses <= run.route["num_continue"] + 1:
                    run.continue_presses = presses
                if type(open_age) is int and open_age >= 0:
                    if run.opened_at is None:
                        run.opened_at = monotonic() - open_age / 1000
                    if run.meld_elapsed_ms is None and type(meld_age) is int and 0 <= meld_age <= open_age:
                        run.meld_elapsed_ms = open_age - meld_age
                if phase and not run.cancel.is_set():
                    index, message = phase
                    target = run.route.get("wait_frames")
                    left = reply.get("route_remaining_frames")
                    if reply.get("route_phase") == "confirm_wait" and target is not None and type(left) is int and 0 <= left <= target:
                        message = f"ESP32 正在等待选人确认：{target - left} / {target} 帧。"
                    run.stage, run.message = index, message
                    remaining = reply.get("route_remaining_ms", 0)
                    run.route_remaining_ms = remaining if type(remaining) is int and 0 < remaining <= 900000 else 0

        time_limit = 180 + 0.6 * run.route["num_continue"] + (
            run.route["continue_wait_ms"] + run.wait_ms) / 1000
        client.run("RUN_MHXX_ROUTE", cancel=run.cancel, timeout=time_limit, progress=progress, **run.route)
        with self._lock:
            run.stage = 4
