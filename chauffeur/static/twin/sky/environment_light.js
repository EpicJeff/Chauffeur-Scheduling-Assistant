import * as THREE from 'three';

const hemispheres = ['top', 'bottom'];
const identity = () => ({top:[1,1,1], bottom:[1,1,1]});
const positive = value => Number.isFinite(value) ? Math.max(0, value) : 0;

// Differences count against the hemisphere's brightest channel: a clear sky's red
// is a third of its blue, so a step the eye cannot see is a large share of it.
const peak = (...lights) => Math.max(1e-6, ...lights.flat().map(positive));
const CHANGE_SHARE = .03;
const isIdentity = c => hemispheres.every(h => c[h].every(v => v === 1));

export function environmentCorrection(cpu, measured, previous = identity(), clear = false) {
  if (!measured) return previous;
  if (clear) return identity();
  const identityShare = isIdentity(previous) ? .07 : .04;
  const correction = Object.fromEntries(hemispheres.map(h => [h, cpu[h].map((v, i) => {
    const ratio = positive(measured[h]?.[i]) / Math.max(1e-6, positive(v));
    return Number.isFinite(ratio) ? ratio : 1;
  })]));
  return hemispheres.every(h => cpu[h].every((v, i) =>
    Math.abs(positive(measured[h]?.[i]) - positive(v)) <= identityShare * peak(cpu[h], measured[h] || []))) ? identity() : correction;
}

export function correctionChanged(cpu, previous, next) {
  if (isIdentity(next) && !isIdentity(previous)) return true;
  const before = applyEnvironmentCorrection(cpu, previous), after = applyEnvironmentCorrection(cpu, next);
  return hemispheres.some(h => after[h].some((v, i) => Math.abs(v - before[h][i]) > CHANGE_SHARE * peak(before[h], after[h])));
}

export function applyEnvironmentCorrection(cpu, correction) {
  return Object.fromEntries(hemispheres.map(h => [h, cpu[h].map((v, i) => positive(v) * correction[h][i])]));
}

// Anchor to the last accepted light, rather than repeatedly mixing each step.
// This makes a scrub out and back reversible even with partial cloud cover.
export function carryEnvironmentCorrection(cpu, next, correction, overcast, fog, weatherChanged = false, wasClear = false) {
  if (isIdentity(correction) && (!weatherChanged || (wasClear && overcast === 0 && fog === 0))) return identity();
  const w = Math.max(0, Math.min(1, Math.max(positive(overcast), positive(fog))));
  const luminance = rgb => rgb.reduce((sum,v,i) => sum + positive(v)*[.2126,.7152,.0722][i],0);
  return Object.fromEntries(hemispheres.map(h => {
    const oldY=luminance(cpu[h]), newY=luminance(next[h]);
    const scale=oldY>1e-12 ? newY/oldY : 1;
    return [h,next[h].map((v,i) => {
      const held=positive(cpu[h][i])*correction[h][i]*(weatherChanged?1:scale);
      const light=weatherChanged?held:positive(v)*correction[h][i]*(1-w)+held*w;
      return positive(v)>1e-12 ? light/v : correction[h][i];
    })];
  }));
}

// CPU mirror of the shader's shared exponent, including RGBA8 quantization.
export function encodeRGBE(rgb) {
  const values = rgb.map(positive), peak = Math.max(...values);
  if (!peak) return [0,0,0,0];
  const exponent = Math.max(-127, Math.min(127, Math.ceil(Math.log2(peak))));
  return [...values.map(v => Math.round(Math.min(1, v * 2 ** -exponent) * 255)), exponent + 128];
}
export function decodeRGBE(bytes) {
  const scale = bytes[3] ? 2 ** (bytes[3] - 128) / 255 : 0;
  return [bytes[0] * scale, bytes[1] * scale, bytes[2] * scale];
}

// three r187 lights matt surfaces from the PMREM cube's last mip (getIBLIrradiance).
// Sampled here directly: the viewer's weather and cloud code add varyings to three's
// shared chunks, which this GLSL3 shader cannot hold.
const fragmentShader = `
precision highp float;
precision highp samplerCube;
uniform samplerCube envMap;
uniform vec3 sideDirection;
out vec4 result;
void main() {
  vec3 direction = gl_FragCoord.x < 1.0 ? vec3(0.0,1.0,0.0)
    : gl_FragCoord.x < 2.0 ? vec3(0.0,-1.0,0.0) : sideDirection;
  vec3 light = max(vec3(0.0), textureLod(envMap, direction, ENVMAP_MAX_LOD).rgb);
  float peak = max(light.r, max(light.g, light.b));
  if (peak <= 0.0) { result = vec4(0.0); return; }
  float exponent = clamp(ceil(log2(peak)), -127.0, 127.0);
  result = vec4(light * exp2(-exponent), (exponent + 128.0) / 255.0);
}`;

export function createEnvironmentLight(renderer) {
  let disposed = false, lost = false, active = null, waiting = null, serial = 0;
  let target, geometry, material, scene, camera;
  const gl = renderer.getContext();
  const unavailable = () => disposed || (gl.isContextLost ? gl.isContextLost() : lost);
  const readFailed = () => gl.getError && gl.getError() !== (gl.NO_ERROR ?? 0);
  function resources(texture) {
    if (!target) {
      target = new THREE.WebGLRenderTarget(3, 1, {format:THREE.RGBAFormat, type:THREE.UnsignedByteType,
        minFilter:THREE.NearestFilter, magFilter:THREE.NearestFilter, depthBuffer:false, stencilBuffer:false, generateMipmaps:false});
      geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.Float32BufferAttribute([-1,-1,0, 3,-1,0, -1,3,0], 3));
      material = new THREE.RawShaderMaterial({name:'twin-environment-light', glslVersion:THREE.GLSL3,
        defines:{ENVMAP_MAX_LOD:'0.0'},
        uniforms:{envMap:{value:null}, sideDirection:{value:new THREE.Vector3(0,0,1)}},
        vertexShader:'precision highp float; in vec3 position; void main() { gl_Position = vec4(position.xy, 0.0, 1.0); }',
        fragmentShader, depthTest:false, depthWrite:false, toneMapped:false, blending:THREE.NoBlending});
      scene = new THREE.Scene();
      const mesh = new THREE.Mesh(geometry, material); mesh.frustumCulled = false; scene.add(mesh);
      camera = new THREE.Camera();
    }
    const lod = (texture.mipmaps.length - 1).toFixed(1);
    if (material.defines.ENVMAP_MAX_LOD !== lod) { material.defines.ENVMAP_MAX_LOD = lod; material.needsUpdate = true; }
    material.uniforms.envMap.value = texture;
  }
  function cleanup(job) {
    clearTimeout(job.timer);
    // Objects from a lost context cannot be reused or deleted on the new one.
    if (!unavailable()) {
      try { if (job.sync) gl.deleteSync(job.sync); } catch { /* Context may have gone away. */ }
      try { if (job.buffer) gl.deleteBuffer(job.buffer); } catch { /* Still settle the caller. */ }
    }
    job.sync = job.buffer = null;
  }
  function finish(job, result) {
    cleanup(job);
    job.resolve(!unavailable() && job.serial === serial ? result : null);
    if (active !== job) return;
    active = null;
    const next = waiting; waiting = null;
    if (next) start(next);
  }
  function poll(job) {
    if (active !== job) return;
    try {
      if (unavailable() || ++job.polls > 250) { finish(job, null); return; }
      const status = gl.clientWaitSync(job.sync, gl.SYNC_FLUSH_COMMANDS_BIT, 0);
      if (status === gl.WAIT_FAILED) { finish(job, null); return; }
      if (status === gl.TIMEOUT_EXPIRED) { job.timer = setTimeout(() => poll(job), 8); return; }
      const previous = gl.getParameter(gl.PIXEL_PACK_BUFFER_BINDING), bytes = new Uint8Array(12);
      try {
        gl.bindBuffer(gl.PIXEL_PACK_BUFFER, job.buffer);
        // Other passes may have drawn since the fence was submitted.
        for (let i=0; i<16 && readFailed(); ++i) {}
        gl.getBufferSubData(gl.PIXEL_PACK_BUFFER, 0, bytes);
      } finally { gl.bindBuffer(gl.PIXEL_PACK_BUFFER, previous); }
      if (readFailed()) { finish(job, null); return; }
      finish(job, {top:decodeRGBE(bytes.subarray(0,4)), bottom:decodeRGBE(bytes.subarray(4,8)), side:decodeRGBE(bytes.subarray(8,12))});
    } catch { finish(job, null); }
  }
  function start(job) {
    active = job;
    if (unavailable() || !job.texture?.isPMREMTexture || !job.texture?.isCubeTexture || !job.texture.mipmaps?.length || !gl.fenceSync) {
      finish(job, null); return;
    }
    let saved, pack;
    try {
      // Discard errors from earlier passes; bound the drain on broken contexts.
      for (let i=0; i<16 && readFailed(); ++i) {}
      resources(job.texture);
      const side = job.side?.isVector3 ? job.side.toArray() : job.side || [0,0,1];
      material.uniforms.sideDirection.value.set(side[0],0,side[2]);
      if (material.uniforms.sideDirection.value.lengthSq() < 1e-12) material.uniforms.sideDirection.value.set(0,0,1);
      material.uniforms.sideDirection.value.normalize();
      saved = {target:renderer.getRenderTarget(), face:renderer.getActiveCubeFace(), mip:renderer.getActiveMipmapLevel(),
        auto:renderer.autoClear, xr:renderer.xr.enabled, viewport:renderer.getViewport(new THREE.Vector4()),
        scissor:renderer.getScissor(new THREE.Vector4()), scissorTest:renderer.getScissorTest(), info:{...renderer.info.render}};
      renderer.xr.enabled = false; renderer.autoClear = true;
      renderer.setRenderTarget(target); renderer.setViewport(0,0,3,1); renderer.setScissorTest(false);
      renderer.render(scene, camera);
      pack = gl.getParameter(gl.PIXEL_PACK_BUFFER_BINDING);
      job.buffer = gl.createBuffer();
      if (!job.buffer) throw Error('No pixel buffer');
      gl.bindBuffer(gl.PIXEL_PACK_BUFFER, job.buffer); gl.bufferData(gl.PIXEL_PACK_BUFFER, 12, gl.STREAM_READ);
      // Offset into a PBO: this submits a GPU copy, pixels are read after the fence; GL error checks can still synchronize.
      gl.readPixels(0,0,3,1,gl.RGBA,gl.UNSIGNED_BYTE,0);
      if (readFailed()) throw Error('Pixel copy failed');
      job.sync = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0); gl.flush();
      if (!job.sync) throw Error('No read fence');
    } catch { job.failed = true; }
    finally {
      try {
        if (pack !== undefined) gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pack);
        if (saved) {
          renderer.autoClear = saved.auto; renderer.xr.enabled = saved.xr;
          renderer.setViewport(saved.viewport); renderer.setScissor(saved.scissor); renderer.setScissorTest(saved.scissorTest);
          renderer.setRenderTarget(saved.target,saved.face,saved.mip);
          Object.assign(renderer.info.render,saved.info);
        }
      } catch { job.failed = true; }
    }
    if (job.failed || unavailable()) finish(job, null);
    else job.timer = setTimeout(() => poll(job), 8);
  }
  function cancel() {
    ++serial;
    const queued = waiting; waiting = null; queued?.resolve(null);
    if (active) finish(active, null);
  }
  const contextLost = () => { lost = true; cancel(); };
  const contextRestored = () => { lost = false; };
  renderer.domElement.addEventListener('webglcontextlost', contextLost);
  renderer.domElement.addEventListener('webglcontextrestored', contextRestored);
  return {
    measure(texture, side) {
      return new Promise(resolve => {
        const job = {texture, side, resolve, serial:++serial, polls:0};
        waiting?.resolve(null); waiting = null;
        if (unavailable()) { resolve(null); return; }
        if (active) { active.resolve(null); waiting = job; }
        else start(job);
      });
    },
    dispose() {
      if (disposed) return;
      // Release live GL objects before marking the pass disposed.
      cancel(); disposed = true;
      renderer.domElement.removeEventListener('webglcontextlost', contextLost);
      renderer.domElement.removeEventListener('webglcontextrestored', contextRestored);
      target?.dispose(); geometry?.dispose(); material?.dispose();
    },
  };
}
