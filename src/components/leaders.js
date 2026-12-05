import * as d3 from "npm:d3";
import {logoUrl, logoUrlLarge} from "./stats.js";

/** Homepage stat-leader boxes: points, goals, rookie points, GSAx, the top `n` each
 *  (data/stats/leaders.csv, stats/tables.py leaders), for the current regular season: the
 *  latest on the schedule (games = data/games.csv), even before its first game, when the
 *  boxes are empty. Tied players share a rank. Styled by .leaders in style.css. */
export function leaders(rows, players, games, {n = 5} = {}) {
  const name = new Map(players.map((d) => [d.player_id, d.name]));
  const root = document.createElement("div");
  root.className = "leaders"; // a size container: the grid's column count follows its width
  const grid = root.appendChild(document.createElement("div"));
  grid.className = "leaders-grid";
  const current = d3.greatest(games.filter((g) => g.season_type === "regular"), (g) => g.season_id);
  // "2026-27 Regular Season" -> "2026–27" (as seasonLabel)
  const season = current ? (String(current.season_name).match(/^\d{4}(-\d{2})?/)?.[0] ?? "").replace("-", "–") : "";
  rows = rows.filter((r) => r.season_id === current?.season_id);
  const signed1 = (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(1);
  for (const [stat, label, fmt] of [
    ["points", "Points", String],
    ["goals", "Goals", String],
    ["rookie_points", "Rookie points", String],
    ["gsax", "GSAx", signed1]
  ]) {
    const box = grid.appendChild(document.createElement("section"));
    box.className = "leaders-box";
    const h = box.appendChild(document.createElement("h3"));
    h.textContent = label;
    if (season) {
      const s = h.appendChild(document.createElement("span"));
      s.className = "leaders-season";
      s.textContent = season;
    }
    // the leader: portrait with the team logo on its bottom-right (as on the skater
    // cards), name and value; ranks 2 on in the list below
    const [top, ...rest] = rows.filter((r) => r.stat === stat).slice(0, n);
    if (top) {
      const lead = box.appendChild(document.createElement("div"));
      lead.className = "leaders-top";
      const photo = lead.appendChild(document.createElement("div"));
      photo.className = "leaders-photo";
      if (top.image_url) {
        const img = photo.appendChild(document.createElement("img"));
        img.className = "leaders-portrait";
        img.src = top.image_url;
        img.alt = "";
        img.onerror = () => img.remove();
      }
      const logo = photo.appendChild(document.createElement("img"));
      logo.className = "leaders-logo";
      logo.src = logoUrlLarge(top.team_id);
      logo.alt = "";
      logo.onerror = () => logo.remove();
      const id = lead.appendChild(document.createElement("div"));
      id.className = "leaders-top-id";
      const who = id.appendChild(document.createElement("span"));
      who.className = "leaders-top-name";
      who.textContent = who.title = top.name ?? name.get(top.player_id) ?? `#${top.player_id}`;
      const val = id.appendChild(document.createElement("span"));
      val.className = "leaders-top-value";
      val.textContent = fmt(top.value);
    }
    const list = box.appendChild(document.createElement("ol"));
    for (const d of rest) {
      const li = list.appendChild(document.createElement("li"));
      const rank = li.appendChild(document.createElement("span"));
      rank.className = "leaders-rank";
      rank.textContent = d.rank;
      const img = li.appendChild(document.createElement("img"));
      img.src = logoUrl(d.team_id);
      img.alt = "";
      img.width = img.height = 18;
      img.loading = "lazy";
      img.onerror = () => (img.style.visibility = "hidden");
      const who = li.appendChild(document.createElement("span"));
      who.className = "leaders-name";
      who.textContent = who.title = d.name ?? name.get(d.player_id) ?? `#${d.player_id}`; // title: full name if cut off
      const val = li.appendChild(document.createElement("span"));
      val.className = "leaders-value";
      val.textContent = fmt(d.value);
    }
  }
  return root;
}

