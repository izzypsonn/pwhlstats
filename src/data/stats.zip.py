"""Framework data loader: the team / skater / goalie stat tables (stats/tables.py)
as CSVs in a zip. Pages read them as FileAttachment("data/stats/<table>.csv")."""
import contextlib
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from stats.tables import build, write_zip  # noqa: E402

with contextlib.redirect_stdout(sys.stderr):  # stdout carries the zip bytes only
    tables, meta = build()
buf = io.BytesIO()
write_zip(buf, tables, meta)
sys.stdout.buffer.write(buf.getvalue())
