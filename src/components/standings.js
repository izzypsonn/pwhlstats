import * as d3 from "npm:d3";
import {teamCell} from "./stats.js";

/** Homepage standings: the latest regular season in the schedule (data/games.csv),
 *  every team on its schedule, from its final games. Points 3 / 2 / 1 / 0 (regulation
 *  win, OT or shootout win, OT or shootout loss, regulation loss). Order follows the
 *  PTS sort on the Teams page (src/teams.md): points, PTS%, regulation wins, regulation
 *  + OT wins, wins, head-to-head PTS%, goal differential, goals for, then name, each
 *  step only among the teams still tied. In seasons with conferences, a League /
 *  Conference switch shows one table or one per conference. A Gold Plan tab (the race
 *  among eliminated teams, from teamGold = data/stats/team_gold.csv) appears once a team
 *  has Gold Plan points. Styled by .standings in style.css. */
export function standings(games, teamGold = []) {
  const season = d3.greatest(games.filter((g) => g.season_type === "regular"), (g) => g.season_id)?.season_id;
  const sg = games.filter((g) => g.season_id === season);
  const final = sg.filter((g) => g.final);

  // one row per team-game
  const tg = final.flatMap((g) => {
    const extra = g.overtime > 0 || g.shootout > 0;
    const side = (home) => {
      let gf = home ? g.home_goals : g.visiting_goals, ga = home ? g.visiting_goals : g.home_goals;
      const win = gf > ga;
      // a shootout winner's score counts the shootout as one goal; goal totals leave it out
      if (g.shootout > 0) win ? gf-- : ga--;
      return {game_id: g.game_id, date: g.game_datetime, home, team_id: home ? g.home_team_id : g.visiting_team_id,
              win, extra, so: g.shootout > 0, gf, ga, pts: win ? (extra ? 2 : 3) : (extra ? 1 : 0)};
    };
    return [side(true), side(false)];
  });

  const teams = new Map();
  for (const g of sg) {
    teams.set(g.home_team_id, {team_id: g.home_team_id, name: g.home_name, abbr: g.home, conf: g.home_conf});
    teams.set(g.visiting_team_id, {team_id: g.visiting_team_id, name: g.visitor_name, abbr: g.visitor, conf: g.visitor_conf});
  }
  const byTeam = d3.group(tg, (d) => d.team_id);
  const rows = [...teams.values()].map((t) => {
    const r = byTeam.get(t.team_id) ?? [];
    const gp = r.length, pts = d3.sum(r, (d) => d.pts);
    return {...t, gp, pts, ptsp: gp ? pts / (3 * gp) : NaN,
      w: r.filter((d) => d.win && !d.extra).length,
      otw: r.filter((d) => d.win && d.extra).length,
      otl: r.filter((d) => !d.win && d.extra).length,
      l: r.filter((d) => !d.win && !d.extra).length,
      row: r.filter((d) => d.win && !d.so).length,
      wins: r.filter((d) => d.win).length,
      gd: d3.sum(r, (d) => d.gf - d.ga), gf: d3.sum(r, (d) => d.gf)};
  });

  // head-to-head PTS% among the tied teams; two teams with an uneven number of home
  // games: the first game in the city with the extra game is left out (as src/teams.md)
  const byGame = [...d3.group(tg, (d) => d.game_id).values()];
  function h2h(ids) {
    const tied = new Set(ids);
    let gms = byGame.filter((g) => tied.has(g[0].team_id) && tied.has(g[1].team_id));
    if (ids.length === 2) {
      const hosted = (id) => gms.filter((g) => g.some((d) => d.team_id === id && d.home));
      const [h0, h1] = ids.map(hosted);
      if (h0.length !== h1.length) {
        const extra = (h0.length > h1.length ? h0 : h1)
          .sort((x, y) => String(x[0].date).localeCompare(String(y[0].date)) || x[0].game_id - y[0].game_id)[0];
        gms = gms.filter((g) => g !== extra);
      }
    }
    const out = new Map();
    for (const id of ids) {
      const mine = gms.flatMap((g) => g.filter((d) => d.team_id === id));
      out.set(id, mine.length ? d3.sum(mine, (d) => d.pts) / (3 * mine.length) : NaN);
    }
    return out;
  }
  const TIEBREAKS = [(d) => d.pts, (d) => d.ptsp, (d) => d.w, (d) => d.row, (d) => d.wins, "h2h", (d) => d.gd, (d) => d.gf];
  function order(group, step = 0) {
    if (group.length < 2 || step === TIEBREAKS.length) return d3.sort(group, (d) => d.name);
    let get = TIEBREAKS[step];
    if (get === "h2h") {
      const m = h2h(group.map((d) => d.team_id));
      get = (d) => m.get(d.team_id);
    }
    const key = (d) => (Number.isFinite(get(d)) ? get(d) : -Infinity);
    return d3.groups(group, key).sort((a, b) => b[0] - a[0]).flatMap(([, g]) => order(g, step + 1));
  }

  // conferences (the feed's division is "PWHL" for every team before 2026-27)
  const confs = d3.sort(new Set(rows.map((d) => d.conf).filter((c) => c && c !== "PWHL")));
  const scopeOf = confs.length > 1 ? (d) => d.conf : () => "league"; // playoff race: conference, else league

  // clinch / elimination status: z (first in league) > y (first in conference) >
  // x (playoff spot) > e (eliminated). During the season these are on points only,
  // and finishing level on points counts as not clinched / still alive (as the Gold
  // Plan elimination in stats/tables.py); once every game is final, the order above.
  const remaining = sg.filter((g) => !g.final).map((g) => [g.home_team_id, g.visiting_team_id]);
  const pts = new Map(rows.map((d) => [d.team_id, d.pts]));
  for (const d of rows) d.status = null;
  for (const group of d3.group(rows, scopeOf).values()) {
    const ids = group.map((d) => d.team_id);
    const ranked = order(group);
    for (const d of group) {
      const top = remaining.length ? clinched(d.team_id, ids, pts, remaining, PLAYOFF_SPOTS) : ranked.indexOf(d) < PLAYOFF_SPOTS;
      const out = remaining.length ? eliminated(d.team_id, ids, pts, remaining, PLAYOFF_SPOTS) : !top;
      const first = confs.length > 1 && (remaining.length ? clinched(d.team_id, ids, pts, remaining, 1) : ranked[0] === d);
      d.status = first ? "y" : top ? "x" : out ? "e" : null;
    }
  }
  const leader = order(rows)[0];
  for (const d of rows) {
    if (remaining.length ? clinched(d.team_id, rows.map((r) => r.team_id), pts, remaining, 1) : d === leader && rows.some((r) => r.gp)) d.status = "z";
  }
  if (!rows.some((d) => d.gp)) for (const d of rows) d.status = null; // nothing decided before the first game

  const signed = (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v);
  const cols = [
    ["GP", "Games played", (d) => d.gp],
    ["PTS", "Points: 3 per regulation win, 2 per overtime win, 1 per overtime loss", (d) => d.pts],
    ["W", "Regulation wins", (d) => d.w],
    ["OTW", "Overtime wins", (d) => d.otw],
    ["OTL", "Overtime losses", (d) => d.otl],
    ["L", "Regulation losses", (d) => d.l],
    [["+/−", "±"], "Goal differential: GF − GA", (d) => signed(d.gd)] // "±" on phones
  ];
  // one table; in conference view the team column's header names the conference and
  // a line marks the playoff cut
  function table(group, teamLabel, line) {
    const ranked = order(group);
    return makeTable(teamLabel, cols, ranked, (tr, d, i) => {
      if (line && i === PLAYOFF_SPOTS - 1 && group.length > PLAYOFF_SPOTS) tr.className = "playoff-line";
    });
  }

  // Gold Plan race (stats/tables.py gold_race): every eliminated team, ranked as the
  // league does (points after elimination, then regulation wins, then OT / shootout
  // wins); a team with no games after elimination ("—*", the league's "n/a") last
  const info = new Map(rows.map((d) => [d.team_id, d]));
  const race = teamGold.filter((d) => d.season_id === season && d.gold === 1 && info.has(d.team_id))
    .map((g) => ({...info.get(g.team_id), g}));
  const raceOrder = d3.sort(race, (d) => d.g.gold_gp ? 0 : 1, (d) => -d.g.gold_pts, (d) => -d.g.gold_w, (d) => -d.g.gold_otw, (d) => d.name);
  const fmtDate = (e) => (e instanceof Date ? e : new Date(`${e}T00:00:00Z`))
    .toLocaleDateString("en-US", {month: "short", day: "numeric", timeZone: "UTC"});
  const goldCols = [
    ["GP", "Games played after elimination", (d) => d.g.gold_gp ?? 0],
    ["PTS", "Gold Plan points: points earned after elimination", (d) => goldCell(d.g)],
    ["W", "Regulation wins after elimination", (d) => d.g.gold_w ?? 0],
    ["OTW", "Overtime wins after elimination", (d) => d.g.gold_otw ?? 0],
    ["OTL", "Overtime losses after elimination", (d) => d.g.gold_otl ?? 0],
    ["L", "Regulation losses after elimination", (d) => d.g.gold_l ?? 0],
    ["Elim.", "Date eliminated", (d) => fmtDate(d.g.elim_date)]
  ];
  // the Gold Plan tab appears once a team has Gold Plan points
  const hasGold = race.some((d) => d.g.gold_pts > 0);

  // key: only the prefixes in use
  const used = new Set(rows.map((d) => d.status).filter(Boolean));
  const key = document.createElement("p");
  key.className = "standings-key";
  key.textContent = ["z", "y", "x", "e"].filter((k) => used.has(k)).map((k) => `${k} – ${KEY[k]}`).join(" · ");

  // Conference (seasons with conferences) / League / Gold Plan (once a team has
  // Gold Plan points) switch, shown when there's more than one view
  const views = [...(confs.length > 1 ? [["conference", "Conference"]] : []), ["league", "League"],
                 ...(hasGold ? [["gold", "Gold Plan"]] : [])];
  const root = document.createElement("div");
  const tables = document.createElement("div");
  tables.className = "standings-tables";
  const show = (view) => {
    tables.replaceChildren(...(view === "gold" ? [makeTable("Team", goldCols, raceOrder)]
      : view === "conference" ? confs.map((c) => table(rows.filter((d) => d.conf === c), c, true))
      : [table(rows, "Team", false)]));
    key.hidden = view === "gold" || !used.size;
    for (const b of switcher?.children ?? []) b.setAttribute("aria-pressed", b.dataset.view === view);
  };
  let switcher = null;
  if (views.length > 1) {
    switcher = root.appendChild(document.createElement("div"));
    switcher.className = "standings-switch";
    switcher.setAttribute("role", "group");
    switcher.setAttribute("aria-label", "Standings view");
    for (const [view, label] of views) {
      const b = switcher.appendChild(document.createElement("button"));
      b.type = "button";
      b.dataset.view = view;
      b.textContent = label;
      b.onclick = () => show(view);
    }
  }
  root.append(tables, key);
  show(views[0][0]); // Conference when the season has conferences, else League
  return root;
}

/** A standings table: rank, team (with its clinch prefix, if any), then cols
 *  ([label, title, value]); style(tr, d, i) may mark a row. */
function makeTable(teamLabel, cols, ranked, style) {
  const table = document.createElement("table");
  table.className = "standings";
  const head = table.createTHead().insertRow();
  for (const [label, title] of [["", ""], [teamLabel, ""], ...cols]) {
    const th = head.appendChild(document.createElement("th"));
    if (Array.isArray(label)) { // [wide-screen label, phone label] (.label-full / .label-short in style.css)
      const [full, short] = label;
      th.append(Object.assign(document.createElement("span"), {className: "label-full", textContent: full}),
                Object.assign(document.createElement("span"), {className: "label-short", textContent: short}));
    } else th.textContent = label;
    if (title) th.title = title;
  }
  const body = table.createTBody();
  ranked.forEach((d, i) => {
    const tr = body.insertRow();
    style?.(tr, d, i);
    tr.insertCell().textContent = i + 1;
    const cell = teamCell([d.team_id], d.name, d.abbr);
    if (d.status && !d.g) { // no prefixes in the Gold Plan table
      const tag = document.createElement("span");
      tag.className = "clinch";
      tag.textContent = `${d.status}-`;
      tag.title = KEY[d.status];
      const logo = cell.querySelector("img");
      logo ? logo.after(tag) : cell.prepend(tag);
    }
    tr.insertCell().append(cell);
    for (const [, , get] of cols) tr.insertCell().append(get(d));
  });
  return table;
}

/** Gold Plan points cell, as the GOLD cell on the Teams page (src/teams.md goldCell):
 *  points after elimination, or —* for a team eliminated with no games left (the
 *  league's "n/a"). Hover: elimination date and record after it. */
function goldCell(g) {
  const span = document.createElement("span");
  const e = g.elim_date;
  const date = (e instanceof Date ? e : new Date(`${e}T00:00:00Z`))
    .toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric", timeZone: "UTC"});
  if (!g.gold_gp) {
    span.textContent = "—";
    span.className = "muted gold-none";
    span.appendChild(document.createElement("sup")).textContent = "*";
    span.title = `Eliminated ${date}, with no games left`;
  } else {
    span.textContent = g.gold_pts;
    span.title = `Eliminated ${date}. ${g.gold_w}-${g.gold_otw}-${g.gold_otl}-${g.gold_l}`;
  }
  return span;
}

const PLAYOFF_SPOTS = 4; // playoff teams per conference (2026-27 on), per league before that
const KEY = {z: "Clinched league", y: "Clinched conference", x: "Clinched playoffs", e: "Eliminated"};

/** Edmonds-Karp max flow on a Map-of-Maps capacity graph (changed in place). */
function maxFlow(cap, s, t) {
  const adj = (u) => cap.get(u) ?? cap.set(u, new Map()).get(u);
  let flow = 0;
  for (;;) {
    const parent = new Map([[s, null]]), queue = [s];
    for (let q = 0; q < queue.length; q++) {
      const u = queue[q];
      for (const [v, c] of adj(u)) if (c > 0 && !parent.has(v)) { parent.set(v, u); queue.push(v); }
    }
    if (!parent.has(t)) return flow;
    let b = Infinity;
    for (let v = t; parent.get(v) != null; v = parent.get(v)) b = Math.min(b, adj(parent.get(v)).get(v));
    for (let v = t; parent.get(v) != null; v = parent.get(v)) {
      const u = parent.get(v);
      adj(u).set(v, adj(u).get(v) - b);
      adj(v).set(u, (adj(v).get(u) ?? 0) + b);
    }
    flow += b;
  }
}

/** Can the games be played so each team in need gets at least need[team] more points?
 *  A game hands out exactly 3 points, split 3-0, 2-1, 1-2, or 0-3; a team not in need
 *  never needs any, so its opponent may take all 3. */
function canReach(games, need) {
  const cap = new Map(), set = (u, v, c) => (cap.get(u) ?? cap.set(u, new Map()).get(u)).set(v, c);
  let total = 0;
  games.forEach(([a, b], i) => {
    const to = [a, b].filter((t) => need.has(t));
    if (!to.length) return;
    set("s", `g${i}`, 3);
    for (const t of to) set(`g${i}`, `t${t}`, 3);
  });
  for (const [t, n] of need) { set(`t${t}`, "t", n); total += n; }
  return maxFlow(cap, "s", "t") >= total;
}

/** Can the games be played so no team in room gains more than room[team] points
 *  (teams not in room may take any number)? */
function canFit(games, room) {
  if ([...room.values()].some((r) => r < 0)) return false;
  const cap = new Map(), set = (u, v, c) => (cap.get(u) ?? cap.set(u, new Map()).get(u)).set(v, c);
  let total = 0;
  games.forEach(([a, b], i) => {
    if (!room.has(a) || !room.has(b)) return; // a team outside room can take all 3
    set("s", `g${i}`, 3);
    set(`g${i}`, `t${a}`, 3);
    set(`g${i}`, `t${b}`, 3);
    total += 3;
  });
  for (const [t, r] of room) set(`t${t}`, "t", r);
  return maxFlow(cap, "s", "t") >= total;
}

function* combos(arr, k, start = 0, pick = []) {
  if (pick.length === k) { yield pick; return; }
  for (let i = start; i < arr.length; i++) yield* combos(arr, k, i + 1, [...pick, arr[i]]);
}

/** True if team i is sure to finish in the top `spots` of the teams `ids` on points:
 *  even losing every remaining game in regulation, no `spots` other teams can all
 *  reach its points (finishing level counts as not clinched). */
function clinched(i, ids, pts, remaining, spots) {
  const floor = pts.get(i);
  const others = ids.filter((j) => j !== i);
  if (others.length < spots) return true;
  const left = (j) => remaining.filter((g) => g.includes(j)).length;
  const could = others.filter((j) => pts.get(j) + 3 * left(j) >= floor);
  if (could.length < spots) return true;
  // team i loses all its games: its opponents in them may take all 3 points
  for (const set of combos(could, spots)) {
    if (canReach(remaining, new Map(set.map((j) => [j, Math.max(0, floor - pts.get(j))])))) return false;
  }
  return true;
}

/** True if team i can no longer finish in the top `spots` of the teams `ids` on points,
 *  even winning every remaining game in regulation with every other game going its way
 *  (finishing level counts as alive). As _eliminated in stats/tables.py, within ids. */
function eliminated(i, ids, pts, remaining, spots) {
  const best = pts.get(i) + 3 * remaining.filter((g) => g.includes(i)).length;
  const others = ids.filter((j) => j !== i);
  const games = remaining.filter((g) => !g.includes(i));
  const left = (j) => games.filter((g) => g.includes(j)).length;
  const above = others.filter((j) => pts.get(j) > best);
  if (above.length >= spots) return true;
  const could = others.filter((j) => !above.includes(j) && pts.get(j) + 3 * left(j) > best);
  if (above.length + could.length <= spots - 1) return false;
  // alive if some spots - 1 teams (incl. those already above) can be let past while
  // every other team in ids stays at or below best
  for (const extra of combos(could, spots - 1 - above.length)) {
    const free = new Set([...above, ...extra]);
    if (canFit(games, new Map(others.filter((j) => !free.has(j)).map((j) => [j, best - pts.get(j)])))) return false;
  }
  return true;
}
