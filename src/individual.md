---
title: Individual
toc: false
---

# Individual

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {statTable} from "./components/statTable.js";
import {
  SITUATIONS, seasonInputs, gameScope, seasonLabel, sumBy, zeros, ratio, share, per60,
  joined, teamCell, fmt, countFmt, xgFmt, dataNote, dropdown, onOffSwitch, playerPicker, leagueCell, categoryPicker, logoUrl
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
  <div class="control-stack">${minToiIn} ${modeIn}</div>
</div>
</details>

```js
const FIELDS = ["toi", "g", "a1", "a2", "sog", "ixg", "blk", "hit", "hitt", "pen", "pim", "fow", "fol",
                "gf"]; // on-ice GF only for IPP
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

const FO_MIN = 20; // faceoffs taken (in this situation) before FO% is shown
const rows = [];
for (const [k, grp] of d3.group(gRows, key)) {
  const t = tot.get(k) ?? zeros(FIELDS), r = rt.get(k) ?? zeros(FIELDS);
  const p = grp[0].player_id;
  const position = d3.mode(grp, (d) => d.pos) ?? "";
  if (pos !== "All" && position !== pos) continue;
  if (picked.length && !picked.includes(p)) continue;
  if (!picked.length && t.toi / 60 < minToi) continue; // chosen players always show
  const gp = grp.length, gpShift = grp.filter((d) => G.get(d.game_id).shift_ok === 1).length;
  // /60 uses games with shift data for numerator and time alike; /GP divides by games played
  const v = (f) => (typeof f === "function" ? f : (s) => s[f]);
  const c = (f) => (!rates ? v(f)(t) : perGp ? ratio(v(f)(t), gp) : per60(v(f)(r), r.toi));
  rows.push({
    player: name.get(p) ?? `#${p}`, player_id: p,
    season: split ? seasonLabel(G.get(grp[0].game_id).year) : scope.label,
    team: joined(grp.map((d) => teamAbbr.get(d.team_id))), team_ids: grp.map((d) => d.team_id),
    tot: new Set(grp.map((d) => d.team_id)).size > 1, // several teams combined: "Totals"
    pos: position,
    gp, toi: t.toi, toi_gp: ratio(t.toi, gpShift),
    g: c("g"), a: c((s) => s.a1 + s.a2), a1: c("a1"), a2: c("a2"),
    p: c((s) => s.g + s.a1 + s.a2),
    p1: c((s) => s.g + s.a1),
    sog: c("sog"), ixg: c("ixg"), gax: c((s) => s.g - s.ixg),
    sh: ratio(t.g, t.sog), xsh: ratio(t.ixg, t.sog),
    blk: c("blk"), hit: c("hit"), hitt: c("hitt"), pen: c("pen"), pim: c("pim"),
    fo: t.fow + t.fol >= FO_MIN ? share(t.fow, t.fol) : null, // blank under FO_MIN faceoffs
    ipp: ratio(t.g + t.a1 + t.a2, t.gf) // share of on-ice goals for with a point
  });
}
```

```js
const n = countFmt(rates), x = xgFmt(rates), per = rates ? mode : "";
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
const individual = [
  ["g", "G", "Goals", n], ["a", "A", "Assists", n], ["p", "P", "Points", n],
  ["a1", "A1", "Primary assists", n], ["a2", "A2", "Secondary assists", n], ["p1", "P1", "Primary points: G + A1", n]
].map(([id, label, title, format]) => ({id, label: label + per, title, value: (d) => d[id], format, group: "Scoring"}))
.concat([
  {id: "ipp", label: "IPP", title: "P/on-ice GF", value: (d) => d.ipp, format: fmt.pct, group: "Scoring"}
])
.concat([
  ["sog", "SOG", "Shots on goal", n], ["ixg", "ixG", "xGF on own shots", x],
  ["gax", "GAx", "Goals scored above expected", rates ? fmt.signed2 : fmt.signed1]
].map(([id, label, title, format]) => ({id, label: label + per, title, value: (d) => d[id], format, group: "Shooting"})))
.concat([
  {id: "sh", label: "Sh%", title: "Shooting percentage: goals / shots on goal", value: (d) => d.sh, format: fmt.pct, group: "Shooting"},
  {id: "xsh", label: "ixG/S", title: "Average xG per shot on goal", value: (d) => d.xsh, format: (v) => fmt.sv(v), group: "Shooting"}
])
.concat([
  ["blk", "Blk", "Opponent shots blocked", n], ["hit", "Hits", "Hits", n], ["hitt", "HitsT", "Hits taken", n]
].map(([id, label, title, format]) => ({id, label: label + per, title, value: (d) => d[id], format, group: '"Intangibles"'})))
.concat([
  ["pen", "PEN", "Penalties taken", n], ["pim", "PIM", "Penalty minutes", n]
].map(([id, label, title, format]) => ({id, label: label + per, title, value: (d) => d[id], format, group: "Penalties"})))
.concat([
  {id: "fo", label: "FO%", title: `Faceoff win percentage (min ${FO_MIN})`, value: (d) => d.fo, format: fmt.pct, group: "Faceoffs"}
]);
const columns = [...base, ...individual];
```

```js
// small-sample warning: under 200 minutes is little for 5v5, even strength or all situations
// (always displays an element, hidden when there is no warning, so the note goes away)
display(html`<p class="sample-warning" hidden=${!(BIG_SITS.includes(sit) && !(minToi >= 200))}>Sample size warning!</p>`);
```

```js
display(statTable(rows, columns, {sort: "p", freeze: ["season", "team"], filename: `pwhl-skaters-individual-${scope.label}-${sit}`.replace(/\s+/g, "-").toLowerCase()}));
```

${dataNote(meta)}

<details class="glossary">
<summary>Definitions and data notes</summary>

- **Situations** are from the skater's team's side: _5v5_ and _even strength_ (5v5, 4v4, 3v3) need both goalies in; _power play_ / _penalty kill_ count skaters by manpower (penalties), with both goalies in.
- **Shots** are shots on goal: the PWHL feed has no reliable missed shots.
- **xG** is the site's expected-goals model (plain xG, not adjusted for shooter or goalie talent). Empty-net shots count as 1 xG.
- **TOI** comes from shift data. A few games with broken shift files have no TOI; their stats still count in totals, and **per 60** rates use only games with shift data, so numerator and time cover the same games.
- **IPP** divides points by on-ice goals for, from the league's on-ice lists for each goal (penalty-shot goals left out).
- **Hits, blocks, faceoffs, penalties** are from the play-by-play as recorded by the league; recording can vary by arena.
- **Seasons** combine a season's regular season and playoffs only when "Regular season + playoffs" is chosen. Preseason games are not included.
- **Totals**: with "Combine teams" on, a player who played for more than one team in the selected games gets one row with their combined stats, marked Totals. Turn it off for a row per team.

</details>
