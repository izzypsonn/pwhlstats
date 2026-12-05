// Shared filters, aggregation and formats for the team / skater / goalie pages.
// Data: src/data/stats.zip.py (built by stats/tables.py).
import {html} from "npm:htl";

export const seasonLabel = (y) => (y === 2024 ? "2024" : `${y - 1}–${String(y).slice(2)}`);

export const SEASON_TYPES = new Map([
  ["Regular season", ["regular"]],
  ["Playoffs", ["playoffs"]],
  ["Regular season + playoffs", ["regular", "playoffs"]]
]);

// situation codes in the data: 5v5, EV (4v4 / 3v3), PP, PK, EA (own net empty),
// EN (opponent's net empty), XX (both empty), UNK (no strength row)
export const SITUATIONS = new Map([
  ["All situations", null],
  ["5v5", ["5v5"]],
  ["Even strength", ["5v5", "EV"]],
  ["Power play", ["PP"]],
  ["Penalty kill", ["PK"]]
]);

export const GOALIE_SITUATIONS = new Map([
  ["All situations", null],
  ["5v5", ["5v5"]],
  ["Even strength", ["5v5", "EV"]],
  ["Penalty kill", ["PK"]],
  ["Power play", ["PP"]]
]);

/** ISO date string (YYYY-MM-DD) of a CSV date (autoType makes Dates, at UTC midnight). */
export const isoDate = (d) => (d instanceof Date ? d.toISOString().slice(0, 10) : String(d).slice(0, 10));
const fmtDate = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-US",
  {month: "short", day: "numeric", year: "numeric", timeZone: "UTC"});

/** The season filters: a Seasons checkbox menu (with a "Date range" switch inside)
 *  and the season type. `games` is the games table (game_id, season_id, date). */
export function seasonInputs(seasons, games) {
  return {pick: seasonPicker(seasons, games), type: dropdown(SEASON_TYPES.keys(), {label: "Season type"})};
}

/** Seasons menu: one checkbox per season (default: the latest), and a "Date range"
 *  switch that swaps the checkboxes for From / To dates. .value is
 *  {dates: false, years: [...]} or {dates: true, from: "YYYY-MM-DD", to: "YYYY-MM-DD"};
 *  fires "input" on change (works with Generators.input). At least one season stays
 *  checked, and the date range can't run backwards. */
export function seasonPicker(seasons, games) {
  const years = [...new Set(seasons.map((d) => d.season_year))].sort((a, b) => b - a);
  const yearOf = new Map(seasons.map((d) => [d.season_id, d.season_year]));
  const span = new Map(); // year -> [first, last] game date
  for (const g of games) {
    const y = yearOf.get(g.season_id), d = isoDate(g.date);
    const sp = span.get(y);
    if (!sp) span.set(y, [d, d]);
    else (sp[0] = d < sp[0] ? d : sp[0]), (sp[1] = d > sp[1] ? d : sp[1]);
  }
  const allDates = games.map((g) => isoDate(g.date)).sort();
  const minDate = allDates[0], maxDate = allDates[allDates.length - 1];

  const form = document.createElement("form");
  form.className = "cat-picker season-picker";
  form.addEventListener("submit", (e) => e.preventDefault());
  const lab = form.appendChild(document.createElement("label"));
  lab.textContent = "Seasons";
  const details = form.appendChild(document.createElement("details"));
  const summary = details.appendChild(document.createElement("summary"));
  const list = details.appendChild(document.createElement("div"));
  list.className = "cat-list";

  const yearBox = list.appendChild(document.createElement("div"));
  const boxes = years.map((y, i) => {
    const row = yearBox.appendChild(document.createElement("label"));
    const box = row.appendChild(document.createElement("input"));
    box.type = "checkbox";
    box.checked = i === 0;
    row.append(seasonLabel(y));
    return box;
  });

  const sep = list.appendChild(document.createElement("div"));
  sep.className = "cat-sep";
  const switchRow = list.appendChild(document.createElement("label"));
  const dateSwitch = switchRow.appendChild(document.createElement("input"));
  dateSwitch.type = "checkbox";
  switchRow.append("Date range");

  const dateBox = list.appendChild(document.createElement("div"));
  dateBox.className = "date-fields";
  const dateInput = (text) => {
    const row = dateBox.appendChild(document.createElement("label"));
    row.append(text);
    const input = row.appendChild(document.createElement("input"));
    input.type = "date";
    input.min = minDate;
    input.max = maxDate;
    return input;
  };
  const fromIn = dateInput("From");
  const toIn = dateInput("To");

  const checkedYears = () => years.filter((_, i) => boxes[i].checked);
  function syncDates() {
    // no backwards range: clamp, then limit each box by the other
    if (fromIn.value && toIn.value && fromIn.value > toIn.value) toIn.value = fromIn.value;
    toIn.min = fromIn.value || minDate;
    fromIn.max = toIn.value || maxDate;
  }
  function update() {
    const dates = dateSwitch.checked;
    yearBox.hidden = dates;
    sep.hidden = dates;
    dateBox.hidden = !dates;
    if (dates) {
      syncDates();
      form.value = {dates: true, from: fromIn.value, to: toIn.value};
      summary.textContent = `${fmtDate(fromIn.value)} – ${fmtDate(toIn.value)}`;
    } else {
      const ys = checkedYears();
      form.value = {dates: false, years: ys};
      summary.textContent = ys.length === years.length ? "All" : ys.length === 1 ? seasonLabel(ys[0]) : `${ys.length} seasons`;
    }
  }
  let last = "";
  function changed(e) {
    e.stopPropagation(); // only the form's own "input" event should reach listeners
    if (e.target === dateSwitch && dateSwitch.checked) {
      // start the date range at the span of the checked seasons
      const ys = checkedYears();
      fromIn.value = ys.map((y) => span.get(y)?.[0]).filter(Boolean).sort()[0] ?? minDate;
      toIn.value = ys.map((y) => span.get(y)?.[1]).filter(Boolean).sort().pop() ?? maxDate;
    }
    if (boxes.includes(e.target) && !checkedYears().length) e.target.checked = true; // keep one season
    if ((e.target === fromIn && !fromIn.value) || (e.target === toIn && !toIn.value)) return; // half-typed date
    update();
    const key = JSON.stringify(form.value);
    if (key === last) return;
    last = key;
    form.dispatchEvent(new Event("input", {bubbles: true}));
  }
  list.addEventListener("input", changed);
  list.addEventListener("change", changed);
  document.addEventListener("click", (e) => {
    if (!details.contains(e.target)) details.open = false;
  });
  update();
  last = JSON.stringify(form.value);
  return form;
}

/** The games in scope for a season-picker value and season type: Map game_id ->
 *  {season_id, year, type, date, shift_ok}, plus the seasons covered and a label. */
export function gameScope(seasons, games, pick, type) {
  const types = SEASON_TYPES.get(type);
  const info = new Map(seasons.map((d) => [d.season_id, d]));
  const byGame = new Map();
  for (const g of games) {
    const s = info.get(g.season_id);
    if (!s || !types.includes(s.season_type)) continue;
    const date = isoDate(g.date);
    if (pick.dates ? date < pick.from || date > pick.to : !pick.years.includes(s.season_year)) continue;
    byGame.set(g.game_id, {season_id: g.season_id, year: s.season_year, type: s.season_type, date, shift_ok: g.shift_ok});
  }
  const years = [...new Set([...byGame.values()].map((d) => d.year))].sort((a, b) => a - b);
  const picked = pick.dates ? years : [...pick.years].sort((a, b) => a - b);
  const consecutive = picked.every((y, i) => i === 0 || y === picked[i - 1] + 1);
  return {
    games: byGame,
    dates: pick.dates,
    years,
    multi: years.length > 1,
    // season ids picked by season (not dates) and type: used for whole-season stats (Gold Plan)
    seasonIds: new Set(pick.dates ? [] : seasons.filter((d) => pick.years.includes(d.season_year) && types.includes(d.season_type)).map((d) => d.season_id)),
    label: pick.dates ? `${fmtDate(pick.from)} – ${fmtDate(pick.to)}`
      : picked.length === 1 ? seasonLabel(picked[0])
      : consecutive ? `${seasonLabel(picked[0])} to ${seasonLabel(picked[picked.length - 1])}`
      : picked.map(seasonLabel).join(", ")
  };
}

/** Sum `fields` of rows grouped by key(row): Map key -> {field: sum}. */
export function sumBy(rows, key, fields) {
  const out = new Map();
  for (const d of rows) {
    const k = key(d);
    let o = out.get(k);
    if (!o) out.set(k, (o = Object.fromEntries(fields.map((f) => [f, 0]))));
    for (const f of fields) o[f] += +d[f] || 0;
  }
  return out;
}

export const zeros = (fields) => Object.fromEntries(fields.map((f) => [f, 0]));
export const ratio = (a, b) => (b > 0 ? a / b : NaN);
export const share = (a, b) => (a + b > 0 ? a / (a + b) : NaN);
export const per60 = (x, toi) => (toi > 0 ? (x * 3600) / toi : NaN);

/** Strip accents and case for name search. */
export const fold = (s) => String(s ?? "").normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

/** Distinct values in first-seen order joined with "/" (e.g. teams of a traded player). */
export const joined = (values) => [...new Set(values)].join("/");

export const fmt = {
  int: (v) => Math.round(v).toLocaleString("en-US"),
  f1: (v) => v.toFixed(1),
  f2: (v) => v.toFixed(2),
  pct: (v) => (100 * v).toFixed(1), // header carries the %
  sv: (v) => v.toFixed(3).replace(/^0/, ""), // .915
  pp: (v) => (v >= 0 ? "+" : "−") + Math.abs(100 * v).toFixed(2), // percentage points
  signed1: (v) => (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(1),
  signed2: (v) => (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(2),
  signed3: (v) => (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(3),
  minutes: (s) => Math.round(s / 60).toLocaleString("en-US"),
  mmss: (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`.replace(/:60$/, ":59")
};

/** Count or rate formatter depending on the stat mode. */
export const countFmt = (rates) => (rates ? fmt.f2 : fmt.int);
export const xgFmt = (rates) => (rates ? fmt.f2 : fmt.f1);

let ddCount = 0;

/** Single-choice dropdown styled like the category picker (a native <select>'s open
 *  list can't be styled). Drop-in for Inputs.select(options, {label, value, format}):
 *  .value is the chosen option and it fires "input" on change, so Generators.input
 *  works. Keyboard: Enter / Space / arrows open it, arrows move, Escape closes. */
export function dropdown(options, {label, value, format = String} = {}) {
  options = [...options];
  const form = document.createElement("form");
  form.className = "dd-input";
  form.addEventListener("submit", (e) => e.preventDefault());
  const id = `dd-${++ddCount}`;
  const lab = form.appendChild(document.createElement("label"));
  lab.textContent = label ?? "";
  lab.htmlFor = id;
  const wrap = form.appendChild(document.createElement("div"));
  wrap.className = "dd";
  const button = wrap.appendChild(document.createElement("button"));
  button.type = "button";
  button.id = id;
  button.className = "dd-button";
  button.setAttribute("aria-haspopup", "listbox");
  button.setAttribute("aria-expanded", "false");
  const list = wrap.appendChild(document.createElement("div"));
  list.className = "dd-list";
  list.setAttribute("role", "listbox");
  list.hidden = true;

  let index = Math.max(0, value === undefined ? 0 : options.indexOf(value));
  const items = options.map((o, i) => {
    const b = list.appendChild(document.createElement("button"));
    b.type = "button";
    b.className = "dd-option";
    b.setAttribute("role", "option");
    b.textContent = format(o);
    b.addEventListener("click", () => {
      choose(i);
      close();
      button.focus();
    });
    return b;
  });

  function render() {
    button.textContent = format(options[index]);
    items.forEach((b, i) => {
      b.classList.toggle("selected", i === index);
      b.setAttribute("aria-selected", String(i === index));
    });
    form.value = options[index];
  }
  function choose(i) {
    if (i === index) return;
    index = i;
    render();
    form.dispatchEvent(new Event("input", {bubbles: true}));
  }
  function open() {
    list.hidden = false;
    button.setAttribute("aria-expanded", "true");
    items[index]?.focus();
  }
  function close() {
    list.hidden = true;
    button.setAttribute("aria-expanded", "false");
  }

  button.addEventListener("click", () => (list.hidden ? open() : close()));
  button.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      open();
    }
  });
  list.addEventListener("keydown", (e) => {
    const i = items.indexOf(document.activeElement);
    // move focus to the nearest enabled option from j in direction step
    const go = (j, step) => {
      e.preventDefault();
      for (; j >= 0 && j < items.length; j += step) if (!items[j].disabled) return items[j].focus();
    };
    if (e.key === "ArrowDown") go(i + 1, 1);
    else if (e.key === "ArrowUp") go(i - 1, -1);
    else if (e.key === "Home") go(0, 1);
    else if (e.key === "End") go(items.length - 1, -1);
    else if (e.key === "Escape") {
      e.preventDefault();
      close();
      button.focus();
    } else if (e.key === "Tab") close();
  });
  document.addEventListener("click", (e) => {
    if (!wrap.contains(e.target)) close();
  });
  /** Gray out (and block) the options for which pred(option) is true. */
  form.disable = (pred) => items.forEach((b, i) => (b.disabled = i !== index && Boolean(pred(options[i]))));
  render();
  return form;
}

/** Row of toggle buttons, each on or off independently. .value is the array of
 *  options that are on; fires "input" on change (works with Generators.input). */
export function toggleGroup(options, {label, value = options} = {}) {
  options = [...options];
  const form = document.createElement("form");
  form.className = "toggle-group";
  form.addEventListener("submit", (e) => e.preventDefault());
  const lab = form.appendChild(document.createElement("span"));
  lab.className = "toggle-label";
  lab.textContent = label ?? "";
  const row = form.appendChild(document.createElement("div"));
  row.className = "toggle-buttons";
  row.setAttribute("role", "group");
  if (label) row.setAttribute("aria-label", label);
  const buttons = options.map((o) => {
    const b = row.appendChild(document.createElement("button"));
    b.type = "button";
    b.textContent = o;
    b.setAttribute("aria-pressed", String(value.includes(o)));
    b.addEventListener("click", () => {
      b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true"));
      update();
      form.dispatchEvent(new Event("input", {bubbles: true}));
    });
    return b;
  });
  const update = () => (form.value = options.filter((_, i) => buttons[i].getAttribute("aria-pressed") === "true"));
  update();
  return form;
}

/** On / Off switch styled like toggleGroup. .value is true or false; fires
 *  "input" on change (works with Generators.input). */
export function onOffSwitch({label, value = false} = {}) {
  const form = document.createElement("form");
  form.className = "toggle-group";
  form.addEventListener("submit", (e) => e.preventDefault());
  const lab = form.appendChild(document.createElement("span"));
  lab.className = "toggle-label";
  lab.textContent = label ?? "";
  const row = form.appendChild(document.createElement("div"));
  row.className = "toggle-buttons";
  row.setAttribute("role", "group");
  if (label) row.setAttribute("aria-label", label);
  const buttons = [true, false].map((on) => {
    const b = row.appendChild(document.createElement("button"));
    b.type = "button";
    b.textContent = on ? "On" : "Off";
    b.addEventListener("click", () => {
      if (form.value === on) return;
      set(on);
      form.dispatchEvent(new Event("input", {bubbles: true}));
    });
    return b;
  });
  function set(on) {
    form.value = on;
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", String((i === 0) === on)));
  }
  set(Boolean(value));
  return form;
}

/** Dropdown of checkboxes for choosing column groups. Works with Generators.input:
 *  .value is the array of checked categories, and it fires "input" on change.
 *  With `selectAll`, a "Select all" box on top checks or clears every box. */
export function categoryPicker(categories, {label = "Categories", value = categories, icon, selectAll = false} = {}) {
  const form = document.createElement("form");
  form.className = "cat-picker";
  form.addEventListener("submit", (e) => e.preventDefault());
  const lab = form.appendChild(document.createElement("label"));
  lab.textContent = label;
  const details = form.appendChild(document.createElement("details"));
  const summary = details.appendChild(document.createElement("summary"));
  const list = details.appendChild(document.createElement("div"));
  list.className = "cat-list";
  let allBox;
  if (selectAll) {
    const row = list.appendChild(document.createElement("label"));
    allBox = row.appendChild(document.createElement("input"));
    allBox.type = "checkbox";
    row.append("Select all");
    list.appendChild(document.createElement("div")).className = "cat-sep";
  }
  const boxes = categories.map((c) => {
    const row = list.appendChild(document.createElement("label"));
    const box = row.appendChild(document.createElement("input"));
    box.type = "checkbox";
    box.checked = value.includes(c);
    if (icon) {  // optional image before the label, e.g. a team logo
      const img = row.appendChild(document.createElement("img"));
      img.src = icon(c);
      img.alt = "";
      img.width = img.height = 18;
      img.loading = "lazy";
      img.onerror = () => img.remove();
    }
    row.append(c);
    return box;
  });
  const update = () => {
    form.value = categories.filter((_, i) => boxes[i].checked);
    summary.textContent = form.value.length === categories.length ? "All"
      : form.value.length === 0 ? "None" : `${form.value.length} of ${categories.length}`;
    if (allBox) {  // checked when all are, dash when some are
      allBox.checked = form.value.length === categories.length;
      allBox.indeterminate = form.value.length > 0 && !allBox.checked;
    }
  };
  list.addEventListener("change", (e) => {
    e.stopPropagation();
    if (e.target === allBox) {  // all checked: clear them; otherwise check them all
      const on = form.value.length !== categories.length;
      for (const b of boxes) b.checked = on;
    }
    update();
    form.dispatchEvent(new Event("input", {bubbles: true}));
  });
  // close when clicking anywhere else
  document.addEventListener("click", (e) => {
    if (!details.contains(e.target)) details.open = false;
  });
  update();
  return form;
}

/** Searchable multi-select of players, same look as the category picker. items:
    [{id, name, note?}] (note: muted text after the name, e.g. team). Value: the
    chosen ids, [] = everyone. Typing filters the list (accents ignored); Enter picks
    the first match; chosen players stay at the top of the list. */
export function playerPicker(items, {label = "Players", placeholder = "Search players"} = {}) {
  const form = document.createElement("form");
  form.className = "cat-picker player-picker";
  form.addEventListener("submit", (e) => e.preventDefault());
  const lab = form.appendChild(document.createElement("label"));
  lab.textContent = label;
  const details = form.appendChild(document.createElement("details"));
  const summary = details.appendChild(document.createElement("summary"));
  const list = details.appendChild(document.createElement("div"));
  list.className = "cat-list";
  const top = list.appendChild(document.createElement("div"));
  top.className = "pp-top";
  const search = top.appendChild(document.createElement("input"));
  search.type = "search";
  search.placeholder = placeholder;
  search.autocomplete = "off";
  const clear = top.appendChild(document.createElement("button"));
  clear.type = "button";
  clear.className = "pp-clear";
  clear.textContent = "Clear";
  const rows = list.appendChild(document.createElement("div"));
  const empty = list.appendChild(document.createElement("div"));
  empty.className = "pp-empty";
  empty.textContent = "No matches";
  const chosen = new Set();
  const entries = [...items].sort((a, b) => a.name.localeCompare(b.name)).map((d) => {
    const row = document.createElement("label");
    const box = row.appendChild(document.createElement("input"));
    box.type = "checkbox";
    row.append(d.name);
    if (d.note) {
      const note = row.appendChild(document.createElement("span"));
      note.className = "pp-note";
      note.textContent = d.note;
    }
    box.addEventListener("change", () => {
      box.checked ? chosen.add(d.id) : chosen.delete(d.id);
      update();
    });
    return {d, row, box, key: fold(d.name)};
  });
  const filter = () => { // chosen first, then matches
    const q = fold(search.value.trim());
    const shown = entries.filter((e) => !q || e.key.includes(q));
    shown.sort((a, b) => chosen.has(b.d.id) - chosen.has(a.d.id));
    rows.replaceChildren(...shown.map((e) => e.row));
    empty.hidden = shown.length > 0;
    return shown;
  };
  const update = () => {
    form.value = [...chosen];
    const names = entries.filter((e) => chosen.has(e.d.id)).map((e) => e.d.name);
    summary.textContent = names.length === 0 ? "All" : names.length === 1 ? names[0] : `${names.length} players`;
    clear.hidden = names.length === 0;
    form.dispatchEvent(new Event("input", {bubbles: true}));
  };
  search.addEventListener("input", (e) => (e.stopPropagation(), filter()));
  search.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      const first = filter().find((x) => !chosen.has(x.d.id));
      if (first) (first.box.checked = true), chosen.add(first.d.id), (search.value = ""), filter(), update();
    } else if (e.key === "Escape") {
      details.open = false;
      summary.focus();
    }
  });
  list.addEventListener("change", (e) => e.stopPropagation());
  clear.addEventListener("click", () => {
    chosen.clear();
    for (const e of entries) e.box.checked = false;
    filter();
    update();
  });
  details.addEventListener("toggle", () => {
    if (details.open) {
      filter();
      if (matchMedia("(hover: hover)").matches) search.focus(); // no keyboard pop-up on phones
    } else search.value = "";
  });
  document.addEventListener("click", (e) => {
    if (!details.contains(e.target)) details.open = false;
  });
  filter();
  form.value = [];
  summary.textContent = "All";
  clear.hidden = true;
  return form;
}

/** Team logo (50x50 PNG from the league's HockeyTech asset server, by team_id). */
export const logoUrl = (teamId) => `https://assets.leaguestat.com/pwhl/logos/50x50/${teamId}.png`;
/** Full-size logo (about 300px), for places that show it large. */
export const logoUrlLarge = (teamId) => `https://assets.leaguestat.com/pwhl/logos/${teamId}.png`;

// PWHL crossed-sticks mark (from the league's logo lockup on thepwhl.com, wordmark removed)
const PWHL_MARK = "M232.66,346.27h-33.32c-2.35,0-4.25,1.9-4.25,4.25v11.57c0,2.35,1.9,4.25,4.25,4.25h33.32c2.35,0,4.25-1.9,4.25-4.25v-11.57c0-2.35-1.9-4.25-4.25-4.25ZM137.24,319.21c3.09,0,5.94-1.7,7.4-4.43,6.5-12.08,23.69-44.05,23.69-44.05l-76.47-142.16c-3.39-6.31-9.98-10.24-17.14-10.24H13.92l108.06,200.88h15.27ZM340.13,128.57l-76.47,142.16,23.7,44.06c1.46,2.72,4.31,4.42,7.4,4.42h15.26l108.06-200.88h-60.81c-7.16,0-13.75,3.93-17.14,10.24ZM265.99,126.78l-41.7,77.52,12.95,24.08,59.19-110.04h-16.31c-5.91,0-11.34,3.25-14.14,8.45ZM194.75,259.22l-36.52,67.9c-2.44,4.54-7.18,7.37-12.34,7.37h-70.64l17.13,31.85h53.34c10.66,0,20.45-5.85,25.5-15.24l36.48-67.81-12.95-24.07ZM273.77,327.12l-107.77-200.34c-2.8-5.2-8.23-8.45-14.14-8.45h-16.31l125.21,232.78c5.05,9.38,14.84,15.24,25.5,15.24h53.34l17.13-31.85h-70.63c-5.16,0-9.9-2.83-12.34-7.37Z";

/** Table cell for a player's total over several teams: PWHL mark + text (e.g. "Totals"). */
export function leagueCell(text) {
  const span = document.createElement("span");
  span.className = "team-cell";
  const svg = span.appendChild(document.createElementNS("http://www.w3.org/2000/svg", "svg"));
  svg.setAttribute("viewBox", "13 108 406 268");
  svg.setAttribute("class", "pwhl-mark");
  svg.setAttribute("aria-hidden", "true");
  svg.appendChild(document.createElementNS("http://www.w3.org/2000/svg", "path")).setAttribute("d", PWHL_MARK);
  span.append(text);
  return span;
}

/** Table cell: logos for the given team ids (distinct, in order) followed by text;
    with `short`, the text becomes the abbreviation on phones. */
export function teamCell(teamIds, text, short) {
  const span = document.createElement("span");
  span.className = "team-cell";
  for (const id of new Set(teamIds)) {
    const img = span.appendChild(document.createElement("img"));
    img.src = logoUrl(id);
    img.alt = "";
    img.width = img.height = 18;
    img.loading = "lazy";
    img.onerror = () => img.remove();
  }
  if (short == null) span.append(text);
  else { // full name, swapped for the abbreviation on phones (style.css)
    const full = span.appendChild(document.createElement("span")), abbr = span.appendChild(document.createElement("span"));
    full.className = "team-full"; full.textContent = text;
    abbr.className = "team-abbr"; abbr.textContent = short;
  }
  return span;
}

/** "Data updated <date, time>" line (newest data fetch, in the viewer's time zone). */
export function dataNote(meta) {
  const d = new Date(meta.updated ?? meta.built);
  return html`<p class="page-note">Updated ${d.toLocaleString("en-US", {
    month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short"
  })}</p>`;
}
