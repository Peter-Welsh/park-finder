"""Match every park to a website from Overture's places listings.

  python match_websites_us.py       (after extract_parks_us.py)
Writes places_web.parquet (the download, reused on reruns) and links_found.json.
"""
import json
import math
import os
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from geom import box, contains, gap, metres, near, polygons
from overture import connect, save

PLACES = "s3://overturemaps-us-west-2/release/2026-12-16.0/theme=places/type=place/*"
BOXES = [(-180, -65, 17, 72), (172, 180, 50, 55), (-67.5, -64.5, 17.6, 18.6), (144.5, 146.1, 13.2, 20.6), (-171, -168, -14.6, -14.1)]
PARKISH = "park|playground|preserve|refuge|forest|greenway|trail|nature|wildlife|recreation|commons"
GENERIC = {"the", "park", "parks", "playground", "city", "of", "dog", "at", "and", "memorial"}
REJECT = ("cityseekr.com", "mapquest.com", "local.yahoo.com", "mytopo.com", "recreationparks.net", "placeweb.site",
          "kansastravel.org", "facebook.com", "yelp.com", "tripadvisor.com", "foursquare.com", "instagram.com")
PARKS_LIST = re.compile(r"(list-of-city-parks|parksname\.html|/parks)/?$", re.I)


def label(url):
    """The link's wording, or None to leave it out."""
    u = urlsplit(url)
    host = u.netloc.lower().removeprefix("www.")
    if u.scheme not in ("http", "https") or any(host == r or host.endswith("." + r) for r in REJECT):
        return None
    if not u.path.strip("/") and not u.query:
        return None                                        # a bare homepage
    if any(x in u.path.lower() for x in ("contact-us", "participating-neighborhoods")):
        return None
    return "City parks page" if PARKS_LIST.search(u.path) else "Website"


def words(name):
    return set(re.sub(r"[^a-z0-9 ]+", "", name.lower().replace("-", " ")).split()) - GENERIC


if not os.path.exists("places_web.parquet"):
    print("Downloading park-like places with websites (slow)...")
    con = connect()
    con.sql("SET enable_progress_bar = true;")
    where = " OR ".join(f"(bbox.xmin BETWEEN {w} AND {e} AND bbox.ymin BETWEEN {s} AND {n})" for w, e, s, n in BOXES)
    save(con, f"""
      SELECT names.primary AS name, websites[1] AS url, bbox.xmin AS lon, bbox.ymin AS lat
      FROM read_parquet('{PLACES}', hive_partitioning = 1)
      WHERE ({where}) AND websites[1] IS NOT NULL AND names.primary IS NOT NULL
        AND (regexp_matches(lower(names.primary), '{PARKISH}') OR contains(coalesce(taxonomy.primary, ''), 'park'))""",
         "places_web.parquet")

index = json.loads(Path("public/data/index.json").read_text())
n, stride = index["cellsPerDegree"], index["stride"]
by_cell = defaultdict(list)
for name, url, lon, lat in connect().sql("SELECT * FROM read_parquet('places_web.parquet')").fetchall():
    theirs, wording = words(name), label(url)
    if not theirs or not wording:
        continue
    # Also list a place in the next cell when it sits close to the border.
    for c in {math.floor((lat + dy) * n) * stride + math.floor((lon + dx) * n)
              for dx in (-0.003, 0.003) for dy in (-0.002, 0.002)}:
        by_cell[c].append((theirs, lon, lat, url, wording))

best = {}                                                  # park id -> (rank, url, wording)
for i, cell in enumerate(index["cells"]):
    if i % 1000 == 0:
        print(f"Matching: {i:,} of {len(index['cells']):,} cells", flush=True)
    if cell not in by_cell:
        continue
    text = Path(f"public/data/cells/{cell}.json").read_text(encoding="utf-8")
    for feature in json.loads(text)["features"]:
        p = feature["properties"]
        mine = words(p["name"])
        if not mine or p["name"].startswith("Unnamed") or p["name"] == "Dog park":
            continue
        candidates = [c for c in by_cell[cell] if mine <= c[0] or c[0] <= mine]
        if not candidates:
            continue
        shape = polygons(feature["geometry"])
        k = math.cos(math.radians(shape[0][0][0][1]))
        outline = metres(shape, k)
        edge = box(outline)
        for theirs, lon, lat, url, wording in candidates:
            point = metres([[[(lon, lat), (lon, lat)]]], k)
            x, y = point[0][0][0]
            if not near((x, y, x, y), edge, 150):
                continue
            distance = 0 if contains(outline, x, y) else gap(point, outline)
            rank = (-len(mine & theirs) / len(mine | theirs), wording != "Website", distance)
            if distance <= 150 and (p["id"] not in best or rank < best[p["id"]][0]):
                best[p["id"]] = (rank, url, wording)

with open("links_found.json", "w", encoding="utf-8") as f:
    json.dump({pid: [url, wording] for pid, (_, url, wording) in best.items()}, f, separators=(",", ":"))
print(f"\n{len(best):,} parks matched, {len({b[1] for b in best.values()}):,} different addresses")
