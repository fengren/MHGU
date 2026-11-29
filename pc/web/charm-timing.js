const fps = 30;
const maxWait = 900000;
const maxCycles = 10000;
const nearbyFrameWindow = fps / 2;
export const continueRngAdvance = 700;
// Continue consumes roughly 700 RNG advances; each A/B cycle takes 600 ms.
const cycleFrames = continueRngAdvance + 0.6 * fps;
const maxWaitFrames = maxWait * fps / 1000;
const waitLimitReason = "目标超出当前固件单轮可设置的等待和连按范围。";

// The original route observed frame 1714 with 267 ms at Continue, one
// frame of confirm wait and zero extra A/B cycles. Keep this as an estimate
// for a fresh browser; confirmed local results take priority.
const firstRunMenuWait = 267;
const firstRunFrame = 1713;

export function initialTiming(targetFrame, pinnedCycles = null) {
  const available = targetFrame - firstRunFrame;
  const continue_cycles = pinnedCycles ?? Math.min(maxCycles, Math.max(0, Math.floor(available / cycleFrames)));
  const remaining = available - continue_cycles * cycleFrames;
  const toMs = frames => Math.round(frames * 1000 / fps);
  const wait_ms = toMs(Math.max(0, Math.min(maxWaitFrames, remaining)));
  // The confirm wait carries the remainder unless it reaches the board limit.
  const continue_wait_ms = firstRunMenuWait + toMs(Math.min(0, remaining) + Math.max(0, remaining - maxWaitFrames));
  const reason = continue_wait_ms < 0
    ? (pinnedCycles === null ? "此目标早于路线的首轮估算范围，可手动调整参数。" :
      `固定 A/B ${pinnedCycles} 次会超过目标帧，请减少控制台固定次数。`)
    : continue_wait_ms > maxWait ? waitLimitReason : "";
  return {source: "target", continue_wait_ms, continue_cycles, wait_ms, reason};
}

export function readFrame(input) {
  const text = input.normalize("NFKC").trim();
  if (!text) return null;
  let frame;
  if (/^\d+$/.test(text)) frame = Number(text);
  else {
    const match = text.match(/^(?:(\d+)\s*(?:d|天)\s*)?(?:(\d+)\s*(?:h|小时)\s*)?(?:(\d+)\s*(?:m|分钟|分)\s*)?(?:(\d+)\s*(?:s|秒)\s*)?(?:(\d+)\s*(?:f|帧))?$/i);
    if (!match) throw new Error("请输入帧号，或用「1 分 11 秒 17 帧」的格式填写。");
    const [days, hours, minutes, seconds, frames] = match.slice(1).map(value => Number(value ?? 0));
    if (frames >= fps) throw new Error("时间里的帧数须为 0–29。");
    frame = (((days * 24 + hours) * 60 + minutes) * 60 + seconds) * fps + frames;
  }
  if (!Number.isSafeInteger(frame) || frame > 1_000_000_000) throw new Error("帧号须在 0–10 亿之间。");
  return frame;
}

export function frameTime(frame) {
  const seconds = Math.floor(frame / fps);
  const hours = Math.floor(seconds / 3600);
  return `${hours ? hours + " 小时 " : ""}${Math.floor(seconds / 60) % 60} 分 ${seconds % 60} 秒 ${frame % fps} 帧`;
}

export function automaticReference(records, targetFrame) {
  let closest, nearby;
  let closestError = Infinity, nearbyError = Infinity;
  for (const row of records) {
    if (row.frame === null) continue;
    if (targetFrame == null) return row;
    const error = Math.abs(row.frame - targetFrame);
    if (error < closestError) {
      closest = row;
      closestError = error;
    }
    // Within half a second, prefer the recipe with fewer A/B cycles.
    if (error <= nearbyFrameWindow && (!nearby || row.continue_cycles < nearby.continue_cycles ||
      (row.continue_cycles === nearby.continue_cycles && error < nearbyError))) {
      nearby = row;
      nearbyError = error;
    }
  }
  return nearby ?? closest;
}

const baseFrame = row => row.frame - row.wait_ms * fps / 1000;

export function estimateTiming(records, reference, targetFrame) {
  let {continue_wait_ms, continue_cycles} = reference;
  const comparable = records.filter(row => row.frame !== null && row.continue_wait_ms === continue_wait_ms &&
    row.continue_cycles === continue_cycles).map(baseFrame);
  const referenceBase = baseFrame(reference);
  // A jump near one Continue indicates a different set of outcomes even with identical settings.
  const observed = comparable.filter(frame => Math.abs(frame - referenceBase) < cycleFrames / 2).sort((a, b) => a - b);
  const count = observed.length;
  const zeroWait = (observed[Math.floor((count - 1) / 2)] + observed[Math.floor(count / 2)]) / 2;
  const deltaFrames = targetFrame - (zeroWait + reference.wait_ms * fps / 1000);
  let waitFrames = targetFrame - zeroWait;

  if (waitFrames < -continue_wait_ms * fps / 1000) {
    const removed = Math.min(continue_cycles, Math.ceil((-waitFrames - continue_wait_ms * fps / 1000) / cycleFrames));
    continue_cycles -= removed;
    waitFrames += removed * cycleFrames;
  } else if (deltaFrames >= cycleFrames || waitFrames > maxWaitFrames) {
    // Preserve the reference's cycle count for small corrections, even when its wait is long.
    const advance = waitFrames > maxWaitFrames ? waitFrames : deltaFrames;
    const added = Math.min(maxCycles - continue_cycles, Math.floor(advance / cycleFrames));
    continue_cycles += added;
    waitFrames -= added * cycleFrames;
  }

  let wait_ms = Math.round(waitFrames * 1000 / fps);
  if (wait_ms < 0) {
    continue_wait_ms += wait_ms;
    wait_ms = 0;
  } else if (wait_ms > maxWait) {
    continue_wait_ms += wait_ms - maxWait;
    wait_ms = maxWait;
  }
  const reason = continue_wait_ms < 0 ? "两段等待和连按都减到 0 仍太晚，需要缩短开场到炼金的固定流程。" :
    continue_wait_ms > maxWait ? waitLimitReason : "";
  return {count, excluded: comparable.length - count, referenceFrame: reference.frame, deltaFrames,
    continue_wait_ms, continue_cycles, wait_ms, reason,
    titleChanged: continue_wait_ms !== reference.continue_wait_ms,
    cyclesChanged: continue_cycles !== reference.continue_cycles};
}
