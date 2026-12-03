"""Framework data loader: team cards (stats/cards.py) as a zip of
  index.json  which teams and seasons have cards (small; homepage and menus)
  cards.json  every card with its heatmaps (team-cards page)
Pages read FileAttachment("data/cards/index.json") / ("data/cards/cards.json")."""
import contextlib
import io
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from stats.cards import build, index  # noqa: E402

with contextlib.redirect_stdout(sys.stderr):  # stdout carries the zip bytes only
    out = build()
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("index.json", json.dumps({"min_gp": out["min_gp"], "cards": index(out)}))
    z.writestr("cards.json", json.dumps(out, separators=(",", ":")))
sys.stdout.buffer.write(buf.getvalue())
