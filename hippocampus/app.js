'use strict';
/* Hippocampus: one canvas, two layouts of the same memories (brain, timeline) plus plain sheets. */

const COLORS = ['#d4a94f', '#d9514e', '#62b0a2', '#9f84c0', '#6c98c9', '#a9b86f'];   // pigments: ochre, madder, verdigris, mauve, smalt, sage
const REGIONS = ['stem', 'frontal', 'cerebellum', 'temporal', 'parietal', 'occipital'];
const REGION_NAME = { stem: 'brain stem', frontal: 'frontal lobe', cerebellum: 'cerebellum',
                      temporal: 'temporal lobe', parietal: 'parietal lobe', occipital: 'occipital lobe' };
const UNFILED = '#a39e94';
const STAGE_VIEWS = ['brain', 'timeline'];
const HINTS = {
  brain: 'Drag to turn. Scroll to zoom. Click a point to read it.',
  timeline: 'Placed by the latest date each memory mentions. Red rings may be out of date. Scroll to widen, swipe or drag to slide.',
};
const TOUR = [
  { view: 'brain', title: 'Brain', text: 'Every bright point is one memory, and each section of MEMORY.md has its own lobe. Drag to turn it, scroll to zoom, click a point to read it.' },
  { view: 'timeline', title: 'Timeline', text: 'Each memory is placed by the latest date it mentions. A red ring marks one that may be out of date.' },
  { view: 'list', title: 'List', text: 'Everything in one table. Click a column heading to sort by it.' },
  { view: 'insights', title: 'Insights', text: 'How your memories have grown, how fresh each section is, and which ones the others lean on. Click any figure to see the memories behind it.' },
  { view: 'sessions', title: 'Sessions', text: 'A line or two on what each recent session did. Click one to read what was said. It fills in once you run the nightly read (hippocampus nightly).' },
  { view: 'brain', point: 'tools', title: 'Search and Health', text: 'Search filters as you type, and Enter also searches your past sessions. Click the glowing hippocampus for a summary of everything. Health lists what needs fixing.' },
];
let tourStep = -1, tourOffered = false;
// the same words `hippocampus setup` prints for someone whose memories so far live in Claude's chat app
const FIRST_MEMORIES = 'Save what you already know about me into Hippocampus. Go through everything you remember about me from our past chats (who I am, how I like to work, my projects, the people and tools I mention, decisions I have made) and call the memory_save tool once for each separate topic, with a short name, a one-line description and the details. Search with memory_search first so nothing is saved twice. When you are done, tell me how many memories you saved and call open_app so I can see them.';
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const node = Object.assign(document.createElement(tag), props);
  for (const kid of kids) if (kid !== null && kid !== undefined) node.append(kid);
  return node;
};

let data = null, nodes = [], byName = new Map(), byStem = new Map(), links = [], dust = [], timeline = null;
let view = 'brain', selected = null, hover = null, query = '', sectionFilter = null;
let sortKey = 'title', sortDir = 1, sortBefore = null;   // sortBefore: the order to go back to when a search is cleared
let picked = null;                                         // what a figure on Insights was clicked for, { label, test }, until cleared
let kindFilter = null, whenFilter = '', flagFilter = '';  // the List page's own filters: kind, how recent, and what needs a look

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
/* Every request to the app's server goes through here. A 403 means this window's key is no longer good (the server was
   restarted, or the app was opened again somewhere else): say so once, and keep saying it, with the text on the page kept. */
const SIGNED_OUT = 'This window was signed out. Copy any unsaved text, then open Hippocampus from its icon.';
let signedOut = false;
function setSignedOut(on) {
  if (on === signedOut) return;
  signedOut = on;
  $('signed-out').textContent = on ? SIGNED_OUT : ''; $('signed-out').hidden = !on;
  document.body.classList.toggle('signed-out', on);
  document.documentElement.style.setProperty('--notice-h', on ? $('signed-out').offsetHeight + 'px' : '0px');
  document.title = on ? 'Hippocampus (signed out)' : 'Hippocampus';      // so the icon opens a new window, not this one (web.py, show)
}
async function ask(path, init) {
  const res = await fetch(path, init);
  if (res.status === 403) { setSignedOut(true); throw new Error(SIGNED_OUT); }
  if (res.ok) setSignedOut(false);                         // opened again from the icon: a window of the same browser works again
  return res;
}
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
function toast(text, bad = false) {
  if (signedOut && text === SIGNED_OUT) return;              // it is already on the page, and stays there
  const t = $('toast');
  t.textContent = text;
  t.className = 'toast on' + (bad ? ' bad' : '');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.className = 'toast'; }, Math.max(3200, text.length * 55));   // a long one stays long enough to read
}
function sectionIndex(name) { return data.sections.indexOf(name); }
function colorOf(section) { const i = sectionIndex(section); return i < 0 ? UNFILED : COLORS[i % COLORS.length]; }
function regionOf(section) { const i = sectionIndex(section); return i < 0 ? 'parietal' : REGIONS[i % REGIONS.length]; }
function niceDate(iso) {
  return new Date(iso + 'T12:00:00').toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
}

/* ---------- the brain ----------
   The cerebrum is a real one: the average surface of 40 people's MRI scans (brain.bin, see tools/make_brain.py).
   The cerebellum and stem beneath it are modelled. +x is the forehead, +y is up, z runs from ear to ear. */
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
/* How raised the modelled parts are at a point: 1 on a fold, 0 in the groove between two. */
function foldHeight(kind, x, y, z) {
  if (kind === 2) return 0.72 + 0.28 * Math.abs(Math.sin(Math.atan2(z, x + 0.22) * 7));          // stem: long fibres
  return smooth(0.0, 0.42, Math.abs(Math.sin(y * 64 + 2.6 * noise3(x * 3, y * 3, z * 3))));       // cerebellum: fine leaves
}
const ball = (x, y, z, cx, cy, cz, rx, ry, rz) => {    // roughly how far a point is outside (+) or inside (-) a rounded form
  const a = (x - cx) / rx, b = (y - cy) / ry, c = (z - cz) / rz;
  return (Math.sqrt(a * a + b * b + c * c) - 1) * (rx < ry ? (rx < rz ? rx : rz) : (ry < rz ? ry : rz));
};
const blend = (a, b, k) => { const h = Math.max(k - Math.abs(a - b), 0) / k; return Math.min(a, b) - h * h * k / 4; };
const MM = 0.0113, MID = -17, HIGH = 16, LIFT = 0.085;     // the scan is in millimetres: this turns them into the units used here
const hit = { kind: 1 };                                  // what the last call to under() found
function under(x, y, z) {                                 // the cerebellum (1) and the stem (2), worked out in millimetres
  const f = x / MM + MID, u = (y - LIFT) / MM + HIGH, s = z / MM;
  let d = ball(f, u, Math.abs(s), -57, -35, 19, 31, 20, 32);
  hit.kind = 1;
  const h = clamp(((f + 20) * -12 + (u + 14) * -44) / 2080, 0, 1);                  // stem: a short tapering column
  const px = f + 20 + 12 * h, py = u + 14 + 44 * h;
  let st = Math.sqrt(px * px + py * py + s * s) - (11.5 - 4 * h);
  st = blend(st, ball(f, u, s, -19, -32, 0, 13, 13, 15), 5);                        // with the bulge of the pons
  if (st < d) { d = st; hit.kind = 2; }
  return d * MM;
}
function lobeOf(x, y, z) {                                // which lobe of the cerebrum a point belongs to
  const f = x / MM + MID + 7 * (noise3(x * 5 + 5, y * 5, z * 5) - 0.5), u = (y - LIFT) / MM + HIGH, s = Math.abs(z / MM);
  const fissure = f > -45 ? -10 + (10 - f) * 0.6 : 23 + (f + 45) * 0.9;             // the long groove above the temporal lobe
  if (f > -68 && f < 32 && u < fissure && (f < 0 || s > 22) && (f < 10 || u < -12)) return 'temporal';
  if (f < -68 - 0.2 * u) return 'occipital';
  const central = u >= 20 ? -8 - 0.55 * (u - 20) : -8 + 0.4 * (20 - u);             // the groove between frontal and parietal
  return f > central ? 'frontal' : 'parietal';
}

/* The hippocampus, which the app is named after: a small curled form deep in each temporal lobe. It is modelled too,
   and it is the heart of the picture: the brain grows out of it and every memory is tied back to it. */
// its path in millimetres: how far forward, how far up, how far out to the side, and how thick. First the hippocampus
// itself (a broad head at the front, tapering to a tail that climbs at the back), then the fornix, the thin arch
// of fibres that leaves the tail, sweeps up and forward under the middle of the brain, and dives to its end.
const CORE_PATH = [[-8, -22, 24, 6.5], [-13, -20, 27, 8.5], [-19, -17, 29, 7.5], [-25, -14, 30, 6.0], [-31, -10, 29, 5.2], [-36, -5, 27, 4.4],
  [-40, 1, 23, 3.6], [-42, 8, 18, 2.8], [-41, 15, 12, 1.7], [-35, 22, 7, 1.4], [-25, 26, 4, 1.3], [-13, 25, 3, 1.3], [-3, 18, 3, 1.3],
  [1, 7, 3, 1.3], [-1, -4, 4, 1.3], [-5, -12, 5, 2.2]];
const CORE_BODY = 7 / 15;                                 // up to here along the path is the hippocampus proper
function coreAt(t, side) {                                // a point along the path (0 at the head) and the thickness there
  const n = CORE_PATH.length - 1, at = clamp(t, 0, 1) * n, k = Math.min(n - 1, Math.floor(at)), u = at - k;
  const P = (q) => CORE_PATH[clamp(q, 0, n)];
  const curve = (c) => {                                  // a smooth line through the path's points
    const a = P(k - 1)[c], b = P(k)[c], d = P(k + 1)[c], e = P(k + 2)[c];
    return 0.5 * (2 * b + (d - a) * u + (2 * a - 5 * b + 4 * d - e) * u * u + (3 * b - a - 3 * d + e) * u * u * u);
  };
  return { x: (curve(0) - MID) * MM, y: (curve(1) - HIGH) * MM + LIFT, z: (side ? -1 : 1) * curve(2) * MM, r: Math.max(0.8, curve(3)) * 1.1 * MM };
}
const CORE = [coreAt(0.2, 0), coreAt(0.2, 1)], CORE_COLOR = '#ffd49a';
let coreDots = [];
function makeCore(count) {
  const rnd = rng(23), pos = new Float32Array(count * 3), seed = new Float32Array(count), along = new Float32Array(count);
  coreDots = [];
  for (let i = 0; i < count; i++) {
    const t = rnd() < 0.8 ? rnd() * CORE_BODY : CORE_BODY + rnd() * (1 - CORE_BODY), c = coreAt(t, i % 2);
    const r = c.r * (t < 0.16 ? 1 + 0.18 * Math.sin(t * 150) : 1) * (0.45 + 0.55 * Math.sqrt(rnd()));   // the head is knuckled
    const a = rnd() * 6.2832, h = rnd() * 2 - 1, w = Math.sqrt(1 - h * h);
    pos[i * 3] = c.x + r * w * Math.cos(a); pos[i * 3 + 1] = c.y + 0.8 * r * h; pos[i * 3 + 2] = c.z + r * w * Math.sin(a);
    seed[i] = rnd(); along[i] = t;
    if (i % 14 === 0) coreDots.push({ x: pos[i * 3], y: pos[i * 3 + 1], z: pos[i * 3 + 2] });
  }
  window.brainCore = { count, pos, seed, along, at: CORE[0] };
}

/* The skin of the modelled parts: every small box the surface passes through gets one corner point; neighbours are joined up. */
function skinUnder() {
  const C = 0.02, X0 = -0.95, Y0 = -0.82, Z0 = -0.62, NX = 60, NY = 46, NZ = 63;
  const at = (i, j, k) => i + NX * (j + NY * k);
  const f = new Float32Array(NX * NY * NZ);
  for (let k = 0; k < NZ; k++) for (let j = 0; j < NY; j++) for (let i = 0; i < NX; i++) f[at(i, j, k)] = under(X0 + i * C, Y0 + j * C, Z0 + k * C);
  const EDGES = [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]];
  const cell = new Int32Array(NX * NY * NZ).fill(-1), pos = [], corner = new Float32Array(8);
  for (let k = 0; k < NZ - 1; k++) for (let j = 0; j < NY - 1; j++) for (let i = 0; i < NX - 1; i++) {
    let inside = 0;
    for (let c = 0; c < 8; c++) { corner[c] = f[at(i + (c & 1), j + ((c >> 1) & 1), k + (c >> 2))]; if (corner[c] < 0) inside++; }
    if (inside === 0 || inside === 8) continue;
    let sx = 0, sy = 0, sz = 0, n = 0;
    for (const [a, b] of EDGES) {
      if ((corner[a] < 0) === (corner[b] < 0)) continue;
      const t = corner[a] / (corner[a] - corner[b]);
      sx += (a & 1) + ((b & 1) - (a & 1)) * t; sy += ((a >> 1) & 1) + (((b >> 1) & 1) - ((a >> 1) & 1)) * t; sz += (a >> 2) + ((b >> 2) - (a >> 2)) * t; n++;
    }
    cell[at(i, j, k)] = pos.length / 3;
    pos.push(X0 + (i + sx / n) * C, Y0 + (j + sy / n) * C, Z0 + (k + sz / n) * C);
  }
  const index = [];
  const quad = (a, b, c, d) => { if (a >= 0 && b >= 0 && c >= 0 && d >= 0) index.push(a, b, c, a, c, d); };
  for (let k = 1; k < NZ - 1; k++) for (let j = 1; j < NY - 1; j++) for (let i = 1; i < NX - 1; i++) {
    const here = f[at(i, j, k)] < 0;
    if (here !== (f[at(i + 1, j, k)] < 0)) quad(cell[at(i, j - 1, k - 1)], cell[at(i, j, k - 1)], cell[at(i, j, k)], cell[at(i, j - 1, k)]);
    if (here !== (f[at(i, j + 1, k)] < 0)) quad(cell[at(i - 1, j, k - 1)], cell[at(i, j, k - 1)], cell[at(i, j, k)], cell[at(i - 1, j, k)]);
    if (here !== (f[at(i, j, k + 1)] < 0)) quad(cell[at(i - 1, j - 1, k)], cell[at(i, j - 1, k)], cell[at(i, j, k)], cell[at(i - 1, j, k)]);
  }
  return { pos, index };
}

/* The whole skin: the scanned cerebrum (if the file arrived) and the modelled parts, as one set of triangles. */
function makeBrainMesh(scan) {
  const low = skinUnder();
  let n0 = 0, t0 = 0, step = 0, sp = null, sd = null, si = null;
  if (scan && scan.byteLength > 16 && new Uint32Array(scan, 0, 1)[0] === 0x4E524248) {            // "HBRN"
    const view = new DataView(scan);
    n0 = view.getUint32(4, true); t0 = view.getUint32(8, true); step = view.getFloat32(12, true);
    sp = new Int16Array(scan, 16, n0 * 3); sd = new Int8Array(scan, 16 + n0 * 6, n0);
    si = new Uint16Array(scan, 16 + n0 * 7 + (n0 % 2), t0 * 3);
  }
  const count = n0 + low.pos.length / 3;
  const pos = new Float32Array(count * 3), nrm = new Float32Array(count * 3), kind = new Float32Array(count), crease = new Float32Array(count);
  const w1 = new Float32Array(count * 3), w2 = new Float32Array(count * 3);    // how much of each region a point is
  const index = new Uint32Array(t0 * 3 + low.index.length);
  for (let v = 0; v < n0; v++) {                           // the scan lists right, forward, up
    pos[v * 3] = (sp[v * 3 + 1] * step - MID) * MM; pos[v * 3 + 1] = (sp[v * 3 + 2] * step - HIGH) * MM + LIFT; pos[v * 3 + 2] = sp[v * 3] * step * MM;
    crease[v] = 1 - smooth(-0.35, 0.85, sd[v] / 60);       // 1 on the crown of a fold, 0 deep in a groove
  }
  index.set(si || [], 0);
  pos.set(low.pos, n0 * 3);
  for (let i = 0; i < low.index.length; i++) index[t0 * 3 + i] = low.index[i] + n0;
  for (let t = 0; t < t0; t++) {                           // the scan brings no normals: each point takes its triangles' average
    const a = index[t * 3] * 3, b = index[t * 3 + 1] * 3, c = index[t * 3 + 2] * 3;
    const ux = pos[b] - pos[a], uy = pos[b + 1] - pos[a + 1], uz = pos[b + 2] - pos[a + 2], vx = pos[c] - pos[a], vy = pos[c + 1] - pos[a + 1], vz = pos[c + 2] - pos[a + 2];
    const cx = uy * vz - uz * vy, cy = uz * vx - ux * vz, cz = ux * vy - uy * vx;
    for (const q of [a, b, c]) { nrm[q] += cx; nrm[q + 1] += cy; nrm[q + 2] += cz; }
  }
  const E = 0.004;
  for (let v = 0; v < count; v++) {
    const x = pos[v * 3], y = pos[v * 3 + 1], z = pos[v * 3 + 2];
    let name;
    if (v < n0) name = lobeOf(x, y, z);
    else {
      const d = under(x, y, z);
      kind[v] = hit.kind; crease[v] = 1; name = hit.kind === 1 ? 'cerebellum' : 'stem';
      nrm[v * 3] = under(x + E, y, z) - d; nrm[v * 3 + 1] = under(x, y + E, z) - d; nrm[v * 3 + 2] = under(x, y, z + E) - d;
    }
    const g = Math.sqrt(nrm[v * 3] ** 2 + nrm[v * 3 + 1] ** 2 + nrm[v * 3 + 2] ** 2) || 1;
    nrm[v * 3] /= g; nrm[v * 3 + 1] /= g; nrm[v * 3 + 2] /= g;
    const r = REGIONS.indexOf(name);
    (r < 3 ? w1 : w2)[v * 3 + (r % 3)] = 1;
  }
  window.brainMesh = { pos, nrm, kind, crease, w1, w2, index };
}

/* The particles: spread evenly over the skin, each one knowing its region, how raised its fold is and which way it faces. */
function makeBrain(count, scan) {
  makeBrainMesh(scan);
  const { pos: P, nrm: N, kind: K, crease: H, index: I } = window.brainMesh, tris = I.length / 3;
  const rnd = rng(11);
  const pos = new Float32Array(count * 3), nrm = new Float32Array(count * 3), bump = new Float32Array(count * 3);
  const region = new Float32Array(count), shade = new Float32Array(count), seed = new Float32Array(count);
  const area = new Float32Array(tris);
  let total = 0;
  for (let t = 0; t < tris; t++) {
    const a = I[t * 3], b = I[t * 3 + 1], c = I[t * 3 + 2];
    const ux = P[b * 3] - P[a * 3], uy = P[b * 3 + 1] - P[a * 3 + 1], uz = P[b * 3 + 2] - P[a * 3 + 2], vx = P[c * 3] - P[a * 3], vy = P[c * 3 + 1] - P[a * 3 + 1], vz = P[c * 3 + 2] - P[a * 3 + 2];
    const cx = uy * vz - uz * vy, cy = uz * vx - ux * vz, cz = ux * vy - uy * vx;
    // what lies deep in a groove is hardly seen, so it gets few particles
    total += (area[t] = Math.sqrt(cx * cx + cy * cy + cz * cz) / 2 * (0.12 + 0.88 * (H[a] + H[b] + H[c]) / 3));
  }
  // each triangle gets its fair share, and no two particles may sit closer than R: that is what makes the spread look combed
  const sample = [], every = Math.max(1, Math.floor(count / 9500)), share = 3 * count / total;
  const R = 0.8 * Math.sqrt(total / count), R2 = R * R, inv = 1 / R, MASK = (1 << 21) - 1;
  const head = new Int32Array(MASK + 1).fill(-1), next = new Int32Array(count);
  const slot = (i, j, k) => (Math.imul(i | (j << 10) | (k << 20), 0x9E3779B1) >>> 11) & MASK;
  // memories keep clear of the hippocampus, so that seen from the side nothing sits in front of it
  const clear = Array.from({ length: 12 }, (_, i) => coreAt(i / 11 * CORE_BODY, 0));
  const covers = (x, y) => clear.some((c) => (c.x - x) ** 2 + (c.y - y) ** 2 < (c.r + 0.055) ** 2);
  let n = 0, owed = 0;
  for (let t = 0; t < tris; t++) {
    owed += area[t] * share;
    while (owed >= 1 && n < count) {
      owed -= 1;
      const ia = I[t * 3], ib = I[t * 3 + 1], ic = I[t * 3 + 2], a = ia * 3, b = ib * 3, c = ic * 3;
      let u = rnd(), v = rnd();
      if (u + v > 1) { u = 1 - u; v = 1 - v; }
      const w = 1 - u - v;
      let x = P[a] * w + P[b] * u + P[c] * v, y = P[a + 1] * w + P[b + 1] * u + P[c + 1] * v, z = P[a + 2] * w + P[b + 2] * u + P[c + 2] * v;
      let nx = N[a] * w + N[b] * u + N[c] * v, ny = N[a + 1] * w + N[b + 1] * u + N[c + 1] * v, nz = N[a + 2] * w + N[b + 2] * u + N[c + 2] * v;
      const nl = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1; nx /= nl; ny /= nl; nz /= nl;
      const kind = K[ia];
      let name, h, mx = nx, my = ny, mz = nz;
      if (kind === 0) {                                    // the scan: its folds are real, so nothing is added
        h = H[ia] * w + H[ib] * u + H[ic] * v;
        name = lobeOf(x, y, z);
      } else {                                             // the modelled parts: fold the surface and tilt the light to match
        const off = under(x, y, z);
        x -= nx * off; y -= ny * off; z -= nz * off;
        h = foldHeight(kind, x, y, z); name = kind === 1 ? 'cerebellum' : 'stem';
        const depth = kind === 1 ? 0.012 : 0.005;
        let ax = -nz, ay = 0, az = nx;
        const al = Math.sqrt(ax * ax + az * az);
        if (al < 0.05) { ax = 1; az = 0; } else { ax /= al; az /= al; }
        const bx = ny * az - nz * ay, by = nz * ax - nx * az, bz = nx * ay - ny * ax, e = 0.012;
        const da = (foldHeight(kind, x + ax * e, y + ay * e, z + az * e) - h) / e, db = (foldHeight(kind, x + bx * e, y + by * e, z + bz * e) - h) / e;
        mx = nx - depth * 2.2 * (da * ax + db * bx); my = ny - depth * 2.2 * (da * ay + db * by); mz = nz - depth * 2.2 * (da * az + db * bz);
        const ml = Math.sqrt(mx * mx + my * my + mz * mz) || 1; mx /= ml; my /= ml; mz /= ml;
        x += nx * depth * (h - 0.7); y += ny * depth * (h - 0.7); z += nz * depth * (h - 0.7);
      }
      const ci = Math.floor((x + 1.5) * inv), cj = Math.floor((y + 1.5) * inv), ck = Math.floor((z + 1.5) * inv);
      let crowded = false;
      for (let dk = -1; dk <= 1 && !crowded; dk++) for (let dj = -1; dj <= 1 && !crowded; dj++) for (let di = -1; di <= 1 && !crowded; di++)
        for (let q = head[slot(ci + di, cj + dj, ck + dk)]; q >= 0; q = next[q]) {
          const qx = pos[q * 3] - x, qy = pos[q * 3 + 1] - y, qz = pos[q * 3 + 2] - z;
          if (qx * qx + qy * qy + qz * qz < R2) { crowded = true; break; }
        }
      if (crowded) continue;
      const home = slot(ci, cj, ck);
      next[n] = head[home]; head[home] = n;
      pos[n * 3] = x; pos[n * 3 + 1] = y; pos[n * 3 + 2] = z;
      nrm[n * 3] = nx; nrm[n * 3 + 1] = ny; nrm[n * 3 + 2] = nz;
      bump[n * 3] = mx; bump[n * 3 + 1] = my; bump[n * 3 + 2] = mz;
      region[n] = REGIONS.indexOf(name); shade[n] = h; seed[n] = rnd();
      // a place a memory can sit: on the crown of a fold, facing outward
      if (n % every === 0 && h > 0.7 && (kind !== 0 || Math.abs(z) > 0.12) && !covers(x, y)) sample.push({ x, y, z, region: name, t: 0.75 + 0.6 * seed[n] });
      n++;
    }
  }
  window.brainCloud = { count: n, pos, nrm, bump, region, shade, seed };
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

/* ---------- timeline layout: one lane per section, placed by latest date ---------- */
const TIMELINE_X0 = -1.42, TIMELINE_X1 = 1.5;             // its left and right ends, in the stage's units
function layoutTimeline() {
  const day = 86400000, today = Date.now();
  const stamp = (n) => new Date(n.m.newest + 'T12:00:00').getTime();
  let min = Math.min(today - 30 * day, ...nodes.map(stamp));
  min -= 4 * day;
  const X0 = TIMELINE_X0, X1 = TIMELINE_X1, lanes = [...data.sections];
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
  ctx.font = LANE_FONT;
  timeline.nameW = Math.max(0, ...timeline.lanes.map((lane) => ctx.measureText(lane.name).width));
}
/* How big the timeline is drawn and where its middle goes. The lane names stand in a margin at its left; in a window
   too narrow to spare one, the timeline keeps the width and each name is set above its lane instead. */
function fitTimeline(roomW) {
  const base = Math.min(roomW / 3.5, (H - 170) / 2.15), margin = (timeline ? timeline.nameW : 0) + 44;
  const unit = Math.min(base, (roomW - margin - 34) / (TIMELINE_X1 - TIMELINE_X0));
  // names above need more room between lanes; a narrow window is usually tall enough to give it
  if (unit < base * 0.75) return { unit: base, cx: roomW / 2, above: true, lift: clamp((H - bar.offsetHeight - 170) / (1.62 * base), 1, 1.8) };
  return { unit, cx: Math.max(roomW / 2, margin - TIMELINE_X0 * unit), above: false, lift: 1 };
}

/* ---------- build everything from the server's state ---------- */
// a [[link]] names a memory by its name, or by its file name without .md (the health check accepts both)
const linkTarget = (name) => byName.get(name) || byStem.get(name);
function build() {
  const old = new Map(nodes.map((n) => [n.m.name, n.pos]));
  byName = new Map(); byStem = new Map();
  nodes = data.memories.map((m) => {
    const node = { m, color: colorOf(m.section), region: regionOf(m.section), targets: {}, deg: 0, t: 0,
                   pos: old.get(m.name) || null, sx: 0, sy: 0, ss: 1, depth: 0, lit: 1, near: new Set(), back: [] };
    byName.set(m.name, node); byStem.set(m.stem, node);
    return node;
  });
  const seen = new Set();
  links = [];
  for (const node of nodes) {
    for (const target of node.m.links) {
      const other = linkTarget(target);
      if (!other) continue;
      other.back.push(node);
      const key = [node.m.name, other.m.name].sort().join('|');
      if (seen.has(key)) continue;
      seen.add(key);
      links.push([node, other]);
      node.near.add(other); other.near.add(node);
    }
  }
  for (const node of nodes) { node.deg = node.near.size; node.r = 3.4 + Math.min(5, node.deg) * 0.95; }
  placeInBrain(); layoutTimeline();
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
const queryWords = () => query.toLowerCase().split(/\s+/).filter(Boolean);
const KINDS = [['user', 'About you'], ['feedback', 'How to work with you'], ['project', 'Project'], ['reference', 'Reference']];
const kindName = (type) => (KINDS.find(([value]) => value === type) || [0, type])[1];   // a kind this app does not know keeps its own word
const WHEN = [['', 'Any date'], ['0', 'Today'], ['7', 'Last 7 days'], ['30', 'Last 30 days'], ['-30', 'Older than 30 days'], ['-90', 'Older than 90 days']];
const FLAGS = [['', 'Everything', () => true], ['stale', 'May be out of date', (n) => !!n.m.stale], ['alone', 'No links', (n) => !n.deg && !n.back.length],
  ['unloaded', 'Not loaded by Claude', (n) => !n.m.indexed]];
function inList(node) {                                   // the search and section apply everywhere; these three only to the List
  if (!node.match) return false;
  if (picked && !picked.test(node)) return false;
  if (kindFilter !== null && (node.m.type || '') !== kindFilter) return false;
  if (whenFilter) { const days = Number(whenFilter); if (whenFilter[0] === '-' ? node.m.age_days <= -days : node.m.age_days > days) return false; }
  return (FLAGS.find((f) => f[0] === flagFilter) || FLAGS[0])[2](node);
}
function relevance(node) {                                // a word in the title counts for more than one in the text
  const title = (node.m.title + ' ' + node.m.name).toLowerCase(), about = node.m.description.toLowerCase();
  return queryWords().reduce((sum, word) => sum + (title.includes(word) ? 4 : about.includes(word) ? 2 : 1), 0);
}
const bestFirst = (a, b) => relevance(b) - relevance(a) || a.m.title.localeCompare(b.m.title);
function marked(text) {                                   // the text with the searched words set in <mark>
  const words = queryWords().map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  if (!words.length) return [text];
  return text.split(new RegExp(`(${words.join('|')})`, 'ig')).map((part, i) => (i % 2 ? el('mark', { textContent: part }) : part));
}
function foundIn(node) {                                  // where the search matched, when the title and description do not show it
  const shown = (node.m.title + ' ' + node.m.description).toLowerCase(), missing = queryWords().filter((w) => !shown.includes(w));
  if (!missing.length) return '';
  const body = node.m.body.replace(/\s+/g, ' '), at = body.toLowerCase().indexOf(missing[0]);
  if (at < 0) return '';
  const from = Math.max(0, at - 60), to = Math.min(body.length, at + 110);
  return (from ? '…' : '') + body.slice(from, to).trim() + (to < body.length ? '…' : '');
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
const cam = { rotY: Math.PI, rotX: 0.1, tRotY: Math.PI, tRotX: 0.1, zoom: 1, tZoom: 1, stretch: 1, tStretch: 1, panX: 0, panY: 0, tPanX: 0, tPanY: 0, unit: 300, cx: 0, lift: 1 };   // lift: the timeline's lanes set further apart
let userTurned = false, dustAlpha = 1, stageAlpha = 1, axisAlpha = 0, born = performance.now(), swayFrom = born;   // born: when the entrance began; swayFrom: the clock of the slow sway
let spin = 0, lastTouch = 0, ripple = null, legendHover = null;
let coreOpen = false, coreHover = false, coreBoost = 0, issueCount = 0;
function overCore(x, y) {                                 // is the pointer on the hippocampus?
  for (let side = 0; side < 2; side++) for (let t = 0; t <= CORE_BODY; t += 0.06) {
    const p = coreAt(t, side), [sx, sy] = project(p.x, p.y, p.z);
    if (Math.hypot(sx - x, sy - y) < 20 * Math.sqrt(cam.zoom)) return true;
  }
  return false;
}
// where the particles are stirred up: under the pointer, and around the memory that is open
let hoverSpot = null;
const swirl = [{ x: 0, y: 0, z: 0, on: 0 }, { x: 0, y: 0, z: 0, on: 0 }];
function surfaceAt(x, y) {                                // the nearest point of the brain under the pointer, if any
  let best = null, score = 48;                             // within this many pixels, the nearer to the eye the better
  for (const p of dust) {
    const [sx, sy, , z2] = project(p.x, p.y, p.z);
    if (z2 > 0.15) continue;
    const d = Math.hypot(sx - x, sy - y) + z2 * 50;
    if (d < score) { best = p; score = d; }
  }
  return best;
}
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
const FOCAL = 3.4, INK = '#0d0c0b', BONE = '#ece8df', COPPER = '#d6ab62', PLATE = '"Sitka Text", "Iowan Old Style", Charter, Cambria, Georgia, serif';
const LANE_FONT = `italic 14px ${PLATE}`;

function resize() {
  dpr = Math.min(2, window.devicePixelRatio || 1);
  W = window.innerWidth; H = window.innerHeight;
  canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
}
function project(x, y, z) {
  const cy = Math.cos(cam.rotY), sy = Math.sin(cam.rotY), cx = Math.cos(cam.rotX), sx = Math.sin(cam.rotX);
  const x1 = x * cy + z * sy, z1 = -x * sy + z * cy;
  const y1 = y * cx - z1 * sx, z2 = y * sx + z1 * cx;
  const s = FOCAL / (FOCAL + z2), k = s * cam.unit * cam.zoom;
  return [cam.cx + cam.panX + x1 * k * cam.stretch, H / 2 + 22 + cam.panY - y1 * k * cam.lift, s, z2];     // stretch: the timeline widened
}
function panelWidth() { return $('panel').hidden || W < 860 ? 0 : $('panel').offsetWidth; }

let lastFrame = 0;
function frame(now) {
  // ease by elapsed time, so motion is the same speed on any display and after a throttled tab wakes up
  const dt = Math.min(1000, now - (lastFrame || now - 16)); lastFrame = now;
  const onStage = STAGE_VIEWS.includes(view), ease = reduced ? 1 : 1 - Math.exp(-dt / 143);
  const roomW = W - panelWidth();
  const fit = view === 'timeline' ? fitTimeline(roomW) : null;
  const unit = fit ? fit.unit : Math.min(roomW * 0.42, (H - 120) * 0.47);
  if (fit && timeline) timeline.above = fit.above;
  if (view === 'brain' && userTurned && !drag && !selected && !reduced && now - lastTouch > 9000) {
    userTurned = false;                                    // left alone for a while: drift back to the slow sway
    swayFrom = now - Math.asin(clamp((((cam.tRotY - Math.PI) % 6.2832 + 9.4248) % 6.2832 - Math.PI) / 0.42, -1, 1)) * 5200;
    cam.tRotY = Math.PI + ((((cam.tRotY - Math.PI) % 6.2832) + 9.4248) % 6.2832 - Math.PI);
    cam.rotY = Math.PI + ((((cam.rotY - Math.PI) % 6.2832) + 9.4248) % 6.2832 - Math.PI);
    cam.tRotX = 0.1;
  }
  if (view === 'brain' && !userTurned && !reduced) cam.tRotY = Math.PI + 0.42 * Math.sin((now - swayFrom) / 5200);
  if (view === 'brain' && userTurned && !drag && Math.abs(spin) > 0.00002) {      // keep turning a little after a flick
    cam.tRotY -= spin * dt; spin *= Math.exp(-dt / 420);
  }
  // with nothing remembered yet, the brain steps aside (and dims) to leave room for the welcome text
  const empty = !nodes.length, wide = W >= 1000;
  cam.unit += (unit - cam.unit) * ease; cam.cx += ((fit ? fit.cx : roomW * (empty && wide ? 0.72 : 0.5)) - cam.cx) * ease;
  cam.rotY += (cam.tRotY - cam.rotY) * ease; cam.rotX += (cam.tRotX - cam.rotX) * ease;
  cam.stretch += (cam.tStretch - cam.stretch) * ease; cam.lift += ((fit ? fit.lift : 1) - cam.lift) * ease;
  cam.zoom += (cam.tZoom - cam.zoom) * ease; cam.panX += (cam.tPanX - cam.panX) * ease; cam.panY += (cam.tPanY - cam.panY) * ease;
  const spots = [view === 'brain' && !drag ? hoverSpot : null, view === 'brain' && selected ? selected.targets.brain : null];
  spots.forEach((spot, i) => {
    const s = swirl[i], move = s.on < 0.03 ? 1 : Math.min(1, ease * 1.6);
    if (spot) { s.x += (spot.x - s.x) * move; s.y += (spot.y - s.y) * move; s.z += (spot.z - s.z) * move; }
    s.on += ((spot ? 1 : 0) - s.on) * ease * 0.7;
  });
  coreBoost += ((view !== 'brain' ? 0 : coreOpen ? 1 : coreHover ? 0.45 : 0) - coreBoost) * ease;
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
  const grow = reduced ? 2.6 : Math.min(2.6, (now - born) / 1250);   // 0 to 2.6 while the brain grows out of the hippocampus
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
        const appear = clamp((grow - p.t + 0.4) * 3, 0, 1);
        if (appear <= 0) continue;
        const [sx, sy, s, z2] = project(p.x, p.y, p.z);
        ctx.globalAlpha = dustAlpha * stageAlpha * regionDim * appear * clamp(0.62 - z2 * 0.5, 0.12, 1);
        const size = 1.7 * s * Math.sqrt(cam.zoom);
        ctx.fillRect(sx, sy, size, size);
      }
    }
    ctx.fillStyle = CORE_COLOR;
    ctx.globalAlpha = dustAlpha * stageAlpha * clamp(grow * 3, 0, 1) * (0.55 + 0.45 * coreBoost);
    for (const p of coreDots) { const [sx, sy, s] = project(p.x, p.y, p.z); ctx.fillRect(sx, sy, 2 * s, 2 * s); }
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
      links: links.map(([a, b]) => [a, b, linkAlpha(a, b, focus), !!(focus && (a === focus || b === focus))])
        // and a thread from every memory to the hippocampus: barely there until the memory is pointed at or open
        .concat(dustAlpha > 0.01 ? nodes.map((node) => [node, { pos: CORE[node.targets.brain.z >= 0 ? 0 : 1], color: CORE_COLOR },
          (node === focus ? 0.85 : coreOpen ? 0.16 : 0.035) * node.lit * dustAlpha * stageAlpha, node === focus || coreOpen]) : []),
      coreBoost, shell: 1 - 0.72 * coreBoost * (coreOpen ? 1 : 0),
      regionColors: REGIONS.map((region) => { const o = owner(region); return o < 0 ? UNFILED : COLORS[o % COLORS.length]; }),
      regionDim: REGIONS.map((region) => (lit && lit !== region ? 0.35 : 1)),
      regionLit: REGIONS.map((region) => (lit === region ? 1 : 0)),
      swirl: reduced ? [] : swirl,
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
    // a memory is a plain disc of its section's pigment, edged in the page colour so it reads against the particles
    const r = node.r * node.ss * Math.sqrt(cam.zoom) * (node === focus ? 1.25 : 1) * (1 + 0.15 * dustAlpha * (1 - node.far));
    ctx.globalAlpha = node.lit * stageAlpha;
    ctx.fillStyle = INK; ctx.beginPath(); ctx.arc(node.sx, node.sy, r + 2, 0, 6.2832); ctx.fill();
    ctx.fillStyle = node.color; ctx.beginPath(); ctx.arc(node.sx, node.sy, r, 0, 6.2832); ctx.fill();
    if (node.m.stale && view === 'timeline') {
      ctx.strokeStyle = '#c8604f'; ctx.lineWidth = 1.4; ctx.beginPath(); ctx.arc(node.sx, node.sy, r + 4, 0, 6.2832); ctx.stroke();
    }
    if (node === selected) {
      ctx.strokeStyle = BONE; ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(node.sx, node.sy, r + 5.5, 0, 6.2832); ctx.stroke();
    }
  }

  if (axisAlpha > 0.01 && timeline) drawLaneNames();
  const filtering = query || sectionFilter !== null;
  const shown = nodes.filter((n) => n.match).length;
  ctx.textBaseline = 'middle';
  const boxes = [];
  const marks = view === 'brain' ? nodes.filter((n) => n.lit >= 0.2 && n.far < 0.6).map((n) => [n, n.sx, n.sy, n.r * n.ss * Math.sqrt(cam.zoom) + 2]) : [];
  // a name must not sit on another name, or on a memory that is not its own
  const clashes = (box, own) => boxes.filter((b) => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1]).length
    + marks.filter(([n, x, y, r]) => n !== own && x + r > box[0] && x - r < box[2] && y + r > box[1] && y - r < box[3]).length;
  const byWeight = [...nodes].sort((a, b) => (b === focus) - (a === focus) || b.deg - a.deg);
  let named = 0;
  for (const node of byWeight) {
    const strong = node === focus;
    let show = strong || (focus && focus.near.has(node)) || (filtering && node.match && shown <= 14);
    // on the brain, name the best-connected memories that face you, so the points read as memories at a glance
    if (view === 'brain' && !focus && !filtering && node.match && node.far < 0.2 && named < 7) { show = true; named++; }
    if (!show || node.lit < 0.2) continue;
    const r = node.r * node.ss * Math.sqrt(cam.zoom);
    ctx.font = `italic ${strong ? 600 : 400} ${strong ? 16 : 13.5}px ${PLATE}`;      // named the way an anatomical plate names its parts
    ctx.globalAlpha = stageAlpha * (strong ? 1 : 0.92);
    ctx.lineWidth = 4; ctx.strokeStyle = INK; ctx.lineJoin = 'round';
    const text = node.m.title, width = ctx.measureText(text).width;
    const lead = view === 'brain' ? 20 : 8;                // on the brain a short leader line runs from the memory to its name
    const boxAt = (toLeft) => { const x = toLeft ? node.sx - r - lead - width : node.sx + r + lead; return [x - 4, node.sy - 9, x + width + 4, node.sy + 9]; };
    const fits = (toLeft) => (toLeft ? node.sx - r - lead - width > 8 : node.sx + r + lead + width < W - panelWidth() - 8);
    // the name goes to the right unless that side is taken or off the edge; a memory with no clear side goes unnamed
    const sides = [false, true].filter(fits).map((toLeft) => [toLeft, clashes(boxAt(toLeft), node)]).sort((a, b) => a[1] - b[1]);
    if (!sides.length || (!strong && sides[0][1] > 0)) { if (!strong && view === 'brain' && !focus && !filtering) named--; continue; }
    const left = sides[0][0], box = boxAt(left), tx = box[0] + 4;
    boxes.push(box);
    if (lead > 8) {
      ctx.save(); ctx.globalAlpha *= 0.55; ctx.lineWidth = 1; ctx.strokeStyle = BONE; ctx.beginPath();
      ctx.moveTo(node.sx + (left ? -1 : 1) * (r + 4), node.sy); ctx.lineTo(node.sx + (left ? -1 : 1) * (r + lead - 4), node.sy); ctx.stroke(); ctx.restore();
    }
    ctx.strokeText(text, tx, node.sy); ctx.fillStyle = BONE; ctx.fillText(text, tx, node.sy);
  }
  ctx.globalAlpha = 1;
  if (dustAlpha > 0.5 && nodes.length && grow > 0.5) {     // the hippocampus is named, quietly, on whichever side is nearer
    const h0 = coreAt(0.1, 0), h1 = coreAt(0.1, 1), a = project(h0.x, h0.y, h0.z), b = project(h1.x, h1.y, h1.z), [sx, sy] = a[3] < b[3] ? a : b;
    // a leader line runs down and out from its head to the name, clear of the memories around it
    const k = Math.sqrt(cam.zoom);
    ctx.font = `italic 600 14px ${PLATE}`; ctx.textBaseline = 'middle';
    const wide = ctx.measureText('Hippocampus').width;
    // tried in turn: below left, below right, above left, above right, then further out; the first clear spot wins,
    // and if every spot is taken the least crowded one is used
    let best = null;
    for (const reach of [1, 1.7, 2.4]) { if (best && !best.hits) break; for (const [dx, dy] of [[-46, 52], [46, 52], [-46, -52], [46, -52]]) {
      const ex = sx + dx * k * reach, ey = sy + dy * k * reach, tx = dx < 0 ? ex - 6 - wide : ex + 6;
      const box = [tx - 4, ey - 6, tx + wide + 4, ey + 14];
      if (box[0] < 8 || box[2] > W - panelWidth() - 8 || box[1] < 70 || box[3] > H - 8) continue;
      const hits = clashes(box, null);
      if (!best || hits < best.hits) best = { ex, ey, tx, dx, dy, hits };
      if (!hits) break;
    } }
    if (best) {
      ctx.globalAlpha = dustAlpha * stageAlpha * clamp(grow - 0.5, 0, 1) * (focus && !coreHover ? 0.3 : 0.85 + 0.15 * coreBoost);
      ctx.save(); ctx.globalAlpha *= 0.6; ctx.lineWidth = 1; ctx.strokeStyle = CORE_COLOR; ctx.beginPath();
      ctx.moveTo(sx + Math.sign(best.dx) * 8 * k, sy + Math.sign(best.dy) * 9 * k); ctx.lineTo(best.ex, best.ey); ctx.stroke(); ctx.restore();
      ctx.lineWidth = 4; ctx.strokeStyle = INK; ctx.lineJoin = 'round'; ctx.strokeText('Hippocampus', best.tx, best.ey + 4);
      ctx.fillStyle = CORE_COLOR; ctx.fillText('Hippocampus', best.tx, best.ey + 4);
    }
    ctx.globalAlpha = 1;
  }
  drawPointer(now);
}

/* ---------- the pointer in the brain view ---------- */
// With a mouse, the brain view draws its own pointer: a small glowing dot with a ring that trails it and
// snaps around a memory (or widens over the hippocampus) when the dot is on one, and fires once on a click.
// While the brain is being turned it becomes a curved two-way arrow. Touch screens keep the system's own.
const finePointer = matchMedia('(hover: hover) and (pointer: fine)').matches;
const pointer = { on: false, x: 0, y: 0, rx: 0, ry: 0, r: 10, lit: 0, fired: [], last: 0 };
function pointerShown() { return finePointer && pointer.on && view === 'brain' && stageAlpha > 0.5; }
function firePointer(x, y) { if (pointerShown() && !reduced) pointer.fired.push({ x, y, at: performance.now() }); }
function drawPointer(now) {
  const dt = Math.min(100, now - (pointer.last || now)); pointer.last = now;
  const shown = pointerShown();
  if (canvas.classList.contains('neuron') !== shown) canvas.classList.toggle('neuron', shown);
  if (!shown) return;
  const turning = !!(drag && drag.moved);
  let tx = pointer.x, ty = pointer.y, tr = 10;
  if (hover && !turning) { tx = hover.sx; ty = hover.sy; tr = hover.r * hover.ss * Math.sqrt(cam.zoom) + 8; }
  else if (coreHover && !turning) tr = 18;
  const k = reduced ? 1 : 1 - Math.exp(-dt / 60);
  pointer.rx += (tx - pointer.rx) * k; pointer.ry += (ty - pointer.ry) * k; pointer.r += (tr - pointer.r) * k;
  pointer.lit += (((hover || coreHover) && !turning ? 1 : 0) - pointer.lit) * (reduced ? 1 : 1 - Math.exp(-dt / 90));
  ctx.save();
  ctx.lineCap = 'round'; ctx.lineJoin = 'round';
  const { x, y } = pointer;
  if (turning) {                                           // a curved two-way arrow: drag to turn
    const R = 13, a0 = Math.PI * 1.1, a1 = Math.PI * 1.9, cy = y + 6;
    const arrow = (a, dir) => {                            // an arrowhead at angle a, pointing along the circle
      const px = x + R * Math.cos(a), py = cy + R * Math.sin(a), tdx = -Math.sin(a) * dir, tdy = Math.cos(a) * dir;
      for (const turn of [0.55, -0.55]) {
        const c = Math.cos(turn), s = Math.sin(turn), bx = tdx * c - tdy * s, by = tdx * s + tdy * c;
        ctx.moveTo(px, py); ctx.lineTo(px - bx * 6.5, py - by * 6.5);
      }
    };
    const path = () => { ctx.beginPath(); ctx.arc(x, cy, R, a0, a1); arrow(a0, -1); arrow(a1, 1); };
    path(); ctx.strokeStyle = INK; ctx.globalAlpha = 0.75; ctx.lineWidth = 4.5; ctx.stroke();
    path(); ctx.strokeStyle = BONE; ctx.globalAlpha = 1; ctx.lineWidth = 1.7; ctx.stroke();
    ctx.beginPath(); ctx.arc(x, y + 1, 2, 0, 6.2832); ctx.fillStyle = BONE; ctx.fill();
  } else {
    // the ring: quiet bone while it trails, copper and glowing when it has caught a memory
    ctx.globalAlpha = 0.45 + 0.5 * pointer.lit; ctx.lineWidth = 1.2 + 0.4 * pointer.lit;
    ctx.strokeStyle = pointer.lit > 0.5 ? COPPER : BONE;
    ctx.shadowColor = COPPER; ctx.shadowBlur = 10 * pointer.lit;
    ctx.beginPath(); ctx.arc(pointer.rx, pointer.ry, pointer.r, 0, 6.2832); ctx.stroke();
    // the dot, always exactly where the mouse is
    ctx.globalAlpha = 1; ctx.shadowBlur = 8; ctx.shadowColor = pointer.lit > 0.5 ? COPPER : 'rgba(236,232,223,.8)';
    ctx.fillStyle = BONE; ctx.beginPath(); ctx.arc(x, y, 2.6, 0, 6.2832); ctx.fill();
  }
  // a click fires: a ring that spreads out and fades, like a signal leaving a neuron
  ctx.shadowBlur = 0;
  pointer.fired = pointer.fired.filter((f) => now - f.at < 480);
  for (const f of pointer.fired) {
    const t = (now - f.at) / 480;
    ctx.globalAlpha = 0.7 * (1 - t) * (1 - t); ctx.strokeStyle = COPPER; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.arc(f.x, f.y, 6 + 28 * (1 - (1 - t) * (1 - t)), 0, 6.2832); ctx.stroke();
  }
  ctx.restore();
}

/* Set above its lane, a name stands clear of the dots under it: this is how far up the highest of them reaches. */
function dotsRise(lane, x0, x1, y) {
  let top = 0;
  for (const node of nodes) {
    if ((sectionIndex(node.m.section) < 0 ? 'Not in the index' : node.m.section) !== lane.name) continue;
    if (node.sx + node.r + 6 > x0 && node.sx - node.r - 6 < x1) top = Math.max(top, y - node.sy + node.r + (node.m.stale ? 6 : 1));
  }
  return top;
}
function drawAxis() {
  if (!timeline.lanes.length) return;                      // nothing to draw in an empty folder
  const t = timeline, left = project(t.X0, 0, 0)[0], right = project(t.X1, 0, 0)[0];
  const frameL = cam.cx + t.X0 * cam.unit, frameR = cam.cx + t.X1 * cam.unit;      // where it sits when not stretched
  for (const lane of t.lanes) {
    const y = project(0, lane.y, 0)[1];
    ctx.globalAlpha = axisAlpha * 0.7; ctx.strokeStyle = '#2e2c28'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(Math.max(left, frameL) - 14, y); ctx.lineTo(Math.min(right + 14, W), y); ctx.stroke();
  }
  const bottom = project(0, t.lanes[t.lanes.length - 1].y, 0)[1] + 46;
  const xAt = (ms) => left + (ms - t.min) / (t.max - t.min) * (right - left);
  ctx.font = '500 13px Bahnschrift, "Segoe UI", sans-serif'; ctx.textBaseline = 'top'; ctx.textAlign = 'center';
  // months always; once it is stretched wide enough, weeks and then days too
  const perDay = (right - left) / ((t.max - t.min) / 864e5), every = perDay > 46 ? 1 : perDay > 12 ? 7 : 0;
  const d = new Date(t.min); d.setHours(12, 0, 0, 0);
  if (!every) { d.setDate(1); d.setMonth(d.getMonth() + 1); }
  let lastLabel = -999;
  while (d.getTime() < t.max) {
    const x = xAt(d.getTime()), first = d.getDate() === 1, show = !every || first || every === 1 || (d.getDate() - 1) % 7 === 0 && d.getDate() < 28;
    if (show && x > frameL - 4 && x < W) {
      ctx.globalAlpha = axisAlpha * (first || !every ? 0.5 : 0.28); ctx.strokeStyle = '#4a463f';
      ctx.beginPath(); ctx.moveTo(x, bottom - (first || !every ? 8 : 5)); ctx.lineTo(x, bottom); ctx.stroke();
      if (x - lastLabel > 52 && right - x > 50) {
        ctx.globalAlpha = axisAlpha * (first || !every ? 0.85 : 0.6); ctx.fillStyle = '#99948b';
        const label = !every || first ? d.toLocaleDateString(undefined, d.getMonth() === 0 ? { month: 'short', year: 'numeric' } : { month: 'short' })
          : d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
        ctx.fillText(label, x, bottom + 5); lastLabel = x;
      }
    }
    if (every) d.setDate(d.getDate() + 1); else d.setMonth(d.getMonth() + 1);
  }
  ctx.globalAlpha = axisAlpha * 0.6; ctx.strokeStyle = '#d6ab62';
  ctx.beginPath(); ctx.moveTo(right, project(0, t.lanes[0].y, 0)[1] - 30); ctx.lineTo(right, bottom); ctx.stroke();
  ctx.globalAlpha = axisAlpha; ctx.fillStyle = '#d6ab62'; ctx.fillText('Today', right, bottom + 5);
  ctx.textAlign = 'left';
}
/* The lane names stay put at the left while the timeline slides under them, so they are drawn last: over a cleared
   margin, or (in a narrow window, see fitTimeline) above their lanes. */
function drawLaneNames() {
  if (!timeline.lanes.length) return;
  const frameL = cam.cx + timeline.X0 * cam.unit, above = timeline.above;
  ctx.font = LANE_FONT; ctx.textBaseline = 'middle'; ctx.textAlign = above ? 'left' : 'right';
  if (!above) { ctx.globalAlpha = Math.min(1, axisAlpha * 1.5) * clamp((cam.stretch - 1) * 20, 0, 1); ctx.fillStyle = INK; ctx.fillRect(0, 70, frameL - 16, H - 70); }
  ctx.lineWidth = 4; ctx.strokeStyle = INK; ctx.lineJoin = 'round';
  for (const lane of timeline.lanes) {
    const y = project(0, lane.y, 0)[1];
    ctx.globalAlpha = axisAlpha * 0.95; ctx.fillStyle = lane.color;
    if (above) {
      const x = Math.max(12, frameL - 14), gap = timeline.lanes.length > 1 ? Math.abs(project(0, timeline.lanes[0].y, 0)[1] - project(0, timeline.lanes[1].y, 0)[1]) : 60;
      const at = y - clamp(dotsRise(lane, x, x + ctx.measureText(lane.name).width, y) + 9, 15, Math.max(15, gap - 8));
      ctx.strokeText(lane.name, x, at); ctx.fillText(lane.name, x, at);
    }
    else ctx.fillText(lane.name, frameL - 30, y);
  }
  ctx.textAlign = 'left'; ctx.globalAlpha = 1;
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
function holdTimeline() {                                 // however wide it is stretched, the timeline keeps filling its frame
  if (!timeline) return;
  cam.tPanX = clamp(cam.tPanX, timeline.X1 * cam.unit * (1 - cam.tStretch), timeline.X0 * cam.unit * (1 - cam.tStretch));
  cam.tPanY = 0;
}
function trackPointer(e) {
  if (e.pointerType !== 'mouse') { pointer.on = false; return; }
  if (!pointer.on) { pointer.rx = e.clientX; pointer.ry = e.clientY; }
  pointer.on = true; pointer.x = e.clientX; pointer.y = e.clientY;
}
canvas.addEventListener('pointerdown', (e) => {
  trackPointer(e);
  drag = { x: e.clientX, y: e.clientY, moved: false }; spin = 0;
  canvas.setPointerCapture(e.pointerId);
});
canvas.addEventListener('pointermove', (e) => {
  trackPointer(e);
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
    else if (view === 'timeline') { cam.tPanX += dx; holdTimeline(); }      // the timeline only slides sideways
    else { cam.tPanX += dx; cam.tPanY += dy; }
    return;
  }
  hover = nodeAt(e.clientX, e.clientY);
  hoverSpot = view === 'brain' ? surfaceAt(e.clientX, e.clientY) : null;    // the same over a memory or a link, so it never skips
  coreHover = view === 'brain' && !hover && overCore(e.clientX, e.clientY);
  canvas.classList.toggle('pointing', !!hover || coreHover);
});
canvas.addEventListener('pointerup', (e) => {
  canvas.classList.remove('dragging');
  if (drag && !drag.moved && view === 'brain') firePointer(e.clientX, e.clientY);
  if (drag && !drag.moved) { const node = nodeAt(e.clientX, e.clientY); if (node) select(node); else if (view === 'brain' && overCore(e.clientX, e.clientY)) openCore(); else closePanel(); }
  drag = null;
});
canvas.addEventListener('pointerleave', () => { hover = null; hoverSpot = null; coreHover = false; pointer.on = false; });
canvas.addEventListener('wheel', (e) => {
  e.preventDefault();
  if (view === 'timeline') {                               // the timeline widens under the pointer and never moves up or down
    // a mouse wheel sends a few big steps, a trackpad a stream of small ones, so the change follows the amount scrolled;
    // a sideways swipe slides the timeline, and a pinch (which arrives as ctrl + wheel) widens it faster
    const unit = e.deltaMode === 1 ? 33 : e.deltaMode === 2 ? 400 : 1, dx = e.deltaX * unit, dy = e.deltaY * unit;
    if (!e.ctrlKey && Math.abs(dx) > Math.abs(dy)) { cam.tPanX -= dx; holdTimeline(); cam.panX = cam.tPanX; return; }
    const before = cam.tStretch, after = clamp(before * Math.exp(-clamp(dy, -120, 120) * (e.ctrlKey ? 0.012 : 0.004)), 1, 24), ox = e.clientX - cam.cx;
    cam.tPanX = ox - (ox - cam.tPanX) * after / before; cam.tStretch = after; holdTimeline(); lastTouch = performance.now();
    return;
  }
  const step = clamp(e.deltaY * (e.deltaMode === 1 ? 33 : e.deltaMode === 2 ? 400 : 1), -120, 120);
  const before = cam.tZoom, after = clamp(before * Math.exp(-step * (e.ctrlKey ? 0.01 : 0.0012)), 0.5, 5);
  // keep the point under the pointer where it is while zooming
  const ox = e.clientX - cam.cx, oy = e.clientY - (H / 2 + 22);
  if (view === 'brain') cam.tPanX = cam.tPanY = 0;        // the brain stays in the middle
  else { cam.tPanX = ox - (ox - cam.tPanX) * after / before; cam.tPanY = oy - (oy - cam.tPanY) * after / before; }
  cam.tZoom = after; lastTouch = performance.now();
}, { passive: false });
canvas.addEventListener('dblclick', () => { cam.tZoom = cam.tStretch = 1; cam.tPanX = cam.tPanY = 0; cam.tRotX = view === 'brain' ? 0.1 : 0; userTurned = false; spin = 0; });

/* ---------- memory text: a small, safe subset of markdown ---------- */
function inline(text, into) {
  for (const part of text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[\[[^\]]+\]\]|(?<![\w*])\*[^*\s][^*]*?\*(?![\w*])|https?:\/\/[^\s<>"')\]]*[^\s<>"')\].,;:!?])/)) {
    if (!part) continue;
    if (part.startsWith('**')) into.append(el('strong', { textContent: part.slice(2, -2) }));
    else if (part.startsWith('`')) into.append(el('code', { textContent: part.slice(1, -1) }));
    else if (/^https?:\/\//.test(part)) into.append(el('a', { className: 'web', href: part, target: '_blank', rel: 'noopener noreferrer',
      textContent: part.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '') }));
    else if (part.startsWith('*')) into.append(el('em', { textContent: part.slice(1, -1) }));
    else if (part.startsWith('[[')) {
      const name = part.slice(2, -2).split(/[|#]/)[0].trim(), target = linkTarget(name);
      if (target) into.append(el('button', { className: 'link', textContent: target.m.title, onclick: () => select(target) }));
      else into.append(name);
    } else into.append(part);
  }
  return into;
}
/* A paragraph that opens with a bold label ("**Why:** ...") reads as its own block: the label above, the text under it.
   Several labels run together in one paragraph are split, so Why and How to apply never hide inside a wall of text. */
const LABEL = /^\*\*([^*\n]{1,40}?):\*\*:?\s*/;
function paragraphs(text) {
  return text.split(/(?<=^|[.!?)\]"'`]\s)(?=\*\*[^*\n]{1,40}:\*\*)/).map((t) => t.trim()).filter(Boolean);
}
function prose(body) {
  const box = el('div', { className: 'prose' });
  let list = null, para = [];
  const flush = () => {
    for (const text of paragraphs(para.join(' '))) {
      const label = text.match(LABEL), rest = label ? text.slice(label[0].length) : text;
      const alone = text.match(/^\*\*([^*]+)\*\*:?$/);                    // a bold line by itself is a heading
      if (alone) box.append(el('h3', { textContent: alone[1].replace(/:$/, '') }));
      else if (label && rest) box.append(el('div', { className: 'labelled' }, el('span', { className: 'label', textContent: label[1] }), inline(rest, el('p'))));
      else box.append(inline(text, el('p')));
    }
    para = [];
  };
  for (const raw of body.split('\n')) {
    const line = raw.trimEnd(), item = line.match(/^(\s*)([-*]|\d+[.)]) (.*)$/);
    if (item) {
      flush();
      const kind = /\d/.test(item[2]) ? 'ol' : 'ul';
      if (!list || list.tagName.toLowerCase() !== kind) { list = el(kind); box.append(list); }
      const li = inline(item[3], el('li'));
      if (item[1].length >= 2) li.className = 'deeper';
      list.append(li);
      continue;
    }
    if (list && /^\s{2,}\S/.test(line) && list.lastChild) { inline(' ' + line.trim(), list.lastChild); continue; }   // an item carried onto the next line
    list = null;
    if (!line.trim()) { flush(); continue; }
    if (/^#+ /.test(line)) { flush(); box.append(el('h3', { textContent: line.replace(/^#+ /, '') })); continue; }
    if (/^(-{3,}|\*{3,})$/.test(line.trim())) { flush(); box.append(el('hr')); continue; }
    para.push(line.trim());
  }
  flush();
  return box;
}

/* ---------- detail panel ---------- */
let returnTo = null, redrawing = false;                   // where the keyboard was when the panel opened
function openPanel(...content) {
  const at = document.activeElement, inside = $('panel').contains(at), typing = /INPUT|TEXTAREA|SELECT/.test(at.tagName);
  if (!inside && !typing && at !== document.body) returnTo = { el: at, file: at.dataset && at.dataset.file };
  else if ($('panel').hidden) returnTo = null;
  delete $('panel-body').dataset.note;                    // select() marks it again when the panel shows a memory
  $('panel-body').replaceChildren(...content.filter((c) => c !== null && c !== undefined));
  $('panel').hidden = false; $('panel').scrollTop = 0;
  document.body.classList.add('panel-open');
  // the keyboard follows into the panel; not out of a box being typed in, and not when the page only redraws what was open
  if (redrawing ? inside : inside || !typing) $('panel').focus({ preventScroll: true });
}
function closePanel() {
  if (editing && editing.changed() && !confirmLeave()) return;
  editing = null; selected = null; coreOpen = false; $('panel').hidden = true; document.body.classList.remove('panel-open');
  const back = returnTo; returnTo = null;                  // and goes back to the row it came from, which may have been redrawn since
  const row = back && (back.el.isConnected ? back.el : back.file ? document.querySelector(`tr.row[data-file="${CSS.escape(back.file)}"]`) : null);
  if (row) row.focus({ preventScroll: true });
}
/* The hippocampus opened: the rest of the brain steps back and the panel says what is being remembered. */
function openCore() {
  selected = null; coreOpen = true;
  const newest = [...nodes].sort((a, b) => (a.m.newest < b.m.newest ? 1 : -1)).slice(0, 5);
  const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const go = (text, name) => el('button', { className: 'btn', textContent: text, onclick: () => { closePanel(); setView(name); } });
  openPanel(
    el('h2', { textContent: 'Hippocampus' }),
    el('p', { className: 'facts' }, el('span', { textContent: count(nodes.length, 'memory', 'memories') }), el('span', { textContent: count(data.sections.length, 'section', 'sections') })),
    el('p', { className: 'lede', textContent: 'In a brain, the hippocampus is where new memories are filed. Here it is the hub: every memory is tied to it.' }),
    ...related('Newest memories', newest),
    el('h3', { className: 'sub', textContent: 'Waiting for you' }),
    el('div', { className: 'actions' },
      showInbox() ? go(data.inbox.length ? `Inbox: ${count(data.inbox.length, 'suggestion', 'suggestions')}` : 'Inbox: nothing waiting', 'inbox') : null,
      go(issueCount ? `Health: ${count(issueCount, 'thing', 'things')} to check` : 'Health: all clear', 'health')));
}
function related(title, list) {
  if (!list.length) return [];
  const ul = el('ul', { className: 'rel' });
  for (const node of list) {
    const dot = el('span', { className: 'dot' }); dot.style.background = node.color;
    ul.append(el('li', {}, el('button', { className: 'rel-row', onclick: () => select(node) }, dot,
      el('span', { className: 'rel-title', textContent: node.m.title }), el('span', { className: 'rel-sec', textContent: node.m.section || '' }))));
  }
  return [el('section', { className: 'rel-block' }, el('h3', { className: 'sub' }, title, el('span', { className: 'n', textContent: list.length })), ul)];
}
function select(node) {
  if (editing && editing.changed() && !confirmLeave()) return;
  editing = null;
  if (node !== selected) { ripple = { p: { ...node.targets.brain }, at: performance.now() }; bringToFront(node); }
  selected = node; coreOpen = false;
  const m = node.m, dot = el('span', { className: 'dot' }); dot.style.background = node.color;
  const facts = el('p', { className: 'chips' },
    el('span', { className: 'chip sec' }, dot, m.section || 'Not in the index'),
    m.type ? el('span', { className: 'chip', textContent: kindName(m.type) }) : null,
    el('span', { className: 'when', textContent: `Last dated ${niceDate(m.newest)}` }));
  const out = node.m.links.map(linkTarget).filter(Boolean);
  const edit = el('button', { className: 'btn go', textContent: 'Edit', title: 'Edit this memory here (or double-click the text)',
    onclick: () => editMemory(node) });
  const text = el('div', { className: 'editable', title: 'Double-click to edit' }, prose(m.body));
  text.ondblclick = () => editMemory(node);
  openPanel(
    el('header', { className: 'note-head' }, facts, el('h2', { textContent: m.title }),
      m.description ? el('p', { className: 'lede', textContent: m.description }) : null),
    m.stale ? el('p', { className: 'warn' }, `May be out of date: ${m.stale}. `,
      el('button', { className: 'link', textContent: 'It is still true', onclick: () => stillTrue(m.name, m.title, m.file) })) : null,
    m.indexed ? null : el('p', { className: 'warn', textContent: 'Not listed in MEMORY.md, so Claude never loads it.' }),
    text,
    ...related('Links to', out), ...related('Linked from', node.back),
    el('p', { className: 'file', textContent: m.file }),
    el('div', { className: 'actions pinned' }, edit,
      el('span', { className: 'spacer' }),
      el('button', { className: 'btn quiet', textContent: 'History', title: 'Earlier versions: see what this memory said before, and put one back',
        onclick: () => showHistory(node) }),
      el('button', { className: 'btn quiet danger', textContent: 'Delete', title: 'Remove this memory for good (asks you to confirm first)',
        onclick: () => deleteMemory(node) })));
  $('panel-body').dataset.note = m.file;
}
/* After a reload the memories are new objects: point the open panel at the new one, and redraw it if the memory changed. */
function keepPanel(was) {
  if (!was || editing) return;
  const fresh = nodes.find((n) => n.m.file === was.m.file), showing = $('panel-body').dataset.note === was.m.file;
  if (!fresh) { if (showing) { selected = null; closePanel(); } return; }
  const changed = fresh.m.mtime !== was.m.mtime;
  selected = fresh;
  if (showing && changed) { const at = $('panel').scrollTop; redrawing = true; select(fresh); redrawing = false; $('panel').scrollTop = at; }
}
async function stillTrue(name, title, file) {
  try {
    await post('/api/reviewed', { name: file || name });
    toast(`Marked ${title} as still true today`);
    await load();
    if (selected && byName.get(name)) select(byName.get(name));
  } catch (err) { toast(err.message, true); }
}
/* What a memory said before each change, newest first, with what differs from now and a way to put one back. */
async function showHistory(node) {
  const m = node.m;
  let versions = [];
  try {
    const res = await ask('/api/history?name=' + encodeURIComponent(m.file));
    if (!res.ok) throw new Error('not read');              // the file is gone or renamed: not the same as "none kept"
    versions = (await res.json()).versions || [];
  } catch (err) { return toast(signedOut ? SIGNED_OUT : 'Could not read the earlier versions', true); }
  const back = el('button', { className: 'btn', textContent: 'Back to the memory', onclick: () => select(node) });
  const parts = [el('h2', { textContent: `Earlier versions of ${m.title}` }),
    el('p', { className: 'facts', textContent: versions.length ? `${plural(versions.length, 'version', 'versions')} kept. Lines marked − were removed since; lines marked + were added.`
      : 'No earlier versions are kept. One is saved each time this memory is edited or replaced.' })];
  for (const v of versions) {
    const put = el('button', { className: 'btn', textContent: 'Put this version back' });
    put.onclick = async () => {
      put.disabled = true;
      try {
        await post('/api/restore', { name: m.file, version: v.id });
        toast(`Put back the ${niceDate(v.when.slice(0, 10))} version. The one it replaced is kept too`);
        await load();
        if (byName.get(m.name)) select(byName.get(m.name));
      } catch (err) { toast(err.message, true); put.disabled = false; }
    };
    parts.push(el('div', { className: 'version' },
      el('div', { className: 'version-head' }, el('strong', { textContent: `Until ${niceDate(v.when.slice(0, 10))}, ${v.when.slice(11)}` }), put),
      diffView(`${v.description}\n\n${v.body}`, `${m.description}\n\n${m.body}`)));
  }
  parts.push(el('div', { className: 'actions' }, back));
  openPanel(...parts);
}

/* Delete a memory for good, in two steps: the panel first says exactly what will go, and only the second press
   removes it. The server checks the second press carries the token from the first, for an unchanged file. */
async function deleteMemory(node) {
  const m = node.m;
  let plan;
  try { plan = await post('/api/delete-check', { name: m.file }); }
  catch (err) { return toast(err.message, true); }
  const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const gone = [`the file ${plan.file}`];
  if (plan.indexed) gone.push('its line in MEMORY.md');
  if (plan.copies) gone.push(`${count(plan.copies, 'older copy', 'older copies')} kept in holding`);
  const yes = el('button', { className: 'btn danger strong', textContent: 'Yes, delete it for good' });
  const no = el('button', { className: 'btn', textContent: 'Keep it' });
  no.onclick = () => select(node);
  yes.onclick = async () => {
    yes.disabled = no.disabled = true; yes.textContent = 'Deleting';
    try {
      await post('/api/delete', { token: plan.token });
      selected = null; closePanel();
      toast(data.demo ? `Deleted ${m.title} from this demo` : `Deleted ${m.title}. Claude will not see it again`);
      await load();
    } catch (err) { toast(err.message, true); yes.disabled = no.disabled = false; yes.textContent = 'Yes, delete it for good'; }
  };
  openPanel(
    el('h2', { textContent: `Delete ${m.title}?` }),
    el('p', { className: 'warn', textContent: 'This cannot be undone. Nothing is kept in holding.' }),
    el('p', { textContent: 'This removes:' }),
    el('ul', {}, ...gone.map((text) => el('li', { textContent: text }))),
    node.back.length ? el('p', { className: 'facts', textContent:
      `${count(node.back.length, 'memory links', 'memories link')} to it (${node.back.map((b) => b.m.title).join(', ')}). Those links will point nowhere until you edit them.` }) : null,
    el('p', { className: 'facts', textContent: 'Past session transcripts that mention it are not changed.' }),
    el('div', { className: 'actions' }, no, yes));
  no.focus();
}

/* Edit a memory in the panel. Only the description, the text and the title change; the old version is kept in holding. */
let editing = null;
function grow(area) { area.style.height = 'auto'; area.style.height = `${area.scrollHeight + 2}px`; }
function oneLine(area) {                                   // a box that grows to show all of one line, and never holds a second
  area.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey) e.preventDefault(); });
  area.addEventListener('input', () => { if (/[\r\n]/.test(area.value)) area.value = area.value.replace(/\s*[\r\n]+\s*/g, ' '); grow(area); });
}
function editMemory(node, start) {                         // start: 'desc' starts in the description instead of the text
  const m = node.m;
  const title = el('input', { className: 'f-title', value: m.title, disabled: !m.title_editable,
    title: m.title_editable ? '' : 'This title comes from a shared line in MEMORY.md; change it there' });
  const desc = el('textarea', { className: 'f-desc', value: m.description, maxLength: 400, rows: 2 });
  const body = el('textarea', { className: 'f-body', value: m.body.replace(/\s+$/, ''), spellcheck: true });
  const field = (label, input, hint) => el('label', { className: 'field' }, el('span', { textContent: label }), input,
    hint ? el('small', { textContent: hint }) : null);
  const save = el('button', { className: 'btn go', textContent: 'Save' });
  const cancel = el('button', { className: 'btn', textContent: 'Cancel' });
  let base = m.mtime, clash = null;                        // clash: the note that says it was changed elsewhere meanwhile
  const changed = () => !!clash || desc.value !== m.description || body.value !== m.body.replace(/\s+$/, '') || (m.title_editable && title.value !== m.title);
  const stop = async () => { const stale = !!clash; editing = null; if (stale) await load(); if (byName.get(m.name)) select(byName.get(m.name)); };
  editing = { changed, save: () => save.click(), cancel: () => cancel.click() };
  cancel.onclick = () => { if (!changed() || confirmLeave()) stop(); };
  save.onclick = async () => {
    if (!changed()) return stop();
    save.disabled = cancel.disabled = true; save.textContent = 'Saving';
    try {
      const out = await post('/api/edit', { name: m.file, title: m.title_editable ? title.value : null, description: desc.value, body: body.value, mtime: base });
      editing = null; toast(out.demo ? 'Saved in this demo only. Reload the page to start over' : `Saved ${m.title}. The old version is in holding`);
      await load();
      const fresh = byName.get(m.name); if (fresh) select(fresh);
    } catch (err) {
      if (!/changed on disk/.test(err.message) || !await showClash()) toast(err.message, true);
      save.disabled = cancel.disabled = false; save.textContent = clash ? 'Save mine over it' : 'Save';
    }
  };
  // the memory was changed somewhere else since this form opened: show that version under the user's own, and lose neither
  const showClash = async () => {
    let now;
    try { now = (await (await ask('/api/state')).json()).memories.find((x) => x.file === m.file); } catch (err) { return false; }
    if (!now) return false;
    base = now.mtime;
    const theirs = `${now.description}\n\n${now.body.replace(/\s+$/, '')}`;
    const box = el('div', { className: 'clash', tabIndex: -1 },
      el('p', { className: 'warn', textContent: 'This memory was changed somewhere else while you were editing. Nothing was saved, and your text is still below. "Save mine over it" replaces the other version, which stays in History.' }),
      el('p', { className: 'facts', textContent: 'Lines marked − are only in the other version; lines marked + are only in yours.' }),
      diffView(theirs, `${desc.value}\n\n${body.value}`),
      el('button', { className: 'link', textContent: 'Copy the other version', onclick: (e) => copyText(theirs, 'Copied the other version', e.currentTarget) }));
    if (clash) clash.replaceWith(box); else title.closest('.field').before(box);
    clash = box; box.focus({ preventScroll: true }); $('panel').scrollTop = 0;
    return true;
  };
  body.addEventListener('input', () => grow(body)); oneLine(desc);
  for (const input of [title, desc, body]) input.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && (e.key === 's' || e.key === 'Enter')) { e.preventDefault(); save.click(); }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); cancel.click(); }
  });
  openPanel(
    el('p', { className: 'facts', textContent: `Editing ${m.file}` }),
    field('Title', title, m.title_editable ? '' : 'Set by a shared line in MEMORY.md, so change it there.'),
    field('Description', desc, 'One line: what Claude sees when deciding whether this memory matters.'),
    field('Text', body, 'Markdown. Link another memory with [[its-name]].'),
    el('div', { className: 'actions' }, save, cancel, el('span', { className: 'facts', textContent: 'Ctrl+S saves · Esc cancels' })));
  grow(body); grow(desc);
  if (start === 'desc') desc.focus(); else { body.focus(); body.setSelectionRange(body.value.length, body.value.length); }
}
/* Write a new memory by hand, for something to remember that never came up in a chat. It goes live at once. */
function sectionFor(kind, places) {
  const word = { user: /who|about/i, feedback: /how|work/i, reference: /tool|setup|machine|reference/i, project: /project/i }[kind];
  return word ? places.findIndex((name) => word.test(name)) : -1;
}
function newMemory() {
  if (editing && editing.changed() && !confirmLeave()) return;
  selected = null; coreOpen = false;
  const title = el('input', { className: 'f-title', placeholder: 'e.g. Coffee order', maxLength: 120 });
  const desc = el('textarea', { className: 'f-desc', placeholder: 'Optional. Left empty, the first line of the text is used', maxLength: 400, rows: 2 });
  const body = el('textarea', { className: 'f-body', spellcheck: true, placeholder: 'What should Claude remember?' });
  const kind = el('select', {}, ...KINDS.map(([value, label]) => el('option', { value, textContent: label })));
  const places = data.index_sections || [];
  const section = el('select', {}, ...places.map((name) => el('option', { textContent: name })));
  let sectionTouched = false;
  section.onchange = () => { sectionTouched = true; };
  kind.onchange = () => { const at = sectionFor(kind.value, places); if (!sectionTouched && at >= 0) section.selectedIndex = at; };
  kind.onchange();
  const field = (label, input, hint) => el('label', { className: 'field' }, el('span', { textContent: label }), input,
    hint ? el('small', { textContent: hint }) : null);
  const save = el('button', { className: 'btn go', textContent: 'Save memory' });
  const cancel = el('button', { className: 'btn', textContent: 'Cancel' });
  const changed = () => !!(title.value.trim() || desc.value.trim() || body.value.trim());
  editing = { changed };
  cancel.onclick = () => { if (!changed() || confirmLeave()) { editing = null; closePanel(); } };
  save.onclick = async () => {
    if (!title.value.trim()) { toast('Give it a title first', true); return title.focus(); }
    if (!body.value.trim()) { toast('Write what Claude should remember', true); return body.focus(); }
    save.disabled = cancel.disabled = true; save.textContent = 'Saving';
    try {
      const out = await post('/api/create', { title: title.value, description: desc.value, type: kind.value,
        section: places.length ? section.value : '', body: body.value });
      editing = null; toast(out.demo ? 'Added in this demo only. Reload the page to start over' : `Added ${title.value.trim()}. Claude sees it from the next session`);
      await load();
      const fresh = byName.get(out.name); if (fresh) select(fresh);
    } catch (err) { toast(err.message, true); save.disabled = cancel.disabled = false; save.textContent = 'Save memory'; }
  };
  body.addEventListener('input', () => grow(body)); oneLine(desc);
  for (const input of [title, desc, body]) input.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && (e.key === 's' || e.key === 'Enter')) { e.preventDefault(); save.click(); }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); cancel.click(); }
  });
  openPanel(
    el('h2', { textContent: 'New memory' }),
    el('p', { className: 'facts', textContent: 'Saved straight into your memory folder and listed in MEMORY.md, the same as one Claude saves.' }),
    field('Title', title),
    field('Text', body, 'Markdown. Link another memory with [[its-name]].'),
    el('div', { className: 'field-row' }, field('Kind', kind), places.length ? field('Section', section) : null),
    field('Description', desc, 'One line Claude reads when deciding whether this memory matters.'),
    el('div', { className: 'actions' }, save, cancel, el('span', { className: 'facts', textContent: 'Ctrl+S saves · Esc cancels' })));
  grow(body); grow(desc); title.focus();
}
$('new-memory').onclick = newMemory;
function confirmLeave() { return window.confirm('Discard your changes to this memory?'); }
$('panel-close').onclick = closePanel;

/* ---------- sheets ---------- */
function sheet(...content) { $('sheet').replaceChildren(...content); }
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
function ago(seconds) {                                    // "5 minutes ago", from a time in seconds
  if (!seconds) return 'never';
  const gap = Math.max(0, Date.now() / 1000 - seconds);
  if (gap < 90) return 'just now';
  if (gap < 3600) return `${Math.round(gap / 60)} minutes ago`;
  if (gap < 86400) return plural(Math.round(gap / 3600), 'hour', 'hours') + ' ago';
  return plural(Math.round(gap / 86400), 'day', 'days') + ' ago';
}
/* the top of a page: its name, one line saying what it is, and any buttons on the right */
function pageHead(title, note, ...actions) {
  return el('header', { className: 'page-head' },
    el('div', {}, el('h1', { textContent: title }), note ? el('p', { className: 'note', textContent: note }) : null),
    actions.length ? el('div', { className: 'page-actions' }, ...actions) : null);
}
/* an on/off switch with its label and a line saying what it does */
function switchRow(label, hint, on, change) {
  const box = el('input', { type: 'checkbox', checked: !!on, className: 'switch' });
  box.setAttribute('role', 'switch');
  box.onchange = async () => {
    box.disabled = true;
    try { await change(box.checked); } catch (err) { box.checked = !box.checked; toast(err.message, true); }
    box.disabled = false;
  };
  return el('label', { className: 'setting' }, el('span', { className: 'words' }, el('strong', { textContent: label }),
    el('small', { textContent: hint })), box);
}
/* which lines differ between two texts: [{kind: 'same' | 'gone' | 'new', text}] */
function diffLines(before, after) {
  const A = before.split('\n'), B = after.split('\n'), n = A.length, m = B.length;
  if (n * m > 250000) return [...A.map((text) => ({ kind: 'gone', text })), ...B.map((text) => ({ kind: 'new', text }))];
  const L = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (A[i] === B[j]) { out.push({ kind: 'same', text: A[i] }); i++; j++; }
    else if (L[i + 1][j] >= L[i][j + 1]) out.push({ kind: 'gone', text: A[i++] });
    else out.push({ kind: 'new', text: B[j++] });
  }
  while (i < n) out.push({ kind: 'gone', text: A[i++] });
  while (j < m) out.push({ kind: 'new', text: B[j++] });
  return out;
}
function diffView(before, after) {
  const box = el('div', { className: 'diff' });
  for (const line of diffLines(before.trim(), after.trim())) {
    if (line.kind === 'same' && !line.text.trim()) continue;
    box.append(el('div', { className: line.kind }, el('span', { className: 'sign', textContent: { same: '', gone: '−', new: '+' }[line.kind] }), line.text || ' '));
  }
  return box;
}

function renderList() {
  if (!nodes.length) return sheet(el('p', { className: 'empty', textContent: 'No memories yet. The Brain tab says how to get the first ones.' }));
  const cols = [['title', 'Memory'], ['section', 'Section'], ['type', 'Kind'], ['newest', 'Last dated'], ['deg', 'Links']];
  const downFirst = (key) => ['newest', 'deg', 'match', 'words'].includes(key);
  const sortBy = (key, dir) => { sortDir = dir || (sortKey === key ? -sortDir : (downFirst(key) ? -1 : 1)); sortKey = key; renderList(); };
  if (sortKey === 'match' && !query) { sortKey = 'title'; sortDir = 1; }
  const head = el('tr');
  for (const [key, label] of cols) {
    const th = el('th', { scope: 'col' }, el('button', { textContent: label, onclick: () => sortBy(key) }));
    if (sortKey === key) th.setAttribute('aria-sort', sortDir > 0 ? 'ascending' : 'descending');
    head.append(th);
  }
  const words = (n) => (n.m.body.match(/\S+/g) || []).length;
  const value = (n) => (sortKey === 'deg' ? n.deg : sortKey === 'match' ? relevance(n) : sortKey === 'words' ? words(n)
    : sortKey === 'section' ? Math.max(0, sectionIndex(n.m.section)) * 1000 : (n.m[sortKey] || '').toString().toLowerCase());
  const rows = nodes.filter(inList).sort((a, b) => {
    const va = value(a), vb = value(b);
    if (va !== vb) return (va < vb ? -1 : 1) * sortDir;
    if (sortKey === 'newest' && a.m.mtime !== b.m.mtime) return (a.m.mtime - b.m.mtime) * sortDir;   // same date: the file saved later is the newer
    return a.m.title.localeCompare(b.m.title);
  });

  // the filters: kind as a row of buttons with counts, the rest as menus
  const pool = (skip) => nodes.filter((n) => { const keep = [kindFilter, whenFilter, flagFilter];   // what each choice would show, the other filters kept
    if (skip === 'kind') kindFilter = null; if (skip === 'when') whenFilter = ''; if (skip === 'flag') flagFilter = '';
    const ok = inList(n); [kindFilter, whenFilter, flagFilter] = keep; return ok; });
  const kinds = el('div', { className: 'kinds', role: 'group' }); kinds.setAttribute('aria-label', 'Kind');
  const ofKind = pool('kind'), kindNames = [...new Set(nodes.map((n) => n.m.type || ''))].sort((a, b) => (a === '') - (b === '') || a.localeCompare(b));
  const kindButton = (label, kind, count) => {
    const button = el('button', { onclick: () => { kindFilter = kind; renderList(); } }, label, el('span', { className: 'num', textContent: String(count) }));
    button.setAttribute('aria-pressed', String(kindFilter === kind)); return button;
  };
  kinds.append(kindButton('All', null, ofKind.length), ...kindNames.map((kind) => kindButton(kind ? kindName(kind) : 'No kind', kind, ofKind.filter((n) => (n.m.type || '') === kind).length)));
  const menu = (label, options, current, change) => {
    const pick = el('select', { className: 'input', onchange: () => { change(pick.value); } },
      ...options.map(([val, text]) => el('option', { value: val, textContent: text, selected: val === current })));
    pick.setAttribute('aria-label', label); pick.classList.toggle('on', !!current && label !== 'Sort by');
    return el('label', {}, el('span', { textContent: label }), pick);
  };
  const ofFlag = pool('flag'), ofWhen = pool('when');
  const whenCount = (val) => { const keep = whenFilter; whenFilter = val; const k = ofWhen.filter(inList).length; whenFilter = keep; return k; };
  const flagCount = (test) => ofFlag.filter(test).length;
  const sorts = [...(query ? [['match:-1', 'Best match']] : []), ['newest:-1', 'Newest first'], ['newest:1', 'Oldest first'], ['title:1', 'Name, A to Z'],
    ['section:1', 'Section'], ['type:1', 'Kind'], ['deg:-1', 'Most links'], ['words:-1', 'Longest']];
  const sortNow = `${sortKey}:${sortDir}`;
  if (!sorts.some(([val]) => val === sortNow)) sorts.push([sortNow, `${(cols.find(([key]) => key === sortKey) || [0, sortKey])[1]}, ${sortDir > 0 ? 'A to Z' : 'Z to A'}`]);
  const sections = menu('Section', [['', 'All sections'], ...data.sections.filter((name) => nodes.some((n) => n.m.section === name)).map((name) => [name, name])], sectionFilter || '',
      (val) => { sectionFilter = val || null; applyFilters(); renderLegend(); });
  sections.className = 'by-section';                       // on a wide window the sections beside the list do this
  const filters = el('div', { className: 'filters' }, kinds, el('div', { className: 'menus' }, sections,
    menu('Dated', WHEN.map(([val, text]) => [val, val ? `${text} (${whenCount(val)})` : text]), whenFilter, (val) => { whenFilter = val; renderList(); }),
    menu('Show', FLAGS.filter(([val, , test]) => !val || val === flagFilter || flagCount(test)).map(([val, text, test]) => [val, val ? `${text} (${flagCount(test)})` : text]),
      flagFilter, (val) => { flagFilter = val; renderList(); }),
    menu('Sort by', sorts, sortNow, (val) => { const [key, dir] = val.split(':'); sortBy(key, Number(dir)); })));

  const body = el('tbody');
  for (const node of rows) {
    const dot = el('span', { className: 'dot' }); dot.style.background = node.color;
    const when = el('td', { className: 'num' }, el('span', { className: node.m.stale ? 'old' : '', textContent: niceDate(node.m.newest),
      title: node.m.stale ? `May be out of date: ${node.m.stale}` : '' }));
    const found = query ? foundIn(node) : '';
    const tr = el('tr', { className: 'row', tabIndex: 0 },
      el('td', {}, el('span', { className: 't' }, ...marked(node.m.title)),
        node.m.indexed ? null : el('span', { className: 'flag', textContent: 'not loaded', title: 'Not listed in MEMORY.md, so Claude never loads it' }),
        el('span', { className: 'd' }, ...marked(node.m.description)),
        found ? el('span', { className: 'd found' }, ...marked(found)) : null),
      el('td', { className: 'sec' }, dot, node.m.section || 'Not in the index'),
      el('td', { className: 'num', textContent: kindName(node.m.type) }), when,
      el('td', { className: 'num', textContent: String(node.deg) }));
    tr.style.setProperty('--c', node.color); tr.dataset.file = node.m.file;
    tr.onclick = () => select(node);
    tr.onkeydown = (e) => { if (e.key === 'Enter') select(node); };
    body.append(tr);
  }
  const filtered = rows.length !== nodes.length;
  const tally = el('p', { className: 'tally' }, filtered ? `${rows.length} of ${plural(nodes.length, 'memory', 'memories')}` : plural(nodes.length, 'memory', 'memories'));
  if (picked) tally.append(el('button', { className: 'picked', title: 'Stop showing only these', onclick: () => { picked = null; renderList(); } }, picked.label, el('span', { textContent: '×', ariaHidden: 'true' })));
  if (filtered) tally.append(el('button', { className: 'link', textContent: 'Clear filters', onclick: () => {
    $('q').value = ''; query = ''; sectionFilter = null; kindFilter = null; picked = null; whenFilter = flagFilter = ''; applyFilters(); renderLegend(); } }));
  kinds.after(tally);                                      // on the same line as the kinds
  const keep = document.activeElement && document.activeElement.getAttribute && document.activeElement.closest('.filters') ? document.activeElement.getAttribute('aria-label') : null;
  sheet(el('h1', { className: 'list-title', textContent: 'List' }), filters, rows.length ? el('table', {}, el('thead', {}, head), body)
                                : el('p', { className: 'empty', textContent: 'No memories match. Loosen a filter, or clear them all.' }));
  if (keep) { const again = document.querySelector(`.filters select[aria-label="${keep}"]`); if (again) again.focus(); }
}

async function post(path, body) {
  let res, out;
  // the browser's own words for a server that is gone ("Failed to fetch") say nothing about what to do
  try { res = await ask(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Hippocampus': '1' }, body: JSON.stringify(body) }); }
  catch (err) { throw signedOut ? err : new Error('Hippocampus is not running, so nothing was changed. Start it again with: hippocampus ui'); }
  try { out = await res.json(); } catch (err) { out = {}; }
  if (!res.ok || !out) throw new Error((out && out.error) || 'That did not work. Try again');
  return out;
}

function showInbox() { return !!(data && (data.inbox_on || data.inbox.length || view === 'inbox')); }   // the approval step is opt-in; the page being read never goes away
let inboxTexts = [];                                      // each Inbox card's text box and the text it started with
const inboxEdited = () => inboxTexts.some(([box, raw]) => box.isConnected && box.value !== raw);
function renderInbox() {
  inboxTexts = [];
  const waiting = data.inbox.length;
  const col = el('div', { className: 'col' }, pageHead('Inbox',
    `${waiting ? (waiting === 1 ? 'One memory is' : waiting + ' memories are') + ' waiting.' : 'Memories that need your say wait here.'} Nothing is live until you approve it, and a rejected one is moved to holding, not deleted.`));
  if (!data.inbox.length) col.append(el('p', { className: 'empty', textContent: 'Nothing waiting. Saves that have no section to go under land here, and with "Ask me before saving" on, so does everything Claude and the nightly read save.' }));
  for (const item of data.inbox) {
    const text = el('textarea', { value: item.raw, spellcheck: false });
    text.setAttribute('aria-label', `Text of ${item.name}`);
    inboxTexts.push([text, text.value]);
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
    approve.onclick = () => act(() => post('/api/approve', { name: item.file || item.name, section: places.length ? section.value : '', text: text.value }), `Approved ${item.name}`);
    reject.onclick = () => act(() => post('/api/reject', { name: item.file || item.name }), `Rejected ${item.name}. Moved to holding, not deleted`);
    // show it the way it will read once saved; the raw text is one click away for editing
    const preview = el('div', { className: 'preview' });
    const show = () => {
      const raw = text.value.replace(/\r\n/g, '\n');
      const front = raw.match(/^---\n([\s\S]*?)\n---\n?/);
      const said = front && front[1].match(/^description:\s*"?(.*?)"?\s*$/m);
      preview.replaceChildren(said && said[1] ? el('p', { className: 'lede', textContent: said[1] }) : '', prose(front ? raw.slice(front[0].length) : raw));
    };
    text.addEventListener('input', show); show();
    const title = item.name.replace(/[-_]+/g, ' ').trim(), head = el('div', { className: 'card-head' }, el('h2', { textContent: title.charAt(0).toUpperCase() + title.slice(1), title: item.file || item.name }),
      el('span', { className: 'chip', textContent: item.type ? kindName(item.type) : 'No kind' }),
      el('span', { className: 'meta', textContent: `Suggested ${item.proposed ? niceDate(item.proposed.slice(0, 10)) : 'earlier'}` }));
    col.append(el('div', { className: 'card' }, head,
      item.reason ? el('p', { className: 'why', textContent: `Why it is here: ${item.reason}` }) : null,
      item.replaces ? el('p', { className: 'replaces', textContent: `Approving replaces ${item.replaces}. The old version is kept in holding.` }) : null,
      preview,
      item.current ? el('details', {}, el('summary', { textContent: 'See what would change' }),
        diffView(`${item.current.description}\n\n${item.current.body}`, (() => {
          const raw = item.raw.replace(/\r\n/g, '\n'), front = raw.match(/^---\n([\s\S]*?)\n---\n?/);
          return `${item.description}\n\n${front ? raw.slice(front[0].length) : raw}`; })())) : null,
      el('details', {}, el('summary', { textContent: 'Edit the text before approving' }), text),
      el('div', { className: 'row' }, approve, reject, places.length ? el('label', { className: 'file-under' }, el('span', { className: 'meta', textContent: 'File under' }), section) : null)));
  }
  sheet(col);
}

/* ---------- insights: what the folder adds up to ---------- */
function svg(tag, attrs, ...kids) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
  node.append(...kids.filter(Boolean));
  return node;
}
/* Insights: how the notes have grown, how fresh each section is, and which ones hold the rest together.
   Every figure opens the List on exactly the notes it counts. */
const firstSeen = (node) => new Date((node.m.first || node.m.newest) + 'T12:00:00');
function showInList(label, test, sort) {
  $('q').value = ''; query = ''; sectionFilter = kindFilter = null; whenFilter = flagFilter = '';
  picked = test ? { label, test } : null;
  if (sort) [sortKey, sortDir] = sort;
  closePanel(); applyFilters(); setView('list');
}
function renderInsights() {
  const all = nodes, n = all.length, DAY = 864e5;
  const col = el('div', { className: 'col insights' }, el('h1', { textContent: 'Insights' }));
  if (!n) { col.append(el('p', { className: 'empty', textContent: 'Nothing to count yet.' })); sheet(col); return; }
  const plural = (k, one, many) => `${k.toLocaleString()} ${k === 1 ? one : many}`;
  const toList = (className, label, test, sort, ...inside) => {
    const button = el('button', { className, title: 'Show in the List', onclick: () => showInList(label, test, sort) }, ...inside);
    return button;
  };
  const part = (title, why, ...rows) => el('section', { className: 'part' }, el('h2', { textContent: title }), why ? el('p', { className: 'why', textContent: why }) : null, ...rows.filter(Boolean));

  // the count, and how it got there
  const newestFirst = ['newest', -1], oldestFirst = ['newest', 1], today = new Date(); today.setHours(12, 0, 0, 0);
  const daysOld = (node) => Math.round((today - firstSeen(node)) / DAY), isNew = (node) => daysOld(node) <= 30;
  const added = all.filter(isNew).length;
  col.append(el('div', { className: 'opening' },
    toList('total', '', null, newestFirst, el('span', { className: 'num', textContent: n.toLocaleString() }), ' ' + (n === 1 ? 'memory' : 'memories')),
    added ? toList('link', 'Added in the last 30 days', isNew, newestFirst, `${added.toLocaleString()} added in the last 30 days`) : el('span', { className: 'why', textContent: 'None added in the last 30 days' })));
  const born = [...all].sort((a, b) => firstSeen(a) - firstSeen(b)), start = firstSeen(born[0]), span = Math.round((today - start) / DAY);
  if (span < 2) col.append(el('p', { className: 'why', textContent: 'A chart of how they grow starts once memories have been added on different days.' }));
  else col.append(growth(born, start, span, today));

  // four counts worth acting on
  const figures = [['Dated in the last 30 days', (node) => node.m.age_days <= 30, newestFirst], ['May be out of date', (node) => !!node.m.stale, oldestFirst],
    ['Not loaded by Claude', (node) => !node.m.indexed, null], ['With no links', FLAGS.find((f) => f[0] === 'alone')[2], oldestFirst]];
  col.append(el('div', { className: 'hero' }, ...figures.map(([label, test, sort]) => {
    const count = all.filter(test).length, inside = [el('span', { className: 'num', textContent: count.toLocaleString() }), el('span', { className: 'what', textContent: label })];
    return count ? toList('figure', label, test, sort, ...inside) : el('div', { className: 'figure none' }, ...inside);
  })));

  // each section cut by how long ago its notes were dated
  const AGES = [['Last 30 days', 0, 30], ['31 to 90 days', 31, 90], ['Older', 91, Infinity]];
  const table = el('div', { className: 'fresh' });
  const names = [...data.sections, ''].filter((name) => all.some((node) => sectionIndex(node.m.section) === (name ? sectionIndex(name) : -1)));
  const most = Math.max(...names.map((name) => all.filter((node) => sectionIndex(node.m.section) === (name ? sectionIndex(name) : -1)).length));
  for (const name of names) {
    const here = (node) => sectionIndex(node.m.section) === (name ? sectionIndex(name) : -1), mine = all.filter(here), title = name || 'Not in the index';
    const dot = el('span', { className: 'dot' }); dot.style.background = name ? colorOf(name) : UNFILED;
    const strip = el('div', { className: 'strip' }); strip.style.width = `${Math.max(12, (mine.length / most) * 100)}%`;
    AGES.forEach(([label, from, to], i) => {
      const test = (node) => here(node) && node.m.age_days >= from && node.m.age_days <= to, count = mine.filter(test).length;
      if (!count) return;
      const cut = toList('cut age-' + i, `${title}, ${label.toLowerCase()}`, test, oldestFirst, el('span', { textContent: String(count) }), el('i'));
      cut.setAttribute('aria-label', `${title}: ${count} dated ${label.toLowerCase()}`); cut.title = `${count} dated ${label.toLowerCase()}`; cut.style.flexGrow = count; strip.append(cut);
    });
    const oldest = [...mine].sort((a, b) => b.m.age_days - a.m.age_days || a.m.mtime - b.m.mtime)[0];
    table.append(el('div', { className: 'lane' }, toList('name', title, here, newestFirst, dot, title), el('div', {}, strip),
      el('button', { className: 'link', textContent: 'Review the oldest', title: `${oldest.m.title}, ${niceDate(oldest.m.newest)}`, onclick: () => select(oldest) })));
  }
  col.append(part('How fresh each section is', 'Counted by the latest date each memory mentions.',
    el('div', { className: 'ages' }, ...AGES.map(([label], i) => el('span', {}, el('i', { className: 'age-' + i }), label))), table));

  col.append(lastTouched(all, part));

  // the ones others lean on, and the ones nothing leads to
  const rows = (list, side, bar) => {
    const top = Math.max(1, ...list.map((node) => node.deg));
    return el('ul', {}, ...list.map((node) => {
      const fill = el('span'); fill.style.width = `${(node.deg / top) * 100}%`;
      return el('li', {}, el('div', { className: 'line' }, el('button', { className: 'link', textContent: node.m.title, onclick: () => select(node) }), el('span', { className: 'sub', textContent: side(node) })),
        bar ? el('span', { className: 'track' }, fill) : null);
    }));
  };
  const hubs = all.filter((node) => node.deg).sort((a, b) => b.deg - a.deg || a.m.title.localeCompare(b.m.title));
  const loners = all.filter(figures[3][1]).sort((a, b) => b.m.age_days - a.m.age_days);
  const more = (list, label, test, sort) => (list.length > 5 ? toList('link more', label, test, sort, `See all ${list.length}`) : null);
  const linked = hubs.length ? part('Most linked', 'If one of these is wrong, the mistake travels.', rows(hubs.slice(0, 5), (node) => plural(node.deg, 'link', 'links'), true),
    more(hubs, 'With links', (node) => node.deg > 0, ['deg', -1]), loners.length ? null : el('p', { className: 'why', textContent: 'Every memory is linked to at least one other.' })) : null;
  const alone = loners.length ? part('On their own', 'No link leads to or from these. Fine for a one-off fact; oldest first.', rows(loners.slice(0, 5), (node) => niceDate(node.m.newest)),
    more(loners, 'With no links', figures[3][1], oldestFirst)) : null;
  col.append(linked && alone ? el('div', { className: 'pair' }, linked, alone) : linked || alone);
  sheet(col);
}
/* The number of memories over time, as a filled line. The months underneath are buttons, so every step can be read and opened without pointing. */
function growth(born, start, span, today) {
  const DAY = 864e5, narrow = window.innerWidth <= 760, W = narrow ? 400 : 1000, H = narrow ? 170 : 240, right = narrow ? 30 : 38, n = born.length;
  const x = (day) => (day / span) * (W - right), y = (count) => H - (count / n) * (H - 14);
  const total = new Array(span + 1).fill(0);
  for (const node of born) total[clamp(Math.round((firstSeen(node) - start) / DAY), 0, span)]++;
  for (let d = 1; d <= span; d++) total[d] += total[d - 1];
  let line = `M0,${y(total[0])}`;
  for (let d = 1; d <= span; d++) if (total[d] !== total[d - 1] || d === span) line += `H${x(d).toFixed(1)}V${y(total[d]).toFixed(1)}`;
  const chart = svg('svg', { viewBox: `0 0 ${W} ${H + 26}`, class: 'growth', role: 'img', 'aria-label': `Memories over time: ${total[0]} on ${niceDate(born[0].m.first || born[0].m.newest)}, ${n} today` });
  chart.append(svg('defs', {}, svg('linearGradient', { id: 'grown', x1: 0, x2: 0, y1: 0, y2: 1 }, svg('stop', { offset: 0, 'stop-color': '#d6ab62', 'stop-opacity': .5 }), svg('stop', { offset: 1, 'stop-color': '#d6ab62', 'stop-opacity': 0 }))));
  for (let first = new Date(start.getFullYear(), start.getMonth() + 1, 1, 12); first < today; first.setMonth(first.getMonth() + 1)) {     // a faint line where each month starts
    const at = x((first - start) / DAY); chart.append(svg('line', { x1: at, x2: at, y1: 0, y2: H, class: 'month' }));
  }
  chart.append(svg('path', { d: `${line}V${H}H0Z`, class: 'area' }), svg('path', { d: line, class: 'line' }), svg('line', { x1: 0, x2: W - right, y1: H, y2: H, class: 'axis' }), svg('circle', { cx: W - right, cy: y(n), r: 4, class: 'last' }));
  const words = (at, text, anchor, className = 'tick') => { const t = svg('text', { x: at[0], y: at[1], class: className, 'text-anchor': anchor }); t.textContent = text; return t; };
  chart.append(words([W - right + 10, y(n) + 5], n.toLocaleString(), 'start', 'end'), words([0, H + 20], niceDate(born[0].m.first || born[0].m.newest), 'start'), words([W - right, H + 20], 'Today', 'end'));
  const rule = svg('line', { y1: 0, y2: H, class: 'rule' }), spot = svg('circle', { r: 4.5, class: 'spot' }), over = svg('g', { class: 'over' }, rule, spot); chart.append(over);
  const tip = el('div', { className: 'tip', hidden: true });
  const month = (when) => when.getFullYear() * 12 + when.getMonth(), dayAt = (e) => { const box = chart.getBoundingClientRect(); return clamp(Math.round((((e.clientX - box.left) / box.width) * W / (W - right)) * span), 0, span); };
  chart.addEventListener('pointermove', (e) => {
    const d = dayAt(e), px = x(d), when = new Date(+start + d * DAY); over.classList.add('on');
    rule.setAttribute('x1', px); rule.setAttribute('x2', px); spot.setAttribute('cx', px); spot.setAttribute('cy', y(total[d]));
    const came = total[d] - (d ? total[d - 1] : 0);
    tip.replaceChildren(el('strong', { textContent: total[d].toLocaleString() }), ` on ${when.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}`, came ? el('span', { textContent: `${came} added` }) : '');
    tip.hidden = false; tip.style.left = `${clamp((px / W) * 100, 8, 90)}%`;
  });
  chart.addEventListener('pointerleave', () => { over.classList.remove('on'); tip.hidden = true; });
  const inMonth = (key) => (node) => month(firstSeen(node)) === key;
  const open = (key) => { if (born.some(inMonth(key))) showInList(`Added in ${new Date(Math.floor(key / 12), key % 12, 1).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}`, inMonth(key), ['newest', -1]); };
  chart.addEventListener('click', (e) => open(month(new Date(+start + dayAt(e) * DAY))));
  const months = el('div', { className: 'months' });
  for (let key = Math.max(month(start), month(today) - 11); key <= month(today); key++) {
    const when = new Date(Math.floor(key / 12), key % 12, 1), count = born.filter(inMonth(key)).length;
    const button = el('button', { disabled: !count, onclick: () => open(key) }, el('span', { textContent: when.toLocaleDateString(undefined, { month: 'short' }) }), el('strong', { textContent: count ? `+${count}` : '0' }));
    button.setAttribute('aria-label', `${count} added in ${when.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}`); months.append(button);
  }
  return el('div', { className: 'grown' }, el('div', { className: 'plot' }, chart, tip), months,
    el('p', { className: 'why', textContent: 'The memories you have now, by the day each file first appeared. Deleted and merged ones are not counted, and copying the folder can make notes look newer than they are.' }));
}
/* Every memory as one dot in the week of the latest date it mentions, in its section's colour. */
function lastTouched(all, part) {
  // on a phone the drawings are laid out for its width, so their dots and words keep their size
  const narrow = window.innerWidth <= 760, W = narrow ? 400 : 1000, DAY = 864e5, now = Date.now();
  const oldest = Math.max(...all.map((node) => node.m.age_days)), span = Math.max(28, oldest + 1), bins = Math.min(narrow ? 20 : 48, Math.ceil(span / 7)), per = span / bins;
  const stacks = Array.from({ length: bins }, () => []);
  for (const node of [...all].sort((a, b) => sectionIndex(a.m.section) - sectionIndex(b.m.section))) stacks[bins - 1 - Math.min(bins - 1, Math.floor(node.m.age_days / per))].push(node);
  const busiest = Math.max(...stacks.map((stack) => stack.length)), colW0 = W / bins, step = narrow ? clamp(280 / busiest, 5, 9) : Math.max(9, Math.min(18, colW0 / 2.2)), dotR = Math.min(6.5, step * 0.4);
  const across = Math.max(1, Math.min(Math.floor((colW0 - 4) / step), Math.ceil(busiest / 8))), tallest = Math.ceil(busiest / across);   // dots side by side in one week, and rows that makes
  const base = tallest * step + 34, colW = colW0, rhythm = svg('svg', { viewBox: `0 0 ${W} ${base + 30}`, class: 'rhythm', role: 'img', 'aria-label': 'Memories by the week of their latest date' });
  rhythm.append(svg('line', { x1: 0, x2: W, y1: base, y2: base, class: 'axis' }));
  const weeks = Math.round(per / 7);                       // a long history has more than one week to a column
  let lastMonth = -1, lastX = -99;
  for (let b = 0; b < bins; b++) {
    const start = new Date(now - (bins - b) * per * DAY), x = b * colW + colW / 2;
    if (start.getMonth() !== lastMonth && x - lastX > 60 && W - x > (narrow ? 70 : 90)) {
      const label = svg('text', { x: b * colW, y: base + 20, class: 'tick' }); label.textContent = start.toLocaleDateString(undefined, start.getMonth() === 0 ? { month: 'short', year: 'numeric' } : { month: 'short' });
      rhythm.append(svg('line', { x1: b * colW, x2: b * colW, y1: base, y2: base + 6, class: 'axis' }), label); lastMonth = start.getMonth(); lastX = x;
    }
    stacks[b].forEach((node, k) => {
      const dot = svg('circle', { cx: x + (k % across - (Math.min(across, stacks[b].length) - 1) / 2) * step, cy: base - step * (Math.floor(k / across) + 0.5) - 2, r: dotR, fill: node.color, class: 'dot' + (node.m.stale ? ' old' : ''), tabindex: 0 });
      const title = svg('title'); title.textContent = `${node.m.title}, ${niceDate(node.m.newest)}`; dot.append(title);
      dot.addEventListener('click', () => select(node)); dot.addEventListener('keydown', (e) => { if (e.key === 'Enter') select(node); });
      rhythm.append(dot);
    });
  }
  const today = svg('text', { x: W, y: base + 20, class: 'tick now', 'text-anchor': 'end' }); today.textContent = 'Today';
  rhythm.append(today);
  const peak = stacks.findIndex((stack) => stack.length === busiest);
  if (busiest > 1) {                                       // the busiest week is named, the way a plate names a part
    const x = peak * colW + colW / 2, left = x > W * 0.5, top = base - tallest * step - 2, reach = narrow ? 24 : 70, tx = x + (left ? -reach : reach);
    const note = svg('text', { x: tx + (left ? -6 : 6), y: top - 8, class: 'note', 'text-anchor': left ? 'end' : 'start' });
    note.textContent = `${weeks > 1 ? 'Most together' : 'Busiest week'}: ${busiest} memories`;
    rhythm.append(svg('line', { x1: x + (left ? -1 : 1) * (across * step / 2 + 4), y1: top + 6, x2: tx, y2: top - 12, class: 'leader' }), note);
  }
  return part('When they were last touched', `One dot per memory, stacked ${weeks > 1 ? `by the latest date it mentions, ${weeks} weeks to a column` : 'in the week of the latest date it mentions'}. A ring marks one that may be out of date.`, rhythm);
}
// a draft of two notes as one: the first note's text, then any line of the second that the first does not already say
function mergedText(first, second) {
  const said = new Set(first.split('\n').map((line) => line.trim().toLowerCase()).filter(Boolean));
  const extra = second.split('\n').filter((line) => !line.trim() || !said.has(line.trim().toLowerCase()));
  const rest = extra.join('\n').replace(/\n{3,}/g, '\n\n').trim();
  return rest ? `${first.trim()}\n\n${rest}` : first.trim();
}
// opens under a "Two memories on the same subject" row: pick the note to keep, check the combined draft, save
function mergeForm(row, a, b) {
  const old = row.querySelector('.merge');
  if (old) { old.remove(); return; }
  let [keep, drop] = b.m.body.length > a.m.body.length ? [b, a] : [a, b];   // the fuller note keeps its name
  const desc = el('input', { type: 'text', className: 'input' }), body = el('textarea', { className: 'input', spellcheck: true });
  desc.setAttribute('aria-label', 'Description of the merged note'); body.setAttribute('aria-label', 'Text of the merged note');
  body.style.cssText = 'display:block;width:100%;min-height:220px;margin-top:6px;font:13px/1.55 Consolas,monospace;padding:10px';
  desc.style.cssText = 'display:block;width:100%;margin-top:6px';
  let touched = false;
  body.addEventListener('input', () => { touched = true; }); desc.addEventListener('input', () => { touched = true; });
  const fill = () => { desc.value = keep.m.description || drop.m.description || ''; body.value = mergedText(keep.m.body, drop.m.body); touched = false; };
  const pick = el('select', { className: 'input' }, el('option', { textContent: a.m.title }), el('option', { textContent: b.m.title }));
  pick.setAttribute('aria-label', 'Which note to keep');
  pick.selectedIndex = keep === a ? 0 : 1;
  pick.onchange = () => {
    if (touched && !confirm('Start the draft again from the other note? Your edits to it are lost.')) { pick.selectedIndex = keep === a ? 0 : 1; return; }
    [keep, drop] = pick.selectedIndex === 0 ? [a, b] : [b, a]; fill(); note.textContent = gone();
  };
  const gone = () => `"${drop.m.title}" is moved to holding (not deleted) and taken out of MEMORY.md. Links to it now point at "${keep.m.title}". The old version of "${keep.m.title}" stays in its History.`;
  const note = el('span', { className: 'sub' });
  const save = el('button', { className: 'btn small go', textContent: 'Save merged note' });
  save.onclick = async () => {
    save.disabled = true;
    try {
      await post('/api/merge', { keep: keep.m.file, drop: drop.m.file, body: body.value, description: desc.value,
        keep_mtime: keep.m.mtime, drop_mtime: drop.m.mtime });
      toast(`Merged into "${keep.m.title}". "${drop.m.title}" is in holding`); await load();
    } catch (err) { toast(err.message, true); save.disabled = false; }
  };
  fill(); note.textContent = gone();
  row.append(el('div', { className: 'merge' },
    el('div', { className: 'ask' }, el('span', { textContent: 'Keep the name of' }), pick),
    el('label', { className: 'sub', textContent: 'Description (the one line Claude sees)' }), desc,
    el('label', { className: 'sub', textContent: 'Merged text: the kept note, then whatever the other adds. Edit it before saving.' }), body,
    note,
    el('div', { className: 'ask' }, save, el('button', { className: 'btn small', textContent: 'Cancel', onclick: () => row.querySelector('.merge').remove() }))));
  body.focus();
}
// What needs a decision only the user can make (the server counts it; subjects spread over several notes are not in it)
function needsYou(r, s) {
  const own = r.needs_you != null ? r.needs_you : r.stale.length + r.not_in_index.length + r.index_points_to_missing.length + r.broken_links.length
    + (r.disagreements || []).length + r.possible_overlaps.length + r.missing_description.length + (r.index_load && r.index_load.state !== 'ok' ? 1 : 0);
  return own + ((s || {}).attention || []).length;
}
function renderHealth() {
  const r = data.review, s = data.sync || {}, load_ = r.index_load, wrong = (s.attention || []).length;
  const todo = needsYou(r, s);
  const col = el('div', { className: 'col health' }, pageHead(!r.total ? 'Health' : todo ? `${plural(todo, 'thing needs', 'things need')} you` : 'Nothing needs you',
    !r.total ? 'No memories to check yet.'
      : todo ? `${r.total === 1 ? 'One memory' : r.total + ' memories'} checked. Each one below has a button that settles it.`
      : `${r.total === 1 ? 'One memory' : r.total + ' memories'} checked. What was looked at is listed below.`));
  const passed = [];                                       // the checks that found nothing, said in a line each
  const AUTO = r.tidied ? 'auto' : '', now = el('ul'), later = el('ul');              // later: found, but nothing the user has to do; folded away below
  // each finding is one row: what it is, the buttons that settle it, and under the first of its kind why it matters
  const group = (why, rows, render, fine, handled) => {
    if (!rows.length) { if (fine && r.total) passed.push(fine); return; }
    rows.forEach((row, i) => {
      const li = render(row);
      if (!i) li.append(el('p', { className: 'why', textContent: why }));
      (handled ? later : now).append(li);
    });
  };
  const nodeOf = (name) => byName.get(name) || nodes.find((n) => n.m.file === name || n.m.stem === name);
  const memoryLink = (name) => {
    const node = nodeOf(name);
    return node ? el('button', { className: 'link', textContent: node.m.title, onclick: () => select(node) }) : el('strong', { textContent: name });
  };
  const act = (label, work, done) => {
    const button = el('button', { className: 'btn small', textContent: label });
    button.onclick = async () => {
      button.disabled = true;
      try { await work(); if (done) toast(done); await load(); } catch (err) { toast(err.message, true); button.disabled = false; }
    };
    return button;
  };
  const change = (name, label, field) => {                 // opens the memory ready to be changed, not only to be read
    const node = nodeOf(name);
    return node ? el('button', { className: 'btn small', textContent: label, onclick: () => { select(node); if (selected === node) editMemory(node, field); } }) : null;
  };
  // one finding: what was found (a sentence), how it was noticed, the words in question, then the question and its answers
  const item = (what, how, quote, question, ...answers) => el('li', {}, el('div', { className: 'what' }, ...what),
    how ? el('span', { className: 'sub', textContent: how }) : null,
    quote ? el('blockquote', { className: 'claim', textContent: quote }) : null,
    el('div', { className: 'ask' }, el('span', { textContent: question }), ...answers.filter(Boolean)));

  group('Claude treats both as fact, so which one it acts on depends on which it happens to read.', r.disagreements || [],
    (d) => item([memoryLink(d.a), ' and ', memoryLink(d.b), ' disagree.'], 'Found by the nightly read, which compares notes on the same subject.', d.what,
      'Which one is right?', change(d.a, `Fix "${(nodeOf(d.a) || { m: { title: d.a } }).m.title}"`), change(d.b, `Fix "${(nodeOf(d.b) || { m: { title: d.b } }).m.title}"`),
      act('Both are right', () => post('/api/disagreement', { key: d.key }), 'Dismissed. It comes back only if one of the two notes changes')),
    data.nightly_at ? `No notes disagree (compared by the nightly read ${ago(data.nightly_at)})` : null);
  group('Claude only loads the memories MEMORY.md lists. This file is in the folder but not on the list.', r.not_in_index,
    (f) => {
      const node = nodeOf(f), places = data.index_sections || [];
      const section = el('select', { className: 'input' }, ...places.map((name) => el('option', { textContent: name })));
      section.setAttribute('aria-label', 'Section of MEMORY.md to list it under');
      const at = node ? sectionFor(node.m.type, places) : -1;
      if (at >= 0) section.selectedIndex = at;
      return item([memoryLink(f), ' is not listed in MEMORY.md.'], '', '', places.length ? 'List it under' : 'List it, or open it and delete it if it is not wanted.',
        places.length ? section : null,
        act('List it in MEMORY.md', () => post('/api/list', { name: f, section: places.length ? section.value : '' }), 'Listed in MEMORY.md. Claude can load it from the next session'));
    },
    `All ${r.total} memories are listed in MEMORY.md, so Claude can load each one`, AUTO);
  group('Claude is told a memory exists, goes to open it and finds nothing.', r.index_points_to_missing,
    (f) => item([el('strong', { textContent: f }), ' is listed in MEMORY.md, but there is no such file in the folder.'], '', '',
      'Put the file back, or:',
      act('Remove the line', () => post('/api/unlist', { file: f }), `Removed from MEMORY.md. The list as it was is kept in holding`)),
    'Every line of MEMORY.md points to a file that exists', AUTO);
  group('A [[link]] tells Claude to go and read another memory. This one was renamed, deleted or never written.', r.broken_links,
    (f) => {
      const [from, to] = f.split(' -> [['), target = (to || '').replace(/\]\]$/, ''), node = nodeOf(from);
      // the check names the link by the words before any | or # and without spaces, so match [[ x ]], [[x|Words]] and [[x#part]] too
      const linkRe = new RegExp(`\\[\\[\\s*${target.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*(?:#[^\\]|]*)?(?:\\|([^\\]]*))?\\]\\]`, 'g');
      const unlink = node && target ? act('Keep the words, drop the link', () => {
        const body = node.m.body.replace(linkRe, (_, words) => (words || '').trim() || target);
        if (body === node.m.body) throw new Error('Could not find that link in the text. Open the memory to change it');
        return post('/api/edit', { name: node.m.file, mtime: node.m.mtime, body });   // no description: only the text changes
      }, 'Link removed; the earlier version is in History') : null;
      return item([memoryLink(from), ' links to ', el('code', { textContent: `[[${target}]]` }), ', and no memory has that name.'], '', '',
        'Point it at the right one, or drop it:', unlink, change(from, 'Edit the link'));
    }, 'Every [[link]] between memories leads to a real one', AUTO);
  const staleRows = [], staleSeen = new Set();            // notes on one subject are asked about once
  for (const o of r.stale) {
    if (!o.subject) staleRows.push(o);
    else if (!staleSeen.has(o.subject)) { staleSeen.add(o.subject); staleRows.push({ subject: o.subject, notes: r.stale.filter((x) => x.subject === o.subject) }); }
  }
  group('Claude acts on these as fact today. If one is out of date, Claude is working from old information.', staleRows,
    (o) => {
      if (o.notes) {
        const names = o.notes.map((x) => x.name), links = [];
        names.forEach((n, i) => { if (i) links.push(', '); links.push(memoryLink(n)); });
        return item([el('strong', { textContent: `${o.notes.length} ${o.subject} notes` }), ' have nothing recent in them: ', ...links, '.'],
          `Asked once for the whole subject. The newest date in any of them is ${plural(Math.min(...o.notes.map((x) => x.age_days)), 'day', 'days')} ago.`, '',
          'Is what they say still true, or is it finished history Claude can still rely on?',
          act('Yes, keep them all', async () => { for (const n of names) { const node = nodeOf(n); await post('/api/reviewed', { name: node ? node.m.file : n }); } },
            `Marked ${o.notes.length} notes as still true today`),
          change(names[0], 'Update the first'));
      }
      const node = nodeOf(o.name), marked = /marked stale/.test(o.why || '');
      const how = marked ? 'Asked because its own description calls it stale.'
        : `Asked because "${kindName(o.type) || 'such'}" notes are checked after ${o.limit_days} days, and the newest date in this one is ${node ? niceDate(node.m.newest) + ', ' : ''}${plural(o.age_days, 'day', 'days')} ago.`;
      return item([memoryLink(o.name), ' says:'], how, o.check || o.description, 'Is that still true?',
        act('Yes, still true', () => post('/api/reviewed', { name: node ? node.m.file : o.name }), 'Marked as still true today'), change(o.name, 'No, update it'));
    }, 'Nothing looks out of date: every memory has a date recent enough for its kind', 'optional');
  group('When two notes cover the same ground, one gets updated and the other is left behind, and then they disagree.', r.possible_overlaps,
    (o) => {
      const a = nodeOf(o.a), b = nodeOf(o.b);
      const row = item([memoryLink(o.a), ' and ', memoryLink(o.b), o.why ? ' look like the same subject (' + o.why + ').' : ' have nearly the same name and description.'], '', '',
        'Merge them into one, or keep both if they really are separate.',
        a && b ? el('button', { className: 'btn small go', textContent: 'Merge them', onclick: () => mergeForm(row, a, b) }) : null,
        act('Keep both', () => post('/api/keep-apart', { a: o.a, b: o.b }), 'Kept apart. The check will not ask about these two again'));
      return row;
    },
    'No two memories are near-copies of each other', AUTO);
  group('The description is the one line Claude sees when deciding whether to open a memory. Without it, the memory is unlikely to be read.', r.missing_description,
    (f) => item([memoryLink(f), ' has no description.'], '', '', 'Say in one line what it holds:', change(f, 'Write a description', 'desc')),
    'Every memory has a description');

  if (now.children.length) col.append(el('section', { className: 'group' }, now));
  if (load_ && load_.state !== 'ok') {                     // how much of the index Claude Code actually reads
    const bar = (label, used, max, shown) => {
      const fill = el('span'); fill.style.width = `${Math.min(100, (used / max) * 100)}%`;
      return el('div', { className: 'meter' }, el('span', { className: 'what', textContent: label }),
        el('span', { className: 'track' }, fill), el('span', { className: 'amount', textContent: shown }));
    };
    const verdict = { near: 'MEMORY.md is close to that limit. Shorten the one-line hooks or merge entries before the end is cut off.',
      over: 'MEMORY.md is over that limit, so the memories listed at the end are never seen. Shorten the one-line hooks or merge entries.' }[load_.state];
    col.append(el('section', { className: `load ${load_.state}` }, el('h2', { textContent: load_.state === 'over' ? 'MEMORY.md is too long for Claude to read all of it' : 'MEMORY.md is nearly too long' }),
      el('p', { className: 'why', textContent: `Claude Code loads only the first ${load_.max_lines} lines or ${load_.max_bytes / 1000} KB of MEMORY.md when a session starts. ${verdict}` }),
      bar('Lines', load_.lines, load_.max_lines, `${load_.lines} of ${load_.max_lines}`),
      bar('Size', load_.bytes, load_.max_bytes, `${(load_.bytes / 1000).toFixed(1)} of ${load_.max_bytes / 1000} KB`),
      el('div', { className: 'ask' }, el('button', { className: 'btn small', textContent: 'Copy a request for Claude', onclick: (e) => copyText(
        `My memory index, ${data.memory_dir}/MEMORY.md, is ${load_.state === 'over' ? 'over' : 'close to'} the ${load_.max_lines} lines or ${load_.max_bytes / 1000} KB that Claude Code loads. Shorten its one-line hooks so it fits with room to spare. Keep one line for every memory, and do not change the memories themselves.`,
        'Copied. Paste it into Claude Code', e.currentTarget) }))));
  } else if (load_ && r.total) {
    passed.push(`MEMORY.md is short enough for Claude to read all of it (${load_.lines} of ${load_.max_lines} lines, ${(load_.bytes / 1000).toFixed(1)} of ${load_.max_bytes / 1000} KB)`);
  }
  if (s.on) {                                              // the cloud copy that claude.ai and Claude Duet read
    const sync = el('button', { className: 'btn small', textContent: 'Sync now' });
    sync.onclick = async () => {
      sync.disabled = true; sync.textContent = 'Syncing';
      try { const out = await post('/api/sync', {}); toast(out.lines.join('. ') || 'Synced', !out.ok); } catch (err) { toast(err.message, true); }
      await load();
      sync.disabled = false; sync.textContent = 'Sync now';    // load() leaves the page as it is when nothing changed
    };
    const box = el('section', { className: 'group cloud' + (wrong ? ' serious' : ' fine') },
      el('h2', {}, wrong ? 'The cloud copy needs a look' : 'Cloud copy', el('span', { className: 'n', textContent: wrong ? String(wrong) : 'in step' }), el('span', { className: 'push' }), sync),
      el('p', { className: 'why', textContent: `Claude Duet and claude.ai read a copy of your notes. ${s.pushed || 0} notes uploaded ${ago(s.pushed_at)}; cloud saves last brought down ${ago(s.pulled_at)}. Session transcripts are not uploaded.` }));
    if (wrong) box.append(el('ul', {}, ...s.attention.map((text) => el('li', { textContent: text }))));
    col.append(box);
  }
  if (later.children.length) col.append(el('details', { className: 'group tidy' },
    el('summary', {}, el('h2', {}, 'Older notes, when you feel like it', el('span', { className: 'n quiet', textContent: String(later.children.length) }))),
    el('p', { className: 'why' }, r.tidied ? 'Not in the count above. The nightly tidy-up merges notes that are one topic, lists missing notes in MEMORY.md and undoes broken links by itself.' : 'Not in the count above.'),
    later));
  if (passed.length) col.append(el('section', { className: 'group fine passed' }, el('h2', {}, 'Checked and fine'),
    el('ul', {}, ...passed.map((text) => el('li', { textContent: text })))));
  col.append(el('p', { className: 'why' }, el('button', { className: 'link', textContent: 'Settings', onclick: openSettings }), ' has the approval step, cloud sharing and the import of claude.ai chats'));

  sheet(col);
}

/* ---------- settings: the few choices there are, in the panel, behind the gear in the top bar ---------- */
function openSettings() {
  if (editing && editing.changed() && !confirmLeave()) return;
  editing = null; selected = null; coreOpen = false;
  const s = data.sync || {};
  const set = (body, done) => async (on) => { await post('/api/settings', body(on)); toast(done(on)); await load(); };
  const settings = el('section', { className: 'settings' },
    switchRow('Ask me before saving', 'On: memories Claude saves wait in the Inbox until you approve them. Off: they are saved straight away.',
      data.inbox_on, set((on) => ({ inbox: on }), (on) => (on ? 'Memories Claude saves now wait in the Inbox' : 'Memories Claude saves now go straight in'))));
  if (s.on) settings.append(switchRow('Share session summaries with cloud apps',
    'On: a line or two on each recent Claude Code session is uploaded with your notes, so Claude Duet can say what was worked on. Off: only notes are uploaded.',
    s.share_summaries, set((on) => ({ share_summaries: on }), (on) => (on ? 'Session summaries will be uploaded at the next sync' : 'Session summaries will be taken out of the cloud copy at the next sync'))));
  if (!data.demo) {
    const path = el('input', { type: 'text', className: 'input', placeholder: 'Path to the export zip from claude.ai' });
    path.setAttribute('aria-label', 'Path to the claude.ai export');
    const go = el('button', { className: 'btn small', textContent: 'Import' });
    go.onclick = async () => {
      if (!path.value.trim()) return path.focus();
      go.disabled = true; go.textContent = 'Importing';
      try {
        const out = await post('/api/import', { path: path.value });
        toast(`${out.added} added, ${out.updated} updated, ${out.unchanged} unchanged. Search now finds them`);
        await load(); openSettings();
      } catch (err) { toast(err.message, true); }
      go.disabled = false; go.textContent = 'Import';             // load() leaves the page as it is when nothing changed
    };
    settings.append(el('div', { className: 'setting stack' }, el('span', { className: 'words' }, el('strong', { textContent: 'claude.ai conversations' }),
      el('small', { textContent: `${data.imported ? plural(data.imported, 'conversation', 'conversations') + ' imported.' : 'None imported yet.'} In claude.ai, open Settings, Privacy, Export data, then give the zip here. They are indexed on this computer only.` })),
      el('div', { className: 'inline' }, path, go)));
  }
  settings.append(el('p', { className: 'why last', textContent: data.nightly_at
    ? `Nightly read last ran ${ago(data.nightly_at)}: session summaries, memories from what you said and the check for notes that disagree.`
    : 'Session summaries, memories from what you said and the check for notes that disagree come from the nightly read. Run "hippocampus nightly" to start it.' }));
  openPanel(el('h2', { textContent: 'Settings' }), settings);
}
$('settings-open').onclick = openSettings;

/* ---------- sessions: a line or two on what each recent session did ---------- */
let sessionQuery = '', sessionProject = '';
let reading = null;                                        // the session being read: { id, at, words }, or null for the list
function renderSessions() {
  if (reading) return;                                     // a refresh leaves what is being read where it is
  const rows = data.summaries || [];
  const col = el('div', { className: 'col sessions' }, pageHead('Sessions',
    rows.length ? `What Claude worked on in the last 30 days, ${plural(rows.length, 'session', 'sessions')}. Written by the nightly read; click one to read it.`
      : 'A line or two on what each recent session did.'));
  if (!rows.length) {
    col.append(el('p', { className: 'empty', textContent: 'No summaries yet. Run "hippocampus nightly" (or schedule it) and each finished session gets a short summary here.' }));
    return sheet(col);
  }
  const find = el('input', { type: 'search', placeholder: 'Filter sessions', value: sessionQuery, className: 'input find' });
  find.setAttribute('aria-label', 'Filter sessions');
  const list = el('div'), projects = [...new Set(rows.map((r) => r.project).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  if (!projects.includes(sessionProject)) sessionProject = '';
  const pick = el('select', { className: 'input', onchange: () => { sessionProject = pick.value; draw(); } }, el('option', { value: '', textContent: 'All projects' }),
    ...projects.map((name) => el('option', { value: name, textContent: name, selected: name === sessionProject })));
  pick.setAttribute('aria-label', 'Project');
  const draw = () => {
    pick.classList.toggle('on', !!sessionProject);
    const q = sessionQuery.trim().toLowerCase();
    const shown = rows.filter((r) => (!sessionProject || r.project === sessionProject) && (!q || `${r.project} ${r.title} ${r.summary}`.toLowerCase().includes(q)));
    list.replaceChildren();
    let day = '';
    for (const r of shown) {
      if (r.date !== day) { day = r.date; list.append(el('h2', { className: 'day', textContent: r.date ? niceDate(r.date) : 'Undated' })); }
      const row = el('button', { className: 'session' },
        el('span', { className: 'top' }, el('strong', { textContent: r.title || 'Untitled session' }), r.project ? el('span', { className: 'chip', textContent: r.project }) : null),
        el('span', { className: 'sum', textContent: r.summary }));
      row.dataset.session = r.id; row.onclick = () => readSession(r.id);
      list.append(row);
    }
    if (!shown.length) list.append(el('p', { className: 'empty', textContent: 'No session matches.' }));
  };
  find.addEventListener('input', () => { sessionQuery = find.value; draw(); });
  col.append(el('div', { className: 'filters find-row' }, find, projects.length > 1 ? pick : ''), list);
  draw();
  sheet(col);
}
/* What was said, with code and tables left in their own shape. */
function spoken(text) {
  const box = el('div', { className: 'words' });
  text.split(/(^[ \t]*```[^\n]*\n[\s\S]*?(?:\n[ \t]*```|(?![\s\S]))|(?:^\|.*(?:\n|(?![\s\S])))+)/m).forEach((part, i) => {
    if (i % 2) box.append(el('pre', { textContent: part.replace(/^[ \t]*```.*\n/, '').replace(/\n?[ \t]*```$/, '').trimEnd() }));
    else if (part.trim()) box.append(prose(part));
  });
  return box;
}
function markIn(node, words) {                             // colours the searched words inside text that is already on the page
  const walk = document.createTreeWalker(node, NodeFilter.SHOW_TEXT), texts = [];
  while (walk.nextNode()) texts.push(walk.currentNode);
  for (const text of texts) { const parts = markWords(text.textContent, words); if (parts.length > 1) text.replaceWith(...parts); }
}
/* Read one session, from its start or around message number `at`. Pages of it are fetched as they are asked for. */
async function readSession(id, at = 0, words = []) {
  const mine = { id };
  let page;
  const fetchPage = async (from) => {
    const res = await ask(`/api/session?id=${encodeURIComponent(id)}&from=${from}`), out = await res.json();
    if (!res.ok) throw new Error(out.error || 'This session could not be read');
    return out;
  };
  try { page = await fetchPage(Math.max(0, at - 4)); }
  catch (err) { return toast(signedOut ? SIGNED_OUT : err.message, true); }
  if (innerWidth <= 860) closePanel();                     // there the panel would cover it; on a wide window the other finds stay beside it
  if (view !== 'sessions') setView('sessions');
  reading = mine;
  const said = el('div', { className: 'said' });
  const message = (m) => {
    const you = m.role === 'user', found = words.length && m.idx === at;
    const body = spoken(m.text), one = el('article', { className: (you ? 'you' : 'claude') + (found ? ' found' : '') },
      el('p', { className: 'who' }, el('strong', { textContent: you ? 'You' : 'Claude' }), m.ts ? el('time', { textContent: clock(m.ts) }) : null), body);
    one.dataset.idx = m.idx;
    if (found) markIn(body, words);
    else if (m.text.length > 2400) {
      body.classList.add('long');
      one.append(el('button', { className: 'link', textContent: 'Show all of it', onclick: (e) => { body.classList.remove('long'); e.target.remove(); } }));
    }
    return one;
  };
  let first = page.messages[0].idx, last = first - 1;
  const more = (label, go) => { const button = el('button', { className: 'btn', onclick: async () => {
    button.disabled = true;
    try { await go(); } catch (err) { toast(signedOut ? SIGNED_OUT : err.message, true); }
    button.disabled = false; place();
  } }); button.dataset.label = label; return button; };
  const add = (messages) => { said.append(...messages.filter((m) => m.idx > last).map(message)); last = Math.max(last, ...messages.map((m) => m.idx)); };
  const before = more('earlier', async () => {
    const got = (await fetchPage(Math.max(0, first - page.messages_a_page))).messages.filter((m) => m.idx < first);
    const box = $('sheet'), from = box.scrollHeight;
    said.prepend(...got.map(message)); first = got.length ? got[0].idx : 0;
    place(); box.scrollTop += box.scrollHeight - from;     // what was being read stays where it is
  });
  const after = more('later', async () => add((await fetchPage(last + 1)).messages));
  const place = () => {
    before.hidden = first <= 0; before.textContent = `Show earlier messages (${first})`;
    after.hidden = last >= page.total - 1; after.textContent = `Show later messages (${page.total - 1 - last})`;
  };
  add(page.messages); place();
  const back = el('button', { className: 'link back', textContent: '← All sessions', onclick: () => {
    setView('sessions'); const row = [...document.querySelectorAll('.session')].find((r) => r.dataset.session === id); if (row) { row.focus(); row.scrollIntoView({ block: 'center' }); } } });
  const title = el('h1', { textContent: page.title || 'Untitled session', tabIndex: -1 }), when = page.messages.find((m) => m.ts);
  const col = el('div', { className: 'col sessions reading' }, back, title,
    el('p', { className: 'note', textContent: [when && niceDate(when.ts.slice(0, 10)), page.project, plural(page.total, 'message', 'messages')].filter(Boolean).join(' · ') }),
    page.summary ? el('p', { className: 'sum', textContent: page.summary }) : null,
    el('p', { className: 'why', textContent: 'What was said then, which may no longer be true. Only the words are kept, not the files or commands.' }), before, said, after);
  sheet(col);
  $('sheet').scrollTop = 0;
  const target = words.length && said.querySelector('.found');
  if (target) target.scrollIntoView({ block: 'center' });
  title.focus({ preventScroll: true });
}
const clock = (ts) => { const d = new Date(ts); return isNaN(d) ? '' : d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }); };

/* ---------- skills: finding one that is there, and repeats that could become one ---------- */
let skillData = null, skillQuery = '', skillsFailed = '', skillsAgain = 0;
let skillPart = 'find', skillFrom = '', skillShow = '', skillSort = '', skillOpen = '';      // skillOpen: the one showing its full text
const skillGroups = new Set(['Favourites', 'Used lately', 'Yours']);                       // the groups that are open
async function loadSkills(redraw = false) {
  skillsFailed = '';
  let fresh = null;
  try { fresh = await (await ask('/api/skills')).json(); }
  catch (err) { skillsFailed = signedOut ? SIGNED_OUT : 'The skills could not be read. Is Hippocampus still running?'; }
  const same = fresh && skillData && JSON.stringify(fresh) === JSON.stringify(skillData);
  if (fresh && !same) skillData = fresh;                   // the rows on the page hold on to the old one until they are redrawn
  const n = skillData ? skillData.suggested : 0;
  $('tab-skills').replaceChildren('Skills', n ? el('span', { className: 'n', textContent: String(n) }) : '');
  clearTimeout(skillsAgain);
  if (fresh && fresh.counted === false && view === 'skills') skillsAgain = setTimeout(() => { if (view === 'skills') loadSkills(); }, 4000);
  if (view === 'skills' && !same && (redraw || !document.querySelector('.draft'))) renderSkills();       // never under a draft being written
}
/* the same rules as search() in skills.py, so the app and Claude find the same ones */
const FILLER = new Set('a an and any are can could do does for from have how i in is it me my of on or skill skills some that the there this to use want what which with you'.split(' '));
const wordsOf = (text) => String(text || '').toLowerCase().match(/[\p{L}\p{N}]+/gu) || [];
function rootOf(word) {
  if (word.length > 4 && word.endsWith('ies')) return word.slice(0, -3);
  for (const end of ['ing', 'ed']) {
    if (word.endsWith(end) && word.length - end.length >= 3) {
      const cut = word.slice(0, -end.length), last = cut.at(-1);
      return cut.length > 3 && last === cut.at(-2) && !'ls'.includes(last) ? cut.slice(0, -1) : cut;
    }
  }
  return word.length > 3 && word.endsWith('s') && !word.endsWith('ss') ? word.slice(0, -1) : word;
}
function wantedWords(text) {
  const asked = wordsOf(text), kept = asked.filter((w) => !FILLER.has(w)).map(rootOf);
  return kept.length ? [...new Set(kept)] : asked;
}
function searchSkills(skills, text) {
  const wanted = wantedWords(text);
  if (!wanted.length) return [skills, true];
  const scored = [];
  for (const skill of skills) {
    const name = wordsOf(skill.name), about = wordsOf(skill.description), early = about.slice(0, 20), joined = name.join('');
    const origin = wordsOf(`${skill.plugin} ${skill.project || ''} ${skill.source}`), starts = (list, w) => list.some((x) => x.startsWith(w));
    let hits = 0, score = 0;
    for (const w of wanted) {
      const points = name.includes(w) ? 12 : starts(name, w) ? 8 : w.length > 2 && joined.includes(w) ? 5 : starts(origin, w) ? 4 : starts(early, w) ? 3 : starts(about, w) ? 2 : 0;
      if (points) hits += 1;
      score += points;
    }
    if (hits) scored.push([hits, score, skill]);
  }
  const whole = scored.filter(([hits]) => hits === wanted.length), most = Math.max(0, ...scored.map(([hits]) => hits));
  const best = (whole.length ? whole : scored.filter(([hits]) => hits === most)).sort((a, b) => b[1] - a[1] || b[2].enabled - a[2].enabled
    || (b[2].count || 0) - (a[2].count || 0) || (a[2].command < b[2].command ? -1 : a[2].command > b[2].command ? 1 : 0));
  return [(whole.length ? best : best.slice(0, 8)).map(([, , skill]) => skill), whole.length > 0];
}
const SKILL_FROM = [['yours', 'Yours'], ['project', 'Projects'], ['account', 'Claude account'], ['plugin', 'Plugins'], ['connector', 'Connectors'], ['built in', 'Claude Code']];
const skillKind = (s) => (s.source === 'account plugin' ? 'plugin' : s.source);
function skillOrigin(s) {
  return { yours: 'Yours', account: 'Your Claude account', 'built in': 'Comes with Claude Code', project: `Only in the project ${s.project}`,
    connector: `Connector: ${s.plugin}` }[s.source] || `Plugin: ${s.plugin}`;
}
const skillGroup = (s) => ({ yours: 'Yours', account: 'Your Claude account', 'built in': 'Comes with Claude Code', project: `Project: ${s.project}` }[s.source] || skillOrigin(s));
const skillKey = (s) => `${s.source} ${s.project || ''} ${s.command}`;
const skillCall = (s) => (s.typed ? '/' + s.command : s.name);
/* the words that were searched for, in colour; a short form of a word colours the whole word */
function markWords(text, wanted) {
  if (!wanted.length) return [text];
  return text.split(/([\p{L}\p{N}]+)/u).map((part, i) => (i % 2 && wanted.some((w) => part.toLowerCase().startsWith(w)) ? el('mark', { textContent: part }) : part));
}
function skillRequest(p) {
  return `Use /skill-creator to make a skill for this request I keep making: "${p.name}". ${p.description}\n\nHow I have asked for it (${p.count} sessions):\n`
    + p.examples.filter(Boolean).map((x) => `- ${x}`).join('\n');
}
/* A SKILL.md to start from: the front matter and the shape filled in from what the nightly read knows. It does not know the
   steps, so those lines are left for the user, or for Claude. */
function skillDraft(p, taken = []) {
  const plain = (text) => String(text || '').replace(/\s+/g, ' ').replace(/"/g, "'").trim();
  let name = plain(p.name).toLowerCase().replace(/['’]/g, '').split(/[^a-z0-9]+/).filter((w) => w && !FILLER.has(w)).slice(0, 5).join('-').slice(0, 60).replace(/-+$/, '') || 'my-skill';
  if (taken.includes(name)) name += '-2';
  const about = plain(p.description).replace(/([^.!?])$/, '$1.'), asked = [...new Set(p.examples.map(plain).filter(Boolean))].slice(0, 5);
  const description = `${about} Use when asked to ${plain(p.name).replace(/[.!?]+$/, '').replace(/^[A-Z](?=[a-z])/, (c) => c.toLowerCase())}.`.trim().slice(0, 900);
  return `---\nname: ${name}\ndescription: "${description}"\n---\n\n# ${plain(p.name)}\n\n${about ? about + '\n\n' : ''}`
    + (asked.length ? `## How it has been asked for\n\n${asked.map((x) => `- ${x}`).join('\n')}\n\n` : '')
    + '## Steps\n\n1. (what to read or look up first)\n2. (what to do with it)\n3. (what the result looks like, and where it goes)\n\n## Before saying it is done\n\n- (how to check the result)\n';
}
/* the button that was pressed says so itself; the message at the foot says what to do next */
function confirmCopy(button) {
  if (!button || !button.isConnected) return;
  clearTimeout(button.copyTimer);
  if (!button.classList.contains('copied')) { button.copyLabel = button.textContent; button.style.minWidth = `${button.offsetWidth}px`; }
  button.textContent = 'Copied'; button.classList.remove('copied'); void button.offsetWidth; button.classList.add('copied');
  button.copyTimer = setTimeout(() => { button.textContent = button.copyLabel; button.classList.remove('copied'); button.style.minWidth = ''; }, 1600);
}
async function copyText(text, done, button) {
  try { await navigator.clipboard.writeText(text); toast(done); confirmCopy(button); } catch (err) { toast('Could not copy. Select the text and copy it instead', true); }
}
function renderSkills() {
  if (!skillData) return sheet(el('div', { className: 'col skills' }, pageHead('Skills'), el('p', { className: 'empty', textContent: skillsFailed || 'Loading…' })));
  const d = skillData, find = skillPart === 'find';
  // a redraw while someone types keeps the box, the cursor and the row they were on
  const at = document.activeElement, wasFind = at && at.classList && at.classList.contains('skill-find') ? [at.selectionStart, at.selectionEnd] : null;
  const wasRow = at && at.dataset && at.dataset.skill;
  const part = (key, label, count) => {
    const button = el('button', { onclick: () => { skillPart = key; renderSkills(); const again = document.querySelector(`.skills .parts [data-part="${key}"]`); if (again) again.focus(); } },
      label, el('span', { className: 'num', textContent: String(count) }));
    button.dataset.part = key; button.setAttribute('aria-pressed', String(skillPart === key)); return button;
  };
  const parts = el('div', { className: 'kinds', role: 'group' }, part('find', 'Find a skill', d.installed.length),
    part('repeats', 'Suggested', d.suggested));
  parts.setAttribute('aria-label', 'What to show');
  const col = el('div', { className: 'col skills' }, pageHead('Skills', find
    ? 'Everything Claude can do for you by name: your own skills and commands, and those from projects, plugins, connectors and Claude Code.'
    : 'Things you keep asking for, ready to become a command.'),
    el('div', { className: 'filters parts' }, parts));
  if (find) findSkills(d, col); else suggestSkills(d, col);
  sheet(col);
  const box = document.querySelector('.skill-find');
  if (wasFind && box) { box.focus({ preventScroll: true }); box.setSelectionRange(...wasFind); }
  else if (wasRow) { const row = [...document.querySelectorAll('.skill-row')].find((r) => r.dataset.skill === wasRow); if (row) row.focus({ preventScroll: true }); }
}
function skillRow(s, wanted = [], where = '', inGroup = false) {     // where: the group, since a skill used lately is in two
  const key = where + skillKey(s), open = skillOpen === key;
  const used = s.count ? `Used ${s.count === 1 ? 'once' : s.count + ' times'}` : '', known = skillData.counted !== false;
  const about = skillShow === 'never' ? s.helps : s.description;
  const head = el('button', { className: 'skill-row', type: 'button' },
    el('span', { className: 'top' }, el('span', { className: 't' }, ...markWords(skillCall(s), wanted)), s.enabled ? null : el('span', { className: 'flag', textContent: 'off' })),
    el('span', { className: 'd' }, ...(about ? markWords(about, wanted) : ['No description'])),
    el('span', { className: 'from' }, s.alike.length && skillShow !== 'alike' ? el('span', { textContent: 'has a look-alike' }) : null, inGroup ? null : el('span', { textContent: skillOrigin(s) }), !used ? (known && skillShow !== 'never' ? el('span', { textContent: 'not used yet' }) : null) : el('span', { className: 'used', textContent: `${used}${s.last ? ', last ' + niceDate(s.last.slice(0, 10)) : ''}` })));
  head.dataset.skill = key; head.setAttribute('aria-expanded', String(open));
  const star = el('button', { className: 'star', type: 'button', title: s.favourite ? 'Remove from favourites' : 'Keep at the top' },
    svg('svg', { viewBox: '0 0 24 24', width: 17, height: 17, 'aria-hidden': 'true' }, svg('path', { d: 'M12 3.6l2.6 5.3 5.8.8-4.2 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z' })));
  star.setAttribute('aria-label', `Favourite ${s.name}`); star.setAttribute('aria-pressed', String(s.favourite));
  star.onclick = async () => {
    try { await post('/api/favourite', { key: s.key, on: !s.favourite }); } catch (err) { return toast(err.message, true); }
    s.favourite = !s.favourite; toast(s.favourite ? `${s.name} is kept at the top` : `${s.name} is no longer a favourite`);
    renderSkills();
    const again = [...document.querySelectorAll('.star')].find((x) => x.getAttribute('aria-label') === `Favourite ${s.name}`); if (again) again.focus({ preventScroll: true });
  };
  const box = el('div', { className: 'skill', role: 'listitem' }, head, star);
  const fill = () => {
    if (box.classList.toggle('open', skillOpen === key) && box.children.length < 3) {
      const words = `Use the ${s.name} skill${s.source === 'connector' ? ` from ${s.plugin}` : ''} to `;
      box.append(el('div', { className: 'more' },
        el('p', { className: 'note', textContent: !s.enabled ? 'Its plugin is turned off. Turn it on with /plugin in Claude Code.'
          : s.typed ? `Type /${s.command} in Claude Code${s.project ? `, inside ${s.project}` : ''}, or ask for it in words.` : 'This one cannot be typed as a command. Ask Claude for it in words.' }),
        ...s.alike.map((a) => { const other = skillData.installed.find((x) => x.key === a.key);
          return other ? el('p', { className: 'note' }, a.same_name ? 'Same name as ' : 'May do the same job as ',
            el('button', { className: 'link', textContent: skillCall(other), onclick: () => { skillShow = 'alike'; skillFrom = skillQuery = skillOpen = ''; renderSkills(); } }),
            ` (${skillOrigin(other)}${other.count ? `, used ${other.count === 1 ? 'once' : other.count + ' times'}` : ''}), judging by ${a.same_name ? 'the name' : 'the words that describe them'}.`) : null; }),
        s.path ? el('p', { className: 'where', textContent: s.path }) : null,
        el('div', { className: 'row' },
          s.typed ? el('button', { className: 'btn small go', textContent: `Copy /${s.command}`, onclick: (e) => copyText('/' + s.command, `Copied /${s.command}`, e.currentTarget) }) : null,
          el('button', { className: 'btn small' + (s.typed ? '' : ' go'), textContent: 'Copy a request', title: words + '…', onclick: (e) => copyText(words, 'Copied. Paste it into Claude and finish the sentence', e.currentTarget) }))));
    }
    head.setAttribute('aria-expanded', String(skillOpen === key));
  };
  head.onclick = () => {
    skillOpen = skillOpen === key ? '' : key;
    for (const other of document.querySelectorAll('.skill')) if (other.refill) other.refill();
  };
  box.refill = fill; fill();
  return box;
}
function findSkills(d, col) {
  const box = el('input', { type: 'search', placeholder: 'What do you want to do?', value: skillQuery, className: 'skill-find', autocomplete: 'off', spellcheck: false });
  box.setAttribute('aria-label', 'Search skills'); box.setAttribute('enterkeyhint', 'search');
  const menus = el('div', { className: 'menus' }), tally = el('p', { className: 'tally' }), list = el('div', { className: 'skill-results' });
  tally.setAttribute('role', 'status');
  const menu = (label, options, current, change) => {
    const pick = el('select', { className: 'input', onchange: () => { change(pick.value); draw(); } },
      ...options.map(([val, text]) => el('option', { value: val, textContent: text, selected: val === current })));
    pick.setAttribute('aria-label', label); pick.classList.toggle('on', !!current);
    return el('label', {}, el('span', { textContent: label }), pick);
  };
  const rows = (skills, wanted, where, inGroup) => el('div', { className: 'skill-list', role: 'list' }, ...skills.map((s) => skillRow(s, wanted, where, inGroup)));
  const byName = (a, b) => b.favourite - a.favourite || (a.name.toLowerCase() < b.name.toLowerCase() ? -1 : 1);
  const group = (name, skills) => {
    const what = el('details', { className: 'skill-group', open: skillGroups.has(name) }, el('summary', {}, el('strong', { textContent: name }), el('span', { className: 'num', textContent: String(skills.length) }),
      el('span', { className: 'names', textContent: skills.slice(0, 12).map((s) => s.name).join(', ') })));
    const fill = () => { if (what.open && what.children.length < 2) what.append(rows(skills, [], { 'Used lately': 'lately ', Favourites: 'favourite ' }[name] || '', !['Used lately', 'Favourites'].includes(name))); };
    what.addEventListener('toggle', () => { if (what.open) skillGroups.add(name); else skillGroups.delete(name); fill(); });
    fill(); return what;
  };
  const draw = () => {
    const wanted = wantedWords(skillQuery), from = d.installed.filter((s) => !skillFrom || skillKind(s) === skillFrom);
    const SHOW = [['', 'All'], ['favourite', 'Favourites', (s) => s.favourite], ['used', 'Used', (s) => s.count], ['never', 'Not used yet', (s) => !s.count], ['alike', 'Look-alikes', (s) => s.alike.length]];
    const showing = SHOW.find(([key]) => key === skillShow), pool = showing[2] ? from.filter(showing[2]) : from;
    const [found, whole] = searchSkills(pool, skillQuery);
    const kinds = SKILL_FROM.map(([key, label]) => [key, label, d.installed.filter((s) => skillKind(s) === key).length]).filter(([, , count]) => count);
    const keep = menus.contains(document.activeElement) ? document.activeElement.getAttribute('aria-label') : '';
    menus.replaceChildren(menu('From', [['', `Everywhere (${d.installed.length})`], ...kinds.map(([key, label, count]) => [key, `${label} (${count})`])], skillFrom, (val) => { skillFrom = val; }),
      menu('Show', SHOW.filter(([key, , test]) => !key || key === skillShow || (from.some(test) && (d.counted !== false || !['used', 'never'].includes(key)))).map(([key, label, test]) => [key, test ? `${label} (${from.filter(test).length})` : label]), skillShow, (val) => { skillShow = val; }),
      wanted.length ? '' : menu('Sort by', [['', 'Where it comes from'], ['used', 'Most used'], ['last', 'Last used'], ['name', 'Name, A to Z']], skillSort, (val) => { skillSort = val; }));
    if (keep) { const again = menus.querySelector(`select[aria-label="${keep}"]`); if (again) again.focus(); }
    const parts = [], jump = (count, words, show) => (count ? el('button', { className: 'link', textContent: `${count} ${words}`.trim(), onclick: () => { skillShow = show; skillFrom = ''; draw(); } }) : `${count} ${words}`.trim());
    if (skillShow === 'alike' && !wanted.length) {
      const seen = new Set(); let pairs = 0;
      for (const s of pool) for (const a of s.alike) {
        const other = d.installed.find((x) => x.key === a.key), pair = [s.key, a.key].sort().join(' ');
        if (!other || seen.has(pair)) continue;
        seen.add(pair); pairs += 1;
        parts.push(el('p', { className: 'pair-why', textContent: a.same_name ? 'The same name in two places' : 'Described in much the same words' }), rows([s, other], [], `pair${pairs} `));
      }
      tally.textContent = pairs ? `${plural(pairs, 'pair', 'pairs')} that may do the same job. Only their names and descriptions were compared, so open both before dropping one.` : '';
      if (!pairs) parts.push(el('p', { className: 'empty', textContent: 'No two skills look alike.' }));
    } else if (wanted.length) {
      tally.textContent = !found.length ? '' : whole ? `${plural(found.length, 'skill', 'skills')}, best match first` : 'No skill has all of those words. The closest:';
      parts.push(found.length ? rows(found, wanted) : el('p', { className: 'empty', textContent: `No skill matches${skillFrom ? ' there. Look everywhere, or try' : '. Try'} other words for the same thing: "chart" for "graph", "email" for "message".` }));
    } else if (skillSort || skillFrom || skillShow) {
      const order = { used: (a, b) => b.favourite - a.favourite || b.count - a.count || byName(a, b), last: (a, b) => b.favourite - a.favourite || (b.last > a.last ? 1 : b.last < a.last ? -1 : byName(a, b)) }[skillSort] || byName;
      tally.textContent = plural(pool.length, 'skill', 'skills') + (skillShow === 'never' ? ' with no use in the chats on this computer. Claude Code deletes old chats, so one you used long ago can be here. Each line says when it helps, in its own words.' : '');
      parts.push(pool.length ? rows([...pool].sort(order), []) : el('p', { className: 'empty', textContent: 'None of these. Look everywhere, or show all.' }));
    } else {
      const liked = pool.filter((s) => s.favourite).sort(byName), lately = pool.filter((s) => s.count && s.last && !s.favourite).sort((a, b) => (b.last > a.last ? 1 : -1)).slice(0, 5), groups = new Map();
      for (const s of pool) groups.set(skillGroup(s), [...(groups.get(skillGroup(s)) || []), s]);
      const rank = (s) => SKILL_FROM.findIndex(([key]) => key === skillKind(s));
      const used = pool.filter((s) => s.count).length, alike = pool.filter((s) => s.alike.length).length;
      if (d.counted === false) tally.textContent = `You have ${plural(pool.length, 'skill', 'skills')}. Reading past sessions for built-in and connector skills, and for how often each was used…`;
      else tally.replaceChildren(el('span', {}, `You have ${plural(pool.length, 'skill', 'skills')} and use `, jump(used, '', 'used'), '. ', jump(pool.length - used, 'not used yet', 'never'), '.', ...(alike ? [' ', jump(alike, 'look alike', 'alike'), '.'] : [])));
      if (liked.length) parts.push(group('Favourites', liked));
      if (lately.length) parts.push(group('Used lately', lately));
      for (const [name, skills] of [...groups].sort((a, b) => rank(a[1][0]) - rank(b[1][0]) || (a[0].toLowerCase() < b[0].toLowerCase() ? -1 : 1))) parts.push(group(name, skills.sort(byName)));
      if (!pool.length) parts.push(el('p', { className: 'empty', textContent: 'Claude Code has no skills on this computer yet.' }));
    }
    tally.hidden = !tally.textContent;
    // plugins from the marketplaces that would add one
    const addable = d.available.filter((a) => !a.installed), extra = wanted.length && !skillFrom ? searchSkills(addable.map((a) => ({ ...a, plugin: a.category, source: '', command: a.name, enabled: true })), skillQuery) : [[], false];
    if (wanted.length && !skillFrom && extra[1]) {
      parts.push(el('h3', { textContent: `Plugins you could add (${extra[0].length})` }), el('div', { className: 'skill-list' }, ...extra[0].slice(0, 20).map((a) => el('div', { className: 'skill plain' },
        el('div', { className: 'top' }, el('span', { className: 't' }, ...markWords(a.name, wanted)), el('button', { className: 'link', textContent: 'Copy install command', title: a.install, onclick: (e) => copyText(a.install, `Copied ${a.install}. Paste it into Claude Code`, e.currentTarget) })),
        el('span', { className: 'd' }, ...markWords(a.description, wanted))))));
    } else if (!wanted.length && addable.length) parts.push(el('p', { className: 'note', textContent: `A search also looks through ${plural(addable.length, 'plugin', 'plugins')} you could add from your marketplaces.` }));
    list.replaceChildren(...parts);
  };
  box.addEventListener('input', () => { skillQuery = box.value; skillOpen = ''; draw(); });
  // down from the box into the results, up and down between them, up from the first one back to the box
  const steps = () => [...list.querySelectorAll('.skill-row, .skill-group > summary')].filter((n) => !n.closest('details:not([open])') || n.tagName === 'SUMMARY');
  box.addEventListener('keydown', (e) => { if (e.key === 'ArrowDown') { const first = steps()[0]; if (first) { e.preventDefault(); first.focus(); } } });
  list.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const all = steps(), i = all.indexOf(document.activeElement);
    if (i < 0) return;
    e.preventDefault();
    const next = all[i + (e.key === 'ArrowDown' ? 1 : -1)];
    if (next) next.focus(); else if (e.key === 'ArrowUp') box.focus();
  });
  col.append(box, el('div', { className: 'filters' }, menus), tally, list);
  draw();
}
function suggestSkills(d, col) {
  const setStatus = async (p, status, done) => {
    try { await post('/api/pattern', { id: p.id, status }); toast(done); await loadSkills(true); } catch (err) { toast(err.message, true); }
  };
  const showDraft = (p, button) => {
    const card = button.closest('.card'), old = card.querySelector('.draft');
    if (old) { old.remove(); button.textContent = 'Draft the skill'; return; }
    button.textContent = 'Hide the draft';
    const text = skillDraft(p, d.installed.map((s) => s.name)), name = (text.match(/^name: (.*)$/m) || [])[1];
    const area = el('textarea', { value: text, spellcheck: false }); area.setAttribute('aria-label', `Draft of ${name}`);
    card.append(el('div', { className: 'draft' }, el('p', { className: 'note', textContent: 'A start, not a finished skill: the lines in brackets are the steps, which only you or Claude know. Nothing is saved until you do it.' }), area,
      el('div', { className: 'row' }, el('button', { className: 'btn small go', textContent: 'Copy the draft', onclick: (e) => copyText(area.value, 'Copied the draft', e.currentTarget) }),
        el('button', { className: 'btn small', textContent: 'Copy it for Claude to finish', onclick: (e) => copyText(`Finish this skill draft with me: ask me what you need to know about the steps, fill them in, then save it as ~/.claude/skills/${name}/SKILL.md\n\n${area.value}`, 'Copied. Paste it into Claude Code', e.currentTarget) }),
        el('span', { className: 'where', textContent: `Goes in ~/.claude/skills/${name}/SKILL.md` }))));
    area.focus({ preventScroll: true }); area.setSelectionRange(0, 0);
  };
  const repeatCard = (p) => {
    const buttons = p.status === 'open'
      ? [el('button', { className: 'btn go', textContent: 'Draft the skill', onclick: (e) => showDraft(p, e.target) }),
         el('button', { className: 'btn', textContent: 'Copy request for Claude', title: 'Asks Claude to make the whole skill, steps included', onclick: (e) => copyText(skillRequest(p), 'Copied. Paste it into Claude Code to make the skill', e.currentTarget) }),
         el('button', { className: 'btn', textContent: 'I made it', onclick: () => setStatus(p, 'skill', `Marked ${p.name} as made`) }),
         el('button', { className: 'btn', textContent: 'Not useful', onclick: () => setStatus(p, 'dismissed', `Dismissed ${p.name}. Reopen it below any time`) })]
      : [el('button', { className: 'btn', textContent: 'Reopen', onclick: () => setStatus(p, 'open', `Reopened ${p.name}`) })];
    const ul = el('ul', { className: 'asks' });
    for (const x of p.examples.filter((text) => text && text.trim() !== (p.description || '').trim()).slice(0, 3)) ul.append(el('li', { textContent: x }));
    return el('div', { className: 'card' },
      el('div', { className: 'card-head' }, el('h2', { textContent: p.name }),
        el('span', { className: 'chip', textContent: `${p.count} sessions` }),
        el('span', { className: 'meta', textContent: p.last ? `Last ${niceDate(p.last.slice(0, 10))}` : '' })),
      p.description ? el('p', { className: 'why', textContent: p.description }) : null, ul.children.length ? ul : null,
      el('div', { className: 'row' }, ...buttons));
  };
  const open = d.patterns.filter((p) => p.status === 'open');
  const suggest = open.filter((p) => p.level === 'suggest'), notice = open.filter((p) => p.level === 'notice');
  const closed = d.patterns.filter((p) => p.status !== 'open');
  col.append(el('h2', { className: 'part', textContent: `Suggested skills (${suggest.length})` }));
  if (!suggest.length) col.append(el('p', { className: 'empty', textContent: d.last_scan ? `Nothing has come up in ${d.suggest} sessions yet.`
    : 'Requests you keep making will show up here, with a button that turns one into a skill. The nightly read finds them; start it once with: hippocampus nightly' }));
  for (const p of suggest) col.append(repeatCard(p));
  if (notice.length) {
    col.append(el('h2', { className: 'part', textContent: `Repeats to watch (${notice.length})` }));
    const list = el('div', { className: 'skill-list repeats' });
    for (const p of notice) list.append(el('div', { className: 'skill plain' },
      el('div', { className: 'top' }, el('span', { className: 't', textContent: p.name }), el('span', { className: 'from', textContent: `${p.count} sessions${p.last ? ', last ' + niceDate(p.last.slice(0, 10)) : ''}` })),
      p.description ? el('span', { className: 'd', textContent: p.description }) : null,
      el('div', { className: 'row' }, el('button', { className: 'link', textContent: 'Copy request for Claude', onclick: (e) => copyText(skillRequest(p), 'Copied. Paste it into Claude Code to make the skill', e.currentTarget) }),
        el('button', { className: 'link', textContent: 'I made it', onclick: () => setStatus(p, 'skill', `Marked ${p.name} as made`) }),
        el('button', { className: 'link', textContent: 'Not useful', onclick: () => setStatus(p, 'dismissed', `Dismissed ${p.name}. Reopen it below any time`) }))));
    col.append(list);
  }
  if (closed.length) {
    const box = el('details', { className: 'closed' }, el('summary', { textContent: `Made or dismissed (${closed.length})` }));
    for (const p of closed) box.append(repeatCard(p));
    col.append(box);
  }
  col.append(el('details', { className: 'closed' }, el('summary', { textContent: 'How this works' }), el('p', { className: 'note',
    textContent: `A request you make in ${d.notice} sessions is listed as a repeat; at ${d.suggest} it is suggested as a skill. Each session counts once. The nightly read sorts new sessions${d.last_scan ? `, last ${ago(d.last_scan)} (${d.seen} so far)` : '; it has not run yet'}.` })));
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
  const changed = name !== view;
  view = name;
  for (const button of document.querySelectorAll('.views button')) button.setAttribute('aria-selected', String(button.dataset.view === name));
  const tab = document.querySelector('.views [aria-selected="true"]');
  if (phone.matches && tab) strip.scrollTo({ left: tab.offsetLeft - (strip.clientWidth - tab.offsetWidth) / 2, behavior: reduced ? 'auto' : 'smooth' });
  const onStage = STAGE_VIEWS.includes(name), empty = onStage && !!data && !nodes.length;
  $('sheet').hidden = onStage && !empty;
  document.body.classList.toggle('nothing-yet', empty);
  if (empty) renderWelcome();
  $('sheet').classList.toggle('beside-legend', name === 'list');
  $('legend').hidden = name !== 'brain' && name !== 'list';
  $('hint').textContent = HINTS[name] || '';
  canvas.style.pointerEvents = onStage ? 'auto' : 'none';
  hover = null;
  if (onStage) {
    cam.tZoom = cam.tStretch = 1; cam.tPanX = cam.tPanY = 0;
    cam.tRotX = name === 'brain' ? 0.1 : 0;
    cam.tRotY = name === 'brain' ? Math.PI : 0;
    if (name === 'brain') { userTurned = false; swayFrom = performance.now(); }
  }
  if (name === 'list') renderList();
  if (name === 'inbox') renderInbox();
  if (name === 'health') renderHealth();
  if (name === 'insights') renderInsights();
  if (name === 'skills') {
    renderSkills(); loadSkills();
    const box = document.querySelector('.skill-find');     // ready to type in, except where that would bring up a phone's keyboard
    if (changed && box && matchMedia('(pointer: fine)').matches) box.focus({ preventScroll: true });
  }
  reading = null;
  if (name === 'sessions') renderSessions();
  $('tab-inbox').hidden = !showInbox();                    // emptied while it was open: the tab goes once the page is left
  if (changed) $('sheet').scrollTop = 0;                   // a page opens at its top, not where the last one was left
  renderLegend();
}
for (const button of document.querySelectorAll('.views button')) button.onclick = () => setView(button.dataset.view);
// on a phone the two sets of views and the tour are one strip that slides sideways, so the bar takes two rows and not four
const phone = matchMedia('(max-width: 700px)'), [strip, upkeep] = document.querySelectorAll('.views');
function oneStrip() {
  if (phone.matches) strip.append($('tab-skills'), $('tab-inbox'), $('tab-health'), $('tour-open'), $('settings-open'));
  else { upkeep.append($('tab-skills'), $('tab-inbox'), $('tab-health')); upkeep.after($('tour-open'), $('settings-open')); }
}
phone.addEventListener('change', oneStrip); oneStrip();
// a dot at the strip's right edge while a number (Skills, Inbox, Health) waits out of sight there
function markWaiting() {
  const edge = strip.getBoundingClientRect().right - 24;    // the last bit is faded out
  bar.classList.toggle('waiting', phone.matches && [...strip.querySelectorAll('.n')].some((n) => n.offsetParent && n.getBoundingClientRect().left > edge));
}
strip.addEventListener('scroll', markWaiting, { passive: true }); window.addEventListener('resize', markWaiting);
new MutationObserver(markWaiting).observe(strip, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden'] });

const TIP = $('q-tip').textContent, SEARCHED = 'Past sessions were searched too. Click one to read it';
$('q').addEventListener('input', () => {
  $('q-tip').textContent = TIP;
  const was = query; query = $('q').value.trim();
  if (query && !was) { sortBefore = [sortKey, sortDir]; sortKey = 'match'; sortDir = -1; }             // searching: best match first
  if (!query && was && sortKey === 'match') { [sortKey, sortDir] = sortBefore || ['title', 1]; }       // cleared: back to the order before
  applyFilters();
});
$('q').addEventListener('keydown', async (e) => {
  if (e.key !== 'Enter' || !query) return;
  try {
    const found = await (await ask('/api/search?q=' + encodeURIComponent(query))).json();
    const parts = [el('h2', { textContent: `Search: ${query}` })];
    const mems = found.memories.map((h) => byName.get(h.name) || nodes.find((n) => n.m.stem === h.name)).filter(Boolean);
    if (view !== 'list') parts.push(...related('Memories', mems.sort(bestFirst)));                    // the List already shows them, in this same order
    parts.push(found.sessions.length ? el('h3', { className: 'sub', textContent: 'Past sessions' }) : el('p', { className: 'facts', textContent: `No past session mentions "${query}".` }));
    const words = wantedWords(query);
    for (const hit of found.sessions) {
      parts.push(el('button', { className: 'hit', title: 'Read this session from here', onclick: () => readSession(hit.ref, hit.idx, words) },
        el('div', { className: 'when', textContent: `${hit.ts ? niceDate(hit.ts.slice(0, 10)) : 'Undated'}, ${hit.role === 'user' ? 'you' : 'Claude'}${hit.title ? ', in "' + hit.title + '"' : ''}${hit.project === 'claude.ai' ? ' (claude.ai)' : ''}` }),
        hit.summary ? el('div', { className: 'about', textContent: hit.summary }) : null,
        el('div', { className: 'snip' }, ...hit.snippet.replace(/\s+/g, ' ').split(/\x02([^\x03]*)\x03/)       // the matched words arrive marked
          .map((part, i) => (i % 2 ? el('mark', { textContent: part }) : part)))));
    }
    selected = null; openPanel(...parts);
    $('q-tip').textContent = SEARCHED;
  } catch (err) { toast(signedOut ? SIGNED_OUT : 'Search failed. Is Hippocampus still running?', true); }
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
  if (e.key === '/') { e.preventDefault(); (view === 'skills' && document.querySelector('.skill-find') || $('q')).focus(); }
  if (e.key === 'n') { e.preventDefault(); newMemory(); }
  const quick = { 1: 'brain', 2: 'timeline', 3: 'list', 4: 'insights', 5: 'sessions' }[e.key];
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
    el('p', { textContent: stop ? stop.text : `${count[0].toUpperCase() + count.slice(1)}, read from ${data.memory_dir}. ${data.sync?.on ? 'Remote mode is on: a copy of your notes is uploaded to your own Cloudflare account.' : 'Nothing is sent by default.'} A short tour shows the ways to look at them.` }),
    el('div', { className: 'row' },
      stop ? el('span', { className: 'step', textContent: `${step} of ${TOUR.length}` }) : null,
      stop ? button('Back', step - 1, false) : button('Skip', -1, false),
      stop ? button(step === TOUR.length ? 'Done' : 'Next', step === TOUR.length ? -1 : step + 1, true) : button('Start the tour', 1, true)));
  box.hidden = false;
  box.querySelector('.go').focus();
}
$('tour-open').onclick = () => showTour(nodes.length ? 0 : -1);

let stateSeen = '';
async function load(quiet = false) {
  let fresh;
  try { fresh = await (await ask('/api/state')).json(); }
  catch (err) { return quiet || signedOut ? null : toast('Hippocampus is not running. Start it again with: hippocampus ui', true); }
  // nothing changed since the last look (the time of the check aside): leave the page as it is, where it is
  const sign = JSON.stringify(fresh, (key, value) => (key === 'checked' ? undefined : value));
  if (data && sign === stateSeen) return;
  if (quiet && data && (editing || inboxEdited() || /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName))) return;   // never redraw under someone typing
  stateSeen = sign; data = fresh;
  const at = $('sheet').scrollTop;
  const was = selected;
  build();
  keepPanel(was);
  renderFolders();
  $('demo').hidden = !data.demo;
  const r = data.review, issues = needsYou(r, data.sync || {});   // the same count the Health page opens with
  $('tab-inbox').replaceChildren('Inbox', data.inbox.length ? el('span', { className: 'n', textContent: String(data.inbox.length) }) : '');
  $('tab-inbox').hidden = !showInbox();
  issueCount = issues;
  $('tab-health').replaceChildren('Health', issues ? el('span', { className: 'n', textContent: String(issues) }) : '');
  loadSkills();
  setViewQuiet();
  $('tour-open').hidden = !nodes.length;
  if (!tourOffered && nodes.length && !tourSeen()) showTour(0);
  tourOffered = true;
  $('sheet').scrollTop = at;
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
// with no memories yet, the Brain and the Timeline say how to get the first ones
function renderWelcome() {
  const way = (lead, rest) => el('li', {}, el('strong', { textContent: lead }), ' ' + rest);
  const kind = (name, what) => [el('dt', { textContent: name }), el('dd', { textContent: what })];
  sheet(el('div', { className: 'col welcome' }, el('h1', { textContent: 'Nothing remembered here yet' }),
    el('p', { className: 'note', textContent: `Hippocampus is looking in ${data.memory_dir}, and it is empty. Claude writes memories there as you work. Four ways to get the first ones:` }),
    el('ol', {},
      way('Ask Claude to remember something.', 'In any Claude Code session, say "remember that I prefer short answers". It saves a memory, and the memory shows up here.'),
      way('Capture a session.', 'When a session is ending, say "capture this session". Claude saves what is worth keeping from it.'),
      way('Look around with made-up data.', 'Run "hippocampus demo" in a terminal to see every view filled in.'),
      el('li', {}, el('strong', { textContent: 'Bring over what Claude\'s chat app knows.' }),
        ' What the Claude desktop or web app remembers about you is kept by Claude, not in this folder. Paste this into a chat there and it is saved here, one memory per topic: ',
        el('button', { className: 'btn small', textContent: 'Copy the request', onclick: (e) => copyText(FIRST_MEMORIES, 'Copied. Paste it into a Claude chat', e.currentTarget) }),
        el('blockquote', { className: 'claim', textContent: FIRST_MEMORIES }))),
    (data.folders || []).length > 1 ? el('p', { className: 'note', textContent: 'Claude Code keeps memories per project. If yours are somewhere else, pick the folder from the menu at the top.' }) : null,
    el('h2', { textContent: 'What you will see once there are some' }),
    el('dl', {}, ...TOUR.slice(0, 4).flatMap((s) => kind(s.title, s.text)))));
}
function setViewQuiet() {
  const empty = !nodes.length && STAGE_VIEWS.includes(view);
  if (STAGE_VIEWS.includes(view)) $('sheet').hidden = !empty;
  document.body.classList.toggle('nothing-yet', empty);
  if (empty) renderWelcome();
  if (view === 'list') renderList();
  if (view === 'inbox') renderInbox();
  if (view === 'health') renderHealth();
  if (view === 'insights') renderInsights();
  if (view === 'sessions') renderSessions();
  renderLegend();
  $('hint').textContent = HINTS[view] || '';
}

let wasNarrow = window.innerWidth <= 760;
window.addEventListener('resize', () => {
  resize();
  const isNarrow = window.innerWidth <= 760;              // the Insights drawings have a layout for each
  if (isNarrow !== wasNarrow) { wasNarrow = isNarrow; if (view === 'insights' && data) renderInsights(); }
});
// the bar wraps onto more rows in a narrow window; the pages under it start where it really ends
const bar = document.querySelector('.bar'), measureBar = () => document.documentElement.style.setProperty('--bar-h', bar.offsetHeight + 'px');
if (window.ResizeObserver) new ResizeObserver(measureBar).observe(bar); else window.addEventListener('resize', measureBar);
measureBar();
setInterval(() => { if (!signedOut) fetch('/api/ping').catch(() => {}); }, 30000);
// opened as its own window (/?app) there is no title bar, so the page offers the way out; F11 brings the title bar back
if (new URLSearchParams(location.search).has('app')) {
  $('quit').hidden = false; $('quit').onclick = () => window.close();
  // On Windows the app then asks Hippocampus to slide this window up until its title bar is off the top of the screen
  // and stretch it down to the taskbar (a page may not move its own window there). The bar's height is measured here.
  const fit = () => {
    if (!/^Win/.test(navigator.platform)) return;
    // the window has an unseen border for resizing on three sides; that much goes past the screen edges too
    const edge = Math.max(0, Math.round((outerWidth - innerWidth) / 2 * devicePixelRatio));
    const bar = Math.round((outerHeight - innerHeight) * devicePixelRatio) - edge;
    if (bar > 0) post('/api/fit', { bar, edge }).catch(() => {});
  };
  setTimeout(fit, 150); setTimeout(fit, 1200);
}
// Claude saves memories while the app sits open, so it looks again by itself: when the window is shown or picked, and every 20 seconds while it is in view
document.addEventListener('visibilitychange', () => { if (!document.hidden && data) load(true); });
window.addEventListener('focus', () => { if (data) load(true); });
setInterval(() => { if (!document.hidden && data && !signedOut) load(true); }, 20000);
resize();
cam.cx = W / 2;
// the brain is built once its surface has arrived; the 3D drawing (brain3d.js) waits for the same moment
window.brainReady = fetch('/brain.bin').then((r) => (r.ok ? r.arrayBuffer() : null)).catch(() => null).then((scan) => { dust = makeBrain(300000, scan); makeCore(9000); });
window.brainReady.then(load).then(() => { if (data) { born = swayFrom = performance.now(); requestAnimationFrame(frame); } });
