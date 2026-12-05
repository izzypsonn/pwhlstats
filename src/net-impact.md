---
title: Net Impact
toc: false
---

# Net Impact

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {statTable} from "./components/statTable.js";
import {seasonLabel, teamCell, fmt, dataNote, dropdown, playerPicker, categoryPicker, logoUrl} from "./components/stats.js";

const war = FileAttachment("data/net-impact.csv").csv({typed: true});
const teams = FileAttachment("data/stats/teams.csv").csv({typed: true});
const meta = FileAttachment("data/stats/meta.json").json();
```

```js
// filters start collapsed on phones (always shown on wider screens)
const filters = document.querySelector("details.filters");
const phone = matchMedia("(max-width: 640px)");
if (filters && phone.matches) filters.open = false;
phone.onchange = () => { if (filters && !phone.matches) filters.open = true; }; // no way to reopen once the summary hides
```

```js
const years = [...new Set(war.map((d) => d.season_year))].sort((a, b) => b - a);
const ALL = "All seasons";
const seasonIn = dropdown([...years.map(seasonLabel), ALL], {label: "Season"});
const seasonPick = Generators.input(seasonIn);
const posIn = dropdown(["All", "F", "D"], {label: "Position", value: "All"});
const pos = Generators.input(posIn);
const teamIdByName = new Map(teams.map((d) => [d.name, d.team_id]));
const teamIn = categoryPicker(d3.sort(teams, (d) => d.name).map((d) => d.name), {label: "Teams", icon: (name) => logoUrl(teamIdByName.get(name)), selectAll: true});
const teamPick = Generators.input(teamIn);
const minToiIn = Inputs.number([0, Infinity], {label: "Min. TOI", value: 200, step: 10, width: 70});
const minToi = Generators.input(minToiIn);
const people = d3.rollups(war, (v) => v[0].player, (d) => d.player_id).map(([id, name]) => ({id, name}));
const playerIn = playerPicker(d3.sort(people, (d) => d.name));
const picked = Generators.input(playerIn);
```

<details class="filters" open>
<summary>Filters</summary>
<div class="controls">
  <div class="control-stack">${seasonIn} ${posIn}</div>
  <div class="control-stack">${teamIn} ${minToiIn}</div>
  <div class="control-stack">${playerIn}</div>
</div>
</details>

```js
const allSeasons = seasonPick === ALL;
const pickedTeams = new Set(teams.filter((d) => teamPick.includes(d.name)).map((d) => d.team_id));
const rows = war.filter((d) =>
  (allSeasons || seasonLabel(d.season_year) === seasonPick)
  && pickedTeams.has(d.team_id)
  && (pos === "All" || d.pos === pos)
  && (picked.length ? picked.includes(d.player_id) : d.toi_s / 60 >= minToi) // chosen players always show
).map((d) => ({...d, season: seasonLabel(d.season_year)}));

const ni = (id, label, title) => ({id, label, title, value: (d) => d[id], format: fmt.signed1, group: "Components"});
const columns = [
  {id: "player", label: "Player", type: "text", value: (d) => d.player, sortable: false},
  {id: "season", label: "Season", type: "text", value: (d) => d.season, hidden: !allSeasons},
  {id: "team", label: "Team", type: "text", sortable: false, value: (d) => d.team, render: (d) => teamCell([d.team_id], d.team)},
  {id: "pos", label: "Pos", type: "text", value: (d) => d.pos, sortable: false, hidden: pos !== "All"},
  {id: "toi", label: "TOI", title: "Time on ice, all situations (games with shift data)", value: (d) => d.toi_s, format: fmt.minutes},
  {id: "net_impact", label: "Net Impact", title: "Talent rating: 0 = average regular, 5 = one SD better", value: (d) => d.net_impact, format: fmt.signed1},
  ni("ni_off", "5v5 Off", "5v5 offense (RAPM)"),
  ni("ni_def", "5v5 Def", "5v5 defense (RAPM)"),
  ni("ni_pp", "PP", "Power-play offense (RAPM)"),
  ni("ni_pk", "PK", "Penalty-kill defense (RAPM)"),
  ni("ni_fin", "Fin", "Finishing (shooting talent)"),
  ni("ni_pen", "Pen", "Penalties taken (positive = fewer than average)")
];
```

```js
display(html`<p class="sample-warning" hidden=${!(minToi < 200)}>Sample size warning!</p>`);
```

```js
display(statTable(rows, columns, {sort: "net_impact", freeze: ["season", "team"], filename: `pwhl-skaters-net-impact-${seasonPick}`.replace(/\s+/g, "-").toLowerCase()}));
```

${dataNote(meta)}
