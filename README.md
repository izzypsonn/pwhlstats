# pwhlstats

PWHL play-by-play and shift data (from the HockeyTech feeds that fastRhockey uses),
stored as Parquet and published as an [Observable Framework](https://observablehq.com/framework/) site.

## Pipeline

```
HockeyTech API ──pwhl_ingest.py──▶ data/raw/      (raw JSON as Parquet; source of truth)
                                     │
                    normalize.py ────┤──▶ data/clean/   (typed tables as Parquet; committed)
                                     └──▶ pwhl_clean.db (same tables + views in SQLite; local only)
                                              │
                    src/data/*.py loaders ◀───┘  (DuckDB over data/clean) ──▶ site
```

- `data/raw/payloads/season=N.parquet`: one row per game and feed (`events`, `shifts`) with the raw JSON.
  Rebuilding everything downstream needs no API calls.
- `data/raw/schedule/season=N.parquet`, `data/raw/seasons.parquet`: raw schedule and season rows.
- `data/raw/failures.csv`: games that couldn't be fetched yet (retried up to 5 runs).
- `data/clean/<table>/season=N.parquet` for per-game tables (events, event_players, event_on_ice,
  shifts, game_rosters, strength); `data/clean/{games,seasons,players,teams}.parquet`;
  `data/clean/quality/` for the shift-quality tables (shift_coverage, game_shift_quality,
  strength_check, game_strength_quality).
- `strength`: skaters per team and goalie in/out for every stretch of every game, from penalties
  (with the PWHL jailbreak rule) and goalie-change events. Rules and the boundary convention for
  joining events to it are documented in [ingest/strength.py](ingest/strength.py).

RAPM (`python rapm/fit.py`, run in CI): xG-based regularized adjusted plus-minus per season year
(regular season + playoffs, no preseason): 5v5 offence / defence → `data/rapm/rapm_5v5_xg.parquet`, and 5v4
power-play offence / penalty-kill defence → `data/rapm/rapm_pp_xg.parquet` (each with a `.meta.json`). Stints are
built from shifts + strength + `data/xg/shot_xg.parquet` in [rapm/stints.py](rapm/stints.py); model and
outputs are documented in [rapm/fit.py](rapm/fit.py). Each season's ratings use only that season's games;
earlier seasons set the shrinkage target (Bacon's daisy-chained trend prior), with one ridge penalty per model
for every season, picked by CV in a fit pooled over all seasons. Files are rewritten only when
results change.

Shooting talent and goaltending talent (`python xg/talent.py`, run in CI after RAPM): how much a shooter
scores, and a goalie stops, beyond the xG of their shots on goal, per season year (regular season + playoffs)
→ `data/talent/shooting_talent.parquet` and `data/talent/goaltending_talent.parquet` (+ `talent.meta.json`).
A logistic regression with each shot's xG as a log-odds offset and ridge-penalised shooter and goalie terms,
fitted together so goalies are judged against the shooters they faced and vice versa; one penalty per side,
picked by game-grouped CV over all seasons, and RAPM's season-to-season trend prior. Ratings are log-odds
(positive = better, for goalies too) plus goals added / saved over the player's shots. Shots on goal only
(the feed has no missed shots), so shooting talent is finishing, not accuracy or shot quality. It is entirely
separate from RAPM: RAPM is fitted on plain xG and never reads `data/talent`. Model and outputs are documented
in [xg/talent.py](xg/talent.py).

The workflow `.github/workflows/update.yml` runs daily (and on manual dispatch): ingest → normalize →
xG scoring → RAPM → shooting/goaltending talent → tests → commit `data/` → build → deploy to GitHub Pages. On Mondays it also re-fetches every game of the
current season to pick up late corrections. Pushes to `main` rebuild and deploy without scraping.

Tests (`python -m pytest -q`): unit tests for the strength, ingest and parsing rules, plus data checks on
`data/raw` and `data/clean` (completeness, keys, strength tiling and agreement with goals, shift quality).
In CI a failing test stops the run before any data is committed or deployed.

## Local use

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
npm install

python ingest/pwhl_ingest.py        # fetch new final games (incremental)
python ingest/normalize.py          # rebuild data/clean and pwhl_clean.db
python query.py "SELECT * FROM game_shift_quality LIMIT 5"
npm run dev                         # preview at http://localhost:3000
```

Framework caches loader output in `src/.observablehq/cache` and only reruns a loader when the
loader file itself changes, not when `data/` changes. After new data, run `npm run clean` before
previewing locally. CI always starts with an empty cache.
