"""Estimate a target's first run before any local measurements."""

from pc.mhxx_route import MAX_CONTINUE_CYCLES, MAX_WAIT_FRAMES, MAX_WAIT_MS, WAIT_FPS

# Frame 1714 was observed with 267 ms at Continue, one frame of confirm
# wait, and no extra A/B cycles. Use this as an estimate, not a measured result.
FIRST_RUN_FRAME = 1713
FIRST_RUN_MENU_MS = 267
CYCLE_FRAMES = 700 + 600 * WAIT_FPS // 1000
FIRST_REACHABLE_FRAME = FIRST_RUN_FRAME - FIRST_RUN_MENU_MS * WAIT_FPS // 1000
LAST_REACHABLE_FRAME = (FIRST_REACHABLE_FRAME + MAX_CONTINUE_CYCLES * CYCLE_FRAMES
                        + 2 * MAX_WAIT_FRAMES)


def _frames_to_ms(frames: int) -> int:
    return (frames * 1000 + WAIT_FPS // 2) // WAIT_FPS


def initial_timing(target_frame: int, pinned_cycles: int | None = None) -> dict:
    available = target_frame - FIRST_RUN_FRAME
    cycles = (min(MAX_CONTINUE_CYCLES, max(0, available // CYCLE_FRAMES))
              if pinned_cycles is None else pinned_cycles)
    remaining = available - cycles * CYCLE_FRAMES
    wait = _frames_to_ms(max(0, min(MAX_WAIT_FRAMES, remaining)))
    # Confirm wait has priority. Put any overflow into menu wait.
    menu = FIRST_RUN_MENU_MS + _frames_to_ms(min(0, remaining) + max(0, remaining - MAX_WAIT_FRAMES))
    reason = ""
    if menu < 0:
        reason = ("此目标早于路线的首轮估算范围，可手动调整参数。" if pinned_cycles is None
                  else f"固定 A/B {cycles} 次会超过目标帧，请减少控制台固定次数。")
    elif menu > MAX_WAIT_MS:
        reason = "目标超出当前固件单轮可设置的等待和连按范围。"
    return {"source": "target", "continue_cycles": cycles, "continue_wait_ms": menu,
            "wait_ms": wait, "reason": reason}
