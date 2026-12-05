#!/usr/bin/env python3
"""
Train the NCAA two-stage xG model and save it to models/. Run by hand, not in CI:

  python xg/ncaa_train.py --version v1               # fit + save
  python xg/ncaa_train.py --version v2 --promote     # ... and make it the model ncaa_score.py uses

  stage 1  P(on goal | unblocked attempt)      empty_net is a feature
  stage 2  P(goal | on goal, goalie in net)    empty-net shots on goal are not training rows
                                               (they get 1 when scored)
Rows: unblocked attempts in training seasons, games that pass location QC, venue-adjusted
locations (xg/ncaa_venue.py), no penalty shots, no exhibitions. Same XGBoost setup as
xg/train.py: 5-fold CV grouped by game; early stopping picks each fold's rounds, the final
model uses their median; metrics are out of fold.

Features: location (distance, angle, depth, |lateral|, behind the net), strength (from
power-play start / end events), own goalie pulled, period, time remaining, score, previous
event (faceoff / penalty / goalie change / the previous shot's result: saves and blocks
are not in the sequence), time / distance / speed / angular speed from it (angular speed
on recorded locations; added in v2, 2026-12-04: stage 1 log loss -3.0e-4, stage 2 -1.9e-4), rebound (<= 3 s after a same-team
shot on goal), royal road (rebound-only proxy: no passes in the feed). Not available:
shot type, handedness, skater counts.

Saved: models/ncaa_xg_<version>_stage1.json, _stage2.json, .meta.json (features, levels,
rounds, CV metrics); models/ncaa_current.txt with --promote or for the first model.
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.model_selection import GroupKFold

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ncaa_venue as V  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
TRAIN_SEASONS = ["2025-26"]
SEED = 20261203
PARAMS = {"objective": "binary:logistic", "eval_metric": "logloss", "tree_method": "hist",
          "learning_rate": 0.03, "max_depth": 4, "min_child_weight": 10, "subsample": 0.8,
          "colsample_bytree": 0.8, "reg_lambda": 1.0, "max_cat_to_onehot": 8, "seed": SEED}
LEVELS = {"strength": ["EV", "PP", "SH"],
          "prev_event": ["none", "faceoff", "penalty", "keeperchange", "shot_on_goal", "shot_offtarget",
                         "shot_onpipe", "shot_blocked", "goal"]}
BASE = ["distance_ft", "angle_deg", "x_from_goal_ft", "y_abs_ft", "behind_net", "strength", "own_goalie_pulled",
        "period", "time_remaining_s", "score_diff", "prev_event", "prev_same_team", "secs_since_prev",
        "prev_dist_ft", "prev_to_shot_speed_ft_s", "prev_to_shot_angle_speed_deg_s", "is_rebound_3s", "royal_road"]
STAGE1 = BASE + ["empty_net"]
STAGE2 = BASE


def frame(df, feats):
    X = df[feats].copy()
    for c, lv in LEVELS.items():
        if c in X:
            fill = "none" if c == "prev_event" else "EV"
            X[c] = pd.Categorical(X[c].where(X[c].isin(lv), fill), categories=lv)
    return X


def model_rows(adj, seasons):
    return adj[adj.season.isin(seasons) & adj.loc_ok & adj.unblocked.eq(1) & ~adj.penalty_shot
               & ~adj.game_type.str.contains("Exhibition")].reset_index(drop=True)


def cv_fit(df, feats, y):
    X, Y, groups = frame(df, feats), df[y].values, df.game_key.values
    oof, rounds = np.zeros(len(df)), []
    for tr, te in GroupKFold(n_splits=5).split(X, Y, groups):
        dtr = xgb.DMatrix(X.iloc[tr], Y[tr], enable_categorical=True)
        dte = xgb.DMatrix(X.iloc[te], Y[te], enable_categorical=True)
        b = xgb.train(PARAMS, dtr, 3000, evals=[(dte, "te")], early_stopping_rounds=100, verbose_eval=False)
        oof[te] = b.predict(dte, iteration_range=(0, b.best_iteration + 1))
        rounds.append(b.best_iteration + 1)
    n = int(np.median(rounds))
    model = xgb.train(PARAMS, xgb.DMatrix(X, Y, enable_categorical=True), n)
    metrics = dict(rows=len(df), base_rate=round(float(Y.mean()), 5), rounds=n,
                   cv_logloss=round(log_loss(Y, oof), 5),
                   base_logloss=round(log_loss(Y, np.full(len(Y), Y.mean())), 5),
                   cv_auc=round(roc_auc_score(Y, oof), 4), pred_over_actual=round(oof.sum() / Y.sum(), 4))
    return model, oof, metrics


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--promote", action="store_true")
    ap.add_argument("--seasons", nargs="+", default=TRAIN_SEASONS)
    a = ap.parse_args()
    stem = MODELS / f"ncaa_xg_{a.version}"
    if Path(f"{stem}.meta.json").exists():
        sys.exit(f"{stem}.meta.json exists: use a new version name")
    adj, venues = V.prepare()
    s = model_rows(adj, a.seasons)
    m1, p1, met1 = cv_fit(s, STAGE1, "on_goal")
    print("stage 1", met1)
    og = s[s.on_goal.eq(1) & s.empty_net.eq(0)].copy()
    m2, p2, met2 = cv_fit(og, STAGE2, "is_goal")
    print("stage 2", met2)
    # combined, out of fold: stage-2 OOF for shots on goal, final stage 2 elsewhere (not its training rows)
    s["p2"] = m2.predict(xgb.DMatrix(frame(s, STAGE2), enable_categorical=True))
    s.loc[og.index, "p2"] = p2
    s.loc[s.empty_net.eq(1), "p2"] = 1.0
    fxg = p1 * s.p2.values
    met = dict(sum_fxg=round(float(fxg.sum()), 1), goals=int(s.is_goal.sum()),
               auc=round(roc_auc_score(s.is_goal, fxg), 4), logloss=round(log_loss(s.is_goal, fxg.clip(1e-6, 1 - 1e-6)), 5))
    print("combined (FxG)", met)
    MODELS.mkdir(exist_ok=True)
    m1.save_model(f"{stem}_stage1.json")
    m2.save_model(f"{stem}_stage2.json")
    json.dump({"version": a.version, "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "seasons": a.seasons, "stage1_features": STAGE1, "stage2_features": STAGE2, "levels": LEVELS,
               "params": PARAMS, "xgboost_version": xgb.__version__, "venues_adjusted": len(venues),
               "stage1": met1, "stage2": met2, "combined": met}, open(f"{stem}.meta.json", "w"), indent=1)
    cur = MODELS / "ncaa_current.txt"
    if a.promote or not cur.exists():
        cur.write_text(a.version + "\n")
        print("ncaa_current.txt ->", a.version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
