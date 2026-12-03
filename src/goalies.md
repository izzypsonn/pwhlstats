---
title: Goalies
toc: false
---

# Goalies

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {statTable} from "./components/statTable.js";
import {
  GOALIE_SITUATIONS, seasonInputs, gameScope, seasonLabel, sumBy, zeros, ratio, per60,
  joined, teamCell, fmt, countFmt, dataNote, dropdown, onOffSwitch, playerPicker, leagueCell, categoryPicker, logoUrl
} from "./components/stats.js";

const seasons = FileAttachment("data/stats/seasons.csv").csv({typed: true});
const teams = FileAttachment("data/stats/teams.csv").csv({typed: true});
const players = FileAttachment("data/stats/players.csv").csv({typed: true});
const games = FileAttachment("data/stats/games.csv").csv({typed: true});
const goalieGames = FileAttachment("data/stats/goalie_games.csv").csv({typed: true});
const stats = FileAttachment("data/stats/goalie_stats.csv").csv({typed: true});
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
const seasonIn = seasonInputs(seasons, games);
const pick = Generators.input(seasonIn.pick);
const stype = Generators.input(seasonIn.type);
const sitIn = dropdown(GOALIE_SITUATIONS.keys(), {label: "Situation"});
const sit = Generators.input(sitIn);
const modeIn = dropdown(["Totals", "/60"], {label: "Rate", value: "Totals"});
const mode = Generators.input(modeIn);
const teamIdByName = new Map(teams.map((d) => [d.name, d.team_id]));
const teamIn = categoryPicker(d3.sort(teams, (d) => d.name).map((d) => d.name), {label: "Teams", icon: (name) => logoUrl(teamIdByName.get(name))});
const teamPick = Generators.input(teamIn);
const minGpIn = Inputs.number([0, Infinity], {label: "Min. GP", value: 10, step: 1, width: 70});
const minGp = Generators.input(minGpIn);
const BIG_SITS = ["All situations", "5v5", "Even strength"];
const combineIn = onOffSwitch({label: "Combine seasons", value: true});
const combine = Generators.input(combineIn);
const combineTeamsIn = onOffSwitch({label: "Combine teams", value: true});
const combineTeams = Generators.input(combineTeamsIn);
// every goalie (players who have a goalie game)
const goalieIds = new Set(goalieGames.map((d) => d.player_id));
const playerIn = playerPicker(players.filter((d) => goalieIds.has(d.player_id)).map((d) => ({id: d.player_id, name: d.name})));
const picked = Generators.input(playerIn);
```

<details class="filters" open>
<summary>Filters</summary>
<div class="controls">
  <div class="control-stack">${seasonIn.pick} ${combineIn}</div>
  <div class="control-stack">${teamIn} ${combineTeamsIn}</div>
  <div class="control-stack">${seasonIn.type} ${sitIn}</div>
  <div class="control-stack">${playerIn} ${modeIn}</div>
  <div class="control-stack">${minGpIn}</div>
</div>
</details>

```js
const FIELDS = ["toi", "sa", "ga", "xga"];
const GFIELDS = ["gp", "gs", "w", "l", "otl", "so"];
const scope = gameScope(seasons, games, pick, stype);  // games in the chosen seasons / dates
const G = scope.games;
// each goalie's team in each game (stat rows carry goalie and game only)
const teamOf = new Map(goalieGames.map((d) => [`${d.player_id}|${d.game_id}`, d.team_id]));
const sits = GOALIE_SITUATIONS.get(sit);
const teamAbbr = new Map(teams.map((d) => [d.team_id, d.abbr]));
const name = new Map(players.map((d) => [d.player_id, d.name]));
const split = scope.multi && !combine;
const byTeam = !combineTeams;
const tm = (d) => d.team_id ?? teamOf.get(`${d.player_id}|${d.game_id}`);
const key = (d) => `${d.player_id}|${split ? G.get(d.game_id).year : ""}|${byTeam ? tm(d) : ""}`;
const pickedTeams = new Set(teams.filter((d) => teamPick.includes(d.name)).map((d) => d.team_id));
const onTeam = (teamId) => pickedTeams.has(teamId);

const gRows = goalieGames.filter((d) => G.has(d.game_id) && onTeam(d.team_id));
const tot = sumBy(stats.filter((d) => G.has(d.game_id) && (!sits || sits.includes(d.sit))
                                     && onTeam(teamOf.get(`${d.player_id}|${d.game_id}`))), key, FIELDS);
const rates = mode !== "Totals";

const rows = [];
for (const [k, grp] of d3.group(gRows, key)) {
  const t = tot.get(k) ?? zeros(FIELDS), g = sumBy(grp, () => 0, GFIELDS).get(0);
  const p = grp[0].player_id;
  if (picked.length && !picked.includes(p)) continue;
  if (!picked.length && g.gp < minGp) continue; // chosen players always show
  const c = (v) => (!rates ? v : per60(v, t.toi));
  const sv = 1 - ratio(t.ga, t.sa), xsv = 1 - ratio(t.xga, t.sa);
  rows.push({
    player: name.get(p) ?? `#${p}`,
    season: split ? seasonLabel(G.get(grp[0].game_id).year) : scope.label,
    team: joined(grp.map((d) => teamAbbr.get(d.team_id))), team_ids: grp.map((d) => d.team_id),
    tot: new Set(grp.map((d) => d.team_id)).size > 1, // several teams combined: "Totals"
    ...g, toi: t.toi,
    sa: c(t.sa), ga: c(t.ga), xga: c(t.xga), gsax: c(t.xga - t.ga),
    sv, xsv, dsv: sv - xsv, gaa: per60(t.ga, t.toi)
  });
}
```

```js
const n = countFmt(rates), per = rates ? mode : "";
const xf = rates ? fmt.f2 : fmt.f1;
const columns = [
  {id: "player", label: "Goalie", type: "text", value: (d) => d.player, sortable: false},
  {id: "season", label: "Season", type: "text", value: (d) => d.season, hidden: !split},
  {id: "team", label: "Team", type: "text", sortable: false, value: (d) => (d.tot ? "Totals" : d.team),
   render: (d) => (d.tot ? leagueCell("Totals") : teamCell(d.team_ids, d.team))},
  {id: "gp", label: "GP", title: "Games played (any time in net or a shot faced)", value: (d) => d.gp, format: fmt.int, group: "Games"},
  {id: "gs", label: "GS", title: "Games started", value: (d) => d.gs, format: fmt.int, group: "Games"},
  {id: "w", label: "W", title: "Wins", value: (d) => d.w, format: fmt.int, group: "Games"},
  {id: "l", label: "L", title: "Regulation losses", value: (d) => d.l, format: fmt.int, group: "Games"},
  {id: "otl", label: "OTL", title: "Overtime losses", value: (d) => d.otl, format: fmt.int, group: "Games"},
  {id: "so", label: "SO", title: "Shutouts", value: (d) => d.so, format: fmt.int, group: "Games"},
  {id: "toi", label: "MIN", title: "Minutes in net in this situation", value: (d) => d.toi, format: fmt.minutes, group: "Results"},
  {id: "sa", label: "SA" + per, title: "Shots on goal against", value: (d) => d.sa, format: n, group: "Results"},
  {id: "ga", label: "GA" + per, title: "Goals against", value: (d) => d.ga, format: n, group: "Results", hidden: rates},
  {id: "sv", label: "Sv%", title: "Save percentage", value: (d) => d.sv, format: fmt.sv, group: "Results"},
  {id: "gaa", label: "GAA", title: "Goals against per 60 minutes", value: (d) => d.gaa, format: fmt.f2, group: "Results"},
  {id: "xga", label: "xGA" + per, title: "Expected goals against (plain xG of shots on goal faced)", value: (d) => d.xga, format: xf, group: "Expected goals"},
  {id: "xsv", label: "xSv%", title: "Expected save percentage: 1 − xGA / SA", value: (d) => d.xsv, format: fmt.sv, group: "Expected goals"},
  {id: "dsv", label: "dSv%", title: "Sv% minus xSv%, in percentage points", value: (d) => d.dsv, format: fmt.pp, group: "Expected goals"},
  {id: "gsax", label: "GSAx" + per, title: "Goals saved above expected: xGA − GA", value: (d) => d.gsax, format: rates ? fmt.signed3 : fmt.signed1, group: "Expected goals"}
];
```

```js
// small-sample warning: fewer than 10 games is little for 5v5, even strength or all situations
// (always displays an element, hidden when there is no warning, so the note goes away)
display(html`<p class="sample-warning" hidden=${!(BIG_SITS.includes(sit) && !(minGp >= 10))}>Sample size warning!</p>`);
```

```js
display(statTable(rows, columns, {sort: "gsax", freeze: ["season", "team"], filename: `pwhl-goalies-${scope.label}-${sit}`.replace(/\s+/g, "-").toLowerCase()}));
```

${dataNote(meta)}

<details class="glossary">
<summary>Definitions and data notes</summary>

- **Situations** are from the goalie's team's side (_penalty kill_ = the goalie's team is shorthanded). Games, wins, losses and shutouts are for whole games and do not change with the situation.
- **Shots against** are shots on goal with the goalie in net; empty-net shots are left out, penalty shots are included. Shootouts are not included.
- **MIN** is time in net, from the league's goalie-change events (with pulls the events missed added from shifts and goals), not from goalie shift data.
- **Decisions**: the win or loss goes to the goalie in net when the game-winning goal was scored (in a shootout, the goalies in net at the end). A shutout needs the goalie to have played the whole game.
- **xG** is plain xG, not adjusted for shooter talent. **GSAx** and **dSv%** compare goals against with the xG of the shots faced; shots on goal only, as the feed has no missed shots.
- **Totals**: with "Combine teams" on, a player who played for more than one team in the selected games gets one row with their combined stats, marked Totals. Turn it off for a row per team.

</details>
