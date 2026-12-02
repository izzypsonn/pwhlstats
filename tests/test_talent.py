"""Tests for xg/talent.py (shooting / goaltending talent): unit tests on synthetic
shots, the separation from RAPM, and data checks on data/talent when it exists."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "xg"))
import talent as T  # noqa: E402

OUT = ROOT / "data" / "talent"


def _synthetic(n_shooters=60, n_goalies=8, n=30000, seed=0):
    rng = np.random.default_rng(seed)
    s_eff = rng.normal(0, 0.4, n_shooters)
    g_eff = rng.normal(0, 0.3, n_goalies)
    si = rng.integers(n_shooters, size=n)
    gi = rng.integers(n_goalies, size=n)
    xg = rng.uniform(0.02, 0.3, n)
    p = T.sigmoid(T.logit(xg) + s_eff[si] + g_eff[gi])
    d = pd.DataFrame({"game_id": np.arange(n) // 60, "shooter_id": si + 1000, "goalie_id": gi + 5000,
                      "xg": xg, "is_goal": (rng.random(n) < p).astype(int)})
    return d, s_eff, g_eff


def test_fit_recovers_shooter_and_goalie_effects():
    d, s_eff, g_eff = _synthetic()
    s = T.Season(d)
    b, _ = s.fit(np.arange(len(s.y)), 1.0, 1.0, np.zeros(s.k))
    assert np.corrcoef(b[1:1 + s.ns], s_eff)[0, 1] > 0.9
    assert np.corrcoef(b[1 + s.ns:], g_eff)[0, 1] > 0.9


def test_player_without_shots_stays_at_prior():
    d, _, _ = _synthetic(n=5000)
    s = T.Season(d)
    b0 = s.prior({1000: 0.3}, {5000: -0.2})
    rows = np.flatnonzero((d["shooter_id"] != 1000) & (d["goalie_id"] != 5000))
    b, _ = s.fit(rows, 10.0, 10.0, b0)
    assert np.isclose(b[1], 0.3) and np.isclose(b[1 + s.ns], -0.2)


def test_xg_alone_is_reproduced_with_huge_lambdas():
    d, _, _ = _synthetic(n=5000)
    s = T.Season(d)
    b, _ = s.fit(np.arange(len(s.y)), 1e12, 1e12, np.zeros(s.k))
    assert np.abs(b[1:]).max() < 1e-6


def test_rapm_never_refers_to_talent():
    """RAPM must stay on plain xG: no shooting / goaltending talent anywhere in rapm/."""
    for f in (ROOT / "rapm").glob("*.py"):
        assert "talent" not in f.read_text(encoding="utf-8").lower(), f.name


def test_talent_writes_only_to_data_talent():
    assert T.OUT_DIR == ROOT / "data" / "talent"
    src = (ROOT / "xg" / "talent.py").read_text(encoding="utf-8")
    assert "shot_xg.parquet" in src and src.count("write_table") == 1


needs_output = pytest.mark.skipif(not (OUT / "talent.meta.json").exists(), reason="no talent output")


@pytest.fixture(scope="module")
def output():
    return (pd.read_parquet(OUT / "shooting_talent.parquet"), pd.read_parquet(OUT / "goaltending_talent.parquet"),
            json.loads((OUT / "talent.meta.json").read_text()))


@needs_output
def test_one_row_per_player_and_season(output):
    s, g, _ = output
    for t in (s, g):
        assert not t.duplicated(["season_year", "player_id"]).any()
        assert t["player"].notna().all()


@needs_output
def test_counts_match_the_shot_table(output):
    s, g, meta = output
    shots = T.load_shots()
    for y, info in meta["seasons"].items():
        d = shots[shots["season_year"] == int(y)]
        for t, n, gl in ((s, "shots", "goals"), (g, "shots_faced", "goals_against")):
            ty = t[t["season_year"] == int(y)]
            assert ty[n].sum() == len(d) == info["shots"]
            assert ty[gl].sum() == d["is_goal"].sum()


@needs_output
def test_ratings_finite_signed_and_in_a_sane_range(output):
    s, g, _ = output
    assert np.isfinite(s["shooting_talent"]).all() and np.isfinite(g["goaltending_talent"]).all()
    assert s["shooting_talent"].abs().max() < 1.5 and g["goaltending_talent"].abs().max() < 1.0
    # goals added has the sign of the rating (positive = better, for goalies too)
    # (goals added can round to 0 for a player with a shot or two)
    for added, rating in ((s["shooting_goals_added"], s["shooting_talent"]),
                          (g["goals_saved_added"], g["goaltending_talent"])):
        assert (np.sign(added) * np.sign(rating) >= 0).all()
    assert np.allclose(g["gsax"], g["xg_against"] - g["goals_against"], atol=1e-4)


@needs_output
def test_qualified_flags_match_the_cutoffs(output):
    s, g, _ = output
    assert (s["qualified"] == (s["shots"] >= T.MIN_SHOTS["shooting"])).all()
    assert (g["qualified"] == (g["shots_faced"] >= T.MIN_SHOTS["goaltending"])).all()


@needs_output
def test_every_fitted_season_has_enough_games(output):
    s, _, meta = output
    assert sorted(meta["seasons"]) == sorted(str(y) for y in s["season_year"].unique())
    assert all(v["games"] >= T.MIN_GAMES for v in meta["seasons"].values())
