// Shared filters and scope for the NCAA pages. Data: src/data/ncaa.zip.py
// (stats/ncaa_tables.py). Reuses the PWHL pages' inputs from stats.js.
import {seasonPicker, isoDate, seasonLabel} from "./stats.js";

// situation codes in the data: EV, PP, PK (strength), EA (own net empty), EN (opponent's
// net empty); penalties are stored as ALL (situation not recorded)
export const NCAA_SITUATIONS = new Map([
  ["All situations", null],
  ["Even strength", ["EV"]],
  ["Power play", ["PP"]],
  ["Penalty kill", ["PK"]]
]);
export const NCAA_GOALIE_SITUATIONS = new Map([
  ["All situations", null],
  ["Even strength", ["EV"]],
  ["Penalty kill", ["PK"]],
  ["Power play", ["PP"]]
]);
export const GAME_CATEGORIES = ["Conference", "Non-conference", "Postseason"];
export const CONFERENCES = ["Atlantic Hockey", "ECAC", "NEWHA", "WCHA", "WHEA"]; // WHEA: Hockey East (ingest/ncaa_normalize.py CONF_NAMES)

/** Seasons menu (checkboxes + date range) for the NCAA games table. Seasons are keyed
 *  by season_year, the year a season ends (2026 = 2025-26). */
export function ncaaSeasonPicker(games) {
  const seasons = [...new Set(games.map((g) => g.season_year))].map((y) => ({season_id: y, season_year: y}));
  return seasonPicker(seasons, games.map((g) => ({season_id: g.season_year, date: g.date})));
}

/** Games in scope for a season-picker value and the chosen game types: Map game_key ->
 *  {year, date, cat, xg_ok}, plus a label. */
export function ncaaScope(games, pick, cats) {
  const byGame = new Map();
  for (const g of games) {
    if (!cats.includes(g.game_cat)) continue;
    const date = isoDate(g.date), year = g.season_year;
    if (pick.dates ? date < pick.from || date > pick.to : !pick.years.includes(year)) continue;
    byGame.set(g.game_key, {year, date, cat: g.game_cat, xg_ok: g.xg_ok === 1});
  }
  const years = [...new Set([...byGame.values()].map((d) => d.year))].sort((a, b) => a - b);
  const picked = pick.dates ? years : [...pick.years].sort((a, b) => a - b);
  const fmtDate = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric", timeZone: "UTC"});
  return {
    games: byGame, dates: pick.dates, years, multi: years.length > 1,
    label: pick.dates ? `${fmtDate(pick.from)} – ${fmtDate(pick.to)}`
      : picked.length === 1 ? seasonLabel(picked[0])
      : picked.map(seasonLabel).join(", ")
  };
}

/** School logo, hotlinked from NCAA.com, by NCAA.com's name for the school (teams.ncaa_seo,
 *  data/ncaa/team_logos.csv): the dark-background version, or with light = true the
 *  light-background one (the team cards' white center ice). */
export const ncaaLogoUrl = (seo, light = false) =>
  `https://www.ncaa.com/sites/default/files/images/logos/schools/${light ? "bgl" : "bgd"}/${seo}.svg`;

/** Table cell: logos for the given NCAA names (distinct, in order) followed by text,
 *  like stats.js teamCell for the PWHL. */
export function ncaaTeamCell(seos, text) {
  const span = document.createElement("span");
  span.className = "team-cell";
  for (const seo of new Set(seos)) {
    if (!seo) continue;
    const img = span.appendChild(document.createElement("img"));
    img.src = ncaaLogoUrl(seo);
    img.alt = "";
    img.width = img.height = 18;
    img.loading = "lazy";
    img.onerror = () => img.remove();
  }
  span.append(text);
  return span;
}

/** Table cell for an xG stat that only counts games with usable shot locations: the
 *  formatted value, plus a * and a hover note when the row has games without xG
 *  (stat crews that recorded no usable locations, see xg/ncaa_venue.py). */
export function xgCell(text, gpx, gp) {
  const span = document.createElement("span");
  span.textContent = text;
  if (gpx < gp) {
    span.className = "xg-note"; // zero-width asterisk (style.css)
    span.appendChild(document.createElement("sup")).textContent = "*";
    span.title = `${gp-gpx} of ${gp} games not counted`;
  }
  return span;
}

/** Class years, youngest first (stats/ncaa_tables.py player_years). */
export const CLASS_YEARS = ["Fr", "So", "Jr", "Sr"];
export const CLASS_NAMES = {Fr: "Freshman", So: "Sophomore", Jr: "Junior", Sr: "Senior"};

/** person_id|season_year -> class year */
export const classMap = (playerYears) => new Map(playerYears.map((d) => [`${d.person_id}|${d.season_year}`, d.class_year]));

/** Table column: a row's class year (row.yr), sorted Fr, So, Jr, Sr; blanks last. */
export const classColumn = () => ({
  id: "yr", label: "Yr", title: "Class year (in the latest season of the row's games)", type: "text", value: (d) => d.yr || null,
  compare: (a, b, desc) => (desc ? -1 : 1) * (CLASS_YEARS.indexOf(a.yr) - CLASS_YEARS.indexOf(b.yr))
});

/** team|season_year -> conference */
export const confMap = (teamConf) => new Map(teamConf.map((d) => [`${d.team}|${d.season_year}`, d.conf]));
