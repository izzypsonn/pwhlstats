#!/usr/bin/env python3
"""
Score every NCAA shot attempt with the committed two-stage model (models/ncaa_current.txt).
Weekly job, after ingest/ncaa_normalize.py:

  python xg/ncaa_score.py

Per attempt (data/ncaa/xg/shot_xg/season=YYYY-YY.parquet):
  p_on_goal   stage 1, P(on goal | unblocked)                     unblocked attempts
  p_goal_on   stage 2, P(goal | on goal); 1 at an empty net        unblocked attempts
  sxg         stage 2 on shots on goal (p_goal_on if on goal, else 0)
  fxg         combined, p_on_goal * p_goal_on, on unblocked attempts (0 if blocked)
  Penalty shots bypass the model: sxg = fxg = PENALTY_SHOT_XG.
  Games failing location QC (xg/ncaa_venue.py) get NaN: no location-based xG (xg_ok = False).
Goalie stats use sxg (shots on goal with the goalie in net); team stats carry both.
Also writes data/ncaa/xg/venue_shifts.csv (each venue's median adjustment).

Past seasons are frozen: only the current season's file is rewritten. A past season is scored
again only when its file is missing or was scored with a different model version, or with
--rescore-past. (The venue adjustment pools every season, so without this a finished season's
xG would drift a little every week.)

Usage: python xg/ncaa_score.py [--rescore-past]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ncaa_venue as V  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ingest"))
from ncaa_io import write_by_season  # noqa: E402
from ncaa_train import frame  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
OUT = ROOT / "data" / "ncaa" / "xg"
PENALTY_SHOT_XG = 0.33


def seasons_to_write(seasons, ver, rescore_past=False):
    """The current (latest) season, plus any past season that is missing or on another model."""
    seasons = sorted(seasons)
    if rescore_past:
        return seasons
    out = [seasons[-1]]
    for s in seasons[:-1]:
        f = OUT / "shot_xg" / f"season={s}.parquet"
        if not f.exists() or set(pd.read_parquet(f, columns=["model_version"]).model_version) != {ver}:
            out.append(s)
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rescore-past", action="store_true", help="also rewrite finished seasons' xG")
    a = ap.parse_args()
    ver = (MODELS / "ncaa_current.txt").read_text().strip()
    stem = MODELS / f"ncaa_xg_{ver}"
    meta = json.load(open(f"{stem}.meta.json"))
    m1, m2 = xgb.Booster(), xgb.Booster()
    m1.load_model(f"{stem}_stage1.json"); m2.load_model(f"{stem}_stage2.json")
    adj, venues = V.prepare()
    u = adj.unblocked.eq(1) & ~adj.penalty_shot
    p1 = m1.predict(xgb.DMatrix(frame(adj, meta["stage1_features"]), enable_categorical=True))
    p2 = m2.predict(xgb.DMatrix(frame(adj, meta["stage2_features"]), enable_categorical=True))
    p2 = np.where(adj.empty_net.eq(1), 1.0, p2)
    adj["p_on_goal"] = np.where(u, p1, np.nan)
    adj["p_goal_on"] = np.where(u, p2, np.nan)
    adj["sxg"] = np.where(adj.on_goal.eq(1) & u, p2, 0.0)
    adj["fxg"] = np.where(u, p1 * p2, np.where(adj.unblocked.eq(0), 0.0, np.nan))
    adj.loc[adj.penalty_shot, ["sxg", "fxg"]] = PENALTY_SHOT_XG
    adj["xg_ok"] = adj.loc_ok
    adj.loc[~adj.loc_ok, ["p_on_goal", "p_goal_on", "sxg", "fxg"]] = np.nan
    adj["model_version"] = ver
    keep = ["game_key", "season", "date", "seq", "period", "el", "side", "team", "opponent", "venue", "person_id",
            "goalie_id", "result", "is_goal", "unblocked", "on_goal", "penalty_shot", "empty_net", "own_goalie_pulled",
            "strength", "score_diff", "x_from_goal_ft", "y_ft", "distance_ft", "angle_deg", "x_from_goal_ft_rec",
            "y_abs_ft_rec", "xg_ok", "p_on_goal", "p_goal_on", "sxg", "fxg", "model_version"]
    OUT.mkdir(parents=True, exist_ok=True)
    write = seasons_to_write(adj.season.unique(), ver, a.rescore_past)
    n = write_by_season(adj[keep], OUT / "shot_xg", seasons=write)
    print(f"seasons scored: {', '.join(write)} (others frozen)")
    (OUT / "shot_xg.parquet").unlink(missing_ok=True)   # pre-split single file
    print(f"shot_xg season files rewritten: {n}")
    venues.round(2).to_csv(OUT / "venue_shifts.csv", index=False)
    ok = adj[adj.xg_ok & ~adj.penalty_shot]
    for season, d in ok.groupby("season"):
        print(f"{season}: {d.game_key.nunique()} games, goals {int(d.is_goal.sum())}, "
              f"FxG {d.fxg.sum():.1f}, SxG {d.sxg.sum():.1f}")
    print(f"games without location-based xG: {adj[~adj.xg_ok].game_key.nunique()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
