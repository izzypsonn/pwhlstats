// Sortable stat table: sticky header, frozen rank + name columns, column groups, CSV download.
//
// columns: [{id, label, title?, value: (row) => number|string, format?: (v) => string,
//            type?: "text" | "num" (default "num"), group?: string, csv?: (row) => any,
//            render?: (row, value) => Node | string,   (render: custom cell; sorting still uses value)
//            sortable?: false, compare?: (a, b, desc) => number}]
// The first column (plus leading columns listed in `freeze`) is frozen; a rank column is added in front.

const collator = new Intl.Collator("en", {sensitivity: "base"});

function blank(v) {
  return v == null || (typeof v === "number" && !Number.isFinite(v));
}

export function statTable(rows, columns, {sort, reverse = true, filename = "pwhl-stats", freeze = []} = {}) {
  const cols = columns.filter((c) => !c.hidden);
  // frozen: the first column plus any leading columns named in `freeze` (ids)
  let nf = 1;
  while (nf < cols.length && freeze.includes(cols[nf].id)) nf++;
  const values = rows.map((r) => cols.map((c) => c.value(r)));
  // default sort column; if it is hidden, the first numeric column
  let si = cols.findIndex((c) => c.id === sort);
  if (si < 0) si = Math.max(0, cols.findIndex((c) => c.type !== "text"));
  let desc = reverse;

  // Two tables side by side: the frozen pane (rank + name column) sits outside the
  // scroll box, so sideways swipes never move it (sticky columns jittered on phones).
  // Up-down, its rows follow the scroll box's scrollTop (style.css: a scroll-driven
  // animation, with a scroll listener where that is unsupported); row heights match.
  const wrap = document.createElement("div");
  wrap.className = "stat-table";
  const panes = wrap.appendChild(document.createElement("div"));
  panes.className = "panes";
  const frozen = panes.appendChild(document.createElement("div"));
  frozen.className = "frozen";
  const ftable = frozen.appendChild(document.createElement("table"));
  const scroll = panes.appendChild(document.createElement("div"));
  scroll.className = "scroll";
  const table = scroll.appendChild(document.createElement("table"));
  table.className = "main";
  const fhead = ftable.appendChild(document.createElement("thead"));
  const fbody = ftable.appendChild(document.createElement("tbody"));
  const thead = table.appendChild(document.createElement("thead"));
  const tbody = table.appendChild(document.createElement("tbody"));

  // group row (only if some column has a group)
  if (cols.some((c) => c.group)) {
    wrap.style.setProperty("--head-top", "22px");
    const ftr = fhead.appendChild(document.createElement("tr"));
    ftr.className = "groups";
    ftr.appendChild(document.createElement("th")).className = "rank";
    for (let i = 0; i < nf; i++) ftr.appendChild(document.createElement("th")).className = "name";
    const tr = thead.appendChild(document.createElement("tr"));
    tr.className = "groups";
    let i = nf;
    while (i < cols.length) {
      let j = i;
      while (j + 1 < cols.length && cols[j + 1].group === cols[i].group) j++;
      const th = tr.appendChild(document.createElement("th"));
      th.colSpan = j - i + 1;
      if (cols[i].group) {
        th.textContent = cols[i].group;
        th.classList.add("group");
      }
      i = j + 1;
    }
  }

  const fcols = fhead.appendChild(document.createElement("tr"));
  fcols.className = "cols";
  const head = thead.appendChild(document.createElement("tr"));
  head.className = "cols";
  const thRank = fcols.appendChild(document.createElement("th"));
  thRank.className = "rank num";
  thRank.textContent = "#";
  const ths = cols.map((c, i) => {
    const th = (i < nf ? fcols : head).appendChild(document.createElement("th"));
    th.className = (c.type === "text" ? "" : "num") + (i < nf ? " name" : "");
    if (c.title) th.title = c.title;
    const arrow = document.createElement("span");
    arrow.className = "arrow";
    if (c.type === "text") th.append(c.label, arrow);
    else th.append(arrow, c.label);
    if (c.sortable === false) {
      th.classList.add("nosort");
      return th;
    }
    th.addEventListener("click", () => {
      if (si === i) desc = !desc;
      else (si = i), (desc = c.type !== "text");
      render();
    });
    return th;
  });

  function order() {
    const idx = rows.map((_, i) => i);
    const text = cols[si].type === "text";
    const sign = desc ? -1 : 1;
    idx.sort((a, b) => {
      const x = values[a][si], y = values[b][si];
      const bx = blank(x), by = blank(y);
      if (bx || by) return bx === by ? 0 : bx ? 1 : -1; // blanks always last
      if (cols[si].compare) return cols[si].compare(rows[a], rows[b], desc);
      return sign * (text ? collator.compare(x, y) : x - y);
    });
    return idx;
  }

  function render() {
    ths.forEach((th, i) => {
      th.classList.toggle("sorted", i === si);
      th.querySelector(".arrow").textContent = i === si ? (desc ? "▼" : "▲") : "";
    });
    fbody.replaceChildren();
    tbody.replaceChildren();
    if (!rows.length) {
      const td = tbody.appendChild(document.createElement("tr")).appendChild(document.createElement("td"));
      td.colSpan = Math.max(1, cols.length - nf);
      td.className = "empty";
      td.textContent = "No rows match these filters.";
      return;
    }
    const ffrag = document.createDocumentFragment(), frag = document.createDocumentFragment();
    order().forEach((ri, k) => {
      const ftr = ffrag.appendChild(document.createElement("tr"));
      const tr = frag.appendChild(document.createElement("tr"));
      const rank = ftr.appendChild(document.createElement("td"));
      rank.className = "rank num";
      rank.textContent = k + 1;
      cols.forEach((c, i) => {
        const td = (i < nf ? ftr : tr).appendChild(document.createElement("td"));
        const v = values[ri][i];
        td.className = (c.type === "text" ? "" : "num") + (i < nf ? " name" : "") + (i === si ? " sorted" : "");
        if (c.render) td.append(c.render(rows[ri], v));
        else td.textContent = blank(v) ? "" : c.format ? c.format(v) : v;
      });
    });
    fbody.append(ffrag);
    tbody.append(frag);
    syncHeights();
    syncRange();
  }

  // same height for each row (and header row) in both tables. Reset all, measure all,
  // then write all: a read after each write forces a full layout per row, which froze
  // the page for seconds on tables with ~1,000 rows (NCAA skaters).
  function syncHeights() {
    const pairs = [[fhead.rows, thead.rows], [fbody.rows, tbody.rows]];
    for (const [a, b] of pairs) for (let i = 0; i < a.length; i++) a[i].style.height = b[i].style.height = "";
    const heights = pairs.map(([a, b]) => Array.from({length: Math.min(a.length, b.length)},
      (_, i) => Math.max(a[i].getBoundingClientRect().height, b[i].getBoundingClientRect().height)));
    pairs.forEach(([a, b], k) => heights[k].forEach((h, i) => {
      if (h) a[i].style.height = b[i].style.height = `${h}px`;
    }));
  }
  // how far the rows can scroll up-down (the frozen rows' animation range)
  const syncRange = () => {
    const maxY = Math.max(0, scroll.scrollHeight - scroll.clientHeight);
    wrap.style.setProperty("--max-y", `${maxY}px`);
    // frozen pane: as tall as the scroll box's visible rows (not its horizontal scrollbar)
    frozen.style.maxHeight = maxY > 0 ? `${scroll.clientHeight}px` : "";
  };
  if (typeof ResizeObserver !== "undefined") {
    let w = 0;
    new ResizeObserver(() => { // on first layout and when fonts / width / height change
      if (scroll.clientWidth !== w || !w) (w = scroll.clientWidth), syncHeights();
      syncRange();
    }).observe(scroll);
  }
  document.fonts?.ready.then(() => (syncHeights(), syncRange()));
  if (!CSS.supports?.("animation-timeline: scroll()")) {
    scroll.addEventListener("scroll", () => (fbody.style.transform = `translateY(${-scroll.scrollTop}px)`), {passive: true});
  }
  // the wheel over the frozen pane scrolls the table up-down
  frozen.addEventListener("wheel", (e) => {
    if (scroll.scrollHeight <= scroll.clientHeight || !e.deltaY) return;
    scroll.scrollTop += e.deltaY;
    e.preventDefault();
  }, {passive: false});

  // row hover spans both tables
  const hover = (on) => (e) => {
    const tr = e.target.closest("tbody tr");
    if (!tr) return;
    const i = tr.sectionRowIndex;
    fbody.rows[i]?.classList.toggle("hover", on);
    tbody.rows[i]?.classList.toggle("hover", on);
  };
  panes.addEventListener("mouseover", hover(true));
  panes.addEventListener("mouseout", hover(false));

  const foot = wrap.appendChild(document.createElement("div"));
  foot.className = "foot";
  const count = foot.appendChild(document.createElement("span"));
  count.textContent = `${rows.length.toLocaleString("en-US")} rows`;
  const button = foot.appendChild(document.createElement("button"));
  button.textContent = "Download CSV";
  button.addEventListener("click", () => {
    const esc = (v) => (/[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : v);
    const lines = [cols.map((c) => esc(c.label)).join(",")];
    for (const ri of order()) {
      lines.push(cols.map((c, i) => {
        const v = c.csv ? c.csv(rows[ri]) : values[ri][i];
        return blank(v) ? "" : esc(typeof v === "number" ? +v.toFixed(4) : v);
      }).join(","));
    }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([lines.join("\n")], {type: "text/csv"}));
    a.download = `${filename.replace(/[–—]/g, "-")}.csv`; // plain hyphens in file names
    a.click();
    URL.revokeObjectURL(a.href);
  });

  render();
  return wrap;
}
