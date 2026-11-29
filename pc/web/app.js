import {initHistory} from "./charm-history.js";
import {continueRngAdvance} from "./charm-timing.js";

const $ = id => document.getElementById(id);
const number = new Intl.NumberFormat("zh-CN");
const activeStates = new Set(["executing", "stopping"]);
const state = {
  charms: [], catalogReady: false, target: null, readyPort: "", routeReady: false, retryReady: false, frameWaitReady: false,
  run: {state: "idle"}, pending: false, feedback: "", actionVersion: 0,
  manualTiming: false, appliedPlan: null, continuePins: {}, initialTiming: {},
};
const pinnedCycles = target => state.continuePins[target?.id] ?? null;
const frameClock = {id: null, started: null, animation: null, continueCycles: null, continuePresses: null};
const timingInputs = {
  "route-wait": "mhgu-route-wait-seconds",
  "route-wait-frames": "mhgu-route-wait-frames",
  "continue-wait": "mhgu-continue-wait-seconds",
  "continue-cycles": "mhgu-continue-cycles",
};
const waitUnitKey = "mhgu-route-wait-unit";
const waitInput = unit => $(unit === "frames" ? "route-wait-frames" : "route-wait");
const frameWaitMs = frames => Math.ceil(frames * 1000 / 30);

async function api(path, body) {
  const reply = await fetch("/api/" + path, body === undefined ? {} : {
    method: "POST",
    mode: "same-origin",
    referrerPolicy: "same-origin",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body),
  }).catch(() => {
    throw new Error("无法连接本机工作台，请确认服务已启动。");
  });
  const result = await reply.json().catch(() => {
    throw new Error("无法读取工作台响应，请刷新页面。");
  });
  if (!reply.ok) throw new Error(result?.error || "请求失败，请重试。");
  return result;
}

function sourceTime(charm) {
  const parts = charm.source_time.match(/^(\d+)d (\d+)h (\d+)m (\d+)s (\d+)f$/);
  if (!parts) return charm.source_time;
  const [, d, h, m, s, f] = parts.map(Number);
  return (d ? d + "天 " : "") + (h ? h + "时 " : "") + m + "分 " + s + "秒 " + f + "帧";
}

function renderRows() {
  const search = $("search").value.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const filtered = state.charms.filter(charm => {
    const haystack = [charm.name, charm.skills, charm.category + "护石", charm.frame, number.format(charm.frame),
      "S" + charm.slots, charm.slots + "孔"].join(" ").toLowerCase();
    return (!$("kind").value || charm.kind === $("kind").value) && search.every(term => haystack.includes(term));
  });
  const fragment = document.createDocumentFragment();
  for (const charm of filtered) {
    const row = document.createElement("tr");
    const cell = row.insertCell();
    const button = document.createElement("button");
    button.type = "button";
    button.className = "target";
    button.dataset.charm = charm.id;
    button.append(charm.skills);
    const category = document.createElement("small");
    category.textContent = charm.category + "护石";
    button.append(category);
    cell.append(button);
    row.insertCell().textContent = charm.slots + "孔";
    row.insertCell().textContent = number.format(charm.frame);
    row.insertCell().textContent = sourceTime(charm);
    fragment.append(row);
  }
  $("rows").replaceChildren(fragment);
  if (state.catalogReady) {
    $("results").textContent = filtered.length
      ? "显示 " + filtered.length + " / " + state.charms.length + " 条"
      : "没有匹配的护石，试试其他技能或帧号。";
  }
  renderControls();
}

function routeSettings() {
  const unit = $("route-wait-unit").value;
  const wait = waitInput(unit);
  if ([wait, $("continue-wait"), $("continue-cycles")].some(input => !input.validity.valid)) return null;
  const frames = unit === "frames" ? wait.valueAsNumber : null;
  return {
    wait_ms: frames === null ? Math.round(wait.valueAsNumber * 1000) : frameWaitMs(frames),
    wait_frames: frames,
    continue_wait_ms: Math.round($("continue-wait").valueAsNumber * 1000),
    continue_cycles: pinnedCycles(state.target) ?? $("continue-cycles").valueAsNumber,
  };
}

function runSettings(plan) {
  if (!state.target || state.manualTiming) return routeSettings();
  if (!plan || plan.reason) return null;
  const {wait_ms, continue_wait_ms, continue_cycles} = plan;
  const frames = $("route-wait-unit").value === "frames" ? Math.round(wait_ms * 30 / 1000) : null;
  return {wait_ms: frames === null ? wait_ms : frameWaitMs(frames), wait_frames: frames, continue_wait_ms, continue_cycles};
}

function elapsedTime(ms) {
  const tenths = Math.floor(ms / 100);
  const minutes = Math.floor(tenths / 600);
  const seconds = ((tenths % 600) / 10).toFixed(1);
  return `${minutes ? `${number.format(minutes)} 分 ` : ""}${seconds} 秒`;
}

function paintFrame(ms, status) {
  const frames = ms === null ? null : Math.floor(ms * 30 / 1000);
  const {continueCycles, continuePresses: presses} = frameClock;
  // The board reports each cycle's A plus the normal Continue A after all cycles.
  const currentCycle = continueCycles === 0 ? 0 : presses === null ? null : Math.min(presses, continueCycles);
  const cycleAdvance = currentCycle === null ? null : currentCycle * continueRngAdvance;
  const totalAdvance = presses === null ? null : presses * continueRngAdvance;
  const values = {
    "elapsed-value": ms === null ? "—" : elapsedTime(ms),
    "continue-value": continueCycles === null ? "—" :
      `${currentCycle === null ? "—" : number.format(currentCycle)} / ${number.format(continueCycles)} 轮`,
    "continue-rng-value": cycleAdvance === null ? "—" : `约 +${number.format(cycleAdvance)} 帧`,
    "rng-value": frames === null || totalAdvance === null ? "—" : number.format(frames + totalAdvance),
  };
  for (const [id, text] of Object.entries(values)) {
    if ($(id).textContent !== text) $(id).textContent = text;
  }
  if (status && $("frame-state").textContent !== status) $("frame-state").textContent = status;
}

function tickFrame() {
  paintFrame(Math.max(0, performance.now() - frameClock.started));
  frameClock.animation = requestAnimationFrame(tickFrame);
}

function pauseFrame() {
  if (frameClock.animation !== null) cancelAnimationFrame(frameClock.animation);
  frameClock.animation = null;
}

function syncFrame(run) {
  const clock = run.frame_clock;
  frameClock.continueCycles = run.continue_cycles ?? null;
  frameClock.continuePresses = clock?.continue_presses ?? null;
  if (!clock) {
    pauseFrame();
    frameClock.id = null;
    frameClock.started = null;
    paintFrame(run.id ? null : 0, run.id ? "此轮没有计时记录" : "等待开始");
    return;
  }
  if (frameClock.id !== run.id) {
    pauseFrame();
    frameClock.id = run.id;
    frameClock.started = null;
  }
  if (clock.meld_ms !== null) {
    pauseFrame();
    paintFrame(clock.meld_ms, "确认炼金键已发出 · 已停表");
  } else if (clock.supported === false) {
    pauseFrame();
    paintFrame(null, "请更新固件以读取开游戏和确认炼金的时间");
  } else if (clock.elapsed_ms === null) {
    pauseFrame();
    paintFrame(0, activeStates.has(run.state) ? "等待 ESP32 打开游戏" : "未收到打开游戏的信号");
  } else if (activeStates.has(run.state)) {
    if (frameClock.started === null) frameClock.started = performance.now() - clock.elapsed_ms;
    paintFrame(Math.max(0, performance.now() - frameClock.started), "计时中 · 等待确认炼金");
    if (frameClock.animation === null) tickFrame();
  } else {
    pauseFrame();
    paintFrame(clock.elapsed_ms, "本轮已结束 · 未收到确认炼金信号");
  }
}

function renderControls() {
  const active = activeStates.has(state.run.state);
  const busy = active || state.pending;
  const selected = active && state.run.target ? state.run.target : state.target;
  const pin = pinnedCycles(selected);
  $("continue-cycles").readOnly = pin !== null;
  if (pin !== null && $("continue-cycles").valueAsNumber !== pin) $("continue-cycles").value = pin;
  const plan = history.planFor(selected);
  const hasPlan = Boolean(plan && !plan.reason);
  if (!busy && !state.manualTiming && hasPlan && state.appliedPlan !== plan) {
    fillTiming(plan);
    state.appliedPlan = plan;
  }
  const timingReady = !state.target || state.manualTiming || hasPlan;
  for (const button of $("rows").querySelectorAll("button")) {
    const chosen = button.dataset.charm === selected?.id;
    button.closest("tr").dataset.selected = chosen;
    button.setAttribute("aria-pressed", chosen);
    button.disabled = active || state.pending;
  }
  $("selection").textContent = selected ? selected.skills + " · " + selected.slots + "孔" : "从清单中选择护石";
  $("target-details").hidden = !selected;
  if (selected) $("target-details").textContent = selected.category + " · 第 " + number.format(selected.frame) +
    " 帧 · 源表命中帧数 " + selected.hit_frames;
  $("settings").disabled = active || state.pending;
  $("check").disabled = !$("port").value;
  const boardReady = Boolean($("port").value && state.readyPort === $("port").value);
  const canUseBoard = !active && !state.pending && boardReady;
  const timing = active ? {
    wait_ms: state.run.script_wait_ms,
    wait_frames: state.run.script_wait_frames ?? null,
    continue_wait_ms: state.run.continue_wait_ms,
    continue_cycles: state.run.continue_cycles,
  } : runSettings(plan);
  const useFrames = $("route-wait-unit").value === "frames";
  const waitHelp = useFrames ? (timing ? `ESP32 按 30 帧/秒计时，约 ${(timing.wait_ms / 1000).toFixed(3)} 秒。` : "ESP32 按 30 帧/秒计时，请输入 0–27000 的整数。") :
    "对应原脚本的 wait_ms。填 0 会直接确认。";
  if ($("route-wait-help").textContent !== waitHelp) $("route-wait-help").textContent = waitHelp;
  const pinNote = pin === null ? "" : ` · 控制台固定 A/B ${pin} 次`;
  const note = (timing ? `· ${timing.continue_wait_ms / 1000} 秒 / ${timing.continue_cycles} 次` : "· 请检查参数") + pinNote;
  if ($("continue-summary").textContent !== note) $("continue-summary").textContent = note;
  const canStart = canUseBoard && state.routeReady && timingReady && timing !== null && (!useFrames || state.frameWaitReady);
  $("route-start").disabled = !canStart;
  $("route-retry").disabled = !canStart || !state.retryReady;
  const cycleLabel = !busy && timing ? ` · A/B ${number.format(timing.continue_cycles)} 次` : "";
  for (const [id, label] of [["route-start", "开始自动炼金"], ["route-retry", "退出重试"]]) {
    const text = label + cycleLabel;
    if ($(id).textContent !== text) $(id).textContent = text;
  }
  let routeNote;
  if (active) routeNote = "";
  else if (!timingReady) routeNote = plan?.reason || "无法为所选护石计算等待参数。";
  else if (!$("port").value) routeNote = "接上 ESP32 后，刷新并选择串口。";
  else if (!boardReady) routeNote = "请先点上方「检测」，等页面显示「手柄已就绪」。";
  else if (!state.routeReady) routeNote = "当前手柄固件不支持自动炼金，请更新固件后重新检测。";
  else if (!timing) routeNote = "请检查等待参数和连按次数。";
  else if (useFrames && !state.frameWaitReady) routeNote = "当前固件不支持按帧等待，请更新固件或切换为秒。";
  else if (!state.retryReady) routeNote = "可以开始自动炼金。使用「退出重试」需要更新固件。";
  else routeNote = "手柄已就绪，可以开始。";
  $("route-note").hidden = !routeNote;
  if ($("route-note").textContent !== routeNote) $("route-note").textContent = routeNote;
  $("stop").disabled = !active || state.run.state === "stopping" || state.pending;
  $("feedback").dataset.error = state.run.state === "error" || Boolean(state.feedback);
  const feedback = state.feedback || state.run.message || "";
  if ($("feedback").textContent !== feedback) $("feedback").textContent = feedback;
  history.renderPlan(busy, state.manualTiming, timing, active);
}

function device(text, ready, hint) {
  $("device-badge").textContent = text;
  $("device-badge").dataset.ready = ready;
  $("device-help").textContent = hint;
}

async function scanPorts() {
  const previous = $("port").value;
  state.readyPort = "";
  state.routeReady = state.retryReady = state.frameWaitReady = false;
  try {
    const {ports} = await api("ports");
    $("port").replaceChildren(new Option(ports.length ? "选择 USB-UART 串口" : "未找到 USB 串口", ""));
    for (const entry of ports) $("port").append(new Option(entry.description + " · " + entry.device, entry.device));
    if (ports.some(entry => entry.device === previous)) $("port").value = previous;
    else if (ports.length === 1) $("port").value = ports[0].device;
    device(ports.length ? "设备未检测" : "设备未连接", false, ports.length
      ? "可以先检测 ESP32 串口，配对 Switch 2 后即可开始。" : "接上 ESP32 的 COM（UART）数据线后刷新。");
  } catch (error) {
    device("扫描失败", false, error.message);
  }
  renderControls();
}

async function checkPort() {
  const port = $("port").value;
  state.pending = true;
  state.readyPort = "";
  state.routeReady = state.retryReady = state.frameWaitReady = false;
  renderControls();
  device("检测中", false, "正在读取 ESP32 状态…");
  try {
    const result = await api("check", {port});
    if (result.streaming && !result.busy) {
      state.readyPort = port;
      state.routeReady = result.route_ready === true;
      state.retryReady = result.retry_ready === true;
      state.frameWaitReady = result.frame_wait_ready === true;
      device("手柄已就绪", true, "ESP32 已连接，蓝牙手柄正在发送状态报告。");
    } else {
      device("ESP32 已连接", false, result.busy ? "ESP32 正在执行其他输入。" : "请在 Switch 2 完成蓝牙手柄配对。");
    }
  } catch (error) {
    device("检测失败", false, error.message);
  } finally {
    state.pending = false;
    renderControls();
  }
}

async function action(kind, payload) {
  if (kind !== "stop") {
    pauseFrame();
    frameClock.id = null;
    frameClock.started = null;
    frameClock.continueCycles = payload.continue_cycles;
    frameClock.continuePresses = null;
    paintFrame(0, "等待 ESP32 打开游戏");
  }
  state.actionVersion += 1;
  state.pending = true;
  state.feedback = "";
  renderControls();
  try {
    state.run = await api(kind, payload);
    syncFrame(state.run);
  } catch (error) {
    state.feedback = error.message;
    syncFrame(state.run);
  } finally {
    state.pending = false;
    renderControls();
    if (kind !== "stop" && !$("stop").disabled) $("stop").focus();
  }
}

async function poll() {
  try {
    if (!state.pending) {
      const version = state.actionVersion;
      const snapshot = await api("run");
      if (!state.pending && version === state.actionVersion) {
        state.run = snapshot;
        syncFrame(snapshot);
        if (state.feedback.startsWith("无法读取任务状态")) state.feedback = "";
        renderControls();
      }
    }
  } catch {
    if (activeStates.has(state.run.state)) {
      if (!state.pending && frameClock.animation !== null) {
        pauseFrame();
        $("frame-state").textContent = "正在重新连接…";
      }
      state.feedback = "无法读取任务状态。如需停止，请在启动工作台的终端按 Ctrl+C。";
      renderControls();
    }
  } finally {
    window.setTimeout(poll, activeStates.has(state.run.state) ? 250 : 1000);
  }
}

$("search").addEventListener("input", renderRows);
$("kind").addEventListener("change", renderRows);
$("rows").addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button || button.disabled) return;
  state.target = state.charms.find(charm => charm.id === button.dataset.charm);
  state.manualTiming = false;
  state.appliedPlan = null;
  renderControls();
});
$("port").addEventListener("change", () => {
  state.readyPort = "";
  state.routeReady = state.retryReady = state.frameWaitReady = false;
  device("设备未检测", false, "检测当前选择的串口。");
  renderControls();
});
$("rescan").addEventListener("click", scanPorts);
$("check").addEventListener("click", checkPort);
function saveTiming() {
  try {
    localStorage.setItem(waitUnitKey, $("route-wait-unit").value);
    for (const [id, key] of Object.entries(timingInputs)) {
      if (!$(id).readOnly && $(id).validity.valid) localStorage.setItem(key, $(id).value);
    }
  } catch { /* The controls still work without browser storage. */ }
}
function showWaitUnit(unit) {
  $("route-wait").hidden = unit === "frames";
  $("route-wait-frames").hidden = unit !== "frames";
  $("route-wait-label").htmlFor = waitInput(unit).id;
}
for (const [id, key] of Object.entries(timingInputs)) {
  const input = $(id);
  try { input.value = localStorage.getItem(key) ?? input.defaultValue; } catch { /* optional */ }
  if (!input.validity.valid) input.value = input.defaultValue;
  input.addEventListener("input", () => {
    state.manualTiming = Boolean(state.target);
    state.appliedPlan = null;
    saveTiming();
    renderControls();
  });
}
let shownWaitUnit = "frames";
try {
  const saved = localStorage.getItem(waitUnitKey);
  if (saved === "frames" || saved === "seconds") shownWaitUnit = saved;
  else if (localStorage.getItem(timingInputs["route-wait"]) !== null) shownWaitUnit = "seconds";
} catch { /* optional */ }
$("route-wait-unit").value = shownWaitUnit;
showWaitUnit(shownWaitUnit);
$("route-wait-unit").addEventListener("change", () => {
  const previous = waitInput(shownWaitUnit);
  const nextUnit = $("route-wait-unit").value;
  if (previous.validity.valid) {
    waitInput(nextUnit).value = nextUnit === "frames" ? Math.round(previous.valueAsNumber * 30) :
      frameWaitMs(previous.valueAsNumber) / 1000;
  }
  shownWaitUnit = nextUnit;
  showWaitUnit(nextUnit);
  if (state.target && !state.manualTiming) state.appliedPlan = null;
  saveTiming();
  renderControls();
});
function fillTiming(timing) {
  $("route-wait").value = timing.wait_ms / 1000;
  $("route-wait-frames").value = Math.round(timing.wait_ms * 30 / 1000);
  $("continue-wait").value = timing.continue_wait_ms / 1000;
  $("continue-cycles").value = timing.continue_cycles;
  saveTiming();
}
const history = initHistory({
  request: api,
  lastRun: () => state.run,
  settings: () => runSettings(history.planFor(state.target)),
  pinnedCycles,
  initialTiming: target => state.initialTiming[target.id] ?? null,
  onChange: renderControls,
  useAutomatic() {
    state.manualTiming = false;
    renderControls();
  },
});
function startRoute(event) {
  if (event.currentTarget.disabled) return;
  const timing = runSettings(history.planFor(state.target));
  if (!timing) return;
  const actionName = event.currentTarget.id === "route-retry" ? "retry" : "route";
  const {wait_frames, wait_ms, ...rest} = timing;
  const wait = wait_frames === null ? {wait_ms} : {wait_frames};
  action(actionName, {port: $("port").value, confirmed: true, charm_id: state.target?.id ?? null, ...rest, ...wait});
}
$("route-start").addEventListener("click", startRoute);
$("route-retry").addEventListener("click", startRoute);
$("stop").addEventListener("click", () => action("stop", {}));

api("charms").then(result => {
  state.charms = result.charms;
  state.continuePins = result.continue_pins ?? {};
  state.initialTiming = result.initial_timing ?? {};
  state.catalogReady = true;
  $("source").href = result.source;
  $("source").hidden = false;
  renderRows();
}).catch(() => {
  $("results").textContent = "加载护石清单失败，请刷新页面。";
});
scanPorts();
poll();
