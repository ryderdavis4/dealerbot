// Dealer Bot — hero WebGL scene: a stylized coupe in a white-lit black studio.
import * as THREE from 'three';
import { RoomEnvironment } from '../vendor/addons/RoomEnvironment.js';
import { mergeVertices } from '../vendor/addons/BufferGeometryUtils.js';

import { sample } from './keyframes.js';

/**
 * Dealer Bot story scene. No loop of its own: main.js drives `update(state)` + `render()` from a single rAF
 * so the 3D car, the copy and the page share one clock (scroll-scrubbed, eased).
 */
export function createHero({ canvas, stage, onReady, onLost }) {
  const small = Math.min(window.innerWidth, window.innerHeight) < 700;
  let dprCap = small ? 1.5 : 2;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, dprCap));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.setClearColor(0x000000, 0);

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.32;
  pmrem.dispose();

  const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 100);
  const lookAt = new THREE.Vector3(0, 0.7, 0);

  /* ---------- Lights: key spot + two rim lights (white) ---------- */
  const key = new THREE.SpotLight(0xffffff, 22, 30, Math.PI / 6, 0.9, 1.4);
  key.position.set(0, 8, 2); key.target.position.set(0, 0.5, 0);
  scene.add(key, key.target);
  const rimL = new THREE.DirectionalLight(0xffffff, 3.4); rimL.position.set(-6, 3, -5);
  const rimR = new THREE.DirectionalLight(0xf2f6ff, 3.0); rimR.position.set(6, 2.5, -4);
  const fill = new THREE.DirectionalLight(0xffffff, 0.35); fill.position.set(0, 1, 8);
  scene.add(rimL, rimR, fill);

  /* ---------- Car (procedural) ---------- */
  const car = new THREE.Group();
  const DEPTH = 1.35, BEVEL_T = 0.22, BEVEL_S = 0.14;
  const WHEEL_X = [-1.36, 1.38], WHEEL_R = 0.38;

  const body = new THREE.Shape();
  body.moveTo(-2.12, 0.36);
  body.lineTo(-1.88, 0.36);
  body.absarc(WHEEL_X[0], 0.36, 0.52, Math.PI, 0, true);
  body.lineTo(0.86, 0.36);
  body.absarc(WHEEL_X[1], 0.36, 0.52, Math.PI, 0, true);
  body.lineTo(2.14, 0.36);
  body.quadraticCurveTo(2.3, 0.4, 2.3, 0.6);        // front bumper
  body.quadraticCurveTo(2.26, 0.78, 1.95, 0.84);    // nose
  body.lineTo(0.78, 0.98);                           // hood
  body.quadraticCurveTo(0.38, 1.36, -0.08, 1.4);    // windshield
  body.quadraticCurveTo(-0.72, 1.42, -1.1, 1.3);    // roof
  body.quadraticCurveTo(-1.6, 1.1, -1.98, 0.98);    // fastback
  body.quadraticCurveTo(-2.22, 0.93, -2.24, 0.7);   // tail
  body.lineTo(-2.22, 0.46);
  body.quadraticCurveTo(-2.2, 0.36, -2.12, 0.36);

  // Sculpt: tumblehome (cabin narrows toward the roof) + crowned hood/roof, then smooth normals.
  const HALF_W = DEPTH / 2 + BEVEL_T;
  const smooth = (e0, e1, x) => { const t = Math.min(1, Math.max(0, (x - e0) / (e1 - e0))); return t * t * (3 - 2 * t); };
  function sculpt(geo) {
    const p = geo.attributes.position;
    for (let i = 0; i < p.count; i++) {
      const y = p.getY(i); let z = p.getZ(i);
      const zn = Math.min(1, Math.abs(z) / HALF_W);
      z *= 1 - smooth(0.92, 1.45, y) * 0.3;
      p.setXYZ(i, p.getX(i), y + 0.06 * (1 - zn * zn) * smooth(0.55, 1.0, y), z);
    }
    geo.deleteAttribute('uv'); geo.deleteAttribute('normal');
    const merged = mergeVertices(geo, 1e-4);
    merged.computeVertexNormals();
    return merged;
  }
  let bodyGeo = new THREE.ExtrudeGeometry(body, {
    depth: DEPTH, steps: 10, bevelEnabled: true, bevelThickness: BEVEL_T, bevelSize: BEVEL_S,
    bevelSegments: 10, curveSegments: 48,
  });
  bodyGeo.translate(0, 0, -DEPTH / 2);
  bodyGeo = sculpt(bodyGeo);
  const paint = new THREE.MeshPhysicalMaterial({
    color: 0x0e0e11, metalness: 0.9, roughness: 0.2,
    clearcoat: 1, clearcoatRoughness: 0.03, envMapIntensity: 1.0,
  });
  car.add(new THREE.Mesh(bodyGeo, paint));

  // Glass greenhouse (pokes just through both sides)
  const glass = new THREE.Shape();
  glass.moveTo(0.6, 1.02);
  glass.quadraticCurveTo(0.28, 1.3, -0.08, 1.32);
  glass.quadraticCurveTo(-0.66, 1.34, -1.02, 1.24);
  glass.quadraticCurveTo(-1.42, 1.08, -1.72, 1.0);
  glass.lineTo(0.6, 1.02);
  const glassDepth = DEPTH + BEVEL_T * 2 + 0.012;
  const glassGeo = new THREE.ExtrudeGeometry(glass, { depth: glassDepth, bevelEnabled: false, curveSegments: 32 });
  glassGeo.translate(0, 0, -glassDepth / 2);
  { // same tumblehome as the body so the glass sits flush
    const p = glassGeo.attributes.position;
    for (let i = 0; i < p.count; i++) p.setZ(i, p.getZ(i) * (1 - smooth(0.92, 1.45, p.getY(i)) * 0.3));
    glassGeo.computeVertexNormals();
  }
  const glassMat = new THREE.MeshPhysicalMaterial({ color: 0x050507, metalness: 0.6, roughness: 0.06, clearcoat: 1, clearcoatRoughness: 0, envMapIntensity: 2.2 });
  car.add(new THREE.Mesh(glassGeo, glassMat));

  // Light bars (emissive white)
  const lightMat = new THREE.MeshBasicMaterial({ color: 0xffffff });
  const tailMat = new THREE.MeshBasicMaterial({ color: 0xbfbfc4 });
  const head = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.035, DEPTH + 0.18), lightMat);
  head.position.set(2.31, 0.68, 0);
  const tail = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.03, DEPTH + 0.26), tailMat);
  tail.position.set(-2.33, 0.8, 0);
  car.add(head, tail);

  // Side character line (thin highlight)
  const lineMat = new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.35 });
  for (const s of [-1, 1]) {
    const l = new THREE.Mesh(new THREE.BoxGeometry(3.1, 0.006, 0.006), lineMat);
    l.position.set(0.05, 0.84, s * (DEPTH / 2 + BEVEL_T + 0.004));
    car.add(l);
  }

  // Wheels
  const tireMat = new THREE.MeshStandardMaterial({ color: 0x050505, roughness: 0.55, metalness: 0.1 });
  const rimMat = new THREE.MeshPhysicalMaterial({ color: 0xb8b8bd, metalness: 1, roughness: 0.22, clearcoat: 0.6 });
  const hubMat = new THREE.MeshStandardMaterial({ color: 0x0c0c0e, metalness: 0.8, roughness: 0.35 });
  const tireGeo = new THREE.TorusGeometry(WHEEL_R - 0.09, 0.1, 20, 48);
  const rimGeo = new THREE.CylinderGeometry(WHEEL_R - 0.1, WHEEL_R - 0.1, 0.05, 48);
  const hubGeo = new THREE.CylinderGeometry(WHEEL_R - 0.15, WHEEL_R - 0.15, 0.06, 48);
  const spokeGeo = new THREE.BoxGeometry(0.035, 0.03, (WHEEL_R - 0.12) * 2);
  const wheels = [];
  for (const x of WHEEL_X) for (const s of [-1, 1]) {
    const w = new THREE.Group();
    w.position.set(x, WHEEL_R, s * (DEPTH / 2 + BEVEL_T - 0.1));
    const t = new THREE.Mesh(tireGeo, tireMat);
    const rim = new THREE.Mesh(rimGeo, rimMat); rim.rotation.x = Math.PI / 2; rim.position.z = s * 0.02;
    const hub = new THREE.Mesh(hubGeo, hubMat); hub.rotation.x = Math.PI / 2; hub.position.z = s * 0.035;
    const spokes = new THREE.Group(); spokes.position.z = s * 0.07;
    for (let i = 0; i < 5; i++) {
      const sp = new THREE.Mesh(spokeGeo, rimMat);
      const holder = new THREE.Group(); holder.rotation.z = (i / 5) * Math.PI; holder.add(sp);
      sp.rotation.set(Math.PI / 2, 0, 0);
      spokes.add(holder);
    }
    w.add(t, rim, hub, spokes);
    wheels.push(w); car.add(w);
  }
  car.position.y = 0.02;
  scene.add(car);

  // Faint floor reflection: mirrored clone with ghosted materials (cheap, no extra render pass)
  const ghost = new Map();
  const reflection = car.clone(true);
  reflection.traverse(o => {
    if (!o.material) return;
    if (o.isSprite) { o.visible = false; return; }
    if (!ghost.has(o.material)) {
      const m = o.material.clone(); m.transparent = true; m.opacity = o.material === lightMat ? 0.25 : 0.1; m.depthWrite = false;
      ghost.set(o.material, m);
    }
    o.material = ghost.get(o.material);
  });
  reflection.scale.y = -1;
  scene.add(reflection);

  /* ---------- Studio floor: spotlight pool, contact shadow, ring ---------- */
  const radialTex = (inner, outer, stops) => {
    const c = document.createElement('canvas'); c.width = c.height = 256;
    const g = c.getContext('2d');
    const grd = g.createRadialGradient(128, 128, inner, 128, 128, outer);
    stops.forEach(([o, col]) => grd.addColorStop(o, col));
    g.fillStyle = grd; g.fillRect(0, 0, 256, 256);
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
  };
  const poolTex = radialTex(0, 128, [[0, 'rgba(255,255,255,0.55)'], [0.35, 'rgba(255,255,255,0.16)'], [1, 'rgba(255,255,255,0)']]);
  const pool = new THREE.Mesh(new THREE.PlaneGeometry(11, 11),
    new THREE.MeshBasicMaterial({ map: poolTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.55 }));
  pool.rotation.x = -Math.PI / 2; pool.position.y = 0.001;
  scene.add(pool);

  const shadowTex = radialTex(0, 128, [[0, 'rgba(0,0,0,0.95)'], [0.5, 'rgba(0,0,0,0.6)'], [1, 'rgba(0,0,0,0)']]);
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(5.6, 2.4),
    new THREE.MeshBasicMaterial({ map: shadowTex, transparent: true, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2; shadow.position.y = 0.004;
  scene.add(shadow);

  const ring = new THREE.Mesh(new THREE.RingGeometry(3.0, 3.012, 160),
    new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.22, depthWrite: false, side: THREE.DoubleSide }));
  ring.rotation.x = -Math.PI / 2; ring.position.y = 0.006;
  scene.add(ring);
  // a travelling "scan" arc on the ring (subtle bot cue)
  const arc = new THREE.Mesh(new THREE.RingGeometry(2.99, 3.022, 64, 1, 0, Math.PI / 5),
    new THREE.MeshBasicMaterial({ color: 0xdfeaff, transparent: true, opacity: 0.85, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending }));
  arc.rotation.x = -Math.PI / 2; arc.position.y = 0.007;
  scene.add(arc);

  // soft bloom-like halos (sprites) at headlight + behind the car
  const glowTex = radialTex(0, 128, [[0, 'rgba(255,255,255,1)'], [0.2, 'rgba(255,255,255,0.35)'], [1, 'rgba(255,255,255,0)']]);
  const glowMat = new THREE.SpriteMaterial({ map: glowTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.55 });
  const headGlow = new THREE.Sprite(glowMat); headGlow.scale.set(0.9, 0.5, 1); headGlow.position.set(2.36, 0.68, 0);
  car.add(headGlow);
  const backHalo = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.07 }));
  backHalo.scale.set(16, 7, 1); backHalo.position.set(0, 1.6, -6);
  scene.add(backHalo);


  /* ---------- Headlight beam on the floor (scroll-driven "lights on" moment) ---------- */
  const beamTex = (() => {
    const c = document.createElement('canvas'); c.width = 256; c.height = 128;
    const g = c.getContext('2d');
    const l = g.createLinearGradient(0, 0, 256, 0);
    l.addColorStop(0, 'rgba(255,255,255,0.9)'); l.addColorStop(0.5, 'rgba(255,255,255,0.22)'); l.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = l; g.fillRect(0, 0, 256, 128);
    g.globalCompositeOperation = 'destination-in';
    const m = g.createLinearGradient(0, 0, 0, 128);
    m.addColorStop(0, 'rgba(0,0,0,0)'); m.addColorStop(0.5, 'rgba(0,0,0,1)'); m.addColorStop(1, 'rgba(0,0,0,0)');
    g.fillStyle = m; g.fillRect(0, 0, 256, 128);
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
  })();
  const beamMat = new THREE.MeshBasicMaterial({ map: beamTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0 });
  const beam = new THREE.Mesh(new THREE.PlaneGeometry(5.2, 2.6), beamMat);
  beam.rotation.x = -Math.PI / 2; beam.position.set(2.3 + 2.45, 0.012, 0);
  car.add(beam);

  /* ---------- Sizing / framing ---------- */
  let wantRender = true;
  const view = { w: 1, h: 1, portrait: false, base: 12.2 };
  const halfFov = THREE.MathUtils.degToRad(camera.fov / 2);
  function resize() {
    const w = stage.clientWidth || window.innerWidth, h = stage.clientHeight || window.innerHeight;
    if (Math.abs(w - view.w) < 1 && Math.abs(h - view.h) < 1 && view.w > 1) return;
    view.w = w; view.h = h;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    view.portrait = camera.aspect < 0.9;
    const fit = (view.portrait ? 2.75 : 3.3) / (Math.tan(halfFov) * camera.aspect);
    view.base = Math.max(12.2, fit);
    wantRender = true;
  }
  const ro = new ResizeObserver(resize);
  ro.observe(stage); resize();

  /* ---------- Per-frame state ---------- */
  const S = {}, focus = new THREE.Vector3();
  const pointer = { x: 0, y: 0 }, eased = { x: 0, y: 0 };
  window.addEventListener('pointermove', (e) => {
    pointer.x = (e.clientX / window.innerWidth) * 2 - 1;
    pointer.y = (e.clientY / window.innerHeight) * 2 - 1;
  }, { passive: true });
  let elapsed = 0, introT = 0, frames = 0, slow = 0, first = true, story = 0;
  const introEase = (k) => 1 - Math.pow(1 - Math.min(1, k), 3);

  /** Advance the scene by dt seconds at story progress t (0-4). */
  function update(t, dt) {
    elapsed += dt; introT += dt; story = t;
    const k = Math.min(1, dt * 3.2);
    eased.x += (pointer.x - eased.x) * k;
    eased.y += (pointer.y - eased.y) * k;
    sample(t, S);
    const intro = introEase(introT / 2.4);          // product-reveal moment on load
    const reveal = 1 - intro;

    car.rotation.y = S.yaw - reveal * 0.95 + Math.sin(elapsed * 0.35) * 0.05 + eased.x * 0.3;
    car.position.y = 0.02 + Math.sin(elapsed * 1.1) * 0.012;
    car.scale.setScalar(0.94 + 0.06 * intro);
    reflection.rotation.y = car.rotation.y; reflection.position.y = -car.position.y; reflection.scale.set(car.scale.x, -car.scale.y, car.scale.z);
    wheels.forEach(w => { w.rotation.z = -elapsed * 0.6 - t * 5; });
    reflection.children.forEach((c, i) => { if (car.children[i]) c.rotation.z = car.children[i].rotation.z; });
    arc.rotation.z = elapsed * 0.5 + t * 1.4;
    shadow.rotation.z = -car.rotation.y;
    ring.material.opacity = 0.22 + 0.5 * Math.max(0, 1 - Math.abs(t - 4) * 3) * 0.6;

    // lights come on with scroll; whole rig ramps up during the intro
    const lit = S.lit;
    glowMat.opacity = (0.25 + 0.6 * lit) * intro;
    beamMat.opacity = 0.55 * lit * lit * intro;
    key.intensity = 22 * (0.35 + 0.65 * intro);
    pool.material.opacity = 0.55 * (0.5 + 0.5 * intro);

    // camera
    const d = view.base * S.dist;
    const cy = eased.x * 0.16, pitch = S.pitch - eased.y * 0.06;
    const c = Math.cos(car.rotation.y - eased.x * 0.3), s = Math.sin(car.rotation.y - eased.x * 0.3);
    focus.set(S.fx * c, S.fy, -S.fx * s);
    camera.position.set(focus.x + Math.sin(cy) * d, 0.55 + Math.sin(pitch) * d, focus.z + Math.cos(cy) * d);
    camera.lookAt(focus);
    const sx = view.portrait ? 0 : S.sx, sy = view.portrait ? S.msy : S.sy;
    camera.setViewOffset(view.w, view.h, -view.w * sx, -view.h * sy, view.w, view.h);
    camera.updateProjectionMatrix();
    wantRender = true;
  }

  /** Render one frame; adapts pixel ratio if the device struggles. */
  let last = performance.now();
  function render() {
    const now = performance.now(); const ft = now - last; last = now;
    renderer.render(scene, camera);
    frames++;
    if (frames > 40 && frames < 400 && ft < 250) { // adaptive quality (ignore the very first frames + tab switches)
      slow = slow * 0.94 + ft * 0.06;
      if (frames > 90 && slow > 26 && dprCap > 1) {
        dprCap = 1; renderer.setPixelRatio(1); view.w = 0; resize(); slow = 16;
        window.__dbQuality = 'dpr1';
      } else if (frames > 200 && slow > 30 && reflection.visible) { reflection.visible = false; window.__dbQuality = 'no-reflection'; }
    }
    if (first) { first = false; onReady?.(); window.__heroReady = true; }
  }

  canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); onLost?.(); });

  const api = { renderer, scene, camera, car, pointer, eased, update, render, resize, get progress() { return story; },
    dispose() { ro.disconnect(); renderer.dispose(); } };
  window.__dealerHero = api; // debugging / automated checks
  return api;
}
