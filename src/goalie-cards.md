---
title: Goalie cards
toc: false
---

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {seasonLabel, dropdown} from "./components/stats.js";
import {goalieCard, STATS} from "./components/goalieCard.js";
import {playerSearch} from "./components/playerSearch.js";
import {cardImageButtons} from "./components/copyCard.js";

const data = FileAttachment("data/goalie-cards.json").json();
const teams = FileAttachment("data/stats/teams.csv").csv({typed: true});
```

```js
// Goalie (and optionally season) come from the URL: ?player=12&season=2025. Cards (and their
// percentiles) are built in stats/goalie_cards.py: goalies with data.min_shots shots faced in
// a regular season.
const params = new URLSearchParams(location.search);
const byPlayer = d3.group(data.cards, (d) => d.player_id);
const abbr = new Map(teams.map((d) => [d.team_id, d.abbr]));
const people = d3.sort([...byPlayer].map(([id, rows]) => {
  const last = rows.reduce((a, b) => (b.season_year > a.season_year ? b : a));
  return {id, name: last.player, team: abbr.get(last.current_team_id ?? last.team_id)};
}), (d) => d.name);
const start = people.find((d) => d.id === +params.get("player"));
```

```js
// as the skater cards: with no ?player= the page opens on a random goalie, left out of the URL
// until someone is picked
// the random goalie is one with a card in the latest season
const latest = d3.max(data.cards, (d) => d.season_year);
const recent = people.filter((d) => byPlayer.get(d.id).some((r) => r.season_year === latest));
const randomStart = start ? null : recent[Math.floor(Math.random() * recent.length)]?.id ?? null;
const playerId = Mutable(start?.id ?? randomStart);
const picked = {any: !!start};
const choose = (id) => {
  params.delete("season");
  picked.any = true;
  playerId.value = id;
};
```

```js
const searchIn = playerSearch(people.map((d) => ({id: d.id, name: d.name, note: d.team})),
                              {label: "Player", placeholder: "Search goalies", onPick: choose});
```

```js
const rows = playerId != null && byPlayer.has(playerId) ? d3.sort(byPlayer.get(playerId), (d) => -d.season_year) : [];
```

```js
const seasonIn = rows.length
  ? dropdown(rows.map((d) => d.season_year), {
      label: "Season", format: seasonLabel,
      value: rows.find((d) => d.season_year === +params.get("season"))?.season_year ?? rows[0].season_year
    })
  : null;
const season = seasonIn ? Generators.input(seasonIn) : null;
```

```js
// stat (GSAx/60 by default; ?stat=dsv) and display (its values, or percentiles: ?view=pct)
const statIn = dropdown(Object.keys(STATS), {label: "Stat", value: params.get("stat") === "dsv" ? "dSv%" : "GSAx/60"});
const stat = Generators.input(statIn);
const modeIn = dropdown(["Values", "Percentiles"], {label: "Display", value: params.get("view") === "pct" ? "Percentiles" : "Values"});
const mode = Generators.input(modeIn);
```

<div class="controls card-controls">${searchIn} ${seasonIn ?? ""} ${statIn} ${modeIn}</div>

```js
const otherSeason = rows.length && season !== rows[0].season_year;
if (playerId != null && (picked.any || otherSeason)) params.set("player", playerId); else params.delete("player");
if (otherSeason) params.set("season", season); else params.delete("season");
if (stat === "dSv%") params.set("stat", "dsv"); else params.delete("stat");
if (mode === "Percentiles") params.set("view", "pct"); else params.delete("view");
history.replaceState(null, "", `?${params}`);
```

```js
const teamName = new Map(teams.map((d) => [d.team_id, d.name]));
if (!rows.length) {
  display(html`<p class="page-note">Search for a goalie to see their card.</p>`);
} else {
  const card = rows.find((d) => d.season_year === season);
  const makeCard = () => goalieCard({card, order: data.regions, teamName, stat, percentiles: mode === "Percentiles"});
  display(makeCard());
  const file = `${card.player} ${seasonLabel(season)}`.normalize("NFD").replace(/\p{Diacritic}/gu, "")
    .replace(/[^A-Za-z0-9]+/g, "-").toLowerCase();
  display(html`<div class="card-actions">${cardImageButtons(makeCard, {playerId, teamId: card.team_id},
                                                           {filename: `${file}.png`})}</div>`);
  display(html`<p class="page-note">Shot-location regions adapted from war-on-ice's shot-location map (Alexandra Mandrycky, Andrew Thomas, and Sam Ventura).</p>`);
}
```
