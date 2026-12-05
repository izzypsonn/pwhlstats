"""
Stat tables for the site's team, skater and goalie pages. Built from data/clean,
data/xg/shot_xg.parquet and the RAPM stints (rapm/stints.py); no API calls.

Games: final regular-season and playoff games with play-by-play (no preseason).

Tables have one row per player (or team) x game x situation, so the pages can add
up any set of seasons, a date range, season types and situations in the browser.
`games` gives each game's season, date and shift_ok; skater_games / goalie_games /
team_games hold the per-game team and game-level results; team_gold is the Gold Plan
race per team and season. `write_zip` packs them as CSVs for the Framework loader
src/data/stats.zip.py.

Situation (`sit`), always from the player's / team's own side, from the strength
table (manpower from penalties, goalie in/out from goalie changes):
  5v5   5 skaters each, both goalies in
  EV    other even strength (4v4, 3v3), both goalies in
  PP    more skaters than the opponent, both goalies in
  PK    fewer skaters than the opponent, both goalies in
  EA    own net empty (extra attacker or delayed penalty), opponent's goalie in
  EN    opponent's net empty, own goalie in
  XX    both nets empty
  UNK   no strength row (events with no period/time, events after an OT winner)
Skater counts are manpower (box), so a 6v5 with the goalie pulled is EA, not PP.

Event placement follows strength.py: in-play events (shots, goals, hits, blocks,
penalties) at t take the stretch with start_s < t <= end_s (t = 0: the first
stretch); faceoffs take start_s <= t < end_s. Overtime stops at the winning goal.

Shots: the feed has shots on goal and blocked shots but no missed shots, so there
is no Corsi / Fenwick. Shots and xG are the rows of shot_xg.parquet (shots on goal
incl. goals; xg_source model, empty_net, penalty_shot) with the plain `xg` column
(no shooter / goalie talent adjustment).

Skaters
  individual   from the events, all games: g, a1, a2, sog, ixg, blk (shots blocked),
               hit, hitt (hits taken), pen (penalties taken), pim, fow, fol.
  on-ice       toi, sf, sa, xgf, xga from the stints (shift data; games with
               games.exclude_shifts = 1 have none); penalty shots left out.
               gf, ga from the goal events' on-ice lists (event_on_ice, the feed's
               plus/minus lists), all games, penalty-shot goals left out.
  shift_ok     (games table) 1 for games with usable shift data. Rates per 60
               should use only those games, so numerator and TOI cover the same games.
Goalies
  sa, ga, xga  shots on goal faced (model + penalty_shot rows; empty-net shots
               excluded), by the goalie named on the shot.
  toi          time in net: strength stretches with the team's goalie in, assigned
               to the goalie of the latest goalie_in event (no shift data needed).
  decisions    W / L / OTL to the goalie in net (by goalie_in events) when the
               game-winning goal was scored; shootouts: the goalies at the end.
               SO (shutout): the only goalie with time in net for a team that
               allowed no goals. GS: the team's first goalie of the game.
Teams
  results      W (regulation), OTW, SOW, L, OTL, SOL, PTS (3 / 2 / 1 / 0) from the
               goal events (a game tied on goal events went to a shootout).
  special      ppg / shg from the goal events' official flags; ppo = opponent
               penalties flagged is_power_play with 2 or 5 minutes.
  toi          strength stretches by situation.
  pen / pend   penalties taken / drawn (= the opponent's penalties taken), all
               penalty events incl. coincidental minors and misconducts.
  gold race    Gold Plan: once a team is mathematically eliminated from the
               playoffs (top PLAYOFF_SPOTS on points, in its conference from 2026-27,
               when the league split into conferences, league-wide before; during the
               season a tie on points counts as alive; once the schedule is complete,
               teams below the line on regulation wins, ROW, wins join with 0 points),
               gold_pts = its points in later games, gold_gp / gold_w / gold_otw /
               gold_otl / gold_l the record of those games (blank if not in the race).
               gold = 1 for teams in the race; gold_pts is blank for the others.
"""
import io
import json
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
for sub in ("xg", "ingest", "rapm"):
    sys.path.insert(0, str(ROOT / sub))
import features as F  # noqa: E402  (season_years, _src)
import stints as S  # noqa: E402
from strength import period_len  # noqa: E402
from pwhl_ingest import roster_players  # noqa: E402

SEASON_TYPES = ("regular", "playoffs")
SHOT_XG = (ROOT / "data" / "xg" / "shot_xg.parquet").as_posix()

SIT_SQL = """CASE WHEN {og} = 1 AND {pg} = 1 THEN
                 CASE WHEN {own} = {opp} THEN CASE WHEN {own} = 5 THEN '5v5' ELSE 'EV' END
                      WHEN {own} > {opp} THEN 'PP' ELSE 'PK' END
             WHEN {og} = 0 AND {pg} = 1 THEN 'EA'
             WHEN {og} = 1 AND {pg} = 0 THEN 'EN'
             ELSE 'XX' END"""
SIT_HOME = SIT_SQL.format(own="home_skaters", opp="visitor_skaters", og="home_goalie_in", pg="visitor_goalie_in")
SIT_VIS = SIT_SQL.format(own="visitor_skaters", opp="home_skaters", og="visitor_goalie_in", pg="home_goalie_in")

IN_PLAY = "((st.start_s < e.t AND e.t <= st.end_s) OR (e.t = 0 AND st.start_s = 0))"
STOPPAGE = "(st.start_s <= e.t AND e.t <= st.end_s)"


def setup(con):
    """Temp tables: g (games), st (strength with OT cut and situations), shots."""
    src = {n: F._src(n) for n in ("games", "seasons", "strength", "events", "shifts")}
    years = F.season_years()
    con.execute("CREATE OR REPLACE TEMP TABLE years AS SELECT * FROM df",
                ) if False else None
    yr = pd.DataFrame({"season_id": list(years), "season_year": [int(v) for v in years.values()]})
    con.register("yr", yr)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE g AS
        SELECT g.game_id, g.season_id, y.season_year, s.season_type, g.date_played,
               g.home_team_id, g.visiting_team_id AS visitor_team_id,
               (g.exclude_shifts = 0 AND EXISTS (SELECT 1 FROM {src['shifts']} sh
                                                 WHERE sh.game_id = g.game_id))::INT AS shift_ok
        FROM {src['games']} g JOIN {src['seasons']} s USING (season_id) JOIN yr y USING (season_id)
        WHERE s.season_type IN {SEASON_TYPES} AND g.final = 1 AND g.has_pbp = 1
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE ev AS
        SELECT e.* FROM {src['events']} e JOIN g USING (game_id)
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE st AS
        WITH cut AS (SELECT game_id, period, min(period_time_s) AS cut FROM ev
                     WHERE event = 'goal' AND period > 3 GROUP BY ALL)
        SELECT s.game_id, s.period, s.start_s, least(s.end_s, coalesce(c.cut, s.end_s)) AS end_s,
               s.home_skaters, s.visitor_skaters, s.home_goalie_in, s.visitor_goalie_in,
               {SIT_HOME} AS sit_home, {SIT_VIS} AS sit_visitor
        FROM {src['strength']} s JOIN g USING (game_id)
        LEFT JOIN cut c USING (game_id, period)
        WHERE c.cut IS NULL OR s.start_s < c.cut
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE shots AS
        SELECT x.game_id, x.event_idx, x.goal_event_idx, x.period::INT AS period, x.period_time_s AS t,
               x.team_id, x.shooter_id, x.goalie_id, x.is_goal, x.xg, x.xg_source,
               CASE WHEN x.team_id = g.home_team_id THEN 'home' ELSE 'visitor' END AS side
        FROM read_parquet('{SHOT_XG}') x JOIN g USING (game_id)
    """)
    # situations of every event (faceoffs as stoppages) and of every shot on goal
    con.execute("CREATE OR REPLACE TEMP TABLE ev_sit AS " + placed("""
        SELECT game_id, event_idx AS eid, period, period_time_s AS t FROM ev WHERE event <> 'faceoff'""")
        + " UNION ALL " + placed("""
        SELECT game_id, event_idx AS eid, period, period_time_s AS t FROM ev WHERE event = 'faceoff'""", STOPPAGE))
    con.execute("CREATE OR REPLACE TEMP TABLE shot_sit AS " + placed("""
        SELECT game_id, event_idx AS eid, period, t, goalie_id, is_goal, xg, xg_source, side FROM shots"""))


def placed(ev_sql, cond=IN_PLAY):
    """ev_sql: a query with game_id, eid (unique per game), period, t. Adds sit_home /
    sit_visitor ('UNK' when no strength stretch holds the event)."""
    return f"""
        SELECT e.*, coalesce(st.sit_home, 'UNK') AS sit_home, coalesce(st.sit_visitor, 'UNK') AS sit_visitor
        FROM ({ev_sql}) e
        LEFT JOIN st ON st.game_id = e.game_id AND st.period = e.period AND {cond}
        QUALIFY row_number() OVER (PARTITION BY e.game_id, e.eid
                                   ORDER BY (e.t < st.end_s) DESC, st.start_s DESC) = 1
    """


def rosters(con):
    """Player-games of dressed players with side, team and position group."""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE ros AS
        SELECT r.game_id, r.player_id, r.side, g.season_id, g.shift_ok,
               CASE r.side WHEN 'home' THEN g.home_team_id ELSE g.visitor_team_id END AS team_id,
               CASE WHEN r.position = 'G' THEN 'G' WHEN r.position IN ('D', 'LD', 'RD') THEN 'D'
                    WHEN r.position IS NULL THEN NULL ELSE 'F' END AS pos
        FROM {F._src('game_rosters')} r JOIN g USING (game_id)
    """)


# --- skaters -------------------------------------------------------------------
def skater_individual(con):
    ep = F._src("event_players")
    rows = con.sql(f"""
        WITH ep AS (
            SELECT e.game_id, e.event, e.home_win, e.penalty_minutes, p.player_id, p.role,
                   coalesce(s.sit_home, 'UNK') AS sit_home, coalesce(s.sit_visitor, 'UNK') AS sit_visitor
            FROM ev e JOIN {ep} p USING (game_id, event_idx)
            LEFT JOIN ev_sit s ON s.game_id = e.game_id AND s.eid = e.event_idx
        ), stat AS (
            SELECT game_id, player_id, sit_home, sit_visitor,
                   CASE WHEN event = 'goal' AND role = 'goal_scorer' THEN 'g'
                        WHEN event = 'goal' AND role = 'assist_1' THEN 'a1'
                        WHEN event = 'goal' AND role = 'assist_2' THEN 'a2'
                        WHEN event = 'blocked_shot' AND role = 'blocker' THEN 'blk'
                        WHEN event = 'hit' AND role = 'player' THEN 'hit'
                        WHEN event = 'hit' AND role = 'onplayer' THEN 'hitt'
                        WHEN event = 'penalty' AND role = 'penalty_taken_by' THEN 'pen'
                        WHEN event = 'faceoff' AND role = 'faceoff_home' THEN CASE WHEN home_win = 1 THEN 'fow' ELSE 'fol' END
                        WHEN event = 'faceoff' AND role = 'faceoff_visitor' THEN CASE WHEN home_win = 1 THEN 'fol' ELSE 'fow' END
                   END AS stat, 1.0 AS v
            FROM ep
            UNION ALL
            SELECT game_id, player_id, sit_home, sit_visitor, 'pim', penalty_minutes FROM ep
            WHERE event = 'penalty' AND role = 'penalty_taken_by'
        ), shot AS (
            SELECT x.game_id, x.shooter_id AS player_id, s.sit_home, s.sit_visitor, x.xg
            FROM shots x JOIN shot_sit s ON s.game_id = x.game_id AND s.eid = x.event_idx
        ), allstat AS (
            SELECT * FROM stat WHERE stat IS NOT NULL
            UNION ALL SELECT game_id, player_id, sit_home, sit_visitor, 'sog', 1.0 FROM shot
            UNION ALL SELECT game_id, player_id, sit_home, sit_visitor, 'ixg', xg FROM shot
        )
        SELECT r.player_id, r.game_id,
               CASE r.side WHEN 'home' THEN a.sit_home ELSE a.sit_visitor END AS sit, a.stat, sum(a.v) AS v
        FROM allstat a JOIN ros r USING (game_id, player_id)
        GROUP BY ALL
    """).df()
    return rows.pivot_table(index=["player_id", "game_id", "sit"],
                            columns="stat", values="v", aggfunc="sum", fill_value=0).reset_index()


def stint_sits(st):
    """sit_home / sit_visitor for stints (state like '6v5' counts the extra attacker)."""
    out = {}
    ok = st["state"].notna()
    hv = st.loc[ok, "state"].str.split("v", expand=True).astype(int)
    hg, vg = st.loc[ok, "home_goalie_in"].astype(int), st.loc[ok, "visitor_goalie_in"].astype(int)
    h, v = hv[0] - (1 - hg), hv[1] - (1 - vg)
    for side, own, opp, og, pg in (("home", h, v, hg, vg), ("visitor", v, h, vg, hg)):
        sit = np.select(
            [(og == 1) & (pg == 1) & (own == opp) & (own == 5), (og == 1) & (pg == 1) & (own == opp),
             (og == 1) & (pg == 1) & (own > opp), (og == 1) & (pg == 1),
             (og == 0) & (pg == 1), (og == 1) & (pg == 0)],
            ["5v5", "EV", "PP", "PK", "EA", "EN"], "XX")
        s = pd.Series("UNK", index=st.index, dtype=object)
        s[ok] = sit
        out[side] = s
    return out["home"], out["visitor"]


def skater_onice(con, stints=None):
    st = stints if stints is not None else S.build()
    st = st.copy()
    st["sit_home"], st["sit_visitor"] = stint_sits(st)
    parts = []
    for side, opp in (("home", "visitor"), ("visitor", "home")):
        d = st[["game_id", f"{side}_players", f"sit_{side}", "duration_s",
                f"{side}_shots", f"{opp}_shots", f"{side}_xg", f"{opp}_xg"]].copy()
        d.columns = ["game_id", "player_id", "sit", "toi", "sf", "sa", "xgf", "xga"]
        d = d.explode("player_id").dropna(subset=["player_id"])
        d["player_id"] = d["player_id"].astype(int)
        parts.append(d)
    on = pd.concat(parts).groupby(["game_id", "player_id", "sit"], as_index=False).sum()
    con.register("onice", on)
    toi = con.sql("""
        SELECT r.player_id, r.game_id, o.sit,
               sum(o.toi) AS toi, sum(o.sf) AS sf, sum(o.sa) AS sa, sum(o.xgf) AS xgf, sum(o.xga) AS xga
        FROM onice o JOIN ros r USING (game_id, player_id) GROUP BY ALL
    """).df()
    goals = con.sql(placed("""
        SELECT e.game_id, e.event_idx AS eid, e.period, e.period_time_s AS t, e.team_id
        FROM ev e WHERE e.event = 'goal'
          AND NOT EXISTS (SELECT 1 FROM shots x WHERE x.game_id = e.game_id AND x.goal_event_idx = e.event_idx
                          AND x.xg_source = 'penalty_shot')
    """)).df()
    con.register("goal_sit", goals)
    gfga = con.sql(f"""
        SELECT r.player_id, r.game_id,
               CASE r.side WHEN 'home' THEN s.sit_home ELSE s.sit_visitor END AS sit,
               sum((s.team_id = r.team_id)::INT) AS gf, sum((s.team_id <> r.team_id)::INT) AS ga
        FROM goal_sit s JOIN {F._src('event_on_ice')} o ON o.game_id = s.game_id AND o.event_idx = s.eid
        JOIN ros r ON r.game_id = o.game_id AND r.player_id = o.player_id
        GROUP BY ALL
    """).df()
    return toi.merge(gfga, on=["player_id", "game_id", "sit"], how="outer")


SKATER_STATS = ["toi", "g", "a1", "a2", "sog", "ixg", "blk", "hit", "hitt", "pen", "pim", "fow", "fol",
                "gf", "ga", "sf", "sa", "xgf", "xga"]


def skaters(con, stints=None):
    key = ["player_id", "game_id", "sit"]
    s = skater_individual(con).merge(skater_onice(con, stints), on=key, how="outer")
    for c in SKATER_STATS:
        s[c] = s[c].fillna(0) if c in s else 0
    games = con.sql("""
        SELECT player_id, game_id, team_id, pos
        FROM ros WHERE player_id IN (SELECT player_id FROM ros GROUP BY 1 HAVING mode(pos) <> 'G')
        ORDER BY game_id, player_id
    """).df()
    skaters_ids = set(games["player_id"])
    s = s[s["player_id"].isin(skaters_ids)]
    return games, s[key + SKATER_STATS]


# --- goalies -------------------------------------------------------------------
def goalie_timeline(con):
    """Per (game, side): sorted [(abs_t, goalie_id)] from goalie_in events; side from
    the goalie's roster side. abs_t = seconds since the start of the game."""
    ch = con.sql(f"""
        SELECT e.game_id, e.period, e.period_time_s AS t, e.event_idx, p.player_id, r.side, g.season_type
        FROM ev e JOIN {F._src('event_players')} p USING (game_id, event_idx)
        JOIN ros r ON r.game_id = e.game_id AND r.player_id = p.player_id
        JOIN g ON g.game_id = e.game_id
        WHERE e.event = 'goalie_change' AND p.role = 'goalie_in'
        ORDER BY e.game_id, e.period, e.period_time_s, e.event_idx
    """).df()
    ch["abs_t"] = [abs_t(p, t, ty) for p, t, ty in zip(ch["period"], ch["t"], ch["season_type"])]
    return {k: list(zip(v["abs_t"], v["player_id"])) for k, v in ch.groupby(["game_id", "side"])}


def abs_t(period, t, season_type):
    return sum(period_len(q, season_type) for q in range(1, int(period))) + int(t)


def goalie_at(timeline, t, fallback):
    """Goalie in net at abs time t (latest goalie_in at or before t)."""
    if not timeline:
        return fallback
    g = timeline[0][1]
    for at, pid in timeline:
        if at <= t:
            g = pid
        else:
            break
    return g


def goalies(con):
    tl = goalie_timeline(con)
    games = con.sql("SELECT * FROM g").df().set_index("game_id")
    # fallback goalie per (game, side): most shots faced
    fb = con.sql("""
        SELECT game_id, CASE side WHEN 'home' THEN 'visitor' ELSE 'home' END AS dside, goalie_id, count(*) n
        FROM shots WHERE xg_source <> 'empty_net' GROUP BY 1, 2, 3
        QUALIFY row_number() OVER (PARTITION BY game_id, dside ORDER BY n DESC) = 1
    """).df()
    fallback = {(r.game_id, r.dside): r.goalie_id for r in fb.itertuples()}

    # time in net
    st = con.sql("SELECT * FROM st").df()
    rows = []
    for r in st.itertuples():
        ty = games.at[r.game_id, "season_type"]
        a, b = abs_t(r.period, r.start_s, ty), abs_t(r.period, r.end_s, ty)
        for side in ("home", "visitor"):
            if getattr(r, f"{side}_goalie_in") != 1 or b <= a:
                continue
            line = tl.get((r.game_id, side), [])
            cuts = [a] + [t for t, _ in line if a < t < b] + [b]
            for t0, t1 in zip(cuts[:-1], cuts[1:]):
                pid = goalie_at(line, t0, fallback.get((r.game_id, side)))
                if pid is not None:
                    rows.append((r.game_id, side, int(pid), getattr(r, f"sit_{side}"), t1 - t0))
    toi = pd.DataFrame(rows, columns=["game_id", "side", "player_id", "sit", "toi"])
    toi = toi.groupby(["game_id", "side", "player_id", "sit"], as_index=False)["toi"].sum()

    # shots faced
    faced = con.sql("""
        SELECT game_id, CASE side WHEN 'home' THEN 'visitor' ELSE 'home' END AS gside, goalie_id AS player_id,
               CASE side WHEN 'home' THEN sit_visitor ELSE sit_home END AS sit,
               count(*) AS sa, sum(is_goal) AS ga, sum(xg) AS xga
        FROM shot_sit WHERE xg_source <> 'empty_net' GROUP BY ALL
    """).df().rename(columns={"gside": "side"})
    gs = toi.merge(faced, on=["game_id", "side", "player_id", "sit"], how="outer").fillna(
        {"toi": 0, "sa": 0, "ga": 0, "xga": 0})

    # decisions, starts, shutouts
    goals = con.sql("""
        SELECT e.game_id, e.period, e.period_time_s AS t, e.event_idx,
               CASE WHEN e.team_id = g.home_team_id THEN 'home' ELSE 'visitor' END AS side, g.season_type
        FROM ev e JOIN g USING (game_id) WHERE e.event = 'goal'
        ORDER BY e.game_id, e.period, e.period_time_s, e.event_idx
    """).df()
    res = game_results(con).set_index(["game_id", "side"])
    played = gs[(gs["toi"] > 0) | (gs["sa"] > 0)]
    dec = []
    for (gid, side), grp in played.groupby(["game_id", "side"]):
        ids = sorted(set(grp["player_id"]))
        line = tl.get((gid, side), [])
        fbk = fallback.get((gid, side), ids[0])
        starter = goalie_at(line, 0, fbk)
        rr = res.loc[(gid, side)]
        gl = goals[goals["game_id"] == gid]
        if rr["so"]:
            t_dec = 10 ** 6  # end of game
        else:
            win_side = side if rr["win"] else ("visitor" if side == "home" else "home")
            lose_goals = (gl["side"] != win_side).sum()
            wg = gl[gl["side"] == win_side].iloc[lose_goals]
            t_dec = abs_t(wg["period"], wg["t"], wg["season_type"])
        decider = goalie_at(line, t_dec - 1 if not rr["so"] else t_dec, fbk)
        ga_team = (gl["side"] != side).sum()
        for pid in ids:
            dec.append({"game_id": gid, "side": side, "player_id": pid, "gp": 1, "gs": int(pid == starter),
                        "w": int(pid == decider and rr["win"]),
                        "l": int(pid == decider and not rr["win"] and not rr["ot"] and not rr["so"]),
                        "otl": int(pid == decider and not rr["win"] and (rr["ot"] or rr["so"])),
                        "so": int(ga_team == 0 and len(ids) == 1)})
    dec = pd.DataFrame(dec)
    team = games[["season_id", "home_team_id", "visitor_team_id"]]

    def add_team(d):
        d = d.join(team, on="game_id")
        d["team_id"] = np.where(d["side"] == "home", d["home_team_id"], d["visitor_team_id"])
        return d

    gg = add_team(dec)[["player_id", "game_id", "team_id", "gp", "gs", "w", "l", "otl", "so"]]
    gstat = gs.groupby(["player_id", "game_id", "sit"], as_index=False)[["toi", "sa", "ga", "xga"]].sum()
    return gg, gstat


# --- teams ---------------------------------------------------------------------
def game_results(con):
    """One row per team-game: win, ot, so flags and goals (no shootout goals)."""
    return con.sql("""
        WITH gl AS (
            SELECT game_id, sum((team_id = home_team_id)::INT) AS hg, sum((team_id <> home_team_id)::INT) AS vg,
                   max(period) AS last_p
            FROM ev JOIN g USING (game_id) WHERE event = 'goal' GROUP BY 1
        ), r AS (
            SELECT g.game_id, g.season_id, g.home_team_id, g.visitor_team_id,
                   (gm.home_goals > gm.visiting_goals) AS home_win,
                   coalesce(gl.hg, 0) = coalesce(gl.vg, 0) AS so,
                   coalesce(gl.hg, 0) <> coalesce(gl.vg, 0) AS decided
            FROM g JOIN """ + F._src("games") + """ gm USING (game_id)
            LEFT JOIN gl USING (game_id)
        ), ot AS (
            SELECT g.game_id, bool_or(e.period > 3) AS ot FROM g LEFT JOIN ev e
              ON e.game_id = g.game_id AND e.event = 'goal' GROUP BY 1
        )
        SELECT r.game_id, r.season_id, 'home' AS side, r.home_team_id AS team_id,
               r.home_win AS win, coalesce(ot.ot, false) AND NOT r.so AS ot, r.so
        FROM r JOIN ot USING (game_id)
        UNION ALL
        SELECT r.game_id, r.season_id, 'visitor', r.visitor_team_id,
               NOT r.home_win, coalesce(ot.ot, false) AND NOT r.so, r.so
        FROM r JOIN ot USING (game_id)
    """).df()


PLAYOFF_SPOTS = 4  # playoff teams per conference (2026-27 on), per league before that


def _max_flow(cap, s, t):
    """Edmonds-Karp max flow on a dict-of-dicts capacity graph (changed in place)."""
    flow = 0
    while True:
        parent, queue = {s: None}, [s]
        for u in queue:
            for v, c in cap[u].items():
                if c > 0 and v not in parent:
                    parent[v] = u
                    queue.append(v)
        if t not in parent:
            return flow
        b, v = float("inf"), t
        while parent[v] is not None:
            b, v = min(b, cap[parent[v]][v]), parent[v]
        v = t
        while parent[v] is not None:
            u = parent[v]
            cap[u][v] -= b
            cap[v][u] = cap[v].get(u, 0) + b
            v = u
        flow += b


def _can_fit(pairs, room):
    """pairs: {(a, b): games left between a and b}; room: team -> most points it may
    still gain (None = no limit). Every game hands out exactly 3 points (3-0, 2-1,
    1-2, 0-3), so c games give a and b any integer split of 3c: a flow problem."""
    if any(r is not None and r < 0 for r in room.values()):
        return False
    cap = defaultdict(dict)
    for (a, b), n in pairs.items():
        cap["s"][(a, b)] = 3 * n
        cap[(a, b)][a] = cap[(a, b)][b] = 3 * n
    for j, r in room.items():
        cap[j]["t"] = 10 ** 9 if r is None else r
    return _max_flow(cap, "s", "t") == 3 * sum(pairs.values())


def _eliminated(i, pts, remaining, spots=PLAYOFF_SPOTS):
    """True if team i can no longer finish in the top `spots` on points, even by
    winning every remaining game in regulation with every other game going its
    way. Finishing level on points counts as still alive (tiebreakers ignored)."""
    best = pts[i] + 3 * sum(i in g for g in remaining)
    others = [j for j in pts if j != i]
    pairs = Counter(tuple(sorted(g)) for g in remaining if i not in g)
    left = Counter(t for g in pairs.elements() for t in g)
    above = {j for j in others if pts[j] > best}
    if len(above) >= spots:
        return True
    could = [j for j in others if j not in above and pts[j] + 3 * left[j] > best]
    if len(above) + len(could) <= spots - 1:
        return False
    # alive if some set of spots - 1 teams (incl. those already above) can be let
    # past while every other team stays at or below `best`
    for extra in combinations(sorted(could, key=lambda j: -pts[j]), spots - 1 - len(above)):
        free = above | set(extra)
        if _can_fit(pairs, {j: None if j in free else best - pts[j] for j in others}):
            return False
    return True


def _conferences():
    """(season_id, team_id) -> conference from the raw schedule (division_long:
    "Eastern Conference" etc. from 2026-27, "PWHL" before)."""
    path = (ROOT / "data" / "raw" / "schedule" / "season=*.parquet").as_posix()
    rows = duckdb.sql(f"""
        SELECT DISTINCT CAST(season_id AS BIGINT), CAST(team AS BIGINT), conf FROM (
            SELECT season_id, home_team AS team, home_team_division_long AS conf FROM read_parquet('{path}', union_by_name = true)
            UNION ALL
            SELECT season_id, visiting_team, visiting_team_division_long FROM read_parquet('{path}', union_by_name = true))
        WHERE conf IS NOT NULL
    """).fetchall()
    return {(s, t): c for s, t, c in rows}


def _race_games(i, mates, remaining):
    """Remaining games that matter for team i's playoff race within `mates` (its
    conference, or the league): all of i's own games (its best case wins them all), and
    games between two other teams in the race. A race team's game against a team
    outside it can go to the outsider, as suits i best, so it is left out."""
    return [g for g in remaining if i in g or (g[0] in mates and g[1] in mates)]


def gold_race(con, res):
    """Gold Plan race per team and regular season: gold = 1 once the team is
    mathematically eliminated from the playoffs (checked after every game, in game
    time order, against the full schedule), gold_pts = points earned in its games
    after that, with the record of those games (gold_w regulation wins, gold_otw
    OT / shootout wins, gold_otl OT / shootout losses, gold_l regulation losses;
    gold_gp games), elim_date = date of the game after which it was eliminated.
    The league ranks the race by gold_pts, then gold_w, then gold_otw.
    Seasons with conferences (the raw schedule's division_long, "PWHL" for every team
    before 2026-27) decide elimination within each conference; the race itself stays
    league-wide."""
    conf = _conferences()
    sched = con.sql(f"""
        SELECT g.game_id, g.season_id, g.game_datetime, g.date_played,
               g.home_team_id, g.visiting_team_id AS visitor_team_id
        FROM {F._src('games')} g JOIN {F._src('seasons')} s USING (season_id)
        WHERE s.season_type = 'regular'
        ORDER BY g.season_id, g.game_datetime, g.game_id
    """).df()
    pts = res.set_index(["game_id", "team_id"])["pts"].to_dict()
    kind = {(r.game_id, r.team_id): ("w" if not (r.ot or r.so) else "otw") if r.win
            else ("l" if not (r.ot or r.so) else "otl") for r in res.itertuples()}
    # tiebreakers for final standings: regulation wins, regulation + OT wins, wins
    tb = res.assign(rw=res["win"] & ~res["ot"] & ~res["so"], row=res["win"] & ~res["so"])
    tb = tb.groupby(["season_id", "team_id"])[["rw", "row", "win"]].sum()
    played = set(res["game_id"])
    out = []
    for sid, sg in sched.groupby("season_id"):
        if not sg["game_id"].isin(played).any():
            continue
        teams_ = set(sg["home_team_id"]) | set(sg["visitor_team_id"])
        # playoff race groups: one per conference, or the whole league
        group = {t: conf.get((sid, t), "PWHL") for t in teams_}
        if len(set(group.values()) - {"PWHL"}) < 2:
            group = dict.fromkeys(teams_, "PWHL")
        mates = {t: {u for u in teams_ if group[u] == group[t]} for t in teams_}
        p, gold, elim = dict.fromkeys(teams_, 0), dict.fromkeys(teams_, 0), {}
        rec = {t: Counter() for t in teams_}
        remaining = [(r.home_team_id, r.visitor_team_id) for r in sg.itertuples()]
        for r in sg.itertuples():
            if r.game_id not in played:
                continue
            remaining.remove((r.home_team_id, r.visitor_team_id))
            for t in (r.home_team_id, r.visitor_team_id):
                v = int(pts[(r.game_id, t)])
                p[t] += v
                if t in elim:
                    gold[t] += v
                    rec[t][kind[(r.game_id, t)]] += 1
            for t in teams_:
                if t not in elim and _eliminated(t, {u: p[u] for u in mates[t]},
                                                 _race_games(t, mates[t], remaining)):
                    elim[t] = r.date_played
            last = r.date_played
        if not remaining:  # season over: teams below the playoff line on tiebreakers
            for g_ in set(group.values()):
                order = sorted((t for t in teams_ if group[t] == g_),
                               key=lambda t: (p[t], *tb.loc[(sid, t)]), reverse=True)
                for t in order[PLAYOFF_SPOTS:]:
                    elim.setdefault(t, last)
        for t in teams_:
            row = {"team_id": t, "season_id": sid, "gold": int(t in elim), "elim_date": elim.get(t)}
            if t in elim:
                row |= {"gold_pts": gold[t], "gold_gp": sum(rec[t].values()),
                        **{f"gold_{k}": rec[t][k] for k in ("w", "otw", "otl", "l")}}
            out.append(row)
    return pd.DataFrame(out, columns=["team_id", "season_id", "gold", "gold_pts", "gold_gp", "gold_w",
                                      "gold_otw", "gold_otl", "gold_l", "elim_date"])


def teams(con):
    res = game_results(con)
    res["w"] = (res["win"] & ~res["ot"] & ~res["so"]).astype(int)
    res["otw"] = (res["win"] & res["ot"]).astype(int)
    res["sow"] = (res["win"] & res["so"]).astype(int)
    res["l"] = (~res["win"] & ~res["ot"] & ~res["so"]).astype(int)
    res["otl"] = (~res["win"] & res["ot"]).astype(int)
    res["sol"] = (~res["win"] & res["so"]).astype(int)
    res["pts"] = 3 * res["w"] + 2 * (res["otw"] + res["sow"]) + res["otl"] + res["sol"]
    res["gp"] = 1
    con.register("res", res)
    sp = con.sql("""
        WITH gside AS (
            SELECT e.game_id, CASE WHEN e.team_id = g.home_team_id THEN 'home' ELSE 'visitor' END AS side,
                   e.event, e.is_power_play, e.is_short_handed, e.penalty_minutes
            FROM ev e JOIN g USING (game_id) WHERE e.event IN ('goal', 'penalty')
        ), t AS (
            SELECT game_id, side,
                   count(*) FILTER (WHERE event = 'goal' AND is_power_play = 1) AS ppg,
                   count(*) FILTER (WHERE event = 'goal' AND is_short_handed = 1) AS shg,
                   count(*) FILTER (WHERE event = 'penalty' AND is_power_play = 1
                                    AND penalty_minutes IN (2, 5)) AS pp_pens
            FROM gside GROUP BY ALL
        )
        SELECT r.game_id, r.side, coalesce(a.ppg, 0) AS ppg, coalesce(a.shg, 0) AS shg,
               coalesce(b.pp_pens, 0) AS ppo, coalesce(b.ppg, 0) AS ppga, coalesce(a.pp_pens, 0) AS tsh,
               coalesce(b.shg, 0) AS shga
        FROM res r
        LEFT JOIN t a ON a.game_id = r.game_id AND a.side = r.side
        LEFT JOIN t b ON b.game_id = r.game_id AND b.side <> r.side
    """).df()
    tg = res.merge(sp, on=["game_id", "side"])
    # two rows per game: the opponent is the game's other team id
    tg["opponent_team_id"] = tg.groupby("game_id")["team_id"].transform("sum") - tg["team_id"]
    tg["home"] = (tg["side"] == "home").astype(int)  # 1 / 0 (pandas would write True / False)
    tgames = tg[["team_id", "opponent_team_id", "home", "game_id", "w", "otw", "sow", "l", "otl", "sol", "pts",
                 "ppg", "ppo", "ppga", "tsh", "shg", "shga"]].sort_values(["game_id", "team_id"])
    tgold = gold_race(con, res)

    tstat = con.sql(f"""
        WITH both_sides AS (SELECT 'home' AS side UNION ALL SELECT 'visitor'),
        toi AS (
            SELECT st.game_id, b.side, CASE b.side WHEN 'home' THEN sit_home ELSE sit_visitor END AS sit,
                   'toi' AS stat, sum(end_s - start_s)::DOUBLE AS v
            FROM st CROSS JOIN both_sides b GROUP BY ALL
        ), sh AS (
            SELECT x.game_id, b.side, CASE b.side WHEN 'home' THEN sit_home ELSE sit_visitor END AS sit,
                   x.side = b.side AS own, x.is_goal, x.xg
            FROM shot_sit x CROSS JOIN both_sides b
        ), shs AS (
            SELECT game_id, side, sit, CASE WHEN own THEN 'sf' ELSE 'sa' END, count(*)::DOUBLE FROM sh GROUP BY ALL
            UNION ALL SELECT game_id, side, sit, CASE WHEN own THEN 'gf' ELSE 'ga' END, sum(is_goal) FROM sh GROUP BY ALL
            UNION ALL SELECT game_id, side, sit, CASE WHEN own THEN 'xgf' ELSE 'xga' END, sum(xg) FROM sh GROUP BY ALL
        ), evs AS (
            SELECT e.game_id, b.side, CASE b.side WHEN 'home' THEN s.sit_home ELSE s.sit_visitor END AS sit,
                   e.event, e.home_win, e.penalty_minutes,
                   (e.team_id = CASE b.side WHEN 'home' THEN g.home_team_id ELSE g.visitor_team_id END) AS own
            FROM ev e JOIN g USING (game_id) CROSS JOIN both_sides b
            LEFT JOIN ev_sit s ON s.game_id = e.game_id AND s.eid = e.event_idx
            WHERE e.event IN ('faceoff', 'hit', 'blocked_shot', 'penalty')
        ), evs2 AS (
            SELECT game_id, side, coalesce(sit, 'UNK') AS sit,
                   CASE WHEN event = 'faceoff' THEN
                            CASE WHEN (home_win = 1) = (side = 'home') THEN 'fow' ELSE 'fol' END
                        WHEN event = 'hit' THEN CASE WHEN own THEN 'hit' ELSE 'hitt' END
                        WHEN event = 'blocked_shot' THEN CASE WHEN own THEN 'sblk' ELSE 'blk' END
                        WHEN event = 'penalty' THEN CASE WHEN own THEN 'pen' ELSE 'pend' END END AS stat, 1.0 AS v
            FROM evs
            UNION ALL
            SELECT game_id, side, coalesce(sit, 'UNK'), 'pim', penalty_minutes FROM evs WHERE event = 'penalty' AND own
        )
        SELECT r.team_id, r.game_id, a.sit, a.stat, sum(a.v) AS v
        FROM (SELECT * FROM toi UNION ALL SELECT * FROM shs UNION ALL SELECT * FROM evs2 WHERE stat IS NOT NULL) a
        JOIN res r ON r.game_id = a.game_id AND r.side = a.side
        GROUP BY ALL
    """).df()
    tstat = tstat.pivot_table(index=["team_id", "game_id", "sit"], columns="stat", values="v",
                              aggfunc="sum", fill_value=0).reset_index()
    tstat = tstat.drop(columns=[c for c in ("fow", "fol", "hit", "hitt", "blk", "sblk") if c in tstat])  # unused by the site
    return tgames, tstat, tgold


# --- output --------------------------------------------------------------------
def build(stints=None):
    con = duckdb.connect()
    setup(con)
    rosters(con)
    sk_games, sk = skaters(con, stints)
    gg, gstat = goalies(con)
    tgames, tstat, tgold = teams(con)
    games = con.sql("SELECT game_id, season_id, date_played AS date, shift_ok FROM g ORDER BY game_id").df()
    seasons = con.sql(f"""
        SELECT s.season_id, y.season_year, s.season_type
        FROM {F._src('seasons')} s JOIN yr y USING (season_id)
        WHERE s.season_type IN {SEASON_TYPES} AND season_id IN (SELECT season_id FROM g)
        ORDER BY season_id
    """).df()
    players = con.sql(f"""
        SELECT player_id, trim(first_name) || ' ' || trim(last_name) AS name, shoots, catches, birth_date
        FROM {F._src('players')}
        WHERE player_id IN (SELECT player_id FROM ros)
    """).df()
    team_info = con.sql(f"SELECT team_id, abbreviation AS abbr, name FROM {F._src('teams')}").df()
    last = con.sql("SELECT max(date_played) FROM g").fetchall()[0][0]
    raw = (ROOT / "data" / "raw" / "payloads").as_posix()
    updated = con.sql(f"SELECT max(fetched_at) FROM read_parquet('{raw}/*.parquet')").fetchall()[0][0]
    meta = {"built": datetime.now(timezone.utc).isoformat(timespec="seconds"), "updated": updated,
            "last_game": last,
            "games": int(con.sql("SELECT count(*) FROM g").fetchall()[0][0])}
    return {"seasons": seasons, "games": games, "teams": team_info, "players": players,
            "skater_games": sk_games, "skater_stats": sk,
            "goalie_games": gg, "goalie_stats": gstat,
            "team_games": tgames, "team_stats": tstat, "team_gold": tgold,
            "rookies": rookie_table(con),
            "leaders": leaders(games, seasons, sk_games, sk, gg, gstat, current_regular_season(con)).merge(
                con.sql(f"SELECT player_id, trim(first_name) || ' ' || trim(last_name) AS name, image_url "
                        f"FROM {F._src('players')}").df(), on="player_id", how="left")}, meta


LEADER_N = 10  # rows kept per stat (the homepage shows the top 5)


def _leaders_before_games(sid):
    """Leader rows for a regular season with no games yet: every stat at 0, so every
    player ties for first (rank 1), listed alphabetically by name. Players and teams
    from stats/rosters.py current_teams (the coming season's rosters, preseason games,
    preseason rosters); goalies (listed as G in any game, or with a catches hand) for
    GSAx, skaters for the rest, the league's rookies (league_rookies) for rookie points."""
    from stats.rosters import current_teams
    cur = current_teams()[["player_id", "team_id"]]
    pl = pd.read_parquet(ROOT / "data" / "clean" / "players.parquet")
    pl["name"] = pl["first_name"].str.strip() + " " + pl["last_name"].str.strip()
    goalie_ids = set(duckdb.sql(f"SELECT DISTINCT player_id FROM {F._src('game_rosters')} WHERE position = 'G'")
                     .df()["player_id"]) | set(pl.loc[pl["catches"].fillna("").str.strip() != "", "player_id"])
    cur = cur.merge(pl[["player_id", "name"]], on="player_id").sort_values(["name", "player_id"])
    is_g = cur["player_id"].isin(goalie_ids)
    rookies = league_rookies(sid)

    def zeros(stat, d):
        return d.head(LEADER_N).assign(stat=stat, rank=1, value=0, gp=0, season_id=sid)

    return pd.concat([zeros("points", cur[~is_g]), zeros("goals", cur[~is_g]),
                      zeros("rookie_points", cur[~is_g & cur["player_id"].isin(rookies)]),
                      zeros("gsax", cur[is_g])], ignore_index=True)


def rookie_table(con):
    """season_year, player_id: the league's rookies (league_rookies) of every regular
    season on the schedule, for the stat pages' Rookies filter (a player's games in that
    year's regular season and playoffs count as rookie games)."""
    years = F.season_years()
    ids = con.sql(f"""
        SELECT DISTINCT g.season_id FROM {F._src('games')} g JOIN {F._src('seasons')} s USING (season_id)
        WHERE s.season_type = 'regular' ORDER BY 1
    """).df()["season_id"]
    rows = [(int(years[i]), p) for i in ids for p in sorted(league_rookies(i))]
    return pd.DataFrame(rows, columns=["season_year", "player_id"])


def current_regular_season(con):
    """The latest regular season on the schedule (data/clean/games, unplayed games
    included), as the homepage standings (src/components/standings.js)."""
    return con.sql(f"""
        SELECT max(g.season_id) FROM {F._src('games')} g JOIN {F._src('seasons')} s USING (season_id)
        WHERE s.season_type = 'regular'
    """).fetchall()[0][0]
RAW_ROSTERS = ROOT / "data" / "raw" / "rosters"


def _roster_rookies(season_id):
    """player_ids flagged rookie ("rookie": "1") in a season's stored team rosters (the
    league's own flag, as on its rookie stat pages)."""
    p = RAW_ROSTERS / f"season={season_id}.parquet"
    if not p.exists():
        return set()
    return {int(r["player_id"]) for text in pd.read_parquet(p)["payload"]
            for r in roster_players(json.loads(text)) if str(r.get("rookie")) == "1"}


def league_rookies(season_id):
    """The league's rookies for a regular season: the rookie flag on that season's
    rosters. The league sets it some time after the season starts (2026-27: no player
    flagged on Dec 4, the day before opening night, though the preseason rosters had
    them), so while no player is flagged, the same year's preseason rosters are used."""
    found = _roster_rookies(season_id)
    if found:
        return found
    s = pd.read_parquet(ROOT / "data" / "clean" / "seasons.parquet")
    year = F.season_years()
    pre = [i for i in s.loc[s["season_type"] == "preseason", "season_id"] if year.get(i) == year.get(season_id)]
    return set().union(*(_roster_rookies(i) for i in pre))


def leaders(games, seasons, sk_games, sk, gg, gstat, season_id):
    """Homepage stat leaders for a regular season (build: the current one, the latest
    regular season on the schedule, even before its first game: then placeholders at 0,
    _leaders_before_games): points,
    goals, rookie points (the league's rookies, league_rookies), and GSAx (xGA - GA),
    all situations. One row per stat and player:
    stat, rank (ties share the higher rank), player_id, team_id (team of the player's
    latest game that season), value, gp, season_id (build adds name and image_url, the league
    portrait, for the homepage). Ties on value are ordered by fewer games played, then
    player_id."""
    cols = ["stat", "rank", "player_id", "team_id", "value", "gp", "season_id"]
    sid = season_id
    season_games = set(games.loc[games["season_id"] == sid, "game_id"])
    if not season_games:  # before the first game: placeholders, so the boxes aren't empty
        return _leaders_before_games(sid)[cols]
    order = games.set_index("game_id")["date"]

    def team_and_gp(pg):
        pg = pg[pg["game_id"].isin(season_games)].assign(date=lambda d: d["game_id"].map(order))
        last = pg.sort_values(["date", "game_id"]).groupby("player_id").tail(1).set_index("player_id")["team_id"]
        return pd.DataFrame({"team_id": last, "gp": pg.groupby("player_id")["game_id"].nunique()})

    def top(stat, values, info):
        d = info.join(values.rename("value"), how="inner").reset_index()
        d = d.sort_values(["value", "gp", "player_id"], ascending=[False, True, True]).head(LEADER_N)
        d["rank"] = d["value"].rank(method="min", ascending=False).astype(int)
        return d.assign(stat=stat, season_id=sid)

    s = sk[sk["game_id"].isin(season_games)]
    pts = s.assign(p=s["g"] + s["a1"] + s["a2"]).groupby("player_id")["p"].sum()
    goals = s.groupby("player_id")["g"].sum()
    sinfo = team_and_gp(sk_games)
    rookies = pts[pts.index.isin(league_rookies(sid))]
    gst = gstat[gstat["game_id"].isin(season_games)].groupby("player_id")[["xga", "ga"]].sum()
    gsax = (gst["xga"] - gst["ga"]).round(2)
    out = pd.concat([top("points", pts, sinfo), top("goals", goals, sinfo),
                     top("rookie_points", rookies, sinfo), top("gsax", gsax, team_and_gp(gg))])
    return out[cols].reset_index(drop=True)


def _csv(df):
    df = df.copy()
    for c in df.columns:
        if c in ("ixg", "xgf", "xga"):
            df[c] = df[c].round(4)
        elif pd.api.types.is_float_dtype(df[c]) and (df[c].dropna() % 1 == 0).all():
            df[c] = df[c].astype("Int64")
    return df.to_csv(index=False, lineterminator="\n").encode("utf-8")


def write_zip(out, tables, meta):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, df in tables.items():
            z.writestr(f"{name}.csv", _csv(df))
        z.writestr("meta.json", json.dumps(meta, indent=1))


if __name__ == "__main__":
    tables, meta = build()
    for k, v in tables.items():
        print(k, v.shape)
    print(meta)
