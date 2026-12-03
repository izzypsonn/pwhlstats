"""Tests for current teams (stats/rosters.py) and the ingest's rosters for upcoming
seasons (ingest/pwhl_ingest.py update_rosters). No network."""
import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pwhl_ingest as pi  # noqa: E402
from stats import rosters as R  # noqa: E402

PRE, REG = 10, 11


def _apps(rows):
    return pd.DataFrame(rows, columns=["player_id", "team_id", "season_id", "date", "game_id"])


def _rosters(rows):
    return pd.DataFrame(rows, columns=["season_id", "team_id", "player_id"])


def test_sources_in_priority_order():
    apps = _apps([
        (1, 5, REG, "2026-12-10", 100),  # 1: regular-season game beats everything
        (2, 7, PRE, "2026-11-25", 50),   # 2: preseason game, but on a regular-season roster
        (3, 7, PRE, "2026-11-22", 40),   # 3: two preseason games, the latest counts
        (3, 8, PRE, "2026-11-28", 60),
    ])
    rosters = _rosters([
        (REG, 9, 1), (REG, 9, 2),        # 2 -> roster team 9
        (PRE, 4, 3),                     # 3 settled by games
        (PRE, 6, 5),                     # 5: preseason roster only
        (PRE, 6, 6), (PRE, 7, 6),        # 6: on two preseason rosters, no game: unknown
    ])
    got = R.pick_current(apps, rosters, [PRE]).set_index("player_id")
    assert got.loc[1, "team_id"] == 5 and got.loc[1, "source"] == "game"
    assert got.loc[2, "team_id"] == 9 and got.loc[2, "source"] == "roster"
    assert got.loc[3, "team_id"] == 8 and got.loc[3, "source"] == "preseason"
    assert got.loc[5, "team_id"] == 6 and got.loc[5, "source"] == "pre_roster"
    assert 6 not in got.index


def test_latest_regular_season_game_wins_after_a_trade():
    apps = _apps([(1, 5, REG, "2026-12-10", 100), (1, 9, REG, "2027-01-15", 300)])
    got = R.pick_current(apps, _rosters([(REG, 5, 1)]), [PRE]).set_index("player_id")
    assert got.loc[1, "team_id"] == 9


def _roster_payload(pids):
    return {"SiteKit": {"Roster": [{"player_id": str(p), "first_name": "A", "last_name": "B"} for p in pids]}}


def test_upcoming_season_rosters_fetched_and_unpublished_ones_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(pi, "RAW", tmp_path)
    sched = pd.DataFrame({"game_id": ["1", "2"], "home_team": ["1", "2"], "visiting_team": ["3", "1"],
                          "final": ["0", "0"], "game_status": ["", ""]})
    published = {1: [11, 12], 2: [], 3: [31]}  # team 2 not published yet
    calls = []

    def fake_fetch(season_id, team_id):
        calls.append((season_id, team_id))
        return _roster_payload(published[team_id])

    monkeypatch.setattr(pi, "fetch_roster", fake_fetch)
    end = {"11": pd.Timestamp("2027-04-19")}
    pi.update_rosters({"11": sched}, {"11": pd.DataFrame(columns=pi.PAYLOAD_COLS)}, end,
                      date(2026, 12, 3), "now", 0)
    assert sorted(t for _, t in calls) == [1, 2, 3]  # every scheduled team, no games played yet
    stored = pd.read_parquet(pi.roster_path("11"))
    assert sorted(stored["team_id"]) == [1, 3]
    assert [int(p["player_id"]) for p in pi.roster_players(json.loads(
        stored.set_index("team_id").loc[1, "payload"]))] == [11, 12]


def test_finished_season_without_games_is_not_fetched(tmp_path, monkeypatch):
    monkeypatch.setattr(pi, "RAW", tmp_path)
    sched = pd.DataFrame({"game_id": ["1"], "home_team": ["1"], "visiting_team": ["2"],
                          "final": ["0"], "game_status": [""]})
    monkeypatch.setattr(pi, "fetch_roster", lambda *a: (_ for _ in ()).throw(AssertionError("fetched")))
    pi.update_rosters({"9": sched}, {"9": pd.DataFrame(columns=pi.PAYLOAD_COLS)},
                      {"9": pd.Timestamp("2026-05-28")}, date(2026, 12, 3), "now", 0)
    assert not pi.roster_path("9").exists()
