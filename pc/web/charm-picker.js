import {frameTime} from "./charm-timing.js";

const $ = id => document.getElementById(id);
const number = new Intl.NumberFormat("zh-CN");
const favoriteKey = "mhgu.charm-favorites.v1";
const recommended = ["weathered-1716", "weathered-4723", "weathered-5401", "weathered-7934"];
const normalize = value => value.normalize("NFKC").toLowerCase().trim();

export function initPicker({request, onSelect, onTarget}) {
  const rows = $("rows");
  const form = $("target-form");
  const fields = form.elements;
  const views = [...document.querySelectorAll(".catalog-views button")];
  const byId = new Map();
  let favorites = new Set();
  try {
    const saved = JSON.parse(localStorage.getItem(favoriteKey));
    if (Array.isArray(saved)) favorites = new Set(saved.filter(id => typeof id === "string"));
  } catch { /* The collection can still be used this session. */ }

  let view = "recommended", source = null, skills = null, custom = null, error = "";
  let loading = false, loadingFavorites = false, sourceFailed = false, revision = 0;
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
    let status = "正在加载护石…";
    if (view === "favorites") {
      matches = [...favorites].map(id => byId.get(id)).filter(Boolean);
      status = matches.length ? `已收藏 ${matches.length} 项` :
        "还没有收藏。点击护石旁的 ☆，下次可以从这里直接选择。";
      if (loadingFavorites) status = "正在加载收藏…";
      else if (matches.length < favorites.size) status = `已显示 ${matches.length} 项；部分收藏暂时无法加载，请刷新重试。`;
    } else if (sourceFailed) {
      status = "加载护石清单失败，请刷新页面。";
    } else if (source && view === "recommended") {
      matches = recommended.map(id => byId.get(id)).filter(Boolean);
      status = "优先尝试目标帧较早的 3 孔护石。";
    } else if (view === "search" && loading) {
      status = "正在查找符合条件的护石…";
    } else if (view === "search" && error) {
      status = error;
    } else if (view === "search" && custom) {
      ({matches} = custom);
      status = custom.count ? `找到 ${number.format(custom.count)} 个候选帧，显示 ${number.format(custom.offset + 1)}–${number.format(custom.offset + matches.length)}。` :
        "在当前路线可估算的范围内没有找到匹配护石。试试其他点数或孔位。";
    } else if (source) {
      const terms = normalize($("search").value).split(/\s+/).filter(Boolean);
      matches = source.filter(charm => {
        const text = normalize(`${charm.name} ${charm.skills} ${charm.category}护石 ${charm.frame} ${number.format(charm.frame)} S${charm.slots} ${charm.slots}孔`);
        return terms.every(term => text.includes(term));
      });
      status = matches.length ? `源表 · ${matches.length} 条` :
        "源表中没有匹配项。可以展开自定义搜索，按技能和孔位查找。";
    }
    $("results").textContent = status;
    $("results").dataset.error = Boolean(view === "search" && error);
    $("catalog-table").hidden = matches.length === 0;
    rows.replaceChildren(...matches.map(makeRow));
    $("catalog-table").scrollTop = 0;
    const paging = view === "search" && Boolean(custom?.count) && !error && !loading;
    $("target-pages").hidden = !paging || custom.count <= custom.pageSize;
    $("target-prev").disabled = !paging || custom.offset === 0;
    $("target-next").disabled = !paging || custom.offset + matches.length >= custom.count;
    updateSelection(selection, busy);
  }

  function resetSearch() {
    revision++;
    loading = false;
    custom = null;
    error = "";
    $("target-find").disabled = !skills;
    render();
  }

  async function find(offset = 0) {
    const version = ++revision;
    const previousPageSize = custom?.pageSize;
    loading = true;
    error = "";
    $("target-find").disabled = true;
    render();
    try {
      const result = await request("target-search", {
        kind: fields.kind.value, slots: Number(fields.slots.value), offset,
        skill1: fields.skill1.value.trim(), points1: fields.points1.valueAsNumber,
        skill2: fields.skill2.value.trim(), points2: fields.points2.disabled ? null : fields.points2.valueAsNumber,
      });
      if (version !== revision) return;
      const matches = result.matches.map(remember);
      custom = {matches, offset, count: result.count, pageSize: previousPageSize || matches.length};
      $("search").value = "";
    } catch (err) {
      if (version === revision) error = err.message;
    } finally {
      if (version === revision) {
        loading = false;
        $("target-find").disabled = false;
        render();
      }
    }
  }

  function remember(result) {
    byId.set(result.target.id, result.target);
    onTarget(result.target, result.timing);
    return result.target;
  }

  function updateSkillOptions() {
    const kind = skills.find(item => item.id === fields.kind.value);
    for (const [index, key] of [[1, "first"], [2, "second"]]) {
      $("target-skills" + index).replaceChildren(...kind[key].map(name => new Option(name)));
    }
  }

  for (const button of views) button.addEventListener("click", () => {
    view = button.dataset.view;
    for (const item of views) item.setAttribute("aria-pressed", item === button);
    $("catalog-search").hidden = view !== "search";
    render();
  });
  $("search").addEventListener("input", resetSearch);
  form.addEventListener("input", () => {
    const second = Boolean(fields.skill2.value.trim());
    fields.points2.disabled = !second;
    fields.points2.required = second;
    resetSearch();
  });
  fields.kind.addEventListener("change", () => {
    fields.skill1.value = fields.skill2.value = fields.points1.value = fields.points2.value = "";
    fields.points2.required = false;
    fields.points2.disabled = true;
    updateSkillOptions();
    resetSearch();
  });
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (skills && !loading) find();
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
    skills = result.kinds;
    fields.kind.replaceChildren(...skills.map(kind => new Option(kind.name, kind.id)));
    updateSkillOptions();
    $("target-find").disabled = false;
  }).catch(() => {
    $("target-find").textContent = "技能载入失败，请刷新";
  });
  $("favorite-count").textContent = favorites.size;

  return {
    updateSelection,
    async load(charms) {
      source = charms;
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
