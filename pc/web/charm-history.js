import {automaticReference, estimateTiming, frameTime, readFrame} from "./charm-timing.js";

const key = "mhgu.charm-history.v1";
const el = name => document.getElementById("history-" + name);
const fmt = new Intl.NumberFormat("zh-CN", {maximumFractionDigits: 3});
const signed = new Intl.NumberFormat("zh-CN", {signDisplay: "exceptZero"});
const date = new Intl.DateTimeFormat("zh-CN", {dateStyle: "short", timeStyle: "short"});
const sec = ms => fmt.format(ms / 1000) + " 秒";
const ms = input => Math.round(input.valueAsNumber * 1000);
const describeTiming = timing => `Continue 等待 ${sec(timing.continue_wait_ms)}，A/B 连按 ${fmt.format(timing.continue_cycles)} 次，` +
  `读档前等待 ${timing.wait_frames === null ? sec(timing.wait_ms) : `${fmt.format(timing.wait_frames)} 帧（${sec(timing.wait_ms)}）`}`;
const inputNames = ["kind", "skill1", "points1", "skill2", "points2", "slots"];
const categories = {weathered: "风化", timeworn: "陈旧", shining: "发光", mystery: "谜之"};

export function initHistory({request, lastRun, settings, pinnedCycles, initialTiming, onChange, useAutomatic}) {
  const dialog = el("dialog");
  const form = el("form");
  let records = [], referenceId = null, editing = null, target = null, plan = null, match, catalog, revision = 0;
  let pageOffset = 0, pageSize = 0;

  function message(name, text, error = false) {
    if (el(name).textContent !== text) el(name).textContent = text;
    el(name).dataset.error = error;
  }

  function reference() {
    const pin = pinnedCycles(target);
    const candidates = pin === null ? records : records.filter(row => row.continue_cycles === pin);
    return candidates.find(row => row.id === referenceId && row.frame !== null) ?? automaticReference(candidates, target?.frame);
  }

  function calculatePlan() {
    const row = reference();
    const pin = pinnedCycles(target);
    if (!target || !row) {
      plan = target ? initialTiming(target) : null;
      return;
    }
    plan = estimateTiming(records, row, target.frame);
    if (plan && !plan.reason && pin !== null && plan.continue_cycles !== pin) {
      plan.reason = `控制台固定 A/B ${pin} 次，请手动设置等待，或选择同次数且更接近目标的实测记录。`;
    }
  }

  function renderDifferences() {
    for (const cell of el("rows").querySelectorAll("[data-observed-frame]")) {
      const frame = cell.dataset.observedFrame;
      cell.textContent = target && frame !== "" ? signed.format(Number(frame) - target.frame) : "—";
    }
  }

  function renderPlan(blocked, manual, timing, active) {
    const canRestore = manual && plan && !plan.reason;
    el("apply").hidden = !canRestore;
    el("apply").disabled = blocked || !canRestore;
    if (active) return message("plan", `本轮已下发：${describeTiming(timing)}。`);
    if (!target) return message("plan", "选择目标护石后自动计算等待和 A/B 次数。");
    if (!plan) return message("plan", "工作台未返回目标参数，请检查服务版本并刷新。", true);
    if (manual) {
      const cyclesSource = pinnedCycles(target) !== null ? "" : (plan.source === "target" ?
        "A/B 次数按目标帧计算。" : `A/B 次数根据参考记录（${fmt.format(plan.referenceFrame)} 帧）计算。`);
      return message("plan", timing ? `使用手动等待：${describeTiming(timing)}。${cyclesSource}` : "请检查手动设置的等待时间。");
    }
    if (plan.source === "target") {
      if (plan.reason) return message("plan", plan.reason, true);
      return message("plan", `按目标帧估算：${describeTiming(timing)}。录入实测护石后自动校准。`);
    }
    const {deltaFrames, count, excluded, referenceFrame, reason, titleChanged, cyclesChanged} = plan;
    const direction = deltaFrames > 0 ? "提前" : "晚于";
    const difference = deltaFrames ? `参考结果${direction}目标 ${fmt.format(Math.abs(deltaFrames))} 帧。` : "参考结果与目标同帧。";
    const source = `（参考 ${fmt.format(referenceFrame)} 帧；同设置下 ${count} 条相近记录${count > 1 ? "取中位数" : ""}）` +
      (excluded ? `另有 ${excluded} 条同设置的记录推进量差异较大，本次不纳入。` : "");
    if (reason) return message("plan", difference + reason + source);
    const caution = cyclesChanged ? "连按每次推进量会波动，下一轮请核对结果。" :
      titleChanged ? "改变 Continue 时点可能改变推进量，下一轮请核对结果。" : "";
    message("plan", `按实测校准：${describeTiming(timing)}。${source}${caution}`);
  }

  function button(label, action) {
    const element = document.createElement("button");
    element.type = "button";
    element.className = "secondary";
    element.textContent = label;
    element.addEventListener("click", action);
    return element;
  }

  function renderRows() {
    const selected = reference();
    const pin = pinnedCycles(target);
    const fragment = document.createDocumentFragment();
    for (const record of records) {
      const row = document.createElement("tr");
      row.dataset.selected = record.id === selected?.id;
      const observed = row.insertCell();
      const time = document.createElement("small");
      time.textContent = date.format(record.recorded_at);
      observed.append(record.label, time);
      row.insertCell().textContent = record.frame === null ? "待确认" : `${frameTime(record.frame)} · 第 ${fmt.format(record.frame)} 帧`;
      row.insertCell().dataset.observedFrame = record.frame ?? "";
      row.insertCell().textContent = sec(record.continue_wait_ms);
      row.insertCell().textContent = sec(record.wait_ms);
      row.insertCell().textContent = record.continue_cycles + " 次";
      const actions = row.insertCell();
      actions.className = "history-actions";
      if (record.frame !== null) {
        const isReference = record.id === selected?.id;
        const label = isReference ? (referenceId === record.id ? "手动参考" : "当前参考") : "作为参考";
        actions.append(button(label, () => {
          referenceId = record.id;
          refreshHistory();
          useAutomatic();
        }));
        actions.firstChild.disabled = isReference || !target || (pin !== null && record.continue_cycles !== pin);
      }
      actions.append(button("编辑", () => open(record)), button("删除", () => update(records.filter(entry => entry.id !== record.id))));
      fragment.append(row);
    }
    el("rows").replaceChildren(fragment);
    renderDifferences();
    el("table").hidden = !records.length;
    el("clear").disabled = !records.length;
    el("auto-reference").hidden = referenceId === null;
  }

  function refreshHistory() {
    if (!records.some(row => row.id === referenceId && row.frame !== null)) referenceId = null;
    calculatePlan();
    renderRows();
    if (target) onChange();
  }

  function load() {
    try {
      const raw = JSON.parse(localStorage.getItem(key) ?? "[]");
      if (!Array.isArray(raw) || raw.some(row => !row?.id || !row.input || typeof row.label !== "string" ||
        !Number.isFinite(row.recorded_at) || row.recorded_at < 0 || row.recorded_at > 8.64e15 ||
        (row.frame !== null && !Number.isSafeInteger(row.frame)) ||
        ![row.wait_ms, row.continue_wait_ms, row.continue_cycles].every(Number.isSafeInteger))) throw new Error();
      records = raw;
      refreshHistory();
      message("status", records.length ? `${records.length} 条记录 · 保存在当前浏览器。距目标：正值偏晚，负值偏早。` : "还没有记录。可以直接选目标运行，完成后再录入结果。");
    } catch {
      records = [];
      refreshHistory();
      message("status", "无法读取当前浏览器的护石历史。", true);
    }
  }

  function update(next) {
    try {
      localStorage.setItem(key, JSON.stringify(next));
    } catch {
      message(dialog.open ? "search-status" : "status", "无法保存历史，请检查浏览器的站点存储。", true);
      return false;
    }
    load();
    return true;
  }

  function fillSkills() {
    const kind = catalog?.kinds.find(item => item.id === el("kind").value);
    if (!kind) return;
    [kind.first, kind.second].forEach((skills, index) => el(`skill${index + 1}-list`).replaceChildren(
      ...[...new Set(skills)].sort((a, b) => a.localeCompare(b, "zh-CN")).map(skill => new Option(skill)),
    ));
  }

  function invalidate() {
    revision++;
    match = null;
    el("match").hidden = true;
    el("pages").hidden = true;
    el("candidate").replaceChildren();
    el("search").disabled = el("save").disabled = false;
    message("search-status", "");
  }

  function syncRange() {
    const global = el("scope").value === "global";
    el("range").hidden = el("range").disabled = global;
    if (!catalog) return;
    message("range-help", global ? `搜索第 0–${fmt.format(catalog.max_frame)} 帧，无需填写起止帧。` :
      `起始帧和结束帧最高可填 ${fmt.format(catalog.max_frame)}，一次最多搜索 ${fmt.format(catalog.max_search_frames)} 帧。`);
  }

  function open(record = null) {
    editing = record;
    form.reset();
    syncRange();
    invalidate();
    const run = lastRun();
    const values = record ?? (run?.state === "complete" ? {...run, wait_ms: run.script_wait_ms} : settings());
    el("editor-title").textContent = record ? "编辑护石记录" : "录入一轮";
    el("wait-source").textContent = record ? "" : run?.state === "complete" ? "已带入最近完成一轮的等待，可修改。" : "请核对这组等待与本轮实测一致。";
    el("continue").value = (values?.continue_wait_ms ?? 14900) / 1000;
    el("wait").value = (values?.wait_ms ?? 0) / 1000;
    el("cycles").value = values?.continue_cycles ?? 0;
    if (record) {
      for (const name of inputNames) el(name).value = record.input[name] ?? "";
      el("frame").value = record.frame ?? "";
    }
    dialog.showModal();
    if (catalog) fillSkills();
    else request("result-skills").then(data => {
      catalog = data;
      for (const name of ["first", "last"]) el(name).max = data.max_frame;
      syncRange();
      fillSkills();
    }).catch(() => {});
  }

  function skillInput() {
    return Object.fromEntries(inputNames.map(name => [name, name.startsWith("points")
      ? (el(name).value === "" ? null : el(name).valueAsNumber)
      : name === "slots" ? Number(el(name).value) : el(name).value.trim()]));
  }

  async function searchPage(offset = 0) {
    if (!form.reportValidity()) return;
    if (offset === 0) invalidate();
    const ticket = ++revision;
    const global = el("scope").value === "global";
    const range = global ? {scope: "global"} : {first: el("first").valueAsNumber, last: el("last").valueAsNumber};
    el("search").disabled = el("save").disabled = el("prev").disabled = el("next").disabled = true;
    message("search-status", global ? "正在全局反查…" : "正在查找候选帧…");
    try {
      const result = await request("result-search", {...skillInput(), ...range, offset});
      if (ticket !== revision) return;
      match = result;
      pageOffset = offset;
      if (offset === 0) pageSize = result.frames.length;
      if (!match.count) return message("search-status", "没有找到匹配。请核对第一颗护石的种类、技能顺序和孔位。" +
        (global ? "" : "也可以切换到全局反查。"));
      el("candidate").replaceChildren(new Option("先不确认", ""), ...match.frames.map(frame =>
        new Option(`第 ${fmt.format(frame)} 帧 · ${frameTime(frame)}`, frame)));
      if (match.count === 1 && !el("frame").value.trim()) el("candidate").value = match.frames[0];
      el("match").hidden = false;
      el("pages").hidden = match.count <= pageSize;
      const shown = match.count > pageSize ? `，当前显示第 ${fmt.format(offset + 1)}–${fmt.format(offset + match.frames.length)} 个` : "";
      message("search-status", match.count === 1 ? "找到 1 个候选帧，保存后可用于计算等待。" :
        `找到 ${fmt.format(match.count)} 个候选帧${shown}。请选定，或先保存待确认记录。`);
      el("match").scrollIntoView({block: "nearest"});
    } catch (error) {
      if (ticket === revision) message("search-status", error.message, true);
    } finally {
      if (ticket === revision) {
        el("search").disabled = el("save").disabled = false;
        el("prev").disabled = pageOffset === 0;
        el("next").disabled = !match || pageOffset + pageSize >= match.count;
      }
    }
  }

  el("search").addEventListener("click", () => searchPage());
  el("prev").addEventListener("click", () => searchPage(pageOffset - pageSize));
  el("next").addEventListener("click", () => searchPage(pageOffset + pageSize));
  el("scope").addEventListener("change", () => { syncRange(); invalidate(); });

  form.addEventListener("submit", event => {
    event.preventDefault();
    if (el("save").disabled) return;
    try {
      const input = skillInput();
      const candidate = el("candidate").value;
      const frame = candidate === "" ? readFrame(el("frame").value) : Number(candidate);
      if (frame === null && !input.skill1) throw new Error("请填写实际护石，或输入已知帧号或乱数时间。");
      if (input.skill2 && !input.skill1) throw new Error("请先填写第一技能。");
      for (const i of [1, 2]) if (Boolean(input[`skill${i}`]) !== Number.isInteger(input[`points${i}`])) {
        throw new Error("填写技能时要同时填写对应点数。");
      }
      const skills = match?.observed.skills ?? [1, 2].filter(i => input[`skill${i}`]).map(i => input[`skill${i}`] + input[`points${i}`]).join(" ");
      const label = skills ? `${categories[input.kind]} · ${skills} · ${input.slots} 孔` : "未填写护石";
      const saved = {id: editing?.id ?? crypto.randomUUID(), recorded_at: editing?.recorded_at ?? Date.now(),
        frame, label, input, wait_ms: ms(el("wait")),
        continue_wait_ms: ms(el("continue")), continue_cycles: el("cycles").valueAsNumber};
      const next = editing ? records.map(entry => entry.id === editing.id ? saved : entry) : [saved, ...records];
      if (update(next)) {
        if (!editing && frame !== null && target) useAutomatic();
        dialog.close();
      }
    } catch (error) {
      message("search-status", error.message, true);
    }
  });

  el("kind").addEventListener("change", fillSkills);
  for (const id of ["charm", "first", "last", "frame"]) el(id).addEventListener("input", invalidate);
  el("add").addEventListener("click", () => open());
  el("close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", invalidate);
  el("clear").addEventListener("click", () => {
    if (window.confirm("清空当前浏览器中的全部护石历史？")) update([]);
  });
  el("apply").addEventListener("click", useAutomatic);
  el("auto-reference").addEventListener("click", () => {
    referenceId = null;
    refreshHistory();
    useAutomatic();
  });
  window.addEventListener("storage", event => { if (event.key === key || event.key === null) load(); });
  load();

  return {
    planFor(selected) {
      if (target?.id !== selected?.id) {
        target = selected;
        referenceId = null;
        calculatePlan();
        renderRows();
      }
      return plan;
    },
    renderPlan,
  };
}
