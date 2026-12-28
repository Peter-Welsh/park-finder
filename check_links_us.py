"""Keep only the links that load, and write public/data/links.json.

  python check_links_us.py        (after match_websites_us.py)
Safe to stop and restart: results are remembered in link_status.json.
"""
import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def check(url):
    try:
        request = Request(url.split("#")[0].replace(" ", "%20"), headers={"User-Agent": "Mozilla/5.0 (ParkFinder link check)"})
        with urlopen(request, timeout=15) as response:
            end = urlsplit(response.geturl())
    except Exception:
        return False                       # not found, refused, timed out: leave it out
    if urlsplit(url).path.strip("/") and not end.path.strip("/") and not end.query:
        return False                       # redirected to the homepage
    return not any(x in end.path.lower() for x in ("404", "notfound", "not-found"))


def write(path, data):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
    os.replace(path + ".tmp", path)


with open("links_found.json", encoding="utf-8") as f:
    found = json.load(f)
status = {}
if os.path.exists("link_status.json"):
    with open("link_status.json", encoding="utf-8") as f:
        status = json.load(f)

# Spread each site's addresses out, so no one server gets them all at once.
seen, order = Counter(), {}
for url in sorted({u for u, _ in found.values()} - status.keys()):
    host = urlsplit(url).netloc
    order[url] = (seen[host], host)
    seen[host] += 1
todo = sorted(order, key=order.get)
print(f"Checking {len(todo):,} addresses ({len(status):,} already done)...")
with ThreadPoolExecutor(12) as pool:
    jobs = {pool.submit(check, u): u for u in todo}
    for done, job in enumerate(as_completed(jobs), 1):
        status[jobs[job]] = job.result()
        if done % 200 == 0:
            write("link_status.json", status)
            print(f"  {done:,} of {len(todo):,}", flush=True)
write("link_status.json", status)

if found and not any(status.values()):
    raise SystemExit("No address loaded. Check your connection, delete link_status.json and run again.")
links = {pid: v for pid, v in found.items() if status[v[0]]}
write("public/data/links.json", links)
print(f"Wrote links for {len(links):,} of {len(found):,} matched parks to public/data/links.json")
