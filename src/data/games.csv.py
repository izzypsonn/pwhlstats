"""Framework data loader: one row per scheduled game (from data/clean/games.parquet),
with each team's conference from the raw schedule (home_conf / visitor_conf: the feed's
division_long, e.g. "Eastern Conference"; "PWHL" in seasons without conferences)."""
import sys
from pathlib import Path

import duckdb

DATA = Path(__file__).resolve().parents[2] / "data"
CLEAN = (DATA / "clean").as_posix()
SCHED = (DATA / "raw" / "schedule" / "season=*.parquet").as_posix()
sql = f"""
SELECT g.game_id, g.season_id, s.season_name, s.season_type, g.date_played, g.game_datetime,
       g.home_team_id, g.visiting_team_id, h.name AS home_name, v.name AS visitor_name,
       h.abbreviation AS home, v.abbreviation AS visitor,
       r.home_team_division_long AS home_conf, r.visiting_team_division_long AS visitor_conf, g.home_goals, g.visiting_goals,
       g.game_status, g.final, g.overtime, g.shootout, g.venue_name, g.has_pbp, g.exclude_shifts
FROM read_parquet('{CLEAN}/games.parquet') g
JOIN read_parquet('{CLEAN}/seasons.parquet') s USING (season_id)
LEFT JOIN read_parquet('{CLEAN}/teams.parquet') h ON h.team_id = g.home_team_id
LEFT JOIN read_parquet('{CLEAN}/teams.parquet') v ON v.team_id = g.visiting_team_id
LEFT JOIN (SELECT DISTINCT ON (game_id) CAST(game_id AS BIGINT) AS game_id,
                  home_team_division_long, visiting_team_division_long
           FROM read_parquet('{SCHED}', union_by_name = true)) r USING (game_id)
ORDER BY g.game_id
"""
# write UTF-8 bytes: on Windows a piped stdout would otherwise be cp1252
sys.stdout.buffer.write(duckdb.sql(sql).df().to_csv(index=False, lineterminator="\n").encode("utf-8"))
