import * as d3 from "npm:d3";

// Team card figure (data: stats/cards.py), drawn to look like the shotmap notebook's
// matplotlib figure (title and credit line left to the page): white ice, hockey_rink NHLRink-style markings, the team logo
// in the center circle, filled contours at 25 levels with extended ends, and a
// vertical color bar per panel. Units in the SVGs are feet, center ice at 0,0,
// +y up (SVG y = -y); the defensive zone (shots against) is the offensive-zone
// grid turned 180 degrees, as the notebook's (-x, -y).

const L = 100, W = 42.5, CORNER = 28;
const RED = "#ff0000", BLUE = "#0000ff", BOARDS = "currentColor"; // boards: the page text color
const FONT = `"DejaVu Sans", "Bitstream Vera Sans", Verdana, Geneva, sans-serif`; // matplotlib's default
// 24 levels = 23 bands, so the middle band (around 0) is the colormap's white
// midpoint (the notebook had 25 levels, which put 0 on a band edge)
const LEVELS = 24;

// colormaps (matplotlib, linear in RGB between stops): bwr, the notebook's
// special-teams gradient, RdGy_r
const linear = (stops) => d3.piecewise(d3.interpolateRgb, stops);
const CMAPS = {
  ev: linear(["#0000ff", "#ffffff", "#ff0000"]),
  st: linear(["#7a00ff", "#ffffff", "#ff1991"]),
  fin: linear(["#1a1a1a", "#4d4d4d", "#878787", "#bababa", "#e0e0e0", "#ffffff",
    "#fddbc7", "#f4a582", "#d6604d", "#b2182b", "#67001f"])
};
// font sizes: matplotlib points -> feet, measured off the notebook's figure
const PT = 0.205;

/** Level edges and band colors: band k (between level k and k + 1) and the two
 *  extensions (below the first level, above the last) take the map's ends. */
function bands(scale, max) {
  const levels = d3.range(LEVELS).map((k) => -max + (2 * max * k) / (LEVELS - 1));
  const n = LEVELS - 1;
  const cmap = CMAPS[scale];
  return {levels, below: cmap(0), above: cmap(1), colors: d3.range(n).map((k) => cmap((k + 0.5) / n))};
}

/** The rink markings over the heatmap (NHLRink with the notebook's options: red
 *  line broken by the center circle, no center dot, referee circle, nets or
 *  trapezoid, unfilled creases). */
function markings(g, clipId) {
  const line = (x1, y1, x2, y2, stroke, w) => g.append("line").attr("x1", x1).attr("y1", y1).attr("x2", x2)
    .attr("y2", y2).attr("stroke", stroke).attr("stroke-width", w);
  const thin = 2 / 12;
  for (const s of [-1, 1]) {
    // goal line, blue line, crease
    line(89 * s, -W, 89 * s, W, RED, thin).attr("clip-path", `url(#${clipId})`);
    g.append("rect").attr("x", s > 0 ? 25 : -26).attr("y", -W).attr("width", 1).attr("height", 2 * W).attr("fill", BLUE);
    const cx = 89 * s, front = Math.sqrt(36 - 16);
    g.append("path").attr("fill", "none").attr("stroke", RED).attr("stroke-width", thin)
      .attr("d", `M${cx},-4 L${cx - front * s},-4 A6,6 0 0 ${s > 0 ? 0 : 1} ${cx - front * s},4 L${cx},4`);
    for (const y of [-22, 22]) {
      // end-zone faceoff circle with hash marks and the L marks around the dot
      const fx = 69 * s;
      g.append("circle").attr("cx", fx).attr("cy", y).attr("r", 15).attr("fill", "none").attr("stroke", RED)
        .attr("stroke-width", thin);
      for (const dx of [-2.875, 2.875]) for (const sy of [-1, 1]) line(fx + dx, y + 14.9 * sy, fx + dx, y + 17 * sy, RED, thin);
      for (const sx of [-1, 1]) for (const sy of [-1, 1]) {
        line(fx + 2 * sx, y + 0.75 * sy, fx + 6 * sx, y + 0.75 * sy, RED, thin);
        line(fx + 2 * sx, y + 0.75 * sy, fx + 2 * sx, y + 3.75 * sy, RED, thin);
      }
      g.append("circle").attr("cx", fx).attr("cy", y).attr("r", 1).attr("fill", RED);
      g.append("circle").attr("cx", 20 * s).attr("cy", y).attr("r", 1).attr("fill", RED); // neutral-zone dot
    }
  }
  // red line, broken by the center circle
  const r = 15 + 1 / 12;
  g.append("rect").attr("x", -0.5).attr("y", -W).attr("width", 1).attr("height", W - r).attr("fill", RED)
    .attr("clip-path", `url(#${clipId})`);
  g.append("rect").attr("x", -0.5).attr("y", r).attr("width", 1).attr("height", W - r).attr("fill", RED)
    .attr("clip-path", `url(#${clipId})`);
  g.append("circle").attr("r", 15).attr("fill", "none").attr("stroke", BLUE).attr("stroke-width", thin);
}

/** One panel: rink + heatmap + stats in the neutral zone + color bar on the right.
 *  vertical: the phone layout (style.css shows one or the other): the rink turned so
 *  offense is at the top, direction labels above and below it, the stats in the neutral
 *  zone on either side of the center circle, the color bar across the bottom. Text and
 *  the logo stay upright. */
function panel({grid, left, right, scale, max, store, logo, title, leftText, rightText, note, barLabel, tickDigits,
                def = "defense", off = "offense", vertical = false}) {
  const id = `rink-${Math.random().toString(36).slice(2, 9)}`;
  const {levels, below, above, colors} = bands(scale, max);
  const contours = d3.contours().size([grid.nx, grid.ny]).thresholds(levels);
  const svg = d3.create("svg").attr("class", vertical ? "card-panel-svg-v" : "card-panel-svg")
    .attr("viewBox", vertical ? [-47, -117, 94, 247] : [-103, -53, 240, 115]);
  svg.append("text").attr("y", vertical ? -111 : -47).attr("text-anchor", "middle").attr("dominant-baseline", "middle")
    .attr("font-size", 20 * PT).attr("fill", "currentColor").text(title);

  // the rink (ice, heatmap, markings, boards) in its own group: turned a quarter turn
  // counterclockwise when vertical, so +x (offense) points up
  const rink = svg.append("g").attr("transform", vertical ? "rotate(-90)" : null);
  rink.append("clipPath").attr("id", id)
    .append("rect").attr("x", -L).attr("y", -W).attr("width", 2 * L).attr("height", 2 * W).attr("rx", CORNER);
  const ice = rink.append("g").attr("clip-path", `url(#${id})`);
  ice.append("rect").attr("x", -L).attr("y", -W).attr("width", 2 * L).attr("height", 2 * W).attr("fill", "#ffffff");
  for (const [values, rotate] of [[right, false], [left, true]]) {
    // grid units: d3.contours puts value (i, j) at (i + 0.5, j + 0.5); grid point
    // (i, j) is at x0 + i dx, y0 - j dy feet. Like contourf, fill only between the
    // first and last points (blue line to goal line).
    const outer = ice.append("g").attr("transform",
      `${rotate ? "rotate(180) " : ""}translate(${grid.x0 - grid.dx / 2},${-grid.y0 - grid.dy / 2}) ` +
      `scale(${grid.dx},${grid.dy})`);
    const zone = `${id}-${rotate ? "def" : "off"}`;
    outer.append("clipPath").attr("id", zone)
      .append("rect").attr("x", 0.5).attr("y", 0.5).attr("width", grid.nx - 1).attr("height", grid.ny - 1);
    const g = outer.append("g").attr("clip-path", `url(#${zone})`);
    g.append("rect").attr("width", grid.nx).attr("height", grid.ny).attr("fill", below);
    g.selectAll("path")
      .data(contours(values.map((v) => v / store)))
      .join("path")
      .attr("d", d3.geoPath())
      .attr("fill", (d) => {
        const k = levels.indexOf(d.value);
        return k === LEVELS - 1 ? above : colors[k];
      });
  }
  markings(rink.append("g"), id);
  rink.append("rect").attr("x", -L).attr("y", -W).attr("width", 2 * L).attr("height", 2 * W).attr("rx", CORNER)
    .attr("fill", "none").attr("stroke", BOARDS).attr("stroke-width", 1);
  // logo in the center circle (CircularImage, radius 14), upright either way
  const lc = `${id}-logo`;
  svg.append("clipPath").attr("id", lc).append("circle").attr("r", 14);
  svg.append("image").attr("href", logo).attr("x", -10).attr("y", -9).attr("width", 20).attr("height", 18)
    .attr("clip-path", `url(#${lc})`);

  if (vertical) return verticalText(svg, {leftText, rightText, def, off, barLabel, tickDigits, max, levels, colors, below, above});

  // direction label at the top of the neutral zone, centered over the stats below
  for (const [x, s] of [[-12.5, `← ${def}`], [12.5, `${off} →`]]) {
    svg.append("text").attr("x", x).attr("y", -37).attr("text-anchor", "middle").attr("dominant-baseline", "middle")
      .attr("font-size", 10 * PT).attr("fill", "#000000").text(s);
  }

  // stats in the neutral zone, as the notebook's text at (+-12.5, -34)
  for (const [x, lines] of [[-12.5, leftText], [12.5, rightText]]) {
    const t = svg.append("text").attr("x", x).attr("y", 34).attr("text-anchor", "middle").attr("font-size", 15 * PT);
    // a line is a string, or {text, small: true} for smaller type (the NCAA conference rank)
    lines.forEach((s, i) => {
      const ts = t.append("tspan").attr("x", x).attr("dy", i === 0 ? `${-0.6 * (lines.length - 1)}em` : "1.2em").text(s.text ?? s);
      if (s.small === true) ts.attr("font-size", 12 * PT); // not a string's built-in .small()
    });
  }
  if (note) {
    const t = svg.append("text").attr("x", -12.5).attr("y", 39.2).attr("text-anchor", "middle").attr("font-size", 6.5 * PT)
      .attr("fill-opacity", 0.7);
    note.forEach((s, i) => t.append("tspan").attr("x", -12.5).attr("dy", i === 0 ? 0 : "1.2em").text(s));
  }

  // color bar: 24 bands with triangle ends, 9 ticks
  const bx = 113, bw = 4.5, top = -W + 5, h = 2 * W - 10, tri = 5;
  const by = (v) => top + h * (1 - (v + max) / (2 * max));
  const bar = svg.append("g");
  colors.forEach((c, k) => bar.append("rect").attr("x", bx).attr("width", bw)
    .attr("y", by(levels[k + 1])).attr("height", by(levels[k]) - by(levels[k + 1]) + 0.05).attr("fill", c));
  bar.append("path").attr("d", `M${bx},${top} L${bx + bw / 2},${top - tri} L${bx + bw},${top} Z`).attr("fill", above);
  bar.append("path").attr("d", `M${bx},${top + h} L${bx + bw / 2},${top + h + tri} L${bx + bw},${top + h} Z`).attr("fill", below);
  bar.append("path").attr("fill", "none").attr("stroke", "currentColor").attr("stroke-width", 0.13)
    .attr("d", `M${bx},${top} L${bx + bw / 2},${top - tri} L${bx + bw},${top} L${bx + bw},${top + h} ` +
      `L${bx + bw / 2},${top + h + tri} L${bx},${top + h} Z`);
  for (let k = 0; k <= 8; k++) { // 9 ticks, -max to max (no longer on band edges)
    const v = -max + (max * k) / 4, y = by(v);
    bar.append("line").attr("x1", bx + bw).attr("x2", bx + bw + 0.6).attr("y1", y).attr("y2", y)
      .attr("stroke", "currentColor").attr("stroke-width", 0.13);
    bar.append("text").attr("x", bx + bw + 1).attr("y", y).attr("dominant-baseline", "middle").attr("font-size", 10 * PT)
      .attr("fill", "currentColor").text((Math.abs(v) < 1e-12 ? 0 : v).toFixed(tickDigits).replace("-", "−"));
  }
  const lab = bar.append("text").attr("x", bx + bw / 2).attr("y", top + h + tri + 3.5).attr("text-anchor", "middle")
    .attr("font-size", 10 * PT).attr("fill", "currentColor");
  barLabel.forEach((s, i) => lab.append("tspan").attr("x", bx + bw / 2).attr("dy", i === 0 ? 0 : "1.2em").text(s));
  return svg.node();
}

/** The vertical panel's text and color bar (panel() above, vertical: true). Units are
 *  feet as in the wide panel; the rink spans x -42.5..42.5, y -100 (offense end) to 100. */
function verticalText(svg, {leftText, rightText, def, off, barLabel, tickDigits, max, levels, colors, below, above}) {
  // direction labels off the ends of the rink, in the page's text color
  for (const [y, s] of [[-104, `↑ ${off}`], [104.5, `↓ ${def}`]]) {
    svg.append("text").attr("y", y).attr("text-anchor", "middle").attr("dominant-baseline", "middle")
      .attr("font-size", 12 * PT).attr("fill", "currentColor").text(s);
  }
  // stats in the neutral zone: offense between the center circle and the top blue line,
  // defense between it and the bottom one (black on the white ice)
  // a smaller last line (the NCAA conference rank) lifts the block ~0.85 (big - small) em
  // above y; the offense block is moved back down so it clears the top blue line
  const F = 15 * PT, S = 12 * PT;
  const lift = (lines) => (lines.at(-1)?.small === true ? 0.85 * (F - S) : 0);
  for (const [y, lines] of [[-20 + lift(rightText), rightText], [20.5, leftText]]) {
    const t = svg.append("text").attr("y", y).attr("text-anchor", "middle").attr("dominant-baseline", "middle")
      .attr("font-size", 15 * PT).attr("fill", "#000000");
    lines.forEach((s, i) => {
      const ts = t.append("tspan").attr("x", 0).attr("dy", i === 0 ? `${-0.6 * (lines.length - 1)}em` : "1.2em").text(s.text ?? s);
      if (s.small === true) ts.attr("font-size", 12 * PT);
    });
  }
  // color bar across the bottom: 23 bands with triangle ends, 9 ticks under it
  const top = 109, bh = 4, x0 = -38, w = 76, tri = 4;
  const bx = (v) => x0 + (w * (v + max)) / (2 * max);
  const bar = svg.append("g");
  colors.forEach((c, k) => bar.append("rect").attr("y", top).attr("height", bh)
    .attr("x", bx(levels[k])).attr("width", bx(levels[k + 1]) - bx(levels[k]) + 0.05).attr("fill", c));
  bar.append("path").attr("d", `M${x0},${top} L${x0 - tri},${top + bh / 2} L${x0},${top + bh} Z`).attr("fill", below);
  bar.append("path").attr("d", `M${x0 + w},${top} L${x0 + w + tri},${top + bh / 2} L${x0 + w},${top + bh} Z`).attr("fill", above);
  bar.append("path").attr("fill", "none").attr("stroke", "currentColor").attr("stroke-width", 0.13)
    .attr("d", `M${x0},${top} L${x0 + w},${top} L${x0 + w + tri},${top + bh / 2} L${x0 + w},${top + bh} ` +
      `L${x0},${top + bh} L${x0 - tri},${top + bh / 2} Z`);
  for (let k = 0; k <= 8; k++) {
    const v = -max + (max * k) / 4, x = bx(v);
    bar.append("line").attr("x1", x).attr("x2", x).attr("y1", top + bh).attr("y2", top + bh + 0.6)
      .attr("stroke", "currentColor").attr("stroke-width", 0.13);
    if (k % 2) continue; // every other tick labeled: nine labels don't fit across
    bar.append("text").attr("x", x).attr("y", top + bh + 1.2).attr("text-anchor", "middle")
      .attr("dominant-baseline", "hanging").attr("font-size", 10 * PT).attr("fill", "currentColor")
      .text((Math.abs(v) < 1e-12 ? 0 : v).toFixed(tickDigits).replace("-", "−"));
  }
  const lab = svg.append("text").attr("y", top + bh + 7).attr("text-anchor", "middle")
    .attr("dominant-baseline", "hanging").attr("font-size", 10 * PT).attr("fill", "currentColor");
  barLabel.forEach((s, i) => lab.append("tspan").attr("x", 0).attr("dy", i === 0 ? 0 : "1.2em").text(s));
  return svg.node();
}

// panel text for the PWHL cards; the NCAA cards pass their own (src/ncaa-team-cards.md)
export const TEAM_CARD_TEXT = {
  ev: "5v5", st: "Special Teams", fin: "Saving/Finishing",
  xgf: "xGF/60:", xga: "xGA/60:", ppxgf: "PP xGF/60:", pkxga: "PK xGA/60:",
  rateBar: ["xG Above Average", "per 60 min ⋅ 4 ft²"], finBar: ["sh% Above Expected", "per 4 ft²"],
  def: "defense", off: "offense"  // Canadian teams' cards: "defence" / "offence" (src/team-cards.md)
};

/** The card's three panels (the page carries the title). Text off the ice is in
 *  the page's text color; the stats on the (white) ice stay black. text: TEAM_CARD_TEXT
 *  keys to change. */
export function teamCard({data, card, logo, text = {}}) {
  const tx = {...TEAM_CARD_TEXT, ...text};
  // a stat's lines: label, value (league rank), and the conference rank when the card has
  // one (NCAA cards: card.conf, card[`${key}_conf_rank`])
  const lines = (label, key, value) => {
    const cr = card[`${key}_conf_rank`];
    return [label, `${value} (${ord(card[`${key}_rank`])})`, ...(card.conf && cr != null ? [{text: `${ord(cr)} ${card.conf}`, small: true}] : [])];
  };
  const pp = (v) => (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(2); // percentage points, as dSv% on the Goalies page
  const ord = (n) => n + (n % 100 >= 11 && n % 100 <= 13 ? "th" : ({1: "st", 2: "nd", 3: "rd"}[n % 10] ?? "th"));
  const div = document.createElement("div");
  div.className = "team-card";
  div.style.fontFamily = FONT;

  const m = card.maps, g = data.grid, st = data.store;
  // each panel twice: wide, and vertical for phones (style.css shows one); the page's
  // Copy / Save buttons go with the wide one (svg.card-panel-svg), so images are the
  // same on every screen
  const both = (opts) => div.append(panel({...opts, vertical: true}), panel(opts));
  both({
    grid: g, left: m.ev_def, right: m.ev_off, scale: "ev", max: data.scales.ev, store: st.ev, logo, def: tx.def, off: tx.off,
    title: tx.ev, tickDigits: 4,
    leftText: lines(tx.xga, "xga60", card.xga60.toFixed(2)),
    rightText: lines(tx.xgf, "xgf60", card.xgf60.toFixed(2)),
    barLabel: tx.rateBar
  });
  both({
    grid: g, left: m.pk, right: m.pp, scale: "st", max: data.scales.st, store: st.st, logo, def: tx.def, off: tx.off,
    title: tx.st, tickDigits: 3,
    leftText: lines(tx.pkxga, "pk_xga60", card.pk_xga60.toFixed(2)),
    rightText: lines(tx.ppxgf, "pp_xgf60", card.pp_xgf60.toFixed(2)),
    barLabel: tx.rateBar
  });
  both({
    grid: g, left: m.sv, right: m.fin, scale: "fin", max: data.scales.fin, store: st.fin, logo, def: tx.def, off: tx.off,
    title: tx.fin, tickDigits: 3,
    leftText: lines("dSv%:", "dsv", pp(card.dsv)),
    rightText: lines("dSh%:", "dsh", pp(card.dsh)),
    barLabel: tx.finBar
  });
  return div;
}
