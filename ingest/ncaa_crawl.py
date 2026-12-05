#!/usr/bin/env python3
"""
Fetch NCAA Division I women's box scores from USCHO and keep each game's data as
local raw files. USCHO's game pages embed the NCAA's Genius Sports live-stats feed
(every play, with x/y on shots and the players on the ice) as JSON in the page; this
keeps only that JSON. Available from 2025-26 on (earlier seasons' pages error).

Files (data/ncaa/raw/, gitignored; the weekly cloud job keeps the current season's files
between runs as a release file, see .github/workflows/update.yml):
  <season>/scoreboard.json        the season's schedule/results, as USCHO lists it
  <season>/<gameid>.json.gz       {"meta": scoreboard row, "game": the page's content.game}
  <season>/_log.csv               gameid, boxlink, status, fetched_at per fetch attempt

A game is fetched once it is complete on the scoreboard. Games completed in the last
REFETCH_DAYS days are fetched again (stat crews correct box scores for a few days).
Games whose page has no box data are retried on later runs. Polite: one request at a
time, PAUSE_S apart, identified by User-Agent.

Usage:
  python ingest/ncaa_crawl.py                     # the current season (past seasons are frozen)
  python ingest/ncaa_crawl.py --seasons 20262027
  python ingest/ncaa_crawl.py --max-games 20      # cap a run
Exit code 1 if the scoreboard can't be read or more than MAX_FAIL_SHARE of the games
tried this run failed (so the weekly job can alert).
"""
import argparse
import csv
import gzip
import html
import json
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ncaa_io import current_season  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "ncaa" / "raw"
BASE = "https://www.uscho.com"
UA = "pwhlstats (personal hockey analytics; weekly crawl)"
PAUSE_S = 1.5
REFETCH_DAYS = 7
MAX_FAIL_SHARE = 0.2


def fetch(path, tries=3):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": UA})
    for k in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(5 * (k + 1))


def page_data(text):
    """The Inertia page object USCHO embeds in data-page="..."."""
    m = re.search(r'data-page="(\{[^"]+)"', text)
    if not m:
        raise ValueError("no data-page JSON in page (USCHO layout changed?)")
    return json.loads(html.unescape(m.group(1)))


def scoreboard_games(sb):
    """Every game row (dict with gameid + boxlink) anywhere in the scoreboard content."""
    out = []

    def walk(o):
        if isinstance(o, dict):
            if "gameid" in o and "boxlink" in o:
                out.append(o)
            else:
                for v in o.values():
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(sb["props"]["content"])
    seen, uniq = set(), []
    for g in out:
        if g["gameid"] not in seen:
            seen.add(g["gameid"]); uniq.append(g)
    return uniq


def gdate(g):
    s = str(g.get("gdate") or "")
    return date(int(s[:4]), int(s[4:6]), int(s[6:8])) if len(s) == 8 else None


def crawl_season(season, max_games=None):
    d = RAW / season
    d.mkdir(parents=True, exist_ok=True)
    sb = page_data(fetch(f"/scoreboard/division-i-women/{season}/"))
    games = scoreboard_games(sb)
    (d / "scoreboard.json").write_text(json.dumps(games), encoding="utf-8")
    done = [g for g in games if g.get("complete") == "Y"]
    recent = date.today() - timedelta(days=REFETCH_DAYS)

    def needs(g):
        f = d / f"{g['gameid']}.json.gz"
        if not f.exists():
            return True
        if (gdate(g) or date.min) >= recent:
            return True
        try:  # retry pages that had no box data last time
            return json.load(gzip.open(f, "rt", encoding="utf-8")).get("game") is None
        except Exception:
            return True

    todo = [g for g in done if needs(g)]
    if max_games:
        todo = todo[:max_games]
    print(f"{season}: {len(games)} games listed, {len(done)} complete, {len(todo)} to fetch", flush=True)
    ok = fail = nobox = 0
    with open(d / "_log.csv", "a", newline="") as log:
        w = csv.writer(log)
        for g in todo:
            status = "ok"
            try:
                game = page_data(fetch(g["boxlink"]))["props"]["content"].get("game")
                if not isinstance(game, dict):
                    status, game = "no_box", None
                    nobox += 1
                else:
                    ok += 1
                tmp = d / f"{g['gameid']}.json.gz.tmp"
                with gzip.open(tmp, "wt", encoding="utf-8") as f:
                    json.dump({"meta": g, "game": game}, f)
                tmp.replace(d / f"{g['gameid']}.json.gz")
            except Exception as ex:
                status = "error: " + repr(ex)[:150]
                fail += 1
            w.writerow([g["gameid"], g["boxlink"], status, datetime.now(timezone.utc).isoformat(timespec="seconds")])
            log.flush()
            time.sleep(PAUSE_S)
    print(f"{season}: fetched {ok}, no box yet {nobox}, failed {fail}", flush=True)
    return len(todo), fail


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seasons", nargs="+", default=[current_season()])
    ap.add_argument("--max-games", type=int)
    a = ap.parse_args()
    tried = failed = 0
    for s in a.seasons:
        try:
            t, f = crawl_season(s, a.max_games)
        except Exception as ex:
            print(f"{s}: scoreboard failed: {ex!r}", file=sys.stderr)
            return 1
        tried, failed = tried + t, failed + f
    if tried and failed / tried > MAX_FAIL_SHARE:
        print(f"{failed}/{tried} game fetches failed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
