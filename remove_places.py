"""Remove excluded places from the built data.  python remove_places.py

Edits public/data/cells and index.json in place. Much quicker than a full rebuild.
"""
import json
import unicodedata
from collections import Counter
from pathlib import Path

EXCLUDE = ("papahanaumokuakea",)


def excluded(name):
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return any(x in plain for x in EXCLUDE)


data = Path("public/data")
index = json.loads((data / "index.json").read_text())
removed, keep = Counter(), []
for cell in index["cells"]:
    path = data / "cells" / f"{cell}.json"
    features = json.loads(path.read_text(encoding="utf-8"))["features"]
    left = []
    for f in features:
        if excluded(f["properties"]["name"]):
            removed[f["properties"]["name"]] += 1
        else:
            left.append(f)
    if not left:
        path.unlink()
        continue
    keep.append(cell)
    if len(left) < len(features):
        path.write_text(json.dumps({"features": left}, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")

deleted = len(index["cells"]) - len(keep)
index["cells"] = keep
(data / "index.json").write_text(json.dumps(index, separators=(",", ":")))
for name, n in removed.items():
    print(f"Removed {name} from {n:,} cells")
print(f"{deleted:,} empty cell files deleted" if removed else "Nothing matched")
