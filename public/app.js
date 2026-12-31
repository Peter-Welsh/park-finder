'use strict';

const $ = (id) => document.getElementById(id);
const MAX = 50;
const PHONE_LIST = 10;
const wide = matchMedia('(min-width: 801px)');   // same width as styles.css
let parks = [];
let center = null;
let map = null;
let markers = [];
let run = 0;                              // goes up with each search and Reset

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

const polygons = (g) => (g.type === 'Polygon' ? [g.coordinates] : g.coordinates);

// A straight line added where a park was cut at a grid cell's edge, not a real park boundary.
const isCut = (a, b) => (a[0] === b[0] && Number.isInteger(a[0] * 4)) || (a[1] === b[1] && Number.isInteger(a[1] * 4));

function inRing(x, y, ring) {
  let inside = false;
  for (let i = 1; i < ring.length; i++) {
    const [x1, y1] = ring[i - 1], [x2, y2] = ring[i];
    if ((y1 > y) !== (y2 > y) && x < ((x2 - x1) * (y - y1)) / (y2 - y1) + x1) inside = !inside;
  }
  return inside;
}

// Miles from a point to the nearest edge of a park; 0 inside it.
function milesTo(feature, point) {
  const { lat, lon } = point;
  const inside = polygons(feature.geometry).some(([outer, ...holes]) => inRing(lon, lat, outer) && !holes.some((h) => inRing(lon, lat, h)));
  return inside ? 0 : edgeMiles(feature, point);
}

function edgeMiles(feature, { lat, lon }) {
  const k = Math.cos((lat * Math.PI) / 180);
  let best = Infinity;
  for (const [outer, ...holes] of polygons(feature.geometry)) {
    for (const ring of [outer, ...holes]) {
      for (let i = 1; i < ring.length; i++) {
        if (isCut(ring[i - 1], ring[i])) continue;
        const ax = (ring[i - 1][0] - lon) * k, ay = ring[i - 1][1] - lat;
        const dx = (ring[i][0] - lon) * k - ax, dy = ring[i][1] - lat - ay;
        const t = Math.max(0, Math.min(1, -(ax * dx + ay * dy) / (dx * dx + dy * dy || 1)));
        best = Math.min(best, Math.hypot(ax + t * dx, ay + t * dy));
      }
    }
  }
  return best * 69;
}

// A point inside the park, for the pin and directions. Cuts the largest piece with horizontal lines
// and keeps the midpoint, among the stretches inside it, that is farthest from any edge.
const spots = new WeakMap();
function middle(feature) {
  if (spots.has(feature)) return spots.get(feature);
  const size = (poly) => Math.abs(poly[0].reduce((s, p, i, r) => (i ? s + r[i - 1][0] * p[1] - p[0] * r[i - 1][1] : s), 0));
  const poly = polygons(feature.geometry).reduce((a, b) => (size(b) > size(a) ? b : a));
  const ys = poly[0].map((p) => p[1]);
  const low = Math.min(...ys), high = Math.max(...ys);
  const only = { geometry: { type: 'Polygon', coordinates: poly } };
  let best = poly[0][0], room = -1;
  for (let n = 0; n < 25; n++) {
    const y = low + ((high - low) * (n + 0.5)) / 25;
    const xs = [];
    for (const ring of poly) {
      for (let i = 1; i < ring.length; i++) {
        const [x1, y1] = ring[i - 1], [x2, y2] = ring[i];
        if ((y1 > y) !== (y2 > y)) xs.push(((x2 - x1) * (y - y1)) / (y2 - y1) + x1);
      }
    }
    xs.sort((a, b) => a - b);
    for (let i = 1; i < xs.length; i += 2) {
      const x = (xs[i - 1] + xs[i]) / 2;
      const clear = edgeMiles(only, { lat: y, lon: x });
      if (clear > room) { room = clear; best = [x, y]; }
    }
  }
  spots.set(feature, best);
  return best;
}

// Where to pin a result. The park's usual spot, unless that is much farther away than the park
// itself (a large or scattered park): then the part of the park nearest to the search.
function spotFor({ feature, miles }) {
  const usual = middle(feature);
  const k = Math.cos((center.lat * Math.PI) / 180);
  const away = 69 * Math.hypot((usual[0] - center.lon) * k, usual[1] - center.lat);
  if (away <= miles + 0.3) return { at: usual, to: usual };
  if (miles === 0) return { at: [center.lon, center.lat], to: usual, beside: true };
  let best = Infinity, near = usual;
  for (const poly of polygons(feature.geometry)) {
    for (const ring of poly) {
      for (let i = 1; i < ring.length; i++) {
        if (isCut(ring[i - 1], ring[i])) continue;
        const ax = (ring[i - 1][0] - center.lon) * k, ay = ring[i - 1][1] - center.lat;
        const dx = (ring[i][0] - center.lon) * k - ax, dy = ring[i][1] - center.lat - ay;
        const t = Math.max(0, Math.min(1, -(ax * dx + ay * dy) / (dx * dx + dy * dy || 1)));
        const x = ax + t * dx, y = ay + t * dy, d = Math.hypot(x, y);
        if (d < best) { best = d; near = [center.lon + x / k, center.lat + y]; }
      }
    }
  }
  // Step a little past the edge so the pin sits on the green.
  const step = 1 + 0.0004 / (best || 1);
  const inward = [center.lon + (near[0] - center.lon) * step, center.lat + (near[1] - center.lat) * step];
  const at = milesTo(feature, { lon: inward[0], lat: inward[1] }) === 0 ? inward : near;
  return { at, to: at };
}

function card(r, i) {
  const { name, type, has_playground: play, acres } = r.feature.properties;
  const { at: [lon, lat], to } = spotFor(r);
  const li = el('li', 'card');
  const pin = el('button', 'pin', String(i + 1));
  pin.type = 'button';
  pin.setAttribute('aria-label', `Show ${name} on the map`);
  const badges = el('div');
  badges.append(el('span', 'badge', { dog_park: 'Dog park', nature: 'Nature area' }[type] || 'Park'));
  if (play) badges.append(el('span', 'badge', 'Playground'));
  const where = r.miles === 0 ? "You're inside" : `${r.miles.toFixed(1)} mi`;
  const links = el('div', 'links');
  const go = el('a', null, 'Directions');
  go.href = `https://www.google.com/maps/dir/?api=1&destination=${to[1]},${to[0]}`;
  go.target = '_blank';
  go.rel = 'noopener noreferrer';
  links.append(go);
  const { website, website_label: wording } = r.feature.properties;
  if (website && /^https?:\/\//i.test(website)) {
    const site = el('a', null, wording || 'Website');
    site.href = website;
    site.target = '_blank';
    site.rel = 'noopener noreferrer';
    links.append(site);
  }
  const body = el('div', 'body');
  body.append(el('h3', null, name), badges, el('span', 'addr', nearTown(lat, lon)), el('span', 'addr', `${where}, ${acres.toLocaleString('en-US', { maximumFractionDigits: acres < 10 ? 1 : 0 })} acres`), links);
  li.append(pin, body);
  // A click on the card selects it and shows it on the map. The number button's click arrives here
  // too, and also zooms in. Links just open.
  li.addEventListener('click', (e) => {
    if (e.target.closest('a')) return;
    shadeCard(i);
    showOnMap(i, pin.contains(e.target));
  });
  return li;
}

// Adds cards up to `count`; the rest wait behind a "Show more" button.
function drawCards(shown, count) {
  const list = $('list');
  list.querySelector('.more')?.remove();
  const have = list.children.length;
  list.append(...shown.slice(have, count).map((r, k) => card(r, have + k)));
  const drawn = list.children.length;
  if (drawn >= shown.length) return;
  const li = el('li', 'more');
  const btn = el('button', 'secondary', `Show ${Math.min(PHONE_LIST, shown.length - drawn)} more`);
  btn.type = 'button';
  btn.addEventListener('click', () => {
    drawCards(shown, drawn + PHONE_LIST);
    list.children[drawn].querySelector('.pin').focus({ preventScroll: true });
  });
  li.append(btn);
  list.append(li);
}

// Back to how the page looks on first load.
const LOWER_48 = [[-124.8, 24.4], [-66.9, 49.4]];

function filter() {
  const types = new Set([...document.querySelectorAll('input[name="type"]:checked')].map((box) => box.value));
  const play = $('play').checked;
  return (f) => types.has(f.properties.type) && (!play || f.properties.has_playground);
}

function reset() {
  history.replaceState(null, '', location.pathname);
  run++;                                  // ignore a location request still in progress
  center = null;
  $('search').reset();
  document.querySelector('.app').classList.remove('searched');
  $('status').replaceChildren();
  $('list').replaceChildren();
  markers.forEach((m) => m.remove());
  markers = [];
  parks = [];                             // takes the green areas off the map
  if (!map) return;
  map.getSource('parks')?.setData(shapes());
  map.resize();
  map.fitBounds(LOWER_48, { padding: 20, bearing: 0, pitch: 0 });
}

// Shade the card for a clicked pin and bring it into view. Only where the list sits beside the
// map: on a phone, scrolling to the card would take the map off the screen.
function highlightCard(i) {
  if (!wide.matches || document.querySelector('.app').classList.contains('collapsed')) return;
  shadeCard(i)?.scrollIntoView({ block: 'nearest' });
}

// Opens a result's bubble and brings it into view. markers[0] is the search point.
function showOnMap(i, zoomIn) {
  const marker = markers[i + 1];
  if (!map || !marker) return;
  markers.forEach((m, n) => {
    if (m.getPopup() && m.getPopup().isOpen() !== (n === i + 1)) m.togglePopup();
  });
  // Sit the pin below the middle, leaving room for the bubble above it.
  const view = { center: marker.getLngLat(), offset: [0, 70] };
  if (zoomIn) view.zoom = 15;
  map.easeTo(view);
  $('map').scrollIntoView({ block: 'nearest' });
}

// Shades one card, clears the rest, and returns it.
function shadeCard(i) {
  const cards = $('list').querySelectorAll('.card');
  cards.forEach((c, n) => c.classList.toggle('on', n === i));
  return cards[i];
}

// Offsets to try, in pixels: the true spot first, then two rings around it.
const NUDGES = [[0, 0]];
for (const [radius, count] of [[30, 6], [60, 12]]) {
  for (let n = 0; n < count; n++) {
    const angle = (2 * Math.PI * n) / count;
    NUDGES.push([Math.round(radius * Math.cos(angle)), Math.round(radius * Math.sin(angle))]);
  }
}

// Nudge pins so they don't cover each other or the search marker, nearest first. In a crowd with
// no free place, a pin stays on its true spot, under the nearer ones.
// `zoom` is the level to space them for, if the map is about to move there.
function spreadPins(zoom) {
  if (!map || !markers.length) return;
  const [search, ...pins] = markers;
  const scale = typeof zoom === 'number' ? 2 ** (zoom - map.getZoom()) : 1;
  const project = (marker) => {
    const { x, y } = map.project(marker.getLngLat());
    return { x: x * scale, y: y * scale };
  };
  const home = project(search);
  const taken = [{ x: home.x, y: home.y - 26 }, { x: home.x, y: home.y - 6 }];
  for (const pin of pins) {
    const p = project(pin);
    const free = ([dx, dy]) => taken.every((t) => Math.hypot(p.x + dx - t.x, p.y + dy - t.y) >= 26);
    const nudge = NUDGES.find(free) || [0, 0];
    taken.push({ x: p.x + nudge[0], y: p.y + nudge[1] });
    pin.setOffset(nudge);
  }
}

// `pan` is true for a moved marker: the map centres on it and keeps its zoom.
function render(pan) {
  if (!center) return;
  const passes = filter(), radius = Number($('rad').value);
  const found = parks
    .filter(passes)
    .map((feature) => ({ feature, miles: milesTo(feature, center) }))
    .filter((r) => r.miles <= radius)
    .sort((a, b) => a.miles - b.miles);
  const shown = found.slice(0, MAX);
  const town = nearTown(center.lat, center.lon);
  $('status').replaceChildren(el('h2', null, found.length
    ? `${found.length} ${found.length === 1 ? 'place' : 'places'} within ${radius} mi`
    : 'No matches here. Try a wider distance or fewer filters.'));
  if (town) $('status').append(el('p', null, town));
  if (!wide.matches && shown.length > PHONE_LIST) {
    $('status').append(el('p', null, `Tap a pin or “Show more” to see the rest of the ${shown.length} on the map.`));
  } else if (found.length > MAX) {
    $('status').append(el('p', null, `Showing the nearest ${MAX}.`));
  }
  $('list').replaceChildren();
  drawCards(shown, wide.matches ? shown.length : PHONE_LIST);
  markers.forEach((m) => m.remove());
  markers = [];
  if (!map) return;
  const spot = [center.lon, center.lat];
  const bounds = new maplibregl.LngLatBounds(spot, spot);
  markers.push(new maplibregl.Marker({ color: '#12202F', className: 'search-marker' }).setLngLat(spot).addTo(map));
  shown.forEach((r, i) => {
    const { at } = spotFor(r);
    const node = el('div', 'pin', String(i + 1));
    node.title = r.feature.properties.name;
    node.style.zIndex = shown.length - i;   // nearest on top
    node.addEventListener('click', () => highlightCard(i));
    const popup = new maplibregl.Popup({ offset: 20, maxWidth: '300px', className: 'place-popup' }).setDOMContent(card(r, i).querySelector('.body'));
    markers.push(new maplibregl.Marker({ element: node }).setLngLat(at).setPopup(popup).addTo(map));
    bounds.extend(at);
  });
  if (pan === true) {                     // change events also land here, with an event object
    spreadPins();
    map.easeTo({ center: spot });
    return;
  }
  const view = { padding: 50, maxZoom: 14 };
  spreadPins(map.cameraForBounds(bounds, view)?.zoom);
  map.fitBounds(bounds, view);
}

async function searchAt(lat, lon, pan, typed, mine) {
  const asked = ++run;
  if (!index) return;
  center = { lat, lon, mine };
  if (!typed) $('zip').value = '';
  document.querySelector('.app').classList.add('searched');
  if (map) map.resize();
  $('status').replaceChildren(el('p', null, 'Searching…'));
  try {
    const found = await loadAround(center, Number($('rad').value));
    await Promise.all([townsReady, loadAddresses(center, Number($('rad').value))]);
    if (asked !== run) return;            // a newer search or Reset took over
    parks = found;
    map?.getSource('parks')?.setData(shapes());
    render(pan);
    saveUrl();
  } catch {
    if (asked !== run) return;
    $('list').replaceChildren();
    markers.forEach((m) => m.remove());
    markers = [];
    $('status').replaceChildren(el('p', null, 'Could not load the park data. Try again.'));
  }
}

/* ---------- Theme: follows the system until the button picks light or dark ---------- */

const systemDark = matchMedia('(prefers-color-scheme: dark)');
const THEMES = { auto: ['\u25D0', 'Auto'], light: ['\u2600', 'Light'], dark: ['\u263E', 'Dark'] };
let theme = 'auto';
try { theme = localStorage.getItem('theme') || 'auto'; } catch { /* storage is blocked */ }
if (!THEMES[theme]) theme = 'auto';

const isDark = () => theme === 'dark' || (theme === 'auto' && systemDark.matches);
const mapStyle = () => `https://tiles.openfreemap.org/styles/${isDark() ? 'dark' : 'liberty'}`;

function showTheme() {
  const [icon, label] = THEMES[theme];
  $('theme').textContent = icon;
  $('theme').title = `Theme: ${label}`;
  $('theme').setAttribute('aria-label', `Theme: ${label}. Change theme`);
  const mode = isDark() ? 'dark' : 'light';
  const changed = document.documentElement.dataset.mode !== mode;
  document.documentElement.dataset.mode = mode;
  if (changed && map) map.setStyle(mapStyle(), { diff: false });
}

$('theme').addEventListener('click', () => {
  const names = Object.keys(THEMES);
  theme = names[(names.indexOf(theme) + 1) % names.length];
  try {
    if (theme === 'auto') localStorage.removeItem('theme');
    else localStorage.setItem('theme', theme);
  } catch { /* the choice lasts for this visit only */ }
  showTheme();
});
systemDark.addEventListener('change', showTheme);
showTheme();

function startMap() {
  try {
    map = new maplibregl.Map({ container: 'map', style: mapStyle(), bounds: LOWER_48, fitBoundsOptions: { padding: 20 } });
  } catch {
    $('map').textContent = 'The map could not load. The list still works.';
    return;
  }
  map.addControl(new maplibregl.NavigationControl(), 'top-right');
  map.on('click', (e) => {
    if (e.originalEvent.target.closest('.maplibregl-marker')) return;   // a pin opens its details instead
    searchAt(e.lngLat.lat, e.lngLat.lng, center !== null);
  });
  map.on('zoomend', () => spreadPins());
  map.on('styleimagemissing', (e) => {   // quiet warnings about unused style icons
    if (!map.hasImage(e.id)) map.addImage(e.id, { width: 1, height: 1, data: new Uint8Array(4) });
  });
  map.on('style.load', () => {   // runs again after each change of map style
    map.addSource('parks', { type: 'geojson', data: shapes() });
    map.addLayer({ id: 'parks', type: 'fill', source: 'parks', paint: { 'fill-color': isDark() ? '#6FC46F' : '#2F6B2F', 'fill-opacity': 0.3, 'fill-antialias': false } });
  });
}

$('locate').addEventListener('click', () => {
  const fail = () => $('status').replaceChildren(el('p', null, "Couldn't get your location. Tap the map instead."));
  if (!navigator.geolocation) return fail();
  const asked = ++run;
  navigator.geolocation.getCurrentPosition(
    (p) => { if (asked === run) searchAt(p.coords.latitude, p.coords.longitude, false, false, true); },
    () => { if (asked === run) fail(); },
    { timeout: 10000 });
});
$('clear').addEventListener('click', reset);

// Hide the panel to give the map the whole screen, and bring it back.
function setPanel(hidden) {
  document.querySelector('.app').classList.toggle('collapsed', hidden);
  if (map) map.resize();
  $(hidden ? 'show-panel' : 'hide-panel').focus();
}
$('hide-panel').addEventListener('click', () => setPanel(true));
$('show-panel').addEventListener('click', () => setPanel(false));
// Search around a random park from a random grid cell. A few tries, in case the filters rule a cell out.
$('random').addEventListener('click', async () => {
  const asked = ++run;
  const passes = filter();
  for (let tries = 0; tries < 20 && index; tries++) {
    const id = index.cells[Math.floor(Math.random() * index.cells.length)];
    const features = await loadCell(id).catch(() => []);
    if (asked !== run) return;
    const pool = features.filter(passes);
    if (!pool.length) continue;
    const [lon, lat] = middle(pool[Math.floor(Math.random() * pool.length)]);
    return searchAt(lat, lon);
  }
});
document.querySelectorAll('input[type="checkbox"]').forEach((box) => box.addEventListener('change', () => render()));
// A new distance can need more grid cells.
$('rad').addEventListener('change', () => { if (center) searchAt(center.lat, center.lon, false, true, center.mine); });

/* ---------- Data: one file per 0.25-degree grid cell ---------- */

let index = null;                         // which cells exist
let links = {};                           // park id -> [address, wording], from check_links_us.py
const cache = new Map();                  // cell id -> promise of its features

function loadCell(id) {
  if (!cache.has(id)) {
    const request = fetch(`data/cells/${id}.json`)
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then((d) => d.features);
    request.catch(() => cache.delete(id));   // so that a later search tries again
    cache.set(id, request);
  }
  return cache.get(id);
}

// Every park in the cells the search circle reaches, with a park's pieces joined back together.
async function loadAround({ lat, lon }, radius) {
  const n = index.cellsPerDegree;
  const dLat = radius / 69, dLon = radius / (69 * Math.cos((lat * Math.PI) / 180));
  const wanted = [];
  for (let row = Math.floor((lat - dLat) * n); row <= Math.floor((lat + dLat) * n); row++) {
    for (let col = Math.floor((lon - dLon) * n); col <= Math.floor((lon + dLon) * n); col++) {
      const id = row * index.stride + col;
      if (index.set.has(id)) wanted.push(id);
    }
  }
  const byId = new Map();
  for (const feature of (await Promise.all(wanted.map(loadCell))).flat()) {
    const { id } = feature.properties;
    const have = byId.get(id);
    if (have) have.geometry.coordinates.push(...feature.geometry.coordinates);
    else byId.set(id, { ...feature, geometry: { type: 'MultiPolygon', coordinates: [...feature.geometry.coordinates] } });
  }
  const found = [...byId.values()];
  for (const f of found) addLink(f);
  return found;
}

function addLink(feature) {
  const link = links[feature.properties.id];
  if (link) Object.assign(feature.properties, { website: link[0], website_label: link[1] });
}

const shapes = () => ({ type: 'FeatureCollection', features: parks });

const linksReady = fetch('data/links.json').then((r) => (r.ok ? r.json() : {})).then((d) => { links = d; }).catch(() => {});
fetch('data/index.json')
  .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
  .then((d) => { index = { ...d, set: new Set(d.cells) }; if (window.maplibregl) startMap(); return linksReady.then(fromUrl); })
  .catch(() => $('status').replaceChildren(el('p', null, 'Could not load the park data. Reload to try again.')));

/* ---------- ZIP code and city search (lookup files made by build_lookup.py) ---------- */

const CITY_WORDS = { st: 'saint', ste: 'sainte', mt: 'mount', ft: 'fort' };
// The same rules as norm_city in Church Finder's extract.py.
const normCity = (name) => name.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
  .replace(/['\u2019\u2018`.]/g, '').replace(/[^a-z0-9]+/g, ' ').trim()
  .split(' ').map((w) => CITY_WORDS[w] || w).join(' ');

function say(text) {
  $('status').replaceChildren(el('p', null, text));
}

async function getJson(path) {
  const response = await fetch(path);
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(response.status);
  return response.json();
}

// Drop the previous results, so a failed lookup doesn't leave them looking like the answer.
function clearResults() {
  $('list').replaceChildren();
  markers.forEach((m) => m.remove());
  markers = [];
}

function choose(cities) {
  const list = el('ul', 'choices');
  for (const [name, state, lat, lon] of cities.sort((a, b) => b[4] - a[4]).slice(0, 8)) {
    const button = el('button', 'choice', `${name}, ${state}`);
    button.type = 'button';
    button.addEventListener('click', () => {
      $('zip').value = `${name}, ${state}`;
      searchAt(lat, lon, false, true);
    });
    const item = el('li');
    item.append(button);
    list.append(item);
  }
  $('status').replaceChildren(el('p', null, 'Which one do you mean?'), list);
}

$('search').addEventListener('submit', async (e) => {
  e.preventDefault();
  const text = $('zip').value.trim();
  if (!text) return say('Enter a ZIP code or a city.');
  const asked = ++run;
  clearResults();
  say('Searching…');
  try {
    if (/^\d{5}(-\d{4})?$/.test(text)) {
      const zips = await getJson(`data/zips/${text[0]}.json`);
      if (asked !== run) return;
      const spot = zips?.[text.slice(0, 5)];
      return spot ? searchAt(spot[0], spot[1], false, true) : say("We couldn't find that ZIP code. Try a city, or tap the map.");
    }
    const [, city, state] = text.match(/^(.*?)(?:,\s*([a-z]{2}))?$/i);
    const key = normCity(city);
    const file = key && await getJson(`data/cities/${/^[a-z]/.test(key) ? key[0] : '_'}.json`);
    if (asked !== run) return;
    const found = (file ? file.rows : []).filter((r) => r[5] === key && (!state || r[1] === state.toUpperCase()));
    if (!found.length) return say("We couldn't find that city. Use a form like “Tucson, AZ”, or tap the map.");
    return found.length === 1 ? searchAt(found[0][2], found[0][3], false, true) : choose(found);
  } catch {
    if (asked === run) say('Could not load the search data. Try again.');
  }
});

/* ---------- The search in the address bar, for sharing and for switching apps ---------- */

// A person's own location is rounded to about 1 km before it goes into the address.
function saveUrl() {
  const text = $('zip').value.trim();
  const places = center.mine ? 2 : 4;
  const q = new URLSearchParams(/^\d{5}$/.test(text) ? { zip: text } : { lat: center.lat.toFixed(places), lon: center.lon.toFixed(places) });
  if (text && !q.has('zip')) q.set('label', text);
  q.set('r', $('rad').value);
  history.replaceState(null, '', `?${q}`);
}

function fromUrl() {
  const q = new URLSearchParams(location.search);
  if ([...$('rad').options].some((o) => o.value === q.get('r'))) $('rad').value = q.get('r');
  const lat = parseFloat(q.get('lat')), lon = parseFloat(q.get('lon'));
  if (Math.abs(lat) <= 90 && Math.abs(lon) <= 180) {
    const label = (q.get('label') || '').slice(0, 60);
    $('zip').value = label;
    searchAt(lat, lon, false, Boolean(label));
  } else if (/^\d{5}$/.test(q.get('zip') || '')) {
    $('zip').value = q.get('zip');
    $('search').requestSubmit();
  }
}

/* ---------- Nearest town, since park outlines carry no address ---------- */

const towns = new Map();                  // grid square -> city rows [name, state, lat, lon, ...]
const square = (lat, lon) => `${Math.floor(lat * 4)},${Math.floor(lon * 4)}`;
const townsReady = Promise.all([...'abcdefghijklmnopqrstuvwxyz_'].map((letter) =>
  fetch(`data/cities/${letter}.json`).then((r) => (r.ok ? r.json() : null)).then((d) => {
    for (const row of d ? d.rows : []) {
      const key = square(row[2], row[3]);
      if (!towns.has(key)) towns.set(key, []);
      towns.get(key).push(row);
    }
  }).catch(() => {})));                   // without the file, results just go unnamed

const addresses = new Map();              // map cell -> rows [lat, lon, city, state, zip]

async function loadAddresses({ lat, lon }, radius) {
  const dLat = (radius + 3) / 69, dLon = (radius + 3) / (69 * Math.cos((lat * Math.PI) / 180));
  const wanted = [];
  for (let row = Math.floor((lat - dLat) * 4); row <= Math.floor((lat + dLat) * 4); row++) {
    for (let col = Math.floor((lon - dLon) * 4); col <= Math.floor((lon + dLon) * 4); col++) {
      const id = row * 10000 + col;
      if (addresses.has(id)) continue;
      wanted.push(fetch(`data/near/${id}.json`).then((r) => (r.ok ? r.json() : []))
        .then((rows) => { addresses.set(id, rows); }).catch(() => {}));
    }
  }
  await Promise.all(wanted);
}

// "City, ST 12345" from the closest listed address within 3 miles. Failing that, "Near Town, ST"
// for the closest town within about 30 miles, or "" if there is none.
function nearTown(lat, lon) {
  const k = Math.cos((lat * Math.PI) / 180);
  let close = 3, address = '';
  for (let dy = -1; dy <= 1; dy++) {
    for (let dx = -1; dx <= 1; dx++) {
      const id = Math.floor(lat * 4 + dy) * 10000 + Math.floor(lon * 4 + dx);
      for (const [y, x, city, state, zip] of addresses.get(id) || []) {
        const miles = 69 * Math.hypot((x - lon) * k, y - lat);
        if (miles < close) { close = miles; address = `${city}, ${state} ${zip}`; }
      }
    }
  }
  if (address) return address;
  let best = 30, name = '';
  for (let dy = -2; dy <= 2; dy++) {
    for (let dx = -3; dx <= 3; dx++) {
      for (const [town, state, y, x] of towns.get(square(lat + dy / 4, lon + dx / 4)) || []) {
        const miles = 69 * Math.hypot((x - lon) * k, y - lat);
        if (miles < best) { best = miles; name = `Near ${town}, ${state}`; }
      }
    }
  }
  return name;
}
