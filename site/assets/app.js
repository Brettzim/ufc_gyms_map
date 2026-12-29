// MMA Gym Atlas — map + panel. No build step: plain ES modules.
import * as maplibregl from "../vendor/maplibre-gl/maplibre-gl.mjs";
import { fillAd } from "./ads.js";

// OpenFreeMap: free vector tiles from OpenStreetMap, commercial use allowed. Recoloured in restyleBasemap().
const STYLE_URL = "https://tiles.openfreemap.org/styles/dark";
const REPO_URL = "https://github.com/Brettzim/ufc_gyms_map";
const HOME = { center: [-38, 26] };
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
const mobileQuery = matchMedia("(max-width: 859px)");
// Where the panel ad goes: pinned above the footer on tall desktop screens, else at the end of the list.
const inlineAdQuery = matchMedia("(max-width: 859px), (max-height: 799px)");
const isMobile = () => mobileQuery.matches;
// The map opens on the whole globe across 80% of the free map space (a phone's width, or the
// shorter side of the area beside the desktop panel), and can't zoom out past that. On a phone in
// landscape the globe is kept within the height above the sheet. Zoom 1.3 draws a 344px globe.
function globeDiameter() {
  if (isMobile()) return Math.min(innerWidth * 0.8, (innerHeight - 220) * 0.95);
  const pad = mapPadding();
  return 0.8 * Math.min(innerWidth - pad.left - pad.right, innerHeight - pad.top - pad.bottom);
}
const minZoom = () => 1.3 + Math.log2(Math.max(120, globeDiameter()) / 344);
// MapLibre's globe grows by 1/cos(latitude) at the same zoom (the limit above is in equator terms),
// so the home view, centred further north, needs a lower zoom for the same globe size.
const homeZoom = () => minZoom() + Math.log2(Math.cos((HOME.center[1] * Math.PI) / 180));
// setMinZoom raises a lower zoom to the new limit as a plain number; jumpTo then puts it back,
// applying the limit by globe size instead, so the globe doesn't jump when the limit changes.
function refitMinZoom() {
  if (!map) return;
  const z = map.getZoom();
  map.setMinZoom(minZoom());
  map.jumpTo({ zoom: z });
}

// On phones, outside links (UFC.com, Tapology, Google Maps, corrections) open in the same tab, so the
// browser's Back button returns to the map in every browser: Chrome gives a new tab no history to go
// back to. The selected gym and fighter are in the page address, so Back lands on the same card.
// Desktop keeps new tabs. Long-press "Open in new tab" still works on phones.
document.addEventListener("click", (e) => {
  const a = e.target.closest?.('a[target="_blank"]');
  if (a && isMobile() && !(e.metaKey || e.ctrlKey || e.shiftKey)) a.removeAttribute("target");
}, true);
const finePointer = matchMedia("(hover: hover) and (pointer: fine)").matches;

const $ = (sel, el = document) => el.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const flag = (cc) => (cc && cc.length === 2 ? String.fromCodePoint(...[...cc.toUpperCase()].map((c) => 0x1f1a5 + c.charCodeAt(0))) : "");
const fmtDate = (iso, opts = { month: "short", day: "numeric", year: "numeric" }) =>
  iso ? new Date(iso.length === 7 ? iso + "-01T12:00:00Z" : iso.slice(0, 10) + "T12:00:00Z").toLocaleDateString("en-US", opts) : "";
const norm = (s) => String(s || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();
const CROWN = `<svg class="crown" viewBox="0 0 24 24" aria-label="Champion"><path fill="currentColor" d="m3 7 4.5 4L12 4l4.5 7L21 7l-2 12H5L3 7Z"/></svg>`;
const PIN = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21Z"/><circle cx="12" cy="9.5" r="2.5"/></svg>`;
const BACK = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 18l-6-6 6-6"/></svg>`;

const state = { atlas: null, division: "all", tab: "gyms", query: "", gym: null, fighter: null, month: null };
const idx = { ranks: {}, p4p: {}, divName: {}, gymFighters: {} };
let map, pulse, spinning = false;
// Past months (site/data/history: the map at the first update of each month), picked with the
// clock button and loaded on demand. state.month is "YYYY-MM", or null for the live map.
const hist = { index: null, months: {}, pending: {}, gym: null };
const histSnap = () => (state.month && hist.months[state.month]) || null;
const historyOn = () => Boolean(histSnap()) && !state.gym && !state.fighter && !state.query;
const monthLabel = (m) => `${m.slice(5, 7)}/${m.slice(0, 4)}`;

// ═══════════════════════════════════════════════════════════════════════════
// Data
// ═══════════════════════════════════════════════════════════════════════════

function indexAtlas(a) {
  for (const d of a.divisions) {
    idx.divName[d.id] = d.name;
    for (const r of d.ranks) (idx.ranks[r.f] ||= []).push({ div: d.id, r: r.r, t: r.t, m: r.m });
  }
  for (const p of a.p4p) for (const r of p.ranks) idx.p4p[r.f] = { label: p.id === "womens-p4p" ? "W P4P" : "P4P", r: r.r };
  for (const [fid, f] of Object.entries(a.fighters)) if (f.gym) (idx.gymFighters[f.gym] ||= []).push(fid);
}

const rankVal = (r) => (r === "C" ? 0 : r === "IC" ? 0.5 : +r);
const bestRank = (fid) => (idx.ranks[fid] || []).reduce((b, x) => (rankVal(x.r) < rankVal(b.r) ? x : b), { r: "99" });
const inDivision = (fid) => state.division === "all" || (idx.ranks[fid] || []).some((x) => x.div === state.division);
const isChamp = (fid) => (idx.ranks[fid] || []).some((x) => x.r === "C" && (state.division === "all" || x.div === state.division));

function gymSummaries() {
  if (historyOn()) return monthGyms(histSnap());
  const out = [];
  for (const [gid, g] of Object.entries(state.atlas.gyms)) {
    const fids = (idx.gymFighters[gid] || []).filter(inDivision);
    if (!fids.length) continue;
    out.push({ id: gid, ...g, fids, count: fids.length, champs: fids.filter(isChamp).length });
  }
  return out.sort((a, b) => b.count - a.count || b.champs - a.champs || a.name.localeCompare(b.name));
}

// A saved month's gyms, in the same shape as gymSummaries().
function monthGyms(snap) {
  const inDiv = (fid) => state.division === "all" || (snap.fighters[fid]?.d || []).some(([d]) => d === state.division);
  const champ = (fid) => (snap.fighters[fid]?.d || []).some(([d, r]) => r === "C" && (state.division === "all" || d === state.division));
  const out = [];
  for (const [gid, g] of Object.entries(snap.gyms)) {
    const fids = g.f.filter(inDiv);
    if (fids.length) out.push({ id: gid, ...g, fids, count: fids.length, champs: fids.filter(champ).length });
  }
  return out.sort((a, b) => b.count - a.count || b.champs - a.champs || a.name.localeCompare(b.name));
}

// ── Map markers ───────────────────────────────────────────────────────────
// Every gym keeps a marker of its own at every zoom level, at its true position: nothing is ever
// swapped for a bigger aggregate marker, and nothing is drawn around markers that overlap. A tap on a
// marker that stands clear of the others opens that gym; a tap on one that overlaps others zooms in
// until its cluster's markers have separated and are named (zoomIntoCluster).
const CLUSTER_M = 30000;             // gyms this close, chained, are one cluster (the same city/metro)
const CLUSTER_GAP_PX = 6;            // markers have separated once this much map shows between them
const MIN_STEP = Math.log2(1.3);     // a tap on a cluster zooms in at least 30%
const NAMES_ZOOM = 4.5;              // from here on gyms show their names
const DOT_RADIUS = [[1, 9], [3, 11], [6, 13.5], [12, 17], [30, 23]];   // ranked fighters → marker radius, px
const DOT_STROKE = 1.2, DOT_STROKE_CHAMP = 2.4;
const SPREAD_M = 300;             // gyms pinned to the same spot are fanned out this far
let gymPoints = [];

function buildGymPoints() {
  const gyms = gymSummaries().map((g) => ({ ...g, x: g.lon, y: g.lat }));
  // Several gyms pinned to the same spot (often a city centre): spread them on a small ring.
  const done = new Set();
  for (const g of gyms) {
    if (done.has(g.id)) continue;
    const same = gyms.filter((h) => !done.has(h.id) && metres(g, h) < 80);
    same.forEach((h, k) => {
      done.add(h.id);
      if (same.length < 2) return;
      const a = (2 * Math.PI * k) / same.length;
      h.y = g.lat + (SPREAD_M * Math.cos(a)) / 111320;
      h.x = g.lon + (SPREAD_M * Math.sin(a)) / (111320 * Math.cos((g.lat * Math.PI) / 180));
    });
  }
  gymPoints = gyms; // biggest first (gymSummaries sorts them)
  // The zoom at which each marker is clear of every other marker.
  for (const g of gyms) g.clearZoom = Math.max(0, ...gyms.filter((h) => h !== g).map((h) => clearZoom(g, h)));
  // Clusters depend on real distance only, never on zoom. A lone gym is a cluster of one.
  const left = new Set(gyms);
  for (const g of gyms) {
    if (!left.delete(g)) continue;
    const cluster = [g];
    for (const a of cluster) for (const b of left) {
      if (metres({ lat: a.y, lon: a.x }, { lat: b.y, lon: b.x }) <= CLUSTER_M) { left.delete(b); cluster.push(b); }
    }
    for (const m of cluster) m.cluster = cluster;
  }
}

function metres(a, b) {
  const r = Math.PI / 180, dLat = (b.lat - a.lat) * r, dLon = (b.lon - a.lon) * r;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dLon / 2) ** 2;
  return 2 * 6371008 * Math.asin(Math.min(1, Math.sqrt(h)));
}

// A marker's radius on screen, outline included (the same numbers the gym-dot layer draws with).
function dotRadius(g) {
  const s = DOT_RADIUS, i = Math.max(1, s.findIndex(([n]) => g.count <= n));
  const [n0, r0] = s[i - 1], [n1, r1] = s[i];
  const r = g.count >= s.at(-1)[0] ? s.at(-1)[1] : r0 + ((r1 - r0) * (g.count - n0)) / (n1 - n0);
  return r + (g.champs ? DOT_STROKE_CHAMP : DOT_STROKE);
}
// Metres per pixel at zoom 0 (the world is 512px wide), and the zoom at which two markers separate.
const zoom0Metres = (lat) => (2 * Math.PI * 6371008 * Math.cos((lat * Math.PI) / 180)) / 512;
const clearZoom = (a, b) =>
  Math.log2(((dotRadius(a) + dotRadius(b) + CLUSTER_GAP_PX) * zoom0Metres(a.y)) / Math.max(1, metres({ lat: a.y, lon: a.x }, { lat: b.y, lon: b.x })));

// Whether another marker overlaps this one on screen, as drawn right now.
function overlapsOthers(g) {
  const at = map.project([g.x, g.y]), r = dotRadius(g);
  return gymPoints.some((h) => {
    if (h === g) return false;
    const p = map.project([h.x, h.y]);
    return Math.hypot(p.x - at.x, p.y - at.y) < r + dotRadius(h) && facesUs([h.x, h.y]);
  });
}

// One feature for every gym, always. Smallest gyms first so the biggest (and champions) draw on top.
function gymGeoJSON() {
  return {
    type: "FeatureCollection",
    features: [...gymPoints].reverse().map((g) => ({
      type: "Feature",
      id: hashId(g.id),
      properties: { id: g.id, name: g.name, city: g.city, count: g.count, champs: g.champs },
      geometry: { type: "Point", coordinates: [g.x, g.y] },
    })),
  };
}

// Where a gym's marker is drawn (fanned out if it shares its spot with other gyms).
function gymPos(gid) {
  const p = gymPoints.find((x) => x.id === gid);
  const g = state.atlas.gyms[gid];
  return p ? [p.x, p.y] : [g.lon, g.lat];
}

// The zoom at which a gym's own marker is clear of all the others (at least `from`).
function soloZoom(gid, from) {
  const p = gymPoints.find((x) => x.id === gid);
  return Math.max(from, p ? p.clearZoom + 0.25 : from);
}
const hashId = (s) => [...s].reduce((h, c) => (Math.imul(31, h) + c.charCodeAt(0)) | 0, 7) >>> 0;

// ═══════════════════════════════════════════════════════════════════════════
// Map
// ═══════════════════════════════════════════════════════════════════════════

const GLIDE = 2.5;
const ZOOM_GLIDE = 1;

function createMap() {
  map = new maplibregl.Map({
    container: "map",
    style: STYLE_URL,
    center: HOME.center,
    zoom: homeZoom(),
    minZoom: minZoom(),
    maxZoom: 17,
    maxPitch: 60,
    pixelRatio: Math.min(window.devicePixelRatio || 1, 2),
    attributionControl: { compact: true },
    dragRotate: false,
    touchPitch: false,
    // Labels are re-placed (and checked against the globe's horizon) only once the last fade has
    // run, so with any fade the gym numbers linger on the far side of a fast-spinning globe.
    // 0 re-places them every frame and hides them at once.
    fadeDuration: 0,
  });
  map.touchZoomRotate.disableRotation();
  // Glide after a flick: how far the map keeps moving once you let go. MapLibre's default is 1;
  // higher glides further and longer (deceleration 2500 / glide, top speed grows with it).
  // Try other strengths on any device with ?glide=2 in the address (0.5–4).
  const glide = Math.min(4, Math.max(0.5, parseFloat(new URLSearchParams(location.search).get("glide")) || GLIDE));
  map.dragPan.enable({ deceleration: 2500 / glide, maxSpeed: 1400 * Math.sqrt(glide), linearity: 0.3 });
  addZoomGlide();
  // Faster scroll-wheel / trackpad zoom than MapLibre's defaults (1/450 and 1/100).
  map.scrollZoom.setWheelZoomRate(1 / 250);
  map.scrollZoom.setZoomRate(1 / 65);
  map.once("style.load", () => {
    map.setProjection({ type: "globe" });
    map.setSky({
      "sky-color": "#08090b", "horizon-color": "#1a0f10", "fog-color": "#08090b",
      "sky-horizon-blend": 0.6, "horizon-fog-blend": 0.8, "fog-ground-blend": 0.9, "atmosphere-blend": 0.75,
    });
    restyleBasemap();
  });
  return new Promise((resolve) => map.once("load", resolve));
}

// Touch zoom keeps gliding after the fingers lift, starting at their speed and slowing to a stop.
// MapLibre's own zoom glide is tiny, can't be tuned, and is lost when the two fingers lift a moment
// apart (they nearly always do). Dragging keeps MapLibre's glide (see GLIDE).
// Try other strengths on a phone with ?zoomglide=2 in the address (0 turns it off, up to 3).
function addZoomGlide() {
  const param = parseFloat(new URLSearchParams(location.search).get("zoomglide"));
  const strength = Math.min(3, Math.max(0, Number.isNaN(param) ? ZOOM_GLIDE : param));
  if (!strength) return;
  const SLOWDOWN = 0.24 * strength;   // seconds: the glide covers speed × this many zoom levels
  const MAX_SPEED = 5, MIN_SPEED = 0.4;   // zoom levels per second
  const box = map.getCanvasContainer();
  let samples = [], release = null, frame = 0, gliding = false;
  const reset = () => { samples = []; release = null; cancelAnimationFrame(frame); };

  map.on("zoom", (e) => {
    const ev = e.originalEvent;
    if (ev?.type !== "touchmove") return;
    const now = performance.now(), rect = box.getBoundingClientRect(), t = [...ev.touches];
    const mid = t.length > 1 ? [(t[0].clientX + t[1].clientX) / 2 - rect.left, (t[0].clientY + t[1].clientY) / 2 - rect.top] : null;
    samples = samples.filter((s) => now - s.t < 100);
    samples.push({ t: now, zoom: map.getZoom(), mid });
  });
  box.addEventListener("touchstart", () => {
    reset();
    if (gliding) { gliding = false; map.stop(); }   // a touch catches the moving map
  }, { passive: true });
  box.addEventListener("touchcancel", reset, { passive: true });
  box.addEventListener("touchend", (e) => {
    const now = performance.now(), a = samples[0], b = samples.at(-1);
    // The zoom ends when the first finger lifts. Fingers that paused before lifting don't glide.
    if (!release && b && b.t - a.t > 10 && now - b.t < 70) release = { t: now, speed: (b.zoom - a.zoom) / ((b.t - a.t) / 1000), mid: b.mid };
    samples = [];
    if (e.touches.length || !release) return;
    const { t, speed, mid } = release;
    release = null;
    if (now - t > 200 || Math.abs(speed) < MIN_SPEED || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    // Next frame: after MapLibre has ended its gesture, so this replaces its own short glide.
    frame = requestAnimationFrame(() => {
      const v = Math.max(-MAX_SPEED, Math.min(MAX_SPEED, speed));
      const end = 1 - Math.exp(-5);
      // Zoom around the fingers, unless they were beside the globe.
      const at = mid && map.unproject(mid), back = at && map.project(at);
      const onGlobe = back && Math.hypot(back.x - mid[0], back.y - mid[1]) < 4;
      map.easeTo({
        zoom: map.getZoom() + v * SLOWDOWN,
        ...(onGlobe ? { around: at } : {}),
        duration: SLOWDOWN * 5000,
        easing: (x) => (1 - Math.exp(-5 * x)) / end,
      });
      gliding = true;
      map.once("moveend", () => (gliding = false));
    });
  }, { passive: true });
}

function restyleBasemap() {
  const paint = (id, props) => {
    if (!map.getLayer(id)) return;
    for (const [k, v] of Object.entries(props)) map.setPaintProperty(id, k, v);
  };
  const LAND = "#15171c", WATER = "#090b0f", HALO = "#0b0c0f";
  paint("background", { "background-color": LAND });
  paint("water", { "fill-color": WATER });
  paint("waterway", { "line-color": WATER });
  for (const id of ["landcover_ice_shelf", "landcover_glacier"]) paint(id, { "fill-color": "#1a1c21" });
  paint("landuse_residential", { "fill-color": "#17191e" });
  for (const id of ["landcover_wood", "landuse_park"]) paint(id, { "fill-color": "#181b1f" });
  paint("building", { "fill-color": "#1b1d22", "fill-outline-color": "#23262c" });
  paint("aeroway-area", { "fill-color": "#1a1c21" });
  for (const id of ["highway_path", "highway_minor", "highway_motorway_subtle", "aeroway-taxiway"]) paint(id, { "line-color": "#202328" });
  paint("highway_major_subtle", { "line-color": "#26292f" });
  for (const id of ["highway_major_casing", "highway_motorway_casing", "aeroway-runway-casing"]) paint(id, { "line-color": "#2c2f36" });
  for (const id of ["highway_major_inner", "highway_motorway_inner", "aeroway-runway"]) paint(id, { "line-color": "#1d2025" });
  for (const id of ["railway", "railway_minor", "railway_transit"]) paint(id, { "line-color": "#24272d" });
  for (const id of ["railway_dashline", "railway_minor_dashline", "railway_transit_dashline"]) paint(id, { "line-color": LAND });
  paint("boundary_state", { "line-color": "#262930" });
  for (const id of ["boundary_country_z0-4", "boundary_country_z5-"]) paint(id, { "line-color": "#3a3d44" });
  paint("water_name", { "text-color": "#3b4250", "text-halo-color": "rgba(0,0,0,0)" });
  // English names only (the default style stacks the local script under them).
  const NAME = ["coalesce", ["get", "name:en"], ["get", "name_en"], ["get", "name:latin"], ["get", "name"]];
  for (const l of map.getStyle().layers) {
    // No town, city or street names, or road numbers: the map labels countries, states and regions only.
    if (/^road_oneway|^highway_name|^place_(city|town|village|suburb|other)/.test(l.id)) map.setLayoutProperty(l.id, "visibility", "none");
    if (l.type === "symbol" && /^(place_|water_name)/.test(l.id)) map.setLayoutProperty(l.id, "text-field", NAME);
    if (l.type === "symbol" && /^place_/.test(l.id)) {
      paint(l.id, { "text-color": /^place_country/.test(l.id) ? "#8a9099" : "#7d838c", "text-halo-color": HALO });
    }
    // Keep the zoomed-out globe clean: the gym markers are the labels there.
    if (/^(place_country|place_state|water_name)/.test(l.id)) map.setLayerZoomRange(l.id, Math.max(l.minzoom ?? 0, 2.8), l.maxzoom ?? 24);
  }
}

function firstSymbolLayer() {
  return map.getStyle().layers.find((l) => l.type === "symbol")?.id;
}

let countryFC = null;
const liveNat = () => Object.fromEntries(Object.values(state.atlas.nationalities).filter((n) => n.iso).map((n) => [n.iso, n.n]));
function natCounts(counts) {
  const byIso = {};
  for (const [iso, n] of Object.entries(counts)) byIso[String(+iso)] = n;
  for (const f of countryFC.features) f.properties.n = byIso[String(+f.id)] || 0;
}

function addCountries(topo) {
  const fc = topojson.feature(topo, topo.objects.countries);
  countryFC = fc;
  natCounts(liveNat());
  for (const f of fc.features) fixAntimeridian(f.geometry);
  map.addSource("countries", { type: "geojson", data: fc });
  const before = firstSymbolLayer();
  map.addLayer({
    id: "nat-fill", type: "fill", source: "countries",
    filter: [">", ["get", "n"], 0],
    paint: {
      "fill-color": ["interpolate", ["linear"], ["get", "n"], 1, "#2a1a1d", 4, "#4e2226", 10, "#842b2b", 25, "#c0392b", 55, "#ff4d3a"],
      "fill-opacity": ["interpolate", ["linear"], ["zoom"], 1, 0.72, 3, 0.5, 5, 0.14, 7, 0],
    },
  }, before);
  map.addLayer({
    id: "nat-line", type: "line", source: "countries", filter: [">", ["get", "n"], 0],
    paint: { "line-color": "rgba(255,90,70,0.35)", "line-width": 0.6, "line-opacity": ["interpolate", ["linear"], ["zoom"], 4, 1, 7, 0] },
  }, before);
}

// Rings that jump across ±180° (Russia, Alaska, Fiji) draw a band around the pole
// on the globe; shift their western half by +360° so each ring is continuous.
function fixAntimeridian(geom) {
  if (!geom) return;
  const polys = geom.type === "Polygon" ? [geom.coordinates] : geom.type === "MultiPolygon" ? geom.coordinates : [];
  for (const poly of polys) for (const ring of poly) {
    let jumps = false;
    for (let i = 1; i < ring.length; i++) if (Math.abs(ring[i][0] - ring[i - 1][0]) > 180) { jumps = true; break; }
    if (jumps) for (const pt of ring) if (pt[0] < 0) pt[0] += 360;
  }
}

function addGyms() {
  buildGymPoints();
  map.addSource("gyms", { type: "geojson", data: gymGeoJSON() });
  const n = ["get", "count"];
  const ch = ["get", "champs"];
  const radius = ["interpolate", ["linear"], n, ...DOT_RADIUS.flat()];
  map.addLayer({
    id: "gym-halo", type: "circle", source: "gyms",
    paint: {
      "circle-radius": ["*", radius, 2.3],
      "circle-color": ["case", [">", ch, 0], "#ff8a3d", "#ff3b30"],
      "circle-opacity": 0.16, "circle-blur": 0.9,
    },
  });
  map.addLayer({
    id: "gym-dot", type: "circle", source: "gyms",
    paint: {
      "circle-radius": radius,
      "circle-color": ["interpolate", ["linear"], n, 1, "#e8352b", 8, "#ff5a36", 20, "#ff7b3d"],
      "circle-stroke-color": ["case", [">", ch, 0], "#f6c453", "rgba(255,255,255,0.85)"],
      "circle-stroke-width": ["case", [">", ch, 0], DOT_STROKE_CHAMP, DOT_STROKE],
    },
  });
  map.addLayer({
    id: "gym-count", type: "symbol", source: "gyms",
    layout: {
      "text-field": ["to-string", n], "text-font": ["Noto Sans Bold"],
      "text-size": ["interpolate", ["linear"], n, 1, 11, 12, 13, 30, 15], "text-allow-overlap": true, "text-ignore-placement": true,
    },
    paint: { "text-color": "#fff" },
  });
  map.addLayer({
    id: "gym-name", type: "symbol", source: "gyms", minzoom: NAMES_ZOOM,
    layout: {
      "text-field": ["get", "name"], "text-font": ["Noto Sans Bold"], "text-size": 12,
      "text-offset": [0, 1.5], "text-anchor": "top", "text-max-width": 10, "text-optional": true,
    },
    paint: { "text-color": "#f1f2f4", "text-halo-color": "rgba(8,9,11,0.9)", "text-halo-width": 1.4 },
  });

  map.on("click", (e) => {
    // The strip of map above a full-screen list: a tap there means "show me the map".
    if (isMobile() && sheet.snap === "full" && !$("#panel").classList.contains("kb")) return sheet.set("peek");
    if (zoomingIn) return;   // the markers are still moving: a second tap would land on a random one
    const { gym, bunched } = hitTest(e.point);
    if (!gym) return;
    if (bunched && map.getZoom() < map.getMaxZoom()) zoomIntoCluster(gym);
    else openGym(gym.id);
  });
  map.on("moveend", () => (zoomingIn = false));
  for (const layer of ["gym-dot", "gym-name", "gym-halo"]) {
    map.on("mouseenter", layer, () => (map.getCanvas().style.cursor = "pointer"));
    map.on("mouseleave", layer, () => { map.getCanvas().style.cursor = ""; hideTooltip(); });
  }
  // Same rules as a click, so the tooltip says what a click would do.
  if (finePointer) map.on("mousemove", (e) => {
    const { gym, bunched } = hitTest(e.point);
    if (gym) showTooltip(gym, bunched, e.point);
    else hideTooltip();
  });
}

// What a tap at this point is on: a gym, and whether its marker overlaps others (`bunched`).
// Markers come first, so a name label never takes a tap from another gym's marker under it. Where
// markers overlap, the one centred nearest the tap counts, not the one drawn on top: that way a tap
// also finds a gym that is completely covered by another city's bigger marker. A label is always
// clear about which gym it means; the glow around a marker counts as the marker.
function hitTest(point) {
  const away = (g) => { const p = map.project([g.x, g.y]); return Math.hypot(p.x - point.x, p.y - point.y); };
  const nearest = (layer, distance) => {
    const ids = new Set(map.queryRenderedFeatures(point, { layers: [layer] }).map((f) => f.properties.id));
    return gymPoints.filter((g) => ids.has(g.id) && facesUs([g.x, g.y])).sort((a, b) => distance(a) - distance(b))[0];
  };
  const dot = nearest("gym-dot", away);
  if (dot) return { gym: dot, bunched: overlapsOthers(dot) };
  const name = nearest("gym-name", away);
  if (name) return { gym: name, bunched: false };
  const halo = nearest("gym-halo", (g) => away(g) - dotRadius(g));
  return { gym: halo, bunched: !!halo && overlapsOthers(halo) };
}

// False for a spot on the far side of the globe: the screen point it projects to is somewhere else.
function facesUs([lon, lat]) {
  const p = map.unproject(map.project([lon, lat]));
  return metres({ lat, lon }, { lat: p.lat, lon: p.lng }) < 200000;
}

function openGym(gid) {
  if (historyOn()) openHistGym(gid);
  else selectGym(gid, null, { push: true });
}

// ── A tap on markers that overlap: zoom in until the cluster has separated and is named ──
let zoomingIn = false;
let doubleTapTimer = 0;

function zoomIntoCluster(gym) {
  hideTooltip();
  spinning = false;
  // A quick second tap must not add MapLibre's own double-tap zoom on top.
  map.doubleClickZoom.disable();
  clearTimeout(doubleTapTimer);
  doubleTapTimer = setTimeout(() => map.doubleClickZoom.enable(), 600);
  const at = map.project([gym.x, gym.y]), middle = map.project(map.getCenter());
  const pad = mapPadding(), box = map.getContainer(), from = map.getZoom();
  const free = { x: [pad.left, box.clientWidth - pad.right], y: [pad.top, box.clientHeight - pad.bottom] };
  // Where the cluster's markers lie from the tapped one, in pixels at zoom 0.
  const px = (g) => maplibregl.MercatorCoordinate.fromLngLat([g.x, g.y]), me = px(gym);
  const from0 = (axis) => gym.cluster.map((g) => (px(g)[axis] - me[axis]) * 512);

  // Straight to the zoom where every marker of the cluster is clear and names show. If two of its
  // gyms are so close that the rest of the city would be off screen there, the first tap shows the
  // whole city and the next one separates the tapped marker. Never less than a 30% step (which only
  // matters when the zoom aimed for is less than 30% away).
  let zoom = Math.max(NAMES_ZOOM + 0.1, ...gym.cluster.map((g) => g.clearZoom));
  const fits = Math.min(...["x", "y"].map((axis) =>
    Math.log2(Math.max(1, free[axis][1] - free[axis][0]) / (Math.max(...from0(axis)) - Math.min(...from0(axis)))))) - 0.01;
  if (zoom > fits) zoom = fits >= from + MIN_STEP ? fits : gym.clearZoom;
  zoom = Math.min(map.getMaxZoom(), Math.max(from + MIN_STEP, zoom));

  // The tapped marker stays under the finger, moved only as far as it takes to keep the whole
  // cluster in the free part of the map (if it fits there at all).
  const offset = ["x", "y"].map((axis) => {
    const [lo, hi] = free[axis], d = from0(axis).map((v) => v * 2 ** zoom);
    const min = lo - Math.min(...d), max = hi - Math.max(...d);   // where the tapped marker may end up
    const to = min <= max ? Math.min(max, Math.max(min, at[axis])) : at[axis];
    return Math.min(hi, Math.max(lo, to)) - middle[axis];
  });
  // Its names are placed first, so a neighbouring city's label cannot push them all out.
  map.setLayoutProperty("gym-name", "symbol-sort-key", ["case", ["in", ["get", "id"], ["literal", gym.cluster.map((g) => g.id)]], 0, 1]);
  map.easeTo({ center: [gym.x, gym.y], offset, zoom, duration: 400, essential: true });
  zoomingIn = map.isMoving();   // after easeTo: it ends any movement before it, which clears this
}

function refreshGyms() {
  if (!map?.getSource("gyms")) return;
  buildGymPoints();
  map.getSource("gyms").setData(gymGeoJSON());
}

// Show the live map, or the saved month picked with the clock button.
let mapShows = "";
function syncMap() {
  const key = (historyOn() ? state.month : "live") + ":" + state.division;
  if (key === mapShows || !map?.getSource("gyms")) return;
  const natChanged = key.split(":")[0] !== mapShows.split(":")[0];
  mapShows = key;
  refreshGyms();
  if (natChanged && countryFC && map.getSource("countries")) {
    natCounts(historyOn() ? histSnap().nat : liveNat());
    map.getSource("countries").setData(countryFC);
  }
}

const tooltip = $("#tooltip");
function showTooltip(g, bunched, pt) {
  tooltip.innerHTML = `<b>${esc(g.name)}</b><span>${esc(g.city)} · `
    + (bunched ? "click to zoom in</span>" : `${g.count} ranked fighter${g.count > 1 ? "s" : ""}</span>`);
  tooltip.style.left = pt.x + "px";
  tooltip.style.top = pt.y + "px";
  tooltip.hidden = false;
}
function hideTooltip() { tooltip.hidden = true; }

function mapPadding() {
  if (!isMobile()) return { left: $("#panel").getBoundingClientRect().right + 10, right: 60, top: 40, bottom: 40 };
  const panel = $("#panel");
  const visible = panel.offsetHeight - (parseFloat(panel.style.getPropertyValue("--offset")) || 0);
  return { left: 20, right: 20, top: 70, bottom: Math.max(visible, 0) + 20 };
}

// Snappy flights: less zoom-out mid-flight (curve) and a duration that grows with the trip but is
// capped. (maxDuration would not cap it: a flight longer than that is cut to a jump.)
function flyCamera(to, cap = 1700) {
  const c = map.getCenter(), center = maplibregl.LngLat.convert(to.center);
  const km = metres({ lat: c.lat, lon: c.lng }, { lat: center.lat, lon: center.lng }) / 1000;
  const dz = Math.abs((to.zoom ?? map.getZoom()) - map.getZoom());
  const duration = Math.round(Math.min(cap, Math.max(450, 420 + 95 * dz + 210 * Math.log2(1 + km / 20))));
  map.flyTo({ curve: 1.25, essential: true, ...to, duration });
}

function flyHome() {
  flyCamera({ center: HOME.center, zoom: homeZoom(), padding: mapPadding(), pitch: 0 }, 1300);
}

function startSpin() {
  if (reducedMotion) return;
  spinning = true;
  const step = () => {
    if (!spinning) return;
    const c = map.getCenter();
    map.easeTo({ center: [c.lng - 6, c.lat], duration: 1000, easing: (t) => t });
  };
  map.on("moveend", () => spinning && step());
  for (const ev of ["mousedown", "touchstart", "wheel", "dragstart"]) map.on(ev, () => (spinning = false));
  step();
}

// ═══════════════════════════════════════════════════════════════════════════
// Panel rendering
// ═══════════════════════════════════════════════════════════════════════════

let headerShows = "";
function renderHeader() {
  const m = state.atlas.meta, snap = historyOn() ? histSnap() : null;
  headerShows = snap ? state.month : "live";
  const badge = $("#live-badge");
  badge.classList.toggle("past", Boolean(snap));
  $("#live-badge span").textContent = snap ? monthLabel(state.month) : m.released ? fmtDate(m.released, { month: "short", day: "numeric" }) : "Live";
  badge.title = snap
    ? `The map at the start of ${fmtDate(state.month, { month: "long", year: "numeric" })}`
    : `Rankings released ${fmtDate(m.released)}${m.released_note ? " " + m.released_note : ""}`;
  $("#foot-source").textContent = `Rankings: ${m.source === "ufc.com" ? "UFC.com" : "Wikipedia"} · ${fmtDate(m.released)}`;
}

function renderDivisions() {
  const nav = $("#divisions");
  const men = state.atlas.divisions.filter((d) => d.gender === "men");
  const women = state.atlas.divisions.filter((d) => d.gender === "women");
  const chip = (id, label, full) =>
    `<button type="button" class="chip" data-div="${id}" aria-pressed="${state.division === id}" title="${esc(full)}" aria-label="${esc(full)}">${label}</button>`;
  nav.innerHTML = chip("all", "All", "All divisions")
    + men.map((d) => chip(d.id, d.short, d.name)).join("")
    + `<span class="chip-sep"></span>`
    + women.map((d) => chip(d.id, d.short.replace(/^W/, "W·"), d.name)).join("");
}

function renderTabs() {
  document.querySelectorAll(".tabs button").forEach((b, i) => {
    const on = b.dataset.tab === state.tab;
    b.setAttribute("aria-selected", on);
    if (on) $(".tab-ink").style.transform = `translateX(${i * 100}%)`;
  });
}

// Fade content in when the view changes, not on every keystroke while searching.
let lastView = "";
function enter(el, key) {
  if (key === lastView) return;
  lastView = key;
  if (reducedMotion) return;
  el.classList.remove("enter");
  void el.offsetWidth; // restart the animation
  el.classList.add("enter");
}

// The tab title follows the open gym or fighter, so history entries and shared links read well.
const HOME_TITLE = document.title;
function pageTitle() {
  const name = (state.fighter && state.atlas.fighters[state.fighter]?.name) || (state.gym && state.atlas.gyms[state.gym]?.name);
  return name ? `${name} — MMA Gym Atlas` : HOME_TITLE;
}

function render() {
  document.title = pageTitle();
  renderTabs();
  $("#btn-history").setAttribute("aria-pressed", Boolean(state.month));
  if ((historyOn() ? state.month : "live") !== headerShows) renderHeader();
  document.querySelectorAll(".chip").forEach((c) => c.setAttribute("aria-pressed", c.dataset.div === state.division));
  const list = $("#view-list"), detail = $("#view-detail");
  $("#panel").classList.toggle("detail-mode", Boolean(state.gym || state.fighter));
  if (state.gym || state.fighter) {
    list.hidden = true;
    detail.hidden = false;
    detail.innerHTML = state.gym ? gymDetail(state.gym, state.fighter) : fighterOnlyDetail(state.fighter);
    fillSources(detail);
    enter(detail, `detail:${state.gym}:${state.fighter}`);
    if (state.fighter) requestAnimationFrame(() => detail.querySelector(".fcard.focus")?.scrollIntoView({ block: "nearest" }));
    return;
  }
  detail.hidden = true;
  list.hidden = false;
  list.innerHTML = state.query ? searchView() : historyOn() ? histView() : state.tab === "gyms" ? gymsView() : rankingsView();
  enter(list, state.query ? "search" : `list:${state.tab}:${state.division}:${historyOn() ? state.month + ":" + hist.gym : "live"}`);
  syncMap();
}

const divLabel = () => (state.division === "all" ? "All divisions" : idx.divName[state.division]);

function gymRow(g, i, max) {
  return `<button type="button" class="row" data-gym="${g.id}">
    <span class="row-idx">${i + 1}</span>
    <span class="row-main">
      <span class="row-title"><span>${esc(g.name)}</span>${g.champs ? CROWN : ""}</span>
      <span class="row-sub">${flag(g.cc)} ${esc(g.city)}${g.country ? ", " + esc(g.country) : ""}</span>
    </span>
    <span class="row-side"><span class="count">${g.count}</span><span class="bar"><i style="width:${Math.max(8, (g.count / max) * 100)}%"></i></span></span>
  </button>`;
}

function gymsView() {
  const gyms = gymSummaries();
  if (!gyms.length) return `<p class="empty">No mapped gyms for this division yet.</p>`;
  const placed = gyms.reduce((s, g) => s + g.count, 0);
  return `<div class="section-label"><span>${esc(divLabel())}</span><span>${gyms.length} gyms · ${placed} fighters</span></div>`
    + gyms.map((g, i) => gymRow(g, i, gyms[0].count)).join("");
}

function mvBadge(m) {
  if (m === undefined || m === null || m === 0) return "";
  if (m === "new") return `<span class="mv new">NEW</span>`;
  if (m === "champion") return CROWN;
  return m > 0 ? `<span class="mv up">▲${m}</span>` : `<span class="mv down">▼${-m}</span>`;
}

function fighterRow(fid, r) {
  const f = state.atlas.fighters[fid];
  if (!f) return "";
  const g = f.gym && state.atlas.gyms[f.gym];
  return `<button type="button" class="row" data-fighter="${fid}">
    <span class="rank ${r.r === "C" ? "c" : ""}">${r.r === "C" ? "C" : r.r}</span>
    <span class="row-main">
      <span class="row-title"><span class="flag">${flag(f.cc)}</span><span>${esc(f.name)}</span></span>
      <span class="row-sub">${g ? `<span class="gym-tag">${esc(g.name)}</span>` : `<span class="gym-tag none">Gym not confirmed yet</span>`}</span>
    </span>
    <span class="row-side">${mvBadge(r.m)}</span>
  </button>`;
}

function rankingsView() {
  const divs = state.division === "all" ? state.atlas.divisions : state.atlas.divisions.filter((d) => d.id === state.division);
  let html = divs.map((d) => `<div class="section-label"><span>${esc(d.name)}</span><span>${d.ranks.length - 1} + champion</span></div>`
    + d.ranks.map((r) => fighterRow(r.f, r)).join("")).join("");
  if (state.division === "all") {
    html += state.atlas.p4p.map((p) => `<div class="section-label"><span>${esc(p.name)}</span></div>`
      + p.ranks.map((r) => fighterRow(r.f, r)).join("")).join("");
  }
  return html;
}

// ── Past months (clock button) ────────────────────────────────────────────
function loadJSON(url) {
  return (hist.pending[url] ||= fetch(url).then((r) => (r.ok ? r.json() : null)).catch(() => null));
}
async function loadIndex() {
  if (!hist.index) hist.index = (await loadJSON("data/history/index.json")) || [];
  return hist.index;
}
async function loadMonth(month) {
  if (!hist.months[month]) hist.months[month] = await loadJSON(`data/history/${month}.json`);
  return hist.months[month];
}

// Put a saved month on the map (null: back to live).
async function setMonth(month, { push = true } = {}) {
  if (month && !(await loadMonth(month))) month = null;
  state.month = month;
  hist.gym = null;
  state.gym = state.fighter = null;
  pulse?.remove();
  render();
  $("#panel-body").scrollTop = 0;
  writeHash(push);
}

function historyMenu(open) {
  const menu = $("#history-menu"), btn = $("#btn-history");
  btn.setAttribute("aria-expanded", open);
  if (!open) { menu.hidden = true; return; }
  const item = (m, label, sub = "") => `<button type="button" role="menuitemradio" aria-checked="${state.month === m}" data-month="${m || ""}">
      <b>${label}</b>${sub ? `<span>${sub}</span>` : ""}</button>`;
  const fill = () => {
    const months = (hist.index || []).slice().reverse();
    menu.innerHTML = `<div class="hm-head">Rankings map</div>`
      + item(null, "Live", "Latest rankings")
      + (hist.index ? months.map((m) => item(m.month, monthLabel(m.month))).join("") : `<p class="hm-note">Loading…</p>`)
      + (hist.index && !months.length ? `<p class="hm-note">No months saved yet.</p>` : "")
      + `<p class="hm-note">Saved with the first update of each month.</p>`;
  };
  fill();
  menu.hidden = false;
  if (!hist.index) loadIndex().then(() => !menu.hidden && fill());
}

function histView() {
  const snap = histSnap();
  const banner = `<div class="hist-banner"><span>Map from <b>${monthLabel(state.month)}</b></span><button type="button" data-live>Back to live</button></div>`;
  if (hist.gym && snap.gyms[hist.gym]) return banner + histGymCard(snap, hist.gym);
  return banner + (state.tab === "gyms" ? histGymsView(snap) : histRankingsView(snap));
}

function histGymsView(snap) {
  const gyms = monthGyms(snap);
  if (!gyms.length) return `<p class="empty">No mapped gyms for this division that month.</p>`;
  const placed = gyms.reduce((s, g) => s + g.count, 0);
  return `<div class="section-label"><span>${esc(divLabel())}</span><span>${gyms.length} gyms · ${placed} fighters</span></div>`
    + gyms.map((g, i) => gymRow(g, i, gyms[0].count).replace(`data-gym="${g.id}"`, `data-hgym="${g.id}"`)).join("");
}

function histRankingsView(snap) {
  const gymOf = {};
  for (const [gid, g] of Object.entries(snap.gyms)) for (const fid of g.f) gymOf[fid] = gid;
  const divs = state.division === "all" ? state.atlas.divisions : state.atlas.divisions.filter((d) => d.id === state.division);
  const html = divs.map((d) => {
    const rows = Object.entries(snap.fighters)
      .flatMap(([fid, f]) => (f.d || []).filter(([id]) => id === d.id).map(([, r]) => ({ fid, r })))
      .sort((a, b) => rankVal(a.r) - rankVal(b.r));
    if (!rows.length) return "";
    return `<div class="section-label"><span>${esc(d.name)}</span><span>${rows.length} ranked</span></div>`
      + rows.map(({ fid, r }) => histRow(snap, fid, gymOf[fid]
        ? `<span class="gym-tag">${esc(snap.gyms[gymOf[fid]].name)}</span>`
        : `<span class="gym-tag none">Gym not confirmed then</span>`, gymOf[fid], undefined, r)).join("");
  }).join("");
  return html || `<p class="empty">No rankings saved for this division that month.</p>`;
}

const histRank = (snap, fid) => (snap.fighters[fid]?.d || [])
  .filter(([d]) => !d.endsWith("p4p")).map(([d, r]) => `${idx.divName[d] || d} ${r === "C" ? "Champion" : "#" + r}`).join(" · ");

function histRow(snap, fid, sub, gid, attrs = gid ? `data-hgym="${gid}"` : "disabled", rank) {
  const f = snap.fighters[fid] || {};
  const best = rank ?? (f.d || []).filter(([d]) => !d.endsWith("p4p")).map(([, r]) => r).sort((x, y) => rankVal(x) - rankVal(y))[0];
  return `<button type="button" class="row" ${attrs}>
    <span class="rank ${best === "C" ? "c" : ""}">${best ? (best === "C" ? "C" : best) : "–"}</span>
    <span class="row-main"><span class="row-title"><span class="flag">${flag(f.cc)}</span><span>${esc(f.name || fid)}</span></span>
    <span class="row-sub">${sub}</span></span>
    <span class="row-side"></span>
  </button>`;
}

function histGymCard(snap, gid) {
  const g = snap.gyms[gid];
  const fids = monthGyms(snap).find((x) => x.id === gid)?.fids || g.f;
  return `<button class="back" type="button" data-hist-back>${BACK}<span>Back to ${monthLabel(state.month)}</span></button>
    <div class="gym-hero"><h2>${esc(g.name)}</h2>${gymPlace(g)}</div>
    <div class="section-label"><span>Ranked fighters that month</span><span>${fids.length}</span></div>`
    + fids.map((fid) => histRow(snap, fid, esc(histRank(snap, fid)), null, state.atlas.fighters[fid] ? `data-fighter="${fid}"` : "disabled")).join("");
}

// A gym on a past month's map or list: show who trained there that month.
function openHistGym(gid) {
  hist.gym = gid;
  spinning = false;
  const p = gymPoints.find((g) => g.id === gid);
  if (p && map) flyCamera({ center: [p.x, p.y], zoom: Math.max(map.getZoom(), 6), padding: mapPadding() });
  render();
  $("#panel-body").scrollTop = 0;
  if (isMobile() && sheet.snap === "peek") sheet.set("half", { recenter: false });
}

function searchView() {
  const q = norm(state.query).trim();
  const fighters = Object.entries(state.atlas.fighters).filter(([, f]) => norm(f.name).includes(q)).slice(0, 25);
  const gyms = gymSummaries().filter((g) => norm(`${g.name} ${g.city} ${g.country}`).includes(q)).slice(0, 25);
  if (!fighters.length && !gyms.length) return `<p class="empty">Nothing matches “${esc(state.query)}”.</p>`;
  let html = "";
  if (fighters.length) html += `<div class="section-label"><span>Fighters</span><span>${fighters.length}</span></div>`
    + fighters.map(([fid]) => fighterRow(fid, bestRank(fid))).join("");
  if (gyms.length) html += `<div class="section-label"><span>Gyms</span><span>${gyms.length}</span></div>`
    + gyms.map((g, i) => gymRow(g, i, gyms[0].count)).join("");
  return html;
}

function rankText(fid) {
  const parts = (idx.ranks[fid] || []).map((x) => `${idx.divName[x.div]} ${x.r === "C" ? "Champion" : "#" + x.r}`);
  if (idx.p4p[fid]) parts.push(`${idx.p4p[fid].label} #${idx.p4p[fid].r}`);
  return parts.join(" · ");
}

function fighterCard(fid, focus) {
  const f = state.atlas.fighters[fid];
  const best = bestRank(fid);
  const meta = [];
  if (f.record) meta.push(f.tap
    ? `<a class="record" href="${esc(f.tap)}" target="_blank" rel="noopener" title="Tapology profile">Record <b>${esc(f.record)}</b> ↗</a>`
    : `Record <b>${esc(f.record)}</b>`);
  if (f.next) meta.push(`Next <b>${esc(f.next.event)}</b>${f.next.opponent ? " vs " + esc(f.next.opponent) : ""}`);
  else if (f.last) meta.push(`Last <b>${esc(f.last.result || "")}</b> ${f.last.opponent ? "vs " + esc(f.last.opponent) : ""}`);
  // A gym that is on the map links to its pin; others stay plain text.
  const also = (a) => typeof a === "string" ? esc(a)
    : a.gym && state.atlas.gyms[a.gym] ? `<button type="button" class="also-link" data-gym="${esc(a.gym)}" title="Show ${esc(state.atlas.gyms[a.gym].name)} on the map">${esc(a.name)}</button>`
    : esc(a.name);
  if (f.also?.length) meta.push(`Also trains at <b>${f.also.map(also).join(" · ")}</b>`);
  return `<article class="fcard ${focus ? "focus" : ""}" id="f-${fid}">
    <div class="fcard-top">
      <span class="rank ${best.r === "C" ? "c" : ""}">${best.r === "C" ? "C" : best.r}</span>
      <div class="fcard-name"><b>${flag(f.cc)} ${f.ufc
        ? `<a class="fname" href="${esc(f.ufc)}" target="_blank" rel="noopener" title="UFC.com athlete page">${esc(f.name)}</a>`
        : esc(f.name)}</b><span>${esc(rankText(fid))}</span></div>
      ${mvBadge(best.m)}
    </div>
    ${meta.length ? `<div class="fcard-meta">${meta.map((m) => `<span>${m}</span>`).join("")}</div>` : ""}
  </article>`;
}

function correctionLink(subject) {
  const url = `${REPO_URL}/issues/new?title=${encodeURIComponent("Correction: " + subject)}&body=${encodeURIComponent("What's wrong, and a source showing the correct gym:\n\n")}`;
  return `<a class="correction" href="${url}" target="_blank" rel="noopener">Spot a mistake? Suggest a correction ↗</a>`;
}

// "Sources": the research links behind each fighter's gym, loaded from data/sources.json when a
// gym or fighter is opened, and folded under the correction link.
let sourcesP = null;
const loadSources = () => (sourcesP ||= fetch("data/sources.json").then((r) => (r.ok ? r.json() : {})).catch(() => ({})));

function sourcesBox(fids) {
  return `<details class="sources" data-src="${fids.join(" ")}" hidden><summary>Sources</summary><div class="src-body"></div></details>`;
}

function fillSources(root) {
  const box = root.querySelector("details.sources");
  if (!box) return;
  loadSources().then((all) => {
    if (!box.isConnected) return;
    const fids = box.dataset.src.split(" ").filter((fid) => all[fid]?.length);
    if (!fids.length) return;
    const many = box.dataset.src.split(" ").length > 1;
    box.querySelector(".src-body").innerHTML = fids.map((fid) => `<div class="src-f">
        ${many ? `<b>${esc(state.atlas.fighters[fid]?.name || fid)}</b>` : ""}
        ${all[fid].map(([title, url]) => `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(title)} ↗</a>`).join("")}
      </div>`).join("");
    box.hidden = false;
  });
}

// The place line and the address (a link to Google Maps), shared by the live and past-month gym cards.
function gymPlace(g) {
  const maps = g.address && `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${g.name}, ${g.address}`)}`;
  return `<div class="loc"><span class="flag">${flag(g.cc)}</span>${esc([g.city, g.region, g.country].filter(Boolean).join(", "))}</div>
      ${g.address ? `<a class="address" href="${esc(maps)}" target="_blank" rel="noopener" title="Open in Google Maps">${PIN}<span>${esc(g.address)}</span></a>` : ""}`;
}

function gymDetail(gid, focusFid) {
  const g = state.atlas.gyms[gid];
  if (!g) return `<button type="button" class="back" data-back>${BACK}Back</button><p class="empty">Gym not found.</p>`;
  const all = (idx.gymFighters[gid] || []).slice()
    .sort((a, b) => (inDivision(b) - inDivision(a)) || rankVal(bestRank(a).r) - rankVal(bestRank(b).r));
  const inDiv = state.division === "all" ? 0 : all.filter(inDivision).length;
  const champs = all.filter(isChamp).length;   // same rule as the list's crown and the gold ring
  return `<button type="button" class="back" data-back>${BACK}All gyms</button>
    <div class="gym-hero">
      <h2>${esc(g.name)}</h2>
      ${gymPlace(g)}
      <div class="pills">
        <span class="pill"><b>${all.length}</b> ranked fighter${all.length > 1 ? "s" : ""}</span>
        ${inDiv ? `<span class="pill"><b>${inDiv}</b> in ${esc(divLabel())}</span>` : ""}
        ${champs ? `<span class="pill gold">${CROWN}<b>${champs}</b> champion${champs > 1 ? "s" : ""}</span>` : ""}
      </div>
    </div>
    ${all.map((fid) => fighterCard(fid, fid === focusFid)).join("")}
    ${correctionLink(g.name)}
    ${sourcesBox(all)}`;
}

function fighterOnlyDetail(fid) {
  const f = state.atlas.fighters[fid];
  if (!f) return `<button type="button" class="back" data-back>${BACK}Back</button><p class="empty">Fighter not found.</p>`;
  return `<button type="button" class="back" data-back>${BACK}Back</button>
    <div class="gym-hero"><h2>${esc(f.name)}</h2><div class="loc">Training gym not confirmed yet</div></div>
    ${fighterCard(fid, false)}
    <p class="empty">This fighter is new to the rankings or still being researched. The map updates automatically once their gym is verified.</p>
    ${correctionLink(f.name)}
    ${sourcesBox([fid])}`;
}

// ═══════════════════════════════════════════════════════════════════════════
// Selection + URL state
// ═══════════════════════════════════════════════════════════════════════════

// Closing the phone keyboard animates the screen (and iOS scrolls the page back). Moving the sheet
// or flying the map during that made the screen shake, so while it closes the panel stays pinned
// above the keyboard and follows it down; the sheet settles and the map moves once it is gone.
let kbClosing = false, kbQueue = [], exitTo = null, picking = false, syncSearching = () => {};
function keyboardUp() {
  const vv = window.visualViewport;
  return isMobile() && !!vv && (window.innerHeight - vv.height > 80 || vv.offsetTop > 1);
}
// Run fn once the keyboard is down (now, if it isn't closing).
function afterKeyboard(fn) {
  if (kbClosing) kbQueue.push(fn); else fn();
}
// Where the sheet goes when typing ends: back where it was, or half height to show results and map.
function searchExit() {
  const before = sheet.beforeSearch || "half";
  return state.query ? (before === "full" ? "full" : "half") : before;
}
function onSearchBlur() {
  if (!isMobile()) return syncSearching();
  if (exitTo == null) exitTo = searchExit();
  const vv = window.visualViewport;
  if (!keyboardUp() || kbClosing) return kbClosing || finishKeyboard();
  kbClosing = true;
  syncSearching();
  let settle = 0;
  const done = () => {
    clearTimeout(settle); clearTimeout(cap);
    vv.removeEventListener("resize", poke); vv.removeEventListener("scroll", poke);
    finishKeyboard();
  };
  // Down when the viewport has stopped changing for a moment, or after 700 ms whatever happens.
  const poke = () => { syncSearching(); clearTimeout(settle); settle = setTimeout(done, keyboardUp() ? 250 : 90); };
  const cap = setTimeout(done, 700);
  vv.addEventListener("resize", poke); vv.addEventListener("scroll", poke);
  settle = setTimeout(done, 250);
}
function finishKeyboard() {
  kbClosing = false;
  syncSearching();                      // leaves the typing layout, sliding to `exitTo`
  const queue = kbQueue;
  kbQueue = [];
  if (queue.length) requestAnimationFrame(() => queue.forEach((fn) => fn()));
}

function selectGym(gid, fid = null, { push = false, fly = true, wait = afterKeyboard } = {}) {
  state.gym = gid;
  state.fighter = fid;
  spinning = false;
  render();
  $("#panel-body").scrollTop = 0;
  const g = state.atlas.gyms[gid];
  if (g && map) {
    pulse?.remove();
    const el = document.createElement("div");
    el.className = "pulse-marker";
    pulse = new maplibregl.Marker({ element: el }).setLngLat(gymPos(gid)).addTo(map);
  }
  wait(() => {
    if (state.gym !== gid) return;                  // something else was opened meanwhile
    if (isMobile() && sheet.snap !== "half") sheet.set("half", { recenter: false });
    if (g && map && fly) {
      const go = () => flyCamera({ center: gymPos(gid), zoom: Math.min(soloZoom(gid, Math.max(map.getZoom(), 10.5)), 14), padding: mapPadding() });
      isMobile() ? setTimeout(go, 60) : go();
    }
  });
  writeHash(push);
}

function selectFighter(fid, opts) {
  const f = state.atlas.fighters[fid];
  if (f?.gym) return selectGym(f.gym, fid, opts);
  state.gym = null;
  state.fighter = fid;
  pulse?.remove();
  render();
  afterKeyboard(() => { if (isMobile() && sheet.snap === "peek") sheet.set("half"); });
  writeHash(opts?.push);
}

function clearSelection({ push = true } = {}) {
  state.gym = state.fighter = null;
  pulse?.remove();
  render();
  writeHash(push);
}

function writeHash(push) {
  const p = new URLSearchParams();
  if (state.gym) p.set("gym", state.gym);
  if (state.fighter) p.set("fighter", state.fighter);
  if (state.division !== "all") p.set("division", state.division);
  if (state.tab !== "gyms") p.set("view", state.tab);
  if (state.month) p.set("month", state.month);
  const hash = p.toString() ? "#" + p : location.pathname + location.search;
  if (("#" + p) === location.hash) return;
  push ? history.pushState(null, "", hash) : history.replaceState(null, "", hash);
}

function readHash({ fly = true } = {}) {
  const p = new URLSearchParams(location.hash.slice(1));
  const div = p.get("division");
  state.division = div && idx.divName[div] ? div : "all";
  state.tab = p.get("view") === "fighters" ? "fighters" : "gyms";
  const month = /^\d{4}-\d{2}$/.test(p.get("month") || "") ? p.get("month") : null;
  if (month !== state.month) {
    state.month = month;
    hist.gym = null;
    // Shown once its file is in (until then the live map stays up).
    if (month && !hist.months[month]) loadMonth(month).then((snap) => {
      if (state.month !== month) return;
      if (!snap) { state.month = null; writeHash(false); }
      render();
    });
  }
  refreshGyms();
  const gym = p.get("gym"), fighter = p.get("fighter");
  if (gym && state.atlas.gyms[gym]) selectGym(gym, fighter, { fly });
  else if (fighter && state.atlas.fighters[fighter]) selectFighter(fighter, { fly });
  else { state.gym = state.fighter = null; pulse?.remove(); render(); }
  return Boolean(gym || fighter);
}

// ═══════════════════════════════════════════════════════════════════════════
// Bottom sheet (phones)
// ═══════════════════════════════════════════════════════════════════════════

// Heights: "peek" (just the header and the search field), "half" and "full". A tap on the handle or a flick takes the
// sheet all the way up or down to the header; dragging leaves it where it is let go ("custom", kept
// as the visible height). "half" is only where the sheet opens for a gym or fighter.
const sheet = {
  snap: "peek",
  panel: $("#panel"),
  peekH: 0,
  customH: 0,
  offsets() {
    const H = this.panel.offsetHeight;
    const search = $(".search");
    // Not in the typing layout, where the header is hidden and the field sits higher.
    if (!this.panel.classList.contains("kb")) this.peekH = search.offsetTop + search.offsetHeight + 12 + safeBottom();
    const peek = Math.max(0, H - this.peekH);
    return { full: 0, half: Math.max(0, H - Math.round(window.innerHeight * 0.52)), peek,
      custom: Math.min(peek, Math.max(0, H - this.customH)) };
  },
  set(snap, { recenter = true } = {}) {
    const changed = snap !== this.snap;
    this.snap = snap;
    this.panel.dataset.snap = snap;
    this.apply(isMobile() ? this.offsets()[snap] : 0);
    $("#sheet-handle").setAttribute("aria-label", snap === "full" ? "Collapse panel" : "Expand panel");
    syncMapPill();
    if (recenter && changed && map && isMobile() && snap !== "full") {
      const g = state.gym && state.atlas.gyms[state.gym];
      map.easeTo({ padding: mapPadding(), ...(g ? { center: gymPos(state.gym) } : {}), duration: 450 });
    }
  },
  apply(px) {
    this.panel.style.setProperty("--offset", px + "px");
    const visible = this.panel.offsetHeight - px;
    document.documentElement.style.setProperty("--peek", isMobile() ? Math.min(visible, window.innerHeight * 0.5) + "px" : "0px");
  },
};

// "Map" button over a full-screen list: one tap back to the map.
function syncMapPill() {
  const panel = $("#panel");
  $("#map-pill").hidden = !(isMobile() && panel.dataset.snap === "full" && !panel.classList.contains("kb"));
}

// Slide the panel from where it was drawn before a layout change to where it is drawn now.
let panelSlide = null;
function slidePanel(before, duration) {
  const panel = $("#panel");
  const off = panel.classList.contains("kb") ? 0 : parseFloat(panel.style.getPropertyValue("--offset")) || 0;
  const after = panel.getBoundingClientRect().top;
  panelSlide?.cancel();
  if (Math.abs(before - after) < 2) { panel.classList.remove("dragging"); return; }
  panelSlide = panel.animate([{ transform: `translateY(${before - after + off}px)` }, { transform: `translateY(${off}px)` }],
    { duration, easing: "cubic-bezier(.3, .75, .2, 1)" });
  panelSlide.finished.then(() => panel.classList.remove("dragging"), () => {});
}

function safeBottom() {
  const probe = document.createElement("div");
  probe.style.cssText = "position:fixed;padding-bottom:env(safe-area-inset-bottom);visibility:hidden";
  document.body.appendChild(probe);
  const v = parseFloat(getComputedStyle(probe).paddingBottom) || 0;
  probe.remove();
  return v;
}

const OVER_TOP = 44; // how far the sheet can be pulled past the top, in px
const FLICK = 0.4;   // letting go faster than this (px per ms) is a flick, not a drag

function initSheet() {
  const panel = sheet.panel;
  let drag = null, bounceTimer = 0;

  // Times are the events' own, so a busy page that handles them late still sees a flick as a flick.
  const start = (y, t, list = false) => {
    const offsets = sheet.offsets();
    panelSlide?.cancel();
    clearTimeout(bounceTimer); panel.classList.remove("bounce");
    drag = { y0: y, base: offsets[sheet.snap], offsets, last: y, t0: t, trail: [{ t, y }], list, moved: false };
    panel.classList.add("dragging");
  };
  const move = (y, now) => {
    if (!drag) return;
    drag.last = y;
    drag.trail = drag.trail.filter((p, i, all) => now - p.t < 90 || i === all.length - 1);
    drag.trail.push({ t: now, y });
    // A finger wobbles a little during a tap: under 10 px it still counts as a tap, not a drag.
    if (Math.abs(y - drag.y0) > 10) drag.moved = true;
    let off = drag.base + (y - drag.y0);
    const max = drag.offsets.peek;
    // Past the top: the pull gets stiffer and stops OVER_TOP px up, and the handle stretches with it.
    if (off < 0) off = -OVER_TOP * (1 - 1 / (1 - off / (OVER_TOP * 2)));
    if (off > max) off = max + (off - max) / 3;
    panel.style.setProperty("--offset", off + "px");
    panel.style.setProperty("--pull", off < 0 ? (-off / OVER_TOP).toFixed(3) : "0");
  };
  // Speed over the last moments of the drag; 0 if the finger held still before letting go.
  const speed = (now) => {
    const a = drag.trail[0], b = drag.trail.at(-1);
    return now - b.t > 70 || b.t - a.t < 8 ? 0 : (b.y - a.y) / (b.t - a.t);
  };
  const end = (now) => {
    if (!drag) return;
    panel.classList.remove("dragging");
    const cur = parseFloat(panel.style.getPropertyValue("--offset")) || 0;
    panel.style.setProperty("--pull", "0");
    if (cur < 0) { // let go above the top: spring back down with a little bounce
      panel.classList.add("bounce");
      clearTimeout(bounceTimer);
      bounceTimer = setTimeout(() => panel.classList.remove("bounce"), 750);
    }
    const { full, peek } = drag.offsets, v = speed(now);
    let target;
    if (!drag.list && (!drag.moved || (now - drag.t0 < 250 && Math.abs(drag.last - drag.y0) < 16))) {
      // A tap (a quick touch that barely moved counts too): all the way open, or all the way closed (from a dragged height, whichever is further).
      target = sheet.snap === "full" || (sheet.snap === "custom" && cur < peek / 2) ? "peek" : "full";
    } else if (Math.abs(v) > FLICK) {
      // A flick: all the way up or all the way down.
      target = v < 0 ? "full" : "peek";
    } else {
      // Let go slowly: stays where it is, unless it is almost at the top or the bottom.
      const near = Object.entries({ full, peek }).find(([, o]) => Math.abs(o - cur) < 28);
      if (near) target = near[0];
      else if (cur <= 0) target = "full";
      else if (cur >= peek) target = "peek";
      else { sheet.customH = panel.offsetHeight - cur; target = "custom"; }
    }
    drag = null;
    sheet.set(target);
  };

  // Drag zones: handle + header (and the search field, below).
  for (const el of [$("#sheet-handle"), $(".brand")]) {
    el.addEventListener("pointerdown", (e) => {
      if (!isMobile() || e.button > 0) return;
      if (document.activeElement === $("#search")) { exitTo = "full"; $("#search").blur(); } // a drag on the handle ends typing
      el.setPointerCapture(e.pointerId);
      start(e.clientY, e.timeStamp);
    });
    el.addEventListener("pointermove", (e) => drag && move(e.clientY, e.timeStamp));
    el.addEventListener("pointerup", (e) => end(e.timeStamp));
    el.addEventListener("pointercancel", (e) => end(e.timeStamp));
  }

  // List gestures: until the sheet is all the way up, dragging the list up moves the sheet; pulling
  // down at the top of the list moves it down.
  const body = $("#panel-body");
  let touch = null;
  body.addEventListener("touchstart", (e) => {
    if (!isMobile()) return;
    touch = { y0: e.touches[0].clientY, t0: e.timeStamp, top: body.scrollTop, mode: null };
  }, { passive: true });
  body.addEventListener("touchmove", (e) => {
    if (!touch) return;
    const y = e.touches[0].clientY, dy = y - touch.y0;
    if (!touch.mode) {
      const up = sheet.snap !== "full" && dy < -8, down = touch.top <= 0 && dy > 8;
      if ((up || down) && document.activeElement !== $("#search")) { touch.mode = "drag"; start(touch.y0, touch.t0, true); }
      else if (Math.abs(dy) > 10) touch.mode = "scroll";
    }
    if (touch.mode === "drag") { e.preventDefault(); move(y, e.timeStamp); }
  }, { passive: false });
  for (const ev of ["touchend", "touchcancel"]) body.addEventListener(ev, (e) => { if (touch?.mode === "drag") end(e.timeStamp); touch = null; });

  // The search field: a tap types, a swipe moves the sheet.
  const field = $(".search");
  let swipe = null;
  field.addEventListener("touchstart", (e) => {
    swipe = isMobile() && e.touches.length === 1 && document.activeElement !== $("#search")
      ? { y0: e.touches[0].clientY, t0: e.timeStamp, on: false } : null;
  }, { passive: true });
  field.addEventListener("touchmove", (e) => {
    if (!swipe) return;
    const y = e.touches[0].clientY;
    if (!swipe.on && Math.abs(y - swipe.y0) > 8) { swipe.on = true; start(swipe.y0, swipe.t0, true); }
    if (swipe.on) { e.preventDefault(); move(y, e.timeStamp); }
  }, { passive: false });
  for (const ev of ["touchend", "touchcancel"]) field.addEventListener(ev, (e) => { if (swipe?.on) end(e.timeStamp); swipe = null; });

  $("#search").addEventListener("focus", () => {
    exitTo = null;
    if (!isMobile()) return;
    if (!kbClosing) sheet.beforeSearch = sheet.snap;
    sheet.set("full", { recenter: false });
  });
  $("#map-pill").addEventListener("click", () => sheet.set("peek"));
  mobileQuery.addEventListener("change", () => { sheet.set(sheet.snap); refitMinZoom(); });
  // Turning the phone re-fits the zoom-out limit (not every resize: the keyboard resizes the window too).
  screen.orientation?.addEventListener("change", () => setTimeout(refitMinZoom, 300));
  // On a desktop, resizing the window changes the space beside the panel.
  let refit = 0;
  window.addEventListener("resize", () => { if (!isMobile()) { clearTimeout(refit); refit = setTimeout(refitMinZoom, 150); } });
  let resizing = 0;
  window.addEventListener("resize", () => {
    cancelAnimationFrame(resizing);
    resizing = requestAnimationFrame(() => {
      // The keyboard opening or closing resizes the window on some phones: the sheet waits for it.
      if (!kbClosing && document.activeElement !== $("#search")) sheet.set(sheet.snap);
    });
  });
  sheet.set("peek");
}

// ═══════════════════════════════════════════════════════════════════════════
// Events
// ═══════════════════════════════════════════════════════════════════════════

function bindUI() {
  $("#divisions").addEventListener("click", (e) => {
    const b = e.target.closest("[data-div]");
    if (!b) return;
    state.division = b.dataset.div;
    state.gym = state.fighter = null;
    pulse?.remove();
    refreshGyms();
    render();
    writeHash(false);
    b.scrollIntoView({ inline: "nearest", block: "nearest", behavior: reducedMotion ? "auto" : "smooth" });
    if (isMobile() && sheet.snap === "peek") sheet.set("half");
  });
  $(".tabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-tab]");
    if (!b) return;
    state.tab = b.dataset.tab;
    hist.gym = null;
    state.gym = state.fighter = null;
    clearQuery();
    pulse?.remove();
    render();
    $("#panel-body").scrollTop = 0;
    writeHash(false);
    if (isMobile() && sheet.snap === "peek") sheet.set("half");
  });
  // Results update on the next frame after a keystroke: no fixed delay, and fast typing is coalesced.
  const search = $("#search"), clear = $("#search-clear");
  let frame = 0;
  const clearQuery = () => {
    cancelAnimationFrame(frame);
    search.value = state.query = "";
    clear.hidden = true;
  };
  search.addEventListener("input", () => {
    clear.hidden = !search.value;
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      state.query = search.value;
      state.gym = state.fighter = null;
      render();
      $("#panel-body").scrollTop = 0;
    });
  });
  // While the field has focus it is never hidden (see .panel.searching and .panel.kb in styles.css).
  const panel = $("#panel"), vv = window.visualViewport;
  syncSearching = () => {
    const typing = document.activeElement === search, kb = (typing || kbClosing) && isMobile();
    panel.classList.toggle("searching", typing);
    if (kb !== panel.classList.contains("kb")) {
      // Into or out of the typing layout: slide between the two positions instead of jumping.
      const before = panel.getBoundingClientRect().top;
      panel.classList.add("dragging");
      panel.classList.toggle("kb", kb);
      if (!kb) {
        const target = exitTo || sheet.snap;
        exitTo = null;
        sheet.set(target, { recenter: !picking });
        picking = false;
      }
      if (kb && vv) pinAboveKeyboard();
      slidePanel(before, kb ? 260 : 380);
      syncMapPill();
    }
    panel.classList.toggle("kb-closing", kb && kbClosing);
    clear.hidden = !search.value;
    if (kb && vv) pinAboveKeyboard();
  };
  const pinAboveKeyboard = () => {
    // Pin the panel to the visible area above the on-screen keyboard, wherever the browser scrolled it.
    panel.style.setProperty("--kb-top", vv.offsetTop + "px");
    panel.style.setProperty("--kb-h", vv.height + "px");
  };
  search.addEventListener("focus", syncSearching);
  search.addEventListener("blur", onSearchBlur);
  // Cancel: clear the search, put the keyboard away and go back to where you were.
  const cancel = $("#search-cancel");
  cancel.addEventListener("pointerdown", (e) => e.preventDefault()); // decide the exit before the field blurs
  cancel.addEventListener("click", () => {
    clearQuery();
    render();
    exitTo = sheet.beforeSearch || "half";
    if (document.activeElement === search) search.blur(); else onSearchBlur();
  });
  vv?.addEventListener("resize", syncSearching);
  vv?.addEventListener("scroll", syncSearching);

  // × clears the search and keeps typing (the keyboard stays up).
  clear.addEventListener("pointerdown", (e) => e.preventDefault()); // don't steal focus from the field
  clear.addEventListener("click", () => {
    clearQuery();
    render();
    $("#panel-body").scrollTop = 0;
    if (document.activeElement !== search) search.focus();
  });
  search.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      const first = $("#view-list [data-fighter], #view-list [data-gym]");
      if (first) openResult(first); else search.blur();
    } else if (e.key === "Escape") {
      clearQuery();
      render();
    }
  });
  // Touching a result while typing must not move focus off the field yet: that would end the typing
  // layout, the list would jump, and the tap would land on something else. The click handler below
  // then closes the keyboard and opens the result.
  // Phones can also drop the "click" that follows a tap while the keyboard is up, so while typing a
  // result opens as soon as the finger lifts (unless the finger moved: that was a scroll).
  const RESULT = "[data-gym], [data-fighter], [data-back]";
  let tap = null, tappedAt = 0;
  const body = $("#panel-body");
  body.addEventListener("pointerdown", (e) => {
    const row = e.target.closest(RESULT);
    if (document.activeElement !== search || !row) return;
    e.preventDefault();
    tap = { row, x: e.clientX, y: e.clientY, id: e.pointerId };
  });
  body.addEventListener("pointercancel", () => { tap = null; });
  body.addEventListener("pointerup", (e) => {
    const t = tap;
    tap = null;
    if (!t || e.pointerId !== t.id || Math.hypot(e.clientX - t.x, e.clientY - t.y) > 12) return;
    tappedAt = performance.now();
    openResult(t.row);
  });
  // Opens a result picked while typing: shown at once, the sheet and map move once the keyboard is down.
  const openResult = (el) => {
    if (document.activeElement === search) {
      picking = true;
      exitTo = "half";
      search.blur();
    }
    if (el.matches("[data-back]")) return clearSelection();
    if (el.matches("[data-gym]")) return selectGym(el.dataset.gym, null, { push: true });
    if (el.matches("[data-fighter]")) return selectFighter(el.dataset.fighter, { push: true });
  };
  body.addEventListener("click", (e) => {
    if (performance.now() - tappedAt < 700 && e.target.closest(RESULT)) return; // already opened on pointerup
    // Picking a result while typing: put the keyboard away, then move the map.
    const typed = document.activeElement === search && e.target.closest(RESULT);
    if (typed) return openResult(typed);
    if (e.target.closest("[data-live]")) return setMonth(null);
    if (e.target.closest("[data-hist-back]")) { hist.gym = null; render(); return; }
    const hg = e.target.closest("[data-hgym]");
    if (hg) return openHistGym(hg.dataset.hgym);
    const back = e.target.closest("[data-back]");
    if (back) return clearSelection();
    const g = e.target.closest("[data-gym]");
    if (g) return selectGym(g.dataset.gym, null, { push: true });
    const f = e.target.closest("[data-fighter]");
    if (f) return selectFighter(f.dataset.fighter, { push: true });
  });
  $("#btn-reset").addEventListener("click", () => { clearSelection(); flyHome(); });
  $("#legend").addEventListener("click", (e) => {
    const el = e.currentTarget;
    el.setAttribute("aria-expanded", el.getAttribute("aria-expanded") !== "true");
  });
  // Clock button: a menu of the saved months.
  $("#btn-history").addEventListener("click", () => historyMenu($("#history-menu").hidden));
  $("#history-menu").addEventListener("click", (e) => {
    const b = e.target.closest("[data-month]");
    if (!b) return;
    historyMenu(false);
    if ((b.dataset.month || null) !== state.month) setMonth(b.dataset.month || null);
  });
  document.addEventListener("pointerdown", (e) => {
    if (!$("#history-menu").hidden && !e.target.closest("#history-menu, #btn-history")) historyMenu(false);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("#history-menu").hidden) { historyMenu(false); $("#btn-history").focus(); return; }
    if (e.key === "Escape" && (state.gym || state.fighter) && document.activeElement !== search) clearSelection();
    if (e.key === "/" && document.activeElement !== search) { e.preventDefault(); search.focus(); }
  });
  window.addEventListener("popstate", () => readHash());
}

// ═══════════════════════════════════════════════════════════════════════════
// Boot
// ═══════════════════════════════════════════════════════════════════════════

// One ad space in the panel: pinned above the footer on tall desktop screens, at the end of the
// scrolling content on phones and short screens. Stays hidden until AdSense is configured (assets/ads.js).
function initAds() {
  const box = document.createElement("aside");
  box.id = "ad-panel";
  box.hidden = true;
  box.setAttribute("aria-label", "Advertisement");
  const place = () => {
    if (inlineAdQuery.matches) $("#panel-body").appendChild(box);
    else $("#panel").insertBefore(box, $(".panel-foot"));
  };
  place();
  if (!fillAd(box, "panel", { width: 320, height: 100 })) return;
  inlineAdQuery.addEventListener("change", place);
}

async function boot() {
  const atlasP = fetch("data/atlas.json", { cache: "no-cache" }).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
  const topoP = fetch("data/countries-110m.json").then((r) => r.json());
  let atlas;
  try {
    atlas = await atlasP;
  } catch (err) {
    $("#loader span").textContent = "Couldn't load the map data. Please refresh.";
    throw err;
  }
  state.atlas = atlas;
  indexAtlas(atlas);
  renderHeader();
  renderDivisions();
  bindUI();
  initSheet();
  initAds();
  readHash({ fly: false });

  await createMap();
  if (/^(localhost|127\.0\.0\.1)$/.test(location.hostname) && new URLSearchParams(location.search).has("debug")) window.__map = map;
  addCountries(await topoP);
  addGyms();
  $("#loader").classList.add("done");
  const hasSelection = readHash({ fly: true });
  if (!hasSelection) {
    // The zoom again here: until the globe is set up, the zoom is held to minZoom as a plain number,
    // which is larger than the home view's (see homeZoom).
    map.easeTo({ padding: mapPadding(), zoom: homeZoom(), duration: 0 });
    startSpin();
  }
}

boot();
