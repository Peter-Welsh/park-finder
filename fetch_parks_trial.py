"""Trial download: parks in one county, from Overture's land-use polygons.

Put this next to overture.py and run, giving county, state and a point to measure from:
  python fetch_parks_trial.py "San Francisco" CA 37.7749 -122.4194
With nothing after the file name it runs Johnson County, Kansas.
Writes parks_trial.csv (to read) and parks_trial.geojson (to view on a map).
"""
import csv
import json
import math
import sys
from collections import Counter

from overture import connect

RELEASE = "2026-12-16.0"   # set here so Church Finder's overture.py stays as it is
BASE = f"s3://overturemaps-us-west-2/release/{RELEASE}"

args = sys.argv[1:] or ["Johnson", "KS", "38.905", "-94.710"]
if len(args) != 4:
    raise SystemExit('Usage: python fetch_parks_trial.py "County name" STATE LAT LON')
COUNTY = args[0].removesuffix(" County")
STATE = args[1].upper()
# Used only to sort and sanity-check distances.
LAT, LON = float(args[2]), float(args[3])
QUOTED = COUNTY.replace("'", "''")

con = connect()
con.sql("INSTALL spatial; LOAD spatial;")

print("Finding the county boundary...")
con.sql(f"""
  CREATE TABLE county AS
  SELECT ST_Union_Agg(geometry) AS geom,
         min(bbox.xmin) AS x0, max(bbox.xmax) AS x1,
         min(bbox.ymin) AS y0, max(bbox.ymax) AS y1
  FROM read_parquet('{BASE}/theme=divisions/type=division_area/*', hive_partitioning = 1)
  WHERE country = 'US' AND region = 'US-{STATE}' AND subtype = 'county'
    AND names.primary IN ('{QUOTED}', '{QUOTED} County')
""")
x0, x1, y0, y1 = con.sql("SELECT x0, x1, y0, y1 FROM county").fetchall()[0]
if x0 is None:
    raise SystemExit(f"No county called {COUNTY} found in {STATE}. Check the spelling.")

print("Downloading parks (this can take several minutes)...")
# The bbox test keeps anything that overlaps the county's box; ST_Intersects then clips to the county.
con.sql(f"""
  CREATE TABLE parks AS
  SELECT id, names.primary AS name, subtype, class,
         map_extract(source_tags, 'access') AS access, geometry AS geom
  FROM read_parquet('{BASE}/theme=base/type=land_use/*', hive_partitioning = 1)
  WHERE bbox.xmin <= {x1} AND bbox.xmax >= {x0}
    AND bbox.ymin <= {y1} AND bbox.ymax >= {y0}
    AND (class IN ('park', 'dog_park', 'playground', 'nature_reserve',
                   'national_park', 'recreation_ground')
         OR subtype IN ('park', 'protected'))
    AND ST_Intersects(geometry, (SELECT geom FROM county))
""")

# Distance to the nearest edge: shrink longitude so both axes are in the same units.
k = math.cos(math.radians(LAT))
rows = con.sql(f"""
  SELECT id, name, subtype, class, access,
    69.0 * ST_Distance(ST_Affine(geom, {k}, 0, 0, 1, 0, 0), ST_Point({LON * k}, {LAT})) AS miles,
    ST_Area(geom) * {(69.0 ** 2) * k * 640} AS acres,
    ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, 0.00005)) AS shape
  FROM parks
  ORDER BY miles
""").fetchall()

FIELDS = ["name", "class", "subtype", "access", "miles", "acres", "id"]
features = []
with open("parks_trial.csv", "w", newline="", encoding="utf-8-sig") as f:
    out = csv.writer(f)
    out.writerow(FIELDS)
    for pid, name, subtype, cls, access, miles, acres, shape in rows:
        props = {"name": name or "", "class": cls, "subtype": subtype,
                 "access": ", ".join(a for a in (access or []) if a),
                 "miles": round(miles, 2), "acres": round(acres, 1), "id": pid}
        out.writerow([props[k_] for k_ in FIELDS])
        features.append({"type": "Feature", "properties": props, "geometry": json.loads(shape)})

with open("parks_trial.geojson", "w", encoding="utf-8") as f:
    json.dump({"type": "FeatureCollection", "features": features}, f)

print(f"\n{len(rows):,} areas, {sum(1 for r in rows if not r[1]):,} without a name")
for cls, n in Counter(r[3] for r in rows).most_common():
    print(f"  {n:>5,}  {cls}")
print("\n15 nearest named places to your point:")
for r in [r for r in rows if r[1]][:15]:
    print(f"  {r[5]:5.2f} mi  {r[6]:8.1f} ac  {r[3]:18} {r[1]}")
print("\nWrote parks_trial.csv and parks_trial.geojson")
