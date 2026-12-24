"""Add links from websites_trial.csv to the app's Johnson County parks.

  python add_websites.py public/data/parks.geojson
Safe to run again. Rerun it after add_to_app.py adds Johnson County again.
"""
import csv
import json
import re
import sys
from collections import Counter
from urllib.parse import urlsplit

W, E, S, N = -95.06, -94.60, 38.73, 39.06
# Directory sites, and links found to be wrong in the trial.
REJECT = ("cityseekr.com", "mapquest.com", "local.yahoo.com", "mytopo.com", "recreationparks.net",
          "placeweb.site", "kansastravel.org", "mohawkflooring.com", "redondo.org", "watertowerpark.com")
NOT_A_PARK_PAGE = ("contact-us", "participating-neighborhoods")
PARKS_LIST = re.compile(r"(list-of-city-parks|parksname\.html|/parks)/?$", re.I)


def label(url):
    """The link's wording, or None to leave it out."""
    u = urlsplit(url)
    host = u.netloc.lower().removeprefix("www.")
    if u.scheme not in ("http", "https") or any(host == r or host.endswith("." + r) for r in REJECT):
        return None
    if (not u.path.strip("/") and not u.query) or any(x in u.path.lower() for x in NOT_A_PARK_PAGE):
        return None                                   # a bare homepage or an unrelated page
    return "City parks page" if PARKS_LIST.search(u.path) else "Website"


if len(sys.argv) != 2:
    raise SystemExit("Usage: python add_websites.py path/to/parks.geojson")
with open("websites_trial.csv", encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))
with open(sys.argv[1], encoding="utf-8") as f:
    data = json.load(f)


def in_area(feature):
    c = feature["geometry"]["coordinates"]
    while isinstance(c[0], list):
        c = c[0]
    return W <= c[0] <= E and S <= c[1] <= N


area = [x for x in data["features"] if in_area(x)]
names = Counter(x["properties"]["name"] for x in area)
links = {r["park"]: r["website"] for r in rows if label(r["website"])}
added, shared_name = Counter(), 0
for feature in area:
    p = feature["properties"]
    p.pop("website", None)
    p.pop("website_label", None)
    url = links.get(p["name"])
    if not url:
        continue
    if names[p["name"]] > 1:          # the report can't say which of the two it meant
        shared_name += 1
        continue
    p["website"], p["website_label"] = url, label(url)
    added[p["website_label"]] += 1

with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump(data, f, separators=(",", ":"))
print("Added:", dict(added), f"| skipped for a repeated name: {shared_name}")
