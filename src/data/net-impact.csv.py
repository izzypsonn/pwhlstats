"""Framework data loader: skater Net Impact per season (data/war/skater_war.parquet, written by
war/war.py) as CSV, for the Net Impact page and the skater cards: FileAttachment("data/net-impact.csv")."""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
COLS = ["season_year", "player_id", "player", "team_id", "team", "pos", "toi_s", "pp_toi_s", "pk_toi_s", "regular",
        "net_impact",
        "ni_off", "ni_def", "ni_pp", "ni_pk", "ni_fin", "ni_pen", "gaa60"]

d = pd.read_parquet(ROOT / "data" / "war" / "skater_war.parquet")[COLS]
# portrait for the skater cards (the league's asset server, as in the feed)
img = pd.read_parquet(ROOT / "data" / "clean" / "players.parquet")[["player_id", "image_url"]]
d = d.merge(img, how="left", on="player_id")
# current team (stats/rosters.py: newest games and rosters, so off-season moves show before a
# player's first game); blank = none known, the page uses the last season's team
sys.path.insert(0, str(ROOT))
from stats.rosters import current_teams  # noqa: E402

cur = current_teams()[["player_id", "team_id"]].rename(columns={"team_id": "current_team_id"})
d = d.merge(cur, how="left", on="player_id")
d["current_team_id"] = d["current_team_id"].astype("Int64")
d["regular"] = d["regular"].astype(int)
for c in COLS[COLS.index("net_impact"):]:  # ratings (TOI stays whole seconds)
    d[c] = d[c].round(4)
sys.stdout.buffer.write(d.to_csv(index=False, lineterminator="\n").encode("utf-8"))  # UTF-8 on Windows too
