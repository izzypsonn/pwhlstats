---
title: WOWY
toc: false
---

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {seasonLabel, dropdown} from "./components/stats.js";
import {withWithoutCard, withWithoutImageButtons} from "./components/withWithout.js";

const teams = FileAttachment("data/stats/teams.csv").csv({typed: true});
const data = FileAttachment("data/with-without.json").json();
```

```js
// Team, season and players come from the URL: ?team=MTL&season=2026&p1=31&p2=45
const params = new URLSearchParams(location.search);
const teamById = new Map(teams.map((d) => [d.team_id, d]));
// with no team or player in the URL, open on a random skater from the latest season with
// RANDOM_MIN_TOI minutes or more at 5v5 (p.s[0]: seconds)
const RANDOM_MIN_TOI = 200;
if (!params.has("team") && !params.has("p1")) {
  const latest = d3.max(data.groups, (g) => g.season_year);
  const pool = data.groups.filter((g) => g.season_year === latest && teamById.has(g.team_id))
    .flatMap((g) => g.players.filter((p) => p.s[0] >= RANDOM_MIN_TOI * 60).map((p) => ({g, p})));
  const start = pool[Math.floor(Math.random() * pool.length)];
  if (start) {
    params.set("team", teamById.get(start.g.team_id).abbr);
    params.set("p1", start.p.id);
  }
}
const withData = d3.sort([...new Set(data.groups.map((g) => g.team_id))].map((id) => teamById.get(id)).filter(Boolean),
                         (d) => d.name);
const teamIn = dropdown(withData, {
  label: "Team", format: (d) => d.name,
  value: withData.find((d) => d.abbr === params.get("team")) ?? withData[0]
});
const team = Generators.input(teamIn);
```

```js
// last column of each box: shares or +/- per 60 (?view=diff)
const DISPLAY = ["Percentages", "+/− per 60"];
const displayIn = dropdown(DISPLAY, {label: "Display", value: params.get("view") === "diff" ? DISPLAY[1] : DISPLAY[0]});
const display_ = Generators.input(displayIn);
```

```js
const teamGroups = d3.sort(data.groups.filter((g) => g.team_id === team.team_id), (g) => -g.season_year);
const seasonIn = dropdown(teamGroups.map((g) => g.season_year), {
  label: "Season", format: seasonLabel,
  value: teamGroups.find((g) => g.season_year === +params.get("season"))?.season_year ?? teamGroups[0].season_year
});
const season = Generators.input(seasonIn);
```

```js
const group = teamGroups.find((g) => g.season_year === season);
// skaters with 5v5 time for the team that season, by name; none = no player chosen
const NONE = {id: null, name: "None"};
const roster = [NONE, ...d3.sort(group.players, (p) => p.name)];
const pick = (k, fallback) => roster.find((p) => p.id != null && p.id === +params.get(k)) ?? fallback;
const label = (p) => (p.id == null ? p.name : `${p.name} (${p.pos})`);
const p1In = dropdown(roster, {label: "Player 1", format: label, value: pick("p1", group.players[0])});
const p2In = dropdown(roster, {label: "Player 2", format: label, value: pick("p2", NONE)});
const p1 = Generators.input(p1In);
const p2 = Generators.input(p2In);
```

<h1 class="ww-title">WOWY</h1>

<div class="controls card-controls">${teamIn} ${seasonIn} ${displayIn}</div>
<div class="controls ww-players">${p1In} ${p2In}</div>

```js
// the same player can't be picked twice
p1In.disable((p) => p.id != null && p.id === p2.id);
p2In.disable((p) => p.id != null && p.id === p1.id);
const chosen = [p1, p2].filter((p) => p.id != null && !(p === p2 && p.id === p1.id));
params.set("team", team.abbr);
if (season !== teamGroups[0].season_year) params.set("season", season); else params.delete("season");
for (const [k, p] of [["p1", p1], ["p2", p2]]) if (p.id != null) params.set(k, p.id); else params.delete(k);
const mode = display_ === DISPLAY[1] ? "diff" : "pct";
if (mode === "diff") params.set("view", "diff"); else params.delete("view");
history.replaceState(null, "", `?${params}`);
display(withWithoutCard({team, group, chosen, mode}));
const file = ["wowy", team.abbr, seasonLabel(season), ...chosen.map((p) => p.name)].join(" ")
  .normalize("NFD").replace(/\p{Diacritic}/gu, "").replace(/[^A-Za-z0-9]+/g, "-").toLowerCase();
display(html`<div class="card-actions">${withWithoutImageButtons(
  () => withWithoutCard({team, group, chosen, mode, image: true}),
  {teamId: team.team_id, filename: `${file}.png`})}</div>`);
```
