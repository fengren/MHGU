import assert from "node:assert/strict";
import test from "node:test";
import * as timing from "../pc/web/charm-timing.js";

test("the first run uses the target frame without any saved history", () => {
  const early = timing.initialTiming(1716);
  const late = timing.initialTiming(4723);
  assert.equal(early.reason, "");
  assert.equal(late.reason, "");
  assert.deepEqual([early.continue_cycles, early.wait_ms], [0, 100]);
  assert.deepEqual([late.continue_cycles, late.wait_ms], [4, 4600]);
});

test("a console pin sets the cycle count and the initial wait adapts to it", () => {
  const plan = timing.initialTiming(4723, 3);
  assert.equal(plan.reason, "");
  assert.deepEqual([plan.continue_cycles, plan.wait_ms], [3, 28533]);
});

test("initial plans fit the firmware waits or report an unreachable target", () => {
  const longWait = timing.initialTiming(40_000, 0);
  assert.equal(longWait.reason, "");
  assert.equal(longWait.wait_ms, 900_000);
  assert.ok(longWait.continue_wait_ms > 267 && longWait.continue_wait_ms < 900_000);
  assert.ok(timing.initialTiming(4723, 5).reason);
  assert.ok(timing.initialTiming(58_161_487).reason);
});
