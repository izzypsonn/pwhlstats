"""Framework data loader: skater Net Impact per season (data/war/skater_war.parquet, written by
war/war.py) as CSV. The page reads it as FileAttachment("data/war.csv")."""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
COLS = ["season_year", "player_id", "player", "team_id", "team", "pos", "toi_s", "regular", "net_impact",
        "ni_off", "ni_def", "ni_pp", "ni_pk", "ni_fin", "ni_pen", "gaa60"]

d = pd.read_parquet(ROOT / "data" / "war" / "skater_war.parquet")[COLS]
d["regular"] = d["regular"].astype(int)
for c in COLS[8:]:
    d[c] = d[c].round(4)
sys.stdout.buffer.write(d.to_csv(index=False, lineterminator="\n").encode("utf-8"))  # UTF-8 on Windows too
