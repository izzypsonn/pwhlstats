---
title: Teams
toc: false
---

# Teams

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {statTable} from "./components/statTable.js";
import {
  SITUATIONS, seasonInputs, gameScope, seasonLabel, sumBy, zeros, ratio, share, per60,
  fmt, countFmt, xgFmt, dataNote, teamCell, logoUrl, categoryPicker, dropdown, toggleGroup, onOffSwitch
} from "./components/stats.js";

const seasons = FileAttachment("data/stats/seasons.csv").csv({typed: true});
const teams = FileAttachment("data/stats/teams.csv").csv({typed: true});
const games = FileAttachment("data/stats/games.csv").csv({typed: true});
const teamGames = FileAttachment("data/stats/team_games.csv").csv({typed: true});
const teamGold = FileAttachment("data/stats/team_gold.csv").csv({typed: true});
const stats = FileAttachment("data/stats/team_stats.csv").csv({typed: true});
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
// playoffs: left out, own rows, merged into the regular season, or alone
const PLAYOFFS = new Map([["Off", "Regular season"], ["Separate", "Regular season + playoffs"],
                          ["With regular season", "Regular season + playoffs"], ["Playoffs only", "Playoffs"]]);
const playoffsIn = dropdown(PLAYOFFS.keys(), {label: "Include playoffs"});
const playoffs = Generators.input(playoffsIn);
const sitIn = dropdown(SITUATIONS.keys(), {label: "Situation"});
const sit = Generators.input(sitIn);
const modeIn = dropdown(["Totals", "/60"], {label: "Rate", value: "Totals"});
const mode = Generators.input(modeIn);
const shareIn = toggleGroup(["Percentages", "Plus-minus"], {label: "Display", value: ["Percentages"]});
const shareMode = Generators.input(shareIn);
const teamIdByName = new Map(teams.map((d) => [d.name, d.team_id]));
const teamPickIn = categoryPicker(d3.sort(teams, (d) => d.name).map((d) => d.name), {label: "Teams", icon: (name) => logoUrl(teamIdByName.get(name)), selectAll: true});
const teamPick = Generators.input(teamPickIn);
const CATEGORIES = ["Record", "Goals", "Expected goals", "Shots on goal", "Special teams", "PDO", "Penalties"];
const catIn = categoryPicker(CATEGORIES);
const cats = Generators.input(catIn);
const combineIn = onOffSwitch({label: "Combine seasons", value: true});
const combine = Generators.input(combineIn);
```

<details class="filters" open>
<summary>Filters</summary>
<div class="controls">
  <div class="control-stack">${seasonIn.pick} ${combineIn}</div>
  <div class="control-stack">${playoffsIn} ${sitIn}</div>
  <div class="control-stack">${catIn} ${teamPickIn}</div>
  <div class="control-stack">${shareIn} ${modeIn}</div>
</div>
</details>

```js
const FIELDS = ["toi", "gf", "ga", "sf", "sa", "xgf", "xga", "pen", "pend", "pim"];
const GFIELDS = ["w", "otw", "sow", "l", "otl", "sol", "pts", "ppg", "ppo", "ppga", "tsh", "shg", "shga"];
const stype = PLAYOFFS.get(playoffs);
const scope = gameScope(seasons, games, pick, stype);  // games in the chosen seasons / dates
const G = scope.games;
const sits = SITUATIONS.get(sit);
const info = new Map(teams.map((d) => [d.team_id, d]));
const split = scope.multi && !combine;
const sepPO = playoffs === "Separate";  // playoff games get their own rows
const part = (g) => `${split ? g.year : ""}|${sepPO && g.type === "playoffs" ? "playoffs" : ""}`;
const key = (d) => `${d.team_id}|${part(G.get(d.game_id))}`;

const pickedTeams = new Set(teams.filter((d) => teamPick.includes(d.name)).map((d) => d.team_id));
const gRows = teamGames.filter((d) => G.has(d.game_id) && pickedTeams.has(d.team_id));
const tot = sumBy(stats.filter((d) => G.has(d.game_id) && (!sits || sits.includes(d.sit))), key, FIELDS);
const fullTot = sumBy(stats.filter((d) => G.has(d.game_id)), key, FIELDS);
// Gold Plan race: whole regular seasons only (none when picking by dates)
const goldKey = (d) => `${d.team_id}|${split ? seasonYear.get(d.season_id) : ""}|`;
const seasonYear = new Map(seasons.map((d) => [d.season_id, d.season_year]));
const gold = d3.group(teamGold.filter((d) => scope.seasonIds.has(d.season_id)), goldKey);
const rates = mode === "/60";

// Gold Plan race of a team over the rows' seasons. gold_rank sorts like the league:
// points, then regulation wins, then OT / shootout wins after elimination; NaN
// (sorted last) when the team never played a game after elimination.
function goldRace(grp) {
  const g = grp.filter((d) => d.gold === 1);
  const sum = (f) => d3.sum(g, (d) => d[f]);
  const r = {in_race: g.length > 0, elim: g.map((d) => d.elim_date), gold_pts: sum("gold_pts"), gold_gp: sum("gold_gp"),
             gold_w: sum("gold_w"), gold_otw: sum("gold_otw"), gold_otl: sum("gold_otl"), gold_l: sum("gold_l")};
  r.gold_rank = r.in_race && r.gold_gp ? r.gold_pts + r.gold_w / 100 + r.gold_otw / 10000 : NaN;
  return r;
}

// playoff rows are labeled by the calendar year they were played in: "2026 playoffs"
const poYears = [...new Set([...G.values()].filter((g) => g.type === "playoffs").map((g) => g.year))].sort((a, b) => a - b);
function poLabel(ys) {
  if (scope.dates) return `${scope.label} playoffs`;
  const consecutive = ys.every((y, i) => i === 0 || y === ys[i - 1] + 1);
  return (ys.length > 1 && consecutive ? `${ys[0]} to ${ys[ys.length - 1]}` : ys.join(", ")) + " playoffs";
}

const rows = [];
for (const [k, grp] of d3.group(gRows, key)) {
  const t = tot.get(k) ?? zeros(FIELDS), g = {...sumBy(grp, () => 0, GFIELDS).get(0), gp: grp.length};
  const ft = fullTot.get(k) ?? zeros(FIELDS);
  const tm = info.get(grp[0].team_id);
  const c = (v) => (rates ? per60(v, t.toi) : v);
  const sh = ratio(t.gf, t.sf), sv = 1 - ratio(t.ga, t.sa);
  rows.push({
    team: tm?.name ?? `#${grp[0].team_id}`, abbr: tm?.abbr, team_id: grp[0].team_id,
    season: sepPO && G.get(grp[0].game_id).type === "playoffs"
      ? poLabel(split ? [G.get(grp[0].game_id).year] : poYears)
      : split ? seasonLabel(G.get(grp[0].game_id).year) : scope.label,
    ...g, otw: g.otw + g.sow, otl: g.otl + g.sol, ptsp: ratio(g.pts, 3 * g.gp),
    rowWins: g.w + g.otw,
    totalWins: g.w + g.otw + g.sow,
    fullgf: ft.gf, fullga: ft.ga, fullgd: ft.gf - ft.ga,
    winp: ratio(g.w + g.otw + g.sow, g.gp),
    ...goldRace(gold.get(k) ?? []),
    pp: ratio(g.ppg, g.ppo), pk: 1 - ratio(g.ppga, g.tsh),
    toi: t.toi,
    gf: c(t.gf), ga: c(t.ga), gfp: share(t.gf, t.ga), gd: c(t.gf - t.ga),
    sf: c(t.sf), sa: c(t.sa), sfp: share(t.sf, t.sa), sd: c(t.sf - t.sa),
    xgf: c(t.xgf), xga: c(t.xga), xgfp: share(t.xgf, t.xga), xgd: c(t.xgf - t.xga),
    sh, sv, pdo: sh + sv,
    pen: c(t.pen), pend: c(t.pend), pdiff: c(t.pend - t.pen), pendp: share(t.pend, t.pen), pim: c(t.pim)
  });
}
```

```js
const n = countFmt(rates), x = xgFmt(rates), per = rates ? "/60" : "";
// G / xG / S share columns: percentages, plus-minus, or both (toggle buttons)
const pct = shareMode.includes("Percentages"), pm = shareMode.includes("Plus-minus");
// points and PTS% only for the regular season alone; playoffs / combined show Win%
const regOnly = stype === "Regular season";
// GOLD cell: points after elimination, or — (not eliminated, or eliminated with no
// games left, as the league's "n/a"). Hover: elimination date and record after it.
function goldCell(d) {
  const span = document.createElement("span");
  const dates = d.elim.map((e) => (e instanceof Date ? e : new Date(`${e}T00:00:00Z`))
    .toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric", timeZone: "UTC"})).join(", ");
  if (!d.in_race) {
    span.textContent = "—";
    span.className = "muted";
    span.title = "Not eliminated";
  } else if (!d.gold_gp) {
    span.textContent = "—";
    span.className = "muted gold-none";
    span.appendChild(document.createElement("sup")).textContent = "*";
    span.title = `Eliminated ${dates}, with no games left`;
  } else {
    span.textContent = fmt.int(d.gold_pts);
    span.title = `Eliminated ${dates}. ${d.gold_w}-${d.gold_otw}-${d.gold_otl}-${d.gold_l}`;
  }
  return span;
}
const diff = rates ? fmt.signed2 : (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + fmt.int(Math.abs(v));
// PTS sorting: league standings order. Points, then the PWHL tie-breaks, each applied
// only to the teams still tied after the steps before it.
const isHome = (d) => d.home === 1 || d.home === true;
const gameDate = (d) => G.get(d.game_id)?.date ?? "";
// every game in scope (both team rows), whatever teams are picked
const gamesInScope = [...d3.group(teamGames.filter((d) => G.has(d.game_id)), (d) => d.game_id).values()]
  .filter((g) => g.length === 2);

// Head-to-head PTS% among the tied teams (Map team_id -> PTS%). Two teams with an
// uneven number of home games: the first game in the city with the extra game is left out.
function h2h(ids) {
  const tied = new Set(ids);
  let gms = gamesInScope.filter((g) => tied.has(g[0].team_id) && tied.has(g[1].team_id));
  if (ids.length === 2) {
    const hosted = (id) => gms.filter((g) => g.some((d) => d.team_id === id && isHome(d)));
    const [h0, h1] = ids.map(hosted);
    if (h0.length !== h1.length) {
      const extra = (h0.length > h1.length ? h0 : h1)
        .sort((x, y) => gameDate(x[0]).localeCompare(gameDate(y[0])) || x[0].game_id - y[0].game_id)[0];
      gms = gms.filter((g) => g !== extra);
    }
  }
  const out = new Map();
  for (const id of ids) {
    const mine = gms.flatMap((g) => g.filter((d) => d.team_id === id));
    out.set(id, ratio(d3.sum(mine, (d) => d.pts), 3 * mine.length));
  }
  return out;
}

const TIEBREAKS = [(d) => d.pts, (d) => d.ptsp, (d) => d.w, (d) => d.rowWins, (d) => d.totalWins,
                   "h2h", (d) => d.fullgd, (d) => d.fullgf];
function standings(group, step = 0) {
  if (group.length < 2 || step === TIEBREAKS.length) return d3.sort(group, (d) => d.team);
  let get = TIEBREAKS[step];
  if (get === "h2h") {
    const m = h2h(group.map((d) => d.team_id));
    get = (d) => m.get(d.team_id);
  }
  const key = (d) => (Number.isFinite(get(d)) ? get(d) : -Infinity);
  return d3.groups(group, key).sort((a, b) => b[0] - a[0]).flatMap(([, g]) => standings(g, step + 1));
}
const place = new Map(standings(rows).map((d, i) => [d, i]));
const pointsCompare = (a, b, desc) => (desc ? 1 : -1) * (place.get(a) - place.get(b));
const rec = "Record";
const columns = [
  {id: "team", label: "Team", type: "text", value: (d) => d.team, render: (d) => teamCell([d.team_id], d.team, d.abbr)},
  {id: "season", label: "Season", type: "text", value: (d) => d.season, hidden: !split && !sepPO},
  {id: "gp", label: "GP", title: "Games played", value: (d) => d.gp, format: fmt.int, group: rec},
  {id: "pts", label: "PTS", title: "Points: 3 per regulation win, 2 per overtime win, 1 per overtime loss", value: (d) => d.pts, format: fmt.int, group: rec, hidden: !regOnly, compare: regOnly && !scope.multi ? pointsCompare : undefined},
  {id: "w", label: "W", title: "Regulation wins", value: (d) => d.w, format: fmt.int, group: rec},
  {id: "otw", label: "OTW", title: "Overtime wins", value: (d) => d.otw, format: fmt.int, group: rec},
  {id: "otl", label: "OTL", title: "Overtime losses", value: (d) => d.otl, format: fmt.int, group: rec},
  {id: "l", label: "L", title: "Regulation losses", value: (d) => d.l, format: fmt.int, group: rec},
  {id: "ptsp", label: "PTS%", title: "Points / (3 × GP)", value: (d) => d.ptsp, format: fmt.sv, group: rec, hidden: !regOnly},
  {id: "winp", label: "W%", title: "Wins (incl. overtime) / GP", value: (d) => d.winp, format: fmt.sv, group: rec, hidden: regOnly},
  {id: "gold", label: "GOLD", title: "Gold Plan: points earned after elimination",
   value: (d) => d.gold_rank, group: rec, hidden: !regOnly || scope.multi || !rows.some((d) => d.in_race),
   csv: (d) => (d.in_race && d.gold_gp ? d.gold_pts : null),
   render: (d) => goldCell(d)},
  {id: "gf", label: "GF" + per, title: "Goals for", value: (d) => d.gf, format: n, group: "Goals"},
  {id: "ga", label: "GA" + per, title: "Goals against", value: (d) => d.ga, format: n, group: "Goals"},
  {id: "gfp", label: "GF%", title: "GF / (GF + GA)", value: (d) => d.gfp, format: fmt.pct, group: "Goals", hidden: !pct},
  {hidden: !pm, id: "gd", label: "+/−" + per, title: "Goal differential: GF − GA", value: (d) => d.gd, format: diff, group: "Goals"},
  {id: "xgf", label: "xGF" + per, title: "Expected goals for", value: (d) => d.xgf, format: x, group: "Expected goals"},
  {id: "xga", label: "xGA" + per, title: "Expected goals against", value: (d) => d.xga, format: x, group: "Expected goals"},
  {id: "xgfp", label: "xGF%", title: "xGF / (xGF + xGA)", value: (d) => d.xgfp, format: fmt.pct, group: "Expected goals", hidden: !pct},
  {hidden: !pm, id: "xgd", label: "dxG" + per, title: "Expected goal differential: xGF − xGA", value: (d) => d.xgd, format: rates ? fmt.signed2 : fmt.signed1, group: "Expected goals"},
  {id: "sf", label: "SF" + per, title: "Shots on goal for", value: (d) => d.sf, format: n, group: "Shots on goal"},
  {id: "sa", label: "SA" + per, title: "Shots on goal against", value: (d) => d.sa, format: n, group: "Shots on goal"},
  {id: "sfp", label: "SF%", title: "SF / (SF + SA)", value: (d) => d.sfp, format: fmt.pct, group: "Shots on goal", hidden: !pct},
  {hidden: !pm, id: "sd", label: "dS" + per, title: "Shot differential: SF − SA (shots on goal)", value: (d) => d.sd, format: diff, group: "Shots on goal"},
  {id: "pp", label: "PP%", title: "Power-play goals / power-play opportunities", value: (d) => d.pp, format: fmt.pct, group: "Special teams"},
  {id: "pk", label: "PK%", title: "1 − power-play goals against / times shorthanded", value: (d) => d.pk, format: fmt.pct, group: "Special teams"},
  {id: "sh", label: "Sh%", title: "Shooting percentage: GF / SF", value: (d) => d.sh, format: fmt.pct, group: "PDO"},
  {id: "sv", label: "Sv%", title: "Save percentage: 1 − GA / SA", value: (d) => d.sv, format: fmt.sv, group: "PDO"},
  {id: "pdo", label: "PDO", title: "Sh% + Sv%", value: (d) => d.pdo, format: (v) => (100 * v).toFixed(1), group: "PDO"},
  {id: "pen", label: "PEN" + per, title: "Penalties taken", value: (d) => d.pen, format: n, group: "Penalties"},
  {id: "pend", label: "PEND" + per, title: "Penalties drawn (the opponent's penalties)", value: (d) => d.pend, format: n, group: "Penalties"},
  {id: "pendp", label: "PEND%", title: "Penalties drawn / (drawn + taken)", value: (d) => d.pendp, format: fmt.pct, group: "Penalties", hidden: !pct},
  {id: "pdiff", label: "dPEN" + per, title: "Penalty differential: drawn − taken", value: (d) => d.pdiff, format: diff, group: "Penalties", hidden: !pm},
  {id: "pim", label: "PIM" + per, title: "Penalty minutes", value: (d) => d.pim, format: n, group: "Penalties"}
];
```

```js
// Special teams (PP% / PK%) are whole-game stats: shown only with all situations
display(statTable(rows, columns.filter((c) => !c.group || (cats.includes(c.group) && (c.group !== "Special teams" || !sits))), {sort: sits ? (pct ? "xgfp" : pm ? "xgd" : "xgf") : regOnly ? "pts" : "winp", filename: `pwhl-teams-${scope.label}-${sit}`.replace(/\s+/g, "-").toLowerCase()}));
```

${dataNote(meta)}
