"""
Goalie cards: dSv (save % above expected) by shot location, per goalie and regular
season, for the site's goalie-cards page.

The offensive zone is split into geometric regions after war-on-ice's shot-location
map (points, faceoff circles, high slot, slot, low slot, the slot's two side wedges
and the low areas down to the goal line). Shots from behind the goal line (its
DownLow region) are left out. Regions are in feet: d = distance out from the goal
line (negative behind it), lat = sideways from the center line, positive = the
shooter's left (features.lateral_ft), so "L" regions are on the shooter's left.

  Point row   d >= 35 (the tops of the faceoff circles up to the blue line):
              R-Point | C-Point (|lat| <= 9) | L-Point
  Circle row  20 <= d < 35 (faceoff dots to the tops of the circles):
              R-1 (|lat| > 22) | R-2 | HighSlot (|lat| <= 9) | L-2 | L-1
  Low row     d < 20: Slot (|lat| <= 9, d >= 9), LowSlot (trapezoid from the posts,
              |lat| <= 4 at the goal line to 9 at d = 9), the Slot wedges (outside
              those, inside the line from the post (4, 0) to the dot (22, 20)), and
              the Low regions outside that line (down to the goal line).

Two stats, as on the Goalies page: dSv = (xG - goals) / shots x 100 (percentage
points) and GSAx/60 = (xG - goals) per 60 minutes in net. A region's GSAx/60 uses the
goalie's whole time in net (regular season, all situations, tables.goalies), so the
regions' GSAx/60 add up to the goalie's (less the shots outside every region). Shots: every shot on goal the goalie faced in the regular season in
any situation, not into an empty net (stats/tables.py shot_sit, by the goalie named
on the shot), with the plain `xg` column. The headline dSv counts every such shot (so
it matches the Goalies page, all situations); the regions use the shots with
coordinates (penalty shots have none) from in front of the goal line.

A card exists for a goalie and season with MIN_SHOTS shots faced. Percentiles are
within that season's card pool, per stat (ties counted half); a region's values and
percentiles are left out when the goalie faced fewer than MIN_REGION shots there.
"""
import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stats import tables as T  # noqa: E402  (also puts xg/ on sys.path)
from stats.rosters import current_teams  # noqa: E402
import features as F  # noqa: E402

MIN_SHOTS = 200   # regular-season shots faced for a card
MIN_REGION = 10   # shots faced in a region for its value
GOAL_LINE = 100 - F.GOAL_LINE_FT  # feet from center ice

# region order: top (blue line) to bottom, left to right as drawn (shooter's right first)
REGIONS = ["R-Point", "C-Point", "L-Point", "R-1", "R-2", "HighSlot", "L-2", "L-1",
           "R-Low", "R-Slot", "Slot", "L-Slot", "L-Low", "LowSlot"]


def region(d, lat):
    """Region names for arrays of d (feet out from the goal line) and lat (feet, + = shooter's left);
    None behind the goal line."""
    side = np.where(lat > 0, "L", "R")
    a = np.abs(lat)
    low_slot = (d >= 0) & (d < 9) & (a <= 4 + 5 / 9 * d)
    wedge = (d >= 0) & (a <= 4 + 0.9 * d)  # inside the post-to-dot line
    return np.select(
        [d < 0, d >= 35, (d >= 20) & (a <= 9), d >= 20,
         (d >= 9) & (a <= 9), low_slot, wedge],
        [None, np.where(a <= 9, "C-Point", np.char.add(side, "-Point")), "HighSlot",
         np.where(a <= 22, np.char.add(side, "-2"), np.char.add(side, "-1")),
         "Slot", "LowSlot", np.char.add(side, "-Slot")],
        np.char.add(side, "-Low")).astype(object)


def load(con):
    """Regular-season shots faced (not into an empty net) with their region (None: no coordinates
    or behind the goal line)."""
    T.setup(con)
    shots = con.sql("""
        SELECT g.season_year, x.game_id, x.eid AS event_idx, x.goalie_id AS player_id, x.is_goal, x.xg,
               CASE x.side WHEN 'home' THEN g.visitor_team_id ELSE g.home_team_id END AS team_id,
               g.date_played
        FROM shot_sit x JOIN g USING (game_id)
        WHERE g.season_type = 'regular' AND x.xg_source <> 'empty_net' AND x.goalie_id IS NOT NULL
    """).df()
    raw = F.load_raw(duckdb.connect())[["game_id", "event_idx", "x", "y", "att_far"]]
    shots = shots.merge(raw, on=["game_id", "event_idx"], how="left", validate="one_to_one")
    far = shots["att_far"].fillna(True).to_numpy()
    d = GOAL_LINE - np.where(far, 1.0, -1.0) * (shots["x"] - 300) / F.X_PER_FT
    lat = F.lateral_ft(shots["y"], far)
    has = shots["x"].notna().to_numpy()
    reg = region(np.nan_to_num(d), np.nan_to_num(lat))
    reg[~has] = None
    shots["region"] = reg
    shots["player_id"] = shots["player_id"].astype(int)
    return shots


def percentile(pool, x):
    """Percentile of x within pool (0-100), ties counted half."""
    v = np.sort(np.asarray(pool, dtype=float))
    return float(100 * (np.searchsorted(v, x, "left") + np.searchsorted(v, x, "right")) / 2 / len(v))


STATS = ("dsv", "gsax60")


def values(d, toi):
    """dSv (percentage points) and GSAx/60 of shots d, with toi seconds in net."""
    gsax = d["xg"].sum() - d["is_goal"].sum()
    return {"dsv": float(gsax / len(d) * 100), "gsax60": float(gsax / toi * 3600)}


def time_in_net(con):
    """Regular-season seconds in net per (season_year, player_id), all situations (tables.goalies)."""
    T.rosters(con)
    _, gstat = T.goalies(con)
    g = con.sql("SELECT game_id, season_year FROM g WHERE season_type = 'regular'").df()
    return gstat.merge(g, on="game_id").groupby(["season_year", "player_id"])["toi"].sum()


def build():
    con = duckdb.connect()
    shots = load(con)
    toi = time_in_net(con)
    players = pd.read_parquet(F.CLEAN / "players.parquet")
    name = dict(zip(players["player_id"], (players["first_name"] + " " + players["last_name"]).str.strip()))
    image = dict(zip(players["player_id"], players["image_url"]))
    cur = current_teams().set_index("player_id")["team_id"]

    cards = []
    for yr, s in shots.groupby("season_year"):
        n = s.groupby("player_id").size()
        pool = s[s["player_id"].isin(n[n >= MIN_SHOTS].index)]
        rows = []
        for pid, d in pool.groupby("player_id"):
            t = float(toi.get((yr, pid), 0.0))
            reg = {}
            for r, dr in d.groupby("region"):
                reg[r] = {"n": len(dr), **(values(dr, t) if len(dr) >= MIN_REGION else dict.fromkeys(STATS))}
            # the season's team: the one the goalie faced the most shots for
            team = int(d["team_id"].value_counts().idxmax())
            rows.append({"season_year": int(yr), "player_id": int(pid), "player": name.get(pid, f"#{pid}"),
                         "team_id": team, "image_url": image.get(pid), "toi_s": round(t),
                         "sa": len(d), "ga": int(d["is_goal"].sum()), "xga": round(float(d["xg"].sum()), 3),
                         **values(d, t), "regions": reg})
        # percentiles within the season's card pool, for each stat
        for k in STATS:
            heads = [r[k] for r in rows]
            for r in rows:
                r[k + "_pct"] = percentile(heads, r[k])
            for g in REGIONS:
                vals = [r["regions"][g][k] for r in rows if r["regions"].get(g, {}).get(k) is not None]
                for r in rows:
                    cell = r["regions"].setdefault(g, {"n": 0, **dict.fromkeys(STATS)})
                    cell[k + "_pct"] = percentile(vals, cell[k]) if cell[k] is not None else None
        cards.extend(rows)

    rnd = lambda v, k: None if v is None else round(v, 2 if k.endswith("_pct") else 4)  # noqa: E731
    keys = [*STATS, *(k + "_pct" for k in STATS)]
    for c in cards:
        for k in keys:
            c[k] = rnd(c[k], k)
        c["current_team_id"] = int(cur[c["player_id"]]) if c["player_id"] in cur.index else None
        c["regions"] = {g: {"n": v["n"], **{k: rnd(v[k], k) for k in keys}} for g, v in c["regions"].items()}
    return {"min_shots": MIN_SHOTS, "min_region": MIN_REGION, "regions": REGIONS, "cards": cards}


if __name__ == "__main__":
    out = build()
    for c in out["cards"]:
        print(c["season_year"], c["player"], c["sa"], round(c["toi_s"] / 60), c["dsv"], c["gsax60"], c["gsax60_pct"],
              {g: v["gsax60"] for g, v in c["regions"].items()})
