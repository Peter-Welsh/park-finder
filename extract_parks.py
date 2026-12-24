"""Clean the trial park download. No extra packages needed.

Run next to parks_trial.geojson:  python extract_parks.py
Writes parks_clean.geojson (to view on a map) and parks_clean.csv (to read).
"""
import csv
import json
import math
from collections import Counter

SOURCE = "parks_trial.geojson"
CLOSED = {"private", "residents"}   # access values that mean the public can't use it
MIN_UNNAMED_ACRES = 0.5
PLAYGROUND_GAP_M = 30               # a playground this close outside a park still counts
MERGE_GAP_M = 150                   # same-named pieces this close become one park
M_PER_DEG = 111_320


def polygons(geometry):
    """A shape as a list of polygons, each a list of rings."""
    c = geometry["coordinates"]
    return {"Polygon": [c], "MultiPolygon": c}.get(geometry["type"], [])


def metres(shape, k):
    """The same polygons in local metres."""
    return [[[(x * k * M_PER_DEG, y * M_PER_DEG) for x, y in ring] for ring in poly] for poly in shape]


def in_ring(x, y, ring):
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def contains(shape, x, y):
    return any(in_ring(x, y, p[0]) and not any(in_ring(x, y, hole) for hole in p[1:]) for p in shape)


def to_segment(x, y, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0, min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy))) if dx or dy else 0
    return math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)


def one_way_gap(a, b):
    return min(to_segment(x, y, p, q)
               for poly in a for x, y in poly[0]
               for other in b for ring in other for p, q in zip(ring, ring[1:]))


def gap(a, b):
    """Metres between two outlines (0 when one is inside the other)."""
    x, y = a[0][0][0]
    u, v = b[0][0][0]
    if contains(b, x, y) or contains(a, u, v):
        return 0
    return min(one_way_gap(a, b), one_way_gap(b, a))


def box(shape):
    xs, ys = zip(*(pt for poly in shape for pt in poly[0]))
    return min(xs), min(ys), max(xs), max(ys)


def near(a, b, d):
    """Quick test on bounding boxes before the slow distance calculation."""
    return a[0] - d <= b[2] and b[0] - d <= a[2] and a[1] - d <= b[3] and b[1] - d <= a[3]


def center(shape):
    ring = shape[0][0][:-1]
    return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)


with open(SOURCE, encoding="utf-8") as f:
    features = json.load(f)["features"]

# Width of a degree of longitude at this area's latitude.
k = math.cos(math.radians(polygons(features[0]["geometry"])[0][0][0][1]))
parks, playgrounds, dropped = [], [], Counter()

for feature in features:
    p = feature["properties"]
    shape = polygons(feature["geometry"])
    if not shape:
        dropped["not a polygon"] += 1
        continue
    names = [n.strip() for n in p["name"].split(";") if n.strip()]
    access = {a.strip() for a in p["access"].split(",")}
    item = {"names": names, "class": p["class"], "acres": p["acres"], "miles": p["miles"],
            "ids": [p["id"]], "shape": shape, "m": metres(shape, k), "playground": False}
    item["box"] = box(item["m"])
    if access & CLOSED:
        dropped["private or residents only"] += 1
    elif p["class"] == "playground":
        playgrounds.append(item)
    elif p["class"] == "recreation_ground":
        dropped["recreation ground"] += 1
    elif p["class"] == "dog_park" and "customers" in access:
        dropped["customers-only dog park"] += 1
    elif p["class"] == "park" and not names and p["acres"] < MIN_UNNAMED_ACRES:
        dropped["tiny unnamed park"] += 1
    else:
        parks.append(item)

# Playgrounds only ever flag a park; none is listed by itself.
for pg in playgrounds:
    x, y = center(pg["m"])
    hosts = [s for s in parks if s["class"] != "dog_park" and near(pg["box"], s["box"], 0) and contains(s["m"], x, y)]
    if not hosts:
        close = [(gap(pg["m"], s["m"]), i) for i, s in enumerate(parks)
                 if s["class"] != "dog_park" and near(pg["box"], s["box"], PLAYGROUND_GAP_M)]
        if close and min(close)[0] <= PLAYGROUND_GAP_M:
            hosts = [parks[min(close)[1]]]
    for host in hosts:
        host["playground"] = True
    dropped["playground folded into a park" if hosts else "playground outside any park"] += 1

# Merge nearby pieces that share a name. Repeating until nothing changes also joins chains.
merged = 0
changed = True
while changed:
    changed = False
    for i, a in enumerate(parks):
        for j in range(len(parks) - 1, i, -1):
            b = parks[j]
            if (a["names"] and b["names"] and a["class"] == b["class"] and a["names"][0].lower() == b["names"][0].lower()
                    and near(a["box"], b["box"], MERGE_GAP_M) and gap(a["m"], b["m"]) <= MERGE_GAP_M):
                a["shape"] = a["shape"] + b["shape"]
                a["m"] = a["m"] + b["m"]
                a["box"] = box(a["m"])
                a["acres"] += b["acres"]
                a["miles"] = min(a["miles"], b["miles"])
                a["ids"] += b["ids"]
                a["playground"] |= b["playground"]
                a["names"] += [n for n in b["names"] if n not in a["names"]]
                del parks[j]
                merged += 1
                changed = True

parks.sort(key=lambda s: s["miles"])
FIELDS = ["name", "other_names", "type", "has_playground", "acres", "miles", "review", "ids"]
out = []
with open("parks_clean.csv", "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, FIELDS)
    writer.writeheader()
    for s in parks:
        kind = "dog_park" if s["class"] == "dog_park" else "park"
        row = {"name": s["names"][0] if s["names"] else ("Dog park" if kind == "dog_park" else "Unnamed park"),
               "other_names": "; ".join(s["names"][1:]), "type": kind,
               "has_playground": s["playground"] or (kind == "park" and any("playground" in n.lower() for n in s["names"])),
               "acres": round(s["acres"], 1), "miles": s["miles"],
               "review": "unnamed" if not s["names"] else "", "ids": " ".join(s["ids"])}
        writer.writerow(row)
        out.append({"type": "Feature", "properties": row,
                    "geometry": {"type": "MultiPolygon", "coordinates": s["shape"]}})
with open("parks_clean.geojson", "w", encoding="utf-8") as f:
    json.dump({"type": "FeatureCollection", "features": out}, f)

types = Counter(x["properties"]["type"] for x in out)
print(f"Read {len(features):,} areas, kept {len(out):,}: {types['park']} parks, {types['dog_park']} dog parks")
print(f"  with a playground: {sum(x['properties']['has_playground'] for x in out)}")
print(f"  unnamed, to review: {sum(x['properties']['review'] == 'unnamed' for x in out)}")
print(f"  pieces merged: {merged}")
for reason, n in dropped.most_common():
    print(f"  {n:>5,}  {reason}")
repeats = Counter(x["properties"]["name"] for x in out if not x["properties"]["review"])
print("Names still repeated:", {n: c for n, c in repeats.items() if c > 1})
