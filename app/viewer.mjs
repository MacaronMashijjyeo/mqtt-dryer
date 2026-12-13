import * as THREE from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {loadTargetDryer} from './target-dryer.mjs?v=20261213-status1';
import {createGapFill} from './gap-fill.mjs?v=20261213-status1';

// 3D laundry room: a Scaniverse mesh of the real 5F laundry room
// (assets/laundry-room.glb, texture resized by tools/room_glb.mjs). Its
// texture already holds the room's lighting, so it is drawn unlit. The
// target dryer's part of the mesh is cut out and a box with the dryer's
// straight-on photo stands in its place (target-dryer.mjs): a soft glow around
// its front shows the state colour and it vibrates slightly while the state is
// "running". If the photo cannot load, the scanned dryer stays and only the
// tag shows the state. Nothing here measures motion or controls a device.

// Target dryer in the scan's coordinates (metres, +y up, floor at y = 0).
// Found by ray hits on the mesh and a top-down slice, and checked from a
// straight-on view between the large dryer (left) and the two-tier tower (right).
const TARGET = Object.freeze({
  front: new THREE.Vector3(1.425, 0, -0.161), // bottom-centre of the front face
  size: new THREE.Vector3(0.73, 0.99, 0.75),   // photo aspect 0.726; top meets the shelf
  yaw: Math.atan2(-0.454, 0.891),              // front faces (-0.454, 0, 0.891), into the room
});
const FRONT = new THREE.Vector3(Math.sin(TARGET.yaw), 0, Math.cos(TARGET.yaw));
const RIGHT = new THREE.Vector3(Math.cos(TARGET.yaw), 0, -Math.sin(TARGET.yaw));
const DRYER_CENTER = TARGET.front.clone().addScaledVector(FRONT, -TARGET.size.z / 2).setY(TARGET.size.y / 2);

// The viewer stands 1.45 m in front of the target at eye level and turns in
// place (further back is too close to the shelving on the opposite wall).
const EYE = TARGET.front.clone().addScaledVector(FRONT, 1.45).setY(1.45);
// The ceiling was not scanned and the walls end raggedly (about 2.0-2.9 m).
// A flat white ceiling at 2.6 m closes the room; walls that stop lower are
// continued up to it with their own colour (wallBand).
const CEILING_Y = 2.6;
const CEILING_COLOR = 0xeceae5;
const WALL_BAND_COLOR = 0xd8d2c6; // only if a wall's colour cannot be sampled
const BAND_BOTTOM = 1.9;          // high enough to stay above shelves and machines
const HOME_AIM = TARGET.front.clone().setY(0.5);
const PITCH_MIN = THREE.MathUtils.degToRad(-45);
// The scan's walls end raggedly above about 2 m, so the top edge of the view
// may rise at most this far above the horizon (the tilt limit follows the lens).
const TOP_EDGE_MAX = THREE.MathUtils.degToRad(12);
const MIN_FOV = 55, MIN_HFOV = 66; // degrees; the lens widens on narrow screens
const DRAG_SPEED = 0.005; // radians per CSS pixel

const STATES = ['running', 'not-running', 'unknown'];
const STATE_GLOW = {
  running: [new THREE.Color(0xe5484d), 1],
  'not-running': [new THREE.Color(0xb4bac2), 0.9], // lighter than the UI grey so it reads on the grey dryer
  unknown: [new THREE.Color(0xf2a93b), 1],
};

function aimAngles(point) {
  const d = point.clone().sub(EYE);
  return {yaw: Math.atan2(d.x, d.z), pitch: Math.atan2(d.y, Math.hypot(d.x, d.z))};
}
const HOME = aimAngles(HOME_AIM);
// Shortest signed angle from a to b.
const angleTo = (a, b) => Math.atan2(Math.sin(b - a), Math.cos(b - a));

// Lit-ceiling look: slightly brighter in the middle, darker towards the walls.
function ceilingTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 256;
  const g = canvas.getContext('2d');
  const base = new THREE.Color(CEILING_COLOR);
  const shade = k => `#${base.clone().multiplyScalar(k).getHexString()}`;
  const gradient = g.createRadialGradient(128, 128, 10, 128, 128, 150);
  gradient.addColorStop(0, shade(1.04));
  gradient.addColorStop(0.55, shade(1));
  gradient.addColorStop(1, shade(0.86));
  g.fillStyle = gradient;
  g.fillRect(0, 0, 256, 256);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

// Read the scan's texture at a small size so wall colours can be sampled by UV.
function textureSampler(map) {
  const size = 512;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const g = canvas.getContext('2d', {willReadFrequently: true});
  g.drawImage(map.image, 0, 0, size, size);
  const data = g.getImageData(0, 0, size, size).data;
  return (u, v) => {
    const x = Math.min(size - 1, Math.max(0, Math.floor(u * size)));
    const y = Math.min(size - 1, Math.max(0, Math.floor((map.flipY ? 1 - v : v) * size)));
    const i = (y * size + x) * 4;
    return [data[i], data[i + 1], data[i + 2]];
  };
}

// Where a wall's scan stops short of the ceiling, continue the wall up to it:
// walk round the room in 5° steps, find the wall distance (the farthest points
// at 1.2-2.0 m), and stand a strip from BAND_BOTTOM to the ceiling just behind
// it, painted with that wall's own colour sampled from the scan (the most
// common colour on it, so posters do not tint it), darkening slightly into the
// corner with the ceiling. Scanned ceiling scraps that hang down into the room
// above 1.95 m (more than 20 cm in front of their wall) are removed first, as
// they are what made the tops of the walls look torn.
function wallBand(mesh) {
  const position = mesh.geometry.getAttribute('position');
  const uv = mesh.geometry.getAttribute('uv');
  const sample = textureSampler(mesh.material.map);
  const steps = 72, far = Array.from({length: steps}, () => []);
  let cx = 0, cz = 0;
  for (let i = 0; i < position.count; i++) { cx += position.getX(i); cz += position.getZ(i); }
  cx /= position.count; cz /= position.count;
  const sector = i => {
    const dx = position.getX(i) - cx, dz = position.getZ(i) - cz;
    return [Math.floor(((Math.atan2(dz, dx) + Math.PI) / (Math.PI * 2)) * steps) % steps, Math.hypot(dx, dz)];
  };
  for (let i = 0; i < position.count; i++) {
    const y = position.getY(i);
    if (y < 1.2 || y > 2.0) continue;
    const [k, r] = sector(i);
    far[k].push(r);
  }
  const distance = far.map(list => {
    if (!list.length) return null;
    list.sort((a, b) => a - b);
    return list[Math.floor(list.length * 0.995)] + 0.05;
  });
  const index = mesh.geometry.index;
  const kept = [];
  for (let i = 0; i < index.count; i += 3) {
    const ids = [index.getX(i), index.getX(i + 1), index.getX(i + 2)];
    let x = 0, y = 0, z = 0;
    for (const id of ids) { x += position.getX(id); y += position.getY(id); z += position.getZ(id); }
    x /= 3; y /= 3; z /= 3;
    if (y > 1.95) {
      const k = Math.floor(((Math.atan2(z - cz, x - cx) + Math.PI) / (Math.PI * 2)) * steps) % steps;
      if (distance[k] != null && Math.hypot(x - cx, z - cz) < distance[k] - 0.25) continue;
    }
    kept.push(...ids);
  }
  mesh.geometry.setIndex(kept);

  // Wall colour per sector from scan points on the wall, 1.6 m up to the ceiling.
  const samples = Array.from({length: steps}, () => []);
  for (let i = 0; i < position.count; i++) {
    const y = position.getY(i);
    if (y < 1.6 || y > CEILING_Y) continue;
    const [k, r] = sector(i);
    if (distance[k] == null || r < distance[k] - 0.3) continue;
    samples[k].push(sample(uv.getX(i), uv.getY(i)));
  }
  // The wall's own paint is the most common colour there (posters and shelves
  // vary): take the fullest bin of a coarse colour histogram and average it.
  let colours = samples.map(list => {
    if (list.length < 5) return null;
    const bins = new Map();
    for (const c of list) {
      const key = (c[0] >> 4) << 8 | (c[1] >> 4) << 4 | (c[2] >> 4);
      if (!bins.has(key)) bins.set(key, []);
      bins.get(key).push(c);
    }
    const part = [...bins.values()].sort((a, b) => b.length - a.length)[0];
    const sum = part.reduce((acc, c) => acc.map((v, j) => v + c[j]), [0, 0, 0]);
    return new THREE.Color().setRGB(...sum.map(v => v / part.length / 255), THREE.SRGBColorSpace);
  });
  // Fill gaps from neighbours, then smooth so neighbouring strips blend.
  const fallback = new THREE.Color(WALL_BAND_COLOR);
  for (let pass = 0; pass < steps && colours.some(c => !c); pass++) {
    colours = colours.map((c, k) => c ?? colours[(k + 1) % steps] ?? colours[(k + steps - 1) % steps] ?? null);
  }
  colours = colours.map(c => c ?? fallback);
  const smooth = colours.map((c, k) => c.clone().add(colours[(k + 1) % steps]).add(colours[(k + steps - 1) % steps]).multiplyScalar(1 / 3));

  const vertices = [], vertexColours = [];
  const corner = 0.84; // shade where the wall meets the ceiling
  for (let k = 0; k < steps; k++) {
    const a = distance[k], b = distance[(k + 1) % steps];
    if (a == null || b == null) continue;
    const ta = (k / steps) * Math.PI * 2 - Math.PI, tb = ((k + 1) / steps) * Math.PI * 2 - Math.PI;
    const pa = [cx + Math.cos(ta) * a, cz + Math.sin(ta) * a], pb = [cx + Math.cos(tb) * b, cz + Math.sin(tb) * b];
    const ca = smooth[k], cb = smooth[(k + 1) % steps];
    const ta2 = ca.clone().multiplyScalar(corner), tb2 = cb.clone().multiplyScalar(corner);
    vertices.push(pa[0], BAND_BOTTOM, pa[1], pb[0], BAND_BOTTOM, pb[1], pb[0], CEILING_Y, pb[1]);
    vertices.push(pa[0], BAND_BOTTOM, pa[1], pb[0], CEILING_Y, pb[1], pa[0], CEILING_Y, pa[1]);
    for (const c of [ca, cb, tb2, ca, tb2, ta2]) vertexColours.push(c.r, c.g, c.b);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(vertexColours, 3));
  return new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({vertexColors: true, side: THREE.DoubleSide}));
}

// Drop the scanned target dryer so the photo box can stand in its place:
// everything inside its footprint and up to 20 cm in front of its face (door
// ring, card reader, stickers), from just above the floor to the shelf rim. Any scan
// piece left there would sit over the photo and stay put while the photo box
// vibrates. The floor, the shelf rim above and the neighbours stay.
function cutTarget(mesh) {
  const geometry = mesh.geometry;
  const position = geometry.getAttribute('position');
  const index = geometry.index;
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), d = new THREE.Vector3();
  const kept = [];
  let removed = 0;
  for (let i = 0; i < index.count; i += 3) {
    const ia = index.getX(i), ib = index.getX(i + 1), ic = index.getX(i + 2);
    a.fromBufferAttribute(position, ia); b.fromBufferAttribute(position, ib); c.fromBufferAttribute(position, ic);
    d.copy(a).add(b).add(c).divideScalar(3).sub(TARGET.front);
    const x = d.dot(RIGHT), z = d.dot(FRONT), y = d.y;
    // Right at the face start 1 cm up (the scanned floor curls up over the
    // kick plate there), within 6 cm 3 cm up, further out 10 cm up so an
    // uneven scanned floor stays whole.
    const floorClear = z < 0.03 ? 0.01 : z < 0.06 ? 0.03 : 0.1;
    // In front (z > -10 cm) also clear 3 cm into the neighbours, so their ragged
    // scanned edges cannot cut into the state frame; the dark socket shows there.
    const halfWidth = TARGET.size.x / 2 + (z > -0.1 ? 0.03 : 0.005);
    // In front also clear the 3.5 cm strip between its top and the shelf rim,
    // where the scan smeared the top sticker; the socket shows there as shadow.
    const top = TARGET.size.y + (z > -0.1 ? 0.035 : -0.005);
    if (z > -TARGET.size.z - 0.05 && z < 0.2 && Math.abs(x) < halfWidth && y > floorClear && y < top) {
      removed++;
      continue;
    }
    kept.push(ia, ib, ic);
  }
  geometry.setIndex(kept);
  return removed;
}

export async function mountViewer(container, {onProgress} = {}) {
  const renderer = new THREE.WebGLRenderer({antialias: true, alpha: true});
  let resizeObserver, visibilityObserver;
  try {
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    const scene = new THREE.Scene();
    // No background: cracks in the scan stay transparent and gapFill paints them
    // from the surrounding pixels.
    const gapFill = createGapFill(renderer, CEILING_COLOR);

    const [gltf, dryer] = await Promise.all([
      new GLTFLoader().loadAsync(new URL('../assets/laundry-room.glb', import.meta.url).href, event => {
        if (event.total) onProgress?.(event.loaded / event.total);
      }),
      loadTargetDryer({
        photoUrl: new URL('../assets/target-dryer-front.jpg', import.meta.url).href,
        size: TARGET.size,
      }).catch(() => null),
    ]);
    let room = null;
    gltf.scene.traverse(node => {
      if (!node.isMesh || room) return;
      room = node;
      // The scan's texture is already lit; draw it as is from both sides.
      node.material = new THREE.MeshBasicMaterial({map: node.material.map, side: THREE.DoubleSide});
    });
    if (!room) throw new Error('room scan has no mesh');
    const removed = dryer ? cutTarget(room) : 0;
    scene.add(gltf.scene);
    // Flat ceiling over the whole scan.
    const box = new THREE.Box3().setFromObject(gltf.scene);
    const ceiling = new THREE.Mesh(
      new THREE.PlaneGeometry(box.max.x - box.min.x + 2, box.max.z - box.min.z + 2),
      new THREE.MeshBasicMaterial({map: ceilingTexture(), side: THREE.DoubleSide}));
    ceiling.rotation.x = Math.PI / 2;
    ceiling.position.set((box.min.x + box.max.x) / 2, CEILING_Y, (box.min.z + box.max.z) / 2);
    scene.add(ceiling, wallBand(room));
    if (dryer) {
      dryer.group.position.copy(DRYER_CENTER);
      dryer.group.rotation.y = TARGET.yaw;
      scene.add(dryer.group);
    }

    // HTML label that follows the target dryer on screen, and a button back to it.
    const tag = document.createElement('span');
    tag.className = 'twin-tag';
    tag.innerHTML = '<i aria-hidden="true"></i>대상 건조기';
    const home = document.createElement('button');
    home.type = 'button';
    home.className = 'twin-home';
    home.textContent = '대상 건조기 보기';
    home.hidden = true;
    const hint = document.createElement('span');
    hint.className = 'twin-hint';
    hint.textContent = '좌우로 드래그해서 둘러보기';
    container.append(tag, home, hint);
    const tagAnchor = TARGET.front.clone().setY(TARGET.size.y + 0.05);

    const camera = new THREE.PerspectiveCamera(MIN_FOV, 1, 0.05, 50);
    camera.position.copy(EYE);
    camera.rotation.order = 'YXZ';

    // Look-around: yaw is unlimited, pitch is clamped. The view eases to the
    // aimed angles. Touch keeps vertical page scrolling (touch-action: pan-y),
    // so on phones a drag turns left/right; a mouse can also tilt.
    const view = {yaw: HOME.yaw, pitch: HOME.pitch, aimYaw: HOME.yaw, aimPitch: HOME.pitch};
    let drag = null;
    let pitchMax = PITCH_MIN; // set by frame() from the current lens
    const canvas = renderer.domElement;
    canvas.addEventListener('pointerdown', event => {
      drag = {id: event.pointerId, x: event.clientX, y: event.clientY};
      try { canvas.setPointerCapture(event.pointerId); } catch { /* pointer already gone */ }
      hint.hidden = true;
    });
    canvas.addEventListener('pointermove', event => {
      if (!drag || drag.id !== event.pointerId) return;
      view.aimYaw += (event.clientX - drag.x) * DRAG_SPEED;
      view.aimPitch = THREE.MathUtils.clamp(view.aimPitch + (event.clientY - drag.y) * DRAG_SPEED, PITCH_MIN, pitchMax);
      drag.x = event.clientX; drag.y = event.clientY;
    });
    const endDrag = event => { if (drag?.id === event.pointerId) drag = null; };
    canvas.addEventListener('pointerup', endDrag);
    canvas.addEventListener('pointercancel', endDrag);
    home.addEventListener('click', () => {
      view.aimYaw = view.yaw + angleTo(view.yaw, HOME.yaw);
      view.aimPitch = HOME.pitch;
    });

    function frame() {
      const w = container.clientWidth, h = container.clientHeight;
      if (!w || !h) return;
      renderer.setSize(w, h);
      camera.aspect = w / h;
      // Widen the lens on narrow screens so the neighbouring machines stay in view.
      const needed = 2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(MIN_HFOV) / 2) / camera.aspect);
      camera.fov = Math.max(MIN_FOV, THREE.MathUtils.radToDeg(needed));
      pitchMax = Math.max(PITCH_MIN, TOP_EDGE_MAX - THREE.MathUtils.degToRad(camera.fov) / 2);
      view.aimPitch = Math.min(view.aimPitch, pitchMax);
      view.pitch = Math.min(view.pitch, pitchMax);
      camera.updateProjectionMatrix();
    }
    resizeObserver = new ResizeObserver(frame);
    resizeObserver.observe(container);
    canvas.setAttribute('aria-label', '5층 세탁실 실사 3D (보기 전용). 테두리 빛이 있는 건조기가 대상입니다.');
    container.append(canvas);
    frame();

    let state = 'unknown';
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const vibrating = () => Boolean(dryer) && state === 'running' && !reduced.matches;
    const projected = new THREE.Vector3();
    function render(t) {
      if (dryer) {
        dryer.setGlow(...STATE_GLOW[state]);
        dryer.vibrate(t / 1000, vibrating() ? 1 : 0);
      }
      const ease = reduced.matches ? 1 : 0.18;
      view.yaw += (view.aimYaw - view.yaw) * ease;
      view.pitch += (view.aimPitch - view.pitch) * ease;
      // three.js cameras look down -z: yaw 0 here means looking towards +z.
      camera.rotation.set(view.pitch, view.yaw + Math.PI, 0);
      gapFill.render(scene, camera);

      projected.copy(tagAnchor).project(camera);
      const visible = projected.z < 1 && Math.abs(projected.x) < 1.05 && Math.abs(projected.y) < 1.05;
      tag.hidden = !visible;
      // Keep the tag inside the panel on narrow screens; its pointer still
      // aims at the real spot.
      const tagX = (projected.x + 1) / 2 * container.clientWidth;
      const half = tag.offsetWidth / 2;
      const tagLeft = THREE.MathUtils.clamp(tagX, half + 6, Math.max(half + 6, container.clientWidth - half - 6));
      tag.style.left = `${tagLeft}px`;
      tag.style.setProperty('--point', `${THREE.MathUtils.clamp(tagX - tagLeft, 8 - half, half - 8)}px`);
      tag.style.top = `${(1 - projected.y) / 2 * container.clientHeight}px`;
      home.hidden = Math.abs(angleTo(view.yaw, HOME.yaw)) < 0.25 && Math.abs(view.pitch - HOME.pitch) < 0.2;
    }
    // Pause rendering while the panel is off screen.
    visibilityObserver = new IntersectionObserver(entries => {
      renderer.setAnimationLoop(entries.some(entry => entry.isIntersecting) ? render : null);
    });
    visibilityObserver.observe(container);
    renderer.setAnimationLoop(render);

    container.dataset.scene = 'ready';
    container.dataset.room = 'mesh';
    container.dataset.targetModel = dryer ? 'photo' : 'scan';
    container.dataset.cutTriangles = String(removed);

    const dispose = () => {
      resizeObserver.disconnect(); visibilityObserver.disconnect();
      renderer.setAnimationLoop(null); gapFill.dispose(); renderer.dispose();
    };
    addEventListener('pagehide', dispose, {once: true});
    return {
      setState(nextState) {
        state = STATES.includes(nextState) ? nextState : 'unknown';
        container.dataset.targetState = state;
        container.dataset.motion = vibrating() ? 'vibrating' : 'still';
      },
    };
  } catch (error) {
    resizeObserver?.disconnect();
    visibilityObserver?.disconnect();
    renderer.dispose();
    throw error;
  }
}
