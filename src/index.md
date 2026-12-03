---
toc: false
---

# PWHL stats

Play-by-play and shift data for the PWHL, scraped from the league's HockeyTech feeds and
updated daily. The groundwork for expected-goals (xG) and RAPM models.

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {teamGrid} from "./components/teamGrid.js";
const games = FileAttachment("data/games.csv").csv({typed: true});
const teams = FileAttachment("data/stats/teams.csv").csv({typed: true});
const cardIndex = FileAttachment("data/cards/index.json").json();
```

```js
// team logos, each linking to its card; teams with no card yet are grayed out
display(teamGrid(teams, new Set(cardIndex.cards.map((d) => d.team_id))));
```

```js
const played = games.filter((d) => d.has_pbp);
const last = d3.max(played, (d) => d.date_played);
```

<div class="grid grid-cols-3">
  <div class="card"><h2>Games with play-by-play</h2><span class="big">${played.length.toLocaleString("en-US")}</span></div>
  <div class="card"><h2>Seasons</h2><span class="big">${new Set(played.map((d) => d.season_id)).size}</span></div>
  <div class="card"><h2>Most recent game</h2><span class="big">${last ? d3.utcFormat("%b %-d, %Y")(last) : "—"}</span></div>
</div>

- [Teams](./teams): records, goals, shots on goal and xG by situation.
- [Individual](./individual): individual stats by situation, totals or per 60.
- [On-Ice](./on-ice): on-ice stats by situation, totals or per 60.
- [Goalies](./goalies): saves, xG against and goals saved above expected by situation.
- [Net Impact](./net-impact): skater talent ratings per season, built from RAPM, finishing and penalties.
- [Skater cards](./skater-cards): search for a skater to see their Net Impact card.

Data notes: shift data has known gaps (some shifts have no end time, and a few games have broken shift
files). Games flagged as unusable are left out of shift-based stats.
