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
  attribute vec3 aNormal;
  attribute float aRegion, aShade, aGrow, aSeed;
  uniform vec3 uColors[6];
  uniform float uDim[6], uLit[6];
  uniform float uTime, uGrow, uAlpha, uMotion;
  uniform vec3 uFocus;
  uniform float uFocusAge, uFocusOn;
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    vec3 v = turn(position), n = turn(aNormal);
    float s;
    gl_Position = place(v, s);
    int region = int(aRegion + 0.5);
    // drawn as a solid thing lit from the upper front: what faces away is hidden, grooves stay dark
    float facing = -n.z;
    float front = smoothstep(-0.05, 0.30, facing);
    float lambert = max(dot(n, normalize(vec3(-0.35, 0.60, -0.72))), 0.0);
    float light = 0.20 + 0.80 * lambert;
    float groove = mix(0.03, 1.0, aShade * aShade * aShade);
    float even = mix(0.45, 1.0, clamp(facing, 0.0, 1.0));          // points bunch up at the edges; thin them there
    float twinkle = 1.0 + uMotion * 0.10 * sin(uTime * 1.3 + aSeed * 43.0);
    // a ring of light spreading from the memory that was just picked
    float ring = distance(position, uFocus) - uFocusAge * 0.85;
    float ripple = uFocusOn * exp(-ring * ring * 60.0) * exp(-uFocusAge * 1.1);
    float appear = clamp((uGrow - aGrow) * 5.0, 0.0, 1.0);
    float lit = uLit[region];
    vAlpha = uAlpha * appear * uDim[region] * front * even * groove * light * twinkle * (1.0 + 0.7 * lit + 2.5 * ripple);
    // tissue is a quiet grey-blue with only a hint of its section's colour, until that section is pointed at
    vec3 tissue = mix(vec3(0.60, 0.66, 0.78), uColors[region], mix(0.45, 0.92, lit));
    vColor = mix(tissue, vec3(1.0), clamp(0.10 * lambert + 0.75 * ripple, 0.0, 0.9));
    gl_PointSize = (1.2 + 1.1 * aShade) * s * sqrt(uZoom) * uDpr * clamp(uUnit / 330.0, 0.7, 2.2);
  }`;
/* An unseen copy of the surface, drawn a little behind it, so the near side hides what is behind it. */
const COVER_VERT = PROJECT + /* glsl */`
  void main() {
    vec3 v = turn(position);
    float s;
    gl_Position = place(v, s);
    gl_Position.z = clamp((v.z + 0.04) * 0.2, -0.9, 0.9);
    gl_PointSize = 0.024 * uUnit * uZoom * s * uDpr;
  }`;
const COVER_FRAG = /* glsl */`void main() { gl_FragColor = vec4(0.0); }`;
const SOFT_FRAG = /* glsl */`
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    float d = length(gl_PointCoord - 0.5);
    gl_FragColor = vec4(vColor, vAlpha * smoothstep(0.5, 0.12, d));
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
  surface.setAttribute('aGrow', new THREE.BufferAttribute(cloud.grow, 1));
  surface.setAttribute('aSeed', new THREE.BufferAttribute(cloud.seed, 1));
  const surfaceUniforms = {
    uColors: { value: Array.from({ length: 6 }, () => new THREE.Color()) }, uDim: { value: [1, 1, 1, 1, 1, 1] }, uLit: { value: [0, 0, 0, 0, 0, 0] },
    uGrow: { value: 0 }, uAlpha: { value: 1 }, uFocus: { value: new THREE.Vector3() }, uFocusAge: { value: 99 }, uFocusOn: { value: 0 },
  };
  const cover = new THREE.Points(surface, new THREE.ShaderMaterial({
    vertexShader: COVER_VERT, fragmentShader: COVER_FRAG, uniforms: shared, colorWrite: false, depthTest: true, depthWrite: true }));
  cover.frustumCulled = false; cover.renderOrder = -1;
  scene.add(cover);
  const surfaceMaterial = material(SURFACE_VERT, SOFT_FRAG, surfaceUniforms);
  surfaceMaterial.depthTest = true;
  const surfacePoints = new THREE.Points(surface, surfaceMaterial);
  surfacePoints.frustumCulled = false;
  scene.add(surfacePoints);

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

    surfacePoints.visible = cover.visible = state.dustAlpha > 0.01;
    surfaceUniforms.uAlpha.value = state.dustAlpha * state.stageAlpha * 0.40;
    surfaceUniforms.uGrow.value = state.grow;
    for (let i = 0; i < 6; i++) {
      surfaceUniforms.uColors.value[i].set(state.regionColors[i]);
      surfaceUniforms.uDim.value[i] = state.regionDim[i];
      surfaceUniforms.uLit.value[i] = state.regionLit[i];
    }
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
      if (hot) { tint.set(a.color); tintB.set(b.color); } else { tint.set('#9fb0d0'); tintB.copy(tint); }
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

    bloom.strength = 0.2;
    composer.render();
  }

  canvas.addEventListener('webglcontextlost', (event) => { event.preventDefault(); api.ok = false; canvas.hidden = true; });
  const api = { ok: true, render };
  return api;
}

try {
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
