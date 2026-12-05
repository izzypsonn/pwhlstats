"""
NCAA Division I women's stat tables for the site's NCAA pages. Built from
data/ncaa/clean (ingest/ncaa_normalize.py) and data/ncaa/xg/shot_xg
(xg/ncaa_score.py); no network. One row per player (or team) x game x situation,
so pages can add up any seasons, dates and situations in the browser, like
stats/tables.py.

Team logos: teams.ncaa_seo is NCAA.com's name for the school (data/ncaa/team_logos.csv,
kept by hand: add a line for a new program; tests/test_ncaa.py checks every team has one).

Exhibitions are left out. games.game_cat: Conference / Non-conference / Postseason
(conference tournaments and the NCAA tournament); team_conf: each team's conference
per season.

Situation (`sit`), from the player's / team's own side:
  EV, PP, PK  strength from the feed's power-play start / end events
  EA          own net empty (goalie pulled), opponent's goalie in
  EN          opponent's net empty
  Shots: EN / EA from the shot's empty-net detection (defending / own goalie not on the
  ice and no save in the sequence), else strength. Goals: the official flags (empty net,
  extra attacker, power play, shorthanded). Faceoffs / blocks / penalties: strength.
  Time on ice (teams only): game-clock time by strength; empty-net time can't be
  separated, so it is inside EV / PP / PK.
Games played: the box score's dressed list (the game roster includes scratches).
No shift data: no time on ice or on-ice shots for skaters. On-ice goals (gf, ga) come
from each goal's list of players on the ice (91% of player-games match the official
plus/minus exactly), plus the scorer and assisters when the list leaves them out (~3% of
point credits: the lists go stale), so IPP can't pass 100%. Penalty-shot goals count for
no one's gf / ga; psg (penalty-shot goals) lets the page take them out of IPP's points.

Shots (this feed records misses and blocks reliably, so attempts are kept):
  sog   shots on goal (goals + shots tagged on target)
  ff    unblocked attempts (on goal, wide, post)
  cf    all attempts (+ blocked)
  fxg   combined xG on unblocked attempts (stage 1 x stage 2)
  sxg   stage-2 xG on shots on goal (P(goal | on goal); 1 into an empty net)
  Penalty shots: 0.33 for both. Games failing location QC have no xG (games.xg_ok = 0):
  rates using xG should use only xg_ok games.
Goalies use sxg only: shots on goal faced with the goalie in net (empty-net shots out),
by the goalie the shot was attributed to (on-ice list, save names, goalie changes).
"""
import io
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "ncaa" / "clean"
XG = ROOT / "data" / "ncaa" / "xg"
STR_SIT = {"EV": "EV", "PP": "PP", "SH": "PK"}


def load():
    t = {k: pd.read_parquet(CLEAN / k) for k in
         ("games", "rosters", "dressed", "goalie_box", "events", "goals", "faceoffs", "blocks", "penalties")}
    t["shots"] = pd.read_parquet(XG / "shot_xg")
    return t


def strength_sit(side, h_pp, v_pp):
    own, opp = np.where(side == "H", h_pp, v_pp), np.where(side == "H", v_pp, h_pp)
    return np.where(own > opp, "PP", np.where(opp > own, "PK", "EV"))


def shot_sit(s):
    return np.where(s.empty_net.eq(1), "EN", np.where(s.own_goalie_pulled.eq(1), "EA", s.strength.map(STR_SIT)))


def goal_sits(gl):
    """Situation of each goal for the scoring side and the conceding side (official flags)."""
    f = np.where(gl.penalty_shot, "PS", np.where(gl.eng, "EN", np.where(gl.eag, "EA",
                 np.where(gl.ppg, "PP", np.where(gl.shg, "PK", "EV")))))
    flip = {"EN": "EA", "EA": "EN", "PP": "PK", "PK": "PP", "EV": "EV", "PS": "PS"}
    return f, np.array([flip[x] for x in f])


def other(side):
    return np.where(side == "H", "V", "H")


def team_of(games, df, side_col="side"):
    g = games.set_index("game_key")
    return np.where(df[side_col].values == "H", g.home.reindex(df.game_key).values, g.away.reindex(df.game_key).values)


def explode_ids(df, col):
    x = df.assign(person_id=df[col].astype(str).str.split(";")).explode("person_id")
    x = x[x.person_id.str.isdigit()]
    x["person_id"] = x.person_id.astype(int)
    return x


def skaters(t):
    games, ros, s = t["games"], t["rosters"], t["shots"]
    s = s.assign(sit=shot_sit(s))
    parts = []
    own = s.groupby(["person_id", "game_key", "sit"])
    parts.append(pd.DataFrame({
        "cf": own.size(),
        "ff": own.unblocked.sum(),
        "sog": own.on_goal.sum(),
        "fxg": own.fxg.sum(min_count=1),
        "sxg": own.sxg.sum(min_count=1)}))
    gl = t["goals"].copy()
    gl["sit_for"], gl["sit_against"] = goal_sits(gl)
    for c, k in (("scorer_id", "g"), ("assist1_id", "a1"), ("assist2_id", "a2")):
        x = gl.dropna(subset=[c])
        parts.append(x.groupby([x[c].astype(int).rename("person_id"), "game_key", x.sit_for.rename("sit")]).size().rename(k).to_frame())
    real = gl[~gl.penalty_shot].copy()
    # a player credited with the goal or an assist was on the ice: add any the list misses
    credited = real[["scorer_id", "assist1_id", "assist2_id"]].apply(
        lambda r: [str(int(v)) for v in r if pd.notna(v)], axis=1)
    real["on_ice_for"] = [";".join(dict.fromkeys(str(o or "").split(";") + c)) for o, c in zip(real.on_ice_for, credited)]
    for col, sc, k in (("on_ice_for", "sit_for", "gf"), ("on_ice_against", "sit_against", "ga")):
        x = explode_ids(real, col)
        parts.append(x.groupby(["person_id", "game_key", x[sc].rename("sit")]).size().rename(k).to_frame())
    ps = gl[gl.penalty_shot].dropna(subset=["scorer_id"])
    parts.append(ps.groupby([ps.scorer_id.astype(int).rename("person_id"), "game_key", ps.sit_for.rename("sit")])
                 .size().rename("psg").to_frame())
    fo = t["faceoffs"].dropna(subset=["person_id"]).copy()
    fo["sit"] = strength_sit(fo.side.values, fo.h_pp.values, fo.v_pp.values)
    fo["person_id"] = fo.person_id.astype(int)
    parts.append(fo.groupby(["person_id", "game_key", "sit"]).won.agg(fow="sum", fot="size"))
    bl = t["blocks"].dropna(subset=["person_id"]).copy()
    bl["sit"] = strength_sit(bl.side.values, bl.h_pp.values, bl.v_pp.values)
    parts.append(bl.groupby([bl.person_id.astype(int), "game_key", "sit"]).size().rename("blk").to_frame())
    pn = t["penalties"].dropna(subset=["person_id"]).copy()
    pn["person_id"] = pn.person_id.astype(int)
    parts.append(pn.groupby(["person_id", "game_key"]).agg(pen=("minutes", "size"), pim=("minutes", "sum"))
                 .assign(sit="ALL").set_index("sit", append=True))
    st = pd.concat(parts, axis=1).reset_index()
    cnt = [c for c in st.columns if c not in ("person_id", "game_key", "sit", "fxg", "sxg")]
    st[cnt] = st[cnt].fillna(0)
    st["fol"] = st.fot - st.fow
    st = st.drop(columns="fot")
    # games played: the box score's dressed list (the game roster also lists scratches);
    # position from the roster (the box gives LW / C / RW / LD / RD)
    pos = ros.groupby("person_id").position.agg(lambda v: v.mode().iat[0] if v.notna().any() else None)
    sk = t["dressed"][["person_id", "game_key", "side"]].copy()
    sk["position"] = sk.person_id.map(pos)
    sk = sk[sk.position.ne("G")]
    sk["team"] = team_of(games, sk)
    st = st[st.person_id.isin(set(sk.person_id))]
    return sk.drop(columns="side"), st


def goalies(t):
    s = t["shots"]
    f = s[s.on_goal.eq(1) & s.empty_net.eq(0) & s.goalie_id.notna()].copy()
    f["sit"] = np.where(f.own_goalie_pulled.eq(1), "EN",          # shooter's net empty -> goalie's opponent's EN
                        f.strength.map({"EV": "EV", "PP": "PK", "SH": "PP"}))   # goalie's view
    gs = f.groupby([f.goalie_id.astype(int).rename("person_id"), "game_key", "sit"]).agg(
        sa=("on_goal", "size"), ga=("is_goal", "sum"), sxga=("sxg", lambda v: v.sum(min_count=1)))
    gs = gs.reset_index()
    gb = t["goalie_box"].copy()
    gb["team"] = team_of(t["games"], gb)
    gg = gb[["person_id", "game_key", "team", "minutes", "decision"]].copy()
    gg["gs"] = 0  # starter: the team's goalie with a save / goal against earliest in the game
    first = f.sort_values(["game_key", "period", "el"]).groupby(["game_key", "side"]).goalie_id.first()
    starters = set((g, int(p)) for (g, _), p in first.items())
    gg["gs"] = [int((g, p) in starters) for g, p in zip(gg.game_key, gg.person_id)]
    return gg, gs


def team_toi(e):
    """Seconds by strength per game and side: each event's power-play state holds from the
    previous event to this one (state before each row)."""
    e = e.sort_values(["game_key", "period", "el", "seq"])
    dt = e.groupby(["game_key", "period"]).el.diff().fillna(e.el).clip(lower=0)
    rows = []
    for side in ("H", "V"):
        sit = strength_sit(np.full(len(e), side), e.h_pp.values, e.v_pp.values)
        rows.append(pd.DataFrame({"game_key": e.game_key.values, "side": side, "sit": sit, "toi": dt.values}))
    return pd.concat(rows).groupby(["game_key", "side", "sit"]).toi.sum()


def teams(t):
    games, s = t["games"], t["shots"]
    s = s.assign(sit=shot_sit(s))
    opp_sit = {"EV": "EV", "PP": "PK", "PK": "PP", "EN": "EA", "EA": "EN"}
    parts = []
    for own, pre in ((True, "f"), (False, "a")):
        side = s.side if own else pd.Series(other(s.side.values), index=s.index)
        sit = s.sit if own else s.sit.map(opp_sit)
        g = s.groupby([s.game_key, side.rename("side"), sit.rename("sit")])
        parts.append(pd.DataFrame({f"g{pre}": g.is_goal.sum(), f"s{pre}": g.on_goal.sum(), f"f{pre}": g.unblocked.sum(),
                                   f"c{pre}": g.size(), f"fxg{pre}": g.fxg.sum(min_count=1),
                                   f"sxg{pre}": g.sxg.sum(min_count=1)}))
    parts.append(team_toi(t["events"]).to_frame())
    fo = t["faceoffs"].copy()
    fo["sit"] = strength_sit(fo.side.values, fo.h_pp.values, fo.v_pp.values)
    parts.append(fo.groupby(["game_key", "side", "sit"]).won.agg(fow="sum", fot="size"))
    pn = t["penalties"].copy()
    parts.append(pn.groupby(["game_key", "side"]).agg(pen=("minutes", "size"), pim=("minutes", "sum")).assign(sit="ALL").set_index("sit", append=True))
    ppo = t["events"][t["events"].action.eq("powerplay") & t["events"].text.str.startswith("START")]
    parts.append(ppo.groupby(["game_key", "side"]).size().rename("ppo").to_frame().assign(sit="PP").set_index("sit", append=True))
    st = pd.concat(parts, axis=1).reset_index()
    cnt = [c for c in st.columns if c not in ("game_key", "side", "sit", "fxgf", "fxga", "sxgf", "sxga")]
    st[cnt] = st[cnt].fillna(0)
    st["fol"] = st.fot - st.fow
    st = st.drop(columns="fot")
    st["team"] = team_of(games, st)
    # results: NCAA records count a game tied after overtime as a tie (shootouts only rank teams)
    res = []
    for g in games.itertuples():
        hs, vs = pd.to_numeric(g.home_score, errors="coerce"), pd.to_numeric(g.away_score, errors="coerce")
        for side, team, gf, ga, opp in (("H", g.home, hs, vs, g.away), ("V", g.away, vs, hs, g.home)):
            r = "W" if gf > ga else "L" if gf < ga else "T"
            res.append(dict(game_key=g.game_key, team=team, side=side, opponent=opp, gf=gf, ga=ga, result=r,
                            ot=int(bool(g.ots)), shootout=g.shootout))
    return pd.DataFrame(res), st.drop(columns="side")


def build():
    t = load()
    # exhibitions are left out of every table
    keep = set(t["games"].loc[t["games"].game_cat.ne("Exhibition"), "game_key"])
    for k in t:
        if "game_key" in t[k]:
            t[k] = t[k][t[k].game_key.isin(keep)]
    games = t["games"]
    xg_ok = t["shots"].groupby("game_key").xg_ok.all()
    g = games[["game_key", "season", "date", "game_cat", "game_type", "home", "away", "neutral", "venue"]].copy()
    # season_year = the year a season ends (2026 = 2025-26): the pages key seasons on it
    # ("2025-26" would be read as a date by the CSV loader)
    g.insert(1, "season_year", g.season.str[:4].astype(int) + 1)
    g = g.drop(columns="season")
    g["xg_ok"] = g.game_key.map(xg_ok).fillna(False).astype(int)
    sk_games, sk = skaters(t)
    gg, gstat = goalies(t)
    tg, tstat = teams(t)
    ros = t["rosters"]
    players = ros.groupby("person_id").agg(name=("name", lambda v: v.mode().iat[0]),
                                           position=("position", lambda v: v.mode().iat[0] if v.notna().any() else None)).reset_index()
    team_names = pd.concat([games[["home", "home_name"]].set_axis(["team", "name"], axis=1),
                            games[["away", "away_name"]].set_axis(["team", "name"], axis=1)])
    team_info = team_names.groupby("team").name.agg(lambda v: v.mode().iat[0]).reset_index()
    # NCAA.com's name for each school (its logo URL); data/ncaa/team_logos.csv, kept by hand
    logos = pd.read_csv(ROOT / "data" / "ncaa" / "team_logos.csv")
    team_info = team_info.merge(logos, on="team", how="left")
    # conference per team and season (a team's conference can change between seasons)
    conf = pd.concat([games[["season", "home", "home_conf"]].set_axis(["season", "team", "conf"], axis=1),
                      games[["season", "away", "away_conf"]].set_axis(["season", "team", "conf"], axis=1)])
    conf = conf[conf.conf.ne("")].groupby(["team", "season"]).conf.agg(lambda v: v.mode().iat[0]).reset_index()
    conf["season_year"] = conf.season.str[:4].astype(int) + 1
    conf = conf.drop(columns="season")
    # class year per player and season (rosters carry it in some games only: the most common)
    py = ros.dropna(subset=["class_year"]).assign(
        season_year=lambda d: d.game_key.map(games.set_index("game_key").season).str[:4].astype(int) + 1)
    player_years = py.groupby(["person_id", "season_year"]).class_year.agg(lambda v: v.mode().iat[0]).reset_index()
    meta = {"built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "last_game": str(games.date.max().date()), "games": int(len(games)),
            "model": str(t["shots"].model_version.iloc[0]) if len(t["shots"]) else None}
    return {"games": g, "teams": team_info, "team_conf": conf, "players": players, "player_years": player_years,
            "skater_games": sk_games, "skater_stats": sk,
            "goalie_games": gg, "goalie_stats": gstat, "team_games": tg, "team_stats": tstat}, meta


def _csv(df):
    df = df.copy()
    for c in df.columns:
        if c in ("fxg", "sxg", "fxgf", "fxga", "sxgf", "sxga", "sxga"):
            df[c] = df[c].round(4)
        elif pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%d")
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
