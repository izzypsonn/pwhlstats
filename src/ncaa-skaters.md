---
title: NCAA Skaters
toc: false
---

# NCAA Skaters

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {statTable} from "./components/statTable.js";
import {seasonLabel, sumBy, zeros, ratio, share, joined, fmt, countFmt, xgFmt, dataNote, dropdown, onOffSwitch, playerPicker, categoryPicker} from "./components/stats.js";
import {NCAA_SITUATIONS, GAME_CATEGORIES, CONFERENCES, ncaaSeasonPicker, ncaaScope, confMap, ncaaTeamCell, xgCell, classMap, classColumn, CLASS_YEARS} from "./components/ncaa.js";

const games = FileAttachment("data/ncaa/games.csv").csv({typed: true});
const teams = FileAttachment("data/ncaa/teams.csv").csv({typed: true});
const teamConf = FileAttachment("data/ncaa/team_conf.csv").csv({typed: true});
const players = FileAttachment("data/ncaa/players.csv").csv({typed: true});
const playerYears = FileAttachment("data/ncaa/player_years.csv").csv({typed: true});
const playerGames = FileAttachment("data/ncaa/skater_games.csv").csv({typed: true});
const stats = FileAttachment("data/ncaa/skater_stats.csv").csv({typed: true});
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
const sitIn = dropdown(NCAA_SITUATIONS.keys(), {label: "Situation"});
const sit = Generators.input(sitIn);
const modeIn = dropdown(["Totals", "/GP"], {label: "Rate", value: "Totals"});
const mode = Generators.input(modeIn);
const posIn = dropdown(["All", "F", "D"], {label: "Position", value: "All"});
const pos = Generators.input(posIn);
const minGpIn = Inputs.number([0, Infinity], {label: "Min. GP", value: 5, step: 1, width: 70});
const minGp = Generators.input(minGpIn);
const combineIn = onOffSwitch({label: "Combine seasons", value: true});
const combine = Generators.input(combineIn);
const skaterIds = new Set(playerGames.map((d) => d.person_id));
const playerIn = playerPicker(players.filter((d) => skaterIds.has(d.person_id)).map((d) => ({id: d.person_id, name: d.name})));
const picked = Generators.input(playerIn);
```

<details class="filters" open>
<summary>Filters</summary>
<div class="controls">
  <div class="control-stack">${seasonIn} ${combineIn}</div>
  <div class="control-stack">${catIn} ${sitIn}</div>
  <div class="control-stack">${confIn} ${posIn}</div>
  <div class="control-stack">${playerIn} ${minGpIn}</div>
  <div class="control-stack">${classIn} ${modeIn}</div>
</div>
</details>

```js
const FIELDS = ["g", "a1", "a2", "psg", "sog", "cf", "ff", "gf", "ga", "blk", "pen", "pim", "fow", "fol"];
const XFIELDS = ["g", "fxg"];  // FxG and goals above it: only games with usable locations
const scope = ncaaScope(games, pick, gameCats);
const G = scope.games;
const sits = NCAA_SITUATIONS.get(sit);
const teamOf = new Map(playerGames.map((d) => [`${d.person_id}|${d.game_key}`, d.team]));
const teamName = new Map(teams.map((d) => [d.team, d.name]));
const name = new Map(players.map((d) => [d.person_id, d.name]));
const seo = new Map(teams.map((d) => [d.team, d.ncaa_seo]));
const conf = confMap(teamConf);
const classOf = classMap(playerYears);
const split = scope.multi && !combine;
const inConf = (team, gk) => confs.includes(conf.get(`${team}|${G.get(gk).year}`));
const key = (d) => `${d.person_id}|${split ? G.get(d.game_key).year : ""}`;

const gRows = playerGames.filter((d) => G.has(d.game_key) && inConf(d.team, d.game_key));
// penalties carry no situation (sit ALL): counted for all situations only
const sRows = stats.filter((d) => G.has(d.game_key) && (!sits || sits.includes(d.sit))
                                  && inConf(teamOf.get(`${d.person_id}|${d.game_key}`), d.game_key));
const tot = sumBy(sRows, key, FIELDS);
const xt = sumBy(sRows.filter((d) => G.get(d.game_key).xg_ok), key, XFIELDS);
const perGp = mode === "/GP";

const FO_MIN = 20; // faceoffs taken before FO% is shown
const rows = [];
for (const [k, grp] of d3.group(gRows, key)) {
  const t = tot.get(k) ?? zeros(FIELDS), x = xt.get(k) ?? zeros(XFIELDS);
  const p = grp[0].person_id;
  const position = d3.mode(grp, (d) => d.position) ?? "";
  if (pos !== "All" && position !== pos) continue;
  // class in the latest season of the row's games; with every class picked, players with none stay in
  const yr = classOf.get(`${p}|${d3.max(grp, (d) => G.get(d.game_key).year)}`) ?? "";
  if (classes.length < CLASS_YEARS.length && !classes.includes(yr)) continue;
  if (picked.length && !picked.includes(p)) continue;
  const gp = grp.length, gpx = grp.filter((d) => G.get(d.game_key).xg_ok).length;
  if (!picked.length && gp < minGp) continue;
  const c = (v) => (perGp ? ratio(v, gp) : v);
  const cx = (v) => (perGp ? ratio(v, gpx) : v);
  rows.push({
    player: name.get(p) ?? `#${p}`,
    season: split ? seasonLabel(G.get(grp[0].game_key).year) : scope.label,
    team: joined(grp.map((d) => teamName.get(d.team) ?? d.team)), logos: grp.map((d) => seo.get(d.team)),
    yr,
    pos: position, gp, gpx,
    g: c(t.g), a: c(t.a1 + t.a2), p: c(t.g + t.a1 + t.a2), a1: c(t.a1), a2: c(t.a2), p1: c(t.g + t.a1),
    sog: c(t.sog), cf: c(t.cf), ff: c(t.ff),
    fxg: cx(x.fxg), gax: cx(x.g - x.fxg),
    sh: ratio(t.g, t.sog),
    gf: c(t.gf), ga: c(t.ga), gfp: share(t.gf, t.ga), gd: c(t.gf - t.ga),
    ipp: ratio(t.g - t.psg + t.a1 + t.a2, t.gf),  // penalty-shot goals aren't in GF
    blk: c(t.blk), pen: c(t.pen), pim: c(t.pim),
    fo: t.fow + t.fol >= FO_MIN ? share(t.fow, t.fol) : null
  });
}
```

```js
const n = countFmt(perGp), x = xgFmt(perGp), per = perGp ? "/GP" : "";
// xG columns: * and a hover note on rows with games that have no xG
const xgRender = (f) => (r, v) => xgCell(v == null || !Number.isFinite(v) ? "" : f(v), r.gpx, r.gp);
const group = (g, list) => list.map(([id, label, title, format]) => ({id, label: label + per, title, value: (d) => d[id], format, group: g}));
const columns = [
  {id: "player", label: "Player", type: "text", value: (d) => d.player, sortable: false},
  {id: "season", label: "Season", type: "text", value: (d) => d.season, hidden: !split},
  {id: "team", label: "Team", type: "text", value: (d) => d.team, render: (d) => ncaaTeamCell(d.logos, d.team)},
  classColumn(),
  {id: "pos", label: "Pos", type: "text", value: (d) => d.pos, sortable: false, hidden: pos !== "All"},
  {id: "gp", label: "GP", title: "Games played", value: (d) => d.gp, format: fmt.int},
  ...group("Scoring", [["g", "G", "Goals", n], ["a", "A", "Assists", n], ["p", "P", "Points", n],
                       ["a1", "A1", "Primary assists", n], ["a2", "A2", "Secondary assists", n], ["p1", "P1", "Primary points: G + A1", n]]),
  {id: "ipp", label: "IPP", title: "Points / on-ice GF (penalty-shot goals left out)", value: (d) => d.ipp, format: fmt.pct, group: "Scoring"},
  ...group("Shooting", [["sog", "SOG", "Shots on goal", n], ["ff", "iFF", "Unblocked shot attempts", n], ["cf", "iCF", "Shot attempts", n],
                        ["fxg", "ixG", "Fenwick xG on own unblocked attempts", x],
                        ["gax", "GAx", "Goals above Fenwick xG", perGp ? fmt.signed2 : fmt.signed1]])
    .map((c) => (["fxg", "gax"].includes(c.id) ? {...c, render: xgRender(c.format)} : c)),
  {id: "sh", label: "Sh%", title: "Goals / shots on goal", value: (d) => d.sh, format: fmt.pct, group: "Shooting"},
  ...group("On-ice goals", [["gf", "GF", "Goals for on ice", n], ["ga", "GA", "Goals against on ice", n]]),
  {id: "gfp", label: "GF%", title: "On-ice goal share", value: (d) => d.gfp, format: fmt.pct, group: "On-ice goals"},
  {id: "gd", label: `±${per}`, title: "On-ice goal differential", value: (d) => d.gd, format: perGp ? fmt.signed2 : (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + fmt.int(Math.abs(v)), group: "On-ice goals"},
  ...group("Misc", [["blk", "Blk", "Opponent shots blocked", n]]),
  ...(sits ? [] : group("Misc", [["pen", "PEN", "Penalties taken", n], ["pim", "PIM", "Penalty minutes", n]])),
  {id: "fo", label: "FO%", title: `Faceoff win percentage (min ${FO_MIN})`, value: (d) => d.fo, format: fmt.pct, group: "Misc"}
];
display(statTable(rows, columns, {sort: "p", freeze: ["season", "team", "yr"], filename: `ncaa-skaters-${scope.label}-${sit}`.replace(/\s+/g, "-").toLowerCase()}));
```

${dataNote(meta)}
