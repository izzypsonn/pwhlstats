---
title: NCAA Goalies
toc: false
---

# NCAA Goalies

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {statTable} from "./components/statTable.js";
import {seasonLabel, sumBy, zeros, ratio, joined, fmt, dataNote, dropdown, onOffSwitch, playerPicker, categoryPicker} from "./components/stats.js";
import {NCAA_GOALIE_SITUATIONS, GAME_CATEGORIES, CONFERENCES, ncaaSeasonPicker, ncaaScope, confMap, ncaaTeamCell, xgCell, classMap, classColumn, CLASS_YEARS} from "./components/ncaa.js";

const games = FileAttachment("data/ncaa/games.csv").csv({typed: true});
const teams = FileAttachment("data/ncaa/teams.csv").csv({typed: true});
const teamConf = FileAttachment("data/ncaa/team_conf.csv").csv({typed: true});
const players = FileAttachment("data/ncaa/players.csv").csv({typed: true});
const playerYears = FileAttachment("data/ncaa/player_years.csv").csv({typed: true});
const goalieGames = FileAttachment("data/ncaa/goalie_games.csv").csv({typed: true});
const stats = FileAttachment("data/ncaa/goalie_stats.csv").csv({typed: true});
const meta = FileAttachment("data/ncaa/meta.json").json();
```

```js
// filters start collapsed on phones (always shown on wider screens)
const filters = document.querySelector("details.filters");
const phone = matchMedia("(max-width: 640px)");
if (filters && phone.matches) filters.open = false;
phone.onchange = () => { if (filters && !phone.matches) filters.open = true; };
```

```js
const seasonIn = ncaaSeasonPicker(games);
const pick = Generators.input(seasonIn);
const catIn = categoryPicker(GAME_CATEGORIES, {label: "Game type"});
const gameCats = Generators.input(catIn);
const confIn = categoryPicker(CONFERENCES, {label: "Conferences", selectAll: true});
const confs = Generators.input(confIn);
const classIn = categoryPicker(CLASS_YEARS, {label: "Class", selectAll: true});
const classes = Generators.input(classIn);
const sitIn = dropdown(NCAA_GOALIE_SITUATIONS.keys(), {label: "Situation"});
const sit = Generators.input(sitIn);
const minGpIn = Inputs.number([0, Infinity], {label: "Min. GP", value: 3, step: 1, width: 70});
const minGp = Generators.input(minGpIn);
const combineIn = onOffSwitch({label: "Combine seasons", value: true});
const combine = Generators.input(combineIn);
const goalieIds = new Set(goalieGames.map((d) => d.person_id));
const playerIn = playerPicker(players.filter((d) => goalieIds.has(d.person_id)).map((d) => ({id: d.person_id, name: d.name})), {label: "Goalies", placeholder: "Search goalies"});
const picked = Generators.input(playerIn);
```

<details class="filters" open>
<summary>Filters</summary>
<div class="controls">
  <div class="control-stack">${seasonIn} ${combineIn}</div>
  <div class="control-stack">${catIn} ${sitIn}</div>
  <div class="control-stack">${confIn} ${playerIn}</div>
  <div class="control-stack">${classIn} ${minGpIn}</div>
</div>
</details>

```js
const FIELDS = ["sa", "ga"];
const XFIELDS = ["sa", "ga", "sxga"];  // SxG: only games with usable locations
const scope = ncaaScope(games, pick, gameCats);
const G = scope.games;
const sits = NCAA_GOALIE_SITUATIONS.get(sit);
const teamOf = new Map(goalieGames.map((d) => [`${d.person_id}|${d.game_key}`, d.team]));
const teamName = new Map(teams.map((d) => [d.team, d.name]));
const name = new Map(players.map((d) => [d.person_id, d.name]));
const seo = new Map(teams.map((d) => [d.team, d.ncaa_seo]));
const conf = confMap(teamConf);
const classOf = classMap(playerYears);
const split = scope.multi && !combine;
const inConf = (team, gk) => confs.includes(conf.get(`${team}|${G.get(gk).year}`));
const key = (d) => `${d.person_id}|${split ? G.get(d.game_key).year : ""}`;

const gRows = goalieGames.filter((d) => G.has(d.game_key) && d.minutes > 0 && inConf(d.team, d.game_key));
const sRows = stats.filter((d) => G.has(d.game_key) && (!sits || sits.includes(d.sit))
                                  && inConf(teamOf.get(`${d.person_id}|${d.game_key}`), d.game_key));
const tot = sumBy(sRows, key, FIELDS);
const xt = sumBy(sRows.filter((d) => G.get(d.game_key).xg_ok), key, XFIELDS);

const rows = [];
for (const [k, grp] of d3.group(gRows, key)) {
  const t = tot.get(k) ?? zeros(FIELDS), x = xt.get(k) ?? zeros(XFIELDS);
  const p = grp[0].person_id;
  if (picked.length && !picked.includes(p)) continue;
  // class in the latest season of the row's games; with every class picked, goalies with none stay in
  const yr = classOf.get(`${p}|${d3.max(grp, (d) => G.get(d.game_key).year)}`) ?? "";
  if (classes.length < CLASS_YEARS.length && !classes.includes(yr)) continue;
  if (!picked.length && grp.length < minGp) continue;
  const min = d3.sum(grp, (d) => d.minutes), minx = d3.sum(grp.filter((d) => G.get(d.game_key).xg_ok), (d) => d.minutes);
  const dec = (c) => grp.filter((d) => d.decision === c).length;
  const gsax = x.sxga - x.ga;
  rows.push({
    goalie: name.get(p) ?? `#${p}`,
    season: split ? seasonLabel(G.get(grp[0].game_key).year) : scope.label,
    team: joined(grp.map((d) => teamName.get(d.team) ?? d.team)), logos: grp.map((d) => seo.get(d.team)),
    yr,
    gp: grp.length, gpx: grp.filter((d) => G.get(d.game_key).xg_ok).length, gs: d3.sum(grp, (d) => d.gs), min,
    w: dec("W"), l: dec("L"), t: dec("T"),
    sa: t.sa, ga: t.ga, sv: 1 - ratio(t.ga, t.sa), gaa: sits ? null : ratio(60 * t.ga, min),
    sxga: x.sxga, gsax, dsv: ratio(gsax, x.sa), gsax60: sits ? null : ratio(60 * gsax, minx)
  });
}
```

```js
// xG columns: * and a hover note on rows with games that have no xG
const xgRender = (f) => (r, v) => xgCell(v == null || !Number.isFinite(v) ? "" : f(v), r.gpx, r.gp);
const columns = [
  {id: "goalie", label: "Goalie", type: "text", value: (d) => d.goalie, sortable: false},
  {id: "season", label: "Season", type: "text", value: (d) => d.season, hidden: !split},
  {id: "team", label: "Team", type: "text", value: (d) => d.team, render: (d) => ncaaTeamCell(d.logos, d.team)},
  classColumn(),
  {id: "gp", label: "GP", title: "Games played", value: (d) => d.gp, format: fmt.int},
  {id: "gs", label: "GS", title: "Games started", value: (d) => d.gs, format: fmt.int},
  {id: "min", label: "MIN", title: "Minutes in net", value: (d) => d.min, format: fmt.int},
  ...[["w", "W", "Wins"], ["l", "L", "Losses"], ["t", "T", "Ties"]]
    .map(([id, label, title]) => ({id, label, title, value: (d) => d[id], format: fmt.int, group: "Record", hidden: Boolean(sits)})),
  {id: "sa", label: "SA", title: "Shots on goal against", value: (d) => d.sa, format: fmt.int, group: "Results"},
  {id: "ga", label: "GA", title: "Goals against", value: (d) => d.ga, format: fmt.int, group: "Results"},
  {id: "sv", label: "Sv%", title: "Save percentage", value: (d) => d.sv, format: fmt.sv, group: "Results"},
  {id: "gaa", label: "GAA", title: "Goals against per 60 minutes", value: (d) => d.gaa, format: fmt.f2, group: "Results", hidden: Boolean(sits)},
  {id: "sxga", label: "SxGA", title: "Shot xG of the shots on goal faced", value: (d) => d.sxga, format: fmt.f1, group: "Expected", render: xgRender(fmt.f1)},
  {id: "gsax", label: "GSAx", title: "Goals saved above expected: Shot xG against − GA", value: (d) => d.gsax, format: fmt.signed1, group: "Expected", render: xgRender(fmt.signed1)},
  {id: "dsv", label: "dSv%", title: "Save % above expected: GSAx / SA", value: (d) => d.dsv, format: fmt.pp, group: "Expected", render: xgRender(fmt.pp)},
  {id: "gsax60", label: "GSAx/60", title: "GSAx per 60 minutes", value: (d) => d.gsax60, format: fmt.signed2, group: "Expected", hidden: Boolean(sits), render: xgRender(fmt.signed2)}
];
display(statTable(rows, columns, {sort: "gsax", freeze: ["season", "team", "yr"], filename: `ncaa-goalies-${scope.label}-${sit}`.replace(/\s+/g, "-").toLowerCase()}));
```

${dataNote(meta)}
