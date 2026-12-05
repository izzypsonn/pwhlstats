"""Framework data loader: NCAA team and goalie cards (stats/ncaa_cards.py) as a zip of
  teams.json         every team: slug, name, NCAA.com logo name, conference by season
  team-cards.json    team cards with their heatmaps (ncaa-team-cards page)
  goalie-cards.json  goalie cards (ncaa-goalie-cards page)"""
import contextlib
import io
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from stats.ncaa_cards import build  # noqa: E402

with contextlib.redirect_stdout(sys.stderr):  # stdout carries the zip bytes only
    out = build()
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
    for name, key in (("teams.json", "teams"), ("team-cards.json", "team_cards"), ("goalie-cards.json", "goalie_cards")):
        z.writestr(name, json.dumps(out[key], separators=(",", ":"), ensure_ascii=False))
sys.stdout.buffer.write(buf.getvalue())
