#!/usr/bin/env node
// Fill holes in the laundry-room splat with colours from the surrounding surfaces.
//
//   node tools/splat_fill.mjs <input.spz> <output.spz>
//
// The capture has no ceiling, gaps in the floor, door and walls, and many
// half-transparent surface splats, so the dark page background shows through.
// This script fits the room as a box (floor, ceiling, four walls) and adds a
// thin "backing" layer of flat splats just behind each face. Each backing
// splat takes the opacity-weighted colour of the captured splats on that face
// nearby; cells with no data are filled by diffusing colour in from their
// neighbours (inpainting). Where the capture has real splats they still draw
// in front, so only holes and see-through areas show the backing colour.
// The original splats are copied byte for byte; no detail is invented.
//
// SPZ v3 layout (Niantic): 16-byte header, then per attribute for all points:
// positions (3x24-bit fixed), alphas, colours, scales, rotations
// (smallest-three, 4 bytes), spherical harmonics.
import {readFileSync, writeFileSync} from 'node:fs';
import {gunzipSync, gzipSync} from 'node:zlib';

const [input, output] = process.argv.slice(2);
if (!input || !output) {
  console.error('usage: node tools/splat_fill.mjs <input.spz> <output.spz>');
  process.exit(2);
}

const CELL = 0.04;          // backing grid spacing (m)
const BACK = 0.03;          // distance behind each face (m)
const SIGMA = 0.03;         // in-plane splat scale (m)
const THIN = 0.003;         // splat thickness (m)
const OPACITY = 0.97;
const SH_C0 = 0.28209479177387814;

const data = gunzipSync(readFileSync(input));
const magic = data.readUInt32LE(0), version = data.readUInt32LE(4), n = data.readUInt32LE(8);
const shDegree = data[12], frac = data[13], flags = data[14];
if (magic !== 0x5053474e || version !== 3) throw new Error(`expected SPZ v3, got magic ${magic.toString(16)} v${version}`);
const shPer = [0, 9, 24, 45][shDegree];

let offset = 16;
const take = bytes => { const part = data.subarray(offset, offset + bytes); offset += bytes; return part; };
const positions = take(n * 9), alphas = take(n), colors = take(n * 3), scales = take(n * 3), rotations = take(n * 4), sh = take(n * shPer);
if (offset !== data.length) throw new Error('unexpected SPZ length');

const fixed = (bytes, i) => { let v = bytes[i] | bytes[i + 1] << 8 | bytes[i + 2] << 16; if (v & 0x800000) v |= ~0xffffff; return v / (1 << frac); };
const X = new Float32Array(n), Y = new Float32Array(n), Z = new Float32Array(n), A = new Float32Array(n);
const R = new Float32Array(n), G = new Float32Array(n), B = new Float32Array(n);
const colourOf = byte => Math.min(1, Math.max(0, 0.5 + SH_C0 * ((byte / 255 - 0.5) / 0.15)));
for (let i = 0; i < n; i++) {
  X[i] = fixed(positions, i * 9); Y[i] = fixed(positions, i * 9 + 3); Z[i] = fixed(positions, i * 9 + 6);
  A[i] = alphas[i] / 255;
  R[i] = colourOf(colors[i * 3]); G[i] = colourOf(colors[i * 3 + 1]); B[i] = colourOf(colors[i * 3 + 2]);
}

const percentile = (values, p) => { const s = Float32Array.from(values).sort(); return s[Math.floor(p * (s.length - 1))]; };

// --- Room frame: yaw from the principal axes of the opaque mid-height points.
const solid = [];
for (let i = 0; i < n; i++) if (A[i] > 0.5 && Y[i] > -0.5 && Y[i] < 1.5) solid.push(i);
let cx = 0, cz = 0;
for (const i of solid) { cx += X[i]; cz += Z[i]; }
cx /= solid.length; cz /= solid.length;
let sxx = 0, szz = 0, sxz = 0;
for (const i of solid) { const a = X[i] - cx, b = Z[i] - cz; sxx += a * a; szz += b * b; sxz += a * b; }
const theta = 0.5 * Math.atan2(2 * sxz, sxx - szz);
const cos = Math.cos(theta), sin = Math.sin(theta);
const toU = (x, z) => (x - cx) * cos + (z - cz) * sin;
const toW = (x, z) => -(x - cx) * sin + (z - cz) * cos;
const fromUW = (u, w) => [cx + u * cos - w * sin, cz + u * sin + w * cos];

const U = new Float32Array(n), W = new Float32Array(n);
for (let i = 0; i < n; i++) { U[i] = toU(X[i], Z[i]); W[i] = toW(X[i], Z[i]); }
const pick = (arr, p) => percentile(solid.map(i => arr[i]), p);
// Outer extent so the backing sits behind every real wall, including alcoves.
const uMin = pick(U, 0.003), uMax = pick(U, 0.997), wMin = pick(W, 0.003), wMax = pick(W, 0.997);
// Floor: densest height in the lowest 30 cm. Ceiling: just above the highest points.
const yLow = percentile(Y, 0.002);
const bins = new Map();
for (let i = 0; i < n; i++) if (Y[i] < yLow + 0.3) { const k = Math.round(Y[i] * 50); bins.set(k, (bins.get(k) || 0) + 1); }
const floorY = [...bins.entries()].sort((a, b) => b[1] - a[1])[0][0] / 50;
const ceilY = percentile(Y, 0.998);

// --- Faces: origin corner, in-plane axes a/b (unit vectors in u/w/y space), size, outward normal.
// Coordinates are expressed in (u, y, w) and converted at the end.
const faces = [
  {name: 'floor', fixed: ['y', floorY], a: ['u', uMin, uMax], b: ['w', wMin, wMax], out: -1, thin: 'y', seed: 0.12},
  {name: 'ceiling', fixed: ['y', ceilY], a: ['u', uMin, uMax], b: ['w', wMin, wMax], out: 1, thin: 'y', seed: 0.4, minLuma: 0.4},
  {name: 'wall u-', fixed: ['u', uMin], a: ['w', wMin, wMax], b: ['y', floorY, ceilY], out: -1, thin: 'u', seed: 0.18},
  {name: 'wall u+', fixed: ['u', uMax], a: ['w', wMin, wMax], b: ['y', floorY, ceilY], out: 1, thin: 'u', seed: 0.18},
  {name: 'wall w-', fixed: ['w', wMin], a: ['u', uMin, uMax], b: ['y', floorY, ceilY], out: -1, thin: 'w', seed: 0.18},
  {name: 'wall w+', fixed: ['w', wMax], a: ['u', uMin, uMax], b: ['y', floorY, ceilY], out: 1, thin: 'w', seed: 0.18},
];
const coord = {u: U, w: W, y: Y};

const added = [];
for (const face of faces) {
  const [fAxis, fValue] = face.fixed, [aAxis, a0, a1] = face.a, [bAxis, b0, b1] = face.b;
  const na = Math.max(1, Math.ceil((a1 - a0) / CELL)), nb = Math.max(1, Math.ceil((b1 - b0) / CELL));
  const sum = new Float32Array(na * nb * 3), weight = new Float32Array(na * nb);
  const fc = coord[fAxis], ac = coord[aAxis], bc = coord[bAxis];
  for (let i = 0; i < n; i++) {
    if (A[i] < 0.3) continue;
    // The ceiling was barely captured; ignore dark pipes and fittings as colour sources.
    if (face.minLuma && 0.2126 * R[i] + 0.7152 * G[i] + 0.0722 * B[i] < face.minLuma) continue;
    // Signed distance, positive towards the outside of the room.
    const d = (fc[i] - fValue) * face.out;
    if (d < -face.seed || d > 0.05) continue;
    const ia = Math.floor((ac[i] - a0) / CELL), ib = Math.floor((bc[i] - b0) / CELL);
    if (ia < 0 || ib < 0 || ia >= na || ib >= nb) continue;
    const c = ib * na + ia, wgt = A[i];
    sum[c * 3] += R[i] * wgt; sum[c * 3 + 1] += G[i] * wgt; sum[c * 3 + 2] += B[i] * wgt; weight[c] += wgt;
  }
  // Inpaint: grow known colours into empty cells, one ring per pass.
  const rgb = new Float32Array(na * nb * 3), known = new Uint8Array(na * nb);
  let missing = 0;
  for (let c = 0; c < na * nb; c++) {
    if (weight[c] > 0.15) { known[c] = 1; for (let k = 0; k < 3; k++) rgb[c * 3 + k] = sum[c * 3 + k] / weight[c]; }
    else missing++;
  }
  const seeded = na * nb - missing;
  if (seeded === 0) { for (let c = 0; c < na * nb; c++) { rgb.fill(0.82); known[c] = 1; } missing = 0; }
  while (missing > 0) {
    const next = [];
    for (let ib = 0; ib < nb; ib++) for (let ia = 0; ia < na; ia++) {
      const c = ib * na + ia; if (known[c]) continue;
      let r = 0, g = 0, b = 0, m = 0;
      for (const [da, db] of [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [-1, -1], [1, -1], [-1, 1]]) {
        const ja = ia + da, jb = ib + db;
        if (ja < 0 || jb < 0 || ja >= na || jb >= nb) continue;
        const j = jb * na + ja; if (!known[j]) continue;
        r += rgb[j * 3]; g += rgb[j * 3 + 1]; b += rgb[j * 3 + 2]; m++;
      }
      if (m) next.push([c, r / m, g / m, b / m]);
    }
    if (!next.length) break;
    for (const [c, r, g, b] of next) { rgb[c * 3] = r; rgb[c * 3 + 1] = g; rgb[c * 3 + 2] = b; known[c] = 1; missing--; }
  }
  // Soften cell-to-cell noise (3x3 box blur, twice).
  for (let pass = 0; pass < 2; pass++) {
    const copy = rgb.slice();
    for (let ib = 0; ib < nb; ib++) for (let ia = 0; ia < na; ia++) {
      let r = 0, g = 0, b = 0, m = 0;
      for (let db = -1; db <= 1; db++) for (let da = -1; da <= 1; da++) {
        const ja = ia + da, jb = ib + db;
        if (ja < 0 || jb < 0 || ja >= na || jb >= nb) continue;
        const j = jb * na + ja; r += copy[j * 3]; g += copy[j * 3 + 1]; b += copy[j * 3 + 2]; m++;
      }
      const c = ib * na + ia; rgb[c * 3] = r / m; rgb[c * 3 + 1] = g / m; rgb[c * 3 + 2] = b / m;
    }
  }
  for (let ib = 0; ib < nb; ib++) for (let ia = 0; ia < na; ia++) {
    const p = {u: 0, w: 0, y: 0};
    p[fAxis] = fValue + face.out * BACK;
    p[aAxis] = a0 + (ia + 0.5) * CELL;
    p[bAxis] = b0 + (ib + 0.5) * CELL;
    const [x, z] = fromUW(p.u, p.w);
    const c = ib * na + ia;
    added.push({x, y: p.y, z, thin: face.thin, r: rgb[c * 3], g: rgb[c * 3 + 1], b: rgb[c * 3 + 2]});
  }
  console.log(`${face.name}: ${na}x${nb} cells, ${seeded} from the capture, ${na * nb - seeded} inpainted`);
}

// --- Encode the backing splats and append them.
const m = added.length, total = n + m;
const out = {
  positions: Buffer.alloc(total * 9), alphas: Buffer.alloc(total), colors: Buffer.alloc(total * 3),
  scales: Buffer.alloc(total * 3), rotations: Buffer.alloc(total * 4), sh: Buffer.alloc(total * shPer, 128),
};
positions.copy(out.positions); alphas.copy(out.alphas); colors.copy(out.colors);
scales.copy(out.scales); rotations.copy(out.rotations); sh.copy(out.sh);

const clampByte = v => Math.max(0, Math.min(255, Math.round(v)));
const putFixed = (buf, at, value) => {
  let v = Math.round(value * (1 << frac));
  if (v < -0x800000 || v > 0x7fffff) throw new Error('position out of SPZ range');
  v &= 0xffffff; buf[at] = v & 255; buf[at + 1] = (v >> 8) & 255; buf[at + 2] = (v >> 16) & 255;
};
const colourByte = c => clampByte(((c - 0.5) / SH_C0 * 0.15 + 0.5) * 255);
const scaleByte = s => clampByte((Math.log(s) + 10) * 16);

// Smallest-three quaternion packing (SPZ v3): 2-bit index of the largest
// component, then 3 x (sign bit + 9-bit magnitude scaled by 1/sqrt(2)).
function packQuaternion(q) {
  let largest = 0;
  for (let i = 1; i < 4; i++) if (Math.abs(q[i]) > Math.abs(q[largest])) largest = i;
  const negate = q[largest] < 0;
  const mask = (1 << 9) - 1;
  let comp = largest;
  for (let i = 0; i < 4; i++) {
    if (i === largest) continue;
    const negbit = (q[i] < 0) !== negate ? 1 : 0;
    const mag = Math.min(mask, Math.floor(mask * (Math.abs(q[i]) / Math.SQRT1_2) + 0.5));
    comp = ((comp << 10) | (negbit << 9) | mag) >>> 0;
  }
  return [comp & 255, (comp >>> 8) & 255, (comp >>> 16) & 255, (comp >>> 24) & 255];
}
// Local x -> room u axis, local z -> room w axis: rotate about +y by -theta. Order x, y, z, w.
const rotation = packQuaternion([0, Math.sin(-theta / 2), 0, Math.cos(-theta / 2)]);
const scaleFor = {
  y: [scaleByte(SIGMA), scaleByte(THIN), scaleByte(SIGMA)],
  u: [scaleByte(THIN), scaleByte(SIGMA), scaleByte(SIGMA)],
  w: [scaleByte(SIGMA), scaleByte(SIGMA), scaleByte(THIN)],
};
added.forEach((s, k) => {
  const i = n + k;
  putFixed(out.positions, i * 9, s.x); putFixed(out.positions, i * 9 + 3, s.y); putFixed(out.positions, i * 9 + 6, s.z);
  out.alphas[i] = clampByte(OPACITY * 255);
  out.colors[i * 3] = colourByte(s.r); out.colors[i * 3 + 1] = colourByte(s.g); out.colors[i * 3 + 2] = colourByte(s.b);
  out.scales.set(scaleFor[s.thin], i * 3);
  out.rotations.set(rotation, i * 4);
});

const header = Buffer.alloc(16);
header.writeUInt32LE(magic, 0); header.writeUInt32LE(3, 4); header.writeUInt32LE(total, 8);
header[12] = shDegree; header[13] = frac; header[14] = flags; header[15] = 0;
writeFileSync(output, gzipSync(Buffer.concat([header, out.positions, out.alphas, out.colors, out.scales, out.rotations, out.sh]), {level: 9}));
console.log(`room yaw ${(theta * 180 / Math.PI).toFixed(1)} deg, floor ${floorY.toFixed(2)}, ceiling ${ceilY.toFixed(2)}, u ${uMin.toFixed(2)}..${uMax.toFixed(2)}, w ${wMin.toFixed(2)}..${wMax.toFixed(2)}`);
console.log(`${n} captured + ${m} backing = ${total} splats -> ${output}`);
