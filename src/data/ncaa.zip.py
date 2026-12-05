"""Framework data loader: the NCAA stat tables (stats/ncaa_tables.py) as CSVs in a zip.
Pages read them as FileAttachment("data/ncaa/<table>.csv")."""
import contextlib
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from stats.ncaa_tables import build, write_zip  # noqa: E402

with contextlib.redirect_stdout(sys.stderr):  # stdout carries the zip bytes only
    tables, meta = build()
buf = io.BytesIO()
write_zip(buf, tables, meta)
sys.stdout.buffer.write(buf.getvalue())
