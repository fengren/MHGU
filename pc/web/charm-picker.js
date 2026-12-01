import {frameTime} from "./charm-timing.js";
import {searchableSkill} from "./skill-select.js";

const $ = id => document.getElementById(id);
const number = new Intl.NumberFormat("zh-CN");
const favoriteKey = "mhgu.charm-favorites.v1";
const recommended = ["weathered-1716", "weathered-4723", "weathered-5401", "weathered-7934"];
const sortedOptions = names => [...names].sort((a, b) => a.localeCompare(b, "zh-CN"))
  .map(name => new Option(name, name));

export function initPicker({request, onSelect, onTarget}) {
  const rows = $("rows");
  const form = $("target-form");
  const fields = form.elements;
  const firstSkill = searchableSkill(fields.skill1);
  const secondSkill = searchableSkill(fields.skill2);
  firstSkill.sync();
  secondSkill.sync();
  const submit = $("target-find");
  const views = [...document.querySelectorAll(".catalog-views button")];
  const byId = new Map();
  let favorites = new Set();
  try {
    const saved = JSON.parse(localStorage.getItem(favoriteKey));
    if (Array.isArray(saved)) favorites = new Set(saved.filter(id => typeof id === "string"));
  } catch { /* The collection can still be used this session. */ }

  let view = "recommended", skills = null, custom = null, error = "";
  let loading = false, loadingFavorites = false, revision = 0;
  let catalogReady = false, sourceFailed = false, skillsFailed = false;
  let selection = null, busy = false;

  function updateSelection(id, locked) {
    selection = id;
    busy = locked;
    for (const button of rows.querySelectorAll(".target")) {
      const chosen = button.dataset.charm === selection;
      button.setAttribute("aria-pressed", chosen);
      button.closest("tr").dataset.selected = chosen;
      button.disabled = busy;
    }
  }

  function makeRow(charm) {
    const row = document.createElement("tr");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "target";
    button.dataset.charm = charm.id;
    const category = document.createElement("small");
    category.textContent = charm.category + "护石";
    button.append(charm.skills, category);
    row.insertCell().append(button);
    row.insertCell().textContent = charm.slots + "孔";
    row.insertCell().textContent = number.format(charm.frame);
    const time = row.insertCell();
    time.className = "charm-time";
    time.textContent = frameTime(charm.frame);

    const star = document.createElement("button");
    star.type = "button";
    star.className = "secondary charm-star";
    star.dataset.favorite = charm.id;
    star.setAttribute("aria-label", `收藏 ${charm.skills}，第 ${charm.frame} 帧`);
    paintStar(star);
    row.insertCell().append(star);
    return row;
  }

  function paintStar(star) {
    const saved = favorites.has(star.dataset.favorite);
    star.setAttribute("aria-pressed", saved);
    star.title = saved ? "取消收藏" : "添加收藏";
    star.textContent = saved ? "★" : "☆";
  }

  function render() {
    let matches = [];
    let status = "";
    if (view === "favorites") {
      matches = [...favorites].map(id => byId.get(id)).filter(Boolean);
      status = matches.length ? `已收藏 ${matches.length} 项` :
        "还没有收藏。点击护石旁的 ☆，下次可以从这里直接选择。";
      if (loadingFavorites) status = "正在加载收藏…";
      else if (matches.length < favorites.size) status = `已显示 ${matches.length} 项；部分收藏暂时无法加载，请刷新重试。`;
    } else if (view === "recommended") {
      if (catalogReady) {
        matches = recommended.map(id => byId.get(id)).filter(Boolean);
        status = "优先尝试目标帧较早的 3 孔护石。";
      } else status = sourceFailed ? "加载护石清单失败，请刷新页面。" : "正在加载护石…";
    } else {
      if (skillsFailed) status = "加载技能选项失败，请刷新页面。";
      else if (!skills) status = "正在加载技能选项…";
      else if (loading) status = "正在查找符合条件的护石…";
      else if (error) status = error;
      else if (custom) {
        ({matches} = custom);
        status = custom.count ? `找到 ${number.format(custom.count)} 个候选帧，显示 ${number.format(custom.offset + 1)}–${number.format(custom.offset + matches.length)}。` :
          "在当前路线可估算的范围内没有找到匹配护石。试试其他点数或孔位。";
      }
    }
    $("results").textContent = status;
    $("results").hidden = !status;
    $("results").dataset.error = Boolean(view === "search" && (skillsFailed || error));
    $("catalog-table").hidden = matches.length === 0;
    rows.replaceChildren(...matches.map(makeRow));
    $("catalog-table").scrollTop = 0;
    const paging = view === "search" && Boolean(custom?.count) && !error && !loading;
    $("target-pages").hidden = !paging || custom.count <= custom.pageSize;
    $("target-prev").disabled = !paging || custom.offset === 0;
    $("target-next").disabled = !paging || custom.offset + matches.length >= custom.count;
    updateSelection(selection, busy);
  }

  function updateSubmit() {
    submit.disabled = !skills || loading || !form.checkValidity();
  }

  function resetSearch() {
    revision++;
    loading = false;
    custom = null;
    error = "";
    updateSubmit();
    render();
  }

  async function find(offset = 0) {
    const version = ++revision;
    const previousPageSize = custom?.pageSize;
    loading = true;
    error = "";
    updateSubmit();
    render();
    try {
      const result = await request("target-search", {
        kind: fields.kind.value, slots: Number(fields.slots.value), offset,
        skill1: fields.skill1.value, points1: Number(fields.points1.value),
        skill2: fields.skill2.value, points2: fields.points2.disabled ? null : Number(fields.points2.value),
      });
      if (version !== revision) return;
      const matches = result.matches.map(remember);
      custom = {matches, offset, count: result.count, pageSize: previousPageSize || matches.length};
    } catch (err) {
      if (version === revision) error = err.message;
    } finally {
      if (version === revision) {
        loading = false;
        updateSubmit();
        render();
      }
    }
  }

  function remember(result) {
    byId.set(result.target.id, result.target);
    onTarget(result.target, result.timing);
    return result.target;
  }

  const selectedKind = () => skills.find(item => item.id === fields.kind.value);

  function updatePoints(index) {
    const name = fields["skill" + index].value;
    const ranges = selectedKind().point_ranges[index === 1 ? "first" : "second"];
    const bounds = ranges[name];
    const points = fields["points" + index];
    points.replaceChildren(new Option("请选择点数", ""));
    if (bounds) {
      const [min, max] = bounds;
      for (let value = max; value >= min; value--) points.add(new Option(value, value));
    }
    points.disabled = !bounds;
    points.required = Boolean(bounds);
  }

  function updateSecondSkill(preferred = "") {
    const names = selectedKind().second.filter(name => name !== fields.skill1.value);
    const second = fields.skill2;
    second.replaceChildren(new Option("无第二技能", ""), ...sortedOptions(names));
    second.disabled = names.length === 0;
    second.value = names.includes(preferred) ? preferred : "";
    secondSkill.sync();
    if (preferred !== second.value) updatePoints(2);
  }

  function updateSkills() {
    fields.skill1.replaceChildren(new Option("请选择技能", ""), ...sortedOptions(selectedKind().first));
    firstSkill.sync();
    updateSecondSkill();
    updatePoints(1);
    updatePoints(2);
  }

  for (const button of views) button.addEventListener("click", () => {
    view = button.dataset.view;
    for (const item of views) item.setAttribute("aria-pressed", item === button);
    form.hidden = view !== "search";
    render();
  });
  form.addEventListener("change", ({target}) => {
    if (!skills) return;
    if (target === fields.kind) updateSkills();
    else if (target === fields.skill1) {
      updatePoints(1);
      updateSecondSkill(fields.skill2.value);
    } else if (target === fields.skill2) updatePoints(2);
    resetSearch();
  });
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (!submit.disabled) find();
  });
  $("target-prev").addEventListener("click", () => find(custom.offset - custom.pageSize));
  $("target-next").addEventListener("click", () => find(custom.offset + custom.pageSize));
  rows.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button || button.disabled) return;
    if (button.dataset.charm) return onSelect(byId.get(button.dataset.charm));

    const id = button.dataset.favorite;
    const saved = !favorites.has(id);
    if (saved) favorites.add(id);
    else favorites.delete(id);
    let persisted = true;
    try { localStorage.setItem(favoriteKey, JSON.stringify([...favorites])); }
    catch { persisted = false; }
    $("favorite-count").textContent = favorites.size;
    $("favorite-notice").textContent = persisted ? (saved ? "已添加收藏。" : "已取消收藏。") :
      "浏览器无法保存收藏，刷新后本次改动可能丢失。";
    if (view === "favorites") {
      const index = button.closest("tr").sectionRowIndex;
      render();
      const stars = rows.querySelectorAll(".charm-star");
      (stars[Math.min(index, stars.length - 1)] ?? views[2]).focus();
    } else paintStar(button);
  });

  request("result-skills").then(result => {
    if (!result.kinds?.[0]?.point_ranges) throw new Error();
    skills = result.kinds;
    fields.kind.replaceChildren(...skills.map(kind => new Option(kind.name, kind.id)));
    fields.kind.disabled = fields.skill1.disabled = false;
    updateSkills();
    updateSubmit();
    if (view === "search") render();
  }).catch(() => {
    skillsFailed = true;
    if (view === "search") render();
  });
  $("favorite-count").textContent = favorites.size;

  return {
    updateSelection,
    async load(charms) {
      catalogReady = true;
      for (const charm of charms) byId.set(charm.id, charm);
      const missing = [...favorites].filter(id => !byId.has(id));
      loadingFavorites = missing.length > 0;
      render();
      await Promise.allSettled(missing.map(async id => remember(await request("target/" + encodeURIComponent(id)))));
      if (loadingFavorites) {
        loadingFavorites = false;
        if (view === "favorites") render();
      }
    },
    showLoadError() {
      sourceFailed = true;
      render();
    },
  };
}
