"""Download park areas for all states and territories.  python fetch_parks_us.py

Writes parks_raw.parquet (the slow download, kept for reruns), then parks_us.parquet.
"""
import os

from overture import connect, save

BASE = "s3://overturemaps-us-west-2/release/2026-12-16.0"
BOXES = [(-180, -65, 17, 72), (172, 180, 50, 55),            # US, western Aleutians
         (-67.5, -64.5, 17.6, 18.6), (144.5, 146.1, 13.2, 20.6), (-171, -168, -14.6, -14.1)]
TERRITORIES = "'PR', 'VI', 'GU', 'MP', 'AS'"

con = connect()
con.sql("INSTALL spatial; LOAD spatial; SET enable_progress_bar = true;")

if not os.path.exists("parks_raw.parquet"):
    where = " OR ".join(f"(bbox.xmin <= {x1} AND bbox.xmax >= {x0} AND bbox.ymin <= {y1} AND bbox.ymax >= {y0})"
                        for x0, x1, y0, y1 in BOXES)
    print("Downloading park areas (slow)...")
    save(con, f"""
      SELECT id, names.primary AS name, subtype, class,
             map_extract(source_tags, 'access') AS access, geometry AS geom
      FROM read_parquet('{BASE}/theme=base/type=land_use/*', hive_partitioning = 1)
      WHERE ({where})
        AND (class IN ('park', 'dog_park', 'playground') OR subtype IN ('park', 'protected'))
        AND coalesce(class, '') NOT IN ('aboriginal_land', 'strict_nature_reserve', 'recreation_ground')""",
         "parks_raw.parquet")

print("Downloading state and territory boundaries...")
con.sql(f"""
  CREATE TABLE areas AS
  SELECT CASE WHEN country = 'US' THEN substr(region, 4) ELSE country END AS state, geometry AS geom
  FROM read_parquet('{BASE}/theme=divisions/type=division_area/*', hive_partitioning = 1)
  WHERE (country = 'US' AND subtype = 'region')
     OR (country IN ({TERRITORIES}) AND subtype IN ('country', 'dependency', 'region'))
""")

print("Matching parks to states (drops Canada and Mexico)...")
con.sql("CREATE TABLE raw AS SELECT * FROM read_parquet('parks_raw.parquet')")
con.sql("""CREATE TABLE tagged AS
  SELECT r.id, min(a.state) AS state FROM raw r JOIN areas a ON ST_Intersects(r.geom, a.geom) GROUP BY r.id""")
save(con, """
  SELECT r.id, t.state, r.name, r.subtype, r.class, r.access,
         ST_Area(r.geom) * 69.0 * 69.0 * 640 * cos(radians(ST_Y(ST_Centroid(r.geom)))) AS acres,
         ST_AsGeoJSON(ST_SimplifyPreserveTopology(r.geom, 0.00005)) AS shape
  FROM raw r JOIN tagged t USING (id)""", "parks_us.parquet")

con.sql("SELECT state, count(*) AS areas FROM read_parquet('parks_us.parquet') GROUP BY state ORDER BY state").show(max_rows=100)
print("Wrote parks_us.parquet")
