---
toc: false
---

# PWHL stats

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
const games = FileAttachment("data/games.csv").csv({typed: true});
const teamGold = FileAttachment("data/stats/team_gold.csv").csv({typed: true});
const leaderRows = FileAttachment("data/stats/leaders.csv").csv({typed: true});
const players = FileAttachment("data/stats/players.csv").csv({typed: true});
```

```js
import {upcomingGames} from "./components/upcomingGames.js";
import {standings} from "./components/standings.js";
import {leaders} from "./components/leaders.js";
```

```js
// a js block, not an inline ${…}: on its own line that becomes a <p>, which Framework caps at 640px
display(leaders(leaderRows, players, games));
```

<div class="home-columns">
  <section>
    <h2>Upcoming games</h2>
    ${upcomingGames(games)}
  </section>
  <section>
    <h2>Standings</h2>
    <div class="standings-box">${standings(games, teamGold)}</div>
  </section>
</div>

