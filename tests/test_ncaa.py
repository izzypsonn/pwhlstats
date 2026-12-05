"""NCAA data checks: the parsed feed and the stat tables reconcile with USCHO's box scores.
Skipped when data/ncaa/clean hasn't been built."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "ncaa" / "clean"
pytestmark = pytest.mark.skipif(not (CLEAN / "games").exists(), reason="NCAA data not built")


@pytest.fixture(scope="module")
def tables():
    import sys
    sys.path.insert(0, str(ROOT))
    from stats.ncaa_tables import build
    return build()[0]


@pytest.fixture(scope="module")
def clean():
    return {k: pd.read_parquet(CLEAN / k) for k in ("games", "shots", "goals", "goalie_box")}


def share(a, b, tol=0):
    return float(((a - b).abs() <= tol).mean())


def test_goal_duplicates_removed(clean):
    s, g = clean["shots"], clean["goals"]
    # every goal is a goal row in shots, not also an on-target shot by the same shooter within 2 s
    goals = s[s.is_goal.eq(1)]
    assert abs(len(goals) - len(g)) / len(g) < 0.01


def test_team_goals_match_final_score(tables, clean):
    tg = tables["team_games"]
    st = tables["team_stats"].groupby(["game_key", "team"]).gf.sum()
    j = tg.set_index(["game_key", "team"]).join(st.rename("gf_pbp")).fillna(0)
    assert share(j.gf, j.gf_pbp) > 0.97


def test_team_shots_on_goal_match_box(clean):
    gm, s = clean["games"], clean["shots"]
    saved_or_goal = s[s.on_goal.eq(1)].groupby(["game_key", "side"]).size()
    rows = []
    for side in "HV":
        b = gm.set_index("game_key")[f"{side.lower()}_box_shots"]
        rows.append(pd.DataFrame({"box": b, "pbp": saved_or_goal.xs(side, level=1).reindex(b.index).fillna(0)}))
    j = pd.concat(rows).dropna()
    # the box counts saves + goals; the feed's on-target shots with no save logged (~1%) are extra
    assert share(j.box, j.pbp, tol=2) > 0.95
    assert abs(j.pbp.sum() / j.box.sum() - 1) < 0.02


def test_skater_goals_add_up(tables):
    sk = tables["skater_stats"].groupby("game_key").g.sum()
    tm = tables["team_stats"].groupby("game_key").gf.sum()
    j = pd.concat([sk, tm], axis=1, keys=["sk", "tm"]).fillna(0)
    assert share(j.sk, j.tm) > 0.97


def test_goalie_saves_match_box(tables, clean):
    gs = tables["goalie_stats"].groupby(["person_id", "game_key"])[["sa", "ga"]].sum()
    b = clean["goalie_box"].set_index(["person_id", "game_key"])[["saves", "goals_against"]]
    j = b.join(gs, how="outer").fillna(0)
    assert share(j.saves, j.sa - j.ga, tol=1) > 0.95
    assert share(j.goals_against, j.ga) > 0.95


def test_team_toi_is_game_length(tables):
    toi = tables["team_stats"].groupby(["game_key", "team"]).toi.sum()
    assert ((toi > 3500) & (toi < 5000)).mean() > 0.97


def test_xg_calibrated(clean):
    x = pd.read_parquet(ROOT / "data" / "ncaa" / "xg" / "shot_xg")
    x = x[x.season.eq("2025-26") & x.xg_ok & ~x.penalty_shot]
    assert abs(x.fxg.sum() / x.is_goal.sum() - 1) < 0.03
    sog = x[x.on_goal.eq(1)]
    assert abs(sog.sxg.sum() / sog.is_goal.sum() - 1) < 0.03
    assert x.fxg.between(0, 1).all() and x.sxg.between(0, 1).all()


def test_every_team_has_a_logo_name(tables):
    # a new program needs a line in data/ncaa/team_logos.csv (team, NCAA.com name)
    missing = tables["teams"][tables["teams"].ncaa_seo.isna()].team.tolist()
    assert not missing, f"add to data/ncaa/team_logos.csv: {missing}"


def test_points_need_on_ice_goals(tables):
    # a player's points (penalty-shot goals aside) can't outnumber the goals she was on ice for
    st = tables["skater_stats"].groupby(["person_id", "game_key"])[["g", "psg", "a1", "a2", "gf"]].sum()
    assert ((st.g - st.psg + st.a1 + st.a2) <= st.gf).all()
