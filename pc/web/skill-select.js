const searchKey = text => text.normalize("NFKC").toLowerCase().replace(/\s+/g, "");

export function searchableSkill(select) {
  const label = select.labels[0];
  const wrapper = document.createElement("div");
  wrapper.className = "skill-combo";

  const input = document.createElement("input");
  input.id = select.id + "-query";
  input.type = "text";
  input.autocomplete = "off";
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-expanded", "false");
  if (select.required) input.setAttribute("aria-required", "true");

  const popup = document.createElement("div");
  popup.className = "skill-popup";
  popup.hidden = true;
  const list = document.createElement("div");
  list.id = select.id + "-options";
  list.className = "skill-options";
  list.setAttribute("role", "listbox");
  label.id = select.id + "-label";
  list.setAttribute("aria-labelledby", label.id);
  input.setAttribute("aria-controls", list.id);
  const empty = document.createElement("p");
  empty.hidden = true;
  empty.setAttribute("role", "status");
  empty.textContent = "没有匹配的技能。";
  popup.append(list, empty);
  wrapper.append(input, popup);
  select.after(wrapper);
  select.hidden = true;
  label.htmlFor = input.id;

  let matches = [], active = -1;

  function setActive(index) {
    if (list.children[active]) list.children[active].classList.remove("is-active");
    active = index;
    const option = list.children[active];
    if (option) {
      option.classList.add("is-active");
      input.setAttribute("aria-activedescendant", option.id);
      const top = option.offsetTop;
      if (top < list.scrollTop) list.scrollTop = top;
      if (top + option.offsetHeight > list.scrollTop + list.clientHeight) {
        list.scrollTop = top + option.offsetHeight - list.clientHeight;
      }
    } else input.removeAttribute("aria-activedescendant");
  }

  function render(query = "", fromTyping = false) {
    const term = searchKey(query);
    matches = [...select.options].filter(option =>
      (option.value || !select.required) && searchKey(option.text).includes(term));
    list.replaceChildren(...matches.map((option, index) => {
      const item = document.createElement("div");
      item.id = list.id + "-" + index;
      item.dataset.index = index;
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", option.selected);
      item.textContent = option.text;
      return item;
    }));
    empty.hidden = matches.length > 0;
    list.scrollTop = 0;
    active = -1;
    setActive(fromTyping && matches.length ? 0 : -1);
  }

  function open() {
    popup.hidden = false;
    input.placeholder = "输入技能名筛选";
    input.setAttribute("aria-expanded", "true");
    render();
  }

  function close() {
    popup.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    input.placeholder = select.options[0]?.text ?? "请选择技能";
    input.value = select.value;
  }

  function choose(index) {
    if (!matches[index]) return;
    const previous = select.value;
    select.value = matches[index].value;
    close();
    if (previous !== select.value) select.dispatchEvent(new Event("change", {bubbles: true}));
  }

  input.addEventListener("focus", () => input.select());
  input.addEventListener("click", () => {
    if (!popup.hidden) return;
    open();
    input.select();
  });
  input.addEventListener("input", () => {
    if (popup.hidden) open();
    render(input.value, true);
  });
  input.addEventListener("blur", close);
  input.addEventListener("keydown", event => {
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (popup.hidden) open();
      if (!matches.length) return;
      const next = active + (event.key === "ArrowDown" ? 1 : -1);
      setActive((next < 0 ? matches.length - 1 : next) % matches.length);
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (popup.hidden) open();
      else choose(active);
    } else if (event.key === "Escape" && !popup.hidden) {
      event.preventDefault();
      close();
      input.select();
    }
  });
  list.addEventListener("mousedown", event => {
    if (event.target.closest("[data-index]")) event.preventDefault();
  });
  list.addEventListener("click", event => {
    const option = event.target.closest("[data-index]");
    if (option) choose(Number(option.dataset.index));
  });

  return {
    sync() {
      input.disabled = select.disabled;
      close();
    },
  };
}
