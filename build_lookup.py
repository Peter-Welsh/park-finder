"""Make Park Finder's ZIP and city lookup files from Church Finder's data.

  python build_lookup.py path/to/church-finder/public/data
Run from the Park Finder folder. Writes public/data/zips/ and public/data/cities/.
"""
import json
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
for path in (source / "zip3").glob("*.json"):
    data = json.loads(path.read_text(encoding="utf-8"))
    z, lat, lon = (data["fields"].index(f) for f in ("zip", "lat", "lon"))
    for row in data["rows"]:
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
print(f"Wrote {len(sums):,} ZIP codes and the city files")
