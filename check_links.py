"""Open every website link in the app's data and keep only those that load.

  python check_links.py public/data/parks.geojson
Run it after add_websites.py. To get the removed links back, run add_websites.py again.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def check(url):
    """('dead' | 'unsure' | 'ok', reason)"""
    try:
        request = Request(url.split("#")[0].replace(" ", "%20"), headers={"User-Agent": "Mozilla/5.0 (ParkFinder link check)"})
        with urlopen(request, timeout=20) as response:
            end = urlsplit(response.geturl())
    except HTTPError as e:
        return ("dead" if e.code in (404, 410) else "unsure"), f"HTTP {e.code}"
    except Exception as e:                       # timeouts, certificate or connection trouble
        return "unsure", type(e).__name__
    start = urlsplit(url)
    if start.path.strip("/") and not end.path.strip("/") and not end.query:
        return "dead", "redirects to the homepage"
    if any(x in end.path.lower() for x in ("404", "notfound", "not-found", "pagenotfound")):
        return "dead", "redirects to a 'not found' page"
    return "ok", ""


if len(sys.argv) != 2:
    raise SystemExit("Usage: python check_links.py path/to/parks.geojson")
with open(sys.argv[1], encoding="utf-8") as f:
    data = json.load(f)
urls = sorted({x["properties"]["website"] for x in data["features"] if x["properties"].get("website")})
print(f"Checking {len(urls)} addresses...")
with ThreadPoolExecutor(8) as pool:
    results = dict(zip(urls, pool.map(check, urls)))

# Guards against wiping every link when the computer is offline.
if urls and not any(status == "ok" for status, _ in results.values()):
    raise SystemExit("No address loaded at all. Check your connection; nothing was changed.")

removed = 0
for feature in data["features"]:
    p = feature["properties"]
    if p.get("website") and results[p["website"]][0] != "ok":
        del p["website"]
        p.pop("website_label", None)
        removed += 1
with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump(data, f, separators=(",", ":"))

for status, heading in (("dead", "Removed, dead"), ("unsure", "Removed, could not be verified")):
    found = [(u, why) for u, (s, why) in results.items() if s == status]
    print(f"\n{heading}: {len(found)} addresses")
    for u, why in found:
        print(f"  {why:32} {u}")
print(f"\nLinks removed from {removed} parks")
