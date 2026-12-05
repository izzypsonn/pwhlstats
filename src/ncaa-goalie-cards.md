---
title: NCAA goalie cards
toc: false
---

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {seasonLabel, dropdown} from "./components/stats.js";
import {goalieCard, STATS} from "./components/goalieCard.js";
import {playerSearch} from "./components/playerSearch.js";
import {cardImageButtons} from "./components/copyCard.js";
import {ncaaLogoUrl, CLASS_NAMES} from "./components/ncaa.js";

const zip = FileAttachment("data/ncaa-cards.zip").zip();
```

```js
const teams = await zip.file("teams.json").json();
const data = await zip.file("goalie-cards.json").json();
```

```js
// Goalie (and optionally season) come from the URL: ?player=29205&season=2026. Cards (and their
// percentiles) are built in stats/ncaa_cards.py on SxG: goalies with data.min_shots shots on
// goal faced in a season's games with usable shot locations.
const params = new URLSearchParams(location.search);
const byPlayer = d3.group(data.cards, (d) => d.player_id);
const teamInfo = new Map(teams.map((d) => [d.team, d]));
const people = d3.sort([...byPlayer].map(([id, rows]) => {
  const last = rows.reduce((a, b) => (b.season_year > a.season_year ? b : a));
  return {id, name: last.player, note: teamInfo.get(last.current_team ?? last.team)?.name ?? ""};
}), (d) => d.name);
const start = people.find((d) => d.id === +params.get("player"));
```

```js
// with no ?player= the page opens on a random goalie with a card in the latest season, left
// out of the URL until someone is picked
const latest = d3.max(data.cards, (d) => d.season_year);
const recent = people.filter((d) => byPlayer.get(d.id).some((r) => r.season_year === latest));
const playerId = Mutable(start?.id ?? recent[Math.floor(Math.random() * recent.length)]?.id ?? null);
const picked = {any: !!start};
const choose = (id) => {
  params.delete("season");
  picked.any = true;
  playerId.value = id;
};
```

```js
const searchIn = playerSearch(people, {label: "Player", placeholder: "Search goalies", onPick: choose});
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
if (!rows.length) {
  display(html`<p class="page-note">Search for a goalie to see their card.</p>`);
} else {
  const card = rows.find((d) => d.season_year === season);
  const info = teamInfo.get(card.team);
  const makeCard = () => goalieCard({card, order: data.regions, stat, percentiles: mode === "Percentiles",
                                     team: info?.name ?? card.team, logo: info?.seo ? ncaaLogoUrl(info.seo) : "",
                                     classYear: CLASS_NAMES[card.class_year]});
  display(makeCard());
  const file = `${card.player} ${seasonLabel(season)}`.normalize("NFD").replace(/\p{Diacritic}/gu, "")
    .replace(/[^A-Za-z0-9]+/g, "-").toLowerCase();
  display(html`<div class="card-actions">${cardImageButtons(makeCard,
    {portrait: null, logo: info?.seo ? `ncaa-logos/${info.seo}.svg` : null}, {filename: `${file}.png`})}</div>`);
  display(html`<p class="page-note">Shot-location regions adapted from war-on-ice's shot-location map (Alexandra Mandrycky, Andrew Thomas, and Sam Ventura).</p>`);
}
```
