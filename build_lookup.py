"""Make Park Finder's ZIP and city lookup files from Church Finder's data.

  python build_lookup.py path/to/church-finder/public/data
Run from the Park Finder folder. Writes public/data/zips/, cities/ and near/.
"""
import json
import math
import shutil
import sys
from collections import defaultdict
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("Usage: python build_lookup.py path/to/church-finder/public/data")
source, out = Path(sys.argv[1]), Path("public", "data")
if not (source / "zip3").is_dir() or not (source / "cities").is_dir():
    raise SystemExit(f"{source} has no zip3 and cities folders.")

# A ZIP code's search centre is the middle of the places listed in it, as in Church Finder.
sums = defaultdict(lambda: [0, 0.0, 0.0])
near = defaultdict(dict)        # map cell -> one address per small square and ZIP
for path in (source / "zip3").glob("*.json"):
    data = json.loads(path.read_text(encoding="utf-8"))
    z, lat, lon = (data["fields"].index(f) for f in ("zip", "lat", "lon"))
    city, state = (data["fields"].index(f) for f in ("city", "state"))
    for row in data["rows"]:
        if row[city]:
            cell = math.floor(row[lat] * 4) * 10000 + math.floor(row[lon] * 4)
            key = (round(row[lat] * 200), round(row[lon] * 200), row[z])
            near[cell].setdefault(key, [row[lat], row[lon], row[city], row[state], row[z]])
        total = sums[row[z]]
        total[0] += 1
        total[1] += row[lat]
        total[2] += row[lon]

files = defaultdict(dict)
for code, (n, lat, lon) in sums.items():
    files[code[0]][code] = [round(lat / n, 4), round(lon / n, 4)]
(out / "zips").mkdir(parents=True, exist_ok=True)
for digit, zips in files.items():
    (out / "zips" / f"{digit}.json").write_text(json.dumps(zips, separators=(",", ":")), encoding="utf-8")
shutil.copytree(source / "cities", out / "cities", dirs_exist_ok=True)
(out / "near").mkdir(exist_ok=True)
for cell, rows in near.items():
    (out / "near" / f"{cell}.json").write_text(json.dumps(list(rows.values()), separators=(",", ":")), encoding="utf-8")
print(f"Wrote {len(sums):,} ZIP codes, the city files and addresses for {len(near):,} map cells")
