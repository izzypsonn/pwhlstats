---
title: NCAA team cards
toc: false
---

```js
import "./components/fonts.js"; // self-hosted Poppins + Barlow Condensed
import {seasonLabel, dropdown} from "./components/stats.js";
import {teamCard} from "./components/rink.js";
import {panelImageButtons} from "./components/panelImage.js";
import {playerSearch} from "./components/playerSearch.js";
import {cardImage} from "./components/copyCard.js";
import {ncaaLogoUrl} from "./components/ncaa.js";

const zip = FileAttachment("data/ncaa-cards.zip").zip();
```

```js
const teams = await zip.file("teams.json").json();
const data = await zip.file("team-cards.json").json();
```

```js
// Team (and optionally season) come from the URL: ?team=wisconsin&season=2026. Cards are built
// in stats/ncaa_cards.py: teams with data.min_gp games with usable shot locations in a season.
const params = new URLSearchParams(location.search);
const byTeam = d3.group(data.cards, (d) => d.team);
const teamInfo = new Map(teams.map((d) => [d.team, d]));
const latest = d3.max(data.cards, (d) => d.season_year);
const options = d3.sort([...byTeam.keys()].map((t) => {
  const info = teamInfo.get(t);
  return {id: t, name: info?.name ?? t, note: info?.conf[d3.max(Object.keys(info?.conf ?? {}), Number)] ?? ""};
}), (d) => d.name);
const start = byTeam.has(params.get("team")) ? params.get("team") : null;
// as the goalie cards: with no ?team= the page opens on a random team with a card in the latest
// season, left out of the URL until someone is picked
const recent = options.filter((d) => byTeam.get(d.id).some((c) => c.season_year === latest));
const teamId = Mutable(start ?? recent[Math.floor(Math.random() * recent.length)]?.id ?? null);
const picked = {any: !!start};
const choose = (id) => {
  params.delete("season");
  picked.any = true;
  teamId.value = id;
};
```

```js
const searchIn = playerSearch(options, {label: "Team", placeholder: "Search teams", onPick: choose});
```

```js
const teamCards = teamId != null && byTeam.has(teamId) ? d3.sort(byTeam.get(teamId), (c) => -c.season_year) : [];
```

```js
// shown even with one season, so the page always says which season it is
const seasonIn = teamCards.length
  ? dropdown(teamCards.map((c) => c.season_year), {
      label: "Season", format: seasonLabel,
      value: teamCards.find((c) => c.season_year === +params.get("season"))?.season_year ?? teamCards[0].season_year
    })
  : null;
const season = seasonIn ? Generators.input(seasonIn) : null;
```

<div class="controls card-controls">${searchIn} ${seasonIn ?? ""}</div>

```js
const otherSeason = teamCards.length && season !== teamCards[0].season_year;
if (teamId != null && (picked.any || otherSeason)) params.set("team", teamId); else params.delete("team");
if (otherSeason) params.set("season", season); else params.delete("season");
history.replaceState(null, "", `?${params}`);
const card = teamCards.find((c) => c.season_year === season);
```

```js
if (!card) {
  display(html`<p class="page-note">Search for a team to see its card.</p>`);
} else {
  const info = teamInfo.get(card.team);
  const name = info?.name ?? card.team;
  display(html`<div class="card-title"><h1>${name}</h1></div>`);
  // FxG for the team's shots and the rate maps, SxG for goaltending (stats/ncaa_cards.py); the
  // model is named on the color scale only
  const fig = teamCard({data, card, logo: info?.seo ? ncaaLogoUrl(info.seo, true) : "", text: {
    ev: "Even Strength", rateBar: ["Fenwick xG Above Average", "per 60 min ⋅ 4 ft²"]
  }});
  for (const svg of fig.querySelectorAll("svg.card-panel-svg")) {
    const panelTitle = svg.querySelector("text")?.textContent ?? "";
    svg.after(panelImageButtons(svg, {logo: () => (info?.seo ? cardImage(`ncaa-logos/light/${info.seo}.svg`) : Promise.resolve(null)),
                                      title: `${name} ${seasonLabel(season)} ${panelTitle}`}));
  }
  display(fig);
}
```
