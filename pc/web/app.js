import {initCalibration} from "./calibration.js";
import {charmLabel, formatSeconds, initCalibrationHistory} from "./calibration-history.js";

const $ = id => document.getElementById(id);
const number = new Intl.NumberFormat("zh-CN");
const activeStates = new Set(["waiting", "executing", "stopping"]);
const state = {
  charms: [], catalogReady: false, target: null, readyPort: "", plan: null,
  run: {state: "idle"}, pending: false, feedback: "", planError: "", revision: 0,
  dismissed: null, actionVersion: 0, calibratedFrom: null,
};
const calibrationFields = ["reference-frame", "reference-wait", "fps", "offset"];
let planTimer;

async function api(path, body) {
  const reply = await fetch("/api/" + path, body === undefined ? {} : {
    method: "POST",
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

function clock(ms) {
  const pad = value => String(value).padStart(2, "0");
  const hours = Math.floor(ms / 3_600_000);
  const minutes = Math.floor(ms / 60_000) % 60;
  const seconds = Math.floor(ms / 1000) % 60;
  return (hours ? pad(hours) + ":" : "") + pad(minutes) + ":" + pad(seconds) +
    "." + String(ms % 1000).padStart(3, "0");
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

function renderControls() {
  const active = activeStates.has(state.run.state);
  const selected = active && state.run.target ? state.run.target : state.target;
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
  const canStart = !active && !state.pending && $("confirmed").checked &&
    $("port").value && state.readyPort === $("port").value;
  $("start").disabled = !canStart || state.plan === null || !state.target;
  $("trial-start").disabled = !canStart || !$("trial-wait").value || !$("trial-wait").validity.valid;
  $("stop").disabled = !active || state.run.state === "stopping" || state.pending;
  const timedRun = unrecordedTiming();
  const trialResult = timedRun && !timedRun.target;
  $("timer-label").textContent = active ? (state.run.target ? "剩余等待" : "试跑剩余")
    : trialResult ? "本轮试跑等待" : "预计等待";
  $("timer").textContent = active ? clock(state.run.remaining_ms)
    : trialResult ? clock(timedRun.timed_wait_ms) : state.plan === null ? "—" : clock(state.plan);
  const showRun = state.run.state !== "idle" && state.run.id !== state.dismissed;
  $("feedback").dataset.error = showRun && state.run.state === "error" || Boolean(state.planError || state.feedback);
  const message = showRun ? state.run.message : "";
  const feedback = state.feedback || message || state.planError || (state.plan === null
    ? "选择目标护石并完成校准。"
    : "检测并确认手柄可用，再核对存档确认页。");
  if ($("feedback").textContent !== feedback) $("feedback").textContent = feedback;
  $("record-timed-run").hidden = !timedRun;
  $("record-timed-run").disabled = state.pending;
  if (timedRun) $("record-timed-run").textContent = "录入定时结果（带入 " +
    formatSeconds(timedRun.timed_wait_ms) + "）";
  renderComparison(active);
}

function renderComparison(active) {
  const node = $("calibration-compare");
  const fields = calibration();
  node.hidden = active || !fields;
  if (node.hidden) return;
  const record = state.calibratedFrom;
  const fromRecord = record?.frame === fields.reference_frame && record.wait_ms === fields.reference_ms;
  let text = (fromRecord ? "实测：" + charmLabel(record.observed) + " · " : "基准：") +
    "第 " + number.format(fields.reference_frame) + " 帧 · 等待 " + formatSeconds(fields.reference_ms) + "。";
  if (state.target) {
    const frames = state.target.frame - fields.reference_frame;
    text += frames ? "实测帧比目标" + (frames > 0 ? "早 " : "晚 ") +
      number.format(Math.abs(frames)) + " 帧。" : "已与目标同帧。";
    if (state.plan !== null) {
      const difference = state.plan - fields.reference_ms;
      text += difference ? "下一轮建议" + (difference > 0 ? "多等 " : "少等 ") +
        formatSeconds(Math.abs(difference)) + "，即等待 " + formatSeconds(state.plan) + "。"
        : "下一轮保持等待 " + formatSeconds(state.plan) + "。";
    }
  } else {
    text += "选择目标护石后可计算下一轮等待。";
  }
  if (node.textContent !== text) node.textContent = text;
}

function calibration() {
  if (!calibrationFields.every(id => $(id).value.trim() && $(id).validity.valid)) return null;
  return {
    reference_frame: Number($("reference-frame").value),
    reference_ms: Math.round($("reference-wait").valueAsNumber * 1000),
    fps: Number($("fps").value),
    offset_ms: Number($("offset").value),
  };
}

function updatePlan() {
  const fields = calibration();
  const revision = ++state.revision;
  clearTimeout(planTimer);
  state.plan = null;
  state.planError = "";
  state.feedback = "";
  if (!activeStates.has(state.run.state)) state.dismissed = state.run.id;
  $("confirmed").checked = false;
  renderControls();
  if (!state.target || !fields) return;
  const targetId = state.target.id;
  planTimer = setTimeout(async () => {
    try {
      const result = await api("plan", {charm_id: targetId, calibration: fields});
      if (revision === state.revision) state.plan = result.delay_ms;
    } catch (error) {
      if (revision === state.revision) state.planError = error.message;
    }
    renderControls();
  }, 130);
}

function device(text, ready, hint) {
  $("device-badge").textContent = text;
  $("device-badge").dataset.ready = ready;
  $("device-help").textContent = hint;
}

async function scanPorts() {
  const previous = $("port").value;
  state.readyPort = "";
  $("confirmed").checked = false;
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
  renderControls();
  device("检测中", false, "正在读取 ESP32 状态…");
  try {
    const result = await api("check", {port});
    if (result.streaming && !result.busy) {
      state.readyPort = port;
      device("手柄已就绪", true, "ESP32 已连接，Switch 2 正在接收手柄报告。");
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
  state.actionVersion += 1;
  state.pending = true;
  state.feedback = "";
  renderControls();
  try {
    state.run = await api(kind, payload);
    $("confirmed").checked = false;
  } catch (error) {
    state.feedback = error.message;
  } finally {
    state.pending = false;
    renderControls();
  }
}

async function poll() {
  try {
    if (!state.pending) {
      const version = state.actionVersion;
      const snapshot = await api("run");
      if (!state.pending && version === state.actionVersion) {
        state.run = snapshot;
        if (state.feedback.startsWith("无法读取任务状态")) state.feedback = "";
        renderControls();
      }
    }
  } catch {
    if (activeStates.has(state.run.state)) {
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
  updatePlan();
});
for (const id of calibrationFields) $(id).addEventListener("input", updatePlan);
$("port").addEventListener("change", () => {
  state.readyPort = "";
  $("confirmed").checked = false;
  device("设备未检测", false, "检测当前选择的串口。");
  renderControls();
});
$("rescan").addEventListener("click", scanPorts);
$("check").addEventListener("click", checkPort);
$("confirmed").addEventListener("change", renderControls);
$("trial-wait").addEventListener("input", renderControls);
$("trial-start").addEventListener("click", () => action("trial", {
  wait_ms: Math.round($("trial-wait").valueAsNumber * 1000), port: $("port").value, confirmed: true,
}));
$("start").addEventListener("click", () => action("run", {
  charm_id: state.target.id, port: $("port").value, calibration: calibration(), confirmed: true,
}));
$("stop").addEventListener("click", () => action("stop", {}));

function applyRecord(record) {
  state.calibratedFrom = record;
  $("reference-frame").value = record.frame;
  $("reference-wait").value = (record.wait_ms / 1000).toFixed(3);
  updatePlan();
}

const history = initCalibrationHistory(record => {
  if (!$("settings").disabled) applyRecord(record);
});

function unrecordedTiming() {
  const run = state.run;
  return run.state === "complete" && Number.isInteger(run.timed_wait_ms) && !history.hasRun(run.id) ? run : null;
}

const calibrationForm = initCalibration({
  request: api,
  currentTarget: () => state.target,
  save: observation => {
    if ($("settings").disabled) throw new Error("请等当前工作台操作结束后再保存记录。");
    const timingReady = ["fps", "offset"].every(id => $(id).validity.valid && $(id).value !== "");
    if (observation.frame !== null && !timingReady) {
      throw new Error("请关闭窗口，在「手动基准与微调」中检查推进率和微调。");
    }
    const target = state.target;
    const record = {
      ...observation,
      saved_at: new Date().toISOString(),
      target: target ? {id: target.id, skills: target.skills, slots: target.slots, frame: target.frame} : null,
      fps: timingReady ? $("fps").valueAsNumber : null,
      offset_ms: timingReady ? $("offset").valueAsNumber : null,
    };
    history.append(record);
    if (record.frame !== null) applyRecord(record);
    else renderControls();
  },
});
$("record-timed-run").addEventListener("click", () => {
  const run = unrecordedTiming();
  if (run) calibrationForm.openTimed(run);
});

api("charms").then(result => {
  state.charms = result.charms;
  state.catalogReady = true;
  $("source").href = result.source;
  $("source").hidden = false;
  const record = history.latestConfirmed();
  if (record) {
    state.target = state.charms.find(charm => charm.id === record.target?.id) ?? null;
    $("fps").value = record.fps;
    $("offset").value = record.offset_ms;
    applyRecord(record);
  }
  renderRows();
}).catch(() => {
  $("results").textContent = "加载护石清单失败，请刷新页面。";
});
scanPorts();
poll();
