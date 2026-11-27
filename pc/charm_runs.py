"""Run one calibrated confirmation with the existing ESP32 serial protocol."""

import time
from dataclasses import asdict, dataclass, field
from threading import Event, Lock, Thread
from uuid import uuid4

from pc.charms import Plan
from pc.controller import Controller, DeviceError, RunInterrupted

ACTIVE_STATES = {"waiting", "executing", "stopping"}
BOARD_LEAD = 1.2


class BusyError(RuntimeError):
    """A run is already active."""


class _DispatchError(RuntimeError):
    """A message shown when a countdown cannot be sent to the board."""


@dataclass
class Run:
    plan: Plan
    port: str
    started: float = field(default_factory=time.monotonic)
    wall_started: float = field(default_factory=time.time)
    id: str = field(default_factory=lambda: uuid4().hex)
    cancel: Event = field(default_factory=Event)
    state: str = "waiting"
    message: str = "倒计时进行中。请保持在存档确认页。"

    @property
    def deadline(self) -> float:
        return self.started + self.plan.delay_ms / 1000


class Runs:
    def __init__(self, controller_factory=Controller) -> None:
        self._make_controller = controller_factory
        self._lock = Lock()
        self._run: Run | None = None

    def snapshot(self) -> dict:
        with self._lock:
            return self._snapshot()

    def _snapshot(self) -> dict:
        run = self._run
        if run is None:
            return {"state": "idle", "remaining_ms": 0}
        snapshot = {
            "id": run.id,
            "state": run.state,
            "remaining_ms": max(0, round((run.deadline - time.monotonic()) * 1000))
            if run.state in ACTIVE_STATES else 0,
            "target": asdict(run.plan.charm) if run.plan.charm is not None else None,
            "message": run.message,
        }
        if run.state == "complete":
            snapshot["timed_wait_ms"] = run.plan.delay_ms
        return snapshot

    def check(self, port: str) -> dict:
        with self._lock:
            if self._run is not None and self._run.state in ACTIVE_STATES:
                raise BusyError("请先停止当前任务。")
        client = self._make_controller(port)
        try:
            status = client.request("STATUS")
            return {"connected": status.get("connected") is True,
                    "streaming": status.get("streaming") is True,
                    "busy": status.get("outcome") == "running"}
        finally:
            client.close()

    def start(self, port: str, plan: Plan) -> dict:
        with self._lock:
            if self._run is not None and self._run.state in ACTIVE_STATES:
                raise BusyError("已经有一个任务在运行。")
            run = self._run = Run(plan, port)
            Thread(target=self._execute, args=(run,), daemon=True).start()
            return self._snapshot()

    def stop(self) -> dict:
        with self._lock:
            if self._run is not None and self._run.state in ACTIVE_STATES:
                self._run.cancel.set()
                self._run.state = "stopping"
                self._run.message = "正在停止…"
            return self._snapshot()

    def _execute(self, run: Run) -> None:
        client = None
        try:
            if run.cancel.is_set():
                raise RunInterrupted()
            client = self._make_controller(run.port)
            steps = self._wait_for_dispatch(client, run)
            with self._lock:
                if run.cancel.is_set():
                    raise RunInterrupted()
                run.state = "executing"
                run.message = "ESP32 正在定时确认存档。"
            client.run("RUN_SEQUENCE", steps=steps, cancel=run.cancel)
            state, message = "complete", "已发送 A 键。请按原路线完成炼金，并在游戏里核对结果。"
        except RunInterrupted:
            state, message = "stopped", "本轮已停止。"
        except DeviceError as exc:
            state, message = "error", {
                "not_streaming": "Switch 2 手柄连接已断开。",
                "busy": "ESP32 正在执行另一个动作。",
            }.get(str(exc), "ESP32 拒绝了操作。")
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
            run.state, run.message = state, message

    @staticmethod
    def _wait_for_dispatch(client: Controller, run: Run) -> list[dict]:
        checked = False
        while True:
            if run.cancel.is_set():
                raise RunInterrupted()
            remaining = run.deadline - time.monotonic()
            if abs(time.time() - run.wall_started - (time.monotonic() - run.started)) > 2:
                raise _DispatchError("检测到系统休眠或时钟变化，本轮未发送按键。")
            if checked and remaining <= BOARD_LEAD:
                if remaining < 0.15:
                    raise _DispatchError("倒计时未能及时交给 ESP32，本轮未发送按键。")
                return [{"wait_ms": round(remaining * 1000)}, {"button": "A", "hold_ms": 80}]
            status = client.request("STATUS")
            if status.get("streaming") is not True:
                raise _DispatchError("Switch 2 尚未连接，或手柄连接已断开。")
            if status.get("outcome") == "running":
                raise DeviceError("busy")
            checked = True
            remaining = run.deadline - time.monotonic()
            if run.cancel.wait(max(0, min(1, remaining - BOARD_LEAD))):
                raise RunInterrupted()
