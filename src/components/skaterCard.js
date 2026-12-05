import * as Plot from "npm:@observablehq/plot";
import * as d3 from "npm:d3";
import {html} from "npm:htl";
import {seasonLabel, logoUrlLarge} from "./stats.js";

// Skater card (data: src/data/net-impact.csv, built by war/war.py): portrait, name,
// the chosen season's team (name, and its logo on the portrait), Net Impact in the top-right corner
// for the chosen season, its components as diverging
// bars (they add up to the total), and Net Impact across the player's seasons.
// Percentile mode shows each number as a percentile instead (plain bars from 0). In both
// modes color is the number's percentile on a bwr-style ramp (red at the 1st, white at
// the 50th, PWHL purple at the 99th); the page supplies the percentiles.

const COMPONENTS = [
  ["ni_off", "5v5 Off"], ["ni_def", "5v5 Def"], ["ni_pp", "PP"],
  ["ni_pk", "PK"], ["ni_fin", "Finishing"], ["ni_pen", "Penalties"]
];
const POS = "var(--accent)"; // trend line
const PWHL_PURPLE = "#350282"; // league primary, as --pwhl-purple in style.css
// palettes a card can use (p: 0 = worst / 1st percentile, 1 = best / 99th), with their
// trend-line color
// trim(f, lo, hi): only the lo-hi part of a color ramp (keeps its darkest ends off the dark background)
const trim = (f, lo, hi) => (p) => f(lo + (hi - lo) * p);
export const PALETTES = {
  // matplotlib's bwr (linear in RGB) with PWHL purple in place of blue: red low, white
  // middle, purple high; its 10-90% range
  pwhl: {color: trim(d3.piecewise(d3.interpolateRgb, ["#ff0000", "#ffffff", PWHL_PURPLE]), 0.1, 0.9), line: POS},
  // transgender pride flag: pink low, white middle, blue high
  trans: {color: d3.piecewise(d3.interpolateRgb, ["#f5a9b8", "#ffffff", "#5bcefa"]), line: "#5bcefa"}
};
const signed = (v) => (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(1);
const pctRound = (v) => Math.min(99, Math.max(1, Math.round(v))); // 1st to 99th
const ordinal = (v) => {
  const n = pctRound(v);
  return n + (n % 100 >= 11 && n % 100 <= 13 ? "th" : ({1: "st", 2: "nd", 3: "rd"}[n % 10] ?? "th"));
};

/** rows: every season row of one player (net-impact.csv); season: the chosen season_year;
 *  teamName: team_id -> full name; rank: (row, column) -> percentile 0-100 (colors);
 *  percentiles: show percentiles instead of Net Impact points; palette: a PALETTES key;
 *  shown: (row, column) -> whether a component gets a bar and value (e.g. enough PP / PK
 *  time; otherwise only the row's label shows). */
export function skaterCard({rows, season, teamName, rank, percentiles = false, palette = "pwhl",
                            shown = () => true, width = 640}) {
  const pal = PALETTES[palette] ?? PALETTES.pwhl;
  const pct = percentiles ? rank : null;
  const r = rows.find((d) => d.season_year === season);
  // charts fit inside the card: page width minus the card's side padding + border
  // (style.css .skater-card: 1.25rem each side, 0.75rem on phones up to 480px)
  const w = Math.min(width - (width <= 480 ? 26 : 42), 640);

  // the two modes differ in value, center, scale and labels only
  const m = pct
    ? {val: pct, mid: 50, fmt: ordinal, tick: (v) => String(v), ticks: [0, 25, 50, 75, 100], dom: () => [0, 100]}
    : {val: (row, c) => row[c], mid: 0, fmt: signed, tick: (v) => (v === 0 ? "0" : signed(v).replace(".0", "")),
       ticks: undefined, dom: (vals, floor) => { const e = Math.max(floor, ...vals.map(Math.abs)) * 1.25; return [-e, e]; }};
  const up = pct ? (v) => pctRound(v) >= 50 : (v) => v >= 0; // color follows the shown (rounded) number
  // color, in both modes: the percentile (as shown, 1st to 99th) on the palette
  const color = (p) => pal.color((pctRound(p) - 1) / 98);

  const comps = COMPONENTS.map(([id, label]) => ({label, value: m.val(r, id), p: rank(r, id), bar: shown(r, id)}));
  // Net Impact: bars diverge from 0. Percentiles: plain bars from 0 to the percentile.
  const base = pct ? 0 : m.mid;
  const right = (d) => pct || up(d.value); // label after the bar's end (left of it for negative bars)
  const bars = Plot.plot({
    width: w, height: 230, marginLeft: 80, marginRight: 30,
    x: {domain: m.dom(comps.map((d) => d.value), 2), label: null, grid: true, ticks: m.ticks, tickFormat: m.tick},
    y: {domain: comps.map((d) => d.label), label: null},
    marks: [
      Plot.barX(comps.filter((d) => d.bar), {x1: base, x2: "value", y: "label", fill: (d) => color(d.p)}),
      Plot.ruleX([base], {stroke: "currentColor"}),
      // value labels just past each bar's end (textAnchor can't vary per bar, so two marks)
      Plot.text(comps.filter((d) => d.bar && right(d)), {x: "value", y: "label", text: (d) => m.fmt(d.value),
                                      fill: "currentColor", textAnchor: "start", dx: 5}),
      Plot.text(comps.filter((d) => d.bar && !right(d)), {x: "value", y: "label", text: (d) => m.fmt(d.value),
                                                 fill: "currentColor", textAnchor: "end", dx: -5})
    ]
  });

  const seasons = rows.map((d) => ({season: seasonLabel(d.season_year), year: d.season_year, v: m.val(d, "net_impact"),
                                    p: rank(d, "net_impact")}))
    .sort((a, b) => a.year - b.year);
  const trend = Plot.plot({
    width: w, height: 170, marginLeft: 40, marginRight: 20,
    x: {domain: seasons.map((d) => d.season), label: null, padding: 0.4},
    y: {domain: pct ? [0, 100] : m.dom(seasons.map((d) => d.v), 5).map((v) => v / 1.25 * 1.2), label: null, grid: true,
        ticks: m.ticks, tickFormat: m.tick},
    marks: [
      Plot.ruleY([m.mid], {stroke: "currentColor", strokeOpacity: 0.5}),
      Plot.line(seasons, {x: "season", y: "v", stroke: pal.line, strokeWidth: 2}),
      Plot.dot(seasons, {x: "season", y: "v", r: (d) => (d.year === season ? 6 : 4), fill: (d) => color(d.p),
                         stroke: (d) => (d.year === season ? "currentColor" : "none"), strokeWidth: 1.5}),
      Plot.text(seasons, {x: "season", y: "v", text: (d) => m.fmt(d.v), dy: -14, fill: "currentColor"})
    ]
  });

  const total = m.val(r, "net_impact");
  const toi = Math.round(r.toi_s / 60);
  return html`<div class="skater-card">
    <div class="skater-card-head">
      <div class="skater-photo">
        <img class="skater-portrait" src=${r.image_url ?? ""} alt="" onerror=${(e) => e.target.remove()}>
        <!-- logo of the team in the chosen season, on the portrait's bottom-right -->
        <img class="skater-logo" src=${logoUrlLarge(r.team_id)} alt=${teamName.get(r.team_id) ?? r.team}
             onerror=${(e) => e.target.remove()}>
      </div>
      <div class="skater-id">
        <h1>${r.player}</h1>
        <div class="skater-meta">${r.pos === "D" ? "Defense" : "Forward"}<span class="skater-sep"> · </span><span
          class="skater-team">${teamName.get(r.team_id) ?? r.team}</span></div>
      </div>
      <!-- Net Impact in the top-right corner -->
      <div class="skater-ni">
        <span class="skater-ni-label">Net Impact${pct ? " percentile" : ""} · ${seasonLabel(season)}</span>
        <span class="skater-ni-value" style=${`color: ${color(rank(r, "net_impact"))}`}>${m.fmt(total)}</span>
        <span class="skater-ni-toi">${toi.toLocaleString("en-US")} min TOI</span>
      </div>
    </div>
    <h2>Components</h2>
    ${bars}
    <h2>By season</h2>
    ${trend}
  </div>`;
}
