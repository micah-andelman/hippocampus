'use strict';
/* Hippocampus: one canvas, four layouts of the same memories (brain, graph, timeline) plus plain sheets. */

const COLORS = ['#e0a15e', '#ef6f6c', '#5cc8c2', '#b08cf0', '#6aa9ff', '#a8d672'];
const REGIONS = ['stem', 'frontal', 'cerebellum', 'temporal', 'parietal', 'occipital'];
const REGION_NAME = { stem: 'brain stem', frontal: 'frontal lobe', cerebellum: 'cerebellum',
                      temporal: 'temporal lobe', parietal: 'parietal lobe', occipital: 'occipital lobe' };
const UNFILED = '#9aa3b5';
const STAGE_VIEWS = ['brain', 'graph', 'timeline'];
const HINTS = {
  brain: 'Drag to turn. Scroll to zoom. Click a point to read it.',
  graph: 'Lines are links between memories. Drag to move, scroll to zoom.',
  timeline: 'Placed by the latest date each memory mentions. Red rings may be out of date.',
};
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const node = Object.assign(document.createElement(tag), props);
  for (const kid of kids) if (kid !== null && kid !== undefined) node.append(kid);
  return node;
};

let data = null, nodes = [], byName = new Map(), links = [], dust = [], timeline = null;
let view = 'brain', selected = null, hover = null, query = '', sectionFilter = null;
let sortKey = 'title', sortDir = 1;

/* ---------- small helpers ---------- */
function hashOf(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 16777619); }
  return h >>> 0;
}
function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
function toast(text, bad = false) {
  const t = $('toast');
  t.textContent = text;
  t.className = 'toast on' + (bad ? ' bad' : '');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.className = 'toast'; }, 3200);
}
function sectionIndex(name) { return data.sections.indexOf(name); }
function colorOf(section) { const i = sectionIndex(section); return i < 0 ? UNFILED : COLORS[i % COLORS.length]; }
function regionOf(section) { const i = sectionIndex(section); return i < 0 ? 'parietal' : REGIONS[i % REGIONS.length]; }
function niceDate(iso) {
  return new Date(iso + 'T12:00:00').toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
}

/* ---------- the brain: a shell of points in the shape of a brain, seen from the side ---------- */
function makeBrain(count) {
  const rnd = rng(11), pts = [];
  const ell = (x, y, z, c, r) => ((x - c[0]) / r[0]) ** 2 + ((y - c[1]) / r[1]) ** 2 + ((z - c[2]) / r[2]) ** 2;
  let guard = 0;
  while (pts.length < count && guard++ < count * 80) {
    if (rnd() < 0.035) {                                  // brain stem: a tapering column, leaning back
      const t = rnd(), rad = 0.15 - 0.075 * t, ang = rnd() * 6.2832, rr = rad * Math.sqrt(0.3 + 0.7 * rnd());
      pts.push({ x: -0.12 - 0.22 * t + Math.cos(ang) * rr, y: -0.25 - 0.87 * t, z: Math.sin(ang) * rr, region: 'stem' });
      continue;
    }
    const x = (rnd() * 2 - 1) * 1.05, y = -0.75 + rnd() * 1.65, z = (rnd() * 2 - 1) * 0.82;
    const main = ell(x, y, z, [0, 0.18, 0], [1.02, 0.66, 0.80]);
    const temporal = ell(x, y, Math.abs(z), [0.18, -0.30, 0.50], [0.52, 0.24, 0.26]);
    const cerebellum = ell(x, y, z, [-0.60, -0.42, 0], [0.36, 0.25, 0.52]);
    let region = null, f = 9;
    if (main <= 1 && y > -0.24) {
      if (Math.abs(z) < 0.03 && y > 0.25) continue;      // the gap between the two halves
      f = main;
      region = x > 0.2 ? 'frontal' : x < -0.55 ? 'occipital' : 'parietal';
    }
    if (temporal <= 1 && (region === null || (y < -0.1 && Math.abs(z) > 0.3))) { f = temporal; region = 'temporal'; }
    if (cerebellum <= 1 && region === null) { f = cerebellum; region = 'cerebellum'; }
    if (!region) continue;
    if (f < 0.66 && rnd() > 0.07) continue;              // mostly surface, a little inside
    if (region === 'cerebellum') {
      if (Math.abs(Math.sin(y * 44)) < 0.28) continue;   // fine horizontal folds
    } else {
      const fold = Math.sin(7.5 * x + 2.6 * Math.sin(5.2 * y + 1.3 * z)) * Math.sin(6.8 * y + 2.4 * Math.sin(6.1 * z + x));
      if (Math.abs(fold) < 0.11) continue;               // winding grooves
    }
    pts.push({ x, y, z, region });
  }
  let far = 0;
  for (const p of pts) {
    p.y += 0.14;
    p.t = Math.hypot(p.x + 0.34, p.y + 0.98, p.z);       // distance from the foot of the stem
    far = Math.max(far, p.t);
  }
  for (const p of pts) p.t /= far;
  return pts;
}

function placeInBrain() {
  const pools = {};
  for (const p of dust) (pools[p.region] ||= []).push(p);
  const taken = {};
  for (const node of [...nodes].sort((a, b) => a.m.name.localeCompare(b.m.name))) {
    const pool = pools[node.region] || dust, used = (taken[node.region] ||= []);
    const rnd = rng(hashOf(node.m.name));
    let best = pool[Math.floor(rnd() * pool.length)], bestGap = -1;
    for (let k = 0; k < 70; k++) {                        // spread nodes out within their lobe
      const cand = pool[Math.floor(rnd() * pool.length)];
      let gap = Infinity;
      for (const u of used) gap = Math.min(gap, Math.hypot(cand.x - u.x, cand.y - u.y, cand.z - u.z));
      if (gap > bestGap) { bestGap = gap; best = cand; }
      if (!used.length) break;
    }
    used.push(best);
    node.targets.brain = { x: best.x, y: best.y, z: best.z };
    node.t = best.t;
  }
}

/* ---------- graph layout: linked memories pull together, sections cluster ---------- */
function layoutGraph() {
  const S = Math.max(1, data.sections.length);
  const P = nodes.map((node) => {
    const h = hashOf(node.m.name), si = Math.max(0, sectionIndex(node.m.section));
    const ang = (si / S) * 6.2832 + ((h % 100) / 100 - 0.5) * 0.9, rad = 0.5 + ((h >>> 8) % 100) / 100 * 0.4;
    return { x: Math.cos(ang) * rad * 1.4, y: Math.sin(ang) * rad, vx: 0, vy: 0 };
  });
  const index = new Map(nodes.map((n, i) => [n.m.name, i]));
  const pairs = links.map(([a, b]) => [index.get(a.m.name), index.get(b.m.name)]);
  const STEPS = 460;
  for (let step = 0; step < STEPS; step++) {
    const cool = 1 - step / STEPS;
    const cx = {}, cy = {}, cn = {};
    nodes.forEach((node, i) => {
      const s = node.m.section;
      cx[s] = (cx[s] || 0) + P[i].x; cy[s] = (cy[s] || 0) + P[i].y; cn[s] = (cn[s] || 0) + 1;
    });
    for (let i = 0; i < P.length; i++) {
      for (let j = i + 1; j < P.length; j++) {
        const dx = P[i].x - P[j].x, dy = P[i].y - P[j].y, d2 = dx * dx + dy * dy + 0.0006;
        const f = 0.009 / d2, d = Math.sqrt(d2);
        P[i].vx += dx / d * f; P[i].vy += dy / d * f; P[j].vx -= dx / d * f; P[j].vy -= dy / d * f;
      }
    }
    for (const [i, j] of pairs) {
      const dx = P[j].x - P[i].x, dy = P[j].y - P[i].y, d = Math.hypot(dx, dy) + 1e-6, f = (d - 0.34) * 0.045;
      P[i].vx += dx / d * f; P[i].vy += dy / d * f; P[j].vx -= dx / d * f; P[j].vy -= dy / d * f;
    }
    nodes.forEach((node, i) => {
      const s = node.m.section;
      P[i].vx += (cx[s] / cn[s] - P[i].x) * 0.022 - P[i].x * 0.004;
      P[i].vy += (cy[s] / cn[s] - P[i].y) * 0.022 - P[i].y * 0.010;
      P[i].x += clamp(P[i].vx, -0.05, 0.05) * cool; P[i].y += clamp(P[i].vy, -0.05, 0.05) * cool;
      P[i].vx *= 0.82; P[i].vy *= 0.82;
    });
  }
  let maxX = 0.01, maxY = 0.01;
  for (const p of P) { maxX = Math.max(maxX, Math.abs(p.x)); maxY = Math.max(maxY, Math.abs(p.y)); }
  const sx = 1.5 / maxX, sy = Math.min(0.95 / maxY, sx * 1.5);     // fill the wide stage
  nodes.forEach((node, i) => { node.targets.graph = { x: P[i].x * sx, y: P[i].y * sy, z: 0 }; });
}

/* ---------- timeline layout: one lane per section, placed by latest date ---------- */
function layoutTimeline() {
  const day = 86400000, today = Date.now();
  const stamp = (n) => new Date(n.m.newest + 'T12:00:00').getTime();
  let min = Math.min(today - 30 * day, ...nodes.map(stamp));
  min -= 4 * day;
  const X0 = -1.42, X1 = 1.5, lanes = [...data.sections];
  if (nodes.some((n) => sectionIndex(n.m.section) < 0)) lanes.push('');
  const gap = lanes.length > 1 ? 1.62 / (lanes.length - 1) : 0;
  const laneY = (i) => (lanes.length > 1 ? 0.80 - i * gap : 0);
  const step = Math.min(0.075, gap * 0.26);
  lanes.forEach((lane, li) => {
    const placed = [];
    const inLane = nodes.filter((n) => (sectionIndex(n.m.section) < 0 ? '' : n.m.section) === lane)
      .sort((a, b) => stamp(a) - stamp(b));
    for (const node of inLane) {
      const x = X0 + (stamp(node) - min) / (today - min) * (X1 - X0);
      let off = 0;
      for (const tryOff of [0, 1, -1, 2, -2, 3, -3]) {
        off = tryOff;
        if (!placed.some((p) => p.off === tryOff && Math.abs(p.x - x) < 0.05)) break;
      }
      placed.push({ x, off });
      node.targets.timeline = { x, y: laneY(li) + off * step, z: 0 };
    }
  });
  timeline = { min, max: today, X0, X1, lanes: lanes.map((name, i) => ({ name: name || 'Not in the index', y: laneY(i), color: name ? colorOf(name) : UNFILED })) };
}

/* ---------- build everything from the server's state ---------- */
function build() {
  const old = new Map(nodes.map((n) => [n.m.name, n.pos]));
  byName = new Map();
  nodes = data.memories.map((m) => {
    const node = { m, color: colorOf(m.section), region: regionOf(m.section), targets: {}, deg: 0, t: 0,
                   pos: old.get(m.name) || null, sx: 0, sy: 0, ss: 1, depth: 0, lit: 1, near: new Set(), back: [] };
    byName.set(m.name, node);
    return node;
  });
  const seen = new Set();
  links = [];
  for (const node of nodes) {
    for (const target of node.m.links) {
      const other = byName.get(target);
      if (!other) continue;
      other.back.push(node);
      const key = [node.m.name, target].sort().join('|');
      if (seen.has(key)) continue;
      seen.add(key);
      links.push([node, other]);
      node.near.add(other); other.near.add(node);
    }
  }
  for (const node of nodes) { node.deg = node.near.size; node.r = 3.4 + Math.min(5, node.deg) * 0.95; }
  placeInBrain(); layoutGraph(); layoutTimeline();
  for (const node of nodes) if (!node.pos) node.pos = { ...node.targets[STAGE_VIEWS.includes(view) ? view : 'brain'] };
  if (selected) selected = byName.get(selected.m.name) || null;
  applyFilters();
}

function matches(node) {
  if (sectionFilter !== null && node.m.section !== sectionFilter) return false;
  if (!query) return true;
  const hay = (node.m.title + ' ' + node.m.name + ' ' + node.m.description + ' ' + node.m.body).toLowerCase();
  return query.toLowerCase().split(/\s+/).filter(Boolean).every((word) => hay.includes(word));
}
function applyFilters() {
  let count = 0;
  for (const node of nodes) { node.match = matches(node); if (node.match) count++; }
  $('match-count').textContent = (query || sectionFilter !== null) ? `${count} of ${nodes.length}` : '';
  if (view === 'list') renderList();
}

/* ---------- canvas ---------- */
const canvas = $('stage'), ctx = canvas.getContext('2d');
let W = 0, H = 0, dpr = 1;
const cam = { rotY: Math.PI, rotX: 0.1, tRotY: Math.PI, tRotX: 0.1, zoom: 1, tZoom: 1, panX: 0, panY: 0, tPanX: 0, tPanY: 0, unit: 300, cx: 0 };
let userTurned = false, dustAlpha = 1, stageAlpha = 1, axisAlpha = 0, born = performance.now();
const FOCAL = 3.4, glow = {};

function resize() {
  dpr = Math.min(2, window.devicePixelRatio || 1);
  W = window.innerWidth; H = window.innerHeight;
  canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
}
function glowSprite(color) {
  if (glow[color]) return glow[color];
  const c = document.createElement('canvas'); c.width = c.height = 64;
  const g = c.getContext('2d'), grad = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, color); grad.addColorStop(0.25, color + 'aa'); grad.addColorStop(1, color + '00');
  g.fillStyle = grad; g.fillRect(0, 0, 64, 64);
  return (glow[color] = c);
}
function project(x, y, z) {
  const cy = Math.cos(cam.rotY), sy = Math.sin(cam.rotY), cx = Math.cos(cam.rotX), sx = Math.sin(cam.rotX);
  const x1 = x * cy + z * sy, z1 = -x * sy + z * cy;
  const y1 = y * cx - z1 * sx, z2 = y * sx + z1 * cx;
  const s = FOCAL / (FOCAL + z2), k = s * cam.unit * cam.zoom;
  return [cam.cx + cam.panX + x1 * k, H / 2 + 22 + cam.panY - y1 * k, s, z2];
}
function panelWidth() { return $('panel').hidden || W < 860 ? 0 : $('panel').offsetWidth; }

let lastFrame = 0;
function frame(now) {
  // ease by elapsed time, so motion is the same speed on any display and after a throttled tab wakes up
  const dt = Math.min(1000, now - (lastFrame || now - 16)); lastFrame = now;
  const onStage = STAGE_VIEWS.includes(view), ease = reduced ? 1 : 1 - Math.exp(-dt / 143);
  const roomW = W - panelWidth();
  const unit = view === 'brain' || !onStage ? Math.min(roomW, H - 110) * 0.5 : Math.min(roomW / 3.5, (H - 170) / 2.15);
  if (view === 'brain' && !userTurned && !reduced) cam.tRotY = Math.PI + 0.42 * Math.sin((now - born) / 5200);
  cam.unit += (unit - cam.unit) * ease; cam.cx += (roomW / 2 - cam.cx) * ease;
  cam.rotY += (cam.tRotY - cam.rotY) * ease; cam.rotX += (cam.tRotX - cam.rotX) * ease;
  cam.zoom += (cam.tZoom - cam.zoom) * ease; cam.panX += (cam.tPanX - cam.panX) * ease; cam.panY += (cam.tPanY - cam.panY) * ease;
  dustAlpha += ((view === 'brain' ? 1 : 0) - dustAlpha) * ease;
  stageAlpha += ((onStage ? 1 : 0) - stageAlpha) * (reduced ? 1 : 1 - Math.exp(-dt / 96));
  axisAlpha += ((view === 'timeline' ? 1 : 0) - axisAlpha) * ease;
  const layout = onStage ? view : null;
  for (const node of nodes) {
    const target = layout ? node.targets[layout] : null;
    if (target) { node.pos.x += (target.x - node.pos.x) * ease; node.pos.y += (target.y - node.pos.y) * ease; node.pos.z += (target.z - node.pos.z) * ease; }
  }
  draw(now);
  requestAnimationFrame(frame);
}

function draw(now) {
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  if (stageAlpha < 0.01) return;
  const grow = reduced ? 2 : Math.min(2, (now - born) / 1500);       // the brain grows from the stem outward
  const focus = hover || selected;

  if (dustAlpha > 0.01) {
    ctx.globalCompositeOperation = 'lighter';
    const dimOthers = sectionFilter !== null ? regionOf(sectionFilter) : null;
    for (let r = 0; r < REGIONS.length; r++) {
      const region = REGIONS[r];
      const owner = data.sections.findIndex((_, i) => REGIONS[i % REGIONS.length] === region);
      ctx.fillStyle = owner < 0 ? UNFILED : COLORS[owner % COLORS.length];
      const regionDim = dimOthers && dimOthers !== region ? 0.25 : 1;
      for (const p of dust) {
        if (p.region !== region) continue;
        const appear = clamp((grow - p.t) * 5, 0, 1);
        if (appear <= 0) continue;
        const [sx, sy, s, z2] = project(p.x, p.y, p.z);
        ctx.globalAlpha = dustAlpha * stageAlpha * regionDim * appear * clamp(0.62 - z2 * 0.5, 0.12, 1);
        const size = 1.7 * s * Math.sqrt(cam.zoom);
        ctx.fillRect(sx, sy, size, size);
      }
    }
    ctx.globalCompositeOperation = 'source-over';
  }

  if (axisAlpha > 0.01 && timeline) drawAxis();

  for (const node of nodes) {
    const [sx, sy, s, z2] = project(node.pos.x, node.pos.y, node.pos.z);
    node.sx = sx; node.sy = sy; node.ss = s; node.depth = z2;
    const appear = view === 'brain' ? clamp((grow - node.t - 0.15) * 4, 0, 1) : 1;
    let lit = node.match ? 1 : 0.1;
    if (focus && node.match && node !== focus && !focus.near.has(node)) lit = 0.32;
    node.lit = lit * appear;
  }

  ctx.lineCap = 'round';
  for (const [a, b] of links) {
    const hot = focus && (a === focus || b === focus);
    const alpha = (hot ? 0.9 : focus ? 0.05 : view === 'brain' ? 0.09 : view === 'timeline' ? 0 : 0.22) * Math.min(a.lit, b.lit) * stageAlpha;
    if (alpha < 0.01) continue;
    ctx.globalAlpha = alpha; ctx.lineWidth = hot ? 1.5 : 1;
    if (hot) { const g = ctx.createLinearGradient(a.sx, a.sy, b.sx, b.sy); g.addColorStop(0, a.color); g.addColorStop(1, b.color); ctx.strokeStyle = g; }
    else ctx.strokeStyle = '#9fb0d0';
    ctx.beginPath(); ctx.moveTo(a.sx, a.sy); ctx.lineTo(b.sx, b.sy); ctx.stroke();
  }

  const order = [...nodes].sort((a, b) => b.depth - a.depth);
  for (const node of order) {
    const r = node.r * node.ss * Math.sqrt(cam.zoom) * (node === focus ? 1.25 : 1);
    ctx.globalAlpha = node.lit * stageAlpha * 0.55;
    ctx.drawImage(glowSprite(node.color), node.sx - r * 3.2, node.sy - r * 3.2, r * 6.4, r * 6.4);
    ctx.globalAlpha = node.lit * stageAlpha;
    ctx.fillStyle = node.color; ctx.beginPath(); ctx.arc(node.sx, node.sy, r, 0, 6.2832); ctx.fill();
    ctx.fillStyle = 'rgba(255,255,255,.75)'; ctx.beginPath(); ctx.arc(node.sx, node.sy, r * 0.38, 0, 6.2832); ctx.fill();
    if (node.m.stale && view === 'timeline') {
      ctx.strokeStyle = '#ef6f6c'; ctx.lineWidth = 1.4; ctx.beginPath(); ctx.arc(node.sx, node.sy, r + 4, 0, 6.2832); ctx.stroke();
    }
    if (node === selected) {
      ctx.strokeStyle = '#ffffff'; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(node.sx, node.sy, r + 5, 0, 6.2832); ctx.stroke();
    }
  }

  const filtering = query || sectionFilter !== null;
  const shown = nodes.filter((n) => n.match).length;
  ctx.textBaseline = 'middle';
  const boxes = [];
  const byWeight = [...nodes].sort((a, b) => (b === focus) - (a === focus) || b.deg - a.deg);
  for (const node of byWeight) {
    const strong = node === focus;
    let show = strong || (focus && focus.near.has(node)) || (filtering && node.match && shown <= 14);
    if (view === 'graph' && !focus && node.match && cam.zoom >= 0.85) show = true;
    if (!show || node.lit < 0.2) continue;
    const r = node.r * node.ss * Math.sqrt(cam.zoom);
    ctx.font = `${strong ? 600 : 500} ${strong ? 15 : 12.5}px Bahnschrift, "Segoe UI", sans-serif`;
    ctx.globalAlpha = stageAlpha * (strong ? 1 : view === 'graph' && !focus ? 0.72 : 0.92);
    ctx.lineWidth = 4; ctx.strokeStyle = '#0b101a'; ctx.lineJoin = 'round';
    const text = node.m.title, width = ctx.measureText(text).width;
    const left = node.sx + r + 8 + width > W - panelWidth() - 8;
    const tx = left ? node.sx - r - 8 - width : node.sx + r + 8;
    const box = [tx - 4, node.sy - 9, tx + width + 4, node.sy + 9];
    if (!strong && boxes.some((b) => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1])) continue;
    boxes.push(box);
    ctx.strokeText(text, tx, node.sy); ctx.fillStyle = '#eef1f7'; ctx.fillText(text, tx, node.sy);
  }
  ctx.globalAlpha = 1;
}

function drawAxis() {
  const t = timeline, left = project(t.X0, 0, 0)[0], right = project(t.X1, 0, 0)[0];
  ctx.font = '500 13px Bahnschrift, "Segoe UI", sans-serif';
  for (const lane of t.lanes) {
    const y = project(0, lane.y, 0)[1];
    ctx.globalAlpha = axisAlpha * 0.5; ctx.strokeStyle = '#27324a'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(left - 14, y); ctx.lineTo(right + 14, y); ctx.stroke();
    ctx.globalAlpha = axisAlpha * 0.95; ctx.fillStyle = lane.color; ctx.textBaseline = 'bottom'; ctx.textAlign = 'left';
    ctx.fillText(lane.name, left - 14, y - 26 * Math.min(1.4, cam.zoom));
  }
  const bottom = project(0, t.lanes[t.lanes.length - 1].y, 0)[1] + 46 * cam.zoom;
  const xAt = (ms) => left + (ms - t.min) / (t.max - t.min) * (right - left);
  ctx.textBaseline = 'top'; ctx.textAlign = 'center';
  const d = new Date(t.min); d.setDate(1); d.setHours(12, 0, 0, 0); d.setMonth(d.getMonth() + 1);
  let lastLabel = -999;
  while (d.getTime() < t.max) {
    const x = xAt(d.getTime());
    ctx.globalAlpha = axisAlpha * 0.35; ctx.strokeStyle = '#3a4764';
    ctx.beginPath(); ctx.moveTo(x, bottom - 8); ctx.lineTo(x, bottom); ctx.stroke();
    if (x - lastLabel > 46 && right - x > 50) {
      ctx.globalAlpha = axisAlpha * 0.8; ctx.fillStyle = '#8e99ae';
      const label = d.toLocaleDateString(undefined, d.getMonth() === 0 ? { month: 'short', year: 'numeric' } : { month: 'short' });
      ctx.fillText(label, x, bottom + 5); lastLabel = x;
    }
    d.setMonth(d.getMonth() + 1);
  }
  ctx.globalAlpha = axisAlpha * 0.6; ctx.strokeStyle = '#e0a15e';
  ctx.beginPath(); ctx.moveTo(right, project(0, t.lanes[0].y, 0)[1] - 30); ctx.lineTo(right, bottom); ctx.stroke();
  ctx.globalAlpha = axisAlpha; ctx.fillStyle = '#e0a15e'; ctx.fillText('Today', right, bottom + 5);
  ctx.textAlign = 'left';
}

/* ---------- pointer ---------- */
function nodeAt(x, y) {
  let best = null, bestD = 16;
  for (const node of nodes) {
    if (node.lit < 0.2) continue;
    const d = Math.hypot(node.sx - x, node.sy - y) - node.r;
    if (d < bestD) { bestD = d; best = node; }
  }
  return best;
}
let drag = null;
canvas.addEventListener('pointerdown', (e) => {
  drag = { x: e.clientX, y: e.clientY, moved: false };
  canvas.setPointerCapture(e.pointerId);
});
canvas.addEventListener('pointermove', (e) => {
  if (drag) {
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 4) return;
    drag.moved = true; drag.x = e.clientX; drag.y = e.clientY;
    canvas.classList.add('dragging');
    if (view === 'brain') { userTurned = true; cam.tRotY -= dx * 0.006; cam.tRotX = clamp(cam.tRotX + dy * 0.005, -1.2, 1.2); }
    else { cam.tPanX += dx; cam.tPanY += dy; }
    return;
  }
  hover = nodeAt(e.clientX, e.clientY);
  canvas.classList.toggle('pointing', !!hover);
});
canvas.addEventListener('pointerup', (e) => {
  canvas.classList.remove('dragging');
  if (drag && !drag.moved) { const node = nodeAt(e.clientX, e.clientY); if (node) select(node); else closePanel(); }
  drag = null;
});
canvas.addEventListener('pointerleave', () => { hover = null; });
canvas.addEventListener('wheel', (e) => { e.preventDefault(); cam.tZoom = clamp(cam.tZoom * (e.deltaY < 0 ? 1.12 : 0.89), 0.5, 4); }, { passive: false });
canvas.addEventListener('dblclick', () => { cam.tZoom = 1; cam.tPanX = cam.tPanY = 0; cam.tRotX = view === 'brain' ? 0.1 : 0; userTurned = false; });

/* ---------- memory text: a small, safe subset of markdown ---------- */
function inline(text, into) {
  for (const part of text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[\[[^\]]+\]\])/)) {
    if (!part) continue;
    if (part.startsWith('**')) into.append(el('strong', { textContent: part.slice(2, -2) }));
    else if (part.startsWith('`')) into.append(el('code', { textContent: part.slice(1, -1) }));
    else if (part.startsWith('[[')) {
      const name = part.slice(2, -2).split('|')[0].trim(), target = byName.get(name);
      if (target) into.append(el('button', { className: 'link', textContent: target.m.title, onclick: () => select(target) }));
      else into.append(name);
    } else into.append(part);
  }
  return into;
}
function prose(body) {
  const box = el('div', { className: 'prose' });
  let list = null, para = [];
  const flush = () => { if (para.length) { box.append(inline(para.join(' '), el('p'))); para = []; } };
  for (const raw of body.split('\n')) {
    const line = raw.trimEnd();
    if (/^\s*[-*] /.test(line)) { flush(); if (!list) { list = el('ul'); box.append(list); } list.append(inline(line.replace(/^\s*[-*] /, ''), el('li'))); continue; }
    list = null;
    if (!line.trim()) { flush(); continue; }
    if (/^#+ /.test(line)) { flush(); box.append(el('h3', { textContent: line.replace(/^#+ /, '') })); continue; }
    para.push(line.trim());
  }
  flush();
  return box;
}

/* ---------- detail panel ---------- */
function openPanel(...content) {
  $('panel-body').replaceChildren(...content.filter((c) => c !== null && c !== undefined));
  $('panel').hidden = false; $('panel').scrollTop = 0;
  document.body.classList.add('panel-open');
}
function closePanel() {
  selected = null; $('panel').hidden = true; document.body.classList.remove('panel-open');
}
function related(title, list) {
  if (!list.length) return [];
  const ul = el('ul', { className: 'rel' });
  for (const node of list) {
    const dot = el('span', { className: 'dot' }); dot.style.background = node.color;
    ul.append(el('li', {}, dot, el('button', { className: 'link', textContent: node.m.title, onclick: () => select(node) })));
  }
  return [el('h3', { className: 'sub', textContent: title }), ul];
}
function select(node) {
  selected = node;
  const m = node.m, dot = el('span', { className: 'dot' }); dot.style.background = node.color;
  const facts = el('p', { className: 'facts' },
    el('span', { className: 'sec' }, dot, m.section || 'Not in the index'),
    el('span', { textContent: m.type || 'no type' }),
    el('span', { textContent: `Last dated ${niceDate(m.newest)}` }));
  const out = node.m.links.map((name) => byName.get(name)).filter(Boolean);
  const open = el('a', { className: 'btn go', textContent: 'Open in Obsidian',
    href: `obsidian://open?vault=${encodeURIComponent(data.vault)}&file=${encodeURIComponent(m.stem)}` });
  openPanel(
    el('h2', { textContent: m.title }), facts,
    m.stale ? el('p', { className: 'warn', textContent: `May be out of date: ${m.stale}.` }) : null,
    m.indexed ? null : el('p', { className: 'warn', textContent: 'Not listed in MEMORY.md, so Claude never loads it.' }),
    m.description ? el('p', { className: 'lede', textContent: m.description }) : null,
    prose(m.body),
    ...related('Links to', out), ...related('Linked from', node.back),
    el('div', { className: 'actions' }, open, el('span', { className: 'facts', textContent: m.file })));
}
$('panel-close').onclick = closePanel;

/* ---------- sheets ---------- */
function sheet(...content) { $('sheet').replaceChildren(...content); }

function renderList() {
  const cols = [['title', 'Memory'], ['section', 'Section'], ['type', 'Kind'], ['newest', 'Last dated'], ['deg', 'Links']];
  const head = el('tr');
  for (const [key, label] of cols) {
    const th = el('th', { scope: 'col' }, el('button', { textContent: label, onclick: () => {
      sortDir = sortKey === key ? -sortDir : (key === 'newest' || key === 'deg' ? -1 : 1); sortKey = key; renderList(); } }));
    if (sortKey === key) th.setAttribute('aria-sort', sortDir > 0 ? 'ascending' : 'descending');
    head.append(th);
  }
  const value = (n) => (sortKey === 'deg' ? n.deg : sortKey === 'section' ? Math.max(0, sectionIndex(n.m.section)) * 1000 : (n.m[sortKey] || '').toString().toLowerCase());
  const rows = nodes.filter((n) => n.match).sort((a, b) => {
    const va = value(a), vb = value(b);
    return (va < vb ? -1 : va > vb ? 1 : a.m.title.localeCompare(b.m.title)) * sortDir;
  });
  const body = el('tbody');
  for (const node of rows) {
    const dot = el('span', { className: 'dot' }); dot.style.background = node.color;
    const when = el('td', { className: 'num' }, el('span', { className: node.m.stale ? 'old' : '', textContent: niceDate(node.m.newest) }));
    const tr = el('tr', { className: 'row', tabIndex: 0 },
      el('td', {}, el('span', { className: 't', textContent: node.m.title }), el('span', { className: 'd', textContent: node.m.description })),
      el('td', { className: 'sec' }, dot, node.m.section || 'Not in the index'),
      el('td', { className: 'num', textContent: node.m.type }), when,
      el('td', { className: 'num', textContent: String(node.deg) }));
    tr.onclick = () => select(node);
    tr.onkeydown = (e) => { if (e.key === 'Enter') select(node); };
    body.append(tr);
  }
  sheet(rows.length ? el('table', {}, el('thead', {}, head), body)
                    : el('p', { className: 'empty col', textContent: 'No memories match. Clear the search or the section filter.' }));
}

async function post(path, body) {
  const res = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Hippocampus': '1' }, body: JSON.stringify(body) });
  const out = await res.json();
  if (!res.ok) throw new Error(out.error || 'Request failed');
  return out;
}

function renderInbox() {
  const col = el('div', { className: 'col' }, el('h1', { textContent: 'Inbox' }),
    el('p', { className: 'note', textContent: 'Memories Claude has suggested. Nothing here is live until you approve it.' }));
  if (!data.inbox.length) col.append(el('p', { className: 'empty', textContent: 'Nothing waiting. Say "capture this session" to Claude and its suggestions land here.' }));
  for (const item of data.inbox) {
    const text = el('textarea', { value: item.raw, spellcheck: false });
    text.setAttribute('aria-label', `Text of ${item.name}`);
    const section = el('select'); section.setAttribute('aria-label', 'Section to file it under');
    const places = data.index_sections;
    for (const name of places) section.append(el('option', { textContent: name }));
    const word = { user: /who|about/i, feedback: /how|work/i, reference: /tool|setup|machine|reference/i, project: /project/i }[item.type];
    const guess = word ? places.findIndex((name) => word.test(name)) : -1;
    if (guess >= 0) section.selectedIndex = guess;
    const approve = el('button', { className: 'btn go', textContent: item.replaces ? 'Approve and replace' : 'Approve' });
    const reject = el('button', { className: 'btn', textContent: 'Reject' });
    const act = async (work, done) => {
      approve.disabled = reject.disabled = true;
      try { await work(); toast(done); await load(); } catch (err) { toast(err.message, true); approve.disabled = reject.disabled = false; }
    };
    approve.onclick = () => act(() => post('/api/approve', { name: item.name, section: places.length ? section.value : '', text: text.value }), `Approved ${item.name}`);
    reject.onclick = () => act(() => post('/api/reject', { name: item.name }), `Rejected ${item.name}. Moved to holding, not deleted`);
    const meta = el('div', { className: 'meta', textContent: `${item.type}, proposed ${item.proposed || 'earlier'}${item.reason ? '. ' + item.reason : ''}` });
    if (item.replaces) meta.append(el('div', { className: 'replaces', textContent: `Replaces ${item.replaces}. The old version is kept in holding.` }));
    col.append(el('div', { className: 'card' }, el('h2', { textContent: item.name }), meta, text,
      el('div', { className: 'row' }, approve, reject, ...(places.length ? [el('span', { className: 'meta', textContent: 'File under' }), section] : []))));
  }
  sheet(col);
}

function renderHealth() {
  const r = data.review;
  const col = el('div', { className: 'col' }, el('h1', { textContent: 'Health' }),
    el('p', { className: 'note', textContent: `${r.total} memories checked. Fix one in Obsidian, or ask Claude to update it.` }));
  const group = (title, rows, render) => {
    if (!rows.length) return;
    const ul = el('ul');
    for (const row of rows) ul.append(render(row));
    col.append(el('div', { className: 'group' }, el('h2', { textContent: `${title} (${rows.length})` }), ul));
  };
  const memoryLink = (name) => {
    const node = byName.get(name) || nodes.find((n) => n.m.file === name);
    return node ? el('button', { className: 'link', textContent: node.m.title, onclick: () => select(node) }) : el('span', { textContent: name });
  };
  const load = r.index_load;
  if (load && load.state !== 'ok') {
    const what = load.state === 'over' ? 'MEMORY.md is over the load limit, so the end of it is never read' : 'MEMORY.md is close to the load limit';
    col.append(el('div', { className: 'group' }, el('h2', { textContent: what }),
      el('ul', {}, el('li', { textContent: `${load.lines} lines, ${(load.bytes / 1000).toFixed(1)} KB. Claude Code loads the first ${load.max_lines} lines or ${load.max_bytes / 1000} KB. Shorten the one-line hooks or merge entries.` }))));
  }
  group('May be out of date', r.stale, (s) => el('li', {}, memoryLink(s.name), el('span', { className: 'sub', textContent: `${s.age_days} days since its latest date. ${s.why}.` })));
  group('Overlap, so check they agree', r.possible_overlaps, (o) => el('li', {}, memoryLink(o.a), ' and ', memoryLink(o.b)));
  group('Not listed in MEMORY.md, so never loaded', r.not_in_index, (f) => el('li', {}, memoryLink(f)));
  group('MEMORY.md points to files that are gone', r.index_points_to_missing, (f) => el('li', { textContent: f }));
  group('Links to memories that do not exist', r.broken_links, (f) => el('li', { textContent: f }));
  group('No description', r.missing_description, (f) => el('li', {}, memoryLink(f)));
  if (col.children.length === 2) col.append(el('p', { className: 'empty', textContent: 'Nothing to fix.' }));
  sheet(col);
}

/* ---------- chrome ---------- */
function renderLegend() {
  const box = $('legend');
  box.replaceChildren();
  box.classList.toggle('filtering', sectionFilter !== null);
  const names = [...data.sections];
  for (const name of names) {
    const count = nodes.filter((n) => n.m.section === name).length;
    if (!count) continue;
    const dot = el('span', { className: 'dot' }); dot.style.background = colorOf(name);
    const label = el('span', {}, name);
    if (view === 'brain') label.append(el('span', { className: 'where', textContent: REGION_NAME[regionOf(name)] }));
    const button = el('button', { title: 'Show only this section' }, dot, label, el('span', { className: 'num', textContent: String(count) }));
    button.setAttribute('aria-pressed', String(sectionFilter === name));
    button.onclick = () => { sectionFilter = sectionFilter === name ? null : name; applyFilters(); renderLegend(); };
    box.append(button);
  }
}
function setView(name) {
  view = name;
  for (const button of document.querySelectorAll('.views button')) button.setAttribute('aria-selected', String(button.dataset.view === name));
  const onStage = STAGE_VIEWS.includes(name);
  $('sheet').hidden = onStage;
  $('sheet').classList.toggle('beside-legend', name === 'list');
  $('legend').hidden = name === 'inbox' || name === 'health' || name === 'timeline';
  $('hint').textContent = HINTS[name] || '';
  canvas.style.pointerEvents = onStage ? 'auto' : 'none';
  hover = null;
  if (onStage) {
    cam.tZoom = 1; cam.tPanX = cam.tPanY = 0;
    cam.tRotX = name === 'brain' ? 0.1 : 0;
    cam.tRotY = name === 'brain' ? Math.PI : 0;
    if (name === 'brain') { userTurned = false; born = performance.now() - 4000; }
  }
  if (name === 'list') renderList();
  if (name === 'inbox') renderInbox();
  if (name === 'health') renderHealth();
  renderLegend();
}
for (const button of document.querySelectorAll('.views button')) button.onclick = () => setView(button.dataset.view);

$('q').addEventListener('input', () => { query = $('q').value.trim(); applyFilters(); });
$('q').addEventListener('keydown', async (e) => {
  if (e.key !== 'Enter' || !query) return;
  try {
    const found = await (await fetch('/api/search?q=' + encodeURIComponent(query))).json();
    const parts = [el('h2', { textContent: `Search: ${query}` })];
    const mems = found.memories.map((h) => byName.get(h.name) || nodes.find((n) => n.m.stem === h.name)).filter(Boolean);
    parts.push(...related('Memories', mems));
    parts.push(el('h3', { className: 'sub', textContent: found.sessions.length ? 'Past sessions' : 'No past sessions mention this' }));
    for (const hit of found.sessions) {
      parts.push(el('div', { className: 'hit' },
        el('div', { className: 'when', textContent: `${niceDate(hit.ts.slice(0, 10))}, ${hit.role === 'user' ? 'you' : 'Claude'}${hit.title ? ', in "' + hit.title + '"' : ''}` }),
        el('div', { className: 'snip', textContent: hit.snippet.replace(/\s+/g, ' ') })));
    }
    selected = null; openPanel(...parts);
  } catch (err) { toast('Search failed. Is Hippocampus still running?', true); }
});
document.addEventListener('keydown', (e) => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
  if (e.key === 'Escape') { if (typing) document.activeElement.blur(); else closePanel(); }
  if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === '/') { e.preventDefault(); $('q').focus(); }
  const quick = { 1: 'brain', 2: 'graph', 3: 'timeline', 4: 'list' }[e.key];
  if (quick) setView(quick);
});

async function load() {
  try { data = await (await fetch('/api/state')).json(); }
  catch (err) { return toast('Hippocampus is not running. Start it again with: hippocampus ui', true); }
  build();
  renderFolders();
  $('demo').hidden = !data.demo;
  const r = data.review, issues = r.stale.length + r.not_in_index.length + r.index_points_to_missing.length + r.broken_links.length;
  $('tab-inbox').replaceChildren('Inbox', data.inbox.length ? el('span', { className: 'n', textContent: String(data.inbox.length) }) : '');
  $('tab-health').replaceChildren('Health', issues ? el('span', { className: 'n', textContent: String(issues) }) : '');
  setViewQuiet();
}
function renderFolders() {
  const box = $('folder-box'), pick = $('folder');
  box.hidden = data.folders.length < 2;
  pick.replaceChildren(...data.folders.map((f) => el('option', { value: f.dir, textContent: f.label, selected: f.dir === data.memory_dir })));
  pick.onchange = async () => {
    try { await post('/api/folder', { dir: pick.value }); closePanel(); sectionFilter = null; await load(); }
    catch (err) { toast(err.message, true); }
  };
}
function setViewQuiet() {
  if (!nodes.length && STAGE_VIEWS.includes(view)) {
    $('sheet').hidden = false;
    sheet(el('div', { className: 'col' }, el('h1', { textContent: 'No memories here yet' }),
      el('p', { className: 'note', textContent: `Nothing is saved in ${data.memory_dir}. Claude Code writes memories there as you work, or you can ask it to remember something. To look around first, run: hippocampus demo` })));
  }
  if (view === 'list') renderList();
  if (view === 'inbox') renderInbox();
  if (view === 'health') renderHealth();
  renderLegend();
  $('hint').textContent = HINTS[view] || '';
}

window.addEventListener('resize', resize);
setInterval(() => { fetch('/api/ping').catch(() => {}); }, 30000);
document.addEventListener('visibilitychange', () => { if (!document.hidden && data) load(); });
resize();
dust = makeBrain(9500);
cam.cx = W / 2;
load().then(() => { if (data) { born = performance.now(); requestAnimationFrame(frame); } });
