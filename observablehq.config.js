// See https://observablehq.com/framework/config for documentation.
import {execFileSync} from "node:child_process";
import {existsSync} from "node:fs";

// Python data loaders run as `<interpreter> <loader file>` from the folder where
// `npm run build` / `npm run dev` was started (the project root). Prefer the
// project's .venv so duckdb/pandas are found; on Windows there is usually no
// real `python3`, and in CI (no .venv) setup-python provides `python3`.
const venv = process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python";
const python = existsSync(venv) ? venv : process.platform === "win32" ? "python" : "python3";

// Teams for the Cards > Teams flyout, alphabetical, with whether each has a card
// yet (stats/cards.py card_seasons: MIN_GP regular-season games; expansion teams
// have none until then and are greyed out). The header is static HTML built here
// (not in a page), so this reads the cleaned data directly (data/clean, written by
// ingest/normalize.py before every build). If that fails the flyout is left out.
const TEAMS_PY = `
import json, sys
sys.path.insert(0, ".")
import duckdb
from stats.cards import card_seasons
with_cards = set(int(t) for t in card_seasons()["team_id"])
rows = duckdb.sql("SELECT team_id, abbreviation, name FROM 'data/clean/teams.parquet'").fetchall()
print(json.dumps([[i, a, n, i in with_cards] for i, a, n in rows]))
`;
function loadTeams() {
  try {
    const out = execFileSync(python, ["-c", TEAMS_PY], {encoding: "utf-8"});
    return JSON.parse(out)
      .map(([id, abbr, name, card]) => ({id, abbr, name, card}))
      .sort((a, b) => a.name.localeCompare(b.name));
  } catch (e) {
    console.warn("observablehq.config.js: team list not loaded, Cards > Teams flyout left out:", e.message);
    return [];
  }
}
const teams = loadTeams();

// Images for the cards' Copy / Save image buttons, one file each: the build copies every
// member of src/data/card-images.zip (stats/card_images.py) out to
// data/card-images/<member>, so a page fetches only the images a card needs
// (src/components/copyCard.js cardImage). If the list can't be read, none are copied
// and copied card images come out without portraits / logos.
const CARD_IMAGES_PY = `
import json, sys
sys.path.insert(0, ".")
from stats.card_images import members
print(json.dumps([name for name, _ in members()]))
`;
function loadCardImages() {
  try {
    return JSON.parse(execFileSync(python, ["-c", CARD_IMAGES_PY], {encoding: "utf-8"}))
      .map((name) => `/data/card-images/${name}`);
  } catch (e) {
    console.warn("observablehq.config.js: card image list not loaded:", e.message);
    return [];
  }
}
const cardImages = loadCardImages();
const logo = (id) => `https://assets.leaguestat.com/pwhl/logos/50x50/${id}.png`; // as logoUrl in src/components/stats.js

// Header dropdowns, left to right. A page entry with `flyout` is a submenu (its
// items are links, not pages, or greyed-out text for teams with no card yet; rel="external" stops Framework's build-time link
// check, which counts ?query links as broken); every `path` also goes in `pages` (Framework uses
// that list for search and the build). A flyout item with a `path` (and no `href`) is a page
// link, also put in `pages` (NCAA > Cards).
const sections = [
  {name: "Cards", pages: [
    {name: "Teams", path: "/team-cards", flyout: teams.map((t) => ({
      name: t.name, href: t.card ? `/team-cards?team=${t.abbr}` : null, icon: logo(t.id)
    }))},
    {name: "Skaters", path: "/skater-cards"}, // no flyout: the page has a player search
    {name: "Goalies", path: "/goalie-cards"},
    {name: "WOWY", path: "/wowy"}
  ]},
  {name: "Stats", pages: [
    {name: "Teams", path: "/teams"},
    {name: "Individual", path: "/individual"},
    {name: "On-Ice", path: "/on-ice"},
    {name: "Goalies", path: "/goalies"},
    {name: "Net Impact", path: "/net-impact"}
  ]},
  {name: "NCAA", pages: [
    {name: "Cards", path: "/ncaa-team-cards", flyout: [
      {name: "Teams", path: "/ncaa-team-cards"},
      {name: "Goalies", path: "/ncaa-goalie-cards"}
    ]},
    {name: "Teams", path: "/ncaa-teams"},
    {name: "Skaters", path: "/ncaa-skaters"},
    {name: "Goalies", path: "/ncaa-goalies"}
  ]},
  {name: "About", pages: [
    {name: "Dictionary", path: "/dictionary"},
    {name: "For Nerds", path: "/for-nerds"},
    {name: "Contact", path: "/contact"}
  ]}
];
const pages = [...new Map(sections.flatMap((s) => s.pages.flatMap((p) => [
  {name: p.name, path: p.path},
  ...(p.flyout ?? []).filter((f) => f.path).map((f) => ({name: `${s.name} ${p.name}: ${f.name}`, path: f.path}))
])).reverse().map((p) => [p.path, p])).values()].reverse();

// Top navigation bar (replaces the sidebar). Each section is a dropdown (opens
// on hover, tap or keyboard focus; CSS only). On phones the sections collapse into a
// panel opened by a menu button (style.css: .nav-open / .nav-burger). All pages sit at the root, so
// "./<page>" links work from every page.
function header({path}) {
  const link = (href, name, cls = "") =>
    `<a href=".${href === "/index" ? "/" : href}" class="${cls}${path === href ? " active" : ""}"` +
    `${path === href ? ' aria-current="page"' : ""}>${name}</a>`;
  // flyout: on wide screens the button opens the submenu on hover / focus; on phones (menu
  // panel) a checkbox + label toggles it instead, open from the start on its own pages
  const item = (p) => {
    if (!p.flyout?.length) return link(p.path, p.name);
    const here = path === p.path || p.flyout.some((f) => f.path === path);
    const id = `fly${p.path.replace(/\W/g, "-")}`;
    return `<div class="flyout">` +
    `<input type="checkbox" id="${id}" class="fly-open"${here ? " checked" : ""} aria-label="${p.name}">` +
    `<label for="${id}" class="fly-toggle${here ? " active" : ""}" aria-hidden="true">${p.name} <span>▸</span></label>` +
    `<button type="button" class="${here ? "active" : ""}" aria-haspopup="true">` +
    `${p.name} <span aria-hidden="true">▸</span></button><div class="submenu">` +
    p.flyout.map((f) => {
      if (f.path) return link(f.path, f.name);  // a page (NCAA > Cards)
      const icon = `<img src="${f.icon}" alt="" width="20" height="20" loading="lazy">`;
      return f.href ? `<a href=".${f.href}" rel="external">${icon}${f.name}</a>`
        : `<span class="disabled" aria-disabled="true" title="No card yet">${icon}${f.name}</span>`; // no card yet
    }).join("") +
    `</div></div>`;
  };
  const dropdown = (s) => {
    const inside = s.pages.some((p) => p.path === path || p.flyout?.some((f) => f.path === path));
    return `<div class="dropdown">` +
      `<button type="button" class="${inside ? "active" : ""}" aria-haspopup="true">${s.name} <span aria-hidden="true">▾</span></button>` +
      `<div class="menu">${s.pages.map(item).join("")}</div>` +
      `</div>`;
  };
  // phones: the sections collapse behind a menu button (a checkbox + label, so no script)
  return `<nav class="topnav">${link("/index", "PWHL stats", "brand")}` +
    `<input type="checkbox" id="nav-open" class="nav-open" aria-label="Menu">` +
    `<label for="nav-open" class="nav-burger" aria-hidden="true"><span></span></label>` +
    `<div class="topnav-links">${sections.map(dropdown).join("")}</div></nav>`;
}

export default {
  title: "PWHL stats",

  pages,
  dynamicPaths: cardImages,
  sidebar: false,
  pager: false,  // no "Previous page / Next page" links at the bottom
  header,

  style: "style.css",
  globalStylesheets: [], // no Google-hosted Source Serif (Framework default); fonts are self-hosted

  // Fonts (Poppins, Barlow Condensed) are self-hosted: src/fonts, loaded by src/components/fonts.js.
  head: '<link rel="icon" href="observable.png" type="image/png" sizes="32x32">',
  root: "src",

  // GitHub Pages project site: served under /pwhlstats/. Framework writes relative
  // links everywhere, so `base` is only used by the 404 page.
  base: "/pwhlstats/",

  interpreters: {".py": [python]},

  // Shown on every page. The trademark notice covers the league/team names and the
  // team logos (hotlinked from the league's HockeyTech asset server, see logoUrl in
  // src/components/stats.js; NCAA school logos from NCAA.com, see ncaaLogoUrl in
  // src/components/ncaa.js).
  footer:
    "<p>Data: PWHL / HockeyTech feeds; NCAA: Genius Sports live stats via USCHO. Built with Observable Framework.</p>" +
    "<p>This is an independent fan site. It is not affiliated with, endorsed by, or sponsored by " +
    "the Professional Women's Hockey League (PWHL) or any of its teams, or by the NCAA or any of " +
    "its member schools. PWHL, NCAA, team and school names, logos, and marks are trademarks of " +
    "their respective owners and are used here for identification purposes only.</p>",
};
