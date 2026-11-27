export function initCalibration({request, currentTarget, save}) {
  const el = name => document.getElementById("lookup-" + name);
  const dialog = document.getElementById("lookup");
  const number = new Intl.NumberFormat("zh-CN");
  let catalog, measurement, timedRun;
  let revision = 0;

  function feedback(message, error = false) {
    el("status").dataset.error = error;
    el("status").textContent = message;
  }

  function skillOptions() {
    const kind = catalog.kinds.find(entry => entry.id === el("kind").value);
    for (const [i, skills] of [kind.first, kind.second].entries()) {
      const options = skills.toSorted((a, b) => a.localeCompare(b, "zh-CN"));
      el("skill" + (i + 1) + "-options").replaceChildren(
        ...options.map(skill => new Option(skill, skill)),
      );
    }
  }

  function clearResults() {
    revision++;
    measurement = null;
    el("results").replaceChildren();
    el("results").hidden = true;
    el("save-unresolved").hidden = true;
  }

  function waitSource() {
    const source = el("wait-source");
    source.hidden = !timedRun;
    if (!timedRun) return;
    source.textContent = Math.round(el("wait").valueAsNumber * 1000) === timedRun.timed_wait_ms
      ? "已带入这轮的工作台倒计时。"
      : "已改为手动填写的等待时间。";
  }

  function resetForm() {
    el("form").reset();
    if (catalog) skillOptions();
    el("form").dispatchEvent(new Event("input"));
  }

  function saveRound(frame) {
    if (!measurement) return;
    try {
      save({...measurement, frame});
      timedRun = null;
      resetForm();
      dialog.close();
    } catch (error) {
      feedback(error.message, true);
    }
  }

  async function open(run = null) {
    if (run?.id !== timedRun?.id) {
      timedRun = run;
      resetForm();
      if (run) el("wait").value = (run.timed_wait_ms / 1000).toFixed(3);
    }
    waitSource();
    const target = currentTarget();
    el("target").textContent = target ? "对比目标：" + target.skills + " · " + target.slots +
      " 孔 · 第 " + number.format(target.frame) + " 帧" : "尚未选择目标，保存后可选护石再对比。";
    dialog.showModal();
    if (catalog || el("form").getAttribute("aria-busy") === "true") return;
    el("form").setAttribute("aria-busy", "true");
    feedback("正在加载可用技能…");
    try {
      catalog = await request("calibration");
      el("kind").replaceChildren(...catalog.kinds.map(kind => new Option(kind.name, kind.id)));
      el("first").max = el("last").max = catalog.max_frame;
      skillOptions();
      el("fields").disabled = false;
      if (dialog.open && document.activeElement === el("close")) el("wait").focus();
      feedback("");
    } catch {
      feedback("无法加载技能。请关闭窗口后重试。", true);
    } finally {
      el("form").removeAttribute("aria-busy");
    }
  }
  el("open").addEventListener("click", () => open());
  el("close").addEventListener("click", () => dialog.close());
  el("save-unresolved").addEventListener("click", () => saveRound(null));
  el("kind").addEventListener("change", skillOptions);
  el("form").addEventListener("input", () => {
    clearResults();
    feedback("");
    const hasSecond = Boolean(el("skill2").value.trim());
    el("points2").disabled = !hasSecond;
    el("points2").required = hasSecond;
    if (!hasSecond) el("points2").value = "";
    waitSource();
  });
  el("form").addEventListener("submit", async event => {
    event.preventDefault();
    if (el("fields").disabled) return;
    clearResults();
    const invalid = [...el("form").elements].find(field => field.willValidate && !field.validity.valid);
    if (invalid) {
      const label = invalid.labels[0].firstChild.textContent.trim();
      const range = invalid.closest(".lookup-range");
      if (range) range.open = true;
      feedback("请检查「" + label + "」的填写。", true);
      invalid.focus();
      return;
    }
    const wait = Math.round(el("wait").valueAsNumber * 1000);
    const skill2 = el("skill2").value.trim();
    const search = {
      kind: el("kind").value,
      skill1: el("skill1").value.trim(),
      points1: el("points1").valueAsNumber,
      skill2,
      points2: skill2 ? el("points2").valueAsNumber : null,
      slots: Number(el("slots").value),
      first: el("first").valueAsNumber,
      last: el("last").valueAsNumber,
    };
    const requested = revision;
    el("fields").disabled = true;
    feedback("正在匹配炼金结果…");
    try {
      const {frames, count, observed} = await request("calibration/search", search);
      if (revision !== requested) return;
      measurement = {
        observed, wait_ms: wait, candidate_count: count, run_id: timedRun?.id ?? null,
        timed_wait: timedRun?.timed_wait_ms === wait,
      };
      el("save-unresolved").hidden = false;
      if (!count) {
        feedback("这段范围内没有匹配。请核对护石种类、技能顺序和孔位，或扩大搜索范围。");
        return;
      }
      feedback(count === 1 ? "找到 1 个候选帧。采用该帧会保存本轮结果，并更新等待建议。" :
        "找到 " + number.format(count) + " 个候选帧。" +
        (count > frames.length ? "这里只显示前 " + frames.length + " 个。" : "") +
        "无法判断是哪一帧时，请缩小范围或换一轮炼金结果。");
      for (const frame of frames) {
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.className = "secondary";
        button.textContent = "采用第 " + number.format(frame) + " 帧";
        button.addEventListener("click", () => saveRound(frame));
        item.append(button);
        el("results").append(item);
      }
      el("results").hidden = false;
    } catch (error) {
      if (revision === requested) feedback(error.message, true);
    } finally {
      el("fields").disabled = false;
    }
  });
  return {openTimed: open};
}
