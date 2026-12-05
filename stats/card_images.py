"""
Which images the cards' Copy / Save image buttons can use: portraits of every player on a
game roster and every team's logo, bundled with the site because the league's image server
sends no CORS headers (a browser can't draw its images into a canvas).

src/data/card-images.zip.py fetches them into a zip; observablehq.config.js lists each
member (paths()) as a dynamic path, so the build copies them out one by one to
data/card-images/portraits/<player_id>.jpg and data/card-images/logos/<team_id>.png and a
page fetches only the two or three images a card needs (not the whole zip). NCAA school
logos (ncaa-logos/<NCAA.com name>.svg, from data/ncaa/team_logos.csv) are bundled too, for
the NCAA cards: NCAA.com's SVGs can't be drawn into an image from its own server either.
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LOGO = "https://assets.leaguestat.com/pwhl/logos/{}.png"  # as logoUrlLarge in src/components/stats.js
NCAA_LOGO = "https://www.ncaa.com/sites/default/files/images/logos/schools/{}/{}.svg"  # as ncaaLogoUrl, src/components/ncaa.js


def portraits():
    """{player_id: image_url} for every player who dressed (skaters and goalies) with a portrait URL."""
    rosters = pd.read_parquet(ROOT / "data" / "clean" / "game_rosters", columns=["player_id"])
    ids = set(rosters["player_id"])
    players = pd.read_parquet(ROOT / "data" / "clean" / "players.parquet", columns=["player_id", "image_url"])
    p = players[players["player_id"].isin(ids) & players["image_url"].notna()]
    return {int(i): u for i, u in zip(p["player_id"], p["image_url"])}


def logos():
    """{team_id: logo URL} for every team."""
    teams = pd.read_parquet(ROOT / "data" / "clean" / "teams.parquet", columns=["team_id"])["team_id"]
    return {int(t): LOGO.format(int(t)) for t in teams}


def ncaa_logos():
    """{NCAA.com name: (dark-background, light-background) logo URLs} for every NCAA team in
    data/ncaa/team_logos.csv."""
    f = ROOT / "data" / "ncaa" / "team_logos.csv"
    seos = pd.read_csv(f)["ncaa_seo"].dropna().unique() if f.exists() else []
    return {s: (NCAA_LOGO.format("bgd", s), NCAA_LOGO.format("bgl", s)) for s in seos}


def members():
    """[(name in the zip, URL)]: portraits/<player_id>.jpg, logos/<team_id>.png and
    ncaa-logos/<NCAA.com name>.svg (dark background), ncaa-logos/light/<NCAA.com name>.svg."""
    return ([(f"portraits/{p}.jpg", u) for p, u in sorted(portraits().items())]
            + [(f"logos/{t}.png", u) for t, u in sorted(logos().items())]
            + [(f"ncaa-logos/{s}.svg", d) for s, (d, _) in sorted(ncaa_logos().items())]
            + [(f"ncaa-logos/light/{s}.svg", li) for s, (_, li) in sorted(ncaa_logos().items())])
