"""
NCAA Parquet tables split by season: data/ncaa/<dir>/<table>/season=2025-26.parquet.

One file per season keeps the committed history small: a weekly update only rewrites the
current season's file, and a file whose contents are unchanged is not rewritten at all.
Read a whole table with pd.read_parquet(<dir> / <table>) (all seasons, in season order).
"""
import os
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


def current_season(today=None):
    """The season in progress, or the last one in the off-season, as USCHO names it: '20262027'.
    Seasons start in September (games run October to March)."""
    today = today or date.today()
    y = today.year if today.month >= 9 else today.year - 1
    return f"{y}{y + 1}"


def season_label(game_key):
    """game_key = season start year * 10000 + USCHO id  ->  '2025-26'."""
    y = int(game_key) // 10000
    return f"{y}-{(y + 1) % 100:02d}"


def _write(t, path):
    """Atomic write, skipped when the file already holds identical data."""
    if path.exists():
        try:
            if pq.read_table(path).equals(t):
                return False
        except Exception:
            pass
    tmp = path.with_name(path.name + ".tmp")
    pq.write_table(t, tmp, compression="zstd")
    os.replace(tmp, path)
    return True


def write_by_season(df, table_dir, seasons=None):
    """Write df (must have game_key) as one file per season. All files share one schema (taken
    from the full table), so they read back as one table.
    seasons=None: df is the whole table; season files with no rows in it are deleted.
    seasons=[labels]: write only those seasons' files; every other season's file is left as is."""
    table_dir = Path(table_dir)
    table_dir.mkdir(parents=True, exist_ok=True)
    t = pa.Table.from_pandas(df.reset_index(drop=True), preserve_index=False)
    if seasons is not None:  # match the files left in place (a column all null this season etc.)
        other = [p for p in sorted(table_dir.glob("season=*.parquet")) if p.stem[7:] not in seasons]
        if other:
            schema = pq.read_schema(other[-1])
            if schema.names == t.schema.names and not schema.equals(t.schema):
                t = t.cast(schema)
    labels = df.game_key.map(season_label).to_numpy()
    keep, written = set(), 0
    for s in sorted(set(labels) if seasons is None else set(seasons) & set(labels)):
        path = table_dir / f"season={s}.parquet"
        written += _write(t.filter(pa.array(labels == s)), path)
        keep.add(path)
    if seasons is None:
        for stale in table_dir.glob("season=*.parquet"):
            if stale not in keep:
                stale.unlink()
    return written
