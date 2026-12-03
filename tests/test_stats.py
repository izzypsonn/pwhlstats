"""Data checks on the site's stat tables (stats/tables.py): the team, skater and
goalie tables must agree with each other and with the source data."""
import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SHOT_XG = ROOT / "data" / "xg" / "shot_xg.parquet"
pytestmark = pytest.mark.skipif(not SHOT_XG.exists(), reason="no data/xg/shot_xg.parquet")


@pytest.fixture(scope="module")
def built():
    from stats import tables as T
    return T.build()


def test_goals_reconcile(built):
    t, meta = built
    goals = duckdb.sql(f"""
        SELECT count(*) FROM read_parquet('{(ROOT / 'data/clean/events').as_posix()}/*.parquet') e
        JOIN read_parquet('{(ROOT / 'data/clean/games.parquet').as_posix()}') g USING (game_id)
        JOIN read_parquet('{(ROOT / 'data/clean/seasons.parquet').as_posix()}') s USING (season_id)
        WHERE e.event = 'goal' AND s.season_type IN ('regular', 'playoffs') AND g.final = 1 AND g.has_pbp = 1
    """).fetchall()[0][0]
    ts = t["team_stats"]
    assert ts["gf"].sum() == ts["ga"].sum() == goals
    assert t["skater_stats"]["g"].sum() == goals
    assert abs(ts["xgf"].sum() - ts["xga"].sum()) < 1e-6


def test_team_records(built):
    t, _ = built
    tg = t["team_games"]  # one row per team and game
    games = len(tg) / 2
    assert tg.groupby("game_id").size().eq(2).all()
    assert (tg[["w", "otw", "sow"]].sum().sum()) == games
    assert (tg[["l", "otl", "sol"]].sum().sum()) == games
    assert (tg["ppo"].sum(), tg["ppg"].sum()) == (tg["tsh"].sum(), tg["ppga"].sum())


def test_team_toi(built):
    t, _ = built
    per_game = t["team_stats"].groupby("team_id")["toi"].sum() / t["team_games"].groupby("team_id").size()
    assert per_game.between(59.5 * 60, 66 * 60).all()


def test_goalie_decisions(built):
    t, _ = built
    gg, tg = t["goalie_games"], t["team_games"]
    games = len(tg) / 2
    assert gg["w"].sum() == games
    assert gg["l"].sum() + gg["otl"].sum() == games
    assert gg["gs"].sum() == len(tg)  # one starter per team-game


def test_goalie_shots_match_team(built):
    """Goalie shots against = team shots against without empty-net shots."""
    t, _ = built
    en = duckdb.sql(f"SELECT count(*) FROM read_parquet('{SHOT_XG.as_posix()}') x "
                    f"WHERE xg_source = 'empty_net' AND game_id IN "
                    f"(SELECT game_id FROM read_parquet('{(ROOT / 'data/clean/games.parquet').as_posix()}') g "
                    f"JOIN read_parquet('{(ROOT / 'data/clean/seasons.parquet').as_posix()}') s USING (season_id) "
                    f"WHERE s.season_type IN ('regular', 'playoffs') AND g.final = 1 AND g.has_pbp = 1)"
                    ).fetchall()[0][0]
    assert t["goalie_stats"]["sa"].sum() == t["team_stats"]["sa"].sum() - en


def test_rate_rows_have_toi(built):
    """Skater rows from games without shift data carry no TOI (rates use shift_ok = 1)."""
    t, _ = built
    sk = t["skater_stats"].merge(t["games"][["game_id", "shift_ok"]], on="game_id")
    assert (sk.loc[sk["shift_ok"] == 0, "toi"] == 0).all()
    assert sk.loc[sk["shift_ok"] == 1, "toi"].sum() > 0


def test_elimination_rule():
    """Gold race elimination: max-flow check on remaining games (3 points per game)."""
    from stats import tables as T
    pts = {1: 30, 2: 30, 3: 30, 4: 30, 5: 20}
    assert T._eliminated(5, pts, [(5, 1)] * 3) is True       # best 29 < four teams at 30
    assert T._eliminated(5, pts, [(5, 1)] * 4) is False      # best 32: passes 2, 3 and 4
    # a tie on points counts as alive
    assert T._eliminated(5, {1: 30, 2: 30, 3: 30, 4: 27, 5: 27}, [(5, 4)]) is False
    # only the flow decides: two pairs each still play twice (6 points per pair); for
    # one spot (1 team may pass team 5 at 30), the other pair can't keep both at 30
    pts = {1: 28, 2: 28, 3: 28, 4: 28, 5: 30}
    assert T._eliminated(5, pts, [(1, 2), (1, 2), (3, 4), (3, 4)], spots=2) is True
    assert T._eliminated(5, pts, [(1, 2), (1, 2), (3, 4)], spots=2) is False


def test_gold_race(built):
    t, _ = built
    gold = t["team_gold"]
    pts = (t["team_games"].merge(t["games"][["game_id", "season_id"]], on="game_id")
           .groupby(["team_id", "season_id"], as_index=False)["pts"].sum())
    gold = gold.merge(pts, on=["team_id", "season_id"])
    assert (gold.loc[gold["gold"] == 0, "gold_pts"].isna()).all()
    assert (gold.loc[gold["gold"] == 1, "gold_pts"].notna()).all()
    assert (gold["gold_pts"].fillna(0) <= gold["pts"]).all()


# Official final 2026 Gold Plan standings (thepwhl.com/en/2026-pwhl-draft-order-gold-plan-standings):
# team -> (Gold Plan points, W-OTW-OTL-L after elimination, elimination date); Toronto "n/a" = no games left.
OFFICIAL_GOLD_2026 = {
    "VAN": (5, (1, 1, 0, 0), "2026-04-18"),
    "SEA": (5, (1, 0, 2, 0), "2026-04-14"),
    "NY": (0, (0, 0, 0, 1), "2026-04-21"),
    "TOR": (0, (0, 0, 0, 0), "2026-04-25"),
}


def test_gold_race_matches_league_2026(built):
    t, _ = built
    seasons = t["seasons"]
    sid = seasons.loc[(seasons["season_year"] == 2026) & (seasons["season_type"] == "regular"), "season_id"]
    if sid.empty:
        pytest.skip("no 2025-26 regular season in the data")
    abbr = t["teams"].set_index("team_id")["abbr"]
    tg = t["team_gold"][t["team_gold"]["season_id"] == sid.iloc[0]].assign(team=lambda d: d["team_id"].map(abbr))
    race = tg[tg["gold"] == 1].set_index("team")
    assert set(race.index) == set(OFFICIAL_GOLD_2026)
    for team, (pts, rec, date) in OFFICIAL_GOLD_2026.items():
        r = race.loc[team]
        assert r["gold_pts"] == pts, team
        assert tuple(int(r[f"gold_{k}"]) for k in ("w", "otw", "otl", "l")) == rec, team
        assert r["elim_date"] == date, team


def test_per_game_tables(built):
    """Every stat row belongs to a game in the games table; skater / goalie stat rows
    have a player-game row giving their team."""
    t, _ = built
    games = set(t["games"]["game_id"])
    for name in ("skater_stats", "goalie_stats", "team_stats", "skater_games", "goalie_games", "team_games"):
        assert set(t[name]["game_id"]) <= games, name
    for stats, pg in (("skater_stats", "skater_games"), ("goalie_stats", "goalie_games")):
        keys = set(zip(t[pg]["player_id"], t[pg]["game_id"]))
        assert set(zip(t[stats]["player_id"], t[stats]["game_id"])) <= keys, stats
