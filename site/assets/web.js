// The Fight Web: every fight between the UFC's ranked fighters as one glowing web.
//
// Nodes are the ranked fighters (from atlas.json), coloured by weight class and sized by rank.
// A line joins two fighters who have fought (records from fights.json, read from Wikipedia);
// sparks run along it from the winner to the loser. "MMA Math" finds the shortest chain of wins
// from one fighter to another through everyone in their records, ranked or not.
//
// The layout is a small force simulation (no library): fighters repel, fights pull them together,
// and each weight class has a home on a ring, so divisions form clusters joined by the fighters
// who moved between them.

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const flag = (cc) => (cc && cc.length === 2 ? String.fromCodePoint(...[...cc.toUpperCase()].map((c) => 0x1f1a5 + c.charCodeAt(0))) : "");
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

const COLORS = {
  heavyweight: "#ff4d3d", "light-heavyweight": "#ff8a3d", middleweight: "#ffc94d", welterweight: "#a3e35b",
  lightweight: "#3fdcae", featherweight: "#38c6ff", bantamweight: "#5d8bff", flyweight: "#a36bff",
  "womens-strawweight": "#ff9ecf", "womens-flyweight": "#e46cff", "womens-bantamweight": "#ff5f9e",
};
const WIN = "#ff7a4d", LOSS = "#6aa8ff", GOLD = "#f6c453";
const RING = ["heavyweight", "light-heavyweight", "middleweight", "welterweight", "lightweight", "featherweight",
  "bantamweight", "flyweight", "womens-strawweight", "womens-flyweight", "womens-bantamweight"];

const state = { mode: "explore", division: "all", selected: null, path: null, a: null, b: null, showAll: false };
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
function layout() {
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
  for (let i = 0, alpha = 1; i < 420; i++, alpha *= 0.989) tick(alpha);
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

function visible(n) { return state.division === "all" || n.div === state.division || n.ranks.some((r) => r.d === state.division); }

// What is lit: the selected fighter and their opponents, or the MMA Math path.
function focusSet() {
  if (state.path) return new Set(state.path.ids.filter((id) => byId[id]));
  if (!state.selected) return null;
  const s = new Set([state.selected]);
  for (const e of edges) { if (e.s.id === state.selected) s.add(e.t.id); if (e.t.id === state.selected) s.add(e.s.id); }
  return s;
}

function draw(now) {
  const t = now / 1000;
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const lit = focusSet();
  const breathe = reduced ? 0 : 1;
  for (const n of nodes) {
    n.dx = n.hx + Math.sin(t * 0.6 + n.seed) * 1.6 * breathe;
    n.dy = n.hy + Math.cos(t * 0.5 + n.seed * 1.3) * 1.6 * breathe;
    [n.sx, n.sy] = toScreen(n.dx, n.dy);
  }
  const k = cam.k;

  // fights
  ctx.lineCap = "round";
  for (const e of edges) {
    const on = visible(e.s) && visible(e.t);
    const sel = state.selected && (e.s.id === state.selected || e.t.id === state.selected) && !state.path;
    const dim = (lit && !sel) || !on;
    if (dim && (!on || lit)) { ctx.globalAlpha = on ? 0.035 : 0.015; } else ctx.globalAlpha = sel ? 0.85 : 0.16;
    let color = "#9aa3b2";
    if (sel) {
      const other = e.s.id === state.selected ? e.t.id : e.s.id;
      const won = e.fights.filter((f) => f.w === state.selected).length, lost = e.fights.filter((f) => f.w === other).length;
      color = won && !lost ? WIN : lost && !won ? LOSS : "#d9dde4";
    }
    ctx.strokeStyle = color;
    ctx.lineWidth = sel ? 1.6 : Math.min(0.6 + e.fights.length * 0.35, 1.8);
    ctx.beginPath(); ctx.moveTo(e.s.sx, e.s.sy); ctx.lineTo(e.t.sx, e.t.sy); ctx.stroke();
  }

  // sparks: one per fight, running from the winner to the loser
  if (!reduced) {
    for (const e of edges) {
      if (!(visible(e.s) && visible(e.t))) continue;
      const sel = state.selected && (e.s.id === state.selected || e.t.id === state.selected) && !state.path;
      if (lit && !sel) continue;
      for (const f of e.fights) {
        if (!f.w) continue;
        const [a, b] = f.w === e.s.id ? [e.s, e.t] : [e.t, e.s];
        const p = (t * 0.32 + f.seed) % 1;
        const x = a.sx + (b.sx - a.sx) * p, y = a.sy + (b.sy - a.sy) * p;
        const size = (sel ? 16 : 9) * Math.min(1.4, Math.max(0.7, k));
        ctx.globalAlpha = (sel ? 1 : 0.7) * Math.sin(p * Math.PI);
        ctx.drawImage(glow(sel ? (f.w === state.selected ? WIN : LOSS) : a.color), x - size / 2, y - size / 2, size, size);
      }
    }
  }

  // the MMA Math chain
  if (state.path) drawPath(t);

  // fighters
  for (const n of nodes) {
    const on = visible(n), isLit = !lit || lit.has(n.id);
    const r = n.r * Math.max(0.75, Math.min(k, 2.2));
    ctx.globalAlpha = !on ? 0.06 : isLit ? 1 : 0.14;
    const g = r * (n.id === state.selected ? 7 : 4.2);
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
  ctx.globalAlpha = 1;
  ctx.textAlign = "center"; ctx.textBaseline = "top";
  ctx.lineJoin = "round";
  for (const n of nodes) {
    const isLit = lit && lit.has(n.id);
    const show = visible(n) && (isLit || n.id === hover?.id || (!lit && (k > 1.45 || (n.champ && k > 0.55))));
    if (!show) continue;
    const big = n.id === state.selected || n.champ;
    ctx.font = `${big ? 700 : 600} ${big ? 12.5 : 11}px Inter, system-ui, sans-serif`;
    const r = n.r * Math.max(0.75, Math.min(k, 2.2));
    const label = n.name.split(" ").length > 2 && k < 1.2 && !big ? n.name.split(" ").slice(-1)[0] : n.name;
    ctx.strokeStyle = "rgba(8,9,11,.92)"; ctx.lineWidth = 4;
    ctx.strokeText(label, n.sx, n.sy + r + 6);
    ctx.fillStyle = n.champ ? "#ffe6a6" : "#e8ebef";
    ctx.fillText(label, n.sx, n.sy + r + 6);
  }
  ctx.globalAlpha = 1;
}

// The path: ranked fighters where they sit, unranked ones as ghosts placed between their neighbours.
function pathPoints() {
  const ids = state.path.ids, pts = ids.map((id) => (byId[id] ? { id, x: byId[id].sx, y: byId[id].sy, ghost: false } : null));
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

function drawPath(t) {
  const pts = pathPoints();
  state.path.pts = pts;
  ctx.lineCap = "round"; ctx.lineJoin = "round";
  ctx.globalAlpha = 0.25; ctx.strokeStyle = WIN; ctx.lineWidth = 9;
  ctx.beginPath(); pts.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y))); ctx.stroke();
  ctx.globalAlpha = 0.95; ctx.lineWidth = 2.2;
  ctx.beginPath(); pts.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y))); ctx.stroke();
  // a spark travelling the whole chain, winner to loser, hop by hop
  if (pts.length > 1) {
    const hops = pts.length - 1, p = reduced ? 0.5 : (t * 0.45) % hops, i = Math.floor(p), f = p - i;
    const x = pts[i].x + (pts[i + 1].x - pts[i].x) * f, y = pts[i].y + (pts[i + 1].y - pts[i].y) * f;
    ctx.globalAlpha = 1; ctx.drawImage(glow("#ffd2bf"), x - 14, y - 14, 28, 28);
  }
  for (const p of pts.filter((q) => q.ghost)) {
    ctx.globalAlpha = 1; ctx.setLineDash([3, 3]); ctx.strokeStyle = "#c9ced6"; ctx.lineWidth = 1.4;
    ctx.fillStyle = "rgba(12,14,18,.95)";
    ctx.beginPath(); ctx.arc(p.x, p.y, 6, 0, 6.283); ctx.fill(); ctx.stroke(); ctx.setLineDash([]);
    ctx.font = "600 11px Inter, system-ui, sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "top";
    ctx.strokeStyle = "rgba(8,9,11,.92)"; ctx.lineWidth = 4; ctx.strokeText(nameOf[p.id] || "?", p.x, p.y + 10);
    ctx.fillStyle = "#c9ced6"; ctx.fillText(nameOf[p.id] || "?", p.x, p.y + 10);
  }
}

let frameReq = 0;
function loop(now) {
  if (camTo) {
    const e = 0.14;
    cam.x += (camTo.x - cam.x) * e; cam.y += (camTo.y - cam.y) * e; cam.k += (camTo.k - cam.k) * e;
    if (Math.abs(camTo.x - cam.x) < 0.3 && Math.abs(camTo.y - cam.y) < 0.3 && Math.abs(camTo.k - cam.k) < 0.002) { cam = { ...camTo }; camTo = null; }
  }
  draw(now);
  frameReq = !document.hidden && (!reduced || camTo) ? requestAnimationFrame(loop) : 0;
}
const kick = () => { if (!frameReq) frameReq = requestAnimationFrame(loop); };
document.addEventListener("visibilitychange", () => { if (!document.hidden) kick(); });

// Frame a set of fighters, leaving room for the header and the panel.
function fit(list, instant = false) {
  if (!list.length) return;
  const xs = list.map((n) => n.hx), ys = list.map((n) => n.hy);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const desktop = W >= 860, panel = !$("#web-panel").hidden;
  const head = desktop ? 0 : $("#web-head").getBoundingClientRect().bottom;
  const left = desktop ? 372 : 0, right = desktop && panel ? 392 : 0, bottom = !desktop && panel ? H * 0.46 : 0;
  const availW = Math.max(W - left - right - 60, 120), availH = Math.max(H - head - bottom - 90, 120);
  const k = Math.max(0.25, Math.min(availW / Math.max(maxX - minX, 60), availH / Math.max(maxY - minY, 60), 3));
  const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
  // shift the centre so the frame sits in the free area
  const target = { k, x: cx - ((left - right) / 2) / k, y: cy - ((head - bottom) / 2) / k };
  if (instant || reduced) { cam = target; camTo = null; draw(performance.now()); } else camTo = target;
  kick();
}

// ═══════════════════════════════════════════════════════════════════════════
// Interaction: pan, zoom, pinch, tap
// ═══════════════════════════════════════════════════════════════════════════

const pointers = new Map();
let drag = null, pinch = null, moved = 0;

function nodeAt(sx, sy) {
  let best = null, bd = Infinity;
  for (const n of nodes) {
    if (!visible(n)) continue;
    const d = Math.hypot(n.sx - sx, n.sy - sy), r = n.r * Math.max(0.75, Math.min(cam.k, 2.2)) + 9;
    if (d < r && d < bd) { best = n; bd = d; }
  }
  return best;
}
function ghostAt(sx, sy) {
  return state.path?.pts?.find((p) => p.ghost && Math.hypot(p.x - sx, p.y - sy) < 14) || null;
}

canvas.addEventListener("pointerdown", (e) => {
  canvas.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  moved = 0; camTo = null;
  if (pointers.size === 1) drag = { x: e.clientX, y: e.clientY, cx: cam.x, cy: cam.y };
  if (pointers.size === 2) {
    const [a, b] = [...pointers.values()];
    pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), k: cam.k, mid: toWorld((a.x + b.x) / 2, (a.y + b.y) / 2) };
    drag = null;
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
    const k = Math.max(0.25, Math.min(6, pinch.k * Math.hypot(a.x - b.x, a.y - b.y) / pinch.d));
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
    cam.k = k; cam.x = pinch.mid[0] - (mx - W / 2) / k; cam.y = pinch.mid[1] - (my - H / 2) / k;
  } else if (drag) {
    canvas.classList.add("dragging");
    cam.x = drag.cx - (e.clientX - drag.x) / cam.k;
    cam.y = drag.cy - (e.clientY - drag.y) / cam.k;
  }
  if (reduced) draw(performance.now()); else kick();
});
const up = (e) => {
  const wasTap = pointers.size === 1 && moved < 8 && !pinch;
  pointers.delete(e.pointerId);
  canvas.classList.remove("dragging");
  if (pointers.size < 2) pinch = null;
  if (pointers.size === 0) drag = null;
  if (!wasTap || e.type === "pointercancel") return;
  const n = nodeAt(e.clientX, e.clientY);
  if (n) return state.mode === "math" ? mathPick(n.id) : select(n.id);
  if (ghostAt(e.clientX, e.clientY)) return;
  if (state.mode === "explore" && state.selected) select(null);
};
canvas.addEventListener("pointerup", up);
canvas.addEventListener("pointercancel", up);
canvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  camTo = null;
  const before = toWorld(e.clientX, e.clientY);
  cam.k = Math.max(0.25, Math.min(6, cam.k * Math.exp(-e.deltaY * 0.0015)));
  const after = toWorld(e.clientX, e.clientY);
  cam.x += before[0] - after[0]; cam.y += before[1] - after[1];
  if (reduced) draw(performance.now()); else kick();
}, { passive: false });

const zoomBy = (f) => { camTo = { ...(camTo || cam), k: Math.max(0.25, Math.min(6, (camTo || cam).k * f)) }; kick(); };
$("#zoom-in").addEventListener("click", () => zoomBy(1.5));
$("#zoom-out").addEventListener("click", () => zoomBy(1 / 1.5));
$("#zoom-fit").addEventListener("click", () => fit(nodes.filter(visible)));

// ═══════════════════════════════════════════════════════════════════════════
// Fighter panel
// ═══════════════════════════════════════════════════════════════════════════

const panel = $("#web-panel");
function openPanel(html) {
  panel.innerHTML = `<button type="button" class="wp-close" aria-label="Close">✕</button>${html}`;
  panel.hidden = false; panel.scrollTop = 0;
  document.body.classList.add("panel-open");
}
function closePanel() { panel.hidden = true; document.body.classList.remove("panel-open"); }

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
  const tally = (list) => ["W", "L", "D"].map((r) => list.filter((x) => x.res === r).length);
  const [w, l, d] = tally(ranked);
  const gym = atlas.gyms[n.f.gym];
  const list = (state.showAll ? rows : ranked).map((x) => `<li>
      <span class="res ${esc(x.res)}">${esc(x.res)}</span>
      ${oppHtml(x.opp)}
      <span class="how">${esc([x.method, x.event, fmtDate(x.date)].filter(Boolean).join(" · "))}</span>
    </li>`).join("");
  return `<div class="wp-name"><span>${flag(n.cc)}</span><h2>${esc(n.name)}</h2></div>
    <p class="wp-sub">${esc(rankText(n))}${n.f.record ? ` · ${esc(n.f.record)}` : ""}</p>
    ${gym ? `<p class="wp-sub">Trains at <a href="../#gym=${esc(n.f.gym)}&fighter=${esc(id)}">${esc(gym.name)}</a></p>` : ""}
    <div class="wp-tally">
      <span>vs ranked fighters <b>${w}–${l}${d ? `–${d}` : ""}</b></span>
      <span>${ranked.length ? `<b>${new Set(ranked.map((x) => x.opp)).size}</b> ranked opponents` : "no ranked opponents yet"}</span>
    </div>
    <div class="wp-label">${state.showAll ? `All ${rows.length} pro fights` : "Fights with ranked fighters"}</div>
    ${list ? `<ul class="wp-fights">${list}</ul>` : `<p class="wp-empty">${rows.length ? "None of their fights so far were against someone ranked now." : "No fight record found for this fighter yet."}</p>`}
    ${rows.length > ranked.length ? `<button type="button" class="wp-more" data-all>${state.showAll ? "Only ranked opponents" : `Show all ${rows.length} pro fights`}</button>` : ""}
    <div class="wp-actions">
      <button type="button" data-math-from="${esc(id)}">MMA Math from ${esc(n.name.split(" ").slice(-1)[0])}</button>
      ${gym ? `<a class="ghost" href="../#gym=${esc(n.f.gym)}&fighter=${esc(id)}">Gym on the map</a>` : ""}
    </div>`;
}

function select(id, { frame = true } = {}) {
  state.selected = id;
  state.showAll = false;
  if (!id) { closePanel(); setHash(); kick(); return; }
  openPanel(fighterPanel(id));
  setHash();
  if (frame) {
    const n = byId[id], near = [n, ...edges.filter((e) => e.s === n || e.t === n).map((e) => (e.s === n ? e.t : e.s))];
    fit(near.length > 1 ? near : [n]);
  }
  kick();
}

panel.addEventListener("click", (e) => {
  if (e.target.closest(".wp-close")) { if (state.mode === "math") clearMath(); else select(null); return; }
  const pick = e.target.closest("[data-pick]");
  if (pick) { if (state.mode === "math") { setMode("explore"); } return select(pick.dataset.pick); }
  if (e.target.closest("[data-all]")) { state.showAll = !state.showAll; openPanel(fighterPanel(state.selected)); return; }
  const from = e.target.closest("[data-math-from]");
  if (from) { setMode("math"); setSide("a", from.dataset.mathFrom); $("#qb").focus(); }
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

function setSide(side, id) {
  state[side] = id;
  $(side === "a" ? "#qa" : "#qb").value = id ? nameOf[id] : "";
  runMath();
}
function mathPick(id) {
  if (!state.a || (state.a && state.b)) { state.b = null; $("#qb").value = ""; setSide("a", id); }
  else setSide("b", id);
}

function runMath() {
  state.selected = null;
  if (!state.a || !state.b) {
    state.path = null;
    if (state.a) {
      openPanel(`<p class="wp-verdict">${esc(nameOf[state.a])}…</p><p class="wp-empty">Now pick fighter B: tap a dot or search above.</p>`);
      fit([byId[state.a]]);
    } else closePanel();
    setHash(); kick(); return;
  }
  const ids = chain(state.a, state.b);
  if (!ids) {
    state.path = null;
    const back = chain(state.b, state.a);
    openPanel(`<p class="wp-verdict">No chain of wins</p>
      <p class="wp-empty">On paper, ${esc(nameOf[state.a])} can't get to ${esc(nameOf[state.b])} through anyone they've beaten.</p>
      ${back ? `<div class="wp-actions"><button type="button" data-swap>But ${esc(nameOf[state.b])} beats ${esc(nameOf[state.a])} in ${back.length - 1} step${back.length > 2 ? "s" : ""}: show it</button></div>` : ""}`);
    fit([byId[state.a], byId[state.b]]);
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
  openPanel(`<p class="wp-verdict">${esc(nameOf[state.a])} beats ${esc(nameOf[state.b])}</p>
    <p class="wp-sub">…in ${n} step${n > 1 ? "s" : ""} of MMA math. Which, as everyone knows, is how fights work.</p>
    <ul class="wp-chain">${items}</ul>
    <div class="wp-actions"><button type="button" data-swap>Flip it: can ${esc(nameOf[state.b].split(" ").slice(-1)[0])} beat ${esc(nameOf[state.a].split(" ").slice(-1)[0])}?</button></div>`);
  fit(ids.filter((id) => byId[id]).map((id) => byId[id]));
  setHash(); kick();
}
panel.addEventListener("click", (e) => { if (e.target.closest("[data-swap]")) swap(); });

function swap() { [state.a, state.b] = [state.b, state.a]; $("#qa").value = state.a ? nameOf[state.a] : ""; $("#qb").value = state.b ? nameOf[state.b] : ""; runMath(); }
function clearMath() { state.a = state.b = null; state.path = null; $("#qa").value = $("#qb").value = ""; closePanel(); setHash(); kick(); }
$("#swap").addEventListener("click", swap);
$("#dice").addEventListener("click", () => {
  const pool = nodes.filter((n) => fightsOf[n.id]?.length);
  for (let i = 0; i < 80; i++) {
    const a = pool[(Math.random() * pool.length) | 0], b = pool[(Math.random() * pool.length) | 0];
    const ids = a !== b && chain(a.id, b.id);
    if (ids && ids.length >= 3 && ids.length <= 6) { state.a = a.id; state.b = b.id; $("#qa").value = a.name; $("#qb").value = b.name; return runMath(); }
  }
});

// ═══════════════════════════════════════════════════════════════════════════
// Search boxes, modes, weight classes, help
// ═══════════════════════════════════════════════════════════════════════════

const norm = (s) => s.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
function searchBox(input, list, onPick) {
  let hits = [], active = 0;
  const show = () => {
    const q = norm(input.value.trim());
    hits = q ? nodes.filter((n) => norm(n.name).includes(q)).sort((a, b) => norm(a.name).indexOf(q) - norm(b.name).indexOf(q)).slice(0, 8) : [];
    active = 0;
    list.innerHTML = hits.map((n, i) => `<li role="option" data-i="${i}" aria-selected="${i === 0}"><i style="background:${n.color}"></i>${flag(n.cc)} ${esc(n.name)}<span>${esc(n.ranks.find((r) => !r.p4p)?.short || "")} ${n.champ ? "C" : "#" + (n.ranks.find((r) => !r.p4p)?.r || "")}</span></li>`).join("");
    list.hidden = !hits.length;
  };
  const pick = (i) => { const n = hits[i]; if (!n) return; list.hidden = true; input.value = n.name; input.blur(); onPick(n.id); };
  input.addEventListener("input", show);
  input.addEventListener("focus", () => { input.select(); show(); });
  input.addEventListener("blur", () => setTimeout(() => { list.hidden = true; }, 150));
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = (active + (e.key === "ArrowDown" ? 1 : hits.length - 1)) % Math.max(hits.length, 1);
      [...list.children].forEach((li, i) => li.setAttribute("aria-selected", i === active));
    } else if (e.key === "Enter") { e.preventDefault(); pick(active); } else if (e.key === "Escape") { list.hidden = true; input.blur(); }
  });
  list.addEventListener("pointerdown", (e) => { const li = e.target.closest("li"); if (li) { e.preventDefault(); pick(Number(li.dataset.i)); } });
}

function setMode(mode) {
  state.mode = mode;
  document.querySelectorAll(".web-modes button").forEach((b) => b.setAttribute("aria-selected", b.dataset.mode === mode));
  $("#web-explore").hidden = mode !== "explore";
  $("#web-math").hidden = mode !== "math";
  if (mode === "math") { const keep = state.selected; state.selected = null; if (keep && !state.a) setSide("a", keep); else runMath(); }
  else { state.path = null; state.a = state.b = null; $("#qa").value = $("#qb").value = ""; closePanel(); setHash(); kick(); }
}
document.querySelectorAll(".web-modes button").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));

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

$("#web-help").addEventListener("click", (e) => {
  const open = $("#web-howto").hidden;
  $("#web-howto").hidden = !open;
  e.currentTarget.setAttribute("aria-expanded", open);
});

// #f=<fighter> or #a=<fighter>&b=<fighter>, so a fighter or a chain can be shared.
function setHash() {
  const h = state.mode === "math" && (state.a || state.b) ? `#a=${state.a || ""}${state.b ? "&b=" + state.b : ""}` : state.selected ? `#f=${state.selected}` : "";
  history.replaceState(null, "", h || location.pathname);
}
function readHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  if (p.get("a") && byId[p.get("a")]) {
    setMode("math");
    state.a = p.get("a"); $("#qa").value = nameOf[state.a];
    if (byId[p.get("b")]) { state.b = p.get("b"); $("#qb").value = nameOf[state.b]; }
    runMath();
    return true;
  }
  if (byId[p.get("f")]) { select(p.get("f")); return true; }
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
  } catch {
    $("#web-loading").textContent = "Couldn't load the fight data. Try again later.";
    return;
  }
  build();
  layout();
  divisionChips();
  searchBox($("#q"), $("#q-results"), (id) => select(id));
  searchBox($("#qa"), $("#qa-results"), (id) => setSide("a", id));
  searchBox($("#qb"), $("#qb-results"), (id) => setSide("b", id));
  addEventListener("resize", resize);
  resize();
  fit(nodes, true);
  $("#web-loading").hidden = true;
  readHash();
  kick();
}
start();
