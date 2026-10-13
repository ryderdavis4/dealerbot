// Dealer Bot — camera/car keyframes for the scroll story (shared by the WebGL scene and the SVG fallback).
// t = story progress: 0 (hero) … 4 (end of the last chapter). Each chapter spans one unit.
// Fields: yaw (car rotation, rad) · dist (camera distance multiplier) · pitch (rad) · fx, fy (focus point, car-local)
//         sx, sy (screen shift of the car as a fraction of the viewport; +x right, +y down) · msy (sy on phones) · lit (headlights/glow 0-1)
export const FIELDS = ['yaw', 'dist', 'pitch', 'fx', 'fy', 'sx', 'sy', 'msy', 'lit'];
export const KF = [
  //  t   yaw    dist  pitch  fx    fy    sx     sy     msy    lit
  [0,  -0.55, 1.00, 0.20,  0.0,  0.70,  0.00,  0.29,  0.24,  0.30], // hero: three-quarter front, under the title
  [1,  -1.30, 0.72, 0.10,  0.9,  0.70,  0.19,  0.03,  0.27,  1.00], // push in to the headlights (they switch on), car right of the copy
  [1.5,-0.60, 0.92, 0.13,  0.3,  0.70,  0.00,  0.02,  0.25,  0.85],
  [2,   0.02, 1.00, 0.15,  0.0,  0.70, -0.20,  0.02,  0.27,  0.70], // side profile, car left of the copy
  [2.5, 0.50, 1.20, 0.18, -0.2,  0.70,  0.00, -0.01,  0.25,  0.55],
  [3,   0.95, 1.14, 0.19, -0.3,  0.70,  0.19,  0.00,  0.27,  0.50], // rear three-quarter
  [4,  -0.48, 1.04, 0.19,  0.0,  0.70,  0.00,  0.24,  0.25,  0.90], // back to front, centred under the closing line
];
const ease = (k) => { const s = k * k * (3 - 2 * k); return k * 0.35 + s * 0.65; }; // mostly smoothstep, a little linear so it never stalls

/** Sample the keyframes at t → object keyed by FIELDS. */
export function sample(t, out = {}) {
  const last = KF.length - 1;
  t = Math.min(Math.max(t, 0), KF[last][0]);
  let i = 0;
  while (i < last - 1 && t > KF[i + 1][0]) i++;
  const a = KF[i], b = KF[i + 1];
  const k = ease((t - a[0]) / (b[0] - a[0]));
  for (let f = 0; f < FIELDS.length; f++) out[FIELDS[f]] = a[f + 1] + (b[f + 1] - a[f + 1]) * k;
  return out;
}
