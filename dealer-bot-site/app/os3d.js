/* Dealer Bot OS · 3D command scene (ES module, lazy-loaded by os.js, never required: the 2D map is always the accessible fallback).
   Every object encodes data: 8 pods = the 8 dealership areas (glow = state), the core = total opportunity, small crystals above a pod =
   individual ranked opportunities (size ~ sqrt of their dollar value). Nothing spins for decoration; rendering is on demand. */
import * as THREE from '../vendor/three.module.js';

const AREAS = ['sales', 'leads', 'inventory', 'pricing', 'service', 'fi', 'retention', 'profit', 'calc'];
const STATE_COL = { opportunity: 0xffb547, normal: 0x5fe0b0, attention: 0xff7a6b, off: 0x5a6270 };
const ease = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;

export function webglOK() {
  try { const c = document.createElement('canvas'); return !!(window.WebGLRenderingContext && (c.getContext('webgl2') || c.getContext('webgl'))); } catch { return false; }
}

export function createScene(canvas, opts = {}) {
  if (!webglOK()) throw new Error('no-webgl');
  const mobile = !!opts.mobile;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: !mobile, alpha: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, mobile ? 1.25 : 2));
  renderer.setClearColor(0x000000, 0);
  const scene = new THREE.Scene();
  const cam = new THREE.PerspectiveCamera(mobile ? 46 : 38, 1, .1, 100);
  const theme = { light: false };
  scene.add(new THREE.HemisphereLight(0xdfe8ff, 0x1a1d24, 1.05));
  const sun = new THREE.DirectionalLight(0xffffff, 1.35); sun.position.set(6, 12, 8); scene.add(sun);

  const world = new THREE.Group(); scene.add(world);
  // ground: district disc + ring guides
  const groundMat = new THREE.MeshStandardMaterial({ color: 0x10141b, roughness: .95, metalness: 0 });
  const ground = new THREE.Mesh(new THREE.CylinderGeometry(9.2, 9.4, .2, mobile ? 40 : 72), groundMat); ground.position.y = -.2; world.add(ground);
  const ringLine = new THREE.LineBasicMaterial({ color: 0x2a3140, transparent: true, opacity: .9 });
  for (const r of [3.2, 5.6, 8.2]) { const pts = []; for (let i = 0; i <= 96; i++) { const a = i / 96 * Math.PI * 2; pts.push(new THREE.Vector3(Math.cos(a) * r, 0, Math.sin(a) * r)); }
    const l = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), ringLine); l.position.y = -.09; world.add(l); }

  const plinthMat = new THREE.MeshStandardMaterial({ color: 0x1b212b, roughness: .8, metalness: .1 });
  const bodyMat = new THREE.MeshStandardMaterial({ color: 0x2b3442, roughness: .55, metalness: .25 });
  const bodyMat2 = new THREE.MeshStandardMaterial({ color: 0x3b475a, roughness: .5, metalness: .3 });
  const pods = {}; const pickables = [];
  const RADIUS = 5.6;
  function box(w, h, d, x, y, z, m = bodyMat) { const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); b.position.set(x, y, z); return b; }
  function shape(id, g) { // one recognisable form per area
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
  const ringGeo = new THREE.TorusGeometry(1.5, .045, 8, mobile ? 40 : 72);
  const beamGeo = new THREE.CylinderGeometry(1.42, 1.42, 2.4, mobile ? 24 : 48, 1, true);
  AREAS.forEach((id, i) => {
    const a = -Math.PI / 2 + i / AREAS.length * Math.PI * 2;
    const g = new THREE.Group(); g.position.set(Math.cos(a) * RADIUS, 0, Math.sin(a) * RADIUS); g.userData.area = id; g.rotation.y = -a - Math.PI / 2;
    const pl = new THREE.Mesh(new THREE.CylinderGeometry(1.5, 1.6, .22, mobile ? 24 : 40), plinthMat); pl.position.y = .01; g.add(pl);
    const inner = new THREE.Group(); shape(id, inner); g.add(inner);
    const ringMat = new THREE.MeshBasicMaterial({ color: STATE_COL.normal, transparent: true, opacity: .9 });
    const ring = new THREE.Mesh(ringGeo, ringMat); ring.rotation.x = Math.PI / 2; ring.position.y = .14; g.add(ring);
    const beamMat = new THREE.MeshBasicMaterial({ color: STATE_COL.normal, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false, blending: THREE.AdditiveBlending });
    const beam = new THREE.Mesh(beamGeo, beamMat); beam.position.y = 1.3; g.add(beam);
    const hit = new THREE.Mesh(new THREE.CylinderGeometry(1.7, 1.7, 2.6, 12), new THREE.MeshBasicMaterial({ visible: false })); hit.position.y = 1.2; hit.userData.area = id; g.add(hit); pickables.push(hit);
    world.add(g); pods[id] = { g, ring, ringMat, beam, beamMat, angle: a, state: 'normal', crystals: [], inner };
  });
  // core: total opportunity. Size encodes total relative to the largest single department (relative only, the number itself is shown in HTML)
  const core = new THREE.Group(); world.add(core);
  const coreBase = new THREE.Mesh(new THREE.CylinderGeometry(1.2, 1.4, .3, mobile ? 24 : 48), plinthMat); coreBase.position.y = .05; core.add(coreBase);
  const coreMat = new THREE.MeshStandardMaterial({ color: 0x2a1c05, emissive: 0xffb547, emissiveIntensity: .55, roughness: .35, metalness: .4 });
  // the money engine is a car under a showroom light: body glows amber, glow strength = there is opportunity to act on
  const coreGem = new THREE.Group(); coreGem.position.y = .42; core.add(coreGem);
  const tyreMat = new THREE.MeshStandardMaterial({ color: 0x0a0c10, roughness: .9 }), glassMat = new THREE.MeshStandardMaterial({ color: 0x1d2635, roughness: .15, metalness: .6 });
  const cb = (w, h, d, x, y, z, m) => { const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); b.position.set(x, y, z); coreGem.add(b); return b; };
  cb(2.2, .38, 1.05, 0, .32, 0, coreMat); cb(1.2, .34, .9, -.1, .66, 0, coreMat); cb(1.05, .26, .86, -.1, .68, 0, glassMat); cb(.5, .22, 1.0, .82, .44, 0, coreMat);
  for (const [x, z] of [[-.7, .55], [.7, .55], [-.7, -.55], [.7, -.55]]) { const w = new THREE.Mesh(new THREE.CylinderGeometry(.25, .25, .2, mobile ? 10 : 18), tyreMat); w.rotation.x = Math.PI / 2; w.position.set(x, .2, z); coreGem.add(w); }
  const coreRingMat = new THREE.MeshBasicMaterial({ color: 0xffb547, transparent: true, opacity: .8 });
  const coreRing = new THREE.Mesh(new THREE.TorusGeometry(1.25, .04, 8, 64), coreRingMat); coreRing.rotation.x = Math.PI / 2; coreRing.position.y = .26; core.add(coreRing);
  core.userData.core = true; const coreHit = new THREE.Mesh(new THREE.CylinderGeometry(1.5, 1.5, 2.2, 12), new THREE.MeshBasicMaterial({ visible: false })); coreHit.position.y = 1; coreHit.userData.core = true; core.add(coreHit); pickables.push(coreHit);
  // links pod -> core
  const links = {}; const linkPulse = {};
  AREAS.forEach(id => { const p = pods[id]; const pts = [new THREE.Vector3(p.g.position.x * .82, .05, p.g.position.z * .82), new THREE.Vector3(p.g.position.x * .26, .05, p.g.position.z * .26)];
    const m = new THREE.LineBasicMaterial({ color: 0x3a4456, transparent: true, opacity: .8 }); const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), m); world.add(l); links[id] = { l, m, pts };
    const s = new THREE.Mesh(new THREE.SphereGeometry(.09, 10, 10), new THREE.MeshBasicMaterial({ color: 0xffb547 })); s.visible = false; world.add(s); linkPulse[id] = s; });


  // ---- specialist ring: 13 nodes (one per specialist agent). Colour = status. Line = the department it feeds.
  const AG_COL = { 'opportunity detected': 0xffb547, monitoring: 0x5fe0b0, 'needs data': 0x6b7480 };
  const agentNodes = {}; const agentGeo = new THREE.OctahedronGeometry(.3, 0); const agentHitGeo = new THREE.SphereGeometry(.62, 8, 8);
  function setAgents(list) {
    for (const k of Object.keys(agentNodes)) { const n = agentNodes[k]; world.remove(n.g); n.g.traverse(o => { if (o.material && o.material.dispose) o.material.dispose(); if (o.geometry && o.geometry !== agentGeo && o.geometry !== agentHitGeo) o.geometry.dispose(); }); delete agentNodes[k]; }
    const i2 = pickables.filter(x => !x.userData.agent); pickables.length = 0; i2.forEach(x => pickables.push(x));
    const N = list.length;
    list.forEach((a, i) => {
      const ang = -Math.PI / 2 + (i + .5) / N * Math.PI * 2, r = 8.05; const g = new THREE.Group(); g.position.set(Math.cos(ang) * r, .55, Math.sin(ang) * r);
      const col = AG_COL[a.status] || AG_COL.monitoring;
      const m = new THREE.Mesh(agentGeo, new THREE.MeshStandardMaterial({ color: 0x1b212b, emissive: col, emissiveIntensity: a.status === 'needs data' ? .25 : .9, roughness: .4, metalness: .3 })); g.add(m);
      const hit = new THREE.Mesh(agentHitGeo, new THREE.MeshBasicMaterial({ visible: false })); hit.userData.agent = a.id; g.add(hit); pickables.push(hit);
      const stem = new THREE.Mesh(new THREE.CylinderGeometry(.02, .02, .55, 6), new THREE.MeshBasicMaterial({ color: col })); stem.position.y = -.28; g.add(stem);
      world.add(g);
      const dp = pods[a.dept] ? pods[a.dept].g.position : null; let line = null;
      if (dp) { const pts = [new THREE.Vector3(g.position.x, .5, g.position.z), new THREE.Vector3(dp.x * 1.08, .5, dp.z * 1.08)];
        line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: col, transparent: true, opacity: a.status === 'needs data' ? .25 : .6 })); g.userData.line = line; world.add(line); }
      agentNodes[a.id] = { g, m, line, ang };
    });
    needs = true; kick();
  }
  function agentEmph(id) { for (const k of Object.keys(agentNodes)) { const n = agentNodes[k]; const on = k === id; n.m.scale.setScalar(on ? 1.7 : 1); } needs = true; kick(); }

  const crystalGeo = new THREE.OctahedronGeometry(1, 0);
  let crystals = [];
  const ray = new THREE.Raycaster(), ptr = new THREE.Vector2();

  // camera rig: yaw/zoom user control + focus tweens
  const rig = { yaw: 0, dist: 15.5, height: 10.5, tx: 0, ty: 0, tz: 0, ty0: 0 };
  let tween = null, needs = true, anim = null, last = 0, disposed = false, w = 1, h = 1, reduce = !!opts.reduceMotion;
  function place() { const y = rig.yaw; cam.position.set(rig.tx + Math.sin(y) * rig.dist, rig.height, rig.tz + Math.cos(y) * rig.dist); cam.lookAt(rig.tx, rig.ty, rig.tz); }
  function resize() { const r = canvas.parentElement.getBoundingClientRect(); w = Math.max(200, r.width); h = Math.max(200, r.height); renderer.setSize(w, h, false); cam.aspect = w / h;
    rig.dist = mobile ? 20 : (w / h < 1.4 ? 18.5 : 15.5); cam.updateProjectionMatrix(); place(); needs = true; }
  const ro = new ResizeObserver(resize); ro.observe(canvas.parentElement);

  function flyTo(t, ms = 650, done) {
    const from = { yaw: rig.yaw, dist: rig.dist, height: rig.height, tx: rig.tx, ty: rig.ty, tz: rig.tz };
    if (reduce) { Object.assign(rig, t); place(); needs = true; done && done(); return; }
    tween = { from, to: { ...from, ...t }, t0: performance.now(), ms, done }; kick();
  }
  function kick() { if (!anim) anim = requestAnimationFrame(loop); }
  function loop(now) {
    anim = null; if (disposed) return;
    let again = false;
    if (tween) { const k = Math.min(1, (now - tween.t0) / tween.ms), e = ease(k); for (const key of Object.keys(tween.to)) rig[key] = tween.from[key] + (tween.to[key] - tween.from[key]) * e; place(); needs = true;
      if (k >= 1) { const d = tween.done; tween = null; d && d(); } else again = true; }
    if (pulse.on) { const t = now / 1000; coreMat.emissiveIntensity = .55 + .35 * Math.sin(t * 4); coreRing.scale.setScalar(1 + .06 * Math.sin(t * 4)); coreGem.rotation.y += .012;
      for (const id of pulse.ids) { const s = linkPulse[id], L = links[id]; s.visible = true; const k = ((t * 1.2 + AREAS.indexOf(id) * .13) % 1); s.position.lerpVectors(L.pts[0], L.pts[1], k); }
      needs = true; again = true; }
    if (needs) { renderer.render(scene, cam); needs = false; emitFrame(); }
    if (again) kick();
  }
  const pulse = { on: false, ids: [] };
  function emitFrame() { if (opts.onFrame) opts.onFrame(); }
  function project(id) { // screen position (px in the canvas box) of an area's label anchor
    const v = new THREE.Vector3(); if (id === 'core') core.getWorldPosition(v), v.y += 2.4; else if (id.startsWith('agent:')) { const n = agentNodes[id.slice(6)]; if (!n) return { x: -99, y: -99, behind: true }; n.g.getWorldPosition(v); v.y += .7; } else { pods[id].g.getWorldPosition(v); v.y += 1.9; }
    v.project(cam); return { x: (v.x * .5 + .5) * w, y: (-v.y * .5 + .5) * h, behind: v.z > 1 };
  }
  function projectOpp(idx) { const c = crystals[idx]; if (!c) return null; const v = new THREE.Vector3(); c.mesh.getWorldPosition(v); v.project(cam); return { x: (v.x * .5 + .5) * w, y: (-v.y * .5 + .5) * h }; }

  // ---- pointer: click = pick, drag = rotate, wheel = zoom
  let down = null;
  function pick(ev) { const r = canvas.getBoundingClientRect(); ptr.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(ptr, cam);
    const cs = crystals.map(c => c.mesh); const hits = ray.intersectObjects(cs.concat(pickables), false); if (!hits.length) return null; const o = hits[0].object;
    if (o.userData.opp) return { opp: o.userData.opp }; if (o.userData.agent) return { agent: o.userData.agent }; if (o.userData.area) return { area: o.userData.area }; if (o.userData.core) return { core: true }; return null; }
  canvas.addEventListener('pointerdown', e => { down = { x: e.clientX, y: e.clientY, yaw: rig.yaw, moved: false }; canvas.setPointerCapture && canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener('pointermove', e => {
    if (down) { const dx = e.clientX - down.x; if (Math.abs(dx) > 5) down.moved = true; if (down.moved) { rig.yaw = Math.max(-.9, Math.min(.9, down.yaw - dx * .006)); place(); needs = true; kick(); } return; }
    const p = pick(e); canvas.style.cursor = p ? 'pointer' : 'grab'; if (opts.onHover) opts.onHover(p);
  });
  canvas.addEventListener('pointerup', e => { const d = down; down = null; if (d && !d.moved) { const p = pick(e); if (p && opts.onPick) opts.onPick(p); } });
  canvas.addEventListener('pointerleave', () => { if (opts.onHover) opts.onHover(null); });
  canvas.addEventListener('wheel', e => { if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); rig.dist = Math.max(9, Math.min(24, rig.dist + e.deltaY * .01)); place(); needs = true; kick(); }, { passive: false });
  canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); if (opts.onLost) opts.onLost(); });
  const io = new IntersectionObserver(es => { if (es[0].isIntersecting) { needs = true; kick(); } }); io.observe(canvas);

  const api = {
    project, projectOpp, pods: AREAS, setAgents, agentEmph,
    focusAgent(id, done) { const n = agentNodes[id]; if (!n) return; const p = n.g.position; flyTo({ tx: p.x * .8, ty: .4, tz: p.z * .8, dist: mobile ? 13 : 10, height: 5.2, yaw: Math.max(-.9, Math.min(.9, Math.atan2(p.x, p.z) * .6)) }, 620, done); },
    setReduce(v) { reduce = !!v; },
    setTheme(light) {
      theme.light = light; groundMat.color.set(light ? 0xe6e0d2 : 0x10141b); plinthMat.color.set(light ? 0xd4ccba : 0x1b212b); bodyMat.color.set(light ? 0x8f8a7e : 0x2b3442); bodyMat2.color.set(light ? 0xb1aa9a : 0x3b475a);
      ringLine.color.set(light ? 0xbdb5a3 : 0x2a3140); needs = true; kick();
    },
    setData(depts, opps, total) {
      // states -> glow
      for (const id of AREAS) { const d = depts[id]; const p = pods[id]; const st = d ? d.state : 'off'; p.state = st; const col = STATE_COL[st] || STATE_COL.off;
        p.ringMat.color.setHex(col); p.beamMat.color.setHex(col); p.beamMat.opacity = st === 'opportunity' ? .16 : st === 'attention' ? .24 : 0; p.ringMat.opacity = st === 'off' ? .35 : .95;
        links[id].m.color.setHex(st === 'off' ? 0x2a3140 : col); links[id].m.opacity = st === 'off' ? .5 : .9; }
      // crystals = ranked opportunities that have a value
      for (const c of crystals) { c.mesh.parent && c.mesh.parent.remove(c.mesh); c.mesh.material.dispose(); }
      crystals = []; const vals = opps.filter(o => o.value).map(o => o.value); const mx = Math.max(1, ...vals);
      const perPod = {};
      opps.slice(0, 16).forEach(o => { const p = pods[o.dept]; if (!p || !o.value) return; const k = (perPod[o.dept] = (perPod[o.dept] || 0) + 1) - 1; if (k > 3) return;
        const s = .16 + .3 * Math.sqrt(o.value / mx); const m = new THREE.Mesh(crystalGeo, new THREE.MeshStandardMaterial({ color: 0x3a2a08, emissive: STATE_COL[p.state === 'off' ? 'normal' : (p.state === 'normal' ? 'opportunity' : p.state)], emissiveIntensity: .75, roughness: .3, metalness: .5 }));
        m.scale.setScalar(s); const ang = k * 1.7; m.position.set(Math.cos(ang) * .8, 1.75 + s + k * .05, Math.sin(ang) * .8); m.userData.opp = o.id; p.g.add(m); crystals.push({ mesh: m, id: o.id, base: s }); });
      const on = total > 0; coreMat.emissiveIntensity = on ? .7 : .12; coreGem.scale.setScalar(.9); needs = true; kick();
    },
    focus(area, done) { const p = pods[area]; if (!p) return; const gp = p.g.position; flyTo({ tx: gp.x * .78, ty: .6, tz: gp.z * .78, dist: mobile ? 11 : 8.6, height: 5.4, yaw: Math.max(-.9, Math.min(.9, Math.atan2(gp.x, gp.z) * .5)) }, 620, done); },
    reset(done) { flyTo({ tx: 0, ty: 0, tz: 0, dist: mobile ? 20 : (w / h < 1.4 ? 18.5 : 15.5), height: 10.5, yaw: 0 }, 620, done); },
    analyze(on, ids) { pulse.on = on; pulse.ids = ids || AREAS; if (!on) { coreMat.emissiveIntensity = .7; coreRing.scale.setScalar(1); for (const id of AREAS) linkPulse[id].visible = false; } needs = true; kick(); },
    emphasize(oppId) { for (const c of crystals) { const on = c.id === oppId; c.mesh.scale.setScalar(c.base * (on ? 1.9 : 1)); c.mesh.material.emissiveIntensity = on ? 1.6 : .75; } needs = true; kick(); },
    render() { needs = true; kick(); }, resize,
    dispose() { disposed = true; ro.disconnect(); io.disconnect(); renderer.dispose(); },
  };
  resize(); api.setTheme(!!opts.light); needs = true; kick();
  return api;
}
