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
const TOUR = [
  { view: 'brain', title: 'Brain', text: 'Every bright point is one memory, and each section of MEMORY.md has its own lobe. Drag to turn it, scroll to zoom, click a point to read it.' },
  { view: 'graph', title: 'Graph', text: 'The same memories, arranged by what links to what. Memories that mention each other end up side by side.' },
  { view: 'timeline', title: 'Timeline', text: 'Each memory is placed by the latest date it mentions. A red ring marks one that may be out of date.' },
  { view: 'list', title: 'List', text: 'Everything in one table. Click a column heading to sort by it.' },
  { view: 'brain', point: 'tools', title: 'Search, Inbox and Health', text: 'Search filters as you type, and Enter also searches your past sessions. Inbox holds what Claude has suggested until you approve it. Health lists what needs fixing.' },
];
let tourStep = -1, tourOffered = false;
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

/* ---------- the brain: a surface of points, sculpted from a few rounded forms and then folded ---------- */
function noise3(x, y, z) {                               // smooth noise in 0..1
  const xi = Math.floor(x), yi = Math.floor(y), zi = Math.floor(z);
  const fx = x - xi, fy = y - yi, fz = z - zi;
  const u = fx * fx * (3 - 2 * fx), v = fy * fy * (3 - 2 * fy), w = fz * fz * (3 - 2 * fz);
  const h = (a, b, c) => {
    let n = Math.imul(a, 374761393) ^ Math.imul(b, 668265263) ^ Math.imul(c, 1274126177);
    n = Math.imul(n ^ (n >>> 13), 1103515245);
    return ((n ^ (n >>> 16)) >>> 0) / 4294967296;
  };
  const mix = (a, b, t) => a + (b - a) * t;
  return mix(mix(mix(h(xi, yi, zi), h(xi + 1, yi, zi), u), mix(h(xi, yi + 1, zi), h(xi + 1, yi + 1, zi), u), v),
             mix(mix(h(xi, yi, zi + 1), h(xi + 1, yi, zi + 1), u), mix(h(xi, yi + 1, zi + 1), h(xi + 1, yi + 1, zi + 1), u), v), w);
}
const smooth = (lo, hi, v) => { const t = clamp((v - lo) / (hi - lo), 0, 1); return t * t * (3 - 2 * t); };
/* How raised the surface is at a point: 1 on a fold, 0 in the groove between two folds. */
function foldHeight(kind, x, y, z) {
  if (kind === 2) return 0.72 + 0.28 * Math.abs(Math.sin(Math.atan2(z, x + 0.2) * 7));          // stem: long fibres
  if (kind === 1) return smooth(0.0, 0.42, Math.abs(Math.sin(y * 58 + 2.6 * noise3(x * 3, y * 3, z * 3))));   // cerebellum: fine leaves
  // bands that follow the contour lines of a smooth field wind like the folds of a cortex (or of brain coral)
  const wx = x * 2.5 + 0.9 * noise3(x * 5.1 + 7, y * 5.1, z * 5.1), wy = y * 2.5 + 0.9 * noise3(x * 5.1, y * 5.1 + 19, z * 5.1);
  const wz = z * 2.5 + 0.9 * noise3(x * 5.1, y * 5.1, z * 5.1 + 31);
  return smooth(0.05, 0.34, Math.abs(Math.sin(noise3(wx, wy, wz) * 35.0)));       // wide folds, narrow grooves                                  // cortex: winding grooves
}
/* The shape: rounded forms blended into one surface. Each function says roughly how far a point is outside (+) or inside (-).
   +x is the forehead, +y is up, z runs from ear to ear. */
const ball = (x, y, z, cx, cy, cz, rx, ry, rz) => {    // (plain sqrt: Math.hypot is several times slower, and this runs millions of times)
  const a = (x - cx) / rx, b = (y - cy) / ry, c = (z - cz) / rz;
  return (Math.sqrt(a * a + b * b + c * c) - 1) * (rx < ry ? (rx < rz ? rx : rz) : (ry < rz ? ry : rz));
};
const blend = (a, b, k) => { const h = Math.max(k - Math.abs(a - b), 0) / k; return Math.min(a, b) - h * h * k / 4; };
const carve = (a, b, k) => -blend(-a, -b, k);
const hit = { kind: 0, cortex: 0, temporal: 0 };          // what the last call to shape() found
function shape(x, y, z) {
  x /= 0.92; y /= 1.07;                                    // a real brain is shorter and taller than the forms below
  const az = Math.abs(z);
  // one half of the cerebrum: a long body, a blunt forehead end, a narrower back, a crown, and a flat underside
  let c = ball(x, y, az, -0.05, 0.24, 0.27, 0.88, 0.55, 0.40);
  c = blend(c, ball(x, y, az, 0.50, 0.21, 0.25, 0.46, 0.37, 0.34), 0.14);
  c = blend(c, ball(x, y, az, -0.64, 0.13, 0.21, 0.38, 0.35, 0.28), 0.14);
  c = blend(c, ball(x, y, az, -0.25, 0.43, 0.26, 0.55, 0.41, 0.36), 0.14);
  c = carve(c, -(y + 0.13), 0.10);
  // the temporal lobe hangs below and points forward, leaving a groove where it meets the rest
  const t = ball(x, y + 0.16 * (x - 0.12), az, 0.10, -0.19, 0.43, 0.55, 0.205, 0.24);
  let d = carve(blend(c, t, 0.03), 0.02 - az, 0.05);      // and the two halves stay apart
  hit.kind = 0; hit.cortex = c; hit.temporal = t;
  const cb = ball(x, y, az, -0.57, -0.33, 0.18, 0.31, 0.205, 0.32);                 // cerebellum, tucked under the back
  if (cb < d) { d = cb; hit.kind = 1; }
  const h = clamp(((x + 0.10) * -0.11 + (y + 0.10) * -0.52) / 0.2825, 0, 1);        // stem: a short tapering column
  const sx = x + 0.10 + 0.11 * h, sy = y + 0.10 + 0.52 * h;
  let st = Math.sqrt(sx * sx + sy * sy + z * z) - (0.135 - 0.045 * h);
  st = blend(st, ball(x, y, z, -0.04, -0.31, 0, 0.17, 0.15, 0.18), 0.05);           // with the bulge of the pons
  if (st < d) { d = st; hit.kind = 2; }
  return d;
}

function makeBrain(count) {
  const rnd = rng(11);
  const pos = new Float32Array(count * 3), nrm = new Float32Array(count * 3);
  const region = new Float32Array(count), shade = new Float32Array(count), grow = new Float32Array(count), seed = new Float32Array(count);
  // find the small boxes of space the surface passes through, then scatter points only in those
  const CELL = 0.045, X0 = -1.03, Y0 = -1.0, Z0 = -0.80, NX = 45, NY = 44, NZ = 36, cells = [];
  for (let ix = 0; ix < NX; ix++) for (let iy = 0; iy < NY; iy++) for (let iz = 0; iz < NZ; iz++) {
    if (Math.abs(shape(X0 + (ix + 0.5) * CELL, Y0 + (iy + 0.5) * CELL, Z0 + (iz + 0.5) * CELL)) < 0.07) cells.push(ix, iy, iz);
  }
  const sample = [], every = Math.max(1, Math.floor(count / 9500)), E = 0.004, BAND = 0.03;
  let n = 0, guard = 0;
  while (n < count && guard++ < count * 30) {
    const cell = Math.floor(rnd() * (cells.length / 3)) * 3;
    let x = X0 + (cells[cell] + rnd()) * CELL, y = Y0 + (cells[cell + 1] + rnd()) * CELL, z = Z0 + (cells[cell + 2] + rnd()) * CELL;
    const f = shape(x, y, z);
    if (Math.abs(f) > BAND) continue;
    const kind = hit.kind, cortex = hit.cortex, temporal = hit.temporal;
    let nx = (shape(x + E, y, z) - f) / E, ny = (shape(x, y + E, z) - f) / E, nz = (shape(x, y, z + E) - f) / E;
    const g = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1;
    if (Math.abs(f) / g > BAND) continue;                 // an even layer either side of the surface, so points spread evenly
    nx /= g; ny /= g; nz /= g;
    x -= nx * f / g; y -= ny * f / g; z -= nz * f / g;    // drop the point onto the surface
    const f2 = shape(x, y, z);
    x -= nx * f2 / g; y -= ny * f2 / g; z -= nz * f2 / g;
    if (kind === 0 && Math.abs(z) < 0.04 && Math.abs(nz) > 0.6) continue;         // the hidden faces between the halves
    const base = foldHeight(kind, x, y, z);
    let name = kind === 1 ? 'cerebellum' : 'stem', h = base;
    if (kind === 0) {
      const wobble = 0.16 * (noise3(x * 4 + 5, y * 4, z * 4) - 0.5);
      const central = x - (-0.13 + 0.42 * (0.72 - y)) + wobble;                   // the groove between frontal and parietal lobes
      if (temporal < cortex + 0.012) name = 'temporal';
      else name = central > 0 ? 'frontal' : x + wobble < -0.63 ? 'occipital' : 'parietal';
      if (name !== 'temporal' && y > 0.02) h = Math.min(h, smooth(0.0, 0.015, Math.abs(central)));
      if (Math.abs(cortex) < 0.07 && Math.abs(temporal) < 0.07) h = Math.min(h, smooth(0.0, 0.045, Math.abs(temporal - cortex)));
    }
    // fold the surface: raise the folds, leave the grooves low, and tilt the normal to match
    const depth = kind === 0 ? 0.034 : kind === 1 ? 0.014 : 0.006;
    let ax = -nz, ay = 0, az = nx;                         // a direction along the surface
    const al = Math.hypot(ax, az);
    if (al < 0.05) { ax = 1; az = 0; } else { ax /= al; az /= al; }
    const bx = ny * az - nz * ay, by = nz * ax - nx * az, bz = nx * ay - ny * ax;   // and the one across it
    const e = 0.012;
    const da = (foldHeight(kind, x + ax * e, y + ay * e, z + az * e) - base) / e;
    const db = (foldHeight(kind, x + bx * e, y + by * e, z + bz * e) - base) / e;
    let mx = nx - depth * 2.2 * (da * ax + db * bx), my = ny - depth * 2.2 * (da * ay + db * by), mz = nz - depth * 2.2 * (da * az + db * bz);
    const ml = Math.hypot(mx, my, mz) || 1; mx /= ml; my /= ml; mz /= ml;
    x += nx * depth * (h - 0.7); y += ny * depth * (h - 0.7); z += nz * depth * (h - 0.7);
    pos[n * 3] = x; pos[n * 3 + 1] = y; pos[n * 3 + 2] = z;
    nrm[n * 3] = mx; nrm[n * 3 + 1] = my; nrm[n * 3 + 2] = mz;
    region[n] = REGIONS.indexOf(name); shade[n] = h; seed[n] = rnd();
    grow[n] = Math.hypot(x + 0.19, y + 0.67, z);          // distance from the foot of the stem
    if (n % every === 0 && h > 0.55) sample.push({ x, y, z, region: name, t: 0, i: n });
    n++;
  }
  let far = 0;
  for (let i = 0; i < n; i++) far = Math.max(far, grow[i]);
  for (let i = 0; i < n; i++) grow[i] /= far;
  for (const p of sample) p.t = grow[p.i];
  window.brainCloud = { count: n, pos, nrm, region, shade, grow, seed };
  return sample;
}

function placeInBrain() {
  const pools = Object.create(null);
  for (const p of dust) (pools[p.region] ||= []).push(p);
  const taken = Object.create(null);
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
  // every pair of memories pushes apart, so the work grows with the square of the count: do fewer rounds for big folders
  const STEPS = Math.round(clamp(3e7 / (P.length * P.length || 1), 40, 460));
  for (let step = 0; step < STEPS; step++) {
    const cool = 1 - step / STEPS;
    const cx = new Map(), cy = new Map(), cn = new Map();  // keyed by section name, which can be any text at all
    nodes.forEach((node, i) => {
      const s = node.m.section;
      cx.set(s, (cx.get(s) || 0) + P[i].x); cy.set(s, (cy.get(s) || 0) + P[i].y); cn.set(s, (cn.get(s) || 0) + 1);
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
      P[i].vx += (cx.get(s) / cn.get(s) - P[i].x) * 0.022 - P[i].x * 0.004;
      P[i].vy += (cy.get(s) / cn.get(s) - P[i].y) * 0.022 - P[i].y * 0.010;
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
let spin = 0, lastTouch = 0, ripple = null, legendHover = null;
const useGL = () => !!(window.brain3d && window.brain3d.ok);
function linkAlpha(a, b, focus) {
  const hot = focus && (a === focus || b === focus);
  const gl = useGL();
  const base = hot ? 0.9 : focus ? 0.05 : view === 'brain' ? (gl ? 0.16 : 0.09) : view === 'timeline' ? 0 : (gl ? 0.30 : 0.22);
  return base * Math.min(a.lit, b.lit) * stageAlpha;
}
/* Turn the brain so a memory on the far side comes round: show the side view of the half it sits on. */
function bringToFront(node) {
  if (view !== 'brain') return;
  const p = node.targets.brain, cy = Math.cos(cam.tRotY), sy = Math.sin(cam.tRotY);
  if (-p.x * sy + p.z * cy < 0.05) return;                // already on the near side
  const side = p.z >= 0 ? Math.PI : 0;                    // the turn that shows that half side-on
  cam.tRotY = side + Math.round((cam.tRotY - side) / 6.2832) * 6.2832;
  cam.tRotX = 0.1;
  userTurned = true; lastTouch = performance.now(); spin = 0;
}
const FOCAL = 3.4, glow = {};

function resize() {
  dpr = Math.min(2, window.devicePixelRatio || 1);
  W = window.innerWidth; H = window.innerHeight;
  canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
}
function shadeSprite() {
  if (glow.shade) return glow.shade;
  const c = document.createElement('canvas'); c.width = c.height = 64;
  const g = c.getContext('2d'), grad = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, 'rgba(9,13,22,.95)'); grad.addColorStop(0.45, 'rgba(9,13,22,.8)'); grad.addColorStop(1, 'rgba(9,13,22,0)');
  g.fillStyle = grad; g.fillRect(0, 0, 64, 64);
  return (glow.shade = c);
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
  const unit = view === 'brain' || !onStage ? Math.min(roomW * 0.42, (H - 120) * 0.47) : Math.min(roomW / 3.5, (H - 170) / 2.15);
  if (view === 'brain' && userTurned && !drag && !selected && !reduced && now - lastTouch > 9000) {
    userTurned = false;                                    // left alone for a while: drift back to the slow sway
    born = now - Math.asin(clamp((((cam.tRotY - Math.PI) % 6.2832 + 9.4248) % 6.2832 - Math.PI) / 0.42, -1, 1)) * 5200;
    cam.tRotY = Math.PI + ((((cam.tRotY - Math.PI) % 6.2832) + 9.4248) % 6.2832 - Math.PI);
    cam.rotY = Math.PI + ((((cam.rotY - Math.PI) % 6.2832) + 9.4248) % 6.2832 - Math.PI);
    cam.tRotX = 0.1;
  }
  if (view === 'brain' && !userTurned && !reduced) cam.tRotY = Math.PI + 0.42 * Math.sin((now - born) / 5200);
  if (view === 'brain' && userTurned && !drag && Math.abs(spin) > 0.00002) {      // keep turning a little after a flick
    cam.tRotY -= spin * dt; spin *= Math.exp(-dt / 420);
  }
  // with nothing remembered yet, the brain steps aside (and dims) to leave room for the welcome text
  const empty = !nodes.length, wide = W >= 1000;
  cam.unit += (unit - cam.unit) * ease; cam.cx += (roomW * (empty && wide ? 0.72 : 0.5) - cam.cx) * ease;
  cam.rotY += (cam.tRotY - cam.rotY) * ease; cam.rotX += (cam.tRotX - cam.rotX) * ease;
  cam.zoom += (cam.tZoom - cam.zoom) * ease; cam.panX += (cam.tPanX - cam.panX) * ease; cam.panY += (cam.tPanY - cam.panY) * ease;
  dustAlpha += ((view === 'brain' ? (empty ? (wide ? 0.55 : 0.16) : 1) : 0) - dustAlpha) * ease;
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
  if (stageAlpha < 0.002) {                               // a text page is showing: wipe the stage and stop
    if (useGL()) window.brain3d.render({ stageAlpha: 0 });
    return;
  }
  const grow = reduced ? 2 : Math.min(2, (now - born) / 1500);       // the brain grows from the stem outward
  const focus = hover || selected;

  const gl = useGL();
  const lobe = legendHover !== null ? legendHover : sectionFilter;
  if (!gl && dustAlpha > 0.01) {
    ctx.globalCompositeOperation = 'lighter';
    const dimOthers = lobe !== null ? regionOf(lobe) : null;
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
    node.far = view === 'brain' ? clamp((z2 + 0.05) / 0.3, 0, 1) * dustAlpha : 0;      // 1 = on the far side of the brain
    if (node !== focus && !(focus && focus.near.has(node))) lit *= 1 - 0.55 * node.far;
    node.lit = lit * appear;
  }

  if (gl) {
    const lit = lobe !== null ? regionOf(lobe) : null;
    const owner = (region) => data.sections.findIndex((_, i) => REGIONS[i % REGIONS.length] === region);
    window.brain3d.render({
      now, W, H, dpr, cam, reduced, dustAlpha, stageAlpha, grow, nodes, focus,
      links: links.map(([a, b]) => [a, b, linkAlpha(a, b, focus), !!(focus && (a === focus || b === focus))]),
      regionColors: REGIONS.map((region) => { const o = owner(region); return o < 0 ? UNFILED : COLORS[o % COLORS.length]; }),
      regionDim: REGIONS.map((region) => (lit && lit !== region ? 0.35 : 1)),
      regionLit: REGIONS.map((region) => (lit === region ? 1 : 0)),
      ripple: ripple && !reduced && now - ripple.at < 4000 ? { ...ripple.p, age: (now - ripple.at) / 1000 } : null,
    });
  }

  ctx.lineCap = 'round';
  for (const [a, b] of gl ? [] : links) {
    const hot = focus && (a === focus || b === focus);
    const alpha = linkAlpha(a, b, focus);
    if (alpha < 0.01) continue;
    ctx.globalAlpha = alpha; ctx.lineWidth = hot ? 1.5 : 1;
    if (hot) { const g = ctx.createLinearGradient(a.sx, a.sy, b.sx, b.sy); g.addColorStop(0, a.color); g.addColorStop(1, b.color); ctx.strokeStyle = g; }
    else ctx.strokeStyle = '#9fb0d0';
    ctx.beginPath(); ctx.moveTo(a.sx, a.sy); ctx.lineTo(b.sx, b.sy); ctx.stroke();
  }

  const order = [...nodes].sort((a, b) => b.depth - a.depth);
  for (const node of order) {
    const onBrain = dustAlpha * (1 - node.far);          // sitting on the near surface of the brain
    const r = node.r * node.ss * Math.sqrt(cam.zoom) * (node === focus ? 1.25 : 1) * (1 + 0.3 * onBrain);
    if (onBrain > 0.05) {                                  // clear a dark patch of surface so the memory stands out
      ctx.globalAlpha = node.lit * stageAlpha * onBrain * 0.85;
      ctx.drawImage(shadeSprite(), node.sx - r * 3.4, node.sy - r * 3.4, r * 6.8, r * 6.8);
    }
    ctx.globalAlpha = node.lit * stageAlpha * 0.6;
    ctx.drawImage(glowSprite(node.color), node.sx - r * 3.4, node.sy - r * 3.4, r * 6.8, r * 6.8);
    ctx.globalAlpha = node.lit * stageAlpha;
    ctx.fillStyle = node.color; ctx.beginPath(); ctx.arc(node.sx, node.sy, r, 0, 6.2832); ctx.fill();
    ctx.fillStyle = 'rgba(255,255,255,.82)'; ctx.beginPath(); ctx.arc(node.sx, node.sy, r * 0.38, 0, 6.2832); ctx.fill();
    if (onBrain > 0.05) {
      ctx.globalAlpha = node.lit * stageAlpha * onBrain * 0.9;
      ctx.strokeStyle = '#f4f6fb'; ctx.lineWidth = 1.4; ctx.beginPath(); ctx.arc(node.sx, node.sy, r + 0.7, 0, 6.2832); ctx.stroke();
      ctx.globalAlpha = node.lit * stageAlpha;
    }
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
  let named = 0;
  for (const node of byWeight) {
    const strong = node === focus;
    let show = strong || (focus && focus.near.has(node)) || (filtering && node.match && shown <= 14);
    // on the brain, name the best-connected memories that face you, so the points read as memories at a glance
    if (view === 'brain' && !focus && !filtering && node.match && node.far < 0.2 && named < 7) { show = true; named++; }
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
  if (!timeline.lanes.length) return;                      // nothing to draw in an empty folder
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
  drag = { x: e.clientX, y: e.clientY, moved: false }; spin = 0;
  canvas.setPointerCapture(e.pointerId);
});
canvas.addEventListener('pointermove', (e) => {
  if (drag) {
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 4) return;
    drag.moved = true; drag.x = e.clientX; drag.y = e.clientY;
    canvas.classList.add('dragging');
    if (view === 'brain') {
      userTurned = true; lastTouch = performance.now();
      cam.tRotY -= dx * 0.006; cam.tRotX = clamp(cam.tRotX + dy * 0.005, -1.2, 1.2);
      const since = Math.max(8, lastTouch - (drag.at || lastTouch - 16)); drag.at = lastTouch;
      spin = spin * 0.5 + (dx * 0.006 / since) * 0.5;
    }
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
canvas.addEventListener('wheel', (e) => {
  e.preventDefault();
  const before = cam.tZoom, after = clamp(before * (e.deltaY < 0 ? 1.12 : 0.89), 0.5, 5);
  // keep the point under the pointer where it is while zooming
  const ox = e.clientX - cam.cx, oy = e.clientY - (H / 2 + 22);
  cam.tPanX = ox - (ox - cam.tPanX) * after / before; cam.tPanY = oy - (oy - cam.tPanY) * after / before;
  cam.tZoom = after; lastTouch = performance.now();
}, { passive: false });
canvas.addEventListener('dblclick', () => { cam.tZoom = 1; cam.tPanX = cam.tPanY = 0; cam.tRotX = view === 'brain' ? 0.1 : 0; userTurned = false; spin = 0; });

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
  if (node !== selected) { ripple = { p: { ...node.targets.brain }, at: performance.now() }; bringToFront(node); }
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
    const when = el('td', { className: 'num' }, el('span', { className: node.m.stale ? 'old' : '', textContent: niceDate(node.m.newest),
      title: node.m.stale ? `May be out of date: ${node.m.stale}` : '' }));
    const tr = el('tr', { className: 'row', tabIndex: 0 },
      el('td', {}, el('span', { className: 't', textContent: node.m.title }),
        node.m.indexed ? null : el('span', { className: 'flag', textContent: 'not loaded', title: 'Not listed in MEMORY.md, so Claude never loads it' }),
        el('span', { className: 'd', textContent: node.m.description })),
      el('td', { className: 'sec' }, dot, node.m.section || 'Not in the index'),
      el('td', { className: 'num', textContent: node.m.type }), when,
      el('td', { className: 'num', textContent: String(node.deg) }));
    tr.style.setProperty('--c', node.color);
    tr.onclick = () => select(node);
    tr.onkeydown = (e) => { if (e.key === 'Enter') select(node); };
    body.append(tr);
  }
  const filtered = rows.length !== nodes.length;
  const tally = el('p', { className: 'tally' }, filtered ? `${rows.length} of ${nodes.length} memories match` : `${nodes.length} memories`);
  if (filtered) tally.append(el('button', { className: 'link', textContent: 'Show all', onclick: () => {
    $('q').value = ''; query = ''; sectionFilter = null; applyFilters(); renderLegend(); } }));
  sheet(tally, rows.length ? el('table', {}, el('thead', {}, head), body)
                           : el('p', { className: 'empty', textContent: 'No memories match. Clear the search or the section filter.' }));
}

async function post(path, body) {
  const res = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Hippocampus': '1' }, body: JSON.stringify(body) });
  const out = await res.json();
  if (!res.ok) throw new Error(out.error || 'Request failed');
  return out;
}

function renderInbox() {
  const waiting = data.inbox.length;
  const col = el('div', { className: 'col' }, el('h1', { textContent: 'Inbox' }),
    el('p', { className: 'note', textContent: `${waiting ? (waiting === 1 ? 'One memory' : waiting + ' memories') + ' Claude has suggested.' : 'Memories Claude suggests wait here.'} Nothing is live until you approve it, and a rejected one is moved to holding, not deleted.` }));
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
    // show it the way it will read once saved; the raw text is one click away for editing
    const preview = el('div', { className: 'preview' });
    const show = () => {
      const raw = text.value.replace(/\r\n/g, '\n');
      const front = raw.match(/^---\n([\s\S]*?)\n---\n?/);
      const said = front && front[1].match(/^description:\s*"?(.*?)"?\s*$/m);
      preview.replaceChildren(said && said[1] ? el('p', { className: 'lede', textContent: said[1] }) : '', prose(front ? raw.slice(front[0].length) : raw));
    };
    text.addEventListener('input', show); show();
    const head = el('div', { className: 'card-head' }, el('h2', { textContent: item.name }),
      el('span', { className: 'chip', textContent: item.type || 'no type' }),
      el('span', { className: 'meta', textContent: `Suggested ${item.proposed ? niceDate(item.proposed.slice(0, 10)) : 'earlier'}` }));
    col.append(el('div', { className: 'card' }, head,
      item.reason ? el('p', { className: 'why', textContent: `Why Claude suggested it: ${item.reason}` }) : null,
      item.replaces ? el('p', { className: 'replaces', textContent: `Approving replaces ${item.replaces}. The old version is kept in holding.` }) : null,
      preview,
      el('details', {}, el('summary', { textContent: 'Edit the text before approving' }), text),
      el('div', { className: 'row' }, approve, reject, ...(places.length ? [el('span', { className: 'meta', textContent: 'File under' }), section] : []))));
  }
  sheet(col);
}

function renderHealth() {
  const r = data.review;
  const col = el('div', { className: 'col' }, el('h1', { textContent: 'Health' }),
    el('p', { className: 'note', textContent: `${r.total} memories checked. Click one to read it, then fix it in Obsidian or ask Claude to update it.` }));
  let found = 0;
  const group = (title, why, serious, rows, render) => {
    if (!rows.length) return;
    found++;
    const ul = el('ul');
    for (const row of rows) ul.append(render(row));
    col.append(el('div', { className: 'group' + (serious ? ' serious' : '') },
      el('h2', {}, title, el('span', { className: 'n', textContent: String(rows.length) })),
      el('p', { className: 'why', textContent: why }), ul));
  };
  const memoryLink = (name) => {
    const node = byName.get(name) || nodes.find((n) => n.m.file === name);
    return node ? el('button', { className: 'link', textContent: node.m.title, onclick: () => select(node) }) : el('span', { textContent: name });
  };
  const load = r.index_load;
  if (load) {                                              // how much of the index Claude Code actually reads
    const bar = (label, used, max, shown) => {
      const fill = el('span'); fill.style.width = `${Math.min(100, (used / max) * 100)}%`;
      return el('div', { className: 'meter' }, el('span', { className: 'what', textContent: label }),
        el('span', { className: 'track' }, fill), el('span', { className: 'amount', textContent: shown }));
    };
    const verdict = { ok: 'All of it fits.', near: 'It is close to the limit. Shorten the one-line hooks or merge entries before it is cut off.',
      over: 'It is over the limit, so the end of it is never read. Shorten the one-line hooks or merge entries.' }[load.state];
    col.append(el('div', { className: `load ${load.state}` }, el('h2', { textContent: 'How much of MEMORY.md Claude reads' }),
      el('p', { className: 'why', textContent: `Claude Code loads the first ${load.max_lines} lines or ${load.max_bytes / 1000} KB of MEMORY.md when a session starts. ${verdict}` }),
      bar('Lines', load.lines, load.max_lines, `${load.lines} of ${load.max_lines}`),
      bar('Size', load.bytes, load.max_bytes, `${(load.bytes / 1000).toFixed(1)} of ${load.max_bytes / 1000} KB`)));
  }
  group('Not listed in MEMORY.md', 'Claude only loads what the index lists, so these are never read.', true, r.not_in_index, (f) => el('li', {}, memoryLink(f)));
  group('MEMORY.md points to files that are gone', 'The index promises a memory that is not there.', true, r.index_points_to_missing, (f) => el('li', { textContent: f }));
  group('Links to memories that do not exist', 'A [[link]] in one memory names another that was renamed or never written.', true, r.broken_links, (f) => el('li', { textContent: f }));
  group('May be out of date', 'These mention dates or plans that have probably passed.', false, r.stale, (s) => el('li', {}, memoryLink(s.name), el('span', { className: 'sub', textContent: `${s.age_days} days since its latest date. ${s.why[0].toUpperCase() + s.why.slice(1)}.` })));
  group('Overlap', 'Two memories cover the same ground. Check that they agree, or merge them.', false, r.possible_overlaps, (o) => el('li', {}, memoryLink(o.a), ' and ', memoryLink(o.b)));
  group('No description', 'The description is what Claude sees when deciding whether a memory is relevant.', false, r.missing_description, (f) => el('li', {}, memoryLink(f)));
  if (!found) col.append(el('p', { className: 'empty', textContent: 'Nothing to fix.' }));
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
    button.onpointerenter = button.onfocus = () => { legendHover = name; };
    button.onpointerleave = button.onblur = () => { legendHover = null; };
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
  if (tourStep >= 0 && !typing) {
    if (e.key === 'Escape') return showTour(-1);
    if (e.key === 'ArrowRight') return showTour(tourStep + 1 > TOUR.length ? -1 : tourStep + 1);
    if (e.key === 'ArrowLeft' && tourStep > 0) return showTour(tourStep - 1);
  }
  if (e.key === 'Escape') { if (typing) document.activeElement.blur(); else closePanel(); }
  if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === '/') { e.preventDefault(); $('q').focus(); }
  const quick = { 1: 'brain', 2: 'graph', 3: 'timeline', 4: 'list' }[e.key];
  if (quick) setView(quick);
});

/* ---------- the welcome tour: a short walk through the real views ---------- */
function tourSeen() { try { return localStorage.getItem('hippocampus.tour') === 'done'; } catch (err) { return true; } }
function showTour(step) {
  const box = $('tour');
  if (step < 0 || step > TOUR.length) {
    tourStep = -1; box.hidden = true; document.body.removeAttribute('data-tour');
    try { localStorage.setItem('hippocampus.tour', 'done'); } catch (err) { /* private window: it will offer again */ }
    return;
  }
  tourStep = step;
  const stop = TOUR[step - 1];
  const button = (label, to, main) => el('button', { className: 'btn' + (main ? ' go' : ''), textContent: label, onclick: () => showTour(to) });
  if (stop) { closePanel(); if (view !== stop.view) setView(stop.view); }
  document.body.dataset.tour = stop ? stop.point || stop.view : 'start';
  const count = nodes.length === 1 ? 'one memory' : `${nodes.length} memories`;
  box.replaceChildren(
    el('h2', { id: 'tour-title', textContent: stop ? stop.title : 'This is what Claude Code remembers' }),
    el('p', { textContent: stop ? stop.text : `${count[0].toUpperCase() + count.slice(1)}, read from ${data.memory_dir}. Nothing here leaves your computer. A short tour shows the four ways to look at them.` }),
    el('div', { className: 'row' },
      stop ? el('span', { className: 'step', textContent: `${step} of ${TOUR.length}` }) : null,
      stop ? button('Back', step - 1, false) : button('Skip', -1, false),
      stop ? button(step === TOUR.length ? 'Done' : 'Next', step === TOUR.length ? -1 : step + 1, true) : button('Start the tour', 1, true)));
  box.hidden = false;
  box.querySelector('.go').focus();
}
$('tour-open').onclick = () => showTour(nodes.length ? 0 : -1);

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
  $('tour-open').hidden = !nodes.length;
  if (!tourOffered && nodes.length && !tourSeen()) showTour(0);
  tourOffered = true;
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
    const way = (lead, rest) => el('li', {}, el('strong', { textContent: lead }), ' ' + rest);
    const kind = (name, what) => [el('dt', { textContent: name }), el('dd', { textContent: what })];
    sheet(el('div', { className: 'col welcome' }, el('h1', { textContent: 'Nothing remembered here yet' }),
      el('p', { className: 'note', textContent: `Hippocampus is looking in ${data.memory_dir}, and it is empty. Claude Code writes memories there as you work. Three ways to get the first ones:` }),
      el('ol', {},
        way('Ask Claude to remember something.', 'In any Claude Code session, say "remember that I prefer short answers". It saves a memory, and the memory shows up here.'),
        way('Capture a session.', 'When a session is ending, say "capture this session". Claude suggests memories, and they wait in the Inbox until you approve them.'),
        way('Look around with made-up data.', 'Run "hippocampus demo" in a terminal to see every view filled in.')),
      (data.folders || []).length > 1 ? el('p', { className: 'note', textContent: 'Claude Code keeps memories per project. If yours are somewhere else, pick the folder from the menu at the top.' }) : null,
      el('h2', { textContent: 'What you will see once there are some' }),
      el('dl', {}, ...TOUR.slice(0, 4).flatMap((s) => kind(s.title, s.text)))));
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
dust = makeBrain(170000);
cam.cx = W / 2;
load().then(() => { if (data) { born = performance.now(); requestAnimationFrame(frame); } });
