#!/usr/bin/env python3
"""
Build the clean NCAA tables from the local raw USCHO/Genius game files
(data/ncaa/raw/<season>/<gameid>.json.gz, from ingest/ncaa_crawl.py). No network.

Tables (data/ncaa/clean/<table>/season=YYYY-YY.parquet, committed; one file per season so a
weekly update only rewrites the current season, see ingest/ncaa_io.py):
  games                 one row per game: key, season, date, teams, score, game type, venue,
                        the box score's team totals (shots, goals, blocks, faceoffs won, PIM)
  rosters               game_key, side, team, person_id, name, position, number, class_year
                        (the game roster: includes scratches; class_year Fr / So / Jr / Sr,
                        on one team's roster per game, so a player's season has it from
                        some games, None in the rest)
  dressed               game_key, side, person_id, position: the box score's player list
                        (18 skaters + goalies), used for games played
  goalie_box            game_key, side, person_id, name, minutes, saves, goals_against, decision
  events                every play in clock order (period, elapsed s, action, side, person,
                        raw x/y, text, power-play state, on-ice ids)
  shots                 every shot attempt and goal with model features (see build_shots)
  goals                 scorer, assists, strength / empty-net flags, players on ice both sides
  faceoffs              winner / loser person ids
  blocks                blocker person id
  penalties             person id, infraction, minutes

game_key = season start year * 10000 + USCHO game id (ids restart each season).
Sides are H (home) / V (visitor) as USCHO lists them; neutral-site games keep that order.

What the feed needs fixed (found 2026-12-03, see the NCAA notes in README):
  - each goal is logged twice: a goal row and an 'ontarget' shot row by the same shooter
    within a second; the shot row is dropped (drop_goal_duplicates)
  - the 'powerplay' / 'shorthanded' qualifiers exist only on shots that reach the net, so
    strength comes from START / END of POWER PLAY events instead
  - goalie pulls are not logged; the net is empty when the defending goalie is not in the
    shot's on-ice list and made no save in the same faceoff-to-faceoff sequence (on-ice
    lists can go stale); goals use the feed's own empty-net flag
  - saves can sort before the shot they answer, so saves and blocks are kept out of the
    previous-event sequence features
  - goals overturned on review stay in the play-by-play as goal rows; they are dropped
  - penalty shots: a 'penaltyshot' marker row precedes the attempt (goals flagged PSG)

Only seasons with raw files on this machine are rebuilt; other seasons' clean files are left
as they are (the cloud job keeps only the current season's raw files).

Usage: python ingest/ncaa_normalize.py
"""
import glob
import gzip
import json
import re
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ncaa_io import write_by_season  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "ncaa" / "raw"
CLEAN = ROOT / "data" / "ncaa" / "clean"

NET_X_RAW, FT_PER_X, FT_PER_Y = 91.0, 2.0, 0.85   # see xg/ncaa_venue.py for how these were set
FACEOFF_SPOTS = {  # faceoff dots in feed units (USCHO's shot-chart positions)
    "spot0": (50, 50), "spot1": (11.6, 75.75), "spot2": (38.9, 75.75), "spot3": (61.1, 75.75),
    "spot4": (88.4, 75.75), "spot5": (11.6, 24.25), "spot6": (38.9, 24.25), "spot7": (61.1, 24.25),
    "spot8": (88.4, 24.25)}
REBOUND_S = 3


def season_label(season):
    return f"{season[:4]}-{season[6:]}"


def fold(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", s)).strip()


def clock_s(c):
    if isinstance(c, (int, float)):
        return None   # a few placeholder rows carry an integer, not a clock
    m = re.match(r"(\d+):(\d+)", str(c))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


CONFERENCES = {"ECAC", "Hockey East", "WCHA", "NEWHA", "Atlantic Hockey"}
# the roster's class ("yr"), as the site shows it
CLASS_YEARS = {"FRESHMAN": "Fr", "SOPHOMORE": "So", "JUNIOR": "Jr", "SENIOR": "Sr"}
# conference names shown on the site, where they differ from USCHO's
CONF_NAMES = {"Hockey East": "WHEA", "Atlantic Hockey": "AHA"}


def conf_name(name):
    """A team's conference as the site shows it (CONF_NAMES), "" for none."""
    return CONF_NAMES.get(name or "", name or "")


def game_category(game_type):
    """USCHO's game type -> Conference / Postseason / Non-conference / Exhibition."""
    t = (game_type or "").strip()
    if t == "Exhibition":
        return "Exhibition"
    if "Tournament" in t:
        return "Postseason"
    return "Conference" if t in CONFERENCES else "Non-conference"


# ------------------------------------------------------------------ one game
def parse_game(path, season):
    d = json.load(gzip.open(path, "rt", encoding="utf-8"))
    meta, g = d["meta"], d["game"]
    if not isinstance(g, dict) or not g.get("plays"):
        return None
    key = int(season[:4]) * 10000 + int(meta["gameid"])
    ti = g["teams"]["teamInfo"]
    side_of_team = {str(ti.get("H")): "H", str(ti.get("V")): "V"}
    code_side = {}
    for s in "HV":
        try:
            code_side[ti[str(ti[s])]["code"].strip().upper()] = s
        except (KeyError, TypeError):
            pass
    name = {"H": meta.get("home_name"), "V": meta.get("vis_name")}
    nice = {"H": meta.get("home_nice"), "V": meta.get("vis_nice")}
    neutral = bool(meta.get("neutral"))
    venue = nice["H"] if not neutral else f"neutral:{meta.get('arena_name')}"
    game = dict(game_key=key, season=season_label(season), usc_game_id=meta["gameid"],
                date=pd.Timestamp(str(meta["gdate"])), home=nice["H"], away=nice["V"],
                home_name=name["H"], away_name=name["V"], home_score=meta.get("hscore"),
                away_score=meta.get("vscore"), ots=meta.get("ots") or "", shootout=meta.get("sho_notes") or "",
                game_type=meta.get("game_type") or "", game_cat=game_category(meta.get("game_type")),
                home_conf=conf_name(meta.get("hconf_name")), away_conf=conf_name(meta.get("vconf_name")),
                neutral=neutral, venue=venue,
                arena=meta.get("arena_name"), genius_id=(g.get("header") or {}).get("gen_game_id"))
    summ = g.get("summary") or []
    for row in (summ.values() if isinstance(summ, dict) else summ):
        if isinstance(row, dict):
            s = code_side.get(str(row.get("chs_team_code") or "").strip().upper())
            for k, c in (("tshots", "box_shots"), ("tgoals", "box_goals"), ("tbl", "box_blocks"),
                         ("tfoW", "box_fo_won"), ("tpim", "box_pim")):
                if s:
                    game[f"{s.lower()}_{c}"] = pd.to_numeric(row.get(k), errors="coerce")

    roster = []
    for tid, ro in (g.get("roster") or {}).items():
        s = side_of_team.get(str(tid))
        if not s or not isinstance(ro, dict):
            continue
        for pid, r in ro.items():
            if str(pid).isdigit() and isinstance(r, dict):
                nm = r.get("name") or " ".join(filter(None, (r.get("firstName"), r.get("familyName"))))
                roster.append(dict(game_key=key, side=s, team=nice[s], person_id=int(pid), name=nm,
                                   position=r.get("defaultPlayingPosition"), number=r.get("defaultShirtNumber"),
                                   class_year=CLASS_YEARS.get(str(r.get("yr") or "").upper())))

    # dressed players: the box score's player list (the game roster also lists scratches)
    dressed = []
    bs = g.get("boxstats") or {}
    for tid, pl in (bs.items() if isinstance(bs, dict) else []):
        s = side_of_team.get(str(tid))
        for p in (pl if isinstance(pl, list) else []):
            if s and isinstance(p, dict) and p.get("gen_player_id"):
                dressed.append(dict(game_key=key, side=s, person_id=int(p["gen_player_id"]),
                                    position=p.get("playingPosition")))
    gbox = []
    gl = g.get("goalies") or []
    for r in (gl if isinstance(gl, list) else []):
        if isinstance(r, dict) and r.get("gen_player_id"):
            s = side_of_team.get(str(r.get("teamId")))
            gbox.append(dict(game_key=key, side=s, person_id=int(r["gen_player_id"]), name=r.get("name"),
                             minutes=pd.to_numeric(r.get("sMinutes"), errors="coerce"),
                             saves=pd.to_numeric(r.get("tsaves"), errors="coerce"),
                             goals_against=pd.to_numeric(r.get("tga"), errors="coerce"),
                             decision=r.get("decision") or ""))

    goalies = {"H": set(), "V": set()}
    for r in roster:
        if r["position"] == "G":
            goalies[r["side"]].add(str(r["person_id"]))
    events = []
    for k in sorted((k for k in g["plays"] if str(k).isdigit()), key=int):
        for p in g["plays"][k]:
            if not isinstance(p, dict):
                continue
            gp = p.get("geniusplay") or {}
            q = gp.get("qualifiers")
            q = [q] if isinstance(q, str) else (q or [])
            txt = re.sub(r"^\[[^\]]*\]\s*", "", p.get("text") or "")
            side = p.get("team_loc_code")
            if not side:   # text-only plays: find the team code in the text
                m = re.search(r"\b(WON|LOST|SAVE|SHOT|PLAY|PENALTY)\s+(\S+?)(?:-\d+)?\s", txt + " ")
                side = code_side.get(m.group(2).upper()) if m else None
            left = clock_s(p.get("clock"))
            events.append(dict(
                game_key=key, seq=len(events), period=int(k), clock_left=left,
                el=None if left is None else 1200 - left, action=p.get("actionType"), sub=gp.get("subType"),
                side=side, person_id=gp.get("personId"),
                x_raw=p.get("x") if gp else None, y_raw=p.get("y") if gp else None, area=p.get("area"),
                score1=gp.get("score1"), score2=gp.get("score2"),
                q_pp="powerplay" in q, q_sh="shorthanded" in q, q_en="emptynet" in q, q_pen="penalty" in q,
                text=txt,
                on_ice=";".join(x for x in (str(gp.get("playersTeam1") or ""), str(gp.get("playersTeam2") or "")) if x),
                h_goalies=";".join(sorted(goalies["H"])), v_goalies=";".join(sorted(goalies["V"]))))

    goals = []
    for gl in g.get("goals") or []:
        gp = gl.get("geniusplay") or {}
        q = gp.get("qualifiers") or []
        on = {k: [int(v) for v in vals.split(",") if v.strip().isdigit()]
              for k, vals in (x.split(":", 1) for x in q if isinstance(x, str) and ":" in x)
              if k in ("team1Players", "team2Players")}
        t1, t2 = on.get("team1Players", []), on.get("team2Players", [])
        for_, against = (t1, t2) if gl.get("gen_player_id") in t1 or not t2 else (t2, t1)
        goals.append(dict(game_key=key, period=gp.get("period"), time=gl.get("time"),
                          side=side_of_team.get(str(gl.get("teamId"))),
                          scorer_id=gl.get("gen_player_id"), assist1_id=gl.get("gen_assist1_id"),
                          assist2_id=gl.get("gen_assist2_id"), goal_type=gl.get("goal_type"),
                          ppg=bool(gl.get("isppg")), shg=bool(gl.get("isshg")), eng=bool(gl.get("iseng")),
                          eag=bool(gl.get("iseag")), penalty_shot=bool(gl.get("ispen")),
                          on_ice_for=";".join(map(str, for_)), on_ice_against=";".join(map(str, against)),
                          action_number=gl.get("actionNumber")))
    pens = []
    for pn in g.get("penalties") or []:
        pens.append(dict(game_key=key, period=pn.get("period"), time=pn.get("time"),
                         side=side_of_team.get(str(pn.get("teamId"))), person_id=pn.get("gen_player_id"),
                         infraction=pn.get("infraction"), minutes=pd.to_numeric(pn.get("pims"), errors="coerce")))
    return game, roster, dressed, gbox, events, goals, pens


# ------------------------------------------------------------------ derived
def drop_goal_duplicates(e):
    """Each goal is also logged as an 'ontarget' shot by the same shooter within a second:
    drop the shot row nearest each goal (same game, period, side, person, |dt| <= 2 s)."""
    g = e[e.action.eq("goal")][["game_key", "period", "side", "person_id", "el"]].reset_index()
    c = e[e.action.eq("shot") & e["sub"].eq("ontarget")][["game_key", "period", "side", "person_id", "el"]].reset_index()
    m = g.merge(c, on=["game_key", "period", "side", "person_id"], suffixes=("_g", "_s"))
    m["dt"] = (m.el_s - m.el_g).abs()
    m = m[m.dt <= 2].sort_values("dt").drop_duplicates("index_g").drop_duplicates("index_s")
    return e.drop(index=m.index_s.values).reset_index(drop=True), len(m), len(g)


def add_state(e, rosters):
    """Power-play state, play sequences, saves per sequence, and the goalie in each net,
    on the clock-ordered event table."""
    pp = np.zeros((len(e), 2), dtype=np.int8)
    cnt, last = {"H": 0, "V": 0}, None
    for i, (g, a, side, txt) in enumerate(zip(e.game_key.values, e.action.values, e.side.values, e.text.values)):
        if g != last:
            cnt, last = {"H": 0, "V": 0}, g
        pp[i] = (cnt["H"], cnt["V"])
        if a == "powerplay" and side in cnt:
            if str(txt).startswith("START"):
                cnt[side] = min(cnt[side] + 1, 2)
            elif str(txt).startswith("END"):
                cnt[side] = max(cnt[side] - 1, 0)
    e["h_pp"], e["v_pp"] = pp[:, 0], pp[:, 1]
    e["play_seq"] = e.groupby("game_key").action.transform(lambda a: a.eq("faceoff").cumsum())
    sv = e[e.action.eq("save")].groupby(["game_key", "play_seq", "side"]).size()
    keys = set(sv.index)
    e["h_saved_in_seq"] = [(g, q, "H") in keys for g, q in zip(e.game_key, e.play_seq)]
    e["v_saved_in_seq"] = [(g, q, "V") in keys for g, q in zip(e.game_key, e.play_seq)]

    # goalie in each net: from on-ice lists (goalie ids), save names and goalie changes;
    # the last one seen stays in until another is seen
    gid_by_name = {(r.game_key, r.side, fold(r.name)): r.person_id
                   for r in rosters[rosters.position.eq("G")].itertuples()}
    cur, last = {"H": None, "V": None}, None
    hg, vg = np.full(len(e), np.nan), np.full(len(e), np.nan)
    for i, r in enumerate(e[["game_key", "action", "side", "text", "on_ice", "h_goalies", "v_goalies"]].itertuples(index=False)):
        if r.game_key != last:
            cur, last = {"H": None, "V": None}, r.game_key
        if r.action in ("shot", "goal") and r.on_ice:
            ids = set(r.on_ice.split(";"))
            for s, gs in (("H", r.h_goalies), ("V", r.v_goalies)):
                hit = ids & (set(gs.split(";")) - {""})
                if len(hit) == 1:
                    cur[s] = int(next(iter(hit)))
        elif r.action == "save" and r.side in cur:
            m = re.match(r"SAVE \S+ by (.+)$", r.text or "")
            pid = gid_by_name.get((r.game_key, r.side, fold(m.group(1)))) if m else None
            if pid:
                cur[r.side] = pid
        elif r.action == "keeperchange":
            m = re.match(r"GOALTENDER CHANGE\s+(.+)$", r.text or "")
            for s in "HV":
                pid = gid_by_name.get((r.game_key, s, fold(m.group(1)))) if m else None
                if pid and pid != cur[s]:
                    cur[s] = pid
        hg[i], vg[i] = cur["H"] or np.nan, cur["V"] or np.nan
    e["h_goalie"], e["v_goalie"] = hg, vg
    return e


def build_shots(e, games):
    """Every shot attempt and goal with model features (raw coordinates and feet;
    venue adjustment is xg/ncaa_venue.py)."""
    e = e.copy()
    e["after_ps_marker"] = e.groupby("game_key").action.shift(1).eq("penaltyshot")
    seq = e[e.action.isin(["shot", "goal", "faceoff", "penalty", "keeperchange"])].copy()
    grp = seq.groupby(["game_key", "period"])
    for c in ("action", "side", "el", "x_raw", "y_raw", "area", "sub"):
        seq["prev_" + c] = grp[c].shift(1)
    att = seq[seq.action.isin(["shot", "goal"]) & seq.x_raw.notna()]
    flip = att.groupby(["game_key", "side", "period"]).x_raw.mean() < 50
    seq["flip"] = [flip.get(k, np.nan) for k in zip(seq.game_key, seq.side, seq.period)]
    other = {"H": "V", "V": "H"}
    miss = seq.flip.isna() & seq.action.isin(["shot", "goal"])
    seq.loc[miss, "flip"] = [(not flip[(g, other[s], p)]) if (g, other.get(s), p) in flip else np.nan
                             for g, s, p in zip(seq.game_key[miss], seq.side[miss], seq.period[miss])]

    r = seq[seq.action.isin(["shot", "goal"]) & seq.side.isin(["H", "V"]) & seq.x_raw.notna()].copy()
    r["penalty_shot"] = r.q_pen | r.after_ps_marker
    f = r.flip.astype(float).eq(1)
    r["x"] = np.where(f, 100 - r.x_raw, r.x_raw)
    r["y"] = np.where(f, 100 - r.y_raw, r.y_raw)
    r["x_from_goal_ft"] = (NET_X_RAW - r.x) * FT_PER_X
    r["y_ft"] = (r.y - 50) * FT_PER_Y
    r["y_abs_ft"] = r.y_ft.abs()
    r["distance_ft"] = np.hypot(r.x_from_goal_ft, r.y_ft)
    r["angle_deg"] = np.degrees(np.arctan2(r.y_abs_ft, r.x_from_goal_ft))
    r["behind_net"] = (r.x_from_goal_ft < 0).astype(int)
    r["is_goal"] = r.action.eq("goal").astype(int)
    r["result"] = np.where(r.is_goal == 1, "goal", r["sub"])
    r["unblocked"] = r.result.ne("blocked").astype(int)
    r["on_goal"] = r.result.isin(["goal", "ontarget"]).astype(int)

    def listed(on_ice, gs):
        ids, g = set(on_ice.split(";")) - {""}, set(gs.split(";")) - {""}
        return np.nan if not ids or not g else float(bool(ids & g))
    h = r.side.eq("H")
    dl = np.array([listed(a, b) for a, b in zip(r.on_ice.fillna(""), np.where(h, r.v_goalies, r.h_goalies))])
    ol = np.array([listed(a, b) for a, b in zip(r.on_ice.fillna(""), np.where(h, r.h_goalies, r.v_goalies))])
    def_saved = np.where(h, r.v_saved_in_seq, r.h_saved_in_seq)
    own_saved = np.where(h, r.h_saved_in_seq, r.v_saved_in_seq)
    r["empty_net"] = np.where(r.is_goal == 1, r.q_en, (dl == 0) & ~def_saved).astype(int)
    r["own_goalie_pulled"] = ((ol == 0) & ~own_saved).astype(int)
    r["goalie_id"] = np.where(r.empty_net.eq(1), np.nan, np.where(h, r.v_goalie, r.h_goalie))
    own_pp, opp_pp = np.where(h, r.h_pp, r.v_pp), np.where(h, r.v_pp, r.h_pp)
    r["strength"] = np.where(own_pp > opp_pp, "PP", np.where(opp_pp > own_pp, "SH", "EV"))
    sc1, sc2 = pd.to_numeric(r.score1, errors="coerce"), pd.to_numeric(r.score2, errors="coerce")
    diff = (sc2 - sc1) * np.where(h, 1, -1) - r.is_goal          # score1 visitor, score2 home, incl. the goal
    r["score_diff"] = diff.clip(-3, 3)
    r["time_remaining_s"] = np.where(r.period <= 3, (3 - r.period) * 1200 + r.clock_left, r.clock_left)
    r["secs_since_prev"] = r.el - r.prev_el
    r["prev_same_team"] = (r.prev_side == r.side).astype(float).where(r.prev_side.notna())
    pe = r.prev_action.fillna("none")
    pe = np.where(pe.eq("shot"), "shot_" + r.prev_sub.fillna("x").astype(str), pe)
    r["prev_event"] = pd.Series(pe, index=r.index).replace({"shot_ontarget": "shot_on_goal"})
    spot = r.prev_area.map(FACEOFF_SPOTS)
    fx = spot.map(lambda v: v[0] if isinstance(v, tuple) else np.nan)
    fy = spot.map(lambda v: v[1] if isinstance(v, tuple) else np.nan)
    px = np.where(r.prev_action.eq("faceoff"), fx, r.prev_x_raw.astype(float))
    py = np.where(r.prev_action.eq("faceoff"), fy, r.prev_y_raw.astype(float))
    px, py = np.where(f, 100 - px, px), np.where(f, 100 - py, py)
    pxf, pyf = (NET_X_RAW - px) * FT_PER_X, (py - 50) * FT_PER_Y
    r["prev_dist_ft"] = np.hypot(r.x_from_goal_ft - pxf, r.y_ft - pyf)
    r["prev_to_shot_speed_ft_s"] = r.prev_dist_ft / r.secs_since_prev.where(r.secs_since_prev > 0, 0.5)
    # angular speed: change in the (signed) angle to the net from the previous event to the
    # shot, per second, on recorded locations (behind the net, the shorter way round)
    turn = np.abs(np.degrees(np.arctan2(r.y_ft, r.x_from_goal_ft)) - np.degrees(np.arctan2(pyf, pxf)))
    turn = np.where(turn > 180, 360 - turn, turn)
    r["prev_to_shot_angle_speed_deg_s"] = turn / r.secs_since_prev.where(r.secs_since_prev > 0, 0.5)
    r["is_rebound_3s"] = (r.prev_action.eq("shot") & r.prev_sub.eq("ontarget") & r.prev_side.eq(r.side)
                          & (r.secs_since_prev <= REBOUND_S)).astype(int)
    prev_ang = np.degrees(np.arctan2(np.abs(pyf), pxf))
    r["royal_road"] = ((np.sign(r.y_ft) * np.sign(pyf) < 0) & (np.abs(r.angle_deg - prev_ang) >= 20)
                       & r.prev_action.eq("shot") & (r.secs_since_prev <= 3)).astype(int)
    r = r.merge(games[["game_key", "season", "date", "game_type", "home", "away", "venue", "neutral"]], on="game_key")
    r["team"] = np.where(h.values, r.home, r.away)
    r["opponent"] = np.where(h.values, r.away, r.home)
    keep = ["game_key", "season", "date", "game_type", "home", "away", "venue", "neutral", "seq", "period", "el",
            "side", "team", "opponent", "person_id", "goalie_id", "x_raw", "y_raw", "x", "y", "area", "result",
            "is_goal", "unblocked", "on_goal", "penalty_shot", "distance_ft", "angle_deg", "x_from_goal_ft", "y_ft",
            "y_abs_ft", "behind_net", "strength", "empty_net", "own_goalie_pulled", "score_diff", "time_remaining_s",
            "prev_event", "prev_same_team", "secs_since_prev", "prev_dist_ft", "prev_to_shot_speed_ft_s",
            "prev_to_shot_angle_speed_deg_s", "is_rebound_3s", "royal_road"]
    return r[keep].reset_index(drop=True)


def name_ids(df, rosters, side_col, name_col):
    """Person id for a name on a given side of a game (accent / case / spacing folded)."""
    look = {(r.game_key, r.side, fold(r.name)): r.person_id for r in rosters.itertuples()}
    return [look.get((g, s, fold(n))) for g, s, n in zip(df.game_key, df[side_col], df[name_col])]


def main():
    G, R, D, B, E, GL, PN = [], [], [], [], [], [], []
    for sdir in sorted(RAW.glob("2*")):
        season = sdir.name
        n = 0
        for f in sorted(sdir.glob("*.json.gz")):
            out = parse_game(f, season)
            if out is None:
                continue
            for acc, part in zip((G, R, D, B, E, GL, PN), out):
                acc.extend([part] if isinstance(part, dict) else part)
            n += 1
        print(f"{season}: {n} games with play-by-play")
    games = pd.DataFrame(G).sort_values("game_key").reset_index(drop=True)
    rosters = pd.DataFrame(R)
    e = pd.DataFrame(E)
    e = e[e.el.notna()].sort_values(["game_key", "period", "el", "seq"]).reset_index(drop=True)
    e, ndup, ngoals = drop_goal_duplicates(e)
    print(f"goal duplicate shot rows dropped: {ndup} of {ngoals} goals")
    # goals overturned on review stay in the play-by-play as goal rows (subType 'varoverturned',
    # text 'GOAL OVERTURNED ...'); like official stats, they are not goals or shots
    over = e.action.eq("goal") & (e["sub"].eq("varoverturned") | e.text.str.startswith("GOAL OVERTURNED"))
    e = e[~over].reset_index(drop=True)
    print(f"overturned goals dropped: {int(over.sum())}")
    e = add_state(e, rosters)
    shots = build_shots(e, games)

    fo = e[e.action.eq("faceoff")].text.str.extract(r"^FACEOFF (WON|LOST) (\S+) by (.+)$")
    fo = e[e.action.eq("faceoff")][["game_key", "period", "el", "side", "h_pp", "v_pp"]].join(fo.rename(columns={0: "res", 1: "code", 2: "name"})).dropna(subset=["res"])
    fo["person_id"] = name_ids(fo, rosters, "side", "name")
    fo["won"] = fo.res.eq("WON")
    bl = e[e.action.eq("block")]
    bl = bl[["game_key", "period", "el", "side", "h_pp", "v_pp"]].join(bl.text.str.extract(r"^BLOCKED SHOT \S+ by (.+)$").rename(columns={0: "name"}))
    bl["person_id"] = name_ids(bl, rosters, "side", "name")

    CLEAN.mkdir(parents=True, exist_ok=True)
    out = {"games": games, "rosters": rosters, "dressed": pd.DataFrame(D).drop_duplicates(["game_key", "person_id"]),
           "goalie_box": pd.DataFrame(B),
           "events": e.drop(columns=["h_goalies", "v_goalies"]), "shots": shots, "goals": pd.DataFrame(GL),
           "faceoffs": fo.drop(columns=["res", "code"]), "blocks": bl, "penalties": pd.DataFrame(PN)}
    written = 0
    built = sorted(games.season.unique())
    for k, df in out.items():
        written += write_by_season(df, CLEAN / k, seasons=built)
        (CLEAN / f"{k}.parquet").unlink(missing_ok=True)   # pre-split single file
        print(f"  {k}: {len(df):,} rows")
    print(f"seasons rebuilt: {', '.join(built)}; season files rewritten: {written}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
