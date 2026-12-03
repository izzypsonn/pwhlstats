"""Data checks on the team cards (stats/cards.py): card numbers must match the Teams
page tables (stats/tables.py), and every eligible team-season must have a card."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SHOT_XG = ROOT / "data" / "xg" / "shot_xg.parquet"
pytestmark = pytest.mark.skipif(not SHOT_XG.exists(), reason="no data/xg/shot_xg.parquet")


@pytest.fixture(scope="module")
def cards():
    from stats import cards as C
    return C.build()


@pytest.fixture(scope="module")
def tables():
    from stats import tables as T
    return T.build()[0]


def test_every_eligible_team_season_has_a_card(cards):
    from stats import cards as C
    want = {(int(r.season_id), int(r.team_id)) for r in C.card_seasons().itertuples()}
    got = {(c["season_id"], c["team_id"]) for c in cards["cards"]}
    assert want == got and len(got) > 0


def test_rates_match_teams_page(cards, tables):
    # card season_ids are regular seasons, so this compares regular-season games only
    ts = tables["team_stats"].merge(tables["games"][["game_id", "season_id"]], on="game_id")
    for c in cards["cards"]:
        reg = ts[(ts["season_id"] == c["season_id"]) & (ts["team_id"] == c["team_id"])]
        r = reg.groupby("sit")[["toi", "xgf", "xga"]].sum()
        assert c["xgf60"] == pytest.approx(r.loc["5v5", "xgf"] / r.loc["5v5", "toi"] * 3600, abs=1e-3)
        assert c["xga60"] == pytest.approx(r.loc["5v5", "xga"] / r.loc["5v5", "toi"] * 3600, abs=1e-3)
        assert c["pp_xgf60"] == pytest.approx(r.loc["PP", "xgf"] / r.loc["PP", "toi"] * 3600, abs=1e-3)
        assert c["pk_xga60"] == pytest.approx(r.loc["PK", "xga"] / r.loc["PK", "toi"] * 3600, abs=1e-3)


def test_maps_shape_and_league_average(cards):
    g = cards["grid"]
    for c in cards["cards"]:
        for v in c["maps"].values():
            assert len(v) == g["nx"] * g["ny"]
    # team-minus-league maps average out over a season's teams (time-weighted), so
    # their plain mean over teams should be near 0 relative to the scale
    for sid in {c["season_id"] for c in cards["cards"]}:
        off = np.mean([c["maps"]["ev_off"] for c in cards["cards"] if c["season_id"] == sid], axis=0)
        assert np.abs(off).max() / cards["store"]["ev"] < cards["scales"]["ev"] / 2
