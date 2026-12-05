---
toc: false
---

# Season predictions (source: I made it up)

```js
// TEMPORARY preview of the homepage standings with made-up 2026-27 results
// (src/standings-demo/*.csv). Delete this page and src/standings-demo/ when done.
import {standings} from "./components/standings.js";
const games = FileAttachment("standings-demo/games.csv").csv({typed: true});
const teamGold = FileAttachment("standings-demo/team_gold.csv").csv({typed: true});
```

<div class="home-columns">
  <section></section>
  <section>
    <h2>Standings</h2>
    <div class="standings-box">${standings(games, teamGold)}</div>
  </section>
</div>
