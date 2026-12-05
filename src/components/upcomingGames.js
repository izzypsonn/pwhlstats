import * as d3 from "npm:d3";
import {logoUrl} from "./stats.js";

/** Upcoming PWHL games for the homepage: games not yet final whose start is still
 *  ahead (or under ~3 hours ago, so a game in progress stays listed), the next
 *  `days` days of them, grouped by date. If none fall in that window (a break in
 *  the schedule) it shows the next `fallback` games instead. Times are shown in the
 *  viewer's own time zone; games whose time the league hasn't set (game_status
 *  "TBD") show "TBD". `games` is data/games.csv. Styled by .upcoming in style.css. */
export function upcomingGames(games, {days = 7, fallback = 6, now = new Date()} = {}) {
  const cutoff = +now - 3 * 3600e3;
  const tbd = (g) => /tbd/i.test(g.game_status ?? "");
  const all = games
    .filter((g) => !g.final && g.game_datetime)
    .map((g) => ({...g, start: new Date(g.game_datetime)}))
    .filter((g) => +g.start >= cutoff)
    .sort((a, b) => a.start - b.start || a.game_id - b.game_id);
  const horizon = +now + days * 86400e3;
  let list = all.filter((g) => +g.start <= horizon);
  if (!list.length) list = all.slice(0, fallback);

  const root = document.createElement("div");
  root.className = "upcoming";
  if (!list.length) {
    root.append(Object.assign(document.createElement("p"), {className: "upcoming-none", textContent: "No games scheduled."}));
    return root;
  }
  // TBD games carry midnight in the feed's zone, so date them by date_played, not start
  // (date_played comes in as a UTC-midnight Date from the typed CSV)
  const dateKey = (g) => tbd(g) ? new Date(g.date_played).toISOString().slice(0, 10)
    : new Intl.DateTimeFormat("en-CA", {year: "numeric", month: "2-digit", day: "2-digit"}).format(g.start);
  const dayLabel = new Intl.DateTimeFormat("en-US", {weekday: "long", month: "short", day: "numeric", timeZone: "UTC"});
  const timeLabel = new Intl.DateTimeFormat("en-US", {hour: "numeric", minute: "2-digit", timeZoneName: "short"});

  for (const [key, day] of d3.group(list, dateKey)) {
    const section = root.appendChild(document.createElement("section"));
    section.className = "upcoming-day";
    const h = section.appendChild(document.createElement("h3"));
    h.textContent = dayLabel.format(new Date(`${key}T12:00:00Z`));
    for (const g of day) {
      const row = section.appendChild(document.createElement("div"));
      row.className = "upcoming-game";
      row.append(team(g.visiting_team_id, g.visitor, g.visitor_name), at(), team(g.home_team_id, g.home, g.home_name));
      const when = row.appendChild(document.createElement("span"));
      when.className = "upcoming-time";
      when.textContent = tbd(g) ? "TBD" : timeLabel.format(g.start);
      const venue = row.appendChild(document.createElement("span"));
      venue.className = "upcoming-venue";
      venue.textContent = venueName(g.venue_name);
    }
  }
  return root;
}

function team(id, abbr, name) {
  const span = document.createElement("span");
  span.className = "upcoming-team";
  span.title = name ?? abbr;
  const img = span.appendChild(document.createElement("img"));
  img.src = logoUrl(id);
  img.alt = "";
  img.width = img.height = 28;
  img.loading = "lazy";
  img.onerror = () => img.remove();
  span.append(abbr ?? "");
  return span;
}

function at() {
  const span = document.createElement("span");
  span.className = "upcoming-at";
  span.textContent = "@";
  return span;
}

/** "SAP Center | San Jose" -> "SAP Center, San Jose"; "TBD" stays as is. */
const venueName = (v) => (v ?? "").split("|").map((s) => s.trim()).filter(Boolean).join(", ");
