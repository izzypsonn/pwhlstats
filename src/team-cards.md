---
title: Team cards
toc: false
---

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {logoUrlLarge, seasonLabel, dropdown} from "./components/stats.js";
import {teamCard} from "./components/rink.js";
import {panelImageButtons} from "./components/panelImage.js";

const teams = FileAttachment("data/stats/teams.csv").csv({typed: true});
const data = FileAttachment("data/cards/cards.json").json();
// team logos for the panels' Copy / Save image buttons, fetched only when one is pressed
const logosFile = FileAttachment("data/team-logos.zip");
let logosZip;
const logos = () => (logosZip ??= logosFile.zip());
const CANADIAN = new Set(["HAM", "MTL", "OTT", "TOR", "VAN"]);
```

```js
// Team (and optionally season) come from the URL: ?team=MTL&season=2026. The
// homepage logos and the Cards > Teams menu link here.
const params = new URLSearchParams(location.search);
const team = teams.find((d) => d.abbr === params.get("team"));
const teamCards = team ? d3.sort(data.cards.filter((c) => c.team_id === team.team_id), (c) => -c.season_year) : [];
```

```js
// shown even with one season, so the page always says which season it is
const seasonIn = teamCards.length
  ? dropdown(teamCards.map((c) => c.season_year), {
      label: "Season", format: seasonLabel,
      value: teamCards.find((c) => c.season_year === +params.get("season"))?.season_year ?? teamCards[0].season_year
    })
  : null;
const season = seasonIn ? Generators.input(seasonIn) : teamCards[0]?.season_year;
```

```js
if (seasonIn && season !== teamCards[0].season_year) params.set("season", season);
else params.delete("season");
history.replaceState(null, "", `?${params}`);
const card = teamCards.find((c) => c.season_year === season);
```

```js
if (!team) {
  display(html`<p>Pick a team from the Cards menu or the <a href="./">homepage</a>.</p>`);
} else if (!card) {
  display(html`<p>No card yet for the ${team.name}: cards appear once a team has played ${data.min_gp} regular-season games.</p>`);
} else {
  display(html`<div class="card-title">
    <h1>${team.name}</h1>
    ${seasonIn ?? ""}
  </div>`);
  // Canadian teams' cards use Canadian spelling
  const text = CANADIAN.has(team.abbr) ? {def: "defence", off: "offence"} : {};
  const fig = teamCard({data, card, logo: logoUrlLarge(card.team_id), text});
  // Copy / Save image buttons under each panel; saved images get a title, e.g.
  // "Boston Fleet 2025–26 5v5" (the panel's own title)
  for (const svg of fig.querySelectorAll("svg.card-panel-svg")) {
    const panelTitle = svg.querySelector("text")?.textContent ?? "";
    svg.after(panelImageButtons(svg, {logos, teamId: card.team_id,
                                      title: `${team.name} ${seasonLabel(season)} ${panelTitle}`}));
  }
  display(fig);
}
```
