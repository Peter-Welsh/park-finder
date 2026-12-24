"""Trial: how many parks can get a website from Overture's places listings?

Put next to overture.py and geom.py, then run:
  python fetch_websites_trial.py public/data/parks.geojson
Covers Johnson County, Kansas. Writes websites_trial.csv and changes nothing else.
"""
import csv
import json
import math
import re
import sys

from geom import box, contains, gap, metres, near, polygons
from overture import connect

PLACES = "s3://overturemaps-us-west-2/release/2026-12-16.0/theme=places/type=place/*"
W, E, S, N = -95.06, -94.60, 38.73, 39.06
MAX_GAP_M = 150
GENERIC = {"the", "park", "parks", "playground", "city", "of", "dog", "at", "and", "memorial"}

if len(sys.argv) != 2:
    raise SystemExit("Usage: python fetch_websites_trial.py path/to/parks.geojson")


def words(name):
    """The words that tell one park from another."""
    return set(re.sub(r"[^a-z0-9 ]+", "", name.lower().replace("-", " ")).split()) - GENERIC


con = connect()
print("Downloading places with websites (a few minutes)...")
places = con.sql(f"""
  SELECT names.primary, taxonomy.primary, websites[1], bbox.xmin, bbox.ymin
  FROM read_parquet('{PLACES}', hive_partitioning = 1)
  WHERE bbox.xmin BETWEEN {W} AND {E} AND bbox.ymin BETWEEN {S} AND {N}
    AND websites[1] IS NOT NULL AND names.primary IS NOT NULL""").fetchall()
# Keep listings that look like parks, so a shop named after one doesn't match.
places = [p for p in places
          if p[2].startswith("http") and ("park" in p[0].lower() or "park" in (p[1] or ""))]

k = math.cos(math.radians((S + N) / 2))
rows, total = [], 0
with open(sys.argv[1], encoding="utf-8") as f:
    features = json.load(f)["features"]
for feature in features:
    shape = polygons(feature["geometry"])
    lon, lat = shape[0][0][0]
    if not (W <= lon <= E and S <= lat <= N):
        continue
    total += 1
    name = feature["properties"]["name"]
    mine = words(name)
    if not mine or name.startswith("Unnamed"):
        continue
    outline = metres(shape, k)
    edge = box(outline)
    matches = []
    for place, category, url, x, y in places:
        theirs = words(place)
        # Every distinctive word of one name must appear in the other.
        if not theirs or not (mine <= theirs or theirs <= mine):
            continue
        point = metres([[[(x, y), (x, y)]]], k)
        px, py = point[0][0][0]
        if near((px, py, px, py), edge, MAX_GAP_M):
            distance = 0 if contains(outline, px, py) else gap(point, outline)
            if distance <= MAX_GAP_M:
                score = len(mine & theirs) / len(mine | theirs)
                matches.append((-score, distance, place, category, url))
    if matches:
        score, distance, place, category, url = min(matches, key=lambda m: m[:2])
        rows.append([name, place, category, round(-score, 2), round(distance), url])

with open("websites_trial.csv", "w", newline="", encoding="utf-8-sig") as f:
    out = csv.writer(f)
    out.writerow(["park", "matched_listing", "category", "name_score", "metres_away", "website"])
    out.writerows(rows)
print(f"\n{total:,} parks in the area, {len(rows):,} matched to a website")
print(f"{len({r[5] for r in rows}):,} different web addresses")
for r in rows[:15]:
    print(f"  {r[0]}  ->  {r[5]}")
print("Wrote websites_trial.csv")
