/* The GPU layer of the stage: the brain's surface, the glow around each memory and the signals on the links.
   It draws with exactly the same projection as app.js, so the labels and clicks drawn there line up.
   If WebGL is not available this file does nothing and app.js falls back to its plain canvas drawing. */
import * as THREE from 'three';
import { EffectComposer } from './vendor/addons/postprocessing/EffectComposer.js';
import { RenderPass } from './vendor/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from './vendor/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from './vendor/addons/postprocessing/OutputPass.js';

const SEGMENTS = 22;          // pieces per link
const PROJECT = /* glsl */`
  uniform vec4 uRot;          // cos/sin of the turn about the vertical axis, then of the tilt
  uniform float uUnit, uZoom, uDpr;
  uniform vec2 uCenter, uView;
  const float FOCAL = 3.4;
  vec3 turn(vec3 p) {
    float x1 = p.x * uRot.x + p.z * uRot.y, z1 = -p.x * uRot.y + p.z * uRot.x;
    return vec3(x1, p.y * uRot.z - z1 * uRot.w, p.y * uRot.w + z1 * uRot.z);
  }
  vec4 place(vec3 v, out float s) {
    s = FOCAL / (FOCAL + v.z);
    float k = s * uUnit * uZoom;
    vec2 px = vec2(uCenter.x + v.x * k, uCenter.y - v.y * k);
    return vec4(px.x / uView.x * 2.0 - 1.0, 1.0 - px.y / uView.y * 2.0, clamp(v.z * 0.2, -0.9, 0.9), 1.0);
  }`;

const SURFACE_VERT = PROJECT + /* glsl */`
  attribute vec3 aNormal, aBump;
  attribute float aRegion, aShade, aSeed;
  uniform vec3 uColors[6];
  uniform float uDim[6], uLit[6];
  uniform float uTime, uGrow, uAlpha, uMotion;
  uniform vec3 uFocus;
  uniform float uFocusAge, uFocusOn;
  uniform vec3 uCore;            // the middle of the hippocampus (on the +z side)
  uniform vec4 uSwirl[2];        // where the particles are stirred up (under the pointer, around the open memory) and how strongly
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    // the entrance: every particle streams out of the hippocampus on its side and settles into its place
    float settle = clamp((uGrow - 0.3) * 0.85 - aSeed * 0.7, 0.0, 1.0);
    settle = 1.0 - pow(1.0 - settle, 3.0);
    vec3 from = vec3(uCore.xy, position.z < 0.0 ? -uCore.z : uCore.z) + 0.05 * vec3(sin(aSeed * 91.0), cos(aSeed * 67.0), sin(aSeed * 43.0));
    vec3 at = mix(from, position, settle);
    // not every particle keeps to the surface: some hang a little way off it, and all of them drift
    float loose = pow(fract(aSeed * 17.31), 5.0);
    at += aNormal * settle * (0.16 * loose + uMotion * (0.004 + 0.03 * loose) * sin(uTime * 0.7 + aSeed * 60.0));
    float stir = 0.0;
    for (int i = 0; i < 2; i++) {                                     // near the pointer and the open memory they burst outward
      vec3 rel = at - uSwirl[i].xyz;
      float w = uSwirl[i].w * settle * exp(-dot(rel, rel) / 0.013);
      float reach = fract(aSeed * 7.77);
      float breathe = 0.80 + 0.20 * uMotion * sin(uTime * 1.6 + aSeed * 50.0);
      at += (aNormal * (0.06 + 0.60 * reach * reach) + rel * 0.7) * w * breathe;
      stir = max(stir, w);
    }
    vec3 v = turn(at), n = turn(aNormal), b = turn(aBump);
    float s;
    gl_Position = place(v, s);
    gl_Position.z = clamp((v.z - 0.010) * 0.2, -0.9, 0.9);          // sit just in front of the skin drawn beneath
    int region = int(aRegion + 0.5);
    float facing = -n.z;
    float front = mix(1.0, smoothstep(0.0, 0.22, facing), settle);    // once settled, what faces away is hidden
    float key = max(dot(b, normalize(vec3(-0.40, 0.62, -0.68))), 0.0);
    float fill = 0.30 * max(dot(b, normalize(vec3(0.75, -0.10, -0.55))), 0.0);
    float ridge = smoothstep(0.18, 0.62, aShade);                     // particles thin out and darken into the grooves
    float even = mix(0.50, 1.0, clamp(facing, 0.0, 1.0));             // they bunch up at the edges; thin them there
    // slow waves of activity crossing the surface
    float wave = sin(dot(position, vec3(2.2, 1.3, 1.6)) * 2.4 - uTime * 0.55 + 2.0 * sin(position.y * 2.6 + uTime * 0.17));
    float activity = uMotion * pow(max(wave, 0.0), 10.0);
    float ring = distance(position, uFocus) - uFocusAge * 0.85;
    float ripple = uFocusOn * exp(-ring * ring * 60.0) * exp(-uFocusAge * 1.1);
    float lit = uLit[region];
    float light = 0.21 + 0.65 * key * key + 0.55 * key + fill;
    float near = mix(1.0, 0.58, smoothstep(-0.55, 0.45, v.z));        // what is further away is dimmer
    vAlpha = uAlpha * uDim[region] * front * even * mix(0.16, 1.0, ridge) * mix(1.0, 0.55, loose) * light * near * settle
           * (1.0 + 0.9 * activity + 0.7 * lit + 2.5 * ripple + 1.5 * stir);
    vec3 tissue = mix(vec3(0.82, 0.79, 0.72), uColors[region], clamp(mix(0.68, 0.94, lit) + 0.4 * stir, 0.0, 1.0));
    vColor = mix(tissue, vec3(1.0), clamp(0.12 * key + 0.35 * activity + 0.75 * ripple, 0.0, 0.9));
    gl_PointSize = (0.75 + 0.8 * ridge + 0.9 * fract(aSeed * 3.3) * fract(aSeed * 3.3)) * (1.0 + 0.5 * stir) * s * sqrt(uZoom) * uDpr * clamp(uUnit / 330.0, 0.75, 2.2);
  }`;
const SOFT_FRAG = /* glsl */`
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    float d = length(gl_PointCoord - 0.5);
    gl_FragColor = vec4(vColor, vAlpha * smoothstep(0.5, 0.12, d));
  }`;

/* The surface as a real skin. The folds are not in the shape: they are worked out for every pixel, so they stay sharp up close. */
const SKIN_VERT = PROJECT + /* glsl */`
  attribute vec3 aNormal;
  attribute vec3 aW1, aW2;
  attribute float aKind, aCrease;
  varying vec3 vObj, vN, vW1, vW2;
  varying float vCrease;
  flat varying float vKind;
  void main() {
    float s;
    gl_Position = place(turn(position), s);
    vObj = position; vN = aNormal; vCrease = aCrease; vW1 = aW1; vW2 = aW2; vKind = aKind;
  }`;
const SKIN_FRAG = PROJECT + /* glsl */`
  uniform vec3 uColors[6];
  uniform float uDim[6], uLit[6];
  uniform float uAlpha;
  varying vec3 vObj, vN, vW1, vW2;
  varying float vCrease;
  flat varying float vKind;
  void main() {
    vec3 gv = turn(normalize(vN));
    float facing = clamp(-gv.z, 0.0, 1.0);
    float key = max(dot(gv, normalize(vec3(-0.40, 0.62, -0.68))), 0.0);
    float lit = dot(vW1, vec3(uLit[0], uLit[1], uLit[2])) + dot(vW2, vec3(uLit[3], uLit[4], uLit[5]));
    float dim = dot(vW1, vec3(uDim[0], uDim[1], uDim[2])) + dot(vW2, vec3(uDim[3], uDim[4], uDim[5]));
    vec3 tint = uColors[0] * vW1.x + uColors[1] * vW1.y + uColors[2] * vW1.z + uColors[3] * vW2.x + uColors[4] * vW2.y + uColors[5] * vW2.z;
    vec3 tissue = mix(vec3(0.62, 0.58, 0.52), tint, mix(0.35, 0.9, lit));
    // a faint body so the form reads as one solid thing, and a fine line of light along its edge
    float body = (0.004 + 0.014 * key) * mix(0.5, 1.0, vCrease);
    float edge = 0.05 * pow(1.0 - facing, 5.0);
    gl_FragColor = vec4(tissue * (body + edge) * (1.0 + 0.8 * lit) * uAlpha * dim, 1.0);
  }`;

/* The hippocampus: a warm knot of particles that shows through the shell around it. */
const CORE_VERT = PROJECT + /* glsl */`
  attribute float aSeed, aAlong;
  uniform float uTime, uMotion, uGrow, uAlpha, uBoost, uFlare;
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    vec3 at = position + uMotion * 0.006 * vec3(sin(uTime * 0.9 + aSeed * 40.0), cos(uTime * 0.7 + aSeed * 63.0), sin(uTime * 0.8 + aSeed * 21.0));
    vec3 v = turn(at);
    float s;
    gl_Position = place(v, s);
    float wave = 0.5 + 0.5 * sin(aAlong * 9.0 - uTime * 1.8);        // a slow pulse running along it
    float near = mix(1.0, 0.45, smoothstep(-0.4, 0.4, v.z));
    vAlpha = uAlpha * clamp(uGrow * 3.0, 0.0, 1.0) * near * (0.35 + 0.65 * aSeed)
           * (0.46 + 0.26 * wave * uMotion + 0.16 * uBoost + 0.32 * uFlare + 0.9 * (1.0 - clamp(uGrow - 0.4, 0.0, 1.0)));
    vAlpha *= mix(1.0, 0.5, smoothstep(0.44, 0.50, aAlong));        // the fornix is fainter than the hippocampus itself
    vColor = mix(vec3(1.0, 0.72, 0.36), vec3(1.0), 0.12 + 0.5 * uFlare + 0.2 * wave);
    gl_PointSize = (1.3 + 1.5 * aSeed) * (1.0 + 0.15 * uBoost + 0.4 * uFlare) * s * sqrt(uZoom) * uDpr * clamp(uUnit / 330.0, 0.75, 2.2);
  }`;

const LINK_VERT = PROJECT + /* glsl */`
  attribute vec3 aColor;
  attribute float aAlong, aAlpha, aPhase;
  uniform float uTime, uMotion;
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    float s;
    gl_Position = place(turn(position), s);
    // a signal runs along each link, each at its own pace
    float at = fract(aAlong - uTime * (0.16 + 0.10 * fract(aPhase * 7.0)) + aPhase);
    float pulse = uMotion * smoothstep(0.10, 0.0, abs(at - 0.5));
    float ends = smoothstep(0.0, 0.08, aAlong) * smoothstep(1.0, 0.92, aAlong);
    vColor = mix(aColor, vec3(1.0), 0.6 * pulse);
    vAlpha = aAlpha * (0.55 + 2.4 * pulse * ends);
  }`;
const LINK_FRAG = /* glsl */`
  varying vec3 vColor;
  varying float vAlpha;
  void main() { gl_FragColor = vec4(vColor, vAlpha); }`;

function start(canvas, cloud) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: false, powerPreference: 'high-performance' });
  renderer.setClearColor(0x000000, 1);
  const scene = new THREE.Scene(), camera = new THREE.Camera();
  const shared = {
    uRot: { value: new THREE.Vector4(1, 0, 1, 0) }, uUnit: { value: 300 }, uZoom: { value: 1 }, uDpr: { value: 1 },
    uCenter: { value: new THREE.Vector2() }, uView: { value: new THREE.Vector2(1, 1) },
    uTime: { value: 0 }, uMotion: { value: 1 },
  };
  const material = (vertexShader, fragmentShader, uniforms = {}) => new THREE.ShaderMaterial({
    vertexShader, fragmentShader, uniforms: { ...shared, ...uniforms },
    transparent: true, depthTest: false, depthWrite: false, blending: THREE.AdditiveBlending,
  });

  // the surface
  const surface = new THREE.BufferGeometry();
  surface.setAttribute('position', new THREE.BufferAttribute(cloud.pos, 3));
  surface.setAttribute('aNormal', new THREE.BufferAttribute(cloud.nrm, 3));
  surface.setAttribute('aRegion', new THREE.BufferAttribute(cloud.region, 1));
  surface.setAttribute('aShade', new THREE.BufferAttribute(cloud.shade, 1));
  surface.setAttribute('aBump', new THREE.BufferAttribute(cloud.bump, 3));
  surface.setDrawRange(0, cloud.count);
  surface.setAttribute('aSeed', new THREE.BufferAttribute(cloud.seed, 1));
  const surfaceUniforms = {
    uColors: { value: Array.from({ length: 6 }, () => new THREE.Color()) }, uDim: { value: [1, 1, 1, 1, 1, 1] }, uLit: { value: [0, 0, 0, 0, 0, 0] },
    uGrow: { value: 0 }, uAlpha: { value: 1 }, uFocus: { value: new THREE.Vector3() }, uFocusAge: { value: 99 }, uFocusOn: { value: 0 },
    uSwirl: { value: [new THREE.Vector4(), new THREE.Vector4()] }, uCore: { value: new THREE.Vector3() },
  };
  let core = null;
  const coreUniforms = { uGrow: { value: 0 }, uAlpha: { value: 1 }, uBoost: { value: 0 }, uFlare: { value: 0 } };
  if (window.brainCore) {
    const c = window.brainCore, g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(c.pos, 3));
    g.setAttribute('aSeed', new THREE.BufferAttribute(c.seed, 1));
    g.setAttribute('aAlong', new THREE.BufferAttribute(c.along, 1));
    core = new THREE.Points(g, new THREE.ShaderMaterial({ vertexShader: CORE_VERT, fragmentShader: SOFT_FRAG, uniforms: { ...shared, ...coreUniforms },
      transparent: true, depthTest: false, depthWrite: false, blending: THREE.AdditiveBlending }));
    core.frustumCulled = false; core.renderOrder = 2;
    surfaceUniforms.uCore.value.set(c.at.x, c.at.y, Math.abs(c.at.z));
  }
  const surfaceMaterial = material(SURFACE_VERT, SOFT_FRAG, surfaceUniforms);
  surfaceMaterial.depthTest = true;
  const surfacePoints = new THREE.Points(surface, surfaceMaterial);
  surfacePoints.frustumCulled = false;
  scene.add(surfacePoints);
  if (core) scene.add(core);

  // the skin under the particles: it gives the form a body and hides what is behind it
  const mesh = window.brainMesh;
  let skin = null;
  const skinUniforms = { ...surfaceUniforms, uAlpha: { value: 1 } };
  if (mesh) {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(mesh.pos, 3));
    g.setAttribute('aNormal', new THREE.BufferAttribute(mesh.nrm, 3));
    g.setAttribute('aW1', new THREE.BufferAttribute(mesh.w1, 3));
    g.setAttribute('aW2', new THREE.BufferAttribute(mesh.w2, 3));
    g.setAttribute('aKind', new THREE.BufferAttribute(mesh.kind, 1));
    g.setAttribute('aCrease', new THREE.BufferAttribute(mesh.crease, 1));
    g.setIndex(new THREE.BufferAttribute(mesh.index, 1));
    skin = new THREE.Mesh(g, new THREE.ShaderMaterial({
      vertexShader: SKIN_VERT, fragmentShader: SKIN_FRAG, uniforms: { ...shared, ...skinUniforms }, side: THREE.DoubleSide,
      depthTest: true, depthWrite: true, blending: THREE.NoBlending }));
    skin.frustumCulled = false; skin.renderOrder = -1;
    scene.add(skin);
  }

  // the links are rebuilt when their number changes
  let links = null, linkCount = -1;
  function sized(pairs) {
    if (pairs !== linkCount) {
      if (links) { scene.remove(links); links.geometry.dispose(); }
      linkCount = pairs;
      const verts = Math.max(1, pairs) * SEGMENTS * 2, g = new THREE.BufferGeometry();
      for (const [name, size] of [['position', 3], ['aColor', 3], ['aAlong', 1], ['aAlpha', 1], ['aPhase', 1]]) {
        const attr = new THREE.BufferAttribute(new Float32Array(verts * size), size);
        attr.setUsage(THREE.DynamicDrawUsage);
        g.setAttribute(name, attr);
      }
      links = new THREE.LineSegments(g, material(LINK_VERT, LINK_FRAG));
      links.frustumCulled = false;
      scene.add(links);
    }
  }

  const composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  const bloom = new UnrealBloomPass(new THREE.Vector2(1, 1), 0.2, 0.4, 0.5);
  composer.addPass(bloom);
  composer.addPass(new OutputPass());

  const tint = new THREE.Color(), tintB = new THREE.Color();
  const HEART = [0, 0.22, 0];                       // links bend towards the middle of the brain
  let width = 0, height = 0, ratio = 0, blank = false;

  function render(state) {
    if (state.stageAlpha < 0.002) {                  // a text page is showing: draw nothing, cheaply
      if (!blank) { renderer.clear(); blank = true; }
      return;
    }
    blank = false;
    if (state.W !== width || state.H !== height || state.dpr !== ratio) {
      width = state.W; height = state.H; ratio = state.dpr;
      renderer.setPixelRatio(ratio); renderer.setSize(width, height, false);
      composer.setPixelRatio(ratio); composer.setSize(width, height);
    }
    const cam = state.cam;
    shared.uRot.value.set(Math.cos(cam.rotY), Math.sin(cam.rotY), Math.cos(cam.rotX), Math.sin(cam.rotX));
    shared.uUnit.value = cam.unit; shared.uZoom.value = cam.zoom; shared.uDpr.value = ratio;
    shared.uCenter.value.set(cam.cx + cam.panX, height / 2 + 22 + cam.panY);
    shared.uView.value.set(width, height);
    shared.uTime.value = state.now / 1000; shared.uMotion.value = state.reduced ? 0 : 1;

    surfacePoints.visible = state.dustAlpha > 0.01;
    const shell = state.shell ?? 1;                        // the rest of the brain steps back while the hippocampus is open
    if (core) {
      core.visible = state.dustAlpha > 0.01;
      const age = state.ripple ? state.ripple.age : 99;    // a memory was just opened: its signal arrives and the hippocampus flares
      coreUniforms.uFlare.value = Math.min(1, Math.max(0, (age - 0.25) / 0.3)) * Math.exp(-Math.max(age - 0.55, 0) * 1.5);
      coreUniforms.uAlpha.value = state.dustAlpha * state.stageAlpha; coreUniforms.uGrow.value = state.grow; coreUniforms.uBoost.value = state.coreBoost || 0;
    }
    if (skin) {                                            // it arrives as the particles settle onto it
      skin.visible = state.dustAlpha > 0.01 && state.grow > 1.4;
      skinUniforms.uAlpha.value = state.dustAlpha * state.stageAlpha * shell * Math.min(1, (state.grow - 1.4) / 0.8);
    }
    surfaceUniforms.uAlpha.value = state.dustAlpha * state.stageAlpha * 0.62 * shell;
    surfaceUniforms.uGrow.value = state.grow;
    for (let i = 0; i < 6; i++) {
      surfaceUniforms.uColors.value[i].set(state.regionColors[i]);
      surfaceUniforms.uDim.value[i] = state.regionDim[i];
      surfaceUniforms.uLit.value[i] = state.regionLit[i];
    }
    surfaceUniforms.uSwirl.value.forEach((v, i) => { const s = (state.swirl || [])[i]; if (s) v.set(s.x, s.y, s.z, s.on); else v.set(0, 0, 0, 0); });
    surfaceUniforms.uFocusOn.value = state.ripple ? 1 : 0;
    if (state.ripple) { surfaceUniforms.uFocus.value.set(state.ripple.x, state.ripple.y, state.ripple.z); surfaceUniforms.uFocusAge.value = state.ripple.age; }

    sized(state.links.length);
    const lp = links.geometry.attributes.position.array, lc = links.geometry.attributes.aColor.array;
    const la = links.geometry.attributes.aAlong.array, lo = links.geometry.attributes.aAlpha.array, lph = links.geometry.attributes.aPhase.array;
    const bend = 0.5 * state.dustAlpha;             // straight lines in the flat views, arcs inside the brain
    let v = 0;
    state.links.forEach(([a, b, alpha, hot], n) => {
      const mx = (a.pos.x + b.pos.x) / 2, my = (a.pos.y + b.pos.y) / 2, mz = (a.pos.z + b.pos.z) / 2;
      const cx = mx + (HEART[0] - mx) * bend, cy = my + (HEART[1] - my) * bend, cz = mz + (HEART[2] - mz) * bend;
      if (hot) { tint.set(a.color); tintB.set(b.color); } else { tint.set('#b9b2a4'); tintB.copy(tint); }
      const phase = (n * 0.6180339887) % 1;
      for (let k = 0; k < SEGMENTS; k++) {
        for (const t of [k / SEGMENTS, (k + 1) / SEGMENTS]) {
          const u = 1 - t;
          lp[v * 3] = u * u * a.pos.x + 2 * u * t * cx + t * t * b.pos.x;
          lp[v * 3 + 1] = u * u * a.pos.y + 2 * u * t * cy + t * t * b.pos.y;
          lp[v * 3 + 2] = u * u * a.pos.z + 2 * u * t * cz + t * t * b.pos.z;
          lc[v * 3] = tint.r + (tintB.r - tint.r) * t; lc[v * 3 + 1] = tint.g + (tintB.g - tint.g) * t; lc[v * 3 + 2] = tint.b + (tintB.b - tint.b) * t;
          la[v] = t; lo[v] = alpha; lph[v] = phase;
          v++;
        }
      }
    });
    for (const name of ['position', 'aColor', 'aAlong', 'aAlpha', 'aPhase']) links.geometry.attributes[name].needsUpdate = true;
    links.geometry.setDrawRange(0, v);

    bloom.strength = 0.07;
    composer.render();
  }

  canvas.addEventListener('webglcontextlost', (event) => { event.preventDefault(); api.ok = false; canvas.hidden = true; });
  const api = { ok: true, render };
  return api;
}

try {
  await window.brainReady;
  const canvas = document.getElementById('gl');
  const probe = document.createElement('canvas').getContext('webgl2');
  const plain = new URLSearchParams(location.search).has('plain');   // open /?plain to switch the 3D drawing off
  if (canvas && probe && window.brainCloud && !plain) {
    window.brain3d = start(canvas, window.brainCloud);
    canvas.hidden = false;
  }
} catch (err) {
  console.warn('Hippocampus: 3D drawing is not available, using the plain canvas.', err);
  window.brain3d = null;
}
