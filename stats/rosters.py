"""
Each player's current team, for the skater cards: players move in the off-season
(trades, free agency, expansion drafts) and a card should show the new team before
they play a regular-season game for it.

The newest league year is the latest season year (xg/features.py season_years: a
preseason in Nov/Dec belongs to the next year) with a stored roster or a final game.
Within it, a player's team is taken from the first source that has one:
  1. game       the latest regular-season or playoff game they dressed for
  2. roster     the regular-season roster (data/raw/rosters, pwhl_ingest.py)
  3. preseason  the latest preseason game they dressed for
  4. pre_roster the preseason roster
A player on more than one team's roster at the same level is skipped at that level
(moved mid-camp; a game settles it). Players in none of these have no current team
here; the page falls back to their last season's team. Preseason rosters can list
camp invites who are later cut.
"""
import json
import sys
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
for sub in ("xg", "ingest"):
    sys.path.insert(0, str(ROOT / sub))
import features as F  # noqa: E402
from pwhl_ingest import roster_players  # noqa: E402

RAW_ROSTERS = ROOT / "data" / "raw" / "rosters"
LEVELS = ["game", "roster", "preseason", "pre_roster"]  # most to least reliable


def roster_rows(season_ids):
    """(season_id, team_id, player_id) from the stored team rosters of these seasons."""
    rows = []
    for s in season_ids:
        p = RAW_ROSTERS / f"season={s}.parquet"
        if not p.exists():
            continue
        for t, text in pd.read_parquet(p)[["team_id", "payload"]].itertuples(index=False):
            for r in roster_players(json.loads(text)):
                rows.append((int(s), int(t), int(r["player_id"])))
    return pd.DataFrame(rows, columns=["season_id", "team_id", "player_id"]).drop_duplicates()


def appearances(season_ids):
    """(player_id, team_id, season_id, date, game_id) for every final game dressed in these seasons."""
    if not season_ids:
        return pd.DataFrame(columns=["player_id", "team_id", "season_id", "date", "game_id"])
    ids = ", ".join(str(int(s)) for s in season_ids)
    return duckdb.sql(f"""
        SELECT r.player_id,
               CASE r.side WHEN 'home' THEN g.home_team_id ELSE g.visiting_team_id END AS team_id,
               g.season_id, g.date_played AS date, g.game_id
        FROM {F._src('game_rosters')} r JOIN {F._src('games')} g USING (game_id)
        WHERE g.final = 1 AND g.season_id IN ({ids})
    """).df()


def pick_current(apps, rosters, preseason_ids):
    """player_id -> (team_id, source) by the LEVELS order. apps / rosters as above;
    preseason_ids: the season ids that are preseasons."""
    pre = set(preseason_ids)
    found = {}

    def take(df, level):
        for pid, team in df.itertuples(index=False):
            found.setdefault(int(pid), (int(team), level))

    def latest_game(a):
        a = a.sort_values(["date", "game_id"])
        return a.groupby("player_id").tail(1)[["player_id", "team_id"]]

    def one_team(r):
        n = r.groupby("player_id")["team_id"].nunique()
        return r[r["player_id"].isin(n[n == 1].index)].drop_duplicates("player_id")[["player_id", "team_id"]]

    is_pre_a = apps["season_id"].isin(pre)
    is_pre_r = rosters["season_id"].isin(pre)
    take(latest_game(apps[~is_pre_a]), "game")
    take(one_team(rosters[~is_pre_r]), "roster")
    take(latest_game(apps[is_pre_a]), "preseason")
    take(one_team(rosters[is_pre_r]), "pre_roster")
    return pd.DataFrame([(p, t, s) for p, (t, s) in found.items()], columns=["player_id", "team_id", "source"])


def current_teams():
    """DataFrame player_id, team_id, source, season_year (the league year it is for)."""
    s = pd.read_parquet(F.CLEAN / "seasons.parquet")[["season_id", "season_type"]]
    years = F.season_years()
    s["season_year"] = s["season_id"].map(years)
    rosters_all = roster_rows(s["season_id"])
    played = duckdb.sql(f"SELECT DISTINCT season_id FROM {F._src('games')} WHERE final = 1").df()["season_id"]
    have = set(rosters_all["season_id"]) | set(played)
    year = int(s.loc[s["season_id"].isin(have), "season_year"].max())
    ids = s.loc[s["season_year"] == year, "season_id"].tolist()
    pre_ids = s.loc[(s["season_year"] == year) & (s["season_type"] == "preseason"), "season_id"].tolist()
    out = pick_current(appearances(ids), rosters_all[rosters_all["season_id"].isin(ids)], pre_ids)
    return out.assign(season_year=year)


if __name__ == "__main__":
    c = current_teams()
    print(c["source"].value_counts().to_string())
    print(c.head())
