"""Add the cleaned parks from parks_clean.geojson to the app's data. Safe to run twice.
A park already in the app is updated, and parks named "Playground" are flagged as having one.

  python add_to_app.py public/data/parks.geojson
"""
import json
import sys

if len(sys.argv) != 2:
    raise SystemExit("Usage: python add_to_app.py path/to/public/data/parks.geojson")
target = sys.argv[1]


def rounded(c):
    return [rounded(x) for x in c] if isinstance(c, list) else round(c, 5)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["features"]


def key(feature):
    return feature["properties"]["name"], json.dumps(feature["geometry"]["coordinates"])


parks = load(target)
have = {key(p): i for i, p in enumerate(parks)}
added = 0
for feature in load("parks_clean.geojson"):
    feature["properties"] = {k: feature["properties"][k] for k in ("name", "type", "has_playground", "acres")}
    feature["geometry"]["coordinates"] = rounded(feature["geometry"]["coordinates"])
    if key(feature) in have:
        parks[have[key(feature)]] = feature
    else:
        have[key(feature)] = len(parks)
        parks.append(feature)
        added += 1

# Also covers areas added earlier.
flagged = 0
for park in parks:
    p = park["properties"]
    if p["type"] == "park" and "playground" in p["name"].lower() and not p["has_playground"]:
        p["has_playground"] = True
        flagged += 1

with open(target, "w", encoding="utf-8") as f:
    json.dump({"type": "FeatureCollection", "features": parks}, f, separators=(",", ":"))
print(f"Added {added:,}, newly flagged by name {flagged:,}; the app now has {len(parks):,} places")
