import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';

export async function mountViewer(container) {
  const renderer = new THREE.WebGLRenderer({antialias:true, alpha:true});
  let observer;
  try {
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(40, 1, .05, 100); camera.position.set(2, 1.4, 2.6);
    const controls = new OrbitControls(camera, renderer.domElement); controls.target.set(0,.5,0);
    controls.enablePan = false; controls.enableZoom = false; controls.enableDamping = true;
    scene.add(new THREE.AmbientLight(0xffffff, 2.4));
    const sun = new THREE.DirectionalLight(0xffffff, 3); sun.position.set(3,5,4); scene.add(sun);
    // Reuse the original asset; no second model copy or remote device connection.
    const gltf = await new GLTFLoader().loadAsync(new URL('../dryer.glb', import.meta.url).href);
    const model = gltf.scene; const box = new THREE.Box3().setFromObject(model); const size = box.getSize(new THREE.Vector3());
    model.scale.setScalar(1.4 / Math.max(size.x,size.y,size.z));
    box.setFromObject(model); const center = box.getCenter(new THREE.Vector3());
    model.position.x -= center.x; model.position.z -= center.z; model.position.y -= box.min.y;
    scene.add(model); controls.target.y = .65;
    let state = 'unknown', simulation = false;
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const baseX = model.position.x;
    observer = new ResizeObserver(() => {
      const width=container.clientWidth,height=container.clientHeight;
      renderer.setSize(width,height); camera.aspect=width/Math.max(1,height); camera.updateProjectionMatrix();
    }); observer.observe(container);
    renderer.domElement.setAttribute('aria-label','건조기 3D 모델 (보기 전용)');
    container.append(renderer.domElement);
    renderer.setAnimationLoop(t => {
      // Explicitly synthetic display motion, not a measured pose or a control.
      model.position.x = baseX + (simulation && state === 'running' && !reduced.matches ? Math.sin(t*.022)*.006 : 0);
      controls.update(); renderer.render(scene,camera);
    });
    const dispose = () => { observer.disconnect(); renderer.setAnimationLoop(null); controls.dispose(); renderer.dispose(); };
    addEventListener('pagehide',dispose,{once:true});
    return {setState(next,isSimulation) { state=next; simulation=isSimulation; }};
  } catch (error) { observer?.disconnect(); renderer.dispose(); throw error; }
}
