import * as THREE from 'three';

// Fills cracks in the room scan. The scanned machines and walls are open
// shells (no backs), so any crack between triangles shows whatever is behind
// them, which reads as a white or black tear. The scene is drawn into an
// offscreen target with a transparent clear, and a second pass paints every
// uncovered pixel from the nearest covered pixels around it, so a crack takes
// the colours of its two sides. Partly covered pixels (antialiased edges, the
// soft halo of the state frame) are topped up the same way.

const vertexShader = /* glsl */`
  varying vec2 vUv;
  void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }
`;

// Each uncovered pixel looks along 8 directions at doubling distances (1-128 px)
// for the first covered pixel, and blends what it finds by inverse square distance.
const fragmentShader = /* glsl */`
  uniform sampler2D tScene;
  uniform vec2 texel;
  uniform vec3 fallback;
  varying vec2 vUv;
  void main() {
    vec4 c = texture2D(tScene, vUv);
    if (c.a > 0.995) { gl_FragColor = vec4(c.rgb, 1.0); }
    else {
      vec3 sum = vec3(0.0); float weight = 0.0;
      for (int d = 0; d < 8; d++) {
        float angle = float(d) * 0.7853982 + 0.3926991;
        vec2 dir = vec2(cos(angle), sin(angle)) * texel;
        float r = 1.0;
        for (int s = 0; s < 8; s++) {
          vec4 n = texture2D(tScene, vUv + dir * r);
          if (n.a > 0.995) { float w = 1.0 / (r * r); sum += n.rgb * w; weight += w; break; }
          r *= 2.0;
        }
      }
      vec3 fill = weight > 0.0 ? sum / weight : fallback;
      // Scene colours over a transparent clear are premultiplied by coverage.
      gl_FragColor = vec4(c.rgb + (1.0 - c.a) * fill, 1.0);
    }
    #include <colorspace_fragment>
  }
`;

export function createGapFill(renderer, fallbackColor) {
  const target = new THREE.WebGLRenderTarget(1, 1, {type: THREE.HalfFloatType, samples: 4});
  const material = new THREE.ShaderMaterial({
    uniforms: {
      tScene: {value: target.texture},
      texel: {value: new THREE.Vector2()},
      fallback: {value: new THREE.Color(fallbackColor)},
    },
    vertexShader, fragmentShader, depthTest: false, depthWrite: false, toneMapped: false,
  });
  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material);
  quad.frustumCulled = false;
  const quadScene = new THREE.Scene();
  quadScene.add(quad);
  const quadCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const size = new THREE.Vector2();

  return {
    render(scene, camera) {
      renderer.getDrawingBufferSize(size);
      if (target.width !== size.x || target.height !== size.y) {
        target.setSize(size.x, size.y);
        material.uniforms.texel.value.set(1 / size.x, 1 / size.y);
      }
      renderer.setRenderTarget(target);
      renderer.setClearColor(0x000000, 0);
      renderer.clear();
      renderer.render(scene, camera);
      renderer.setRenderTarget(null);
      renderer.render(quadScene, quadCamera);
    },
    dispose() {
      target.dispose(); material.dispose(); quad.geometry.dispose();
    },
  };
}
