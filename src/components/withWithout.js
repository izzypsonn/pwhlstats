import * as d3 from "npm:d3";
import {html} from "npm:htl";
import {toBlob} from "npm:html-to-image";
import {per60, share, logoUrlLarge, seasonLabel} from "./stats.js";
import {PALETTES} from "./skaterCard.js";
import {copySaveButtons, useCardImage} from "./copyCard.js";
import {fontFaceCss} from "./fonts.js";

// WOWY (with or without you) card (data: src/data/with-without.json, built by stats/with_without.py):
// a team's 5v5 goals, xG and shots on goal per 60 and shares with every combination of up
// to two of its skaters on or off the ice. Combinations come from the team, skater and pair
// totals (all three add up), e.g. A without B = A's on-ice totals minus A and B together.

const [TOI, GF, GA, XGF, XGA, SF, SA] = [0, 1, 2, 3, 4, 5, 6]; // stats order (with_without.py STATS)
const sub = (a, b) => a.map((v, i) => v - b[i]);
const add = (a, b) => a.map((v, i) => v + b[i]);
const ZERO = [0, 0, 0, 0, 0, 0, 0];
const last = (name) => name.split(" ").slice(1).join(" ") || name;

/** Boxes of the card, in grid order (left to right, top to bottom): [{label, s, pics}].
 *  Two players: [A only, neither] / [both, B only]; one: [on, off]; none: the team.
 *  pics: the players on the ice in that box (portraits), or [] for the team logo. */
export function combos(group, chosen) {
  const team = group.team;
  const [a, b] = chosen;
  if (!a) return [{label: "Team", s: team, pics: []}];
  if (!b) {
    return [
      {label: `${last(a.name)} on`, s: a.s, pics: [a]},
      {label: `${last(a.name)} off`, s: sub(team, a.s), pics: []}
    ];
  }
  const [lo, hi] = a.id < b.id ? [a, b] : [b, a];
  const ab = group.pairs[`${lo.id}-${hi.id}`] ?? ZERO;
  return [
    {label: `${last(a.name)} only`, s: sub(a.s, ab), pics: [a]},
    {label: "Neither", s: add(sub(sub(team, a.s), b.s), ab), pics: []},
    {label: "Both", s: ab, pics: [a, b]},
    {label: `${last(b.name)} only`, s: sub(b.s, ab), pics: [b]}
  ];
}

const pal = PALETTES.pwhl.color;
const ink = (bg) => (d3.lab(bg).l > 60 ? "#111" : "#fff");
const f2 = (v) => (Number.isFinite(v) ? v.toFixed(2) : "–");
const signed = (v) => (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(2);
// last column of each box: share (%) or for minus against per 60, colored on the palette
// from red through white to purple. Color limits: 35% / 65% for shares; for +/- per 60,
// about the same spread at league-typical 5v5 rates (STAT_ROWS lim)
const MODES = {
  pct: {head: "%", value: (f, a) => share(f, a), text: (v) => (100 * v).toFixed(1), p: (v) => (v - 0.35) / 0.3},
  diff: {head: "+/−", value: (f, a, toi) => per60(f - a, toi), text: signed, p: (v, lim) => (v + lim) / (2 * lim)}
};
const STAT_ROWS = [["Goals", GF, GA, 1.2], ["xG", XGF, XGA, 1.2], ["Shots", SF, SA, 15]];

function colorCell(v, m, lim) {
  if (!Number.isFinite(v)) return html`<td class="num ww-share">–</td>`;
  const bg = pal(Math.max(0, Math.min(1, m.p(v, lim))));
  return html`<td class="num ww-share" style=${`background: ${bg}; color: ${ink(bg)}`}>${m.text(v)}</td>`;
}

// portraits of the players in a box (overlapping when two), or the team logo
const pics = (players, teamId) => html`<span class="ww-pics">${players.length
  ? players.map((p) => html`<img class="ww-portrait" data-player=${p.id} src=${p.img ?? ""} alt="" onerror=${(e) => e.target.remove()}>`)
  : html`<img class="ww-logo" src=${logoUrlLarge(teamId)} alt="" onerror=${(e) => e.target.remove()}>`}</span>`;

function box({label, s, pics: players}, m, teamId) {
  return html`<div class="ww-box">
    <div class="ww-box-head">
      <div class="ww-box-id">
        <span class="ww-box-label">${label}</span>
        <span class="ww-box-toi">${Math.round(s[TOI] / 60).toLocaleString("en-US")} min</span>
      </div>
      ${pics(players, teamId)}
    </div>
    <table class="ww-table">
      <thead><tr><th></th><th class="num">For/60</th><th class="num">Agst/60</th><th class="num">${m.head}</th></tr></thead>
      <tbody>${STAT_ROWS.map(([name, f, a, lim]) => html`<tr>
        <td class="ww-label">${name}</td>
        <td class="num">${f2(per60(s[f], s[TOI]))}</td>
        <td class="num">${f2(per60(s[a], s[TOI]))}</td>
        ${colorCell(m.value(s[f], s[a], s[TOI]), m, lim)}
      </tr>`)}</tbody>
    </table>
  </div>`;
}

/** team: {team_id, name}; group: one with-without group; chosen: 0-2 players of the group;
 *  mode: "pct" (shares) or "diff" (+/- per 60) in each box's last column; image: true for
 *  the Copy / Save image (adds a title naming the team, season and situation). */
export function withWithoutCard({team, group, chosen, mode = "pct", image = false}) {
  const boxes = combos(group, chosen);
  const m = MODES[mode] ?? MODES.pct;
  return html`<div class=${`ww-card${image ? " ww-image" : ""}`}>
    ${image ? html`<div class="ww-image-title">
      <span class="ww-image-name">WOWY</span>
      <span class="ww-image-meta">${team.name} · ${seasonLabel(group.season_year)} · 5v5</span>
    </div>` : ""}
    <div class=${`ww-grid${boxes.length === 1 ? " ww-single" : boxes.length === 4 ? " ww-pair" : ""}`}>${boxes.map((b) => box(b, m, team.team_id))}</div>
  </div>`;
}

// --- Copy / Save image -------------------------------------------------------------
// The card is rebuilt off-screen at desktop width (its phone layout follows the card's own
// width, style.css @container ww-card, so the image has two columns on any screen) and
// rendered at 2x on the page's background. Portraits and the logo come from the league's
// image server, which sends no CORS headers, so they're swapped for the site's own copies
// (copyCard.js cardImage); one that isn't there is left out.
const IMAGE_WIDTH = 800; // the card's max-width on desktop (style.css .ww-card)
const PIXEL_RATIO = 2;

/** The page's background (the body is transparent; the theme sets it on <html>). */
function pageBackground() {
  for (const el of [document.body, document.documentElement]) {
    const c = getComputedStyle(el).backgroundColor;
    if (c && c !== "transparent" && !/rgba\(.*,\s*0\)$/.test(c)) return c;
  }
  return matchMedia("(prefers-color-scheme: dark)").matches ? "#161616" : "#ffffff";
}

async function renderImage(build, teamId) {
  const stage = document.createElement("div");
  stage.style.cssText = `position: fixed; left: -10000px; top: 0; width: ${IMAGE_WIDTH}px;`;
  const card = build();
  card.style.background = pageBackground();
  stage.append(card);
  document.body.append(stage);
  try {
    await Promise.all([
      ...[...card.querySelectorAll("img.ww-portrait")].map((img) => useCardImage(img, `portraits/${img.dataset.player}.jpg`)),
      ...[...card.querySelectorAll("img.ww-logo")].map((img) => useCardImage(img, `logos/${teamId}.png`))
    ]);
    await Promise.all([...card.querySelectorAll("img")].map((img) => img.decode().catch(() => {})));
    await document.fonts.ready;
    const rect = card.getBoundingClientRect();
    const w = Math.ceil(rect.width), h = Math.ceil(rect.height);
    return await toBlob(card, {
      pixelRatio: PIXEL_RATIO, cacheBust: false, fontEmbedCSS: await fontFaceCss(), width: w, height: h,
      style: {margin: "0", width: `${w}px`, height: `${h}px`, maxWidth: "none", boxSizing: "border-box"}
    });
  } finally {
    stage.remove();
  }
}

/** Copy / Save image buttons. build: () => a fresh card with image: true; filename: the
 *  saved PNG's name. */
export function withWithoutImageButtons(build, {teamId, filename}) {
  return copySaveButtons(() => renderImage(build, teamId), filename);
}
