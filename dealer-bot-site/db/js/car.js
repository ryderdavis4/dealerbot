// Procedural mid-engine sports car + studio scene. Everything built from Three.js primitives.
import * as THREE from 'three';

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const lerp = (a, b, t) => a + (b - a) * t;
const smoothstep = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const smax = (a, b, k) => 0.5 * (a + b + Math.sqrt((a - b) * (a - b) + k * k));
const gauss = (x, c, w) => Math.exp(-(((x - c) / w) ** 2));

// Monotone cubic (Fritsch–Carlson) interpolation through [x,y] keys.
function monotone(keys) {
  const n = keys.length, xs = keys.map(k => k[0]), ys = keys.map(k => k[1]);
  const d = [], m = new Array(n);
  for (let i = 0; i < n - 1; i++) d.push((ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]));
  m[0] = d[0]; m[n - 1] = d[n - 2];
  for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
  for (let i = 0; i < n - 1; i++) {
    if (d[i] === 0) { m[i] = m[i + 1] = 0; continue; }
    const a = m[i] / d[i], b = m[i + 1] / d[i], s = a * a + b * b;
    if (s > 9) { const t = 3 / Math.sqrt(s); m[i] = t * a * d[i]; m[i + 1] = t * b * d[i]; }
  }
  return x => {
    if (x <= xs[0]) return ys[0];
    if (x >= xs[n - 1]) return ys[n - 1];
    let i = 0; while (x > xs[i + 1]) i++;
    const h = xs[i + 1] - xs[i], t = (x - xs[i]) / h, t2 = t * t, t3 = t2 * t;
    return (2 * t3 - 3 * t2 + 1) * ys[i] + (t3 - 2 * t2 + t) * h * m[i] + (-2 * t3 + 3 * t2) * ys[i + 1] + (t3 - t2) * h * m[i + 1];
  };
}

// ---------------------------------------------------------------- body profile (x: length, front = +x)
const X0 = -2.30, X1 = 2.32;
const WH = { fx: 1.42, rx: -1.30, fr: 0.335, rr: 0.352, ft: 0.815, rt: 0.83, fw: 0.25, rw: 0.31, far: 0.405, rar: 0.43 };
const fYd0 = monotone([[-2.30, 0.9], [-2.12, 0.955], [-1.6, 0.965], [-1.1, 0.945], [-0.6, 0.90], [0.0, 0.85], [0.6, 0.80], [1.0, 0.755], [1.6, 0.69], [2.05, 0.585], [2.32, 0.43]]);
const fYd = x => fYd0(x) + 0.055 * gauss(x, WH.fx, 0.42) + 0.035 * gauss(x, WH.rx, 0.5);
const fCrown = x => 0.05 - 0.075 * gauss(x, 1.45, 0.55) - 0.022 * gauss(x, -1.35, 0.5);
const fYb = monotone([[-2.30, 0.34], [-2.1, 0.2], [-1.8, 0.14], [1.9, 0.13], [2.2, 0.15], [2.32, 0.21]]);
const fYs = monotone([[-2.3, 0.66], [-1.3, 0.66], [-0.6, 0.58], [0.4, 0.54], [1.4, 0.55], [2.0, 0.48], [2.32, 0.38]]);
const fW = monotone([[-2.30, 0.84], [-2.2, 0.93], [-1.9, 0.985], [-1.35, 1.0], [-0.85, 0.975], [-0.45, 0.93], [0.2, 0.925], [0.9, 0.94], [1.42, 0.955], [1.85, 0.935], [2.12, 0.86], [2.25, 0.76], [2.32, 0.62]]);
const fCan0 = monotone([[-1.95, 0.86], [-1.5, 0.99], [-1.0, 1.11], [-0.5, 1.19], [-0.05, 1.215], [0.28, 1.19], [0.6, 1.05], [0.9, 0.84], [1.12, 0.66]]);
const fCan = x => (x < -1.95 || x > 1.12) ? 0 : fCan0(x);

function intakeDepth(x, y) {
  const bx = smoothstep(-0.9, -0.8, x) * (1 - smoothstep(-0.42, -0.3, x));
  if (bx <= 0) return 0;
  const ybot = 0.46 + (x + 0.86) * 0.35, ytop = 0.84 - (x + 0.86) * 0.1;
  const by = smoothstep(ybot, ybot + 0.06, y) * (1 - smoothstep(ytop - 0.06, ytop, y));
  return 0.075 * bx * by;
}

function section(x) {
  const W = fW(x), yd = fYd(x), c = fCrown(x);
  let yb = fYb(x);
  for (const [wx, ar, ay] of [[WH.fx, WH.far, WH.fr], [WH.rx, WH.rar, WH.rr]]) {
    const dx = x - wx;
    const adx = Math.abs(dx), ext = 0.075;
    if (adx < ar) yb = Math.max(yb, ay + Math.sqrt(ar * ar - dx * dx));
    else if (adx < ar + ext) yb = Math.max(yb, lerp(ay, yb, smoothstep(ar, ar + ext, adx)));
  }
  const span = yd - yb;
  const ys = clamp(fYs(x), yb + 0.3 * span, yd - 0.3 * span);
  const deck = yd + c, can = fCan(x);
  const top = smax(deck, can, 0.04);
  const g = smoothstep(0.0, 0.1, can - deck);
  const pts = [
    [0, yb], [W * 0.78, yb], [W * 0.965, yb + Math.min(0.05, (ys - yb) * 0.35)], [W, ys],
    [W * 0.945, lerp(ys, yd, 0.6)], [W * 0.84, yd],
    [lerp(W * 0.64, Math.min(0.70, W * 0.76), g), lerp(yd + 0.7 * c, yd + 0.015, g)],
    [lerp(W * 0.42, 0.60, g), lerp(yd + 0.93 * c, top - 0.08, g)],
    [lerp(W * 0.2, 0.33, g), lerp(yd + c, top - 0.012, g)],
    [0, top],
  ];
  return { pts, g, yd, yb, top };
}

const M = 40, N = 240, R = 2 * M;

function buildBody() {
  const curve = new THREE.CatmullRomCurve3([], false, 'centripetal');
  const pos = [], info = [];
  for (let i = 0; i < N; i++) {
    const x = X0 + (X1 - X0) * i / (N - 1);
    const s = section(x);
    curve.points = s.pts.map(p => new THREE.Vector3(p[0], p[1], 0));
    const half = curve.getPoints(M);
    const ring = half.map(p => {
      let z = p.x;
      return [Math.max(0, z), p.y];
    });
    info.push({ x, g: s.g, yd: s.yd, top: s.top, ring });
    for (let k = 0; k < R; k++) {
      const [z, y] = k <= M ? ring[k] : ring[R - k];
      pos.push(x, y, k <= M ? z : -z);
    }
  }
  const groups = [[], [], []]; // paint, glass, trim
  const P = (v) => [pos[v * 3], pos[v * 3 + 1], pos[v * 3 + 2]];
  const classify = (a, b, c, capSide = 0) => {
    const A = P(a), B = P(b), C = P(c);
    const cx = (A[0] + B[0] + C[0]) / 3, cy = (A[1] + B[1] + C[1]) / 3, cz = (A[2] + B[2] + C[2]) / 3;
    const u = [B[0] - A[0], B[1] - A[1], B[2] - A[2]], v = [C[0] - A[0], C[1] - A[1], C[2] - A[2]];
    const n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
    const nl = Math.hypot(...n) || 1; const ny = n[1] / nl;
    if (capSide === 1) return cy < 0.34 ? 2 : 0;
    if (capSide === -1) return cy < 0.6 ? 2 : 0;
    const yd = fYd(cx);
    const can = fCan(cx), deck = yd + fCrown(cx);
    const g = smoothstep(0.0, 0.1, can - deck);
    if (g > 0.35 && cy > yd + 0.012) return 1;
    if (ny < -0.6) return 2;
    if (cy < 0.235) return 2;
    if (cx > 2.2 && cy < 0.33) return 2;
    if (cx < -2.18 && cy < 0.5 && n[0] / nl < -0.5) return 2;
    return 0;
  };
  const vi = (i, k) => i * R + (k % R);
  for (let i = 0; i < N - 1; i++) {
    for (let k = 0; k < R; k++) {
      const a = vi(i, k), b = vi(i + 1, k), c = vi(i + 1, k + 1), d = vi(i, k + 1);
      const m = classify(a, b, c);
      groups[m].push(a, b, c, a, c, d);
    }
  }
  // caps (duplicated vertices so normals stay flat)
  const capBase = pos.length / 3;
  const addCap = (i, side) => {
    const start = pos.length / 3;
    let cy = 0; for (let k = 0; k < R; k++) cy += pos[vi(i, k) * 3 + 1];
    cy /= R;
    for (let k = 0; k < R; k++) { const v = vi(i, k); pos.push(pos[v * 3], pos[v * 3 + 1], pos[v * 3 + 2]); }
    const ci = pos.length / 3; pos.push(info[i].x, cy, 0);
    for (let k = 0; k < R; k++) {
      const p = start + k, q = start + ((k + 1) % R);
      const tri = side < 0 ? [ci, p, q] : [ci, q, p];
      groups[classify(...tri, side)].push(...tri);
    }
  };
  addCap(0, -1); addCap(N - 1, 1);
  void capBase;
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  const idx = [];
  groups.forEach((gr, m) => { geo.addGroup(idx.length, gr.length, m); idx.push(...gr); });
  geo.setIndex(idx);
  geo.computeVertexNormals();
  return { geo, info, vi };
}

// ---------------------------------------------------------------- wheel
function makeWheel(Rt, w, rimR, mats) {
  const g = new THREE.Group();
  const prof = [[rimR + 0.004, -w / 2], [Rt - 0.045, -w / 2], [Rt - 0.012, -w / 2 + 0.02], [Rt, -w / 2 + 0.06], [Rt, w / 2 - 0.06], [Rt - 0.012, w / 2 - 0.02], [Rt - 0.045, w / 2], [rimR + 0.004, w / 2]]
    .map(([r, y]) => new THREE.Vector2(r, y));
  const tire = new THREE.Mesh(new THREE.LatheGeometry(prof, 72), mats.tire);
  tire.rotation.x = Math.PI / 2; g.add(tire);
  const barrel = new THREE.Mesh(new THREE.CylinderGeometry(rimR, rimR, w * 0.92, 56, 1, true), mats.darkMetal);
  barrel.rotation.x = Math.PI / 2; g.add(barrel);
  const face = w / 2 - 0.018;
  const lip = new THREE.Mesh(new THREE.TorusGeometry(rimR - 0.004, 0.011, 10, 72), mats.rim);
  lip.position.z = face; g.add(lip);
  const inner = new THREE.Mesh(new THREE.CircleGeometry(rimR, 48), mats.void);
  inner.position.z = -w * 0.2; g.add(inner);
  const disc = new THREE.Mesh(new THREE.CylinderGeometry(rimR * 0.8, rimR * 0.8, 0.026, 56), mats.brake);
  disc.rotation.x = Math.PI / 2; disc.position.z = face - 0.1; g.add(disc);
  const cal = new THREE.Mesh(new THREE.BoxGeometry(0.075, 0.16, 0.06), mats.caliper);
  cal.position.set(-rimR * 0.6, rimR * 0.28, face - 0.07); cal.rotation.z = -0.45; g.add(cal);
  const spokeLen = rimR - 0.05;
  for (let s = 0; s < 5; s++) {
    for (const off of [-0.11, 0.11]) {
      const a = s * Math.PI * 2 / 5 + off;
      const sp = new THREE.Mesh(new THREE.BoxGeometry(spokeLen, 0.024, 0.028), mats.rim);
      const r = 0.05 + spokeLen / 2;
      sp.position.set(Math.cos(a) * r, Math.sin(a) * r, face - 0.022);
      sp.rotation.z = a + (off > 0 ? -0.07 : 0.07);
      sp.rotation.y = 0.12; // slight concavity
      g.add(sp);
    }
  }
  const hub = new THREE.Mesh(new THREE.CylinderGeometry(0.058, 0.064, 0.04, 40), mats.rim);
  hub.rotation.x = Math.PI / 2; hub.position.z = face - 0.03; g.add(hub);
  const cap = new THREE.Mesh(new THREE.CylinderGeometry(0.034, 0.034, 0.012, 32), mats.trim);
  cap.rotation.x = Math.PI / 2; cap.position.z = face - 0.006; g.add(cap);
  return g;
}

function radialTexture(stops, size = 256) {
  const c = document.createElement('canvas'); c.width = c.height = size;
  const x = c.getContext('2d');
  const gr = x.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  stops.forEach(([o, col]) => gr.addColorStop(o, col));
  x.fillStyle = gr; x.fillRect(0, 0, size, size);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

function studioEnvironment(renderer) {
  const s = new THREE.Scene();
  s.background = new THREE.Color(0x020202);
  const box = (w, h, I, p, look) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(I, I, I), side: THREE.DoubleSide }));
    m.position.set(...p); m.lookAt(...look); s.add(m);
  };
  box(9, 2.4, 3.2, [0, 6, 0], [0, 0, 0]);          // overhead softbox
  box(9, 0.35, 5, [0, 5.6, 2.2], [0, 0, 0]);       // overhead strip (front)
  box(9, 0.35, 5, [0, 5.6, -2.2], [0, 0, 0]);      // overhead strip (rear)
  box(0.5, 3.5, 3, [7, 2.2, 3], [0, 1, 0]);        // side strips
  box(0.5, 3.5, 3, [-7, 2.2, 3], [0, 1, 0]);
  box(0.5, 3.5, 2, [7, 2.2, -3], [0, 1, 0]);
  box(0.5, 3.5, 2, [-7, 2.2, -3], [0, 1, 0]);
  box(10, 0.25, 2.2, [0, 1.4, 8], [0, 1, 0]);      // low horizon line front
  box(10, 0.25, 1.6, [0, 1.4, -8], [0, 1, 0]);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(40, 40), new THREE.MeshBasicMaterial({ color: 0x050505 }));
  floor.rotation.x = -Math.PI / 2; floor.position.y = -0.2; s.add(floor);
  const pm = new THREE.PMREMGenerator(renderer);
  const tex = pm.fromScene(s, 0.02).texture;
  pm.dispose();
  return tex;
}

export const HOTSPOTS = [
  { key: 'pricing', label: 'Your price vs exact matches', local: [1.78, 0.735, 0.0], normal: [1, 0.5, 0], yaw: -0.75 },
  { key: 'pricing', label: 'Window-sticker match', local: [0.12, 0.64, 0.95], normal: [0, 0.15, 1], yaw: -0.3 },
  { key: 'pricing', label: 'Not a match: option diff', tile: 'not_comparable', local: [0.12, 0.64, -0.95], normal: [0, 0.15, -1], yaw: Math.PI + 0.3 },
  { key: 'pricing', label: 'Rival moves', tab: 'moves', local: [-1.32, 0.92, 1.0], normal: [0, 0.35, 1], yaw: 0.55 },
  { key: 'pricing', label: 'Shopper drive-over gap', tile: 'drive', local: [-1.32, 0.92, -1.0], normal: [0, 0.35, -1], yaw: Math.PI - 0.55 },
  { key: 'pricing', label: 'Manager approval', tab: 'drafts', local: [-0.15, 1.24, 0], normal: null, yaw: null },
  { key: 'pricing', label: 'What to discount', tile: 'discount', local: [1.05, 0.79, 0.42], normal: [0.15, 1, 0], yaw: -0.6 },
  { key: 'crm', label: 'CRM hookup', local: [0.5, 1.0, -0.38], normal: [0.55, 1, 0], yaw: -0.45 },
  { key: 'pricing', label: 'What to mark up', tile: 'markup', local: [-1.72, 0.99, 0.0], normal: [-0.4, 1, 0], yaw: Math.PI + 0.5 },
  { key: 'pricing', label: 'Above market', tile: 'higher', local: [1.42, 0.36, 0.93], normal: [0, 0.1, 1], yaw: -0.2 },
  { key: 'posts', label: 'Scheduled posts', local: [-0.55, 0.42, -0.95], normal: [0, 0, -1], yaw: Math.PI + 0.1 },
  { key: 'pricing', label: 'No sticker: can\'t verify', tile: 'unverified', local: [-2.22, 0.66, 0.0], normal: [-1, 0.2, 0], yaw: Math.PI + 0.25 },
  { key: 'onboarding', label: 'Connect your store', local: [2.18, 0.46, 0.45], normal: [1, 0, 0.35], yaw: -0.95 },
  { key: 'pricing', label: 'Below market', tile: 'lower', local: [-1.3, 0.36, 0.93], normal: [0, 0.1, 1], yaw: 0.6 },
  { key: 'pricing', label: 'At market', tile: 'at_market', local: [0.6, 0.44, -0.95], normal: [0, 0, -1], yaw: Math.PI - 0.1 },
];

export function initCar({ container, canvas, reduced = false, onFrame }) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: 'high-performance' });
  if (!renderer.getContext()) throw new Error('no webgl');
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.setClearColor(0x000000, 1);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x000000);
  scene.fog = new THREE.Fog(0x000000, 12.5, 18.5);
  scene.environment = studioEnvironment(renderer);

  const camera = new THREE.PerspectiveCamera(26, 1, 0.1, 100);

  // materials (monochrome)
  const mats = {
    paint: new THREE.MeshPhysicalMaterial({ color: 0xbfc0c5, metalness: 0.65, roughness: 0.28, clearcoat: 1, clearcoatRoughness: 0.04, envMapIntensity: 1.3 }),
    glass: new THREE.MeshPhysicalMaterial({ color: 0x040405, metalness: 0.3, roughness: 0.04, clearcoat: 1, clearcoatRoughness: 0.02, envMapIntensity: 1.6 }),
    trim: new THREE.MeshStandardMaterial({ color: 0x0c0c0d, metalness: 0.25, roughness: 0.42, envMapIntensity: 0.9 }),
    tire: new THREE.MeshStandardMaterial({ color: 0x111112, metalness: 0, roughness: 0.82, side: THREE.DoubleSide }),
    rim: new THREE.MeshStandardMaterial({ color: 0xd9d9dd, metalness: 1, roughness: 0.2, envMapIntensity: 1.3 }),
    darkMetal: new THREE.MeshStandardMaterial({ color: 0x1c1c1f, metalness: 0.85, roughness: 0.45, side: THREE.DoubleSide }),
    brake: new THREE.MeshStandardMaterial({ color: 0x3a3a3e, metalness: 0.9, roughness: 0.35 }),
    caliper: new THREE.MeshStandardMaterial({ color: 0xe8e8ea, metalness: 0.2, roughness: 0.35 }),
    void: new THREE.MeshBasicMaterial({ color: 0x000000, side: THREE.DoubleSide }),
    led: new THREE.MeshBasicMaterial({ color: 0xffffff, toneMapped: false }),
    ledSoft: new THREE.MeshBasicMaterial({ color: 0xdedede, toneMapped: false }),
    glow: new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.16, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }),
    lens: new THREE.MeshPhysicalMaterial({ color: 0x050505, metalness: 0.5, roughness: 0.1, clearcoat: 1 }),
  };

  const car = new THREE.Group();
  const { geo, info, vi } = buildBody();
  const body = new THREE.Mesh(geo, [mats.paint, mats.glass, mats.trim]);
  car.add(body);

  // chassis tub + wheel-well liners (hide see-through under raised arch sections)
  const tub = new THREE.Mesh(new THREE.BoxGeometry(3.9, 0.5, 1.2), mats.void);
  tub.position.set(0.05, 0.36, 0); car.add(tub);
  for (const [wx, ar, ay] of [[WH.fx, WH.far, WH.fr], [WH.rx, WH.rar, WH.rr]]) {
    for (const sz of [1, -1]) {
      const liner = new THREE.Mesh(new THREE.CircleGeometry(ar, 40), mats.void);
      liner.position.set(wx, ay, sz * 0.6); car.add(liner);
    }
  }

  // wheels
  const posAttr = geo.getAttribute('position'), nrmAttr = geo.getAttribute('normal');
  for (const [wx, Rt, w, rimR, tr] of [[WH.fx, WH.fr, WH.fw, 0.243, WH.ft], [WH.rx, WH.rr, WH.rw, 0.256, WH.rt]]) {
    for (const sz of [1, -1]) {
      const wh = makeWheel(Rt, w, rimR, mats);
      wh.position.set(wx, Rt, sz * tr);
      if (sz < 0) wh.rotation.y = Math.PI;
      car.add(wh);
    }
  }

  // surface sampler for light strips
  const surf = (i, j, off = 0.006, side = 1) => {
    const k = side > 0 ? j : R - j;
    const v = vi(i, k);
    const p = new THREE.Vector3().fromBufferAttribute(posAttr, v);
    const n = new THREE.Vector3().fromBufferAttribute(nrmAttr, v);
    return p.addScaledVector(n, off);
  };
  const stationAt = x => clamp(Math.round((x - X0) / (X1 - X0) * (N - 1)), 0, N - 1);
  const tube = (pts, r, mat) => new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 64, r, 8, false), mat);

  // headlights: angular strip wrapping the front corners
  for (const side of [1, -1]) {
    const lensPts = [], ledPts = [];
    for (let t = 0; t <= 1.0001; t += 0.1) {
      const x = lerp(1.72, 2.27, t);
      const j = lerp(21.5, 17.2, t);
      const i = stationAt(x);
      const j0 = Math.floor(j), f = j - j0;
      const a = surf(i, j0, 0.004, side), b = surf(i, j0 + 1, 0.004, side);
      lensPts.push(a.clone().lerp(b, f));
      const a2 = surf(i, j0, 0.02, side), b2 = surf(i, j0 + 1, 0.02, side);
      ledPts.push(a2.clone().lerp(b2, f).add(new THREE.Vector3(0, 0.016, 0)));
    }
    car.add(tube(lensPts, 0.021, mats.lens));
    car.add(tube(ledPts, 0.0095, mats.led));
    car.add(tube(ledPts, 0.03, mats.glow));
  }
  // taillight bar across the tail
  {
    const x = X0 - 0.006;
    const bar = [];
    for (let z = -0.74; z <= 0.7401; z += 0.148) bar.push(new THREE.Vector3(x, 0.865 + 0.012 * (Math.abs(z) / 0.74) ** 2, z));
    car.add(tube(bar, 0.0075, mats.ledSoft));
    car.add(tube(bar, 0.026, mats.glow));
    for (const s of [1, -1]) {
      const blk = [new THREE.Vector3(x, 0.84, s * 0.42), new THREE.Vector3(x, 0.875, s * 0.62), new THREE.Vector3(x - 0.02, 0.88, s * 0.76)];
      car.add(tube(blk, 0.012, mats.led));
      car.add(tube(blk, 0.04, mats.glow));
    }
  }
  // side intake: smooth black patch sampled from the body surface inside the intake outline
  const sideZ = (x, y) => {
    const f = (x - X0) / (X1 - X0) * (N - 1), i0 = clamp(Math.floor(f), 0, N - 2), ft = f - i0;
    const zAt = i => { const ring = info[i].ring; for (let j = 2; j < M; j++) { const [z1, y1] = ring[j], [z2, y2] = ring[j + 1]; if ((y - y1) * (y - y2) <= 0 && y2 !== y1 && z1 > 0.4) return lerp(z1, z2, (y - y1) / (y2 - y1)); } return null; };
    const a = zAt(i0), b = zAt(i0 + 1); return a == null || b == null ? null : lerp(a, b, ft);
  };
  {
    const NX = 40, NY = 14, verts = [], ids = [];
    const x0 = -0.84, x1 = -0.34;
    for (let a = 0; a <= NX; a++) {
      const x = lerp(x0, x1, a / NX);
      const ybot = 0.46 + (x + 0.86) * 0.35 + 0.035, ytop = 0.84 - (x + 0.86) * 0.1 - 0.035;
      const taper = Math.pow(a / NX, 2.2); // blade narrows toward the front
      const yb2 = lerp(ybot, (ybot + ytop) / 2 - 0.01, taper), yt2 = lerp(ytop, (ybot + ytop) / 2 + 0.01, taper);
      for (let c = 0; c <= NY; c++) {
        const y = lerp(yb2, yt2, c / NY);
        const z = (sideZ(x, y) ?? 0.9) + 0.004;
        verts.push(x, y, z);
      }
    }
    for (let a = 0; a < NX; a++) for (let c = 0; c < NY; c++) { const p = a * (NY + 1) + c, q = p + NY + 1; ids.push(p, p + 1, q, q, p + 1, q + 1); }
    const g1 = new THREE.BufferGeometry(); g1.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3)); g1.setIndex(ids); g1.computeVertexNormals();
    const mirrored = verts.slice(); for (let k = 2; k < mirrored.length; k += 3) mirrored[k] *= -1;
    const g2 = new THREE.BufferGeometry(); g2.setAttribute('position', new THREE.Float32BufferAttribute(mirrored, 3)); g2.setIndex(ids.slice()); g2.computeVertexNormals();
    const intakeMat = mats.trim.clone(); intakeMat.side = THREE.DoubleSide; intakeMat.polygonOffset = true; intakeMat.polygonOffsetFactor = -2;
    car.add(new THREE.Mesh(g1, intakeMat), new THREE.Mesh(g2, intakeMat));
  }
  // quad exhaust
  for (const z of [-0.2, -0.07, 0.07, 0.2]) {
    const tip = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.04, 0.08, 28, 1, true), mats.rim);
    tip.rotation.z = Math.PI / 2; tip.position.set(X0 - 0.01, 0.4, z); car.add(tip);
    const hole = new THREE.Mesh(new THREE.CircleGeometry(0.034, 24), mats.void);
    hole.rotation.y = -Math.PI / 2; hole.position.set(X0 - 0.03, 0.4, z); car.add(hole);
  }
  // splitter, spoiler, mirrors, side blades
  const splitter = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.02, 1.46), mats.trim);
  splitter.position.set(2.14, 0.13, 0); car.add(splitter);
  const spoiler = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.018, 1.5), mats.trim);
  spoiler.position.set(-2.24, fYd(-2.24) + fCrown(-2.24) + 0.012, 0); spoiler.rotation.z = 0.18; car.add(spoiler);
  for (const s of [1, -1]) {
    const mirror = new THREE.Mesh(new THREE.SphereGeometry(1, 20, 14), mats.paint);
    mirror.scale.set(0.105, 0.052, 0.075); mirror.position.set(0.56, 0.9, s * 0.965); car.add(mirror);
    const stalk = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.02, 0.2), mats.trim);
    stalk.position.set(0.6, 0.86, s * 0.86); car.add(stalk);
    const blade = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.018, 0.02), mats.paint);
    blade.position.set(-0.62, 0.745, s * (fW(-0.62) - 0.005)); blade.rotation.z = -0.3; car.add(blade);
  }
  // merge every non-body part by material → a handful of draw calls
  car.updateMatrixWorld(true);
  {
    const buckets = new Map(), parts = [];
    car.traverse(o => { if (o.isMesh && o !== body) parts.push(o); });
    for (const m of parts) {
      let g = m.geometry.clone().applyMatrix4(m.matrixWorld);
      if (g.index) g = g.toNonIndexed();
      if (!buckets.has(m.material)) buckets.set(m.material, { p: [], n: [] });
      const bk = buckets.get(m.material);
      bk.p.push(g.getAttribute('position').array); bk.n.push(g.getAttribute('normal').array);
      m.parent.remove(m);
    }
    const cat = arrs => { const len = arrs.reduce((a, b) => a + b.length, 0), out = new Float32Array(len); let o = 0; for (const a of arrs) { out.set(a, o); o += a.length; } return out; };
    for (const [mat, bk] of buckets) {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(cat(bk.p), 3));
      g.setAttribute('normal', new THREE.BufferAttribute(cat(bk.n), 3));
      const mesh = new THREE.Mesh(g, mat);
      if (mat.transparent) mesh.renderOrder = 3;
      car.add(mesh);
    }
    // remove now-empty groups
    [...car.children].forEach(c => { if (c.isGroup && c.children.length === 0) car.remove(c); });
  }

  // turntable holds car + reflection
  const turntable = new THREE.Group();
  const carHolder = new THREE.Group(); carHolder.add(car); carHolder.position.x = 0.02;
  turntable.add(carHolder);
  const refl = carHolder.clone(true); refl.scale.y = -1; turntable.add(refl);
  scene.add(turntable);

  // floor: glossy black, lets the mirrored car read as a reflection near the center
  const aC = document.createElement('canvas'); aC.width = aC.height = 512;
  { const x = aC.getContext('2d'); const g = x.createRadialGradient(256, 256, 0, 256, 256, 256);
    g.addColorStop(0, 'rgb(196,196,196)'); g.addColorStop(0.3, 'rgb(228,228,228)'); g.addColorStop(0.55, 'rgb(255,255,255)');
    x.fillStyle = g; x.fillRect(0, 0, 512, 512); }
  const alphaTex = new THREE.CanvasTexture(aC);
  const floor = new THREE.Mesh(new THREE.CircleGeometry(16, 96),
    new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, alphaMap: alphaTex, opacity: 1 }));
  floor.rotation.x = -Math.PI / 2; scene.add(floor);

  const glow = new THREE.Mesh(new THREE.PlaneGeometry(8, 8), new THREE.MeshBasicMaterial({
    map: radialTexture([[0, 'rgba(255,255,255,0.5)'], [0.3, 'rgba(255,255,255,0.12)'], [1, 'rgba(255,255,255,0)']]),
    transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 0.2 }));
  glow.rotation.x = -Math.PI / 2; glow.position.y = 0.004; glow.renderOrder = 1; scene.add(glow);

  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({
    map: radialTexture([[0, 'rgba(0,0,0,0.95)'], [0.55, 'rgba(0,0,0,0.6)'], [1, 'rgba(0,0,0,0)']]), transparent: true, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2; shadow.scale.set(5.4, 2.6, 1); shadow.position.y = 0.008; shadow.renderOrder = 2;
  carHolder.add(shadow); // rotates with the car

  for (const [r, o] of [[3.35, 0.22], [3.9, 0.08]]) {
    const ring = new THREE.Mesh(new THREE.RingGeometry(r, r + 0.012, 160), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: o, depthWrite: false, toneMapped: false }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.006; ring.renderOrder = 1; scene.add(ring);
  }

  // lights: soft key, two rim lights, slow sweep
  scene.add(new THREE.HemisphereLight(0xffffff, 0x000000, 0.35));
  const key = new THREE.DirectionalLight(0xffffff, 1.6); key.position.set(2, 7, 5); scene.add(key);
  const rimL = new THREE.DirectionalLight(0xffffff, 2.4); rimL.position.set(-6, 3, -5); scene.add(rimL);
  const rimR = new THREE.DirectionalLight(0xffffff, 2.0); rimR.position.set(6, 2.5, -4); scene.add(rimR);
  const sweep = new THREE.SpotLight(0xffffff, 3.5, 0, 0.32, 1, 0); sweep.position.set(0, 6, 3); scene.add(sweep); scene.add(sweep.target);

  // ---- interaction state
  const baseYaw = -0.55;
  let yaw = baseYaw, yawVel = 0, dragging = false, lastX = 0, targetYaw = null, paused = false, lastInteract = 0;
  let mx = 0, my = 0, smx = 0, smy = 0, shift = 0, shiftT = 0, zoom = 1, zoomT = 1;
  const autoSpeed = reduced ? 0 : 0.11;

  canvas.addEventListener('pointerdown', e => { dragging = true; lastX = e.clientX; yawVel = 0; targetYaw = null; canvas.setPointerCapture(e.pointerId); canvas.classList.add('dragging'); });
  canvas.addEventListener('pointermove', e => { if (!dragging) return; const dx = e.clientX - lastX; lastX = e.clientX; yaw += dx * 0.008; yawVel = dx * 0.008 * 60; lastInteract = performance.now(); });
  const end = e => { if (!dragging) return; dragging = false; canvas.classList.remove('dragging'); try { canvas.releasePointerCapture(e.pointerId); } catch (_) {} };
  canvas.addEventListener('pointerup', end); canvas.addEventListener('pointercancel', end);
  container.addEventListener('pointermove', e => {
    const r = container.getBoundingClientRect();
    mx = ((e.clientX - r.left) / r.width) * 2 - 1; my = ((e.clientY - r.top) / r.height) * 2 - 1;
  });

  let W = 1, H = 1;
  const resize = () => {
    W = container.clientWidth; H = container.clientHeight;
    renderer.setSize(W, H, false);
    camera.aspect = W / H; camera.updateProjectionMatrix();
  };
  new ResizeObserver(resize).observe(container); resize();

  const tmpV = new THREE.Vector3(), tmpN = new THREE.Vector3(), camPos = new THREE.Vector3(), nm = new THREE.Matrix3();
  const hs = HOTSPOTS.map(h => ({ ...h, p: new THREE.Vector3(...h.local), n: h.normal ? new THREE.Vector3(...h.normal).normalize() : null, sx: 0, sy: 0, vis: 0 }));

  // snap every hotspot onto the painted surface (ray along its normal) so the dots sit on the car, not in or above it
  {
    turntable.rotation.y = 0; car.updateMatrixWorld(true);
    const meshes = []; car.traverse(o => { if (o.isMesh && !(o.material && o.material.transparent)) meshes.push(o); });
    const rc = new THREE.Raycaster(), inv = new THREE.Matrix4().copy(car.matrixWorld).invert();
    for (const h of hs) {
      const w = h.p.clone().applyMatrix4(car.matrixWorld);
      const dirL = h.n ? h.n.clone() : new THREE.Vector3(0, 1, 0);
      const dir = dirL.clone().transformDirection(car.matrixWorld);
      rc.set(w.clone().addScaledVector(dir, 1.5), dir.clone().negate());
      const hit = rc.intersectObjects(meshes, false);
      if (hit.length) { const pt = hit[0].point.clone().addScaledVector(dir, 0.02); h.p.copy(pt.applyMatrix4(inv)); }
    }
  }
  let visible = true, frames = 0, last = performance.now(), t = 0;
  new IntersectionObserver(es => { visible = es[0].isIntersecting; }).observe(container);

  function frame(now) {
    requestAnimationFrame(frame);
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    if (!visible) return;
    t += dt;
    if (targetYaw !== null) {
      yaw += (targetYaw - yaw) * Math.min(1, dt * 3.2);
      if (Math.abs(targetYaw - yaw) < 0.002) targetYaw = null;
    } else if (!dragging) {
      yaw += yawVel * dt; yawVel *= Math.pow(0.04, dt);
      if (!paused && now - lastInteract > 1200) yaw += autoSpeed * dt;
    }
    turntable.rotation.y = yaw;
    smx += (mx - smx) * Math.min(1, dt * 2.5); smy += (my - smy) * Math.min(1, dt * 2.5);
    shift += (shiftT - shift) * Math.min(1, dt * 3.5);
    zoom += (zoomT - zoom) * Math.min(1, dt * 3.5);
    const aspect = W / H;
    const dist = (aspect < 1 ? 17 : aspect < 1.3 ? 13.5 : 12.4) * zoom;
    camera.position.set(Math.sin(smx * 0.12) * dist * 0.25 + shift, 1.75 - smy * 0.25, dist);
    camera.lookAt(shift, 1.0 - (aspect < 1 ? 0.2 : 0), 0);
    const ang = reduced ? 0.6 : t * 0.35;
    sweep.position.set(Math.sin(ang) * 5, 6, Math.cos(ang) * 3 + 1);
    renderer.render(scene, camera);
    frames++;
    // hotspot projection
    camera.getWorldPosition(camPos);
    car.updateMatrixWorld();
    nm.getNormalMatrix(car.matrixWorld);
    for (const h of hs) {
      tmpV.copy(h.p).applyMatrix4(car.matrixWorld);
      let facing = 1;
      if (h.n) { tmpN.copy(h.n).applyMatrix3(nm).normalize(); facing = tmpN.dot(camPos.clone().sub(tmpV).normalize()); }
      tmpV.project(camera);
      h.sx = (tmpV.x * 0.5 + 0.5) * W; h.sy = (-tmpV.y * 0.5 + 0.5) * H;
      h.vis = smoothstep(0.05, 0.3, facing);
    }
    if (onFrame) onFrame(hs, frames);
  }
  requestAnimationFrame(frame);

  const wrapTo = (cur, target) => { const TAU = Math.PI * 2; let d = ((target - cur) % TAU + TAU) % TAU; if (d > Math.PI) d -= TAU; return cur + d; };
  return {
    focus(hIndex, sh) { const h = hs[hIndex]; paused = true; if (h && h.yaw !== null && h.yaw !== undefined) targetYaw = wrapTo(yaw, h.yaw); shiftT = (W > 900) ? (sh == null ? 1.6 : sh) : 0; zoomT = (W > 900) ? 1.1 : 1; },
    release() { paused = false; shiftT = 0; zoomT = 1; lastInteract = performance.now(); },
    get frames() { return frames; },
    setYaw(v) { yaw = v; targetYaw = null; yawVel = 0; paused = true; },
  };
}
