"""Save the checked website links from the old parks.geojson for the app.

  python export_links.py public/data/parks.geojson    (writes public/data/links.json)
"""
import json
import os
import sys

with open(sys.argv[1], encoding="utf-8") as f:
    features = json.load(f)["features"]
links = []
for x in features:
    p, c = x["properties"], x["geometry"]["coordinates"]
    if p.get("website"):
        while isinstance(c[0][0], list):
            c = c[0]
        lons, lats = [v[0] for v in c], [v[1] for v in c]
        links.append({"name": p["name"], "lon": (min(lons) + max(lons)) / 2, "lat": (min(lats) + max(lats)) / 2,
                      "url": p["website"], "label": p.get("website_label", "Website")})
target = os.path.join(os.path.dirname(sys.argv[1]), "links.json")
with open(target, "w", encoding="utf-8") as f:
    json.dump(links, f, separators=(",", ":"))
print(f"Wrote {len(links)} links to {target}")
