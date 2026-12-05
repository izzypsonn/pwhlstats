"""Framework data loader: skater portraits and team logos for the cards' Copy / Save image
buttons (skater, goalie and NCAA cards, WOWY), as a zip: portraits/<player_id>.jpg,
logos/<team_id>.png, ncaa-logos/<NCAA.com name>.svg.

The league's image server sends no CORS headers, so a browser can't draw its images into
a canvas; bundling copies with the site makes them same-origin. Which images: stats/card_images.py
(every skater on a game roster, every team). Pages never load the whole zip:
observablehq.config.js lists each member as a dynamic path, so the build copies them out
one by one (data/card-images/portraits/12.jpg, ...) and a page fetches only the images it
needs. Every listed member is written (the build needs each path to exist); an image that
can't be fetched is an empty file, which the pages treat as no image."""
import contextlib
import io
import sys
import time
import zipfile
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from stats.card_images import members  # noqa: E402

session = requests.Session()
session.headers["User-Agent"] = "pwhlstats-site-build"


def get(url):
    try:
        r = session.get(url, timeout=20)
        if r.ok and r.content and r.headers.get("content-type", "").startswith("image/"):
            return r.content
    except requests.RequestException:
        pass
    return None


buf = io.BytesIO()
got = missed = 0
with contextlib.redirect_stdout(sys.stderr), zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:  # images are compressed already
    for name, url in members():
        data = get(url)
        z.writestr(name, data or b"")  # empty = no image
        got += bool(data)
        missed += not data
        time.sleep(0.05)  # gentle on the league's server
    print(f"card images: {got} fetched, {missed} missing (empty files)", file=sys.stderr)
sys.stdout.buffer.write(buf.getvalue())
