import {logoUrlLarge} from "./stats.js";

/** Grid of team logos, alphabetical, each linking to that team's card
 *  (team-cards?team=<abbr>). Teams not in `withCards` (a Set of team_id; no card
 *  yet, e.g. expansion teams before their first regular season) are grayed out and
 *  not clickable. Styled by .team-grid / .team-tile in style.css. */
export function teamGrid(teams, withCards) {
  const grid = document.createElement("div");
  grid.className = "team-grid";
  for (const t of [...teams].sort((a, b) => a.name.localeCompare(b.name))) {
    const ready = withCards.has(t.team_id);
    const a = grid.appendChild(document.createElement("a"));
    a.className = "team-tile";
    if (ready) {
      a.href = `./team-cards?team=${t.abbr}`;
      a.rel = "external"; // only so Framework's link check skips it (it flags ?query links)
      a.title = t.name;
    } else { // no href: not focusable or clickable
      a.classList.add("disabled");
      a.setAttribute("aria-disabled", "true");
      a.title = `${t.name}: no card yet`;
    }
    a.setAttribute("aria-label", a.title); // logo only, so name the link
    const img = a.appendChild(document.createElement("img"));
    img.src = logoUrlLarge(t.team_id);
    img.alt = "";
    img.loading = "lazy";
    img.onerror = () => img.remove();
  }
  return grid;
}
