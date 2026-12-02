"""
Shooting talent and goaltending talent: how much a shooter scores, and how much a
goalie stops, beyond what the xG model expects from the shots, per season year
(regular season + playoffs). Runs in CI after rapm/fit.py; by hand:

  python xg/talent.py

What it measures. xG (data/xg/shot_xg.parquet) prices each shot on goal from where and
how it was taken. Talent is what is left: a shooter who keeps beating xG has
shooting talent; a goalie who keeps letting in fewer goals than xG has goaltending
talent. Both are estimated together, so a goalie is judged against the shooters
they faced and a shooter against the goalies they shot on. Limits:
  - shots on goal only (the feed has no missed shots): shooting talent is finishing
    on shots that reach the net, not accuracy or shot volume / quality (those are
    in xG and in RAPM);
  - it includes whatever about a player's shots the xG model doesn't see (screens,
    passes before the shot): "beyond xG", not pure skill;
  - one season of shots is a small sample for a shooter (median ~40): most shooting
    talent ratings are close to 0 and their standard errors are large.
Entirely separate from RAPM: RAPM's target is plain xG (shot_xg.parquet), so finishing
and goaltending are not in it, and RAPM never reads anything written here. This module
writes only data/talent/; it reads shot_xg.parquet and borrows RAPM's trend fit and
positions (one-way: tests/test_talent.py checks rapm/ never refers to talent).

Model, per season year t (shots with xg_source = model, both goalies in by
construction; empty-net goals and penalty shots left out):
  logit P(goal) = logit(xg) + c_t + s[shooter] + g[goalie]
logistic regression with xg as an offset; c_t unpenalised (xg is already calibrated
per season, so c_t ~ 0); s and g ridge penalised towards prior means s0, g0:
  minimise  -loglik + lambda_s / 2 * |s - s0|^2 + lambda_g / 2 * |g - g0|^2
(= normal priors with variances 1 / lambda). Two lambdas: shooters and goalies differ
by an order of magnitude in shots per player.
Priors as in rapm/fit.py ("bacon"; that file has the reasoning):
  1. lambdas: picked once, from a grid, by N_FOLDS-fold cross-validation grouped by
     game over all season years together (log loss on held-out shots, so each season
     counts by its shots), with player-season columns and no priors; used for every
     season. Per-season choices were noise-driven (2026-12-02: 2026 picked lambda_s 10,
     which made one season's finishing spread as large as RAPM 5v5 offence; the
     season-to-season covariance of raw finishing gives a talent SD of ~0.2, i.e.
     lambda_s ~ 25).
  2. vanilla fit per season (s0 = g0 = 0).
  3. trend: weighted linear fit of a player's vanilla rating in season t on their
     vanilla rating in season t - 1, pooled over consecutive season pairs; shooters
     by position (forwards / defenders, rapm positions(); none -> all shooters),
     goalies as one group. Weight: harmonic mean of the two seasons' shots (taken /
     faced). The pairs include the season being fitted.
  4. final fit per season, in order: prior = intercept + slope * FINAL rating in
     t - 1 (daisy chain); a player with no shots in t - 1 gets prior 0 (average).
Seasons with fewer than MIN_GAMES games are not fitted yet.
Base xG: the published xg (in sample for the xG model's training seasons). Checked
2026-12-02 against out-of-fold xG: player effects r 0.999, spreads ~2% smaller.

Output, data/talent/ (one row per player and season year; files rewritten only when
results change):
  shooting_talent.parquet
    shots, goals, xg            shots on goal (model rows), goals, their xG
    goals_minus_xg              raw finishing: goals - xg
    shooting_talent             s: log-odds the shooter adds to every shot (0 = average)
    shooting_talent_se          its standard error (posterior SD)
    shooting_goals_added        goals the talent adds over the player's shots:
                                sum of sigmoid(logit(xg) + c_t + s) - sigmoid(logit(xg) + c_t)
    shooting_goals_added_per_100_shots
    vanilla_shooting_talent, prior_shooting_talent (NaN: no prior, 0)
    qualified                   shots >= MIN_SHOTS["shooting"]
  goaltending_talent.parquet   signs flipped: positive = better goalie
    shots_faced, goals_against, xg_against
    gsax                        raw goals saved above expected: xg_against - goals_against
    goaltending_talent          -g: log-odds the goalie takes off every shot faced
    goaltending_talent_se
    goals_saved_added           goals the talent saves over the shots faced (the
                                regressed counterpart of gsax)
    goals_saved_added_per_100_shots
    vanilla_goaltending_talent, prior_goaltending_talent
    qualified                   shots_faced >= MIN_SHOTS["goaltending"]
  talent.meta.json  lambdas and their CV curve, trends, and per season: intercept,
                    held-out log loss of xG alone / vanilla / final at the lambdas.
"""
import json
import os
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

import features as F

sys.path.insert(0, str(F.ROOT / "rapm"))
from fit import _trend, positions  # noqa: E402  (the same trend fit and positions as RAPM)

SHOTS = F.ROOT / "data" / "xg" / "shot_xg.parquet"
OUT_DIR = F.ROOT / "data" / "talent"
LAMBDAS_S = [5.0, 10.0, 17.8, 31.6, 56.2, 100.0, 178.0, 316.0]
LAMBDAS_G = [10.0, 17.8, 31.6, 56.2, 100.0, 178.0, 316.0, 562.0, 1000.0]
N_FOLDS = 10
SEED = 20261202
MIN_GAMES = N_FOLDS
MIN_SHOTS = {"shooting": 50, "goaltending": 300}  # leaderboard cutoffs (shots taken / faced this season)
EPS = 1e-6


def logit(p):
    p = np.clip(p, EPS, 1 - EPS)
    return np.log(p / (1 - p))


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


def log_loss_sum(y, p):
    p = np.clip(p, EPS, 1 - EPS)
    return float(-np.sum(y * np.log(p) + (1 - y) * np.log(1 - p)))


def load_shots():
    """Model-scored shots of the training season types, with the defending team."""
    d = pd.read_parquet(SHOTS)
    seasons = pd.read_parquet(F.CLEAN / "seasons.parquet")[["season_id", "season_type"]]
    games = pd.read_parquet(F.CLEAN / "games.parquet")[["game_id", "home_team_id", "visiting_team_id"]]
    d = d.merge(seasons, on="season_id").merge(games, on="game_id")
    d = d[(d["xg_source"] == "model") & d["season_type"].isin(F.TRAIN_SEASON_TYPES)]
    d = d.dropna(subset=["shooter_id", "goalie_id", "xg"])
    d["def_team_id"] = np.where(d["team_id"] == d["home_team_id"], d["visiting_team_id"], d["home_team_id"])
    d = d.astype({"shooter_id": int, "goalie_id": int, "is_goal": int})
    return d.sort_values(["game_id", "event_idx"]).reset_index(drop=True)


class Season:
    """One season's shots. Coefficients: [intercept, shooters..., goalies...]."""

    def __init__(self, d):
        self.d = d.reset_index(drop=True)
        self.shooters = np.sort(self.d["shooter_id"].unique())
        self.goalies = np.sort(self.d["goalie_id"].unique())
        self.ns, self.ng = len(self.shooters), len(self.goalies)
        self.k = 1 + self.ns + self.ng
        self.si = 1 + np.searchsorted(self.shooters, self.d["shooter_id"].to_numpy())
        self.gi = 1 + self.ns + np.searchsorted(self.goalies, self.d["goalie_id"].to_numpy())
        self.off = logit(self.d["xg"].to_numpy(float))
        self.y = self.d["is_goal"].to_numpy(float)

    def prior(self, s0=None, g0=None):
        """Prior-mean vector from {player_id: prior} dicts (missing -> 0)."""
        b0 = np.zeros(self.k)
        if s0:
            b0[1:1 + self.ns] = [s0.get(p, 0.0) for p in self.shooters]
        if g0:
            b0[1 + self.ns:] = [g0.get(p, 0.0) for p in self.goalies]
        return b0

    def fit(self, rows, lam_s, lam_g, b0):
        """Penalised Newton on the given rows. Returns (b, Hessian)."""
        si, gi, off, y = self.si[rows], self.gi[rows], self.off[rows], self.y[rows]
        pen = np.r_[0.0, np.full(self.ns, lam_s), np.full(self.ng, lam_g)]
        b = b0.copy()
        H = None
        for _ in range(100):
            p = sigmoid(off + b[0] + b[si] + b[gi])
            w, r = p * (1 - p), p - y
            grad = pen * (b - b0)
            grad[0] += r.sum()
            grad += np.bincount(si, r, self.k) + np.bincount(gi, r, self.k)
            H = np.diag(pen + 1e-9)
            H[0, 0] += w.sum()
            ws = np.bincount(si, w, self.k) + np.bincount(gi, w, self.k)
            H[0, 1:] += ws[1:]
            H[1:, 0] += ws[1:]
            H[np.arange(1, self.k), np.arange(1, self.k)] += ws[1:]
            np.add.at(H, (si, gi), w)
            np.add.at(H, (gi, si), w)
            step = np.linalg.solve(H, grad)
            b -= step
            if np.abs(step).max() < 1e-9:
                break
        return b, H

    def predict(self, b, rows):
        return sigmoid(self.off[rows] + b[0] + b[self.si[rows]] + b[self.gi[rows]])

    def cv_loss(self, fold, lam_s, lam_g, b0):
        """Summed held-out log loss over the folds (a player with no training shots
        stays at their prior)."""
        loss = 0.0
        for k in np.unique(fold):
            tr, te = np.flatnonzero(fold != k), np.flatnonzero(fold == k)
            b, _ = self.fit(tr, lam_s, lam_g, b0)
            loss += log_loss_sum(self.y[te], self.predict(b, te))
        return loss


def game_folds(d):
    games = np.sort(d["game_id"].unique())
    fold_of = dict(zip(np.random.default_rng(SEED).permutation(games), np.arange(len(games)) % N_FOLDS))
    return d["game_id"].map(fold_of).to_numpy()


def pick_lambdas(seasons, folds):
    """Step 1: one (lambda_s, lambda_g) for all seasons by pooled grouped CV. The pooled
    fit (an intercept and player columns per season) splits into the season fits, so
    its held-out loss is the sum of theirs."""
    n = sum(len(s.y) for s in seasons.values())
    curve = {}
    for ls in LAMBDAS_S:
        for lg in LAMBDAS_G:
            tot = sum(s.cv_loss(folds[y], ls, lg, np.zeros(s.k)) for y, s in seasons.items())
            curve[(ls, lg)] = tot / n
    best = min(curve, key=curve.get)
    for name, v, grid in (("lambda_s", best[0], LAMBDAS_S), ("lambda_g", best[1], LAMBDAS_G)):
        if v in (grid[0], grid[-1]):
            print(f"  warning: {name} {v} is at the edge of the grid")
    return best, curve


def ratings(season, b, H, b0, has_prior):
    """Per-player tables for one season fit: (shooting, goaltending)."""
    se = np.sqrt(np.diag(np.linalg.inv(H)))
    d = season.d
    z = season.off + b[0]
    base = sigmoid(z)
    d = d.assign(_s=sigmoid(z + b[season.si]) - base, _g=sigmoid(z + b[season.gi]) - base)
    out = []
    for who, ids, sl, team, extra in (("shooter_id", season.shooters, slice(1, 1 + season.ns), "team_id", "_s"),
                                      ("goalie_id", season.goalies, slice(1 + season.ns, None), "def_team_id", "_g")):
        t = d.groupby(who).agg(shots=("is_goal", "size"), goals=("is_goal", "sum"), xg=("xg", "sum"),
                               added=(extra, "sum")).reindex(ids)
        team_of = d.groupby([who, team]).size().reset_index().sort_values(0).groupby(who).tail(1)
        t["team_id"] = team_of.set_index(who)[team].reindex(ids).to_numpy()
        t["rating"], t["se"], t["prior"] = b[sl], se[sl], b0[sl]
        t.loc[~t.index.isin(has_prior[who]), "prior"] = np.nan
        out.append(t.rename_axis("player_id").reset_index())
    return out


def fit_trend(vanilla, shots, group_of):
    """{group: {slope, intercept, r, pairs}} of vanilla rating in t on t - 1."""
    pairs = []
    for yr in sorted(vanilla):
        if yr - 1 in vanilla:
            m = vanilla[yr - 1].merge(vanilla[yr], on="player_id", suffixes=("_0", "_1"))
            h0 = m["player_id"].map(shots[yr - 1]).to_numpy(float)
            h1 = m["player_id"].map(shots[yr]).to_numpy(float)
            m["w"] = 2 * h0 * h1 / (h0 + h1)
            pairs.append(m)
    if not pairs:
        return {}
    m = pd.concat(pairs, ignore_index=True)
    out = {"all": _trend(m, "rating")}
    if group_of is not None:
        grp = m["player_id"].map(group_of)
        for g in sorted(grp.dropna().unique()):
            out[g] = _trend(m[grp == g], "rating")
    return out


def predicted_prior(prev, trend, group_of):
    """{player_id: intercept + slope * previous final rating} (group trend, else all)."""
    grp = prev["player_id"].map(group_of) if group_of is not None else pd.Series("all", index=prev.index)
    grp = grp.where(grp.isin(list(trend)), "all")
    a = grp.map(lambda g: trend[g]["intercept"])
    s = grp.map(lambda g: trend[g]["slope"])
    return dict(zip(prev["player_id"], a + s * prev["rating"]))


def build():
    shots = load_shots()
    n_games = shots.groupby("season_year")["game_id"].nunique()
    years = sorted(int(y) for y, n in n_games.items() if n >= MIN_GAMES)
    for y, n in n_games.items():
        if n < MIN_GAMES:
            print(f"  season {y}: only {n} games, not fitted until it has {MIN_GAMES}")
    seasons = {y: Season(shots[shots["season_year"] == y]) for y in years}
    folds = {y: game_folds(s.d) for y, s in seasons.items()}
    (lam_s, lam_g), curve = pick_lambdas(seasons, folds)
    print(f"lambda_s {lam_s} (shooters), lambda_g {lam_g} (goalies)")
    meta = {"model": "shooting / goaltending talent", "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "xg": "data/xg/shot_xg.parquet xg (model rows), offset on the log-odds scale",
            "xg_model": str(shots["model"].iloc[0]), "season_types": list(F.TRAIN_SEASON_TYPES),
            "lambda_s": lam_s, "lambda_g": lam_g, "lambdas_s": LAMBDAS_S, "lambdas_g": LAMBDAS_G,
            "cv_logloss": {f"{a}/{b}": v for (a, b), v in curve.items()}, "n_folds": N_FOLDS, "seed": SEED,
            "min_shots": MIN_SHOTS, "seasons": {}}

    shots_of = {y: (s.d.groupby("shooter_id").size(), s.d.groupby("goalie_id").size()) for y, s in seasons.items()}
    vanilla, v_loss = {}, {}
    for y, s in seasons.items():
        b0 = np.zeros(s.k)
        b, _ = s.fit(np.arange(len(s.y)), lam_s, lam_g, b0)
        vanilla[y] = (pd.DataFrame({"player_id": s.shooters, "rating": b[1:1 + s.ns]}),
                      pd.DataFrame({"player_id": s.goalies, "rating": b[1 + s.ns:]}))
        v_loss[y] = s.cv_loss(folds[y], lam_s, lam_g, b0) / len(s.y)
    pos = positions()
    trend_s = fit_trend({y: v[0] for y, v in vanilla.items()}, {y: v[0] for y, v in shots_of.items()}, pos)
    trend_g = fit_trend({y: v[1] for y, v in vanilla.items()}, {y: v[1] for y, v in shots_of.items()}, None)
    meta["trend"] = {"shooting": trend_s, "goaltending": trend_g}
    for nm, tr in meta["trend"].items():
        for g, t in tr.items():
            print(f"  trend {nm} {g}: next = {t['intercept']:+.4f} + {t['slope']:.3f} * this "
                  f"(r {t['r']:+.2f}, {t['pairs']} pairs)")

    final, out_s, out_g = {}, [], []
    for y, s in seasons.items():
        s0 = g0 = None
        if y - 1 in final and trend_s:
            s0 = predicted_prior(final[y - 1][0], trend_s, pos)
            g0 = predicted_prior(final[y - 1][1], trend_g, None)
        b0 = s.prior(s0, g0)
        b, H = s.fit(np.arange(len(s.y)), lam_s, lam_g, b0)
        has_prior = {"shooter_id": set(s0 or ()), "goalie_id": set(g0 or ())}
        ts, tg = ratings(s, b, H, b0, has_prior)
        final[y] = (ts[["player_id", "rating"]], tg[["player_id", "rating"]])
        for t, v in ((ts, vanilla[y][0]), (tg, vanilla[y][1])):
            t["vanilla"] = t["player_id"].map(v.set_index("player_id")["rating"])
            t.insert(0, "season_year", y)
        out_s.append(ts)
        out_g.append(tg)
        loss ={"xg": s.cv_loss(folds[y], 1e12, 1e12, np.zeros(s.k)) / len(s.y), "vanilla": v_loss[y],
                "final": s.cv_loss(folds[y], lam_s, lam_g, b0) / len(s.y)}
        meta["seasons"][str(y)] = {
            "games": int(s.d["game_id"].nunique()), "shots": len(s.y), "goals": int(s.y.sum()),
            "xg": round(float(s.d["xg"].sum()), 2), "intercept": float(b[0]),
            "shooters": s.ns, "goalies": s.ng, "shooters_with_prior": len(has_prior["shooter_id"] & set(s.shooters)),
            "goalies_with_prior": len(has_prior["goalie_id"] & set(s.goalies)),
            "cv_logloss": loss}
        print(f"  season {y}: {s.ns} shooters, {s.ng} goalies; held-out log loss vs xG alone: "
              f"vanilla {1e4 * (loss['vanilla'] - loss['xg']):+.2f}e-4, final {1e4 * (loss['final'] - loss['xg']):+.2f}e-4")
    return pd.concat(out_s, ignore_index=True), pd.concat(out_g, ignore_index=True), meta


def finish(ts, tg):
    """Named, signed and rounded output tables."""
    players = pd.read_parquet(F.CLEAN / "players.parquet")
    name = pd.Series((players["first_name"] + " " + players["last_name"]).to_numpy(), index=players["player_id"])
    teams = pd.read_parquet(F.CLEAN / "teams.parquet").set_index("team_id")["abbreviation"]
    pos = positions()
    for t in (ts, tg):
        t.insert(2, "player", t["player_id"].map(name))
        t.insert(3, "team", t["team_id"].map(teams))
    s = ts.rename(columns={"rating": "shooting_talent", "se": "shooting_talent_se", "added": "shooting_goals_added",
                           "vanilla": "vanilla_shooting_talent", "prior": "prior_shooting_talent"})
    s.insert(4, "position", s["player_id"].map(pos))
    s["goals_minus_xg"] = s["goals"] - s["xg"]
    s["shooting_goals_added_per_100_shots"] = 100 * s["shooting_goals_added"] / s["shots"]
    s["qualified"] = s["shots"] >= MIN_SHOTS["shooting"]
    s = s[["season_year", "player_id", "player", "team_id", "team", "position", "shots", "goals", "xg",
           "goals_minus_xg", "shooting_talent", "shooting_talent_se", "shooting_goals_added",
           "shooting_goals_added_per_100_shots", "vanilla_shooting_talent", "prior_shooting_talent", "qualified"]]
    g = tg.rename(columns={"shots": "shots_faced", "goals": "goals_against", "xg": "xg_against",
                           "se": "goaltending_talent_se"})
    g["gsax"] = g["xg_against"] - g["goals_against"]
    g["goaltending_talent"] = -g["rating"]  # g > 0 lets in more goals: flip so positive = better goalie
    g["goals_saved_added"] = -g["added"]
    g["goals_saved_added_per_100_shots"] = 100 * g["goals_saved_added"] / g["shots_faced"]
    g["vanilla_goaltending_talent"] = -g["vanilla"]
    g["prior_goaltending_talent"] = -g["prior"]
    g["qualified"] = g["shots_faced"] >= MIN_SHOTS["goaltending"]
    g = g[["season_year", "player_id", "player", "team_id", "team", "shots_faced", "goals_against", "xg_against",
           "gsax", "goaltending_talent", "goaltending_talent_se", "goals_saved_added",
           "goals_saved_added_per_100_shots", "vanilla_goaltending_talent", "prior_goaltending_talent", "qualified"]]
    out = []
    for t, key in ((s, "shooting_talent"), (g, "goaltending_talent")):
        num = t.select_dtypes("float").columns
        t[num] = t[num].round(5) + 0.0  # rounded: stable bytes across platforms (+ 0.0: no -0.0)
        t = t.astype({"team_id": "Int64"})
        out.append(t.sort_values(["season_year", key, "player_id"], ascending=[True, False, True])
                   .reset_index(drop=True))
    return out


def _rounded(x, nd=6):
    if isinstance(x, float):
        return round(x, nd)
    if isinstance(x, dict):
        return {k: _rounded(v, nd) for k, v in x.items()}
    if isinstance(x, list):
        return [_rounded(v, nd) for v in x]
    return x


def write_if_changed(tables, meta):
    """Write the tables and meta unless all equal what is on disk (meta without "built")."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    meta = json.loads(json.dumps(_rounded(meta)))
    meta_path = OUT_DIR / "talent.meta.json"
    arrow = {n: pa.Table.from_pandas(t, preserve_index=False) for n, t in tables.items()}
    if meta_path.exists() and all((OUT_DIR / n).exists() for n in tables):
        old = json.loads(meta_path.read_text())
        drop = lambda m: {k: v for k, v in m.items() if k != "built"}  # noqa: E731
        if drop(old) == drop(meta) and all(pq.read_table(OUT_DIR / n).equals(t) for n, t in arrow.items()):
            return False
    for n, t in arrow.items():
        tmp = OUT_DIR / (n + ".tmp")
        pq.write_table(t, tmp, compression="zstd")
        os.replace(tmp, OUT_DIR / n)
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    return True


def main():
    ts, tg, meta = build()
    s, g = finish(ts, tg)
    if write_if_changed({"shooting_talent.parquet": s, "goaltending_talent.parquet": g}, meta):
        print(f"wrote data/talent/ ({len(s)} shooter rows, {len(g)} goalie rows)")
    else:
        print("data/talent unchanged")


if __name__ == "__main__":
    main()
