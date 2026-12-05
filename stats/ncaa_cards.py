"""
NCAA team and goalie cards: the PWHL cards (stats/cards.py, stats/goalie_cards.py) built
from the NCAA data (ingest/ncaa_normalize.py, xg/ncaa_score.py), for the site's
ncaa-team-cards and ncaa-goalie-cards pages.

Differences from the PWHL cards:
  - Games: every game but exhibitions (conference, non-conference, postseason), and only
    games with usable shot locations (xg_ok, xg/ncaa_venue.py location_qc): a card's
    time, shots and maps all come from those games, so games a stat crew logged without
    locations drop out of both the numerator and the denominator.
  - Situations: even strength (EV), not 5v5. The feed's on-ice lists go stale, so skater
    counts are unknown; strength comes from the power-play events (as the NCAA stat
    tables). Shots into an empty net or with the shooter's own net empty are left out.
  - xG: team rate maps and finishing use FxG on unblocked attempts (the team pages'
    combined model); everything about goaltending (the saving map, dSv, goalie cards)
    uses SxG on shots on goal (stage 2 only).
  - Coordinates: the venue-adjusted depth and |lateral| (x_from_goal_ft_rec,
    y_abs_ft_rec), with the side from y_ft (+ = the shooter's left).
  - Ranks are among the season's teams with a card, overall and within the team's conference
    (that season's; `*_conf_rank`, none for a team without one).
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stats import cards as C  # noqa: E402
from stats import goalie_cards as GC  # noqa: E402
from stats.ncaa_tables import team_toi  # noqa: E402

NCAA = ROOT / "data" / "ncaa"
MIN_GP = 10        # games with usable locations before a team gets a card for a season
MIN_SHOTS = 200    # shots on goal faced (usable-location games) for a goalie card
GOAL_LINE = 89.0   # feet from center ice (200 ft rink, goal line 11 ft from the end boards)
# color-scale limits: the PWHL's (stats/cards.py SCALES) times the ratio of a typical card's
# largest bin (median over cards), NCAA / PWHL, as NCAA teams differ more (2025-26: EV maps
# peak ~2.3x the PWHL's, special teams ~1.5x, finishing about the same)
SCALES = {"ev": 0.0055, "st": 0.025, "fin": 0.06}


def load():
    games = pd.read_parquet(NCAA / "clean" / "games")
    games = games[games.game_cat.ne("Exhibition")].copy()
    games["season_year"] = games.season.str[:4].astype(int) + 1
    shots = pd.read_parquet(NCAA / "xg" / "shot_xg")
    ok = shots.groupby("game_key").xg_ok.all()
    games["xg_ok"] = games.game_key.map(ok).fillna(False).astype(bool)
    games = games[games.xg_ok]
    shots = shots[shots.game_key.isin(games.game_key) & ~shots.penalty_shot
                  & shots.empty_net.eq(0) & shots.own_goalie_pulled.eq(0)].copy()
    shots["season_year"] = shots.game_key.map(games.set_index("game_key").season_year)
    # feet from center ice, attacking +x, +y = the shooter's left (stats/cards.py)
    d = shots.x_from_goal_ft_rec
    lat = np.sign(shots.y_ft) * shots.y_abs_ft_rec
    shots["fx"], shots["fy"], shots["d"], shots["lat"] = GOAL_LINE - d, lat, d, lat
    events = pd.read_parquet(NCAA / "clean" / "events")
    toi = team_toi(events[events.game_key.isin(games.game_key)]).reset_index()
    side_team = pd.concat([games[["game_key", "home"]].assign(side="H").rename(columns={"home": "team"}),
                           games[["game_key", "away"]].assign(side="V").rename(columns={"away": "team"})])
    toi = toi.merge(side_team, on=["game_key", "side"])
    toi["season_year"] = toi.game_key.map(games.set_index("game_key").season_year)
    return games, shots, toi


def team_cards(games, shots, toi, conf):
    gp = pd.concat([games[["season_year", "home"]].rename(columns={"home": "team"}),
                    games[["season_year", "away"]].rename(columns={"away": "team"})]).value_counts()
    toi_ix = toi.groupby(["season_year", "team", "sit"]).toi.sum()
    cards = []
    for yr in sorted(games.season_year.unique()):
        teams = sorted(t for (y, t), n in gp.items() if y == yr and n >= MIN_GP)
        sh = shots[shots.season_year.eq(yr)]
        un = sh[sh.unblocked.eq(1)].assign(xg=lambda d: d.fxg)                  # FxG
        sog = sh[sh.on_goal.eq(1)].assign(xg=lambda d: d.sxg)                   # SxG
        ev, pp = un[un.strength.eq("EV")], un[un.strength.eq("PP")]
        ev_sog = sog[sog.strength.eq("EV")]
        t = toi[toi.season_year.eq(yr)]
        lg = {s: t.loc[t.sit.eq(s), "toi"].sum() for s in ("EV", "PP", "PK")}
        toi_of = lambda tm, s: float(toi_ix.get((yr, tm, s), 0.0))  # noqa: E731

        num = pd.DataFrame({"team": teams})
        num["xgf60"] = [ev.loc[ev.team.eq(i), "xg"].sum() / toi_of(i, "EV") * 3600 for i in teams]
        num["xga60"] = [ev.loc[ev.opponent.eq(i), "xg"].sum() / toi_of(i, "EV") * 3600 for i in teams]
        num["pp_xgf60"] = [pp.loc[pp.team.eq(i), "xg"].sum() / toi_of(i, "PP") * 3600 for i in teams]
        num["pk_xga60"] = [pp.loc[pp.opponent.eq(i), "xg"].sum() / toi_of(i, "PK") * 3600 for i in teams]
        num["dsh"] = [(lambda d: (d.is_goal.sum() - d.xg.sum()) / len(d) * 100)(ev[ev.team.eq(i)]) for i in teams]
        num["dsv"] = [(lambda d: (d.xg.sum() - d.is_goal.sum()) / len(d) * 100)(ev_sog[ev_sog.opponent.eq(i)])
                      for i in teams]
        for c, high in (("xgf60", True), ("xga60", False), ("pp_xgf60", True), ("pk_xga60", False),
                        ("dsh", True), ("dsv", True)):
            num[c + "_rank"] = C.rank(num[c], high)
        num["conf"] = [conf.get((tm, yr)) for tm in teams]
        for c, high in (("xgf60", True), ("xga60", False), ("pp_xgf60", True), ("pk_xga60", False),
                        ("dsh", True), ("dsv", True)):
            num[c + "_conf_rank"] = num.groupby("conf")[c].rank(ascending=not high, method="min")
        num = num.set_index("team")

        for tm in teams:
            n = num.loc[tm]
            maps = {
                "ev_off": C.rate_map(ev[ev.team.eq(tm)], toi_of(tm, "EV"), ev, lg["EV"]),
                "ev_def": C.rate_map(ev[ev.opponent.eq(tm)], toi_of(tm, "EV"), ev, lg["EV"]),
                "pp": C.rate_map(pp[pp.team.eq(tm)], toi_of(tm, "PP"), pp, lg["PP"]),
                "pk": C.rate_map(pp[pp.opponent.eq(tm)], toi_of(tm, "PK"), pp, lg["PK"]),
                "fin": C.finish_map(ev[ev.team.eq(tm)]),
                "sv": C.finish_map(ev_sog[ev_sog.opponent.eq(tm)]),
            }
            keys = ("xgf60", "xga60", "pp_xgf60", "pk_xga60", "dsh", "dsv")
            cards.append({"season_year": int(yr), "team": tm, "gp": int(gp[(yr, tm)]), "conf": n["conf"],
                          **{k: round(float(n[k]), 3) for k in keys},
                          **{k + "_rank": int(n[k + "_rank"]) for k in keys},
                          **{k + "_conf_rank": None if pd.isna(n[k + "_conf_rank"]) else int(n[k + "_conf_rank"])
                             for k in keys},
                          "teams": len(teams), "maps": {k: C.site_grid(v) for k, v in maps.items()}})

    panel = {"ev_off": "ev", "ev_def": "ev", "pp": "st", "pk": "st", "fin": "fin", "sv": "fin"}
    for c in cards:
        for k, v in c["maps"].items():
            c["maps"][k] = [int(round(float(x) * C.STORE[panel[k]])) for x in v.ravel()]
    grid = {"x0": float(C.XB[0]), "y0": float(C.YB[-2]), "dx": float(C.XB[1] - C.XB[0]),
            "dy": float(C.YB[1] - C.YB[0]), "nx": len(C.XB) - 1, "ny": len(C.YB) - 1}
    return {"grid": grid, "scales": SCALES, "store": C.STORE, "min_gp": MIN_GP, "cards": cards}


def goalie_cards(games, shots):
    """As stats/goalie_cards.py, on SxG: shots on goal faced (goalie in net, not penalty shots),
    all situations; time in net from the box score's minutes (usable-location games)."""
    s = shots[shots.on_goal.eq(1) & shots.goalie_id.notna()].assign(xg=lambda d: d.sxg)
    s["player_id"] = s.goalie_id.astype(int)
    s["team_id"] = s.opponent  # the goalie's team
    has = s.d.notna().to_numpy()
    reg = GC.region(np.nan_to_num(s.d.to_numpy()), np.nan_to_num(s.lat.to_numpy()))
    reg[~has] = None
    s["region"] = reg
    box = pd.read_parquet(NCAA / "clean" / "goalie_box")
    box = box[box.game_key.isin(games.game_key)].copy()
    box["season_year"] = box.game_key.map(games.set_index("game_key").season_year)
    box["secs"] = pd.to_numeric(box.minutes, errors="coerce").fillna(0) * 60
    toi = box.groupby(["season_year", "person_id"]).secs.sum()
    ros = pd.read_parquet(NCAA / "clean" / "rosters")
    name = ros.groupby("person_id").name.agg(lambda v: v.mode().iat[0])
    # class year per goalie and season (on some games' rosters only: the most common)
    cy = ros.dropna(subset=["class_year"]).merge(games[["game_key", "season_year"]], on="game_key")
    class_year = cy.groupby(["person_id", "season_year"]).class_year.agg(lambda v: v.mode().iat[0])
    latest = s.sort_values("date").groupby("player_id").team_id.last()

    cards = []
    for yr, sy in s.groupby("season_year"):
        n = sy.groupby("player_id").size()
        pool = sy[sy.player_id.isin(n[n >= MIN_SHOTS].index)]
        rows = []
        for pid, d in pool.groupby("player_id"):
            t = float(toi.get((yr, pid), 0.0))
            if t <= 0:
                continue
            reg = {r: {"n": len(dr), **(GC.values(dr, t) if len(dr) >= GC.MIN_REGION else dict.fromkeys(GC.STATS))}
                   for r, dr in d.groupby("region")}
            rows.append({"season_year": int(yr), "player_id": int(pid), "player": name.get(pid, f"#{pid}"),
                         "team": d.team_id.value_counts().idxmax(), "current_team": latest.get(pid),
                         "class_year": class_year.get((pid, yr)),
                         "toi_s": round(t), "sa": len(d), "ga": int(d.is_goal.sum()),
                         "xga": round(float(d.xg.sum()), 3), **GC.values(d, t), "regions": reg})
        for k in GC.STATS:
            heads = [r[k] for r in rows]
            for r in rows:
                r[k + "_pct"] = GC.percentile(heads, r[k])
            for g in GC.REGIONS:
                vals = [r["regions"][g][k] for r in rows if r["regions"].get(g, {}).get(k) is not None]
                for r in rows:
                    cell = r["regions"].setdefault(g, {"n": 0, **dict.fromkeys(GC.STATS)})
                    cell[k + "_pct"] = GC.percentile(vals, cell[k]) if cell[k] is not None else None
        cards.extend(rows)

    rnd = lambda v, k: None if v is None else round(v, 2 if k.endswith("_pct") else 4)  # noqa: E731
    keys = [*GC.STATS, *(k + "_pct" for k in GC.STATS)]
    for c in cards:
        for k in keys:
            c[k] = rnd(c[k], k)
        c["regions"] = {g: {"n": v["n"], **{k: rnd(v[k], k) for k in keys}} for g, v in c["regions"].items()}
    return {"min_shots": MIN_SHOTS, "min_region": GC.MIN_REGION, "regions": GC.REGIONS, "cards": cards}


def build():
    games, shots, toi = load()
    teams = pd.read_csv(NCAA / "team_logos.csv")
    names = pd.concat([games[["home", "home_name"]].set_axis(["team", "name"], axis=1),
                       games[["away", "away_name"]].set_axis(["team", "name"], axis=1)])
    names = names.groupby("team").name.agg(lambda v: v.mode().iat[0]).reset_index().merge(teams, on="team", how="left")
    conf = pd.concat([games[["season_year", "home", "home_conf"]].set_axis(["season_year", "team", "conf"], axis=1),
                      games[["season_year", "away", "away_conf"]].set_axis(["season_year", "team", "conf"], axis=1)])
    conf = conf[conf.conf.ne("")].groupby(["team", "season_year"]).conf.agg(lambda v: v.mode().iat[0])
    team_list = [{"team": r.team, "name": r.name, "seo": None if pd.isna(r.ncaa_seo) else r.ncaa_seo,
                  "conf": {int(y): c for (t, y), c in conf.items() if t == r.team}} for r in names.itertuples()]
    return {"teams": team_list, "team_cards": team_cards(games, shots, toi, conf.to_dict()),
            "goalie_cards": goalie_cards(games, shots)}


if __name__ == "__main__":
    out = build()
    for c in out["team_cards"]["cards"]:
        print(c["season_year"], c["team"], c["gp"], c["xgf60"], c["xga60"], c["dsh"], c["dsv"],
              {k: max(map(abs, v)) / out["team_cards"]["store"][{"ev_off": "ev", "ev_def": "ev", "pp": "st", "pk": "st"}.get(k, "fin")]
               for k, v in c["maps"].items()})
    for c in out["goalie_cards"]["cards"]:
        print(c["season_year"], c["player"], c["team"], c["sa"], round(c["toi_s"] / 60), c["dsv"], c["gsax60"])
