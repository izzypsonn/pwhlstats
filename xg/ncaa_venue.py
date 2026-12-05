#!/usr/bin/env python3
"""
NCAA shot locations: location QC and venue (stat crew) adjustment.

Each home school's stat crew taps shot locations into the Genius feed. Crews differ:
some record shots several feet farther out or wider than others (sd ~2.5 ft of
distance in 2025-26, stable across random halves of the season, split-half r ~0.65).
Players who play half their games in one rink would carry its crew's habit, so
locations are put on a common scale before xG.

1. Location QC (loc_ok): a game whose crew records < 80% of unblocked attempts in the
   offensive zone (x >= 63 feed units, the blue line) has no usable locations (2025-26:
   15 Franklin Pierce and 9 Post home games; goals there are no closer than other shots).
   Those games get no location-based xG.
2. Percentile mapping, per venue and coordinate (depth from the goal line, |lateral|):
     F_v = the coordinate as recorded at venue v
     G_v = the same coordinate recorded at OTHER venues for the same matchups: reference
           shots raked so their shooting-team AND defending-team mixes match v's (so a home
           team that really keeps opponents outside isn't "corrected")
     adjusted = G_v^-1( F_v(recorded) )
   Distance and angle are recomputed from the adjusted coordinates. Fit on unblocked,
   non-empty-net attempts in games that pass QC (all seasons pooled); applied to every
   attempt at the venue. Venues with < MIN_N fit attempts are left as recorded.
   Check (2025-26): crew effects after mapping sd ~0.8 ft, split-half r ~0.1 (noise);
   held-out goal AUC of distance+angle 0.7225 -> 0.7240.
Crews' on-goal labeling also differs (~2.6 points) but is NOT adjusted: the xG models
are trained on all rinks, so they predict for an average crew.

Usage: python xg/ncaa_venue.py      # prints the venue diagnostics (V1-V5)
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "ncaa" / "clean"
OZ_X, OZ_SHARE = 63, 0.8
MIN_N, MIN_REF = 200, 1000
RNG = np.random.default_rng(20261203)


def location_qc(shots):
    """Per game: share of unblocked attempts recorded in the offensive zone, and loc_ok."""
    u = shots[shots.unblocked.eq(1) & ~shots.penalty_shot]
    oz = u.groupby("game_key").x.apply(lambda x: (x >= OZ_X).mean())
    return oz.rename("oz_share").to_frame().assign(loc_ok=lambda d: d.oz_share >= OZ_SHARE)


def fit_rows(shots):
    """Rows the crew habits are estimated on."""
    return shots[shots.unblocked.eq(1) & ~shots.penalty_shot & shots.empty_net.eq(0) & shots.loc_ok
                 & ~shots.game_type.str.contains("Exhibition")]


def rake(ref, targets, iters=30):
    """Weights for reference shots so their shooting- and defending-team mixes match the
    venue's (iterative proportional fitting on the two margins)."""
    w = np.ones(len(ref))
    for _ in range(iters):
        for col, tgt in targets.items():
            cur = pd.Series(w, index=ref.index).groupby(ref[col]).sum()
            w = w * (tgt / (cur / cur.sum())).reindex(ref[col]).fillna(0).values
    return w / w.sum()


def adjust(shots, cols=("x_from_goal_ft", "y_abs_ft")):
    """Venue-adjusted copy of `shots` (needs loc_ok) and a per-venue table of median shifts."""
    out = shots.copy()
    for c in cols:
        out[c + "_rec"] = out[c]
    fit = fit_rows(shots)
    rows = []
    for v, at_all in shots.groupby("venue"):
        at = fit[fit.venue.eq(v)]
        if len(at) < MIN_N:
            continue
        ref = fit[fit.venue.ne(v) & fit.team.isin(at.team.unique()) & fit.opponent.isin(at.opponent.unique())]
        if len(ref) < MIN_REF:
            continue
        tg = {}
        for col in ("team", "opponent"):
            t = at[col].value_counts(normalize=True)
            t = t[t.index.isin(ref[col].unique())]
            tg[col] = t / t.sum()
        w = rake(ref, tg)
        row = dict(venue=v, n=len(at), ref_n=len(ref))
        for c in cols:
            rv = np.sort(at[c].values)
            vals = at_all[c].values
            F = (np.searchsorted(rv, vals, "left") + np.searchsorted(rv, vals, "right")) / (2 * len(rv))
            o = np.argsort(ref[c].values)
            rx, cw = ref[c].values[o], np.cumsum(w[o])
            cw = (cw - w[o] / 2) / cw[-1]
            out.loc[at_all.index, c] = np.interp(F, cw, rx)
            row[c + "_median_shift"] = float(np.interp(0.5, cw, rx) - np.median(rv))
        rows.append(row)
    out["y_ft"] = out.y_abs_ft * np.sign(shots.y_ft).replace(0, 1)
    out["distance_ft"] = np.hypot(out.x_from_goal_ft, out.y_abs_ft)
    out["angle_deg"] = np.degrees(np.arctan2(out.y_abs_ft, out.x_from_goal_ft))
    out["behind_net"] = (out.x_from_goal_ft < 0).astype(int)
    return out, pd.DataFrame(rows)


def prepare(shots=None):
    """Clean shots + location QC + venue adjustment: the rows the models train / score on."""
    shots = pd.read_parquet(CLEAN / "shots") if shots is None else shots
    shots = shots.merge(location_qc(shots), left_on="game_key", right_index=True, how="left")
    shots["loc_ok"] = shots.loc_ok.fillna(False).astype(bool)
    return adjust(shots)


# ------------------------------------------------------------- diagnostics
def venue_effects(df, y, lam, cols=("venue", "team", "opponent", "strength")):
    """Ridge  y ~ venue + shooting team + defending team + strength; the venue coefficients."""
    from sklearn.linear_model import Ridge
    X = pd.get_dummies(df[list(cols)].astype(str), dtype=np.float32)
    m = Ridge(alpha=lam).fit(X.values, df[y].values.astype(float))
    eff = pd.Series(m.coef_, index=X.columns)
    v = eff[eff.index.str.startswith("venue_")]
    v.index = v.index.str.replace("venue_", "", regex=False)
    return v


def split_half(df, y, lam, reps=10):
    games, n = df.game_key.unique(), df.groupby("venue").size()
    cors, covs = [], []
    for _ in range(reps):
        h = set(RNG.choice(games, size=len(games) // 2, replace=False))
        j = pd.concat([venue_effects(df[df.game_key.isin(h)], y, lam),
                       venue_effects(df[~df.game_key.isin(h)], y, lam)], axis=1, join="inner").dropna()
        j = j[j.index.isin(n[n >= 300].index)]
        cors.append(np.corrcoef(j.iloc[:, 0], j.iloc[:, 1])[0, 1])
        covs.append(np.cov(j.iloc[:, 0], j.iloc[:, 1])[0, 1])
    return float(np.mean(cors)), float(np.mean(covs))


def report(df, y, label):
    _, tau2 = split_half(df, y, lam=1.0, reps=6)
    lam = df[y].var() / max(tau2, 1e-9)            # noise variance / true venue variance
    cor, _ = split_half(df, y, lam)
    print(f"  {label:28s} sd of true venue effect {np.sqrt(max(tau2, 0)):6.3f}   split-half r {cor:5.2f}   (lambda {lam:,.0f} shots)")


def main():
    shots = pd.read_parquet(CLEAN / "shots")
    qc = location_qc(shots)
    print(f"location QC: {int((~qc.loc_ok).sum())} of {len(qc)} games fail (< {OZ_SHARE:.0%} of attempts in the offensive zone)")
    adj, table = prepare(shots)
    before = fit_rows(adj.assign(**{c: adj[c + "_rec"] for c in ("x_from_goal_ft", "y_abs_ft")}))
    before = before.assign(distance_ft=np.hypot(before.x_from_goal_ft, before.y_abs_ft))
    after = fit_rows(adj)
    print("\nbefore adjustment:")
    for c, l in (("distance_ft", "distance (ft)"), ("x_from_goal_ft", "depth (ft)"), ("y_abs_ft", "|lateral| (ft)"), ("on_goal", "on-goal rate")):
        report(before, c, l)
    print(f"\nadjusted {len(table)} venues; after:")
    for c, l in (("distance_ft", "distance (ft)"), ("x_from_goal_ft", "depth (ft)"), ("y_abs_ft", "|lateral| (ft)")):
        report(after, c, l)
    print(table.round(1).sort_values("x_from_goal_ft_median_shift").to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
