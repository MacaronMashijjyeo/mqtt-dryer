import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {COLUMNS} from './room.mjs';

// 3D laundry room: four washers with a dryer stacked on each. dryer.glb is
// downloaded once and cloned four times (geometry and textures are shared).
// Only the target dryer keeps its real texture and the state colour; the other
// three are drawn as grey "not monitored" units. Nothing here measures motion
// or controls a device: colours and the small shake only mirror the state.
// The GLB faces +z (door side) and is a single mesh, so there is no separate
// drum node yet (see README: drum rotation is the next step).

const STATE_COLORS = {running: 0xe5484d, 'not-running': 0x8a9099, unknown: 0xf2a93b};
const TINT = {running: 0.32, 'not-running': 0, unknown: 0.3};
const UNIT_H = 0.85;
const GAP = 0.05;

function buildWasher(width, height, depth) {
  const group = new THREE.Group();
  const body = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), new THREE.MeshStandardMaterial({color: 0xdfe2e8, roughness: 0.85}));
  body.position.y = height / 2;
  const panel = new THREE.Mesh(new THREE.BoxGeometry(width * 0.96, 0.07, 0.012), new THREE.MeshStandardMaterial({color: 0xc4c8d0, roughness: 0.8}));
  panel.position.set(0, height - 0.07, depth / 2 + 0.006);
  const radius = width * 0.3;
  const door = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, 0.02, 48), new THREE.MeshStandardMaterial({color: 0x535b66, roughness: 0.4}));
  door.rotation.x = Math.PI / 2;
  door.position.set(0, height * 0.45, depth / 2 + 0.01);
  const ring = new THREE.Mesh(new THREE.TorusGeometry(radius, 0.022, 12, 48), new THREE.MeshStandardMaterial({color: 0xa9afb8, roughness: 0.5}));
  ring.position.copy(door.position).setZ(depth / 2 + 0.02);
  group.add(body, panel, door, ring);
  return group;
}

// Grey, washed-out copy of the real material for unmonitored dryers.
function ghostMaterial(material) {
  const ghost = material.clone();
  ghost.color = new THREE.Color(0xd9dce2);
  ghost.emissive = new THREE.Color(0x9aa0aa);
  ghost.emissiveIntensity = 0.55;
  ghost.metalness = 0;
  ghost.roughness = 0.9;
  return ghost;
}

export async function mountViewer(container, {onProgress} = {}) {
  const renderer = new THREE.WebGLRenderer({antialias: true, alpha: true});
  let resizeObserver, visibilityObserver;
  try {
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    const scene = new THREE.Scene();
    scene.add(new THREE.HemisphereLight(0xffffff, 0xdfe2e8, 1.6));
    const sun = new THREE.DirectionalLight(0xffffff, 2.2);
    sun.position.set(-2, 5, 4);
    scene.add(sun);

    const url = new URL('../dryer.glb', import.meta.url).href;
    const gltf = await new GLTFLoader().loadAsync(url, event => {
      if (event.total) onProgress?.(event.loaded / event.total);
    });
    const source = gltf.scene;
    const box = new THREE.Box3().setFromObject(source);
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    const scale = UNIT_H / size.y;
    const width = size.x * scale, depth = size.z * scale;
    const pitch = width + GAP;
    const firstX = -((COLUMNS.length - 1) / 2) * pitch;

    const floor = new THREE.Mesh(new THREE.PlaneGeometry(10, 8), new THREE.MeshStandardMaterial({color: 0xeef0f4, roughness: 1}));
    floor.rotation.x = -Math.PI / 2;
    const wall = new THREE.Mesh(new THREE.PlaneGeometry(10, 4), new THREE.MeshStandardMaterial({color: 0xe3e6ec, roughness: 1}));
    wall.position.set(0, 2, -depth / 2 - 0.04);
    scene.add(floor, wall);

    let target = null, targetMaterials = [], outline = null, baseX = 0;
    for (const column of COLUMNS) {
      const x = firstX + (column.column - 1) * pitch;
      const washer = buildWasher(width, UNIT_H, depth);
      washer.position.x = x;
      scene.add(washer);

      const dryer = source.clone(true);
      dryer.scale.setScalar(scale);
      dryer.position.set(x - center.x * scale, UNIT_H + 0.008 - box.min.y * scale, -center.z * scale);
      dryer.traverse(node => {
        if (!node.isMesh) return;
        if (column.dryer.monitored) {
          node.material = node.material.clone();
          targetMaterials.push(node.material);
        } else {
          node.material = ghostMaterial(node.material);
        }
      });
      scene.add(dryer);
      if (column.dryer.monitored) {
        target = dryer;
        baseX = dryer.position.x;
        const edges = new THREE.EdgesGeometry(new THREE.BoxGeometry(width + 0.03, UNIT_H + 0.03, depth + 0.03));
        outline = new THREE.LineSegments(edges, new THREE.LineBasicMaterial({color: STATE_COLORS.unknown}));
        outline.position.set(x, UNIT_H * 1.5 + 0.008, 0);
        scene.add(outline);
      }
    }

    // HTML label that follows the target dryer on screen.
    const tag = document.createElement('span');
    tag.className = 'twin-tag';
    tag.innerHTML = '<i aria-hidden="true"></i>대상 건조기';
    container.append(tag);
    const tagAnchor = new THREE.Vector3(firstX, UNIT_H * 2 + 0.06, 0);

    const camera = new THREE.PerspectiveCamera(32, 1, 0.05, 50);
    const lookAt = new THREE.Vector3(firstX + pitch * 1.25, UNIT_H * 1.0, 0);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.copy(lookAt);
    controls.enablePan = false;
    controls.enableZoom = false;
    controls.enableDamping = true;
    controls.minPolarAngle = 0.75;
    controls.maxPolarAngle = 1.42;

    function frame() {
      const w = container.clientWidth, h = container.clientHeight;
      if (!w || !h) return;
      renderer.setSize(w, h);
      camera.aspect = w / h;
      // Pull the camera back on narrow screens so all four columns fit.
      const distance = 3.9 * Math.max(1, 1.4 / camera.aspect);
      const direction = new THREE.Vector3(-0.55, 0.42, 1).normalize();
      camera.position.copy(lookAt).addScaledVector(direction, distance);
      camera.updateProjectionMatrix();
      const azimuth = Math.atan2(direction.x, direction.z);
      controls.minAzimuthAngle = azimuth - 0.6;
      controls.maxAzimuthAngle = azimuth + 0.9;
      controls.update();
    }
    resizeObserver = new ResizeObserver(frame);
    resizeObserver.observe(container);
    renderer.domElement.setAttribute('aria-label', '세탁실 대표 3D 모형 (보기 전용). 표시된 건조기가 센서 부착 대상입니다.');
    container.append(renderer.domElement);
    frame();

    let state = 'unknown', simulation = false;
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const projected = new THREE.Vector3();
    function render(t) {
      // Synthetic display motion only in simulation; never a measured pose.
      target.position.x = baseX + (simulation && state === 'running' && !reduced.matches ? Math.sin(t * 0.022) * 0.004 : 0);
      controls.update();
      renderer.render(scene, camera);
      projected.copy(tagAnchor).project(camera);
      tag.style.left = `${(projected.x + 1) / 2 * container.clientWidth}px`;
      tag.style.top = `${(1 - projected.y) / 2 * container.clientHeight}px`;
    }
    // Pause rendering while the panel is off screen.
    visibilityObserver = new IntersectionObserver(entries => {
      renderer.setAnimationLoop(entries.some(entry => entry.isIntersecting) ? render : null);
    });
    visibilityObserver.observe(container);
    renderer.setAnimationLoop(render);

    container.dataset.scene = 'ready';
    container.dataset.dryers = String(COLUMNS.length);
    container.dataset.washers = String(COLUMNS.length);

    const white = new THREE.Color(0xffffff);
    const dispose = () => {
      resizeObserver.disconnect(); visibilityObserver.disconnect();
      renderer.setAnimationLoop(null); controls.dispose(); renderer.dispose();
    };
    addEventListener('pagehide', dispose, {once: true});
    return {
      setState(nextState, isSimulation) {
        state = STATE_COLORS[nextState] ? nextState : 'unknown';
        simulation = isSimulation;
        const tint = white.clone().lerp(new THREE.Color(STATE_COLORS[state]), TINT[state]);
        for (const material of targetMaterials) material.color.copy(tint);
        outline.material.color.setHex(STATE_COLORS[state]);
        container.dataset.targetState = state;
      },
    };
  } catch (error) {
    resizeObserver?.disconnect();
    visibilityObserver?.disconnect();
    renderer.dispose();
    throw error;
  }
}
