/* Dealer Bot OS · orbital command scene (ES module, lazy-loaded by os.js, never required: the 2D map is always the accessible fallback).
   Center: the Dealer Bot coupe (same procedural car as the site hero). Three rings orbit it:
     ring 1 = the dealership areas (pods; glow = state), ring 2 = the 13 specialists (colour = status), ring 3 = the top dollar opportunities
     (size ~ sqrt of estimated $). Drag = orbit and tilt, ctrl/pinch-wheel = zoom, page scroll spins the rings. Click any node to open it.
   Rings drift slowly when idle and hold still while you point at them. Nothing here invents data: every object encodes a value from the engine. */
import * as THREE from 'three';
import { RoomEnvironment } from '../vendor/addons/RoomEnvironment.js';
import { mergeVertices } from '../vendor/addons/BufferGeometryUtils.js';

const AREAS = ['sales', 'leads', 'inventory', 'pricing', 'service', 'fi', 'retention', 'profit', 'calc'];
const STATE_COL = { opportunity: 0xffb547, normal: 0x5fe0b0, attention: 0xff7a6b, off: 0x5a6270 };
const AG_COL = { 'opportunity detected': 0xffb547, monitoring: 0x5fe0b0, 'needs data': 0x6b7480 };
const R1 = 4.5, R2 = 7.0, R3 = 9.3;
const ease = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
const TAU = Math.PI * 2;

export function webglOK() {
  try { const c = document.createElement('canvas'); return !!(window.WebGLRenderingContext && (c.getContext('webgl2') || c.getContext('webgl'))); } catch { return false; }
}

export function createScene(canvas, opts = {}) {
  if (!webglOK()) throw new Error('no-webgl');
  const mobile = !!opts.mobile;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: !mobile, alpha: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, mobile ? 1.25 : 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace; renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
  renderer.setClearColor(0x000000, 0);
  const scene = new THREE.Scene();
  const pm = new THREE.PMREMGenerator(renderer); scene.environment = pm.fromScene(new RoomEnvironment(), 0.04).texture; scene.environmentIntensity = 0.32; pm.dispose();
  const cam = new THREE.PerspectiveCamera(mobile ? 44 : 36, 1, .1, 120);
  const theme = { light: false };
  scene.add(new THREE.HemisphereLight(0xdfe8ff, 0x1a1d24, .55));
  const key = new THREE.SpotLight(0xffffff, 26, 34, Math.PI / 6, .9, 1.4); key.position.set(0, 9, 2); key.target.position.set(0, .5, 0); scene.add(key, key.target);
  const rimL = new THREE.DirectionalLight(0xffffff, 2.6); rimL.position.set(-6, 3, -5); const rimR = new THREE.DirectionalLight(0xf2f6ff, 2.4); rimR.position.set(6, 2.5, -4);
  const fill = new THREE.DirectionalLight(0xffffff, .8); fill.position.set(2, 8, 8); scene.add(rimL, rimR, fill);

  const world = new THREE.Group(); scene.add(world);
  const groundMat = new THREE.MeshStandardMaterial({ color: 0x0c0f14, roughness: .95, metalness: 0 });
  const ground = new THREE.Mesh(new THREE.CylinderGeometry(10.6, 10.8, .2, mobile ? 40 : 80), groundMat); ground.position.y = -.12; world.add(ground);
  const ringLine = new THREE.LineBasicMaterial({ color: 0x3a4356, transparent: true, opacity: .95 });
  for (const r of [R1, R2, R3]) { const pts = []; for (let i = 0; i <= 120; i++) { const a = i / 120 * TAU; pts.push(new THREE.Vector3(Math.cos(a) * r, 0, Math.sin(a) * r)); }
    const l = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), ringLine); l.position.y = -.01; world.add(l); }
  const radialTex = (stops) => { const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d'); const grd = g.createRadialGradient(64, 64, 0, 64, 64, 64); stops.forEach(([o, col]) => grd.addColorStop(o, col)); g.fillStyle = grd; g.fillRect(0, 0, 128, 128); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t; };
  const pool = new THREE.Mesh(new THREE.PlaneGeometry(8.5, 8.5), new THREE.MeshBasicMaterial({ map: radialTex([[0, 'rgba(255,255,255,.5)'], [.4, 'rgba(255,255,255,.14)'], [1, 'rgba(255,255,255,0)']]), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: .5 }));
  pool.rotation.x = -Math.PI / 2; pool.position.y = .002; world.add(pool);
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(5, 2.2), new THREE.MeshBasicMaterial({ map: radialTex([[0, 'rgba(0,0,0,.95)'], [.5, 'rgba(0,0,0,.55)'], [1, 'rgba(0,0,0,0)']]), transparent: true, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2; shadow.position.y = .006; world.add(shadow);

  /* ---- the Dealer Bot coupe (same procedural geometry as js/hero.js) ---- */
  const core = new THREE.Group(); world.add(core);
  const car = new THREE.Group(); car.scale.setScalar(.82); core.add(car);
  { const DEPTH = 1.35, BT = .22, BS = .14, WX = [-1.36, 1.38], WR = .38;
    const body = new THREE.Shape(); body.moveTo(-2.12, .36); body.lineTo(-1.88, .36); body.absarc(WX[0], .36, .52, Math.PI, 0, true); body.lineTo(.86, .36); body.absarc(WX[1], .36, .52, Math.PI, 0, true); body.lineTo(2.14, .36);
    body.quadraticCurveTo(2.3, .4, 2.3, .6); body.quadraticCurveTo(2.26, .78, 1.95, .84); body.lineTo(.78, .98); body.quadraticCurveTo(.38, 1.36, -.08, 1.4); body.quadraticCurveTo(-.72, 1.42, -1.1, 1.3); body.quadraticCurveTo(-1.6, 1.1, -1.98, .98); body.quadraticCurveTo(-2.22, .93, -2.24, .7); body.lineTo(-2.22, .46); body.quadraticCurveTo(-2.2, .36, -2.12, .36);
    const HW = DEPTH / 2 + BT; const sm = (e0, e1, x) => { const t = Math.min(1, Math.max(0, (x - e0) / (e1 - e0))); return t * t * (3 - 2 * t); };
    let bg = new THREE.ExtrudeGeometry(body, { depth: DEPTH, steps: mobile ? 4 : 10, bevelEnabled: true, bevelThickness: BT, bevelSize: BS, bevelSegments: mobile ? 5 : 10, curveSegments: mobile ? 24 : 48 }); bg.translate(0, 0, -DEPTH / 2);
    { const p = bg.attributes.position; for (let i = 0; i < p.count; i++) { const y = p.getY(i); let z = p.getZ(i); const zn = Math.min(1, Math.abs(z) / HW); z *= 1 - sm(.92, 1.45, y) * .3; p.setXYZ(i, p.getX(i), y + .06 * (1 - zn * zn) * sm(.55, 1, y), z); } bg.deleteAttribute('uv'); bg.deleteAttribute('normal'); bg = mergeVertices(bg, 1e-4); bg.computeVertexNormals(); }
    const Mat = mobile ? THREE.MeshStandardMaterial : THREE.MeshPhysicalMaterial;
    const paint = new Mat({ color: 0x0e0e11, metalness: .9, roughness: .22, ...(mobile ? {} : { clearcoat: 1, clearcoatRoughness: .03 }) }); car.add(new THREE.Mesh(bg, paint));
    const gl = new THREE.Shape(); gl.moveTo(.6, 1.02); gl.quadraticCurveTo(.28, 1.3, -.08, 1.32); gl.quadraticCurveTo(-.66, 1.34, -1.02, 1.24); gl.quadraticCurveTo(-1.42, 1.08, -1.72, 1); gl.lineTo(.6, 1.02);
    const gd = DEPTH + BT * 2 + .012; const gg = new THREE.ExtrudeGeometry(gl, { depth: gd, bevelEnabled: false, curveSegments: 24 }); gg.translate(0, 0, -gd / 2);
    { const p = gg.attributes.position; for (let i = 0; i < p.count; i++) p.setZ(i, p.getZ(i) * (1 - sm(.92, 1.45, p.getY(i)) * .3)); gg.computeVertexNormals(); }
    car.add(new THREE.Mesh(gg, new Mat({ color: 0x050507, metalness: .6, roughness: .08, envMapIntensity: 2.2 })));
    const lm = new THREE.MeshBasicMaterial({ color: 0xffffff }), tm = new THREE.MeshBasicMaterial({ color: 0xbfbfc4 });
    const hd = new THREE.Mesh(new THREE.BoxGeometry(.06, .035, DEPTH + .18), lm); hd.position.set(2.31, .68, 0); const tl = new THREE.Mesh(new THREE.BoxGeometry(.05, .03, DEPTH + .26), tm); tl.position.set(-2.33, .8, 0); car.add(hd, tl);
    const tire = new THREE.MeshStandardMaterial({ color: 0x050505, roughness: .55, metalness: .1 }), rim = new THREE.MeshStandardMaterial({ color: 0xb8b8bd, metalness: 1, roughness: .25 });
    const tg = new THREE.TorusGeometry(WR - .09, .1, 12, mobile ? 24 : 40), rg = new THREE.CylinderGeometry(WR - .1, WR - .1, .05, 32);
    for (const x of WX) for (const s of [-1, 1]) { const w = new THREE.Group(); w.position.set(x, WR, s * (DEPTH / 2 + BT - .1)); const t = new THREE.Mesh(tg, tire); const r = new THREE.Mesh(rg, rim); r.rotation.x = Math.PI / 2; r.position.z = s * .02; w.add(t, r); car.add(w); }
    car.position.y = .02; }
  const coreRingMat = new THREE.MeshBasicMaterial({ color: 0xffb547, transparent: true, opacity: .8 });
  const coreRing = new THREE.Mesh(new THREE.RingGeometry(3.05, 3.09, 96), coreRingMat); coreRing.rotation.x = -Math.PI / 2; coreRing.position.y = .012; core.add(coreRing);
  const arc = new THREE.Mesh(new THREE.RingGeometry(3.03, 3.12, 48, 1, 0, Math.PI / 5), new THREE.MeshBasicMaterial({ color: 0xdfeaff, transparent: true, opacity: .85, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending })); arc.rotation.x = -Math.PI / 2; arc.position.y = .014; core.add(arc);
  const coreHit = new THREE.Mesh(new THREE.BoxGeometry(4.2, 1.6, 2), new THREE.MeshBasicMaterial({ visible: false })); coreHit.position.y = .8; coreHit.userData.core = true; core.add(coreHit);
  const coreGlow = new THREE.PointLight(0xffb547, 0, 9); coreGlow.position.set(0, 1.4, 0); core.add(coreGlow);

  /* ---- ring 1: dealership area pods ---- */
  const plinthMat = new THREE.MeshStandardMaterial({ color: 0x1b212b, roughness: .8, metalness: .1 });
  const bodyMat = new THREE.MeshStandardMaterial({ color: 0x2b3442, roughness: .55, metalness: .25 }), bodyMat2 = new THREE.MeshStandardMaterial({ color: 0x3b475a, roughness: .5, metalness: .3 });
  const ring1 = new THREE.Group(), ring2 = new THREE.Group(), ring3 = new THREE.Group(); world.add(ring1, ring2, ring3);
  const pods = {}; const pickables = [];
  const box = (w, h, d, x, y, z, m = bodyMat) => { const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); b.position.set(x, y, z); return b; };
  function shape(id, g) {
    const M = mobile;
    if (id === 'sales') { g.add(box(1.6, .7, 1.1, 0, .45, 0)); g.add(box(1.7, .12, 1.2, 0, .86, 0, bodyMat2)); g.add(box(.5, .5, .06, 0, .4, .58, bodyMat2)); }
    else if (id === 'leads') { const c = new THREE.Mesh(new THREE.ConeGeometry(.9, 1.3, M ? 12 : 24, 1, true), bodyMat2); c.rotation.x = Math.PI; c.position.y = .95; g.add(c); g.add(box(.3, .5, .3, 0, .4, 0)); }
    else if (id === 'inventory') { const n = M ? 3 : 6; for (let i = 0; i < n; i++) { const x = (i % 3 - 1) * .55, z = (Math.floor(i / 3) - .5) * .7; g.add(box(.42, .22, .62, x, .36, z, i % 2 ? bodyMat : bodyMat2)); g.add(box(.3, .14, .32, x, .54, z, bodyMat)); } }
    else if (id === 'pricing') { g.add(box(1.5, .95, .12, 0, .75, 0)); for (let i = 0; i < 3; i++) g.add(box(1.1 - i * .2, .1, .16, -.05, .55 + i * .28, .08, bodyMat2)); }
    else if (id === 'service') { g.add(box(1.5, .1, 1.1, 0, .3, 0, bodyMat2)); g.add(box(.12, .9, .12, -.65, .7, -.45)); g.add(box(.12, .9, .12, .65, .7, -.45)); g.add(box(1.4, .1, .12, 0, 1.12, -.45)); }
    else if (id === 'fi') { g.add(box(1.3, .5, .7, 0, .42, 0)); g.add(box(.5, .35, .05, .1, .95, -.1, bodyMat2)); g.add(box(.7, .04, .35, -.1, .7, .18, bodyMat2)); }
    else if (id === 'retention') { const t = new THREE.Mesh(new THREE.TorusGeometry(.65, .13, M ? 8 : 12, M ? 24 : 40), bodyMat2); t.position.y = .85; t.rotation.x = Math.PI / 2.4; g.add(t); g.add(box(.25, .45, .25, 0, .4, 0)); }
    else if (id === 'calc') { g.add(box(1.2, .16, .9, 0, .3, 0, bodyMat2)); const scr = box(1.1, .75, .06, 0, .78, -.3, bodyMat); scr.rotation.x = -.25; g.add(scr); for (let i = 0; i < 3; i++) g.add(box(.9, .06, .05, 0, .6 + i * .18, -.25, bodyMat2)); }
    else { for (let i = 0; i < 4; i++) g.add(box(.32, .3 + i * .28, .4, (i - 1.5) * .42, .28 + i * .14, 0, i === 3 ? bodyMat2 : bodyMat)); }
  }
  const ringGeo = new THREE.TorusGeometry(1.5, .05, 8, mobile ? 32 : 64), beamGeo = new THREE.CylinderGeometry(1.42, 1.42, 2.6, mobile ? 20 : 40, 1, true);
  AREAS.forEach((id, i) => {
    const a = -Math.PI / 2 + i / AREAS.length * TAU;
    const g = new THREE.Group(); g.position.set(Math.cos(a) * R1, 0, Math.sin(a) * R1); g.userData.area = id; g.userData.a0 = a; g.scale.setScalar(.6);
    const pl = new THREE.Mesh(new THREE.CylinderGeometry(1.5, 1.6, .22, mobile ? 20 : 36), plinthMat); pl.position.y = .01; g.add(pl);
    const inner = new THREE.Group(); shape(id, inner); g.add(inner);
    const ringMat = new THREE.MeshBasicMaterial({ color: STATE_COL.normal, transparent: true, opacity: .9 }); const rg = new THREE.Mesh(ringGeo, ringMat); rg.rotation.x = Math.PI / 2; rg.position.y = .14; g.add(rg);
    const beamMat = new THREE.MeshBasicMaterial({ color: STATE_COL.normal, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false, blending: THREE.AdditiveBlending }); const beam = new THREE.Mesh(beamGeo, beamMat); beam.position.y = 1.4; g.add(beam);
    const hit = new THREE.Mesh(new THREE.CylinderGeometry(1.8, 1.8, 2.8, 10), new THREE.MeshBasicMaterial({ visible: false })); hit.position.y = 1.3; hit.userData.area = id; g.add(hit); pickables.push(hit);
    ring1.add(g); pods[id] = { g, ringMat, beamMat, state: 'normal', inner };
  });

  /* ---- links pod -> car (recomputed every frame because the rings move) ---- */
  const links = {}; const linkPulse = {}; const wp = new THREE.Vector3(), wq = new THREE.Vector3();
  AREAS.forEach(id => { const geo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]); const m = new THREE.LineBasicMaterial({ color: 0x3a4456, transparent: true, opacity: .8 }); const l = new THREE.Line(geo, m); l.frustumCulled = false; world.add(l); links[id] = { l, m, geo };
    const s = new THREE.Mesh(new THREE.SphereGeometry(.09, 10, 10), new THREE.MeshBasicMaterial({ color: 0xffb547 })); s.visible = false; world.add(s); linkPulse[id] = s; });
  function updateLinks() { for (const id of AREAS) { pods[id].g.getWorldPosition(wp); const dir = wq.set(wp.x, 0, wp.z).normalize(); const a = links[id].geo.attributes.position; a.setXYZ(0, wp.x - dir.x * .75, .12, wp.z - dir.z * .75); a.setXYZ(1, dir.x * 2.7, .12, dir.z * 2.7); a.needsUpdate = true; } }

  /* ---- ring 2: 13 specialists ---- */
  const agentNodes = {}; const agentGeo = new THREE.OctahedronGeometry(.3, 0), agentHitGeo = new THREE.SphereGeometry(.62, 8, 8);
  function setAgents(list) {
    for (const k of Object.keys(agentNodes)) { const n = agentNodes[k]; ring2.remove(n.g); world.remove(n.line); n.line.geometry.dispose(); n.line.material.dispose(); n.g.traverse(o => { if (o.material && o.material.dispose) o.material.dispose(); if (o.geometry && o.geometry !== agentGeo && o.geometry !== agentHitGeo) o.geometry.dispose(); }); delete agentNodes[k]; }
    const keep = pickables.filter(x => !x.userData.agent); pickables.length = 0; keep.forEach(x => pickables.push(x));
    const N = list.length;
    list.forEach((a, i) => {
      const ang = -Math.PI / 2 + (i + .5) / N * TAU; const g = new THREE.Group(); g.position.set(Math.cos(ang) * R2, .6, Math.sin(ang) * R2);
      const col = AG_COL[a.status] || AG_COL.monitoring;
      const m = new THREE.Mesh(agentGeo, new THREE.MeshStandardMaterial({ color: 0x1b212b, emissive: col, emissiveIntensity: a.status === 'needs data' ? .3 : .95, roughness: .4, metalness: .3 })); g.add(m);
      const hit = new THREE.Mesh(agentHitGeo, new THREE.MeshBasicMaterial({ visible: false })); hit.userData.agent = a.id; g.add(hit); pickables.push(hit);
      const stem = new THREE.Mesh(new THREE.CylinderGeometry(.02, .02, .6, 6), new THREE.MeshBasicMaterial({ color: col })); stem.position.y = -.3; g.add(stem);
      ring2.add(g);
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]), new THREE.LineBasicMaterial({ color: col, transparent: true, opacity: a.status === 'needs data' ? .22 : .5 })); line.frustumCulled = false; world.add(line);
      agentNodes[a.id] = { g, m, line, dept: a.dept, ang };
    });
    needs = true; kick();
  }
  const wa = new THREE.Vector3(), wb = new THREE.Vector3();
  function updateAgentLines() { for (const k of Object.keys(agentNodes)) { const n = agentNodes[k]; const p = pods[n.dept]; n.g.getWorldPosition(wa); const a = n.line.geometry.attributes.position; if (!p) { a.setXYZ(0, wa.x, .5, wa.z); a.setXYZ(1, wa.x, .5, wa.z); } else { p.g.getWorldPosition(wb); const d = wq.set(wa.x - wb.x, 0, wa.z - wb.z).normalize(); a.setXYZ(0, wa.x, .55, wa.z); a.setXYZ(1, wb.x + d.x * .7, .55, wb.z + d.z * .7); } a.needsUpdate = true; } }
  function agentEmph(id) { for (const k of Object.keys(agentNodes)) agentNodes[k].m.scale.setScalar(k === id ? 1.7 : 1); needs = true; kick(); }

  /* ---- ring 3: ranked opportunities ---- */
  const crystalGeo = new THREE.OctahedronGeometry(1, 0); let crystals = [];
  const ray = new THREE.Raycaster(), ptr = new THREE.Vector2();

  /* ---- camera rig: free orbit (yaw), tilt (pitch), zoom (dist), look-at target ---- */
  const rig = { yaw: .5, pitch: .78, dist: 22, tx: 0, ty: .4, tz: 0 };
  let tween = null, needs = true, anim = null, last = 0, disposed = false, w = 1, h = 1, reduce = !!opts.reduceMotion, hold = 0, visible = true, scrollBoost = 0, lastScrollY = window.scrollY, phase = 0;
  const wideD = () => mobile ? 30 : (w / h < 1.35 ? 27 : 21.5);
  function place() { const cp = Math.cos(rig.pitch); cam.position.set(rig.tx + Math.sin(rig.yaw) * cp * rig.dist, rig.ty + Math.sin(rig.pitch) * rig.dist, rig.tz + Math.cos(rig.yaw) * cp * rig.dist); cam.lookAt(rig.tx, rig.ty, rig.tz); }
  function resize() { const r = canvas.parentElement.getBoundingClientRect(); w = Math.max(200, r.width); h = Math.max(200, r.height); renderer.setSize(w, h, false); cam.aspect = w / h; if (!zoomed) rig.dist = wideD(); cam.updateProjectionMatrix(); place(); needs = true; }
  let zoomed = false;
  const ro = new ResizeObserver(resize); ro.observe(canvas.parentElement);
  function flyTo(t, ms = 650, done) {
    const from = { yaw: rig.yaw, pitch: rig.pitch, dist: rig.dist, tx: rig.tx, ty: rig.ty, tz: rig.tz }; const to = { ...from, ...t };
    let dy = to.yaw - from.yaw; dy = ((dy + Math.PI) % TAU + TAU) % TAU - Math.PI; to.yaw = from.yaw + dy;
    if (reduce) { Object.assign(rig, to); place(); needs = true; done && done(); return; }
    tween = { from, to, t0: performance.now(), ms, done }; kick();
  }
  const pulse = { on: false, ids: [] };
  function kick() { if (!anim && !disposed) anim = requestAnimationFrame(loop); }
  function spinning() { return !reduce && !hold && !tween && visible && !document.hidden; }
  function loop(now) {
    anim = null; if (disposed) return;
    const dt = Math.min(.1, (now - (last || now)) / 1000); last = now;
    let again = false;
    if (tween) { const k = Math.min(1, (now - tween.t0) / tween.ms), e = ease(k); for (const key of Object.keys(tween.to)) rig[key] = tween.from[key] + (tween.to[key] - tween.from[key]) * e; place(); needs = true; if (k >= 1) { const d = tween.done; tween = null; d && d(); } else again = true; }
    if (spinning() || Math.abs(scrollBoost) > .0005) {
      const boost = scrollBoost; scrollBoost *= Math.pow(.02, dt); const sp = spinning() ? 1 : 0; const k = mobile ? .6 : 1;
      const d1 = (sp * .05 * k + boost * .9) * dt, d2 = (-sp * .07 * k - boost * 1.2) * dt, d3 = (sp * .09 * k + boost * 1.6) * dt;
      ring1.rotation.y += d1; ring2.rotation.y += d2; ring3.rotation.y += d3;
      arc.rotation.z -= dt * .9; needs = true; again = true;
    }
    if (pulse.on) { const t = now / 1000; coreGlow.intensity = 5 + 3 * Math.sin(t * 4); coreRing.scale.setScalar(1 + .03 * Math.sin(t * 4));
      for (const id of pulse.ids) { const s = linkPulse[id], L = links[id].geo.attributes.position; s.visible = true; const k = ((t * 1.2 + AREAS.indexOf(id) * .13) % 1); s.position.set(L.getX(0) + (L.getX(1) - L.getX(0)) * k, .16, L.getZ(0) + (L.getZ(1) - L.getZ(0)) * k); }
      needs = true; again = true; }
    if (crystals.length && !reduce) { const t = now / 1000; crystals.forEach((c, i) => { c.mesh.rotation.y = t * .6 + i; c.mesh.position.y = 1.3 + Math.sin(t * 1.2 + i) * .12; }); if (spinning()) needs = true; }
    if (needs) { updateLinks(); updateAgentLines(); renderer.render(scene, cam); needs = false; if (opts.onFrame) opts.onFrame(); }
    if (again || (spinning() && visible)) kick();
  }
  const v3 = new THREE.Vector3();
  function project(id) {
    if (id === 'core') { core.getWorldPosition(v3); v3.y += 2.5; }
    else if (id.startsWith('agent:')) { const n = agentNodes[id.slice(6)]; if (!n) return { x: -99, y: -99, behind: true }; n.g.getWorldPosition(v3); v3.y += .75; }
    else { if (!pods[id]) return { x: -99, y: -99, behind: true }; pods[id].g.getWorldPosition(v3); v3.y += 1.75; }
    v3.project(cam); return { x: (v3.x * .5 + .5) * w, y: (-v3.y * .5 + .5) * h, behind: v3.z > 1 };
  }
  function projectOpp(idx) { const c = crystals[idx]; if (!c) return null; c.mesh.getWorldPosition(v3); v3.project(cam); return { x: (v3.x * .5 + .5) * w, y: (-v3.y * .5 + .5) * h }; }

  /* ---- pointer: click = pick, drag = orbit/tilt, ctrl+wheel or pinch = zoom, page scroll = spin ---- */
  let down = null; const pts = new Map(); let pinch0 = 0, dist0 = 0;
  function pick(ev) { const r = canvas.getBoundingClientRect(); ptr.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(ptr, cam);
    const hits = ray.intersectObjects(crystals.map(c => c.mesh).concat(pickables, [coreHit]), false); if (!hits.length) return null; const o = hits[0].object;
    if (o.userData.opp) return { opp: o.userData.opp }; if (o.userData.agent) return { agent: o.userData.agent }; if (o.userData.area) return { area: o.userData.area }; if (o.userData.core) return { core: true }; return null; }
  canvas.addEventListener('pointerdown', e => { pts.set(e.pointerId, { x: e.clientX, y: e.clientY }); if (pts.size === 2) { const [a, b] = [...pts.values()]; pinch0 = Math.hypot(a.x - b.x, a.y - b.y); dist0 = rig.dist; down = null; return; }
    down = { x: e.clientX, y: e.clientY, yaw: rig.yaw, pitch: rig.pitch, moved: false }; hold++; canvas.setPointerCapture && canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener('pointermove', e => {
    if (pts.has(e.pointerId)) pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pts.size === 2 && pinch0) { const [a, b] = [...pts.values()]; const d = Math.hypot(a.x - b.x, a.y - b.y); rig.dist = Math.max(9, Math.min(34, dist0 * pinch0 / Math.max(20, d))); zoomed = true; place(); needs = true; kick(); return; }
    if (down) { const dx = e.clientX - down.x, dy = e.clientY - down.y; if (Math.abs(dx) + Math.abs(dy) > 6) down.moved = true; if (down.moved) { rig.yaw = down.yaw - dx * .006; rig.pitch = Math.max(.28, Math.min(1.3, down.pitch + dy * .004)); place(); needs = true; kick(); } return; }
    const p = pick(e); canvas.style.cursor = p ? 'pointer' : 'grab'; if (opts.onHover) opts.onHover(p);
  });
  const endp = e => { pts.delete(e.pointerId); if (pts.size < 2) pinch0 = 0; };
  canvas.addEventListener('pointerup', e => { endp(e); const d = down; down = null; if (d) { hold = Math.max(0, hold - 1); if (!d.moved) { const p = pick(e); if (p && opts.onPick) opts.onPick(p); } kick(); } });
  canvas.addEventListener('pointercancel', e => { endp(e); if (down) { down = null; hold = Math.max(0, hold - 1); } });
  canvas.addEventListener('pointerleave', () => { if (opts.onHover) opts.onHover(null); });
  const pe = canvas.parentElement; let hov = false;
  pe.addEventListener('mouseenter', () => { if (!hov) { hov = true; hold++; } }); pe.addEventListener('mouseleave', () => { if (hov) { hov = false; hold = Math.max(0, hold - 1); kick(); } });
  canvas.addEventListener('wheel', e => { if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); rig.dist = Math.max(9, Math.min(34, rig.dist + e.deltaY * .02)); zoomed = true; place(); needs = true; kick(); }, { passive: false });
  canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); if (opts.onLost) opts.onLost(); });
  const onScroll = () => { const y = window.scrollY; const dy = y - lastScrollY; lastScrollY = y; if (reduce || !visible) return; scrollBoost = Math.max(-.6, Math.min(.6, scrollBoost + dy * .0009)); kick(); };
  window.addEventListener('scroll', onScroll, { passive: true });
  const io = new IntersectionObserver(es => { visible = es[0].isIntersecting; if (visible) { needs = true; kick(); } }); io.observe(canvas);
  const onVis = () => { if (!document.hidden) kick(); }; document.addEventListener('visibilitychange', onVis);

  const home = () => ({ tx: 0, ty: .4, tz: 0, dist: wideD(), pitch: .78, yaw: rig.yaw });
  const api = {
    project, projectOpp, pods: AREAS, setAgents, agentEmph,
    focusAgent(id, done) { const n = agentNodes[id]; if (!n) return; n.g.getWorldPosition(v3); zoomed = true; hold++; flyTo({ tx: v3.x * .8, ty: .5, tz: v3.z * .8, dist: mobile ? 14 : 11, pitch: .6, yaw: Math.atan2(v3.x, v3.z) }, 620, () => { hold = Math.max(0, hold - 1); done && done(); }); },
    setReduce(v) { reduce = !!v; if (!reduce) kick(); },
    setTheme(light) { theme.light = light; groundMat.color.set(light ? 0xe4dfd2 : 0x0c0f14); plinthMat.color.set(light ? 0xd4ccba : 0x1b212b); bodyMat.color.set(light ? 0x8f8a7e : 0x2b3442); bodyMat2.color.set(light ? 0xb1aa9a : 0x3b475a); ringLine.color.set(light ? 0xa8a08c : 0x3a4356); pool.material.opacity = light ? .12 : .5; renderer.toneMappingExposure = light ? .95 : 1.05; needs = true; kick(); },
    setData(depts, opps, total) {
      for (const id of AREAS) { const d = depts[id]; const p = pods[id]; const st = d ? d.state : 'off'; p.state = st; const col = STATE_COL[st] || STATE_COL.off;
        p.ringMat.color.setHex(col); p.beamMat.color.setHex(col); p.beamMat.opacity = st === 'opportunity' ? .17 : st === 'attention' ? .26 : 0; p.ringMat.opacity = st === 'off' ? .35 : .95;
        links[id].m.color.setHex(st === 'off' ? 0x2a3140 : col); links[id].m.opacity = st === 'off' ? .5 : .9; }
      for (const c of crystals) { ring3.remove(c.mesh); c.mesh.material.dispose(); }
      crystals = []; const vals = opps.filter(o => o.value).map(o => o.value); const mx = Math.max(1, ...vals);
      const top = opps.filter(o => o.value && pods[o.dept]).slice(0, mobile ? 8 : 12);
      top.forEach((o, i) => { const p = pods[o.dept]; const s = .22 + .42 * Math.sqrt(o.value / mx); const col = STATE_COL[p.state === 'off' || p.state === 'normal' ? 'opportunity' : p.state];
        const m = new THREE.Mesh(crystalGeo, new THREE.MeshStandardMaterial({ color: 0x3a2a08, emissive: col, emissiveIntensity: .8, roughness: .3, metalness: .5 })); m.scale.setScalar(s);
        const ang = -Math.PI / 2 + (i + .25) / top.length * TAU; m.position.set(Math.cos(ang) * R3, 1.3, Math.sin(ang) * R3); m.userData.opp = o.id; ring3.add(m); crystals.push({ mesh: m, id: o.id, base: s }); });
      const on = total > 0; coreGlow.intensity = on ? 4 : 0; coreRingMat.opacity = on ? .85 : .3; needs = true; kick();
    },
    focus(area, done) { const p = pods[area]; if (!p) return; p.g.getWorldPosition(v3); zoomed = true; hold++; flyTo({ tx: v3.x * .85, ty: .5, tz: v3.z * .85, dist: mobile ? 12 : 9, pitch: .62, yaw: Math.atan2(v3.x, v3.z) }, 620, () => { hold = Math.max(0, hold - 1); done && done(); }); },
    reset(done) { zoomed = false; flyTo(home(), 620, done); },
    analyze(on, ids) { pulse.on = on; pulse.ids = ids || AREAS; if (!on) { coreGlow.intensity = 4; coreRing.scale.setScalar(1); for (const id of AREAS) linkPulse[id].visible = false; } needs = true; kick(); },
    emphasize(oppId) { for (const c of crystals) { const on = c.id === oppId; c.mesh.scale.setScalar(c.base * (on ? 1.8 : 1)); c.mesh.material.emissiveIntensity = on ? 1.6 : .8; } needs = true; kick(); },
    render() { needs = true; kick(); }, resize,
    dispose() { disposed = true; if (anim) cancelAnimationFrame(anim); ro.disconnect(); io.disconnect(); window.removeEventListener('scroll', onScroll); document.removeEventListener('visibilitychange', onVis); renderer.dispose(); },
  };
  resize(); api.setTheme(!!opts.light); needs = true; kick();
  return api;
}
