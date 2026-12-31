"""Clean parks_us.parquet and split it into grid cells.  python extract_parks_us.py

Writes public/data/cells/<id>.json and public/data/index.json. Works one state at a time.
"""
import gzip
import json
import math
import os
import shutil
import unicodedata
from collections import Counter, defaultdict

import duckdb

from geom import M_PER_DEG, box, center, contains, gap, metres, near, polygons

SOURCE = "parks_us.parquet"
OUT = os.path.join("public", "data")
CELLS_PER_DEGREE, STRIDE = 4, 10000   # same scheme as Church Finder
NATURE = {"nature_reserve", "national_park", "state_park", "protected_landscape_seascape",
          "species_management_area", "wilderness_area"}


def rounded(c):
    return [rounded(x) for x in c] if isinstance(c, list) else round(c, 5)


def cells(b, per_degree):
    """Grid cells touched by a box of (west, south, east, north) in degrees."""
    for row in range(math.floor(b[1] * per_degree), math.floor(b[3] * per_degree) + 1):
        for col in range(math.floor(b[0] * per_degree), math.floor(b[2] * per_degree) + 1):
            yield row * STRIDE + col


def clip_ring(ring, axis, limit, keep_below):
    """The part of a closed ring on one side of a straight line."""
    out = []
    for a, b in zip(ring, ring[1:]):
        ina = a[axis] <= limit if keep_below else a[axis] >= limit
        inb = b[axis] <= limit if keep_below else b[axis] >= limit
        if ina:
            out.append(a)
        if ina != inb:
            t = (limit - a[axis]) / (b[axis] - a[axis])
            cut = [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])]
            cut[axis] = limit
            out.append(cut)
    if len(out) < 3:
        return []
    return out + [out[0]]


def clip(shape, axis, limit, keep_below):
    result = []
    for outer, *holes in shape:
        outer = clip_ring(outer, axis, limit, keep_below)
        if outer:
            result.append([outer] + [h for h in (clip_ring(r, axis, limit, keep_below) for r in holes) if h])
    return result


def split(shape, rows, cols):
    """Cut a shape along the grid, halving the range each time. Yields (cell id, part inside it)."""
    if not shape:
        return
    if rows[1] - rows[0] == 1 and cols[1] - cols[0] == 1:
        yield rows[0] * STRIDE + cols[0], shape
        return
    tall = rows[1] - rows[0] >= cols[1] - cols[0]
    low, high = rows if tall else cols
    mid = (low + high) // 2
    for part, below in (((low, mid), True), ((mid, high), False)):
        piece = clip(shape, 1 if tall else 0, mid / CELLS_PER_DEGREE, below)
        yield from split(piece, part if tall else rows, cols if tall else part)


def pieces(shape, b):
    rows = (math.floor(b[1] * CELLS_PER_DEGREE), math.floor(b[3] * CELLS_PER_DEGREE) + 1)
    cols = (math.floor(b[0] * CELLS_PER_DEGREE), math.floor(b[2] * CELLS_PER_DEGREE) + 1)
    return split(shape, rows, cols)


EXCLUDE = ("papahanaumokuakea",)    # keep in step with remove_places.py


def excluded(name):
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return any(x in plain for x in EXCLUDE)


def clean(rows, dropped):
    parks, playgrounds = [], []
    for pid, name, subtype, cls, access, acres, shape in rows:
        shape = polygons(json.loads(shape))
        if not shape:
            dropped["not a polygon"] += 1
            continue
        if excluded(name or ""):
            dropped["excluded by name"] += 1
            continue
        access = {a for a in (access or []) if a}
        names = [n.strip() for n in (name or "").split(";") if n.strip()]
        kind = ("dog_park" if cls == "dog_park" else
                "nature" if subtype == "protected" or cls in NATURE else "park")
        k = math.cos(math.radians(shape[0][0][0][1]))
        m = metres(shape, k)
        item = {"id": pid, "names": names, "type": kind, "acres": acres, "shape": shape,
                "m": m, "box": box(m), "deg": box(shape), "playground": False}
        if access & {"private", "residents"}:
            dropped["private or residents only"] += 1
        elif cls == "playground":
            playgrounds.append(item)
        elif kind == "dog_park" and "customers" in access:
            dropped["customers-only dog park"] += 1
        elif kind != "dog_park" and not names and acres < 0.5:
            dropped["tiny unnamed area"] += 1
        else:
            parks.append(item)

    grid = defaultdict(list)
    for park in parks:
        if park["type"] != "dog_park":
            for c in cells(park["deg"], 10):
                grid[c].append(park)
    for pg in playgrounds:
        x, y = center(pg["shape"])
        k = math.cos(math.radians(y))
        px, py = x * k * M_PER_DEG, y * M_PER_DEG
        candidates = {p["id"]: p for c in cells(pg["deg"], 10) for p in grid.get(c, [])}.values()
        # Test in the playground's own projection.
        hosts = [p for p in candidates if contains(metres(p["shape"], k), px, py)]
        if not hosts:
            close = [p for p in candidates
                     if near(pg["box"], p["box"], 30) and gap(pg["m"], metres(p["shape"], k)) <= 30]
            hosts = close[:1]
        for host in hosts:
            host["playground"] = True
        dropped["playground folded into a park" if hosts else "playground outside any park"] += 1

    groups = defaultdict(list)
    for park in parks:
        key = (park["names"][0].lower(), park["type"]) if park["names"] else park["id"]
        groups[key].append(park)
    result = []
    for group in groups.values():
        while group:
            a = group.pop()
            joined = True
            while joined:
                joined = False
                for b in list(group):
                    if near(a["box"], b["box"], 150) and gap(a["m"], b["m"]) <= 150:
                        a["shape"] += b["shape"]
                        a["m"] += b["m"]
                        a["box"], a["deg"] = box(a["m"]), box(a["shape"])
                        a["acres"] += b["acres"]
                        a["playground"] |= b["playground"]
                        group.remove(b)
                        dropped["piece merged"] += 1
                        joined = True
            result.append(a)
    return result


def main():
    con = duckdb.connect()
    states = [r[0] for r in con.sql(f"SELECT DISTINCT state FROM read_parquet('{SOURCE}') ORDER BY state").fetchall()]
    shards = defaultdict(list)
    dropped, types = Counter(), Counter()
    for state in states:
        rows = con.execute(f"""SELECT id, name, subtype, class, access, acres, shape
                               FROM read_parquet('{SOURCE}') WHERE state = ?""", [state]).fetchall()
        kept = clean(rows, dropped)
        print(f"{state}: kept {len(kept):,} of {len(rows):,}", flush=True)
        for p in kept:
            types[p["type"]] += 1
            flag = p["playground"] or (p["type"] == "park" and any("playground" in n.lower() for n in p["names"]))
            name = p["names"][0] if p["names"] else {"dog_park": "Dog park", "nature": "Unnamed nature area"}.get(p["type"], "Unnamed park")
            props = json.dumps({"id": p["id"], "name": name, "type": p["type"], "has_playground": flag,
                                "acres": round(p["acres"], 1)}, separators=(",", ":"), ensure_ascii=False)
            for c, part in pieces(p["shape"], p["deg"]):
                shards[c].append('{"type":"Feature","properties":%s,"geometry":{"type":"MultiPolygon","coordinates":%s}}'
                                 % (props, json.dumps(rounded(part), separators=(",", ":"))))

    cell_dir = os.path.join(OUT, "cells")
    new_dir = cell_dir + ".new"
    shutil.rmtree(new_dir, ignore_errors=True)
    os.makedirs(new_dir)
    needed = sum(len(t) for items in shards.values() for t in items)
    free = shutil.disk_usage(new_dir).free
    print(f"\nAbout {needed / 1e9:.2f} GB to write; {free / 1e9:.1f} GB free")
    if needed * 1.2 + len(shards) * 4096 > free:
        raise SystemExit("Not enough free disk space. Free some up and run this again.")
    sizes = []
    for c, items in shards.items():
        raw = ('{"features":[' + ",".join(items) + "]}").encode("utf-8")
        with open(os.path.join(new_dir, f"{c}.json"), "wb") as f:
            f.write(raw)
        sizes.append((len(gzip.compress(raw)), len(raw), len(items), c))
    shutil.rmtree(cell_dir, ignore_errors=True)
    os.rename(new_dir, cell_dir)
    with open(os.path.join(OUT, "index.json"), "w") as f:
        json.dump({"cellsPerDegree": CELLS_PER_DEGREE, "stride": STRIDE, "cells": sorted(shards)}, f, separators=(",", ":"))

    print("\nKept by type:", dict(types))
    for reason, n in dropped.most_common():
        print(f"  {n:>9,}  {reason}")
    print(f"\n{len(sizes):,} cell files, {sum(s[1] for s in sizes) / 1e6:.0f} MB raw, {sum(s[0] for s in sizes) / 1e6:.0f} MB gzipped")
    print("Largest 8 (cell, places, KB gzipped):")
    for gz, _, n, c in sorted(sizes, reverse=True)[:8]:
        print(f"  {c}  {n:>6,}  {gz / 1000:>7.0f}")


if __name__ == "__main__":
    main()
