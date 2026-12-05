"""
With / without: a team's 5v5 results with and without up to two of its skaters on
the ice, per season year (regular season + playoffs, as the skater cards), for the
site's WOWY page (src/wowy.md).

Built from the RAPM stints (rapm/stints.py): games with usable shift data only, so
team totals here can be a little below the Teams page's. 5v5 = 5 skaters each with
both goalies in, from the stint's strength state (stats/tables.py stint_sits).
Goals, xG and shots on goal are the stints' (shot_xg rows; penalty shots left out),
so every combination adds up to the team's total. xG is plain xG.

Per team and season year this stores the team's totals, each skater's on-ice
totals and each pair's together totals; the page derives the combinations:
  A and B together   pair(A, B)
  A without B        A - pair(A, B)
  B without A        B - pair(A, B)
  neither            team - A - B + pair(A, B)
Stats, in this order: toi (seconds), gf, ga, xgf, xga, sf, sa. Players also carry
name, position (F / D) and portrait URL (img, the league's asset server).
"""
import json
import sys
from itertools import combinations
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stats import tables as T  # noqa: E402  (also puts xg/ and rapm/ on sys.path)
import features as F  # noqa: E402
import stints as S  # noqa: E402

STATS = ["toi", "gf", "ga", "xgf", "xga", "sf", "sa"]


def team_side_stints(st):
    """One row per team and 5v5 stint: season_year, team_id, players, STATS."""
    st = st.copy()
    st["sit_home"], st["sit_visitor"] = T.stint_sits(st)
    parts = []
    for side, opp in (("home", "visitor"), ("visitor", "home")):
        d = st[st[f"sit_{side}"] == "5v5"]
        parts.append(pd.DataFrame({
            "season_year": d["season_year"], "team_id": d[f"{side}_team_id"], "players": d[f"{side}_players"],
            "toi": d["duration_s"], "gf": d[f"{side}_goals"], "ga": d[f"{opp}_goals"],
            "xgf": d[f"{side}_xg"], "xga": d[f"{opp}_xg"], "sf": d[f"{side}_shots"], "sa": d[f"{opp}_shots"]}))
    return pd.concat(parts, ignore_index=True)


def _vec(v):
    """[toi, gf, ga, xgf, xga, sf, sa] with whole numbers as ints and xG rounded."""
    return [int(round(x)) if c not in ("xgf", "xga") else round(float(x), 3) for c, x in zip(STATS, v)]


def build(stints=None):
    st = stints if stints is not None else S.build()
    d = team_side_stints(st)
    con = duckdb.connect()
    info = con.sql(f"""
        SELECT player_id, trim(first_name) || ' ' || trim(last_name) AS name, image_url FROM {F._src('players')}
    """).df().set_index("player_id")
    names, imgs = info["name"].to_dict(), info["image_url"].to_dict()
    pos = con.sql(f"""
        SELECT player_id, mode(CASE WHEN position IN ('D', 'LD', 'RD') THEN 'D' ELSE 'F' END) AS pos
        FROM {F._src('game_rosters')} WHERE position IS NOT NULL AND position <> 'G' GROUP BY 1
    """).df().set_index("player_id")["pos"].to_dict()

    groups = []
    for (year, team), g in d.groupby(["season_year", "team_id"]):
        vals = g[STATS].to_numpy(dtype=float)
        solo, pair = {}, {}
        for players, v in zip(g["players"], vals):
            ps = sorted(set(int(p) for p in players))
            for p in ps:
                solo[p] = solo.get(p, 0) + v
            for a, b in combinations(ps, 2):
                pair[(a, b)] = pair.get((a, b), 0) + v
        players = sorted(solo, key=lambda p: -solo[p][0])
        groups.append({
            "season_year": int(year), "team_id": int(team), "team": _vec(vals.sum(axis=0)),
            "players": [{"id": p, "name": names.get(p, str(p)), "pos": pos.get(p, "F"), "img": imgs.get(p),
                         "s": _vec(solo[p])}
                        for p in players],
            "pairs": {f"{a}-{b}": _vec(v) for (a, b), v in pair.items()}})
    return {"stats": STATS, "groups": groups}


if __name__ == "__main__":
    out = build()
    s = json.dumps(out, separators=(",", ":"))
    print(len(out["groups"]), "team-seasons,", round(len(s) / 1e6, 2), "MB")
    g = out["groups"][0]
    print(g["season_year"], g["team_id"], g["team"], g["players"][0])
