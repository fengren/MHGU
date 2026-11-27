import {initCalibration} from "./calibration.js";

const $ = id => document.getElementById(id);
const number = new Intl.NumberFormat("zh-CN");
const activeStates = new Set(["waiting", "executing", "stopping"]);
const state = {
  charms: [], catalogReady: false, target: null, readyPort: "", plan: null,
  run: {state: "idle"}, pending: false, feedback: "", planError: "", revision: 0,
  dismissed: null, actionVersion: 0,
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
  const selected = active ? state.run.target : state.target;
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
  $("start").disabled = active || state.pending || state.plan === null || !state.target ||
    !$("confirmed").checked || !$("port").value || state.readyPort !== $("port").value;
  $("stop").disabled = !active || state.run.state === "stopping" || state.pending;
  $("timer-label").textContent = active ? "剩余等待" : "预计等待";
  $("timer").textContent = active ? clock(state.run.remaining_ms)
    : state.plan === null ? "—" : clock(state.plan);
  const showRun = state.run.state !== "idle" && state.run.id !== state.dismissed;
  $("feedback").dataset.error = showRun && state.run.state === "error" || Boolean(state.planError || state.feedback);
  const message = showRun ? state.run.message : "";
  const feedback = state.feedback || message || state.planError || (state.plan === null
    ? "选择护石并填写实测基准。"
    : "检测并确认手柄可用，再核对存档确认页。");
  if ($("feedback").textContent !== feedback) $("feedback").textContent = feedback;
}

function calibration() {
  if (!calibrationFields.every(id => $(id).value.trim() && $(id).validity.valid)) return null;
  return {
    reference_frame: Number($("reference-frame").value),
    reference_ms: Number($("reference-wait").value) * 1000,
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
  planTimer = setTimeout(async () => {
    try {
      const result = await api("plan", {charm_id: state.target.id, calibration: fields});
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
$("start").addEventListener("click", () => action("run", {
  charm_id: state.target.id, port: $("port").value, calibration: calibration(), confirmed: true,
}));
$("stop").addEventListener("click", () => action("stop", {}));

initCalibration({
  request: api,
  currentWait: () => $("reference-wait").value,
  apply: (frame, wait) => {
    if ($("settings").disabled) return false;
    $("reference-frame").value = frame;
    $("reference-wait").value = wait;
    updatePlan();
    return true;
  },
});

api("charms").then(result => {
  state.charms = result.charms;
  state.catalogReady = true;
  $("source").href = result.source;
  $("source").hidden = false;
  renderRows();
}).catch(() => {
  $("results").textContent = "加载护石清单失败，请刷新页面。";
});
scanPorts();
poll();
