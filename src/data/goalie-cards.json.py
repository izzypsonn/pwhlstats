"""Framework data loader: goalie cards (stats/goalie_cards.py), dSv by shot location per goalie
and regular season: FileAttachment("data/goalie-cards.json")."""
import contextlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from stats.goalie_cards import build  # noqa: E402

with contextlib.redirect_stdout(sys.stderr):  # stdout carries the JSON only
    out = build()
sys.stdout.buffer.write(json.dumps(out, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
