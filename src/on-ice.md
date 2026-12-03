---
title: On-Ice
toc: false
---

# On-Ice

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {statTable} from "./components/statTable.js";
import {
  SITUATIONS, seasonInputs, gameScope, seasonLabel, sumBy, zeros, ratio, share, per60,
  joined, teamCell, fmt, countFmt, xgFmt, dataNote, dropdown, onOffSwitch, playerPicker, leagueCell, categoryPicker, logoUrl, toggleGroup
} from "./components/stats.js";

const seasons = FileAttachment("data/stats/seasons.csv").csv({typed: true});
const teams = FileAttachment("data/stats/teams.csv").csv({typed: true});
const players = FileAttachment("data/stats/players.csv").csv({typed: true});
const games = FileAttachment("data/stats/games.csv").csv({typed: true});
const playerGames = FileAttachment("data/stats/skater_games.csv").csv({typed: true});
const stats = FileAttachment("data/stats/skater_stats.csv").csv({typed: true});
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
const sitIn = dropdown(SITUATIONS.keys(), {label: "Situation"});
const sit = Generators.input(sitIn);
const modeIn = dropdown(["Totals", "/60", "/GP"], {label: "Rate", value: "Totals"});
const mode = Generators.input(modeIn);
const shareIn = toggleGroup(["Percentages", "Plus-minus"], {label: "Display", value: ["Percentages"]});
const shareMode = Generators.input(shareIn);
const posIn = dropdown(["All", "F", "D"], {label: "Position", value: "All"});
const pos = Generators.input(posIn);
const teamIdByName = new Map(teams.map((d) => [d.name, d.team_id]));
const teamIn = categoryPicker(d3.sort(teams, (d) => d.name).map((d) => d.name), {label: "Teams", icon: (name) => logoUrl(teamIdByName.get(name))});
const teamPick = Generators.input(teamIn);
const minToiIn = Inputs.number([0, Infinity], {label: "Min. TOI", value: 200, step: 10, width: 70});
const minToi = Generators.input(minToiIn);
// Min. TOI follows the situation while it is at a default: 200 for all situations,
// 5v5 and even strength, 30 for the smaller game states (PP, PK)
const BIG_SITS = ["All situations", "5v5", "Even strength"];
sitIn.addEventListener("input", () => {
  const big = BIG_SITS.includes(sitIn.value), now = minToiIn.value;
  const next = big && now === 30 ? 200 : !big && now === 200 ? 30 : null;
  if (next == null) return;
  minToiIn.value = next;
  minToiIn.dispatchEvent(new Event("input", {bubbles: true}));
});
const combineIn = onOffSwitch({label: "Combine seasons", value: true});
const combine = Generators.input(combineIn);
const combineTeamsIn = onOffSwitch({label: "Combine teams", value: true});
const combineTeams = Generators.input(combineTeamsIn);
// every skater (players who have a skater game)
const skaterIds = new Set(playerGames.map((d) => d.player_id));
const playerIn = playerPicker(players.filter((d) => skaterIds.has(d.player_id)).map((d) => ({id: d.player_id, name: d.name})));
const picked = Generators.input(playerIn);
```

<details class="filters" open>
<summary>Filters</summary>
<div class="controls">
  <div class="control-stack">${seasonIn.pick} ${combineIn}</div>
  <div class="control-stack">${teamIn} ${combineTeamsIn}</div>
  <div class="control-stack">${seasonIn.type} ${sitIn}</div>
  <div class="control-stack">${playerIn} ${posIn}</div>
  <div class="control-stack">${shareIn} ${modeIn}</div>
  <div class="control-stack">${minToiIn}</div>
</div>
</details>

```js
const FIELDS = ["toi", "gf", "ga", "sf", "sa", "xgf", "xga"];
const scope = gameScope(seasons, games, pick, stype);  // games in the chosen seasons / dates
const G = scope.games;
// each player's team in each game (stat rows carry player and game only)
const teamOf = new Map(playerGames.map((d) => [`${d.player_id}|${d.game_id}`, d.team_id]));
const sits = SITUATIONS.get(sit);
const teamAbbr = new Map(teams.map((d) => [d.team_id, d.abbr]));
const name = new Map(players.map((d) => [d.player_id, d.name]));
const split = scope.multi && !combine;
const byTeam = !combineTeams;
const tm = (d) => d.team_id ?? teamOf.get(`${d.player_id}|${d.game_id}`);
const key = (d) => `${d.player_id}|${split ? G.get(d.game_id).year : ""}|${byTeam ? tm(d) : ""}`;
const pickedTeams = new Set(teams.filter((d) => teamPick.includes(d.name)).map((d) => d.team_id));
const onTeam = (teamId) => pickedTeams.has(teamId);

const gRows = playerGames.filter((d) => G.has(d.game_id) && onTeam(d.team_id));
const sRows = stats.filter((d) => G.has(d.game_id) && (!sits || sits.includes(d.sit))
                                  && onTeam(teamOf.get(`${d.player_id}|${d.game_id}`)));
const tot = sumBy(sRows, key, FIELDS);                                          // all games
const rt = sumBy(sRows.filter((d) => G.get(d.game_id).shift_ok === 1), key, FIELDS); // games with shift data
const rates = mode !== "Totals", perGp = mode === "/GP";

const rows = [];
for (const [k, grp] of d3.group(gRows, key)) {
  const t = tot.get(k) ?? zeros(FIELDS), r = rt.get(k) ?? zeros(FIELDS);
  const p = grp[0].player_id;
  const position = d3.mode(grp, (d) => d.pos) ?? "";
  if (pos !== "All" && position !== pos) continue;
  if (picked.length && !picked.includes(p)) continue;
  if (!picked.length && t.toi / 60 < minToi) continue; // chosen players always show
  const gp = grp.length, gpShift = grp.filter((d) => G.get(d.game_id).shift_ok === 1).length;
  // /60 uses games with shift data for numerator and time alike; /GP divides by games
  // played, except stats using shift-derived shots / xG (shift = true), which use games with shift data
  const v = (f) => (typeof f === "function" ? f : (s) => s[f]);
  const c = (f, shift = false) => (!rates ? v(f)(t)
                    : perGp ? (shift ? ratio(v(f)(r), gpShift) : ratio(v(f)(t), gp))
                    : per60(v(f)(r), r.toi));
  rows.push({
    player: name.get(p) ?? `#${p}`, player_id: p,
    season: split ? seasonLabel(G.get(grp[0].game_id).year) : scope.label,
    team: joined(grp.map((d) => teamAbbr.get(d.team_id))), team_ids: grp.map((d) => d.team_id),
    tot: new Set(grp.map((d) => d.team_id)).size > 1, // several teams combined: "Totals"
    pos: position,
    gp, toi: t.toi, toi_gp: ratio(t.toi, gpShift),
    gf: c("gf"), ga: c("ga"), gfp: share(t.gf, t.ga), gd: c((s) => s.gf - s.ga),
    sf: c("sf", true), sa: c("sa", true), sfp: share(t.sf, t.sa), sd: c((s) => s.sf - s.sa, true),
    xgf: c("xgf", true), xga: c("xga", true), xgfp: share(t.xgf, t.xga), xgd: c((s) => s.xgf - s.xga, true),
    gfx: c((s) => s.gf - s.xgf, true),
    osh: ratio(t.gf, t.sf), osv: 1 - ratio(t.ga, t.sa),
    opdo: ratio(t.gf, t.sf) + 1 - ratio(t.ga, t.sa)
  });
}
```

```js
const n = countFmt(rates), x = xgFmt(rates), per = rates ? mode : "";
const pct = shareMode.includes("Percentages"), pm = shareMode.includes("Plus-minus");
const diff = rates ? fmt.signed2 : (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + fmt.int(Math.abs(v));
const base = [
  {id: "player", label: "Player", type: "text", value: (d) => d.player, sortable: false},
  {id: "season", label: "Season", type: "text", value: (d) => d.season, hidden: !split},
  {id: "team", label: "Team", type: "text", sortable: false, value: (d) => (d.tot ? "Totals" : d.team),
   render: (d) => (d.tot ? leagueCell("Totals") : teamCell(d.team_ids, d.team))},
  {id: "pos", label: "Pos", type: "text", value: (d) => d.pos, sortable: false, hidden: pos !== "All"},
  {id: "gp", label: "GP", title: "Games played", value: (d) => d.gp, format: fmt.int},
  {id: "toi", label: "TOI", title: "Time on ice", value: (d) => d.toi, format: fmt.minutes},
  {id: "toi_gp", label: "TOI/GP", title: "Time on ice per game", value: (d) => d.toi_gp, format: fmt.mmss}
];
const onice = [
  {id: "gf", label: "GF" + per, title: "Goals for while on ice", value: (d) => d.gf, format: n, group: "Goals"},
  {id: "ga", label: "GA" + per, title: "Goals against while on ice", value: (d) => d.ga, format: n, group: "Goals"},
  {id: "gfp", label: "GF%", title: "GF / (GF + GA)", value: (d) => d.gfp, format: fmt.pct, group: "Goals", hidden: !pct},
  {id: "gd", label: "+/−" + per, title: "On-ice goal differential: GF - GA", value: (d) => d.gd, format: diff, group: "Goals", hidden: !pm},
  {id: "xgf", label: "xGF" + per, title: "Expected goals for while on ice", value: (d) => d.xgf, format: x, group: "Expected goals"},
  {id: "xga", label: "xGA" + per, title: "Expected goals against while on ice", value: (d) => d.xga, format: x, group: "Expected goals"},
  {id: "xgfp", label: "xGF%", title: "xGF / (xGF + xGA)", value: (d) => d.xgfp, format: fmt.pct, group: "Expected goals", hidden: !pct},
  {id: "xgd", label: "dxG" + per, title: "On-ice expected goal differential: xGF - xGA", value: (d) => d.xgd, format: rates ? fmt.signed2 : fmt.signed1, group: "Expected goals", hidden: !pm},
  {id: "gfx", label: "GAx" + per, title: "On-ice goals above expected", value: (d) => d.gfx, format: rates ? fmt.signed2 : fmt.signed1, group: "Expected goals"},
  {id: "sf", label: "SF" + per, title: "Shots on goal for while on ice", value: (d) => d.sf, format: n, group: "Shots on goal"},
  {id: "sa", label: "SA" + per, title: "Shots on goal against while on ice", value: (d) => d.sa, format: n, group: "Shots on goal"},
  {id: "sfp", label: "SF%", title: "SF / (SF + SA)", value: (d) => d.sfp, format: fmt.pct, group: "Shots on goal", hidden: !pct},
  {id: "sd", label: "dS" + per, title: "On-ice shot differential: SF - SA", value: (d) => d.sd, format: diff, group: "Shots on goal", hidden: !pm},
  {id: "osh", label: "Sh%", title: "On-ice shooting percentage: GF / SF", value: (d) => d.osh, format: fmt.pct, group: "PDO"},
  {id: "osv", label: "Sv%", title: "On-ice save percentage: 1 - GA / SA", value: (d) => d.osv, format: fmt.sv, group: "PDO"},
  {id: "opdo", label: "PDO", title: "On-ice Sh% + Sv%", value: (d) => d.opdo, format: (v) => (100 * v).toFixed(1), group: "PDO"}
];
const columns = [...base, ...onice];
const sortBy = pct ? "xgfp" : pm ? "xgd" : "xgf";
```

```js
// small-sample warning: under 200 minutes is little for 5v5, even strength or all situations
// (always displays an element, hidden when there is no warning, so the note goes away)
display(html`<p class="sample-warning" hidden=${!(BIG_SITS.includes(sit) && !(minToi >= 200))}>Sample size warning!</p>`);
```

```js
display(statTable(rows, columns, {sort: sortBy, freeze: ["season", "team"], filename: `pwhl-skaters-on-ice-${scope.label}-${sit}`.replace(/\s+/g, "-").toLowerCase()}));
```

${dataNote(meta)}

<details class="glossary">
<summary>Definitions and data notes</summary>

- **Situations** are from the skater's team's side: _5v5_ and _even strength_ (5v5, 4v4, 3v3) need both goalies in; _power play_ / _penalty kill_ count skaters by manpower (penalties), with both goalies in.
- **No Corsi or Fenwick**: the PWHL feed has shots on goal and blocked shots but no reliable missed shots, so shot-share stats use shots on goal only.
- **xG** is the site's expected-goals model (plain xG, not adjusted for shooter or goalie talent). Empty-net shots count as 1 xG.
- **TOI and on-ice shots / xG** come from shift data. A few games with broken shift files have no TOI; their goals and on-ice goals still count in totals, and **per 60** rates use only games with shift data, so numerator and time cover the same games.
- **On-ice GF / GA** are from the league's on-ice lists for each goal (penalty-shot goals left out), which are more reliable than shift data.
- **Seasons** combine a season's regular season and playoffs only when "Regular season + playoffs" is chosen. Preseason games are not included.
- **Totals**: with "Combine teams" on, a player who played for more than one team in the selected games gets one row with their combined stats, marked Totals. Turn it off for a row per team.

</details>
