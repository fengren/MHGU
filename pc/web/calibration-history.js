const KEY = "mhgu.calibration-records.v1";
const number = new Intl.NumberFormat("zh-CN");
const seconds = new Intl.NumberFormat("zh-CN", {minimumFractionDigits: 3, maximumFractionDigits: 3});
const date = new Intl.DateTimeFormat("zh-CN", {month: "long", day: "numeric", hour: "2-digit", minute: "2-digit"});

export const formatSeconds = ms => seconds.format(ms / 1000) + " 秒";
export const charmLabel = charm => charm.skills + " · " + charm.slots + " 孔";

function readRecords() {
  const records = JSON.parse(localStorage.getItem(KEY) ?? "[]");
  if (!Array.isArray(records)) throw new Error("invalid records");
  return records;
}

export function initCalibrationHistory(useRecord) {
  const title = document.getElementById("history-title");
  const note = document.getElementById("history-note");
  const list = document.getElementById("history-list");
  let records = [];

  function render() {
    title.textContent = "护石生成记录（" + number.format(records.length) + "）";
    const fragment = document.createDocumentFragment();
    for (const record of records) {
      const row = document.createElement("li");
      const heading = document.createElement("strong");
      heading.textContent = record.observed.category + " · " + charmLabel(record.observed);
      const measured = document.createElement("p");
      const frame = record.frame === null
        ? (record.candidate_count ? "实测帧待确认" : "未找到实测帧")
        : "第 " + number.format(record.frame) + " 帧";
      measured.textContent = (record.timed_wait ? "工作台计时 " : "实等 ") + formatSeconds(record.wait_ms) + " · " + frame +
        " · " + date.format(new Date(record.saved_at));
      row.append(heading, measured);
      if (record.target) {
        const target = document.createElement("p");
        target.textContent = "当时目标：" + charmLabel(record.target) + " · 第 " +
          number.format(record.target.frame) + " 帧";
        row.append(target);
      }
      if (record.frame !== null) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "secondary";
        button.textContent = "用作基准";
        button.addEventListener("click", () => useRecord(record));
        row.append(button);
      }
      fragment.append(row);
    }
    list.replaceChildren(fragment);
  }

  function load() {
    try {
      records = readRecords();
      render();
      note.textContent = records.length ? "记录保存在当前浏览器。" : "还没有记录。录入一轮试跑结果后会显示在这里。";
    } catch {
      records = [];
      render();
      note.textContent = "无法读取当前浏览器的校准记录。";
    }
  }

  load();
  window.addEventListener("storage", event => {
    if (event.key === KEY || event.key === null) load();
  });
  return {
    latestConfirmed: () => records.find(record => record.frame !== null),
    hasRun: id => records.some(record => record.run_id === id),
    append(record) {
      try {
        const updated = [record, ...readRecords()];
        localStorage.setItem(KEY, JSON.stringify(updated));
        records = updated;
      } catch {
        throw new Error("无法保存校准记录，请检查浏览器是否允许保存本站数据。");
      }
      render();
      note.textContent = record.frame === null
        ? "已保存本轮结果。确认实测帧后才能更新计时基准。"
        : "已保存本轮结果。可从记录中重新选择计时基准。";
      if (record.frame === null) title.parentElement.open = true;
    },
  };
}
