import * as THREE from 'three';
import {SparkRenderer, SplatMesh, SplatEdit, SplatEditSdf, SplatEditSdfType, SplatEditRgbaBlendMode} from '@sparkjsdev/spark';

// 3D laundry room: a Gaussian-splat capture of the real 5F laundry room
// (assets/laundry-room.spz, rendered with Spark). Nothing in the room is
// modelled by hand. The target dryer is the real dryer in the capture: only
// its region is colour-shifted towards the state colour (multiply, so the
// captured texture stays), and an HTML tag marks it. The rest of the room is
// left as captured. Nothing here measures motion or controls a device; the
// colour only mirrors the displayed state.

// Target dryer in the capture's coordinates (metres, +y up). Read off the
// splat by ray hits and a top-down slice, then checked with an overlay box
// against the user's photo (2026-12-11). Re-measure if the capture changes.
const TARGET = Object.freeze({
  center: new THREE.Vector3(0.981, -0.23, 4.147),
  size: new THREE.Vector3(0.62, 1.04, 0.75),
  yaw: Math.atan2(-0.936, -0.351), // front faces (-0.936, 0, -0.351), into the room
});
const FRONT = new THREE.Vector3(Math.sin(TARGET.yaw), 0, Math.cos(TARGET.yaw));
const FRONT_CENTER = TARGET.center.clone().addScaledVector(FRONT, TARGET.size.z / 2);

// The viewer stands in front of the target dryer at eye level (~1.5 m),
// 1.4 m away and 15° off its front axis, and turns in place. Straight-on
// (0°) views are blurry because the room was filmed walking along the row;
// 15° is the most frontal angle that stays sharp. The camera never moves,
// since the capture blurs quickly away from where it was filmed.
const EYE = new THREE.Vector3(-0.51, 0.8, 3.2);
const HOME_AIM = FRONT_CENTER.clone().setY(-0.05);
const PITCH_MIN = THREE.MathUtils.degToRad(-40), PITCH_MAX = THREE.MathUtils.degToRad(25);
const MIN_FOV = 52, MIN_HFOV = 62; // degrees; the lens widens on narrow screens
const DRAG_SPEED = 0.005; // radians per CSS pixel

const STATES = ['running', 'not-running', 'unknown'];
// Per-channel multipliers on the target's captured colours (texture is kept).
const TINT = {
  running: new THREE.Color(1.5, 0.72, 0.72),
  'not-running': new THREE.Color(1.06, 1.06, 1.08),
  unknown: new THREE.Color(1.3, 1.0, 0.62),
};
const WHITE = new THREE.Color(1, 1, 1);

function aimAngles(point) {
  const d = point.clone().sub(EYE);
  return {yaw: Math.atan2(d.x, d.z), pitch: Math.atan2(d.y, Math.hypot(d.x, d.z))};
}
const HOME = aimAngles(HOME_AIM);
// Shortest signed angle from a to b.
const angleTo = (a, b) => Math.atan2(Math.sin(b - a), Math.cos(b - a));

export async function mountViewer(container, {onProgress} = {}) {
  const renderer = new THREE.WebGLRenderer({antialias: false, alpha: true});
  let resizeObserver, visibilityObserver, splat;
  try {
    // Full sharpness up to 2x; above that the extra pixels cost more than they show.
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
    const scene = new THREE.Scene();
    scene.add(new SparkRenderer({renderer}));

    splat = new SplatMesh({
      url: new URL('../assets/laundry-room.spz', import.meta.url).href,
      onProgress: event => { if (event.total) onProgress?.(event.loaded / event.total); },
    });
    scene.add(splat);
    await splat.initialized;

    // Shift only the target's colours towards the state colour.
    const tintBox = new SplatEditSdf({type: SplatEditSdfType.BOX});
    tintBox.position.copy(TARGET.center);
    tintBox.rotation.y = TARGET.yaw;
    tintBox.scale.copy(TARGET.size).multiplyScalar(0.5); // box SDF takes half extents
    tintBox.opacity = 1; // keep the splats' own alpha
    const tint = new SplatEdit({rgbaBlendMode: SplatEditRgbaBlendMode.MULTIPLY, softEdge: 0.03});
    tint.add(tintBox);
    scene.add(tint);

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
    const tagAnchor = FRONT_CENTER.clone().setY(TARGET.center.y + TARGET.size.y / 2 + 0.04);

    const camera = new THREE.PerspectiveCamera(MIN_FOV, 1, 0.05, 50);
    camera.position.copy(EYE);
    camera.rotation.order = 'YXZ';

    // Look-around: yaw is unlimited, pitch is clamped. The view eases to the
    // aimed angles. Touch keeps vertical page scrolling (touch-action: pan-y),
    // so on phones a drag turns left/right; a mouse can also tilt.
    const view = {yaw: HOME.yaw, pitch: HOME.pitch, aimYaw: HOME.yaw, aimPitch: HOME.pitch};
    let drag = null;
    const canvas = renderer.domElement;
    canvas.addEventListener('pointerdown', event => {
      drag = {id: event.pointerId, x: event.clientX, y: event.clientY};
      canvas.setPointerCapture(event.pointerId);
      hint.hidden = true;
    });
    canvas.addEventListener('pointermove', event => {
      if (!drag || drag.id !== event.pointerId) return;
      view.aimYaw += (event.clientX - drag.x) * DRAG_SPEED;
      view.aimPitch = THREE.MathUtils.clamp(view.aimPitch + (event.clientY - drag.y) * DRAG_SPEED, PITCH_MIN, PITCH_MAX);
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
      // Widen the lens on narrow screens instead of stepping back out of the sharp area.
      const needed = 2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(MIN_HFOV) / 2) / camera.aspect);
      camera.fov = Math.max(MIN_FOV, THREE.MathUtils.radToDeg(needed));
      camera.updateProjectionMatrix();
    }
    resizeObserver = new ResizeObserver(frame);
    resizeObserver.observe(container);
    canvas.setAttribute('aria-label', '5층 세탁실 실사 3D (보기 전용). 색으로 표시된 건조기가 대상입니다.');
    container.append(canvas);
    frame();

    let state = 'unknown', simulation = false;
    const tintColor = TINT.unknown.clone();
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const projected = new THREE.Vector3();
    function render(t) {
      // A slow pulse only in simulation; never a measured motion.
      const pulse = simulation && state === 'running' && !reduced.matches ? 0.6 + 0.4 * Math.sin(t * 0.004) : 1;
      tintBox.color.copy(WHITE).lerp(tintColor, pulse);
      const ease = reduced.matches ? 1 : 0.18;
      view.yaw += (view.aimYaw - view.yaw) * ease;
      view.pitch += (view.aimPitch - view.pitch) * ease;
      // three.js cameras look down -z: yaw 0 here means looking towards +z.
      camera.rotation.set(view.pitch, view.yaw + Math.PI, 0);
      renderer.render(scene, camera);

      projected.copy(tagAnchor).project(camera);
      const visible = projected.z < 1 && Math.abs(projected.x) < 1.05 && Math.abs(projected.y) < 1.05;
      tag.hidden = !visible;
      tag.style.left = `${(projected.x + 1) / 2 * container.clientWidth}px`;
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
    container.dataset.splats = String(splat.numSplats);

    const dispose = () => {
      resizeObserver.disconnect(); visibilityObserver.disconnect();
      renderer.setAnimationLoop(null); splat.dispose(); renderer.dispose();
    };
    addEventListener('pagehide', dispose, {once: true});
    return {
      setState(nextState, isSimulation) {
        state = STATES.includes(nextState) ? nextState : 'unknown';
        simulation = isSimulation;
        tintColor.copy(TINT[state]);
        container.dataset.targetState = state;
      },
    };
  } catch (error) {
    resizeObserver?.disconnect();
    visibilityObserver?.disconnect();
    splat?.dispose();
    renderer.dispose();
    throw error;
  }
}
