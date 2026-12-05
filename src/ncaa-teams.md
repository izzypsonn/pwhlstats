---
title: NCAA Teams
toc: false
---

# NCAA Teams

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {statTable} from "./components/statTable.js";
import {seasonLabel, sumBy, zeros, ratio, share, per60, fmt, countFmt, xgFmt, dataNote, categoryPicker, dropdown, toggleGroup, onOffSwitch} from "./components/stats.js";
import {NCAA_SITUATIONS, GAME_CATEGORIES, CONFERENCES, ncaaSeasonPicker, ncaaScope, confMap, ncaaTeamCell, xgCell} from "./components/ncaa.js";

const games = FileAttachment("data/ncaa/games.csv").csv({typed: true});
const teams = FileAttachment("data/ncaa/teams.csv").csv({typed: true});
const teamConf = FileAttachment("data/ncaa/team_conf.csv").csv({typed: true});
const teamGames = FileAttachment("data/ncaa/team_games.csv").csv({typed: true});
const stats = FileAttachment("data/ncaa/team_stats.csv").csv({typed: true});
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
const sitIn = dropdown(NCAA_SITUATIONS.keys(), {label: "Situation"});
const sit = Generators.input(sitIn);
const modeIn = dropdown(["Totals", "/60"], {label: "Rate", value: "Totals"});
const mode = Generators.input(modeIn);
const shareIn = toggleGroup(["Percentages", "Plus-minus"], {label: "Display", value: ["Percentages"]});
const shareMode = Generators.input(shareIn);
const CATEGORIES = ["Record", "Goals", "Shots on goal", "Shot attempts", "Unblocked attempts", "Fenwick xG", "Shot xG", "Special teams", "PDO", "Faceoffs", "Penalties"];
const colIn = categoryPicker(CATEGORIES, {value: CATEGORIES.filter((c) => c !== "Shot xG")});
const cols = Generators.input(colIn);
const combineIn = onOffSwitch({label: "Combine seasons", value: true});
const combine = Generators.input(combineIn);
```

<details class="filters" open>
<summary>Filters</summary>
<div class="controls">
  <div class="control-stack">${seasonIn} ${combineIn}</div>
  <div class="control-stack">${catIn} ${sitIn}</div>
  <div class="control-stack">${confIn} ${colIn}</div>
  <div class="control-stack">${shareIn} ${modeIn}</div>
</div>
</details>

```js
const FIELDS = ["toi", "gf", "ga", "sf", "sa", "cf", "ca", "ff", "fa", "pen", "pim", "fow", "fol", "ppo"];
const XFIELDS = ["toi", "fxgf", "fxga", "sxgf", "sxga"];  // xG: only games with usable locations
const scope = ncaaScope(games, pick, gameCats);
const G = scope.games;
const sits = NCAA_SITUATIONS.get(sit);
const name = new Map(teams.map((d) => [d.team, d.name]));
const seo = new Map(teams.map((d) => [d.team, d.ncaa_seo]));
const conf = confMap(teamConf);
const split = scope.multi && !combine;
const inConf = (team, gk) => confs.includes(conf.get(`${team}|${G.get(gk).year}`));
const key = (d) => `${d.team}|${split ? G.get(d.game_key).year : ""}`;

const gRows = teamGames.filter((d) => G.has(d.game_key) && inConf(d.team, d.game_key));
const sRows = stats.filter((d) => G.has(d.game_key) && (!sits || sits.includes(d.sit)) && inConf(d.team, d.game_key));
const tot = sumBy(sRows, key, FIELDS);
const xt = sumBy(sRows.filter((d) => G.get(d.game_key).xg_ok), key, XFIELDS);
// special teams: own PP goals / chances; times shorthanded = the opponent's power-play chances
const allRows = stats.filter((d) => G.has(d.game_key));
const ppoOf = new Map(d3.rollups(allRows, (v) => d3.sum(v, (d) => d.ppo), (d) => `${d.game_key}|${d.team}`));
const goalsIn = (s, f) => new Map(d3.rollups(allRows.filter((d) => d.sit === s), (v) => d3.sum(v, (d) => d[f]), (d) => `${d.game_key}|${d.team}`));
const ppg = goalsIn("PP", "gf"), ppga = goalsIn("PK", "ga");
const rates = mode === "/60";

const rows = [];
for (const [k, grp] of d3.group(gRows, key)) {
  const t = tot.get(k) ?? zeros(FIELDS), x = xt.get(k) ?? zeros(XFIELDS);
  const team = grp[0].team;
  const c = (v) => (rates ? per60(v, t.toi) : v);
  const cx = (v) => (rates ? per60(v, x.toi) : v);
  const w = grp.filter((d) => d.result === "W").length, l = grp.filter((d) => d.result === "L").length;
  const ties = grp.filter((d) => d.result === "T").length;
  const gk = (d) => `${d.game_key}|${d.team}`;
  const sum = (m, f = gk) => d3.sum(grp, (d) => m.get(f(d)) ?? 0);
  const oppKey = (d) => `${d.game_key}|${d.opponent}`;
  const sh = ratio(t.gf, t.sf), sv = 1 - ratio(t.ga, t.sa);
  rows.push({
    team: name.get(team) ?? team, logos: [seo.get(team)], conf: conf.get(`${team}|${G.get(grp[0].game_key).year}`) ?? "",
    season: split ? seasonLabel(G.get(grp[0].game_key).year) : scope.label,
    gp: grp.length, gpx: grp.filter((d) => G.get(d.game_key).xg_ok).length, w, l, t: ties, winp: ratio(w + ties / 2, grp.length),
    toi: t.toi,
    gf: c(t.gf), ga: c(t.ga), gfp: share(t.gf, t.ga), gd: c(t.gf - t.ga),
    sf: c(t.sf), sa: c(t.sa), sfp: share(t.sf, t.sa), sd: c(t.sf - t.sa),
    cf: c(t.cf), ca: c(t.ca), cfp: share(t.cf, t.ca), cd: c(t.cf - t.ca),
    ff: c(t.ff), fa: c(t.fa), ffp: share(t.ff, t.fa), fd: c(t.ff - t.fa),
    fxgf: cx(x.fxgf), fxga: cx(x.fxga), fxgfp: share(x.fxgf, x.fxga), fxgd: cx(x.fxgf - x.fxga),
    sxgf: cx(x.sxgf), sxga: cx(x.sxga), sxgfp: share(x.sxgf, x.sxga), sxgd: cx(x.sxgf - x.sxga),
    pp: ratio(sum(ppg), sum(ppoOf)), pk: 1 - ratio(sum(ppga), sum(ppoOf, oppKey)),
    sh, sv, pdo: sh + sv,
    fo: share(t.fow, t.fol),
    pen: c(t.pen), pim: c(t.pim)
  });
}
```

```js
const n = countFmt(rates), xf = xgFmt(rates), per = rates ? "/60" : "";
const pct = shareMode.includes("Percentages"), pm = shareMode.includes("Plus-minus");
const diff = rates ? fmt.signed2 : (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + fmt.int(Math.abs(v));
const xdiff = rates ? fmt.signed2 : fmt.signed1;
const on = (c) => cols.includes(c);
// xG columns: * and a hover note on rows with games that have no xG
const xgRender = (f) => (r, v) => xgCell(v == null || !Number.isFinite(v) ? "" : f(v), r.gpx, r.gp);
// one stat family: for / against, share %, difference
const family = (group, p, label, title, f = n, d = diff, xg = false, cat = group) => [
  {id: `${p}f`, label: `${label}F${per}`, title: `${title} for`, value: (r) => r[`${p}f`], format: f, group},
  {id: `${p}a`, label: `${label}A${per}`, title: `${title} against`, value: (r) => r[`${p}a`], format: f, group},
  {id: `${p}fp`, label: `${label}F%`, title: `${title} share`, value: (r) => r[`${p}fp`], format: fmt.pct, group, hidden: !pct},
  {id: `${p}d`, label: `${label}±${per}`, title: `${title} differential`, value: (r) => r[`${p}d`], format: d, group, hidden: !pm}
].map((c) => ({...c, hidden: c.hidden || !on(cat), ...(xg ? {render: xgRender(c.format)} : {})}));
const columns = [
  {id: "team", label: "Team", type: "text", value: (d) => d.team, render: (d) => ncaaTeamCell(d.logos, d.team)},
  {id: "season", label: "Season", type: "text", value: (d) => d.season, hidden: !split},
  {id: "conf", label: "Conf", type: "text", value: (d) => d.conf},
  {id: "gp", label: "GP", title: "Games played", value: (d) => d.gp, format: fmt.int},
  ...[["w", "W", "Wins"], ["l", "L", "Losses"], ["t", "T", "Ties (after overtime; shootouts don't count)"]]
    .map(([id, label, title]) => ({id, label, title, value: (d) => d[id], format: fmt.int, group: "Record", hidden: !on("Record")})),
  {id: "winp", label: "Win%", title: "(W + T/2) / GP", value: (d) => d.winp, format: fmt.pct, group: "Record", hidden: !on("Record")},
  ...family("Goals", "g", "G", "Goals"),
  ...family("Shots on goal", "s", "S", "Shots on goal"),
  ...family("Shot attempts", "c", "C", "Shot attempts"),
  ...family("Unblocked attempts", "f", "F", "Unblocked shot attempts"),
  ...family("xG", "fxg", "xG", "xG", xf, xdiff, true, "Fenwick xG"),
  ...family("Shot xG", "sxg", "SxG", "Shot xG", xf, xdiff, true),
  {id: "pp", label: "PP%", title: "Power-play goals / power-play chances", value: (d) => d.pp, format: fmt.pct, group: "Special teams", hidden: !on("Special teams")},
  {id: "pk", label: "PK%", title: "1 − power-play goals against / times shorthanded", value: (d) => d.pk, format: fmt.pct, group: "Special teams", hidden: !on("Special teams")},
  {id: "sh", label: "Sh%", title: "Goals / shots on goal", value: (d) => d.sh, format: fmt.pct, group: "PDO", hidden: !on("PDO")},
  {id: "sv", label: "Sv%", title: "1 − goals against / shots on goal against", value: (d) => d.sv, format: fmt.sv, group: "PDO", hidden: !on("PDO")},
  {id: "pdo", label: "PDO", title: "Sh% + Sv%", value: (d) => d.pdo, format: (v) => (100 * v).toFixed(1), group: "PDO", hidden: !on("PDO")},
  {id: "fo", label: "FO%", title: "Faceoff win percentage", value: (d) => d.fo, format: fmt.pct, group: "Faceoffs", hidden: !on("Faceoffs")},
  // penalties carry no situation in the feed: shown for all situations only
  {id: "pen", label: `PEN${per}`, title: "Penalties taken", value: (d) => d.pen, format: n, group: "Penalties", hidden: !on("Penalties") || Boolean(sits)},
  {id: "pim", label: `PIM${per}`, title: "Penalty minutes", value: (d) => d.pim, format: n, group: "Penalties", hidden: !on("Penalties") || Boolean(sits)}
];
display(statTable(rows, columns, {sort: on("Record") ? "winp" : "gfp", freeze: ["season"], filename: `ncaa-teams-${scope.label}-${sit}`.replace(/\s+/g, "-").toLowerCase()}));
```

${dataNote(meta)}
