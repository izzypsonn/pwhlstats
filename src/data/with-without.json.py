"""Framework data loader: 5v5 with / without totals per team and season year (stats/with_without.py),
for the with-without card page: FileAttachment("data/with-without.json")."""
import contextlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from stats.with_without import build  # noqa: E402

with contextlib.redirect_stdout(sys.stderr):  # stdout carries the JSON only
    out = build()
sys.stdout.buffer.write(json.dumps(out, separators=(",", ":")).encode("utf-8"))
