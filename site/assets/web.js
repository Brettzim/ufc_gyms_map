// The Fight Web: every fight between the UFC's ranked fighters as one glowing web.
//
// Nodes are the ranked fighters (from atlas.json), coloured by weight class and sized by rank.
// A line joins two fighters who have fought (records from fights.json, read from Wikipedia);
// sparks run along it from the winner to the loser. "MMA Math" finds the shortest chain of wins
// from one fighter to another through everyone in their records, ranked or not.
//
// Tap a fighter to light up their fights; then press and hold another fighter for a second for
// MMA Math. Fighters can be dragged around, and their fights pull the rest of the web along.
//
// The layout is a small force simulation (no library): fighters repel, fights pull them together,
// and each weight class has a home on a ring, so divisions form clusters joined by the fighters
// who moved between them.

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const flag = (cc) => (cc && cc.length === 2 ? String.fromCodePoint(...[...cc.toUpperCase()].map((c) => 0x1f1a5 + c.charCodeAt(0))) : "");
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

const WIN = "#ff7a4d", LOSS = "#6aa8ff", GOLD = "#f6c453";
// Divisions (names, colours, order) come from atlas.json, the one list (pipeline/common.py).
// Round the ring: men heaviest to lightest, then women lightest to heaviest, so the two
// flyweight-ish classes sit side by side.
let COLORS = {}, RING = [];
const setDivisions = (divs) => {
  COLORS = Object.fromEntries(divs.map((d) => [d.id, d.color || "#ccc"]));
  RING = [...divs.filter((d) => d.gender !== "women"), ...divs.filter((d) => d.gender === "women").reverse()].map((d) => d.id);
};

const state = { division: "all", selected: null, path: null, a: null, b: null, showAll: false };
let atlas, fightsData, nodes = [], byId = {}, edges = [], fightsOf = {}, nameOf = {}, winsGraph = {};

// ═══════════════════════════════════════════════════════════════════════════
// Data
// ═══════════════════════════════════════════════════════════════════════════

const rankVal = (r) => (r === "C" ? 0 : Number(r) || 99);

function build() {
  // Ranked fighters and their ranks (a fighter can be ranked in two divisions and on a P4P list).
  const ranks = {};
  for (const d of atlas.divisions) for (const x of d.ranks) (ranks[x.f] ||= []).push({ d: d.id, name: d.name, short: d.short, r: x.r });
  for (const d of atlas.p4p || []) for (const x of d.ranks || []) (ranks[x.f] ||= []).push({ d: d.id, name: d.name, r: x.r, p4p: true });
  for (const [fid, rs] of Object.entries(ranks)) {
    const f = atlas.fighters[fid];
    if (!f) continue;
    const div = rs.filter((x) => !x.p4p).sort((a, b) => rankVal(a.r) - rankVal(b.r))[0];
    if (!div) continue;
    const best = Math.min(...rs.filter((x) => !x.p4p).map((x) => rankVal(x.r)));
    const n = {
      id: fid, name: f.name, cc: f.cc, f, ranks: rs, div: div.d, color: COLORS[div.d] || "#ccc",
      champ: rs.some((x) => x.r === "C" && !x.p4p), p4p: rs.some((x) => x.p4p),
      r: best === 0 ? 9.5 : 3.6 + (16 - Math.min(best, 15)) * 0.33, x: 0, y: 0, vx: 0, vy: 0, deg: 0, seed: Math.random() * 6.28,
    };
    nodes.push(n);
    byId[fid] = n;
    nameOf[fid] = f.name;
  }
  Object.assign(nameOf, Object.fromEntries(Object.entries(fightsData.others || {})));

  // Fights between two ranked fighters, merged from both records (keyed by the pair and the date).
  const seen = new Map();
  for (const [fid, rows] of Object.entries(fightsData.fights || {})) {
    fightsOf[fid] = rows.map(([res, opp, method, event, date]) => ({ res, opp, method, event, date }));
    for (const x of fightsOf[fid]) {
      // the web of wins used by MMA Math: winner -> loser, through ranked and unranked fighters alike
      if (x.res === "W") (winsGraph[fid] ||= new Map()).set(x.opp, winsGraph[fid]?.get(x.opp) || { ...x, w: fid, l: x.opp });
      if (x.res === "L") (winsGraph[x.opp] ||= new Map()).set(fid, winsGraph[x.opp]?.get(fid) || { ...x, w: x.opp, l: fid });
      if (!byId[x.opp] || !byId[fid]) continue;
      const pair = [fid, x.opp].sort();
      const key = `${pair[0]}|${pair[1]}|${x.date || x.event}`;
      if (seen.has(key)) continue;
      const fight = { a: fid, b: x.opp, res: x.res, method: x.method, event: x.event, date: x.date,
        w: x.res === "W" ? fid : x.res === "L" ? x.opp : null, seed: Math.random() };
      seen.set(key, fight);
    }
  }
  const byPair = new Map();
  for (const fight of seen.values()) {
    const pair = [fight.a, fight.b].sort().join("|");
    if (!byPair.has(pair)) byPair.set(pair, { s: byId[fight.a], t: byId[fight.b], fights: [] });
    byPair.get(pair).fights.push(fight);
  }
  edges = [...byPair.values()];
  for (const e of edges) { e.s.deg++; e.t.deg++; }
  $("#web-stats").textContent = `${nodes.length} ranked fighters · ${seen.size} fights between them`;
}

// ═══════════════════════════════════════════════════════════════════════════
// Layout
// ═══════════════════════════════════════════════════════════════════════════

const anchor = {};
async function layout() {
  const R = 330;
  RING.forEach((d, i) => {
    const a = (i / RING.length) * Math.PI * 2 - Math.PI / 2;
    anchor[d] = { x: Math.cos(a) * R, y: Math.sin(a) * R };
  });
  for (const n of nodes) {
    const a = anchor[n.div] || { x: 0, y: 0 };
    n.x = a.x + (Math.random() - 0.5) * 120;
    n.y = a.y + (Math.random() - 0.5) * 120;
  }
  // About 7M pair checks in all: run them in ~12 ms slices between frames, so a slow phone keeps
  // the loading screen responsive instead of freezing for a few hundred ms.
  for (let i = 0, alpha = 1; i < 420;) {
    const end = performance.now() + 12;
    while (i < 420 && performance.now() < end) { tick(alpha); i++; alpha *= 0.989; }
    if (i < 420) await new Promise(requestAnimationFrame);
  }
  for (const n of nodes) { n.hx = n.x; n.hy = n.y; }
}

function tick(alpha) {
  const N = nodes.length;
  for (let i = 0; i < N; i++) {
    const a = nodes[i];
    for (let j = i + 1; j < N; j++) {
      const b = nodes[j];
      let dx = b.x - a.x, dy = b.y - a.y, d2 = dx * dx + dy * dy;
      if (d2 < 1) { dx = Math.random() - 0.5; dy = Math.random() - 0.5; d2 = 1; }
      if (d2 > 160000) continue;
      const min = a.r + b.r + 10;
      const f = (900 / d2 + (d2 < min * min ? 2.2 : 0)) * alpha;
      const d = Math.sqrt(d2);
      const fx = (dx / d) * f, fy = (dy / d) * f;
      a.vx -= fx; a.vy -= fy; b.vx += fx; b.vy += fy;
    }
  }
  for (const e of edges) {
    const dx = e.t.x - e.s.x, dy = e.t.y - e.s.y, d = Math.hypot(dx, dy) || 1;
    const k = ((d - 58) / d) * 0.035 * alpha * Math.min(e.fights.length, 2);
    e.s.vx += dx * k; e.s.vy += dy * k; e.t.vx -= dx * k; e.t.vy -= dy * k;
  }
  for (const n of nodes) {
    const a = anchor[n.div] || { x: 0, y: 0 };
    n.vx += (a.x - n.x) * 0.011 * alpha - n.x * 0.0015 * alpha;
    n.vy += (a.y - n.y) * 0.011 * alpha - n.y * 0.0015 * alpha;
    n.x += n.vx *= 0.58;
    n.y += n.vy *= 0.58;
  }
}

// ═══════════════════════════════════════════════════════════════════════════
// Rendering
// ═══════════════════════════════════════════════════════════════════════════

const canvas = $("#web"), ctx = canvas.getContext("2d");
let W = 0, H = 0, DPR = 1, cam = { x: 0, y: 0, k: 1 }, camTo = null, hover = null;

function resize() {
  DPR = Math.min(devicePixelRatio || 1, 2);
  W = innerWidth; H = innerHeight;
  canvas.width = W * DPR; canvas.height = H * DPR;
  applySheet();
  draw(performance.now());
}

// Soft glow sprites, one per colour, drawn once and stamped (far cheaper than canvas shadows).
const sprites = {};
function glow(color) {
  if (sprites[color]) return sprites[color];
  const s = document.createElement("canvas");
  s.width = s.height = 64;
  const g = s.getContext("2d"), grad = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, color + "cc"); grad.addColorStop(0.25, color + "55"); grad.addColorStop(1, color + "00");
  g.fillStyle = grad; g.fillRect(0, 0, 64, 64);
  return (sprites[color] = s);
}

const toScreen = (x, y) => [(x - cam.x) * cam.k + W / 2, (y - cam.y) * cam.k + H / 2];
const toWorld = (sx, sy) => [(sx - W / 2) / cam.k + cam.x, (sy - H / 2) / cam.k + cam.y];
const lerp = (a, b, f) => a + (b - a) * f;
const last = (id) => (nameOf[id] || "").split(" ").slice(-1)[0];
const radius = (n) => n.r * Math.max(0.75, Math.min(cam.k, 2.2));

function visible(n) { return state.division === "all" || n.div === state.division || n.ranks.some((r) => r.d === state.division); }

// What is lit: the selected fighter and their opponents, or the MMA Math path.
function focusSet() {
  if (state.path) return new Set(state.path.ids.filter((id) => byId[id]));
  if (!state.selected) return null;
  const s = new Set([state.selected]);
  for (const e of edges) { if (e.s.id === state.selected) s.add(e.t.id); if (e.t.id === state.selected) s.add(e.s.id); }
  return s;
}

// The focus fades in and out instead of snapping: `dim` eases between 0 (everyone lit) and 1
// (only the focus lit), and `shown` keeps the last focus while it fades out.
let dim = 0, shown = { lit: null, sel: null, path: null };

function draw(now) {
  const t = now / 1000;
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const lit = focusSet();
  if (lit) shown = { lit, sel: state.path ? null : state.selected, path: state.path };
  const goal = lit ? 1 : 0;
  dim = reduced || Math.abs(goal - dim) < 0.01 ? goal : dim + (goal - dim) * 0.13;
  if (!lit && dim === 0) shown = { lit: null, sel: null, path: null };
  const L = shown.lit, S = shown.sel;

  const breathe = reduced ? 0 : 1;
  for (const n of nodes) {
    const still = n === press?.n && press.dragging;
    n.dx = n.hx + (still ? 0 : Math.sin(t * 0.6 + n.seed) * 1.6 * breathe);
    n.dy = n.hy + (still ? 0 : Math.cos(t * 0.5 + n.seed * 1.3) * 1.6 * breathe);
    [n.sx, n.sy] = toScreen(n.dx, n.dy);
  }
  const k = cam.k;

  // fights
  ctx.lineCap = "round";
  for (const e of edges) {
    const on = visible(e.s) && visible(e.t);
    const sel = S && (e.s.id === S || e.t.id === S);
    const base = on ? 0.16 : 0.015;
    ctx.globalAlpha = !L ? base : sel ? lerp(base, 0.85, dim) : lerp(base, on ? 0.035 : 0.015, dim);
    let color = "#9aa3b2";
    if (sel) {
      const other = e.s.id === S ? e.t.id : e.s.id;
      const won = e.fights.filter((f) => f.w === S).length, lost = e.fights.filter((f) => f.w === other).length;
      color = won && !lost ? WIN : lost && !won ? LOSS : "#d9dde4";
    }
    ctx.strokeStyle = color;
    ctx.lineWidth = sel ? lerp(1, 1.6, dim) : Math.min(0.6 + e.fights.length * 0.35, 1.8);
    ctx.beginPath(); ctx.moveTo(e.s.sx, e.s.sy); ctx.lineTo(e.t.sx, e.t.sy); ctx.stroke();
  }

  // sparks: one per fight, running from the winner to the loser
  if (!reduced) {
    for (const e of edges) {
      if (!(visible(e.s) && visible(e.t))) continue;
      const sel = S && (e.s.id === S || e.t.id === S);
      const fade = !L ? 1 : sel ? 1 : 1 - dim;
      if (fade < 0.02) continue;
      for (const f of e.fights) {
        if (!f.w) continue;
        const [a, b] = f.w === e.s.id ? [e.s, e.t] : [e.t, e.s];
        const p = (t * 0.32 + f.seed) % 1;
        const x = a.sx + (b.sx - a.sx) * p, y = a.sy + (b.sy - a.sy) * p;
        const size = (sel ? lerp(9, 16, dim) : 9) * Math.min(1.4, Math.max(0.7, k));
        ctx.globalAlpha = (sel ? lerp(0.7, 1, dim) : 0.7) * Math.sin(p * Math.PI) * fade;
        ctx.drawImage(glow(sel && dim > 0.5 ? (f.w === S ? WIN : LOSS) : a.color), x - size / 2, y - size / 2, size, size);
      }
    }
  }

  // the MMA Math chain
  if (shown.path) drawPath(shown.path, t);

  // a held fighter: the challenge line and the ring filling up
  if (hold) drawHold(now);

  // fighters
  for (const n of nodes) {
    const on = visible(n), isLit = !L || L.has(n.id);
    const r = radius(n);
    ctx.globalAlpha = !on ? 0.06 : isLit ? 1 : lerp(1, 0.14, dim);
    const g = r * (n.id === S ? lerp(4.2, 7, dim) : 4.2);
    ctx.drawImage(glow(n.color), n.sx - g / 2, n.sy - g / 2, g, g);
    ctx.fillStyle = n.color;
    ctx.beginPath(); ctx.arc(n.sx, n.sy, r, 0, 6.283); ctx.fill();
    ctx.fillStyle = "rgba(255,255,255,.55)";
    ctx.beginPath(); ctx.arc(n.sx - r * 0.3, n.sy - r * 0.3, r * 0.35, 0, 6.283); ctx.fill();
    if (n.champ) {
      ctx.strokeStyle = GOLD; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(n.sx, n.sy, r + 3.5, 0, 6.283); ctx.stroke();
    }
    if (n.id === state.selected || n.id === hover?.id) {
      ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.5;
      ctx.globalAlpha = 0.6 + 0.4 * Math.sin(t * 4);
      ctx.beginPath(); ctx.arc(n.sx, n.sy, r + (n.champ ? 7 : 5), 0, 6.283); ctx.stroke();
    }
  }

  // names
  ctx.textAlign = "center"; ctx.textBaseline = "top";
  ctx.lineJoin = "round";
  for (const n of nodes) {
    if (!visible(n)) continue;
    const isLit = L && L.has(n.id), always = k > 1.45 || (n.champ && k > 0.55);
    const a = n.id === hover?.id || n.id === hold?.n.id ? 1 : isLit ? Math.max(dim, always ? 1 : 0) : always ? 1 - dim : 0;
    if (a < 0.02) continue;
    ctx.globalAlpha = a;
    const big = n.id === state.selected || n.champ;
    ctx.font = `${big ? 700 : 600} ${big ? 12.5 : 11}px Inter, system-ui, sans-serif`;
    const r = radius(n);
    const label = n.name.split(" ").length > 2 && k < 1.2 && !big ? n.name.split(" ").slice(-1)[0] : n.name;
    ctx.strokeStyle = "rgba(8,9,11,.92)"; ctx.lineWidth = 4;
    ctx.strokeText(label, n.sx, n.sy + r + 6);
    ctx.fillStyle = n.champ ? "#ffe6a6" : "#e8ebef";
    ctx.fillText(label, n.sx, n.sy + r + 6);
  }
  ctx.globalAlpha = 1;
}

// The path: ranked fighters where they sit, unranked ones as ghosts placed between their neighbours.
function pathPoints(path) {
  const ids = path.ids, pts = ids.map((id) => (byId[id] ? { id, x: byId[id].sx, y: byId[id].sy, ghost: false } : null));
  for (let i = 0; i < pts.length; i++) {
    if (pts[i]) continue;
    let p = i - 1; while (p >= 0 && !pts[p]) p--;
    let q = i + 1; while (q < pts.length && !pts[q]) q++;
    const a = pts[p] || pts[q], b = pts[q] || pts[p], f = (i - p) / (q - p);
    const nx = -(b.y - a.y), ny = b.x - a.x, nl = Math.hypot(nx, ny) || 1, off = 48 * (i % 2 ? 1 : -1);
    pts[i] = { id: ids[i], x: a.x + (b.x - a.x) * f + (nx / nl) * off, y: a.y + (b.y - a.y) * f + (ny / nl) * off, ghost: true };
  }
  return pts;
}

function drawPath(path, t) {
  const pts = pathPoints(path);
  path.pts = pts;
  ctx.lineCap = "round"; ctx.lineJoin = "round";
  ctx.globalAlpha = 0.25 * dim; ctx.strokeStyle = WIN; ctx.lineWidth = 9;
  ctx.beginPath(); pts.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y))); ctx.stroke();
  ctx.globalAlpha = 0.95 * dim; ctx.lineWidth = 2.2;
  ctx.beginPath(); pts.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y))); ctx.stroke();
  // a spark travelling the whole chain, winner to loser, hop by hop
  if (pts.length > 1) {
    const hops = pts.length - 1, p = reduced ? 0.5 : (t * 0.45) % hops, i = Math.floor(p), f = p - i;
    const x = pts[i].x + (pts[i + 1].x - pts[i].x) * f, y = pts[i].y + (pts[i + 1].y - pts[i].y) * f;
    ctx.globalAlpha = dim; ctx.drawImage(glow("#ffd2bf"), x - 14, y - 14, 28, 28);
  }
  for (const p of pts.filter((q) => q.ghost)) {
    ctx.globalAlpha = dim; ctx.setLineDash([3, 3]); ctx.strokeStyle = "#c9ced6"; ctx.lineWidth = 1.4;
    ctx.fillStyle = "rgba(12,14,18,.95)";
    ctx.beginPath(); ctx.arc(p.x, p.y, 6, 0, 6.283); ctx.fill(); ctx.stroke(); ctx.setLineDash([]);
    ctx.font = "600 11px Inter, system-ui, sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "top";
    ctx.strokeStyle = "rgba(8,9,11,.92)"; ctx.lineWidth = 4; ctx.strokeText(nameOf[p.id] || "?", p.x, p.y + 10);
    ctx.fillStyle = "#c9ced6"; ctx.fillText(nameOf[p.id] || "?", p.x, p.y + 10);
  }
}

// Holding a second fighter: a line reaches out from the first one and a ring fills for two seconds.
const HOLD_MS = 1000, HOLD_SHOW = 120;
function drawHold(now) {
  const el = now - hold.t0;
  if (el < HOLD_SHOW) return;
  const p = Math.min(1, (el - HOLD_SHOW) / (HOLD_MS - HOLD_SHOW)), a = byId[hold.from], b = hold.n;
  const r = radius(b);
  ctx.globalAlpha = 0.25 + 0.6 * p; ctx.strokeStyle = WIN; ctx.lineWidth = 2; ctx.setLineDash([6, 6]);
  ctx.lineDashOffset = -now / 40;
  ctx.beginPath(); ctx.moveTo(a.sx, a.sy); ctx.lineTo(a.sx + (b.sx - a.sx) * p, a.sy + (b.sy - a.sy) * p); ctx.stroke();
  ctx.setLineDash([]); ctx.lineDashOffset = 0;
  const g = r * (5 + 6 * p);
  ctx.globalAlpha = 0.5 + 0.5 * p; ctx.drawImage(glow(WIN), b.sx - g / 2, b.sy - g / 2, g, g);
  ctx.globalAlpha = 0.25; ctx.strokeStyle = "#fff"; ctx.lineWidth = 3.5;
  ctx.beginPath(); ctx.arc(b.sx, b.sy, r + 10, 0, 6.283); ctx.stroke();
  ctx.globalAlpha = 1; ctx.strokeStyle = WIN; ctx.lineCap = "round";
  ctx.beginPath(); ctx.arc(b.sx, b.sy, r + 10, -Math.PI / 2, -Math.PI / 2 + p * 6.283); ctx.stroke();
  ctx.font = "700 12px Inter, system-ui, sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "bottom";
  const label = `Can ${last(hold.from)} beat ${last(b.id)}?`;
  ctx.strokeStyle = "rgba(8,9,11,.92)"; ctx.lineWidth = 4; ctx.strokeText(label, b.sx, b.sy - r - 16);
  ctx.fillStyle = "#ffd2bf"; ctx.fillText(label, b.sx, b.sy - r - 16);
}

// ═══════════════════════════════════════════════════════════════════════════
// Animation loop: camera glide, physics while a fighter is dragged, the focus fade
// ═══════════════════════════════════════════════════════════════════════════

let frameReq = 0, simAlpha = 0;
function simulate() {
  tick(simAlpha);
  for (const n of nodes) {
    if (n.fx != null) { n.x = n.fx; n.y = n.fy; n.vx = n.vy = 0; }
    n.hx = n.x; n.hy = n.y;
  }
  if (!press?.dragging) simAlpha *= 0.93;
  if (simAlpha < 0.004) simAlpha = 0;
}
// The camera floats like the globe map: a flicked pan keeps gliding, a pinch keeps zooming a little
// after the fingers lift, and wheel zoom eases to where it's heading. All of it is time-based, so it
// feels the same at any frame rate.
const K_MIN = 0.25, K_MAX = 6, LK_MIN = Math.log(K_MIN), LK_MAX = Math.log(K_MAX);
const clampK = (k) => Math.max(K_MIN, Math.min(K_MAX, k));
let inertia = null, zoomAnim = null, lastT = 0;

// Zoom to k while keeping the world point under the screen point (sx, sy) where it is.
function zoomAround(sx, sy, k) {
  const [wx, wy] = toWorld(sx, sy);
  cam.k = clampK(k);
  cam.x = wx - (sx - W / 2) / cam.k;
  cam.y = wy - (sy - H / 2) / cam.k;
}
function zoomTo(sx, sy, lk) {
  camTo = null; inertia = null;
  lk = Math.max(LK_MIN, Math.min(LK_MAX, lk));
  if (reduced) { zoomAround(sx, sy, Math.exp(lk)); draw(performance.now()); return; }
  zoomAnim = { lk, sx, sy };
  kick();
}

function moveCamera(dt) {
  if (camTo) {
    const e = 1 - Math.exp(-dt / 150);
    cam.x += (camTo.x - cam.x) * e; cam.y += (camTo.y - cam.y) * e; cam.k += (camTo.k - cam.k) * e;
    if (Math.abs(camTo.x - cam.x) < 0.3 && Math.abs(camTo.y - cam.y) < 0.3 && Math.abs(camTo.k - cam.k) < 0.002) { cam = { ...camTo }; camTo = null; }
  }
  if (zoomAnim) {
    const lk = Math.log(cam.k), next = lk + (zoomAnim.lk - lk) * (1 - Math.exp(-dt / 110));
    zoomAround(zoomAnim.sx, zoomAnim.sy, Math.exp(Math.abs(zoomAnim.lk - next) < 0.0008 ? zoomAnim.lk : next));
    if (Math.abs(zoomAnim.lk - Math.log(cam.k)) < 0.0008) zoomAnim = null;
  }
  if (inertia) {
    const m = inertia;
    cam.x -= (m.vx * dt) / cam.k; cam.y -= (m.vy * dt) / cam.k;
    if (m.vlk) zoomAround(m.sx, m.sy, cam.k * Math.exp(m.vlk * dt));
    const f = Math.exp(-dt / 330);
    m.vx *= f; m.vy *= f; m.vlk *= f;
    if (Math.hypot(m.vx, m.vy) < 0.01 && Math.abs(m.vlk) < 0.00003) inertia = null;
  }
}

function loop(now) {
  const dt = lastT ? Math.min(now - lastT, 50) : 16;
  lastT = now;
  moveCamera(dt);
  if (simAlpha) simulate();
  draw(now);
  const busy = camTo || zoomAnim || inertia || simAlpha || hold || (dim !== 0 && dim !== 1);
  frameReq = !document.hidden && (!reduced || busy) ? requestAnimationFrame(loop) : 0;
  if (!frameReq) lastT = 0;
}
const kick = () => { if (!frameReq) frameReq = requestAnimationFrame(loop); };
document.addEventListener("visibilitychange", () => { if (!document.hidden) kick(); });

// The space the header and the panel leave free on screen.
function freeArea() {
  const desktop = W >= 860, hr = $("#web-head").getBoundingClientRect(), pr = panel.hidden ? null : panel.getBoundingClientRect();
  return {
    hr, pr,
    x0: desktop ? hr.right + 16 : 0, x1: desktop && pr ? pr.left - 16 : W,
    y0: desktop ? 0 : hr.bottom + 8, y1: !desktop && pr ? pr.top - 8 : H,
  };
}

// Frame a set of fighters (the "show everyone" button and the weight-class chips).
function fit(list, instant = false) {
  if (!list.length) return;
  const xs = list.map((n) => n.hx), ys = list.map((n) => n.hy);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const f = freeArea();
  const availW = Math.max(f.x1 - f.x0 - 60, 120), availH = Math.max(f.y1 - f.y0 - 90, 120);
  const k = Math.max(0.25, Math.min(availW / Math.max(maxX - minX, 60), availH / Math.max(maxY - minY, 60), 3));
  const target = { k, x: (minX + maxX) / 2 - ((f.x0 + f.x1) / 2 - W / 2) / k, y: (minY + maxY) / 2 - ((f.y0 + f.y1) / 2 - H / 2) / k };
  if (instant || reduced) { cam = target; camTo = null; draw(performance.now()); } else camTo = target;
  kick();
}

// Keep fighters in view without cutting in: if any of them is off screen or under the header or the
// panel, glide just enough to show them. It pans, zooms out only when they don't fit, never zooms in.
function reveal(list) {
  list = list.filter(Boolean);
  if (!list.length) return;
  const f = freeArea(), base = camTo || cam, pad = 56;
  const inside = (r, x, y) => r && x > r.left - pad && x < r.right + pad && y > r.top - pad && y < r.bottom + pad;
  const hidden = (n) => {
    const x = (n.hx - base.x) * base.k + W / 2, y = (n.hy - base.y) * base.k + H / 2;
    return x < pad || y < pad || x > W - pad || y > H - pad || inside(f.hr, x, y) || inside(f.pr, x, y);
  };
  if (!list.some(hidden)) return;
  const xs = list.map((n) => n.hx), ys = list.map((n) => n.hy);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const aw = Math.max(f.x1 - f.x0 - 80, 100), ah = Math.max(f.y1 - f.y0 - 80, 100);
  const k = Math.max(0.25, Math.min(base.k, aw / Math.max(maxX - minX, 1), ah / Math.max(maxY - minY, 1)));
  const target = { k, x: (minX + maxX) / 2 - ((f.x0 + f.x1) / 2 - W / 2) / k, y: (minY + maxY) / 2 - ((f.y0 + f.y1) / 2 - H / 2) / k };
  if (reduced) { cam = target; camTo = null; } else camTo = target;
  kick();
}

// ═══════════════════════════════════════════════════════════════════════════
// Interaction: pan, zoom, pinch, tap, drag a fighter, hold a fighter for MMA Math
// ═══════════════════════════════════════════════════════════════════════════

const pointers = new Map();
let pan = null, pinch = null, press = null, hold = null, moved = 0, consumed = false;
let samples = [], pinchEnd = null, lastTap = null;

// The last ~100 ms of a gesture (screen focus point and zoom), to measure how fast it was going.
function sample(x, y) {
  const t = performance.now();
  samples.push({ t, x, y, lk: Math.log(cam.k) });
  while (samples.length > 2 && t - samples[0].t > 100) samples.shift();
}
function velocity() {
  const a = samples[0], b = samples[samples.length - 1], t = performance.now();
  if (!a || a === b || t - b.t > 60) return null;
  const dt = Math.max(b.t - a.t, 8);
  let vx = (b.x - a.x) / dt, vy = (b.y - a.y) / dt;
  const sp = Math.hypot(vx, vy), cap = 2.2;
  if (sp > cap) { vx *= cap / sp; vy *= cap / sp; }
  return { vx, vy, vlk: Math.max(-0.0015, Math.min(0.0015, (b.lk - a.lk) / dt)), sx: b.x, sy: b.y };
}

function nodeAt(sx, sy) {
  let best = null, bd = Infinity;
  for (const n of nodes) {
    if (!visible(n)) continue;
    const d = Math.hypot(n.sx - sx, n.sy - sy), r = radius(n) + 9;
    if (d < r && d < bd) { best = n; bd = d; }
  }
  return best;
}
function ghostAt(sx, sy) {
  return state.path?.pts?.find((p) => p.ghost && Math.hypot(p.x - sx, p.y - sy) < 14) || null;
}

function startHold(from, n) {
  hold = { from, n, t0: performance.now(), timer: setTimeout(() => {
    const h = hold;
    hold = null; press = null; consumed = true;
    canvas.classList.remove("dragging");
    navigator.vibrate?.(18);
    runMath(h.from, h.n.id);
  }, HOLD_MS) };
  kick();
}
function cancelHold() { if (hold) { clearTimeout(hold.timer); hold = null; kick(); } }

canvas.addEventListener("contextmenu", (e) => e.preventDefault());
canvas.addEventListener("pointerdown", (e) => {
  canvas.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  camTo = null; inertia = null; zoomAnim = null;
  if (pointers.size === 1) {
    moved = 0; consumed = false; samples = []; pinchEnd = null;
    const n = nodeAt(e.clientX, e.clientY);
    if (n) {
      const [wx, wy] = toWorld(e.clientX, e.clientY);
      press = { n, ox: n.hx - wx, oy: n.hy - wy, dragging: false };
      if (state.selected && state.selected !== n.id) startHold(state.selected, n);
    } else { pan = { x: e.clientX, y: e.clientY, cx: cam.x, cy: cam.y }; sample(e.clientX, e.clientY); }
  } else if (pointers.size === 2) {
    cancelHold();
    if (press?.dragging) canvas.classList.remove("dragging");
    press = null; pan = null; samples = [];
    const [a, b] = [...pointers.values()];
    pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), k: cam.k, mid: toWorld((a.x + b.x) / 2, (a.y + b.y) / 2) };
    sample((a.x + b.x) / 2, (a.y + b.y) / 2);
  }
});
canvas.addEventListener("pointermove", (e) => {
  if (!pointers.has(e.pointerId)) {
    const n = nodeAt(e.clientX, e.clientY);
    if (n !== hover) { hover = n; canvas.classList.toggle("pointing", Boolean(n)); kick(); if (reduced) draw(performance.now()); }
    return;
  }
  const p = pointers.get(e.pointerId);
  moved += Math.hypot(e.clientX - p.x, e.clientY - p.y);
  p.x = e.clientX; p.y = e.clientY;
  if (pinch && pointers.size === 2) {
    const [a, b] = [...pointers.values()];
    const k = clampK(pinch.k * Math.hypot(a.x - b.x, a.y - b.y) / pinch.d);
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
    cam.k = k; cam.x = pinch.mid[0] - (mx - W / 2) / k; cam.y = pinch.mid[1] - (my - H / 2) / k;
    sample(mx, my);
  } else if (press) {
    if (!press.dragging && moved > 8) { press.dragging = true; cancelHold(); canvas.classList.add("dragging"); }
    if (press.dragging) {
      // drag the fighter: it stays where it's dropped, and its fights pull the others along
      const [wx, wy] = toWorld(e.clientX, e.clientY), n = press.n;
      n.fx = n.x = wx + press.ox; n.fy = n.y = wy + press.oy;
      simAlpha = 0.3;
    }
  } else if (pan) {
    canvas.classList.add("dragging");
    cam.x = pan.cx - (e.clientX - pan.x) / cam.k;
    cam.y = pan.cy - (e.clientY - pan.y) / cam.k;
    sample(e.clientX, e.clientY);
  }
  if (reduced) draw(performance.now());
  kick();
});
const up = (e) => {
  const wasTap = pointers.size === 1 && moved < 8 && !pinch && !consumed;
  const pressed = press;
  pointers.delete(e.pointerId);
  if (pinch && pointers.size === 1) {
    // a pinch ending: remember how it was moving, and carry on panning with the finger that's left
    pinchEnd = { t: performance.now(), v: velocity() };
    pinch = null;
    const [rest] = [...pointers.values()];
    pan = { x: rest.x, y: rest.y, cx: cam.x, cy: cam.y };
    samples = [];
    sample(rest.x, rest.y);
  }
  if (pointers.size === 0) {
    // let go: keep gliding (and zooming, if this was a pinch) and slow down, like the globe
    const v = pinchEnd && performance.now() - pinchEnd.t < 150 ? pinchEnd.v : pan && moved >= 8 ? velocity() : null;
    if (v && !reduced && e.type !== "pointercancel") { inertia = { ...v, vlk: pinchEnd ? v.vlk : 0 }; }
    pan = null; press = null; pinch = null; pinchEnd = null; samples = [];
    canvas.classList.remove("dragging");
  }
  cancelHold();
  kick();
  if (!wasTap || e.type === "pointercancel") return;
  const n = pressed?.n || nodeAt(e.clientX, e.clientY);
  if (n) { lastTap = null; return select(n.id); }
  if (ghostAt(e.clientX, e.clientY)) return;
  // double tap on empty space zooms in there
  const now = performance.now();
  if (lastTap && now - lastTap.t < 320 && Math.hypot(e.clientX - lastTap.x, e.clientY - lastTap.y) < 30) {
    lastTap = null;
    return zoomTo(e.clientX, e.clientY, Math.log(cam.k) + Math.log(2));
  }
  lastTap = { t: now, x: e.clientX, y: e.clientY };
  if (state.selected) select(null);
};
canvas.addEventListener("pointerup", up);
canvas.addEventListener("pointercancel", up);
canvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  // trackpad pinches arrive as ctrl+wheel with small steps; mouse wheels in bigger notches
  const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? H : 1;
  const delta = -e.deltaY * unit * (e.ctrlKey ? 0.01 : 0.0016);
  zoomTo(e.clientX, e.clientY, (zoomAnim ? zoomAnim.lk : Math.log(cam.k)) + delta);
}, { passive: false });

const zoomBy = (f) => zoomTo(W / 2, H / 2, (zoomAnim ? zoomAnim.lk : Math.log(cam.k)) + Math.log(f));
$("#zoom-in").addEventListener("click", () => zoomBy(1.5));
$("#zoom-out").addEventListener("click", () => zoomBy(1 / 1.5));
$("#zoom-fit").addEventListener("click", () => fit(nodes.filter(visible)));

// ═══════════════════════════════════════════════════════════════════════════
// Fighter panel
// ═══════════════════════════════════════════════════════════════════════════

const panel = $("#web-panel");
// On phones the card is a bottom sheet with three heights: "peek" (just the title), "mid" (a fighter's
// card down to the MMA Math box, where a tap opens it) and "full" (their record too). Drag the handle
// between them, or tap it. On desktop the card is a sidebar and shows everything.
let sheetState = "mid", sheet = null, sheetClick = false;
const phone = () => W < 860;

function sheetHeights() {
  const body = panel.querySelector(".wp-body"), grab = panel.querySelector(".wp-grab");
  const safe = Math.max(0, parseFloat(getComputedStyle(body).paddingBottom) - 16);
  const end = body.lastElementChild;
  const content = end ? end.offsetTop + end.offsetHeight + parseFloat(getComputedStyle(body).paddingBottom) : grab.offsetHeight;
  const full = Math.min(Math.ceil(content), Math.round(innerHeight * 0.8));
  const vs = body.querySelector(".wp-vs");
  const mid = Math.min(full, vs ? Math.ceil(vs.offsetTop + vs.offsetHeight + 12 + safe) : full);
  return { peek: Math.min(Math.round(76 + safe), mid), mid, full };
}
function applySheet() {
  if (panel.hidden) return;
  if (!phone()) { panel.style.height = ""; panel.dataset.sheet = "full"; return; }
  panel.style.height = `${sheetHeights()[sheetState]}px`;
  panel.dataset.sheet = sheetState;
}
function setSheet(s) { if (sheetState !== s) { sheetState = s; applySheet(); } }

// want: the height to open at ("mid" or "full"), or "keep" to stay as it is. A tucked-away card stays
// tucked while you tap around the web.
function openPanel(html, want = "mid") {
  const wasOpen = !panel.hidden;
  panel.innerHTML = `<div class="wp-grab" aria-hidden="true"><span></span></div>
    <button type="button" class="wp-close" aria-label="Close">✕</button><div class="wp-body">${html}</div>`;
  panel.hidden = false;
  document.body.classList.add("panel-open");
  if (!wasOpen) sheetState = want === "keep" ? "mid" : want;
  else if (want !== "keep" && sheetState !== "peek") sheetState = want;
  applySheet();
}
function closePanel() { panel.hidden = true; panel.style.height = ""; document.body.classList.remove("panel-open"); }

panel.addEventListener("pointerdown", (e) => {
  if (!phone() || !e.target.closest(".wp-grab")) return;
  panel.setPointerCapture(e.pointerId);
  panel.style.transition = "none";
  sheet = { y: e.clientY, dy: 0, start: panel.offsetHeight, from: sheetState, h: sheetHeights() };
});
panel.addEventListener("pointermove", (e) => {
  if (!sheet) return;
  sheet.dy = e.clientY - sheet.y;
  panel.style.height = `${Math.max(sheet.h.peek, Math.min(sheet.h.full, sheet.start - sheet.dy))}px`;
});
const sheetUp = () => {
  if (!sheet) return;
  const { dy, start, from, h } = sheet;
  sheet = null; sheetClick = true;
  setTimeout(() => { sheetClick = false; }, 400);
  panel.style.transition = "";
  let next = from;
  if (Math.abs(dy) < 6) {
    next = from === "peek" ? "mid" : from === "mid" ? "full" : "mid";
    if (Math.abs(h[next] - h[from]) < 4) next = from === "peek" ? "full" : "peek";
  } else if (Math.abs(dy) >= 30) {
    const cur = start - dy, up = dy < 0;
    const options = ["peek", "mid", "full"].filter((s) => (up ? h[s] > start + 4 : h[s] < start - 4));
    if (options.length) next = options.reduce((a, b) => (Math.abs(h[b] - cur) < Math.abs(h[a] - cur) ? b : a));
  }
  sheetState = next;
  applySheet();
};
panel.addEventListener("pointerup", sheetUp);
panel.addEventListener("pointercancel", sheetUp);

function rankText(n) {
  return n.ranks.map((x) => (x.r === "C" ? `${x.name} Champion` : `${x.name} #${x.r}`)).join(" · ");
}
const fmtDate = (d) => (d ? new Date(d + "T12:00:00Z").toLocaleDateString("en-US", { month: "short", year: "numeric" }) : "");
const oppHtml = (id) => (byId[id]
  ? `<button type="button" class="opp" data-pick="${esc(id)}">${flag(byId[id].cc)} ${esc(nameOf[id])}</button>`
  : `<span class="opp">${esc(nameOf[id] || "Unknown")}</span>`);

function fighterPanel(id) {
  const n = byId[id], rows = fightsOf[id] || [];
  const ranked = rows.filter((x) => byId[x.opp]);
  const gym = atlas.gyms[n.f.gym];
  const list = (state.showAll ? rows : ranked).map((x) => `<li>
      <span class="res ${esc(x.res)}">${esc(x.res)}</span>
      ${oppHtml(x.opp)}
      <span class="how">${esc([x.method, x.event, fmtDate(x.date)].filter(Boolean).join(" · "))}</span>
    </li>`).join("");
  return `<div class="wp-name"><span>${flag(n.cc)}</span><h2>${esc(n.name)}</h2></div>
    <p class="wp-sub">${esc(rankText(n))}${n.f.record ? ` · ${esc(n.f.record)}` : ""}</p>
    ${gym ? `<p class="wp-sub">Trains at <a href="../#gym=${esc(n.f.gym)}&fighter=${esc(id)}">${esc(gym.name)}</a></p>` : ""}
    <div class="wp-vs web-search">
      <input id="qv" type="search" placeholder="Can ${esc(last(id))} beat…" autocomplete="off" enterkeyhint="go" aria-label="MMA Math: can ${esc(n.name)} beat…">
      <ul class="web-results inline" id="qv-results" role="listbox" hidden></ul>
      <button type="button" class="wp-ask" data-ask>Can ${esc(last(id))} beat…</button>
    </div>
    <div class="wp-label">${state.showAll ? `All ${rows.length} pro fights` : "Fights with ranked fighters"}</div>
    ${list ? `<ul class="wp-fights">${list}</ul>` : `<p class="wp-empty">${rows.length ? "None of their fights so far were against someone ranked now." : "No fight record found for this fighter yet."}</p>`}
    ${rows.length > ranked.length ? `<button type="button" class="wp-more" data-all>${state.showAll ? "Only ranked opponents" : `Show all ${rows.length} pro fights`}</button>` : ""}
    ${gym ? `<div class="wp-actions"><a class="ghost" href="../#gym=${esc(n.f.gym)}&fighter=${esc(id)}">Gym on the map</a></div>` : ""}`;
}

function showFighter(id, want = "mid") {
  openPanel(fighterPanel(id), want);
  searchBox($("#qv"), $("#qv-results"), (other) => runMath(id, other), { skip: id });
}

// On phones, "Can X beat…" opens a search pinned to the top of the screen. A box low on the screen
// makes the keyboard slide the whole page up (and the card with it); one at the top never moves.
const ask = $("#web-ask"), askInput = $("#qa");
function openAsk() {
  const id = state.selected;
  if (!id) return;
  askInput.value = "";
  askInput.placeholder = `Can ${last(id)} beat…`;
  askInput.setAttribute("aria-label", `MMA Math: can ${nameOf[id]} beat…`);
  $("#qa-results").hidden = true;
  ask.hidden = false;
  askInput.focus();
}
function closeAsk() {
  if (ask.hidden) return;
  ask.hidden = true;
  askInput.blur();
  scrollTo(0, 0);
}
searchBox(askInput, $("#qa-results"), (other) => { const a = state.selected; closeAsk(); runMath(a, other); },
  { skip: () => state.selected, keepOpen: true });
$("#ask-cancel").addEventListener("click", closeAsk);
askInput.addEventListener("keydown", (e) => { if (e.key === "Escape") closeAsk(); });

function select(id) {
  state.selected = id;
  state.path = null; state.a = state.b = null;
  state.showAll = false;
  if (!id) { closePanel(); setHash(); kick(); return; }
  showFighter(id);
  reveal([byId[id]]);
  setHash();
  kick();
}

panel.addEventListener("click", (e) => {
  if (e.target.closest(".wp-close")) return select(null);
  if (e.target.closest("[data-ask]")) return openAsk();
  if (sheetClick || e.target.closest(".wp-grab")) { sheetClick = false; return; }
  if (phone() && sheetState === "peek") return setSheet("mid");
  const pick = e.target.closest("[data-pick]");
  if (pick) return select(pick.dataset.pick);
  if (e.target.closest("[data-all]")) { state.showAll = !state.showAll; showFighter(state.selected, "keep"); return; }
  if (e.target.closest("[data-swap]")) return runMath(state.b, state.a);
  if (e.target.closest("[data-back]")) return select(state.a);
});

// ═══════════════════════════════════════════════════════════════════════════
// MMA Math
// ═══════════════════════════════════════════════════════════════════════════

// Shortest chain of wins from a to b (breadth-first over winner -> loser).
function chain(a, b) {
  if (a === b) return null;
  const prev = new Map([[a, null]]), queue = [a];
  for (let i = 0; i < queue.length; i++) {
    const cur = queue[i];
    for (const [next] of winsGraph[cur] || []) {
      if (prev.has(next)) continue;
      prev.set(next, cur);
      if (next === b) {
        const ids = [b];
        for (let p = cur; p !== null; p = prev.get(p)) ids.unshift(p);
        return ids;
      }
      queue.push(next);
    }
  }
  return null;
}

function runMath(a, b) {
  if (!byId[a] || !byId[b] || a === b) return;
  state.selected = state.a = a; state.b = b; state.showAll = false;
  const back = `<button type="button" class="ghost" data-back>← ${esc(nameOf[a])}'s fights</button>`;
  const ids = chain(a, b);
  if (!ids) {
    state.path = null;
    const rev = chain(b, a);
    openPanel(`<p class="wp-verdict">No chain of wins</p>
      <p class="wp-empty">On paper, ${esc(nameOf[a])} can't get to ${esc(nameOf[b])} through anyone they've beaten.</p>
      <div class="wp-actions">${rev ? `<button type="button" data-swap>But ${esc(nameOf[b])} beats ${esc(nameOf[a])} in ${rev.length - 1} step${rev.length > 2 ? "s" : ""}: show it</button>` : ""}${back}</div>`, "full");
    reveal([byId[a], byId[b]]);
    setHash(); kick(); return;
  }
  state.path = { ids };
  const steps = ids.slice(0, -1).map((id, i) => ({ w: id, l: ids[i + 1], fight: winsGraph[id].get(ids[i + 1]) }));
  const items = ids.map((id, i) => {
    const s = steps[i];
    const how = s ? `beat ${esc(nameOf[s.l])} by <b>${esc(s.fight.method || "decision")}</b>${s.fight.event ? ` · ${esc(s.fight.event)}` : ""}${s.fight.date ? ` · ${esc(fmtDate(s.fight.date))}` : ""}` : "";
    return `<li class="${byId[id] ? "" : "ghost"}"><div class="who">${byId[id] ? `<button type="button" data-pick="${esc(id)}">${flag(byId[id].cc)} ${esc(nameOf[id])}</button>` : `${esc(nameOf[id])} <span class="how">(unranked)</span>`}</div>${how ? `<div class="how">${how}</div>` : ""}</li>`;
  }).join("");
  const n = ids.length - 1;
  openPanel(`<p class="wp-verdict">${esc(nameOf[a])} beats ${esc(nameOf[b])}</p>
    <p class="wp-sub">…in ${n} step${n > 1 ? "s" : ""} of MMA math. Which, as everyone knows, is how fights work.</p>
    <ul class="wp-chain">${items}</ul>
    <div class="wp-actions"><button type="button" data-swap>Flip it: can ${esc(last(b))} beat ${esc(last(a))}?</button>${back}</div>`, "full");
  reveal(ids.filter((id) => byId[id]).map((id) => byId[id]));
  setHash(); kick();
}

$("#dice").addEventListener("click", () => {
  const pool = nodes.filter((n) => fightsOf[n.id]?.length && visible(n));
  for (let i = 0; i < 120; i++) {
    const a = pool[(Math.random() * pool.length) | 0], b = pool[(Math.random() * pool.length) | 0];
    const ids = a !== b && chain(a.id, b.id);
    if (ids && ids.length >= 3 && ids.length <= 6) return runMath(a.id, b.id);
  }
});

// ═══════════════════════════════════════════════════════════════════════════
// Search, weight classes, links
// ═══════════════════════════════════════════════════════════════════════════

const norm = (s) => s.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
function searchBox(input, list, onPick, { skip = null, keepOpen = false } = {}) {
  let hits = [], active = 0;
  const show = () => {
    const q = norm(input.value.trim()), not = typeof skip === "function" ? skip() : skip;
    hits = q ? nodes.filter((n) => n.id !== not && norm(n.name).includes(q)).sort((a, b) => norm(a.name).indexOf(q) - norm(b.name).indexOf(q)).slice(0, 8) : [];
    active = 0;
    list.innerHTML = hits.map((n, i) => `<li role="option" data-i="${i}" aria-selected="${i === 0}"><i style="background:${n.color}"></i>${flag(n.cc)} ${esc(n.name)}<span>${esc(n.ranks.find((r) => !r.p4p)?.short || "")} ${n.champ ? "C" : "#" + (n.ranks.find((r) => !r.p4p)?.r || "")}</span></li>`).join("");
    list.hidden = !hits.length;
  };
  const pick = (i) => { const n = hits[i]; if (!n) return; list.hidden = true; input.value = keepOpen ? "" : n.name; input.blur(); onPick(n.id); };
  input.addEventListener("input", show);
  input.addEventListener("focus", () => { input.select(); show(); });
  if (!keepOpen) input.addEventListener("blur", () => setTimeout(() => { list.hidden = true; }, 150));
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = (active + (e.key === "ArrowDown" ? 1 : hits.length - 1)) % Math.max(hits.length, 1);
      [...list.children].forEach((li, i) => li.setAttribute("aria-selected", i === active));
    } else if (e.key === "Enter") { e.preventDefault(); pick(active); } else if (e.key === "Escape") { list.hidden = true; input.blur(); }
  });
  list.addEventListener("pointerdown", (e) => { const li = e.target.closest("li"); if (li) { e.preventDefault(); pick(Number(li.dataset.i)); } });
}

function divisionChips() {
  const chips = [`<button type="button" data-div="all" aria-pressed="true">All</button>`]
    .concat(RING.map((id) => { const d = atlas.divisions.find((x) => x.id === id); return d ? `<button type="button" data-div="${id}" aria-pressed="false" title="${esc(d.name)}"><i style="background:${COLORS[id]}"></i>${esc(d.short)}</button>` : ""; }));
  $("#web-divs").innerHTML = chips.join("");
  $("#web-divs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-div]");
    if (!b) return;
    state.division = b.dataset.div;
    document.querySelectorAll("#web-divs button").forEach((x) => x.setAttribute("aria-pressed", x === b));
    fit(nodes.filter(visible));
  });
}

// #f=<fighter> or #a=<fighter>&b=<fighter>, so a fighter or a chain can be shared.
function setHash() {
  const h = state.a && state.b ? `#a=${state.a}&b=${state.b}` : state.selected ? `#f=${state.selected}` : "";
  history.replaceState(null, "", h || location.pathname);
}
function readHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  if (byId[p.get("a")] && byId[p.get("b")]) { runMath(p.get("a"), p.get("b")); return true; }
  const f = p.get("f") || p.get("a");
  if (byId[f]) { select(f); return true; }
  return false;
}


// ═══════════════════════════════════════════════════════════════════════════
// Start
// ═══════════════════════════════════════════════════════════════════════════

async function start() {
  try {
    const [a, f] = await Promise.all([
      fetch("../data/atlas.json", { cache: "no-cache" }).then((r) => r.json()),
      fetch("../data/fights.json", { cache: "no-cache" }).then((r) => r.json()),
    ]);
    atlas = a; fightsData = f;
    setDivisions(a.divisions);
  } catch {
    $("#web-loading").textContent = "Couldn't load the fight data. Try again later.";
    return;
  }
  build();
  await layout();
  divisionChips();
  addEventListener("resize", resize);
  resize();
  fit(nodes, true);
  $("#web-loading").hidden = true;
  readHash();
  kick();
}
start();
