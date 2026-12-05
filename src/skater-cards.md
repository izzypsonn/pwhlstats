---
title: Skater cards
toc: false
---

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {seasonLabel, dropdown} from "./components/stats.js";
import {skaterCard} from "./components/skaterCard.js";
import {playerSearch} from "./components/playerSearch.js";
import {cardImageButtons} from "./components/copyCard.js";

const ni = FileAttachment("data/net-impact.csv").csv({typed: true});
const teams = FileAttachment("data/stats/teams.csv").csv({typed: true});
```

```js
// Player (and optionally season) come from the URL: ?player=31&season=2025
const params = new URLSearchParams(location.search);
// a card only shows seasons with at least MIN_TOI minutes (all situations); skaters
// with no such season have no card
const MIN_TOI = 200;
const pool = ni.filter((d) => d.toi_s / 60 >= MIN_TOI);
const byPlayer = d3.group(pool, (d) => d.player_id);
// special-teams components are shown only with at least ST_MIN_TOI minutes in that role
// that season (RAPM's pp_qualified / pk_qualified cutoff, rapm/fit.py MIN_TOI)
const ST_MIN_TOI = 30;
const ST_TOI = {ni_pp: "pp_toi_s", ni_pk: "pk_toi_s"};
const shown = (row, c) => !(c in ST_TOI) || row[ST_TOI[c]] / 60 >= ST_MIN_TOI;
// percentiles: within the season's card pool (MIN_TOI skaters, F and D together; Net Impact
// is already relative to the position; PP / PK among those over ST_MIN_TOI), ties counted half
const PCT_COLS = ["net_impact", "ni_off", "ni_def", "ni_pp", "ni_pk", "ni_fin", "ni_pen"];
const sorted = new Map([...d3.group(pool, (d) => d.season_year)].map(([y, g]) =>
  [y, Object.fromEntries(PCT_COLS.map((c) => [c, Float64Array.from(g.filter((d) => shown(d, c)), (d) => d[c]).sort()]))]));
const percentile = (row, c) => {
  const v = sorted.get(row.season_year)[c], x = row[c];
  return (100 * (d3.bisectLeft(v, x) + d3.bisectRight(v, x))) / 2 / v.length;
};
// search list: one entry per player, with their current team (else their last season's)
const abbr = new Map(teams.map((d) => [d.team_id, d.abbr]));
const people = d3.sort([...byPlayer].map(([id, rows]) => {
  const last = rows.reduce((a, b) => (b.season_year > a.season_year ? b : a));
  return {id, name: last.player, team: abbr.get(last.current_team_id) ?? last.team};
}), (d) => d.name);
const start = people.find((d) => d.id === +params.get("player"));
```

```js
// the shown player is kept apart from the search box, which empties once a player is chosen.
// With no ?player= in the URL the page opens on a random skater, left out of the URL until
// someone is picked, so a reload gives another random one.
// the random skater is one with a card in the latest season
const latest = d3.max(pool, (d) => d.season_year);
const recent = people.filter((d) => byPlayer.get(d.id).some((r) => r.season_year === latest));
const randomStart = start ? null : recent[Math.floor(Math.random() * recent.length)]?.id ?? null;
const playerId = Mutable(start?.id ?? randomStart);
const picked = {any: !!start}; // a player came from the URL or the search
const choose = (id) => {
  params.delete("season"); // a new player starts on their latest season
  picked.any = true;
  playerId.value = id;
};
```

```js
// suggestions appear only once something is typed; picking one shows the card and empties the box
const searchIn = playerSearch(people.map((d) => ({id: d.id, name: d.name, note: d.team})),
                              {label: "Player", placeholder: "Search skaters", onPick: choose});
```

```js
const rows = playerId != null && byPlayer.has(playerId) ? d3.sort(byPlayer.get(playerId), (d) => -d.season_year) : [];
```

```js
const seasonIn = rows.length
  ? dropdown(rows.map((d) => d.season_year), {
      label: "Season", format: seasonLabel,
      value: rows.find((d) => d.season_year === +params.get("season"))?.season_year ?? rows[0].season_year
    })
  : null;
const season = seasonIn ? Generators.input(seasonIn) : null;
```

```js
const MODES = ["Net Impact", "Percentiles"];
const modeIn = dropdown(MODES, {label: "Display", value: params.get("view") === "pct" ? "Percentiles" : "Net Impact"});
const mode = Generators.input(modeIn);
```

<div class="controls card-controls">${searchIn} ${seasonIn ?? ""} ${modeIn}</div>

```js
const otherSeason = rows.length && season !== rows[0].season_year;
// the random opening player goes into the URL only once picked or moved to another season
if (playerId != null && (picked.any || otherSeason)) params.set("player", playerId); else params.delete("player");
if (otherSeason) params.set("season", season); else params.delete("season");
if (mode === "Percentiles") params.set("view", "pct"); else params.delete("view");
history.replaceState(null, "", `?${params}`);
```

```js
const teamName = new Map(teams.map((d) => [d.team_id, d.name]));
// per-player card overrides: color palette (skaterCard.js PALETTES) and a link above the card
const SPECIAL = new Map([
  [189, { // Britta Curl-Salemme
    palette: "trans",
    link: {href: "https://www.hrc.org/donate", text: "Trans rights are human rights. Donate to the HRC. 🏳️‍⚧️"}
  }]
]);
const special = SPECIAL.get(playerId) ?? {};
if (!rows.length) {
  display(html`<p class="page-note">Search for a skater to see their card.</p>`);
} else {
  if (special.link) {
    display(html`<p class="sample-warning card-warning"><a href=${special.link.href} target="_blank" rel="noopener external">${special.link.text}</a></p>`);
  }
  const makeCard = (w) => skaterCard({rows, season, teamName, width: w, rank: percentile, shown,
                                      percentiles: mode === "Percentiles", palette: special.palette});
  display(makeCard(width));
  const r = rows.find((d) => d.season_year === season);
  const file = `${r.player} ${seasonLabel(season)}`.normalize("NFD").replace(/\p{Diacritic}/gu, "")
    .replace(/[^A-Za-z0-9]+/g, "-").toLowerCase();
  display(html`<div class="card-actions">${cardImageButtons(makeCard, {playerId, teamId: r.team_id},
                                                           {filename: `${file}.png`})}</div>`);
}
```
