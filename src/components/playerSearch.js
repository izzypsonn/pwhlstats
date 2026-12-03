import {fold} from "./stats.js";

/** Search box with its own suggestion list (styled like the site's dropdown menus).
 *  items: [{id, name, note?}] (note: muted text after the name, e.g. team).
 *  Suggestions appear only once something is typed: up to `max` players whose name
 *  contains the text (accents and case ignored), names with a word starting with it
 *  first. Pick with a click / tap, or arrows + Enter (Enter with nothing highlighted
 *  takes the first match); Escape closes the list. onPick(id) is called and the box
 *  empties. */
export function playerSearch(items, {label = "Player", placeholder = "Search players", max = 10, onPick} = {}) {
  const form = document.createElement("form");
  form.className = "player-search";
  form.addEventListener("submit", (e) => e.preventDefault());
  const lab = form.appendChild(document.createElement("label"));
  lab.textContent = label;
  const wrap = form.appendChild(document.createElement("div"));
  wrap.className = "ps-wrap";
  const box = wrap.appendChild(document.createElement("input"));
  box.type = "text";
  box.placeholder = placeholder;
  box.autocomplete = "off";
  box.spellcheck = false;
  box.setAttribute("role", "combobox");
  box.setAttribute("aria-autocomplete", "list");
  box.setAttribute("aria-expanded", "false");
  const menu = wrap.appendChild(document.createElement("ul"));
  menu.className = "ps-menu";
  menu.id = `ps-${Math.random().toString(36).slice(2, 9)}`;
  menu.setAttribute("role", "listbox");
  menu.hidden = true;
  box.setAttribute("aria-controls", menu.id);
  const id = (k) => `${menu.id}-${k}`;
  lab.htmlFor = box.id = `${menu.id}-input`;

  const keyed = items.map((d) => ({...d, key: fold(d.name), words: fold(d.name).split(/[\s\-']+/)}));
  let matches = [], active = -1;

  function close() {
    menu.hidden = true;
    menu.replaceChildren();
    matches = [];
    active = -1;
    box.setAttribute("aria-expanded", "false");
    box.removeAttribute("aria-activedescendant");
  }

  function highlight(k) {
    active = k;
    [...menu.children].forEach((li, i) => li.classList.toggle("active", i === k));
    if (k >= 0) {
      box.setAttribute("aria-activedescendant", id(k));
      menu.children[k].scrollIntoView({block: "nearest"});
    } else box.removeAttribute("aria-activedescendant");
  }

  function pick(d) {
    close();
    box.value = "";
    onPick?.(d.id);
  }

  function update() {
    const q = fold(box.value).trim();
    if (!q) return close();
    const starts = [], contains = [];
    for (const d of keyed) {
      if (d.words.some((w) => w.startsWith(q)) || d.key.startsWith(q)) starts.push(d);
      else if (d.key.includes(q)) contains.push(d);
    }
    matches = [...starts, ...contains].slice(0, max);
    menu.replaceChildren(...(matches.length ? matches.map((d, k) => {
      const li = document.createElement("li");
      li.id = id(k);
      li.setAttribute("role", "option");
      li.append(d.name);
      if (d.note) {
        const note = li.appendChild(document.createElement("span"));
        note.className = "ps-note";
        note.textContent = d.note;
      }
      // pointerdown + preventDefault: the box keeps focus, so the list isn't closed first
      li.addEventListener("pointerdown", (e) => { e.preventDefault(); pick(d); });
      li.addEventListener("pointermove", () => active !== k && highlight(k));
      return li;
    }) : [Object.assign(document.createElement("li"), {className: "ps-empty", textContent: "No skaters match"})]));
    menu.hidden = false;
    box.setAttribute("aria-expanded", "true");
    highlight(-1);
  }

  box.addEventListener("input", update);
  box.addEventListener("focus", update); // reopens if text is still there
  box.addEventListener("blur", close);
  box.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (!matches.length) return;
      e.preventDefault();
      const n = matches.length, step = e.key === "ArrowDown" ? 1 : -1;
      highlight(active < 0 ? (step > 0 ? 0 : n - 1) : (active + step + n) % n);
    } else if (e.key === "Enter") {
      e.preventDefault();
      const d = matches[active >= 0 ? active : 0];
      if (d) pick(d);
    } else if (e.key === "Escape") {
      if (!menu.hidden) { e.preventDefault(); close(); }
    }
  });
  return form;
}
