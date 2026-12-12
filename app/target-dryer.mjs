import * as THREE from 'three';

// Target dryer that stands in for its blurry splat region: a box whose front
// is the user's straight-on photo of this dryer (assets/target-dryer-front.jpg,
// cropped to the cabinet, 1025 x 1412 px) and whose sides take the cabinet
// colour sampled from that photo. The state is shown by a coloured frame around
// the front edge, not by recolouring the dryer, and "running" makes the whole
// dryer vibrate slightly. Both are display effects, not measurements.

const CABINET_SRGB = [102, 85, 73];            // sampled from the photo's side panels
const CORNER_RADII = [52, 52, 12, 12];         // px at 1025 px wide: top corners are rounder
const PHOTO_BRIGHTNESS = 0.86;                  // the photo is lit brighter than the capture

function roundedPhoto(image) {
  const canvas = document.createElement('canvas');
  canvas.width = image.width; canvas.height = image.height;
  const g = canvas.getContext('2d');
  const scale = image.width / 1025;
  g.beginPath();
  g.roundRect(0, 0, image.width, image.height, CORNER_RADII.map(r => r * scale));
  g.clip();
  g.drawImage(image, 0, 0);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

// White rounded frame on the dryer's outline: a crisp line about 3 cm wide
// with a soft halo outside it. The material colour turns it into the state colour.
function glowTexture() {
  const w = 1024, h = 1400, pad = 80; // the frame's centre line sits on the dryer's edge
  const canvas = document.createElement('canvas');
  canvas.width = w; canvas.height = h;
  const g = canvas.getContext('2d');
  g.strokeStyle = '#fff';
  g.shadowColor = '#fff';
  const frame = () => { g.beginPath(); g.roundRect(pad, pad, w - pad * 2, h - pad * 2, 22); g.stroke(); };
  g.globalAlpha = 0.35; g.shadowBlur = 32; g.lineWidth = 48; frame(); // halo
  g.globalAlpha = 1; g.shadowBlur = 0; g.lineWidth = 34; frame();     // line
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return {texture, pad: pad / w, padY: pad / h};
}

export async function loadTargetDryer({photoUrl, size}) {
  const image = await new THREE.ImageLoader().loadAsync(photoUrl);
  const cabinet = new THREE.Color().setRGB(...CABINET_SRGB.map(v => v / 255), THREE.SRGBColorSpace);
  const side = new THREE.MeshBasicMaterial({color: cabinet.clone().multiplyScalar(0.72)});
  const top = new THREE.MeshBasicMaterial({color: cabinet.clone().multiplyScalar(0.9)});
  const front = new THREE.MeshBasicMaterial({map: roundedPhoto(image), alphaTest: 0.5});
  front.color.setScalar(PHOTO_BRIGHTNESS);
  // BoxGeometry face order: +x, -x, +y, -y, +z (front), -z.
  const box = new THREE.Mesh(new THREE.BoxGeometry(size.x, size.y, size.z), [side, side, top, side, front, side]);

  const glowMap = glowTexture();
  const glow = new THREE.Mesh(
    new THREE.PlaneGeometry(size.x / (1 - glowMap.pad * 2), size.y / (1 - glowMap.padY * 2)),
    new THREE.MeshBasicMaterial({map: glowMap.texture, transparent: true, depthWrite: false, depthTest: false}));
  // 3 cm proud of the face and drawn over everything: nothing stands between the
  // viewer and the target, so no scanned scrap (shelf rim, neighbours' edges) may cover it.
  glow.position.z = size.z / 2 + 0.03;
  glow.renderOrder = 5;

  // Dark socket just behind the front, a little wider than the dryer and up to
  // the shelf rim 4 cm above it: the ragged edges where the scanned dryer was
  // cut away read as a shadow gap.
  const socket = new THREE.Mesh(new THREE.BoxGeometry(size.x + 0.08, size.y + 0.04, size.z),
    new THREE.MeshBasicMaterial({color: 0x26221f}));
  socket.position.set(0, 0.02, -0.012);

  // The shaker carries the vibration so the anchor keeps the measured position.
  const shaker = new THREE.Group();
  shaker.add(box, glow);
  const group = new THREE.Group();
  group.add(socket, shaker);
  return {
    group,
    setGlow(color, opacity) {
      glow.material.color.copy(color);
      glow.material.opacity = opacity;
    },
    // Small, irregular shake (a few millimetres); zero restores the rest pose.
    vibrate(seconds, amount) {
      const t = seconds * Math.PI * 2;
      shaker.position.set(
        amount * (0.0035 * Math.sin(t * 11) + 0.0015 * Math.sin(t * 17.3)),
        amount * (0.0018 * Math.sin(t * 13.7)),
        amount * (0.0012 * Math.sin(t * 7.9)));
      shaker.rotation.z = amount * 0.0025 * Math.sin(t * 9.1);
    },
  };
}
