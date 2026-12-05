import * as d3 from "npm:d3";
import {html, svg} from "npm:htl";
import {seasonLabel, logoUrlLarge} from "./stats.js";
import {PALETTES} from "./skaterCard.js";

// Goalie card (data: src/data/goalie-cards.json, built by stats/goalie_cards.py): portrait,
// name, the season's team, the stat (GSAx/60 or dSv%) in the top-right corner, and the stat by
// shot location on the offensive zone, end boards to the blue line (net at the bottom, as war-on-ice's shot-location map). Each region's color
// is its percentile among the season's card goalies on the skater cards' palette (red low,
// white middle, PWHL purple high); percentile mode shows the percentiles as the numbers.
// Regions where the goalie faced too few shots are gray with no value. Units in the map
// are feet: lat sideways (+ = the shooter's left, drawn on the right), d out from the goal line.

const W = 42.5, BLUE = 64, END = -11, CORNER = 28; // blue line's inner edge 64 ft out
const TOP = BLUE - 0.5; // the map stops just short of the blue line
const RED = "#d62020";
const sx = (lat) => lat, sy = (d) => TOP - d; // SVG coordinates

// region outlines, [lat, d] (stats/goalie_cards.py region), shooter's right (R) mirrored to L
const R = (pts) => pts.map(([x, y]) => [-x, y]);
const SHAPES = {
  "C-Point": [[-9, 35], [9, 35], [9, BLUE], [-9, BLUE]],
  "L-Point": [[9, 35], [W, 35], [W, BLUE], [9, BLUE]],
  HighSlot: [[-9, 20], [9, 20], [9, 35], [-9, 35]],
  "L-2": [[9, 20], [22, 20], [22, 35], [9, 35]],
  "L-1": [[22, 20], [W, 20], [W, 35], [22, 35]],
  Slot: [[-9, 9], [9, 9], [9, 20], [-9, 20]],
  LowSlot: [[-4, 0], [4, 0], [9, 9], [-9, 9]],
  "L-Slot": [[4, 0], [22, 20], [9, 20], [9, 9]],
  "L-Low": [[4, 0], [W, 0], [W, 20], [22, 20]]
};
for (const k of Object.keys(SHAPES)) if (k.startsWith("L-")) SHAPES[`R-${k.slice(2)}`] = R(SHAPES[k]);
// where each region's numbers go [lat, d]
const LABEL = {
  "C-Point": [0, 49.5], "L-Point": [25.75, 49.5], HighSlot: [0, 27.5], "L-2": [15.5, 27.5], "L-1": [32.25, 27.5],
  Slot: [0, 14.5], LowSlot: [0, 5], "L-Slot": [13.3, 16.8], "L-Low": [30, 9]
};
for (const k of Object.keys(LABEL)) if (k.startsWith("L-")) LABEL[`R-${k.slice(2)}`] = [-LABEL[k][0], LABEL[k][1]];

const sign = (v) => (v >= 0 ? "+" : "−");
// the card's stats: key in goalie-cards.json and format, as on the Goalies page: dSv% (stored in
// percentage points, +2.49 -> "+2.49"); GSAx/60 (+0.525)
export const STATS = {
  "GSAx/60": {key: "gsax60", fmt: (v) => sign(v) + Math.abs(v).toFixed(3)},
  "dSv%": {key: "dsv", fmt: (v) => sign(v) + Math.abs(v).toFixed(2)}
};
const pctRound = (v) => Math.min(99, Math.max(1, Math.round(v))); // 1st to 99th
const ordinal = (v) => {
  const n = pctRound(v);
  return n + (n % 100 >= 11 && n % 100 <= 13 ? "th" : ({1: "st", 2: "nd", 3: "rd"}[n % 10] ?? "th"));
};
const points = (pts) => pts.map(([x, y]) => `${sx(x)},${sy(y)}`).join(" ");

/** The map's ice (end boards to just short of the blue line) as SVG paths: rounded corners
 *  (28 ft radius) at the end boards, 11 ft behind the goal line. Behind the goal line is plain
 *  ice (no data). */
const BEND = END + CORNER; // where the corner curve starts
const arc = (x, y) => `A${CORNER},${CORNER} 0 0 1 ${x},${y}`;
const RINK = `M${-W},${sy(TOP)} L${W},${sy(TOP)} L${W},${sy(BEND)} ${arc(W - CORNER, sy(END))} ` +
  `L${-W + CORNER},${sy(END)} ${arc(-W, sy(BEND))} Z`;
const BOARDS = `M${W},${sy(TOP)} L${W},${sy(BEND)} ${arc(W - CORNER, sy(END))} ` +
  `L${-W + CORNER},${sy(END)} ${arc(-W, sy(BEND))} L${-W},${sy(TOP)}`;

function rink({regions, order, stat, pct, color}) {
  const id = `gc-${Math.random().toString(36).slice(2, 9)}`;
  const t = 2 / 12; // line width (2 in)
  const fills = order.map((k) => {
    const c = regions[k], has = c?.[stat.key] != null;
    const fill = has ? color(c[`${stat.key}_pct`]) : "#dcdcdc"; // too few shots: light gray, no value
    const dark = has && d3.lab(fill).l < 55;
    const [lx, ly] = LABEL[k];
    const value = has ? (pct ? ordinal(c[`${stat.key}_pct`]) : stat.fmt(c[stat.key])) : "–";
    const small = k.endsWith("-Slot"); // the narrow wedges
    return {k, fill, ink: dark ? "#ffffff" : has ? "#111111" : "#555555", x: sx(lx), y: sy(ly), value,
            n: c?.n ?? 0, size: small ? 3.1 : 4.2,
            nSize: small ? 1.5 : k === "LowSlot" ? 2 : 2.52}; // shot counts: smaller in the tight regions
  });
  const circles = [-22, 22].map((lat) => svg`
    <circle cx=${lat} cy=${sy(20)} r="15" fill="none" stroke=${RED} stroke-width=${t} />
    <circle cx=${lat} cy=${sy(20)} r="1" fill=${RED} />
    ${[-2.875, 2.875].flatMap((dd) => [-1, 1].map((s) => svg`<line y1=${sy(20 + dd)} y2=${sy(20 + dd)}
      x1=${lat + 14.9 * s} x2=${lat + 17 * s} stroke=${RED} stroke-width=${t} />`))}`);
  const front = Math.sqrt(36 - 16); // crease: 6 ft arc between the 4 ft side lines
  return svg`<svg class="goalie-rink" viewBox="${-W - 0.5} ${sy(TOP) - 0.5} ${2 * W + 1} ${TOP - END + 1}">
    <clipPath id=${id}><path d=${RINK} /></clipPath>
    <g clip-path="url(#${id})">
      <path d=${RINK} fill="#ffffff" />
      ${fills.map((f) => svg`<polygon points=${points(SHAPES[f.k])} style=${`fill: ${f.fill}`} />`)}
      <g opacity="0.55"><!-- markings, faint so the numbers stay readable -->
      ${circles}
      <path d=${`M-4,${sy(0)} L-4,${sy(front)} A6,6 0 0 1 4,${sy(front)} L4,${sy(0)}`}
        fill="none" stroke=${RED} stroke-width=${t} />
      </g>
      <!-- region outlines, over the rink markings -->
      ${fills.map((f) => svg`<polygon points=${points(SHAPES[f.k])} fill="none" style="stroke: var(--panel-background)"
        stroke-width="0.3" stroke-linejoin="round" pointer-events="none" />`)}
    </g>
    <path d=${BOARDS} fill="none" stroke="currentColor" stroke-width="0.5" />
    ${fills.map((f) => svg`<g text-anchor="middle" style=${`fill: ${f.ink}; pointer-events: none`}>
      <text x=${f.x} y=${f.y} font-size=${f.size} font-weight="600" style="font-family: var(--condensed)">${f.value}</text>
      <text x=${f.x} y=${f.y + f.size * 0.85} font-size=${f.nSize} fill-opacity="0.8">${f.n} shots</text>
    </g>`)}
  </svg>`;
}

/** card: one goalie-season (goalie-cards.json); order: region names; teamName: team_id ->
 *  full name; stat: a STATS key; percentiles: show percentiles instead of the stat; palette: a
 *  skaterCard.js PALETTES key. team / logo: the team's name and logo URL, in place of the
 *  PWHL ones from card.team_id (NCAA cards); classYear: e.g. "Senior", after "Goalie" (NCAA). */
export function goalieCard({card, order, teamName, stat: statName = "GSAx/60", percentiles = false, palette = "pwhl",
                            team: teamOverride, logo, classYear}) {
  const stat = STATS[statName] ?? STATS["GSAx/60"];
  const pctOf = card[`${stat.key}_pct`];
  const pal = PALETTES[palette] ?? PALETTES.pwhl;
  const color = (p) => pal.color((pctRound(p) - 1) / 98);
  const team = teamOverride ?? teamName?.get(card.team_id) ?? "";
  return html`<div class="skater-card goalie-card">
    <div class="skater-card-head">
      <div class=${card.image_url ? "skater-photo" : "skater-photo logo-only"}><!-- no portrait (NCAA): the logo in its place -->
        ${card.image_url ? html`<img class="skater-portrait" src=${card.image_url} alt="" onerror=${(e) => e.target.remove()}>` : ""}
        <img class="skater-logo" src=${logo ?? logoUrlLarge(card.team_id)} alt=${team} onerror=${(e) => e.target.remove()}>
      </div>
      <div class="skater-id">
        <h1>${card.player}</h1>
        <div class="skater-meta">Goalie${classYear ? ` · ${classYear}` : ""}<span class="skater-sep"> · </span><span class="skater-team">${team}</span></div>
      </div>
      <div class="skater-ni">
        <span class="skater-ni-label">${statName}${percentiles ? " percentile" : ""} · ${seasonLabel(card.season_year)}</span>
        <span class="skater-ni-value" style=${`color: ${color(pctOf)}`}>${percentiles ? ordinal(pctOf) : stat.fmt(card[stat.key])}</span>
        <span class="skater-ni-toi">${Math.round(card.toi_s / 60).toLocaleString("en-US")} min · ${card.sa.toLocaleString("en-US")} shots faced</span>
      </div>
    </div>
    <h2>${statName} by shot location</h2>
    ${rink({regions: card.regions, order, stat, pct: percentiles, color})}
  </div>`;
}
