"""Framework data loader: every team's logo (logos/<team_id>.png) for the team cards'
"Copy" / "Save" image buttons. The league's image server sends no CORS headers, so its
logo can't be drawn into an image; bundled copies are same-origin. The page loads this
zip only when a button is pressed. A logo that can't be fetched is left out."""
import io
import sys
import time
import zipfile
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
LOGO = "https://assets.leaguestat.com/pwhl/logos/{}.png"  # as logoUrlLarge in src/components/stats.js

session = requests.Session()
session.headers["User-Agent"] = "pwhlstats-site-build"
buf = io.BytesIO()
missed = 0
with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:  # PNGs are compressed already
    for t in pd.read_parquet(ROOT / "data" / "clean" / "teams.parquet")["team_id"]:
        try:
            r = session.get(LOGO.format(int(t)), timeout=20)
            if r.ok and r.headers.get("content-type", "").startswith("image/"):
                z.writestr(f"logos/{int(t)}.png", r.content)
            else:
                missed += 1
        except requests.RequestException:
            missed += 1
        time.sleep(0.05)
print(f"team logos: {missed} missing", file=sys.stderr)
sys.stdout.buffer.write(buf.getvalue())
