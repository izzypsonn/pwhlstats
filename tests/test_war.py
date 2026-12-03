"""Tests for war/war.py (skater Net Impact): unit tests on the shrinkage and centring, and
data checks on data/war when it exists."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "war"))
import war as W  # noqa: E402

OUT = ROOT / "data" / "war"


def test_centre_is_zero_on_weighted_average_and_fills_missing():
    d = pd.DataFrame({"season_year": [1] * 4, "pos": ["F", "F", "F", "D"],
                      "x": [1.0, 3.0, np.nan, 5.0], "w": [1.0, 3.0, 2.0, 1.0]})
    c = W.centre(d, "x", "w").sort_index()
    assert np.isclose(np.average(c.loc[[0, 1]], weights=[1, 3]), 0)
    assert c.loc[2] == 0 and c.loc[3] == 0  # missing -> average; lone D centred on itself


def test_penalty_shrinkage_pulls_small_samples_harder():
    rng = np.random.default_rng(0)
    n = 400
    hours = np.r_[np.full(n // 2, 1.0), np.full(n // 2, 20.0)]
    rate = rng.gamma(4, 0.25, n)  # true rates around 1 per hour
    pen = pd.DataFrame({"season_year": 2024, "player_id": np.arange(n), "pos": "F",
                        "hours": hours, "n": rng.poisson(rate * hours).astype(float)})
    out, k = W.shrink_penalties(pen)
    raw = out["n"] / out["hours"]
    small, big = out["hours"] == 1, out["hours"] == 20
    assert 0.5 < k[False] < 50
    assert (out.loc[small, "post"] - out.loc[small, "mu"]).abs().mean() < (raw[small] - out.loc[small, "mu"]).abs().mean()
    # long-sample estimates move more with the data than short-sample ones
    assert np.corrcoef(out.loc[big, "post"], raw[big])[0, 1] > np.corrcoef(out.loc[small, "post"], raw[small])[0, 1]


def test_war_writes_only_to_data_war():
    src = (ROOT / "war" / "war.py").read_text()
    assert "to_parquet" not in src.replace("pq.write_table", "")
    assert 'OUT_DIR = ROOT / "data" / "war"' in src


needs_output = pytest.mark.skipif(not (OUT / "war.meta.json").exists(), reason="no war output")


@pytest.fixture(scope="module")
def output():
    return pd.read_parquet(OUT / "skater_war.parquet"), json.loads((OUT / "war.meta.json").read_text())


@needs_output
def test_one_row_per_player_and_season(output):
    d, _ = output
    assert not d.duplicated(["season_year", "player_id"]).any()
    assert d["pos"].isin(["F", "D"]).all()


@needs_output
def test_components_add_up(output):
    d, _ = output
    gaa = d[[f"gaa_{c}" for c in W.COMPONENTS]].sum(axis=1)
    assert np.allclose(gaa, d["gaa60"], atol=1e-6)
    z = d[[f"ni_{c}" for c in W.COMPONENTS]].sum(axis=1)
    assert np.allclose(z, d["net_impact"], atol=1e-6)


@needs_output
def test_regulars_are_standardised(output):
    d, meta = output
    for yr, g in d.groupby("season_year"):
        reg = g[g["regular"]]
        s = meta["seasons"][str(yr)]
        assert len(reg) == W.SKATERS_PER_TEAM * s["teams"] == s["regulars"]
        assert abs(reg["net_impact"].mean()) < 1e-6 and abs(reg["net_impact"].std() - W.SCALE) < 1e-6
        assert reg["toi_s"].min() >= g.loc[~g["regular"], "toi_s"].max()  # regulars = most TOI


@needs_output
def test_components_centred_per_season_and_position(output):
    d, _ = output
    for _, g in d.groupby(["season_year", "pos"]):
        for c, w in (("off", "toi_5v5_s"), ("def", "toi_5v5_s"), ("pen", "toi_s")):
            m = g[w] > 0
            assert abs(np.average(g.loc[m, f"gaa_{c}"], weights=g.loc[m, w])) < 1e-6


@needs_output
def test_average_game_is_sane(output):
    _, meta = output
    a = meta["average_game"]
    assert 0.75 < a["w_5v5"] < 0.9 and 0.04 < a["w_pp"] < 0.12 and abs(a["w_pp"] - a["w_pk"]) < 1e-9
    assert 0.03 < a["net_pp_xg_per_min"] < 0.15
    assert a["shots60"]["F"] > a["shots60"]["D"] > 0
    assert 0 < meta["penalty_shots_linked"] <= meta["penalty_shots"]


@needs_output
def test_ratings_in_a_sane_range(output):
    d, _ = output
    assert d["net_impact"].notna().all() and d["net_impact"].abs().max() < 6 * W.SCALE
    assert d["gaa60"].abs().max() < 1
