#!/usr/bin/env node
// Rebuild the laundry-room GLB with a smaller texture.
//
//   node tools/room_glb.mjs <input.glb> <texture.jpg> <output.glb>
//
// The Scaniverse export embeds an 8192 x 8192 JPEG (9 MB). That is about
// 256 MB of GPU memory once decoded, more than many phones allow, so the
// texture is swapped for a smaller JPEG made beforehand, for example:
//   sips -s format jpeg -s formatOptions 82 -Z 4096 texture.jpg --out texture-4096.jpg
// Geometry, UVs and the material are copied unchanged.
import {readFileSync, writeFileSync} from 'node:fs';

const [input, texturePath, output] = process.argv.slice(2);
if (!input || !texturePath || !output) {
  console.error('usage: node tools/room_glb.mjs <input.glb> <texture.jpg> <output.glb>');
  process.exit(2);
}

const glb = readFileSync(input);
if (glb.toString('ascii', 0, 4) !== 'glTF' || glb.readUInt32LE(4) !== 2) throw new Error('not a glTF 2.0 binary');
const jsonLength = glb.readUInt32LE(12);
const json = JSON.parse(glb.toString('utf8', 20, 20 + jsonLength));
const binHeader = 20 + jsonLength;
if (glb.toString('ascii', binHeader + 4, binHeader + 8) !== 'BIN\0') throw new Error('missing BIN chunk');
const bin = glb.subarray(binHeader + 8, binHeader + 8 + glb.readUInt32LE(binHeader));
if (json.images?.length !== 1) throw new Error('expected exactly one embedded image');

const texture = readFileSync(texturePath);
const imageView = json.images[0].bufferView;
const align = n => (n + 3) & ~3;

// Re-pack every buffer view in order, swapping the image bytes.
const parts = [];
let length = 0;
json.bufferViews = json.bufferViews.map((view, index) => {
  const bytes = index === imageView ? texture : bin.subarray(view.byteOffset || 0, (view.byteOffset || 0) + view.byteLength);
  const padded = align(length);
  if (padded > length) { parts.push(Buffer.alloc(padded - length)); length = padded; }
  parts.push(bytes);
  const next = {...view, byteOffset: length, byteLength: bytes.length};
  length += bytes.length;
  return next;
});
json.images[0].mimeType = 'image/jpeg';
json.buffers = [{byteLength: align(length)}];
if (align(length) > length) parts.push(Buffer.alloc(align(length) - length));
json.asset = {...json.asset, generator: `${json.asset?.generator ?? 'unknown'}; texture resized by tools/room_glb.mjs`};

let jsonBytes = Buffer.from(JSON.stringify(json));
jsonBytes = Buffer.concat([jsonBytes, Buffer.alloc(align(jsonBytes.length) - jsonBytes.length, 0x20)]);
const binBytes = Buffer.concat(parts);
const header = Buffer.alloc(12);
header.write('glTF', 0); header.writeUInt32LE(2, 4); header.writeUInt32LE(12 + 8 + jsonBytes.length + 8 + binBytes.length, 8);
const chunk = (type, bytes) => { const h = Buffer.alloc(8); h.writeUInt32LE(bytes.length, 0); h.write(type, 4); return Buffer.concat([h, bytes]); };
writeFileSync(output, Buffer.concat([header, chunk('JSON', jsonBytes), chunk('BIN\0', binBytes)]));
console.log(`${input}: texture ${bin.length && json.bufferViews[imageView].byteLength} bytes -> ${output} (${12 + 16 + jsonBytes.length + binBytes.length} bytes)`);
