"""
Team cards: shot heatmaps per team and regular season, for the site's team-cards
page. Ported from the 2025-26 shotmap notebook (PWHL-website repo, Vizzes/shotmap),
now built from this repo's data for every team and season.

A card exists for a team and regular season once the team has played MIN_GP games
in it (card_seasons). Teams with no card (expansion teams before their first
regular season) are greyed out on the site.

Three panels, each a rink: the team's defensive zone on the left (shots against,
turned 180 degrees so they come from the right), its offensive zone on the right.
  5v5        xG per 60 per bin, team minus league average
  PK / PP    the same on the power play (right) and penalty kill (left)
  finishing  per bin, (goals - xG) / shots (empty bins 0), smoothed: the team's 5v5
             shots (right) and the 5v5 shots it faced, every goalie (left)
Bins, smoothing and colour-scale limits are the notebook's.

Situations, time on ice and shots come from stats/tables.py (setup), so the
numbers match the Teams page: 5v5 = 5 skaters each with both goalies in, PP / PK =
more / fewer skaters with both goalies in. xG is the plain `xg` column (no talent
adjustment). The numbers use every shot on goal in the situation; the maps use the
shots with coordinates (penalty shots have none).

League average for a team in a situation: all teams' xG over all teams' time, so it
is the average team's rate. For the PK that is all PP shots over all PK time.

Coordinates (xg/features.py): feed units 600 x 300 for a 200 x 85 ft rink. Each
shot is put in feet from centre ice, attacking +x, with +y the shooter's left
(rotating the defending-far shots 180 degrees keeps left as left). Maps are binned
over the zone from the blue line to just past the goal line (XB, YB) and smoothed
with a Gaussian of SIGMA bins.

Notebook fixes: shots were mirrored only in x (abs(x)), so the two ends' left and
right sides were mixed; the goaltending map counted shots with un-flipped
coordinates (every bin had 0 shots); league PP time left in pulled-goalie time;
season, team and champion were hard-coded.
"""
import json
import sys
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stats import tables as T  # noqa: E402  (also puts xg/ on sys.path)
import features as F  # noqa: E402

MIN_GP = 10           # regular-season games before a team gets a card for that season
XB = np.linspace(25, 91, 33)       # bin edges (feet from centre ice), as the notebook
YB = np.linspace(-43.5, 44.5, 44)
SIGMA = 3                          # Gaussian smoothing, in bins
SCALES = {"ev": 0.0024, "st": 0.016, "fin": 0.06}  # colour-scale limits (notebook)
STORE = {"ev": 1e6, "st": 1e5, "fin": 1e4}         # maps are stored as integers: value x this


# --- which teams get cards -------------------------------------------------------
def card_seasons(con=None):
    """(season_id, season_year, team_id, gp) for every team and regular season with
    at least MIN_GP final games with play-by-play. Fast (clean Parquet only), so
    observablehq.config.js can use it to grey out teams in the header menu."""
    con = con or duckdb.connect()
    years = pd.DataFrame({"season_id": list(F.season_years()), "season_year": list(F.season_years().values())})
    con.register("years_df", years)
    return con.sql(f"""
        WITH tg AS (
            SELECT season_id, home_team_id AS team_id, game_id FROM {F._src('games')}
            WHERE final = 1 AND has_pbp = 1
            UNION ALL
            SELECT season_id, visiting_team_id, game_id FROM {F._src('games')}
            WHERE final = 1 AND has_pbp = 1
        )
        SELECT tg.season_id, y.season_year::INT AS season_year, tg.team_id, count(*) AS gp
        FROM tg JOIN {F._src('seasons')} s USING (season_id) JOIN years_df y USING (season_id)
        WHERE s.season_type = 'regular'
        GROUP BY ALL HAVING count(*) >= {MIN_GP}
        ORDER BY season_id, team_id
    """).df()


# --- data ----------------------------------------------------------------------
def load(con):
    """Regular-season time on ice and shots by team and situation (tables.setup)."""
    T.setup(con)
    toi = con.sql("""
        WITH sides AS (
            SELECT g.season_id, g.home_team_id AS team_id, st.sit_home AS sit, st.end_s - st.start_s AS s
            FROM st JOIN g USING (game_id) WHERE g.season_type = 'regular'
            UNION ALL
            SELECT g.season_id, g.visitor_team_id, st.sit_visitor, st.end_s - st.start_s
            FROM st JOIN g USING (game_id) WHERE g.season_type = 'regular'
        )
        SELECT season_id, team_id, sit, sum(s)::DOUBLE AS toi FROM sides GROUP BY ALL
    """).df()
    shots = con.sql("""
        SELECT g.season_id, x.game_id, x.eid AS event_idx, x.goalie_id, x.is_goal, x.xg,
               CASE x.side WHEN 'home' THEN g.home_team_id ELSE g.visitor_team_id END AS team_id,
               CASE x.side WHEN 'home' THEN g.visitor_team_id ELSE g.home_team_id END AS opp_id,
               CASE x.side WHEN 'home' THEN x.sit_home ELSE x.sit_visitor END AS sit
        FROM shot_sit x JOIN g USING (game_id) WHERE g.season_type = 'regular'
    """).df()
    raw = F.load_raw(duckdb.connect())[["game_id", "event_idx", "x", "y", "att_far"]]
    shots = shots.merge(raw, on=["game_id", "event_idx"], how="left", validate="one_to_one")
    # feet from centre ice, attacking +x, +y = the shooter's left (features.lateral_ft)
    sign = np.where(shots["att_far"].fillna(True), 1.0, -1.0)
    shots["fx"] = (shots["x"] - 300) / F.X_PER_FT * sign
    shots["fy"] = F.lateral_ft(shots["y"], shots["att_far"].fillna(True))
    return toi, shots


def champions(con):
    """season_year -> team_id that won the last game of a finished playoffs."""
    res = T.game_results(con)
    po = con.sql(f"""
        SELECT g.game_id, g.season_year, g.date_played, s.end_date
        FROM g JOIN {F._src('seasons')} s USING (season_id) WHERE g.season_type = 'playoffs'
    """).df()
    out = {}
    for yr, d in po.groupby("season_year"):
        if pd.to_datetime(d["end_date"]).max().date() >= date.today():
            continue  # playoffs not over
        last = d.sort_values(["date_played", "game_id"]).iloc[-1]["game_id"]
        won = res[(res["game_id"] == last) & res["win"]]
        if len(won):
            out[int(yr)] = int(won["team_id"].iloc[0])
    return out


# --- maps ----------------------------------------------------------------------
def hist(df, w=None):
    """2-D histogram over (fx, fy) in the zone, weights w (a column name) or counts."""
    d = df[df["fx"].notna()]
    h, _, _ = np.histogram2d(d["fx"], d["fy"], bins=[XB, YB], weights=None if w is None else d[w])
    return h


def smooth(h):
    return gaussian_filter(h, SIGMA)


def site_grid(a):
    """(x bins, y bins) -> rows = y from the top (+y) down, cols = x from the blue line.
    As in the notebook's contourf, each value sits at its bin's lower edge
    (meshgrid of xbins[:-1], ybins[:-1]), so the map runs from the blue line (25 ft)
    to the goal line (88.9 ft)."""
    return a.T[::-1]


def rate_map(team, team_toi, league, league_toi):
    """xG per 60 per bin, team minus league average (smoothed)."""
    return smooth(hist(team, "xg") / (team_toi / 3600) - hist(league, "xg") / (league_toi / 3600))


def finish_map(df):
    """(goals - xG) / shots per bin (bins with no shots 0), smoothed."""
    d = df.assign(gax=df["is_goal"] - df["xg"])
    n = hist(d)
    per = np.divide(hist(d, "gax"), n, out=np.zeros_like(n), where=n > 0)
    return smooth(per)


def rank(s, best_high=True):
    return s.rank(ascending=not best_high, method="min").astype(int)


# --- build ---------------------------------------------------------------------
def build():
    con = duckdb.connect()
    toi, shots = load(con)
    champ = champions(con)
    eligible = card_seasons(con)
    toi_ix = toi.set_index(["season_id", "team_id", "sit"])["toi"]

    cards = []
    for sid, ss in eligible.groupby("season_id"):
        sh = shots[shots["season_id"] == sid]
        t = toi[toi["season_id"] == sid]
        lg = {s: t.loc[t["sit"] == s, "toi"].sum() for s in ("5v5", "PP", "PK")}
        ev, pp = sh[sh["sit"] == "5v5"], sh[sh["sit"] == "PP"]

        # season numbers for every team that played (ranks are among all of them)
        teams = sorted(set(t["team_id"]))
        def toi_of(tid, sit):
            return toi_ix.get((sid, tid, sit), 0.0)
        num = pd.DataFrame({"team_id": teams})
        num["xgf60"] = [ev.loc[ev["team_id"] == i, "xg"].sum() / toi_of(i, "5v5") * 3600 for i in teams]
        num["xga60"] = [ev.loc[ev["opp_id"] == i, "xg"].sum() / toi_of(i, "5v5") * 3600 for i in teams]
        num["pp_xgf60"] = [pp.loc[pp["team_id"] == i, "xg"].sum() / toi_of(i, "PP") * 3600 for i in teams]
        num["pk_xga60"] = [pp.loc[pp["opp_id"] == i, "xg"].sum() / toi_of(i, "PK") * 3600 for i in teams]
        num["dsh"] = [(lambda d: (d["is_goal"].sum() - d["xg"].sum()) / len(d) * 100)(ev[ev["team_id"] == i])
                      for i in teams]
        # every 5v5 shot the team faced, whichever goalie was in net
        num["dsv"] = [(lambda d: (d["xg"].sum() - d["is_goal"].sum()) / len(d) * 100)(ev[ev["opp_id"] == i])
                      for i in teams]
        for c, high in (("xgf60", True), ("xga60", False), ("pp_xgf60", True), ("pk_xga60", False),
                        ("dsh", True), ("dsv", True)):
            num[c + "_rank"] = rank(num[c], high)
        num = num.set_index("team_id")

        for tid in ss["team_id"]:
            tid = int(tid)
            n = num.loc[tid]
            maps = {
                "ev_off": rate_map(ev[ev["team_id"] == tid], toi_of(tid, "5v5"), ev, lg["5v5"]),
                "ev_def": rate_map(ev[ev["opp_id"] == tid], toi_of(tid, "5v5"), ev, lg["5v5"]),
                "pp": rate_map(pp[pp["team_id"] == tid], toi_of(tid, "PP"), pp, lg["PP"]),
                "pk": rate_map(pp[pp["opp_id"] == tid], toi_of(tid, "PK"), pp, lg["PK"]),
                "fin": finish_map(ev[ev["team_id"] == tid]),
                "sv": finish_map(ev[ev["opp_id"] == tid]),
            }
            row = ss[ss["team_id"] == tid].iloc[0]
            cards.append({
                "season_id": int(sid), "season_year": int(row["season_year"]), "team_id": tid,
                "gp": int(row["gp"]), "champion": champ.get(int(row["season_year"])) == tid,
                **{k: round(float(n[k]), 3) for k in ("xgf60", "xga60", "pp_xgf60", "pk_xga60", "dsh", "dsv")},
                **{k + "_rank": int(n[k + "_rank"]) for k in ("xgf60", "xga60", "pp_xgf60", "pk_xga60", "dsh", "dsv")},
                "teams": len(teams),
                "maps": {k: site_grid(v) for k, v in maps.items()},
            })

    panel = {"ev_off": "ev", "ev_def": "ev", "pp": "st", "pk": "st", "fin": "fin", "sv": "fin"}
    for c in cards:
        for k, v in c["maps"].items():
            c["maps"][k] = [int(round(float(x) * STORE[panel[k]])) for x in v.ravel()]
    # grid points (site_grid): x0 = first column, y0 = top row, steps dx / dy
    grid = {"x0": float(XB[0]), "y0": float(YB[-2]), "dx": float(XB[1] - XB[0]), "dy": float(YB[1] - YB[0]),
            "nx": len(XB) - 1, "ny": len(YB) - 1}
    return {"grid": grid, "scales": SCALES, "store": STORE, "min_gp": MIN_GP, "cards": cards}


def index(out):
    """Small summary for the homepage and menus: which team-seasons have cards."""
    return [{k: c[k] for k in ("season_id", "season_year", "team_id", "gp", "champion")} for c in out["cards"]]


if __name__ == "__main__":
    out = build()
    print(json.dumps({**out, "cards": [{k: v for k, v in c.items() if k != "maps"} for c in out["cards"]]},
                     indent=1))
