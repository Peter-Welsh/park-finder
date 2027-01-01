# Park Finder

Find a park, nature area or dog park near you: search by ZIP code, by city, by your location, or by tapping the map.

**Live:** <https://park-finder-hgxz.onrender.com/>

A companion to [Church Finder](https://church-finder-w0cn.onrender.com/), built on [Overture Maps](https://overturemaps.org) data.

## What it does

- Search by ZIP code, city (for example `Tucson, AZ`), current location, map tap, or **Random**. **Reset** clears the search.
- Within 1, 3, 5, 10 or 25 miles (3 by default).
- Show any mix of parks, nature areas and dog parks, or only places with a playground.
- Distance is measured to the nearest edge of a park, so inside it reads "You're inside".
- Up to 50 numbered pins. Phones list 10 at a time with **Show more**.
- Each result has directions, and some have a checked website link.
- Light and dark themes, following the system unless overridden. The side panel can be hidden.
- A **Parks | Churches** switch carries the current search to Church Finder.
- Covers the 50 states, DC, Puerto Rico, the US Virgin Islands, Guam, the Northern Mariana Islands and American Samoa.

## How it works

A static site with no backend: `public/` plus precomputed JSON in `public/data/`.

| Path | Contents |
|---|---|
| `data/cells/<id>.json` | Park outlines, cut into 0.25-degree grid cells |
| `data/index.json` | Which cells exist |
| `data/zips/`, `data/cities/` | ZIP and city lookups |
| `data/links.json` | Checked website links |

A search loads the cells its circle reaches and joins the pieces of each park. The straight cuts at cell edges are ignored when measuring distance. `switch.js` is shared with Church Finder. The map is MapLibre GL JS 4.7.1 with OpenFreeMap tiles.

The current build has 216,746 places in 18,019 cell files: 256 MB raw, about 65 MB gzipped. The largest cell is 207 KB gzipped.

## Rebuilding the data

Needs Python 3 and `duckdb` (`pip install duckdb`). `overture.py` comes from Church Finder. From the project root:

```powershell
python fetch_parks_us.py        # slow download from Overture
python extract_parks_us.py      # cleans and writes the grid cells
python build_lookup.py C:\path\to\church-finder\public\data
```

`fetch_parks_us.py` reuses `parks_raw.parquet` if it exists. Delete it to download again. The Overture release (`2026-12-16.0`) is set in that script. Overture keeps releases for a limited time, so update it before a rebuild.

Cleaning rules:

- Private and residents-only areas are dropped.
- Playgrounds are not listed separately; they flag the park around them. A park with "Playground" in its name is flagged too.
- Unnamed areas under half an acre and customers-only dog parks are dropped.
- Nearby pieces with the same name are merged.

Website links are a separate step, run after `extract_parks_us.py`:

```powershell
python match_websites_us.py     # matches parks to Overture place listings
python check_links_us.py        # keeps the links that load; safe to stop and restart
```

A listing must look like a park, lie inside or within 150 m of the outline, and share the park's distinctive name words. Both scripts reuse their saved results. Delete `places_web.parquet` to download listings again, and `link_status.json` to recheck addresses.

## Running locally

```powershell
python -m http.server 8000 -d public
```

Open <http://localhost:8000>. Pushing to `main` redeploys the Render static site (publish directory `public`, no build command). "Use my location" needs HTTPS or `localhost`.

## Known limitations

- Parks can be missing, unnamed or wrongly included. Coverage varies by place.
- "Playground" reflects what is mapped. No label does not prove there is none.
- Directions aim at a point in or on the edge of the park, not necessarily an entrance.
- ZIP and city searches center on places listed there, taken from Church Finder's data. City search needs a two-letter state and does not correct spelling.
- Website links cover only some parks, can go stale and may point to the wrong park. Sites that refuse automated checks are left out.
- Map pins are not keyboard-focusable. The numbered buttons in the list are.

## Privacy

There are no accounts, cookies or analytics. A theme override is saved in the browser. The current search is written into the page address, with your own location rounded to about 1 km. The host sees requests for data files and any shared or reloaded address, which indicate the area searched. OpenFreeMap and jsDelivr see ordinary web requests, including your IP address.

## Testing

Checks so far have been syntax checks, small throwaway tests on trial data, and manual use. There is no automated test suite.

## Next steps

- Better website link coverage.
- Amenities such as restrooms. Trails were tried and set aside: unnamed paths cluttered the map.
- Park entrances for better directions.
- A cache lifetime for `/data/*`.

## Data and attribution

Park outlines come from Overture Maps' base theme (release `2026-12-16.0`), which includes data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) under the [ODbL](https://opendatacommons.org/licenses/odbl/). ZIP, city and website data come from Overture's places theme. See Overture's [attribution page](https://docs.overturemaps.org/attribution/).

Map tiles and style: [OpenFreeMap](https://openfreemap.org), © OpenMapTiles, data from OpenStreetMap. Map library: [MapLibre GL JS](https://maplibre.org) (BSD 3-Clause).
