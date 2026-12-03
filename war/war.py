"""
Net Impact: a skater's true-talent value, per season year (regular season + playoffs),
shown as a scaled z-score. Runs in CI after xg/talent.py; by hand:

  python war/war.py

Idea. Imagine the skater plays one whole game with no context: the league's average
mix of game states, average shot volume, average power-play value. The skater's
talent estimates (RAPM, shooting talent, penalty rate) are converted into goals per
60 minutes of that game, relative to an average skater at the same position (GAA/60).
That number is then shown as a scaled z-score against the season's regulars. It is an
estimate of talent, not a record of the value a player actually provided:
ice time, deployment and luck beyond the estimates do not enter.

The average game (pooled over all seasons, from the stat tables in stats/tables.py):
  w_5v5   share of game time at 5v5 or other even strength (4v4, 3v3), both goalies in
  w_pp    share on the power play (more skaters, both goalies in), w_pk the same
          shorthanded. The rest (empty net) has no component.
  v_pp    net xG per power-play minute: (PP xGF - PP xGA) / PP minutes.
  shots60[pos], xg mix[pos]   individual model shots on goal per 60 minutes of TOI and
          the xG of those shots, by position (F / D).

Components (goals per 60 of the average game):
  off, def   5v5 RAPM offence / defence (data/rapm/rapm_5v5_xg.parquet, xG/60) x w_5v5
  pp, pk     PP offence / PK defence RAPM (rapm_pp_xg.parquet) x w_pp / w_pk. No floor:
             below-average special teams count against the player.
  fin        finishing: shooting talent (data/talent/shooting_talent.parquet, a log-odds
             offset t) applied to the position's shot mix:
             shots60[pos] * mean over shots(sigmoid(logit(xg) + t) - xg)
  pen        minus the cost of penalties taken: penalties that gave the opponent a power
             play (is_power_play, 2 or 5 minutes) cost their minutes x v_pp; a penalty
             that led to a penalty shot costs XG_PENALTY_SHOT (0.33, as xg/score.py) and
             its minutes are not counted (the shot replaces the power play). Penalty shots
             are linked to the opposing team's penalty within LINK_S seconds; shots with no
             such penalty charge nobody. Bench penalties charge nobody. Penalties drawn
             are not counted: the feed does not say who drew a penalty.
             The rate is shrunk (Poisson counts in minor-penalty units, gamma prior):
             prior mean = the position's average in a player's first season, then last
             season's estimate rescaled by the change in the position average; prior
             strengths (hours of TOI) for the two kinds of prior fitted by marginal
             likelihood over all seasons.
Every component is centred on its TOI-weighted mean per season and position (finishing:
weighted by shots), so 0 = an average F or an average D. A missing rating (no PP time,
no shots) counts as 0. GAA/60 = off + def + pp + pk + fin + pen.

Net Impact. Regulars = the 18 x n_teams skaters with the most TOI in a season (18 dressed
skaters per team). net_impact = SCALE * (GAA/60 - mean of regulars) / SD of regulars, per
season (SCALE = 5: regulars have mean 0 and SD 5).
ni_<component> = SCALE * (component - its mean over regulars) / SD of regulars' GAA/60, so
the components add up to net_impact exactly.

Outputs: data/war/skater_war.parquet (one row per player and season year; GAA/60
components, Net Impact and its components, TOI) and data/war/war.meta.json (the average game, penalty prior
strengths, per-season regular counts, means and SDs). Rewritten only when results change.
Reads data/rapm, data/talent, data/xg/shot_xg.parquet, data/clean and the stat tables;
writes only data/war/.
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from scipy.optimize import minimize_scalar
from scipy.special import expit, gammaln, logit

ROOT = Path(__file__).resolve().parents[1]
for sub in ("", "rapm", "xg", "ingest"):
    sys.path.insert(0, str(ROOT / sub))
from fit import positions  # noqa: E402  (rapm/fit.py: the same F / D as RAPM and talent)
from stats import tables as T  # noqa: E402

OUT_DIR = ROOT / "data" / "war"
XG_PENALTY_SHOT = 0.33  # as XG_PENALTY_SHOT in xg/score.py
LINK_S = 5  # a penalty shot is linked to an opposing penalty within this many seconds
SKATERS_PER_TEAM = 18  # regulars per team (dressed skaters)
SCALE = 5  # Net Impact = SCALE x z-score
COMPONENTS = ["off", "def", "pp", "pk", "fin", "pen"]


# --------------------------------------------------------------------------- inputs
def stat_tables():
    tabs, _ = T.build()
    years = tabs["seasons"].set_index("season_id")["season_year"]
    games = tabs["games"].assign(season_year=lambda d: d["season_id"].map(years))
    return tabs, games


def average_game(tabs, games, pos, shots):
    """Pooled game-state weights, net PP xG per minute, and the per-position shot rate and mix."""
    ts = tabs["team_stats"]
    toi = ts.groupby("sit")["toi"].sum()
    total = toi.sum()
    w = {"5v5": float((toi.get("5v5", 0) + toi.get("EV", 0)) / total),
         "pp": float(toi.get("PP", 0) / total), "pk": float(toi.get("PK", 0) / total)}
    pp = ts[ts["sit"] == "PP"]
    v_pp = float((pp["xgf"].sum() - pp["xga"].sum()) / (pp["toi"].sum() / 60))

    ok = set(games.loc[games["shift_ok"] == 1, "game_id"])
    ss = tabs["skater_stats"]
    toi_pos = (ss[ss["game_id"].isin(ok)].groupby("player_id")["toi"].sum()
               .groupby(pos).sum())
    sh = shots.assign(pos=shots["shooter_id"].map(pos)).dropna(subset=["pos"])
    shots60 = (sh[sh["game_id"].isin(ok)].groupby("pos").size() / (toi_pos / 3600)).to_dict()
    mix = {p: np.clip(g["xg"].to_numpy(), 1e-6, 1 - 1e-6) for p, g in sh.groupby("pos")}
    return w, v_pp, {p: float(v) for p, v in shots60.items()}, mix


def penalties(games):
    """Penalty cost events per player and season year, in PIM-equivalent minutes of power play
    (before multiplying by v_pp): PP-creating minutes, plus penalty shots in a separate column."""
    con = duckdb.connect()
    ev = f"read_parquet('{(ROOT / 'data/clean/events').as_posix()}/*.parquet')"
    ep = f"read_parquet('{(ROOT / 'data/clean/event_players').as_posix()}/*.parquet')"
    pens = con.sql(f"""
        SELECT e.game_id, e.event_idx, e.period, e.period_time_s, e.team_id, e.is_power_play,
               e.penalty_minutes, e.is_bench, p.player_id
        FROM {ev} e JOIN {ep} p USING (game_id, event_idx)
        WHERE e.event = 'penalty' AND p.role = 'penalty_taken_by'
    """).df()
    ps = con.sql(f"SELECT game_id, event_idx, period, period_time_s, team_id FROM {ev} "
                 "WHERE event = 'penaltyshot'").df()
    link = ps.merge(pens, on=["game_id", "period"], suffixes=("_ps", ""))
    link = link[(link["team_id"] != link["team_id_ps"])
                & ((link["period_time_s"] - link["period_time_s_ps"]).abs() <= LINK_S)]
    link = link.sort_values("event_idx").drop_duplicates(["game_id", "event_idx_ps"])
    pens["ps"] = pens.set_index(["game_id", "event_idx"]).index.isin(
        link.set_index(["game_id", "event_idx"]).index)
    year = games.set_index("game_id")["season_year"]
    ok = set(games.loc[games["shift_ok"] == 1, "game_id"])
    pens = pens[(pens["is_bench"] != 1) & pens["game_id"].isin(ok)].copy()
    pens["pp_min"] = np.where((pens["is_power_play"] == 1) & pens["penalty_minutes"].isin([2, 5]) & ~pens["ps"],
                              pens["penalty_minutes"], 0.0)
    pens["season_year"] = pens["game_id"].map(year)
    out = pens.groupby(["season_year", "player_id"]).agg(pp_min=("pp_min", "sum"), pen_shots=("ps", "sum"))
    return out.reset_index(), {"penalty_shots": int(len(ps)), "penalty_shots_linked": int(len(link))}


# --------------------------------------------------------------------------- penalty shrinkage
def _nb_loglik(k, n, hours, mu):
    """Poisson counts n over `hours` with a Gamma(shape k*mu, rate k) prior on the hourly rate."""
    a = k * mu
    return float(np.sum(gammaln(n + a) - gammaln(a) + a * np.log(k / (k + hours)) + n * np.log(hours / (k + hours))))


def _fit_k(d):
    r = minimize_scalar(lambda lk: -_nb_loglik(np.exp(lk), d["n"], d["hours"], d["mu"]),
                        bounds=(np.log(0.1), np.log(1e4)), method="bounded")
    return float(np.exp(r.x))


def _sequential(pen, k):
    """One pass over the seasons: prior means, then posterior rates (per hour)."""
    out, prev = [], None
    for yr in sorted(pen["season_year"].unique()):
        d = pen[pen["season_year"] == yr].copy()
        pavg = d.groupby("pos").apply(lambda g: g["n"].sum() / g["hours"].sum())
        d["pavg"] = d["pos"].map(pavg)
        d["mu"], d["carried"] = d["pavg"], False
        if prev is not None:
            p = prev.set_index("player_id")
            post, ppavg = d["player_id"].map(p["post"]), d["player_id"].map(p["pavg"])
            has = post.notna() & (ppavg > 0)
            d.loc[has, "mu"] = post[has] * d.loc[has, "pavg"] / ppavg[has]
            d.loc[has, "carried"] = True
        kk = d["carried"].map(k)
        d["post"] = (d["n"] + kk * d["mu"]) / (d["hours"] + kk)
        out.append(d)
        prev = d
    return pd.concat(out, ignore_index=True)


def shrink_penalties(pen):
    """pen: season_year, player_id, pos, n (minor-penalty units), hours. Returns pen with
    post (shrunk rate per hour) and the fitted prior strengths."""
    k = {False: 10.0, True: 10.0}
    for _ in range(20):
        d = _sequential(pen, k)
        new = {c: _fit_k(d[d["carried"] == c]) if (d["carried"] == c).any() else k[c] for c in (False, True)}
        done = all(abs(np.log(new[c] / k[c])) < 1e-4 for c in k)
        k = new
        if done:
            break
    return _sequential(pen, k), k


# --------------------------------------------------------------------------- assemble
def centre(df, col, wcol):
    """col minus its wcol-weighted mean per season and position; missing -> 0 (average)."""
    def f(g):
        m = g[col].notna() & (g[wcol] > 0)
        mean = np.average(g.loc[m, col], weights=g.loc[m, wcol]) if m.any() else 0.0
        return (g[col] - mean).fillna(0.0)
    return df.groupby(["season_year", "pos"], group_keys=False)[[col, wcol]].apply(f)


def zscores(df):
    """Net Impact and its components: SCALE x z-scores against each season's regulars."""
    df = df.copy()
    df["regular"] = False
    stats = {}
    for yr, g in df.groupby("season_year"):
        n_teams = int(g["team"].nunique())
        reg = g.nlargest(SKATERS_PER_TEAM * n_teams, "toi_s")
        df.loc[reg.index, "regular"] = True
        mean, sd = float(reg["gaa60"].mean()), float(reg["gaa60"].std())
        df.loc[g.index, "net_impact"] = SCALE * (g["gaa60"] - mean) / sd
        for c in COMPONENTS:
            df.loc[g.index, f"ni_{c}"] = SCALE * (g[f"gaa_{c}"] - reg[f"gaa_{c}"].mean()) / sd
        stats[str(yr)] = {"teams": n_teams, "regulars": int(len(reg)), "regular_min_toi_min": float(reg["toi_s"].min() / 60),
                          "gaa60_mean": mean, "gaa60_sd": sd}
    return df, stats


def build():
    tabs, games = stat_tables()
    pos = positions()
    shots = pd.read_parquet(ROOT / "data" / "xg" / "shot_xg.parquet")
    shots = shots[shots["xg_source"] == "model"]
    w, v_pp, shots60, mix = average_game(tabs, games, pos, shots)

    year = games.set_index("game_id")["season_year"]
    ss = tabs["skater_stats"]
    ok = set(games.loc[games["shift_ok"] == 1, "game_id"])
    toi = (ss[ss["game_id"].isin(ok)].assign(season_year=lambda d: d["game_id"].map(year))
           .groupby(["season_year", "player_id"])["toi"].sum().rename("toi_s").reset_index())

    pc, ps_meta = penalties(games)
    pen = toi.merge(pc, how="left", on=["season_year", "player_id"]).fillna({"pp_min": 0.0, "pen_shots": 0})
    pen["pos"] = pen["player_id"].map(pos)
    pen = pen[pen["pos"].notna() & (pen["toi_s"] > 0)].copy()
    # penalty cost in PP minutes (a penalty shot = XG_PENALTY_SHOT / v_pp minutes), counted in minors
    pen["n"] = (pen["pp_min"] + pen["pen_shots"] * XG_PENALTY_SHOT / v_pp) / 2
    pen["hours"] = pen["toi_s"] / 3600
    pen, k = shrink_penalties(pen)
    pen["pen_cost60"] = pen["post"] * 2 * v_pp  # goals per 60

    r5 = pd.read_parquet(ROOT / "data" / "rapm" / "rapm_5v5_xg.parquet")
    rp = pd.read_parquet(ROOT / "data" / "rapm" / "rapm_pp_xg.parquet")
    sh = pd.read_parquet(ROOT / "data" / "talent" / "shooting_talent.parquet")
    df = (r5[["season_year", "player_id", "player", "team_id", "team", "toi_5v5_s", "off", "def"]]
          .merge(rp[["season_year", "player_id", "pp_toi_s", "pk_toi_s", "ppo", "shd"]], how="left")
          .merge(sh[["season_year", "player_id", "shots", "shooting_talent"]], how="left")
          .merge(pen[["season_year", "player_id", "toi_s", "pp_min", "pen_shots", "pen_cost60"]], how="left"))
    df["pos"] = df["player_id"].map(pos)
    df = df[df["pos"].notna()].reset_index(drop=True)
    for c in ("pp_toi_s", "pk_toi_s", "shots", "toi_s", "pp_min", "pen_shots"):
        df[c] = df[c].fillna(0)

    def fin(p, t):
        return shots60[p] * float(np.mean(expit(logit(mix[p]) + t) - mix[p])) if pd.notna(t) else np.nan

    df["fin60"] = [fin(p, t) for p, t in zip(df["pos"], df["shooting_talent"])]
    df["gaa_off"] = centre(df, "off", "toi_5v5_s") * w["5v5"]
    df["gaa_def"] = centre(df, "def", "toi_5v5_s") * w["5v5"]
    df["gaa_pp"] = centre(df, "ppo", "pp_toi_s") * w["pp"]
    df["gaa_pk"] = centre(df, "shd", "pk_toi_s") * w["pk"]
    df["gaa_fin"] = centre(df, "fin60", "shots")
    df["gaa_pen"] = -centre(df, "pen_cost60", "toi_s")
    df["gaa60"] = df[[f"gaa_{c}" for c in COMPONENTS]].sum(axis=1)
    df, season_stats = zscores(df)

    cols = (["season_year", "player_id", "player", "team_id", "team", "pos", "toi_s", "toi_5v5_s", "pp_toi_s",
             "pk_toi_s", "shots", "pp_min", "pen_shots", "regular", "net_impact"] + [f"ni_{c}" for c in COMPONENTS]
            + ["gaa60"] + [f"gaa_{c}" for c in COMPONENTS])
    out = df[cols].sort_values(["season_year", "net_impact"], ascending=[True, False]).reset_index(drop=True)
    out["pen_shots"] = out["pen_shots"].astype(int)
    meta = {
        "model": "Net Impact (skater)",
        "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "units": "gaa_* in goals per 60 of an average game vs an average skater at the position; net_impact and ni_* "
                 f"in {SCALE} x SDs of the season's regulars' GAA/60",
        "scale": SCALE,
        "average_game": {"w_5v5": w["5v5"], "w_pp": w["pp"], "w_pk": w["pk"],
                         "w_unmodelled": 1 - sum(w.values()), "net_pp_xg_per_min": v_pp,
                         "shots60": shots60, "penalty_shot_xg": XG_PENALTY_SHOT},
        "penalty_prior_hours": {"position_average": k[False], "carried": k[True]},
        **ps_meta,
        "skaters_per_team": SKATERS_PER_TEAM,
        "seasons": season_stats,
    }
    return out, meta


# --------------------------------------------------------------------------- output
def _rounded(x, nd=6):
    if isinstance(x, float):
        return round(x, nd)
    if isinstance(x, dict):
        return {k: _rounded(v, nd) for k, v in x.items()}
    if isinstance(x, list):
        return [_rounded(v, nd) for v in x]
    return x


def write_if_changed(table, meta):
    """Write the table and meta unless both equal what is on disk (meta without "built")."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    meta = json.loads(json.dumps(_rounded(meta)))
    path, meta_path = OUT_DIR / "skater_war.parquet", OUT_DIR / "war.meta.json"
    num = table.select_dtypes("float").columns
    table = table.assign(**{c: table[c].round(8) for c in num})
    arrow = pa.Table.from_pandas(table, preserve_index=False)
    if path.exists() and meta_path.exists():
        old = json.loads(meta_path.read_text())
        drop = lambda m: {k: v for k, v in m.items() if k != "built"}  # noqa: E731
        if drop(old) == drop(meta) and pq.read_table(path).equals(arrow):
            return False
    tmp = OUT_DIR / "skater_war.parquet.tmp"
    pq.write_table(arrow, tmp, compression="zstd")
    os.replace(tmp, path)
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    return True


def main():
    table, meta = build()
    if write_if_changed(table, meta):
        print(f"wrote data/war/ ({len(table)} player-season rows)")
    else:
        print("data/war unchanged")


if __name__ == "__main__":
    main()
