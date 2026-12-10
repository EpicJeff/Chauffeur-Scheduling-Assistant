// Own-image emission reuses diffuseColor, after the existing base-map sample.
// No emissiveMap or extra sampler; Library and bake shader hooks remain chained.
import * as THREE from '../vendor/three-r187/three.module.js';

export function emissiveCopy(source) {
  const out = source.emissive ? source.clone() : new THREE.MeshStandardMaterial(Object.fromEntries(
    ['name','color','map','normalMap','alphaMap','opacity','transparent','alphaTest','side','vertexColors','depthWrite','depthTest']
      .filter(k => source[k] !== undefined).map(k => [k,source[k]])));
  out.userData = {...source.userData};
  for (const hook of ['onBeforeCompile','customProgramCacheKey'])
    if (Object.hasOwn(source, hook)) out[hook] = source[hook];
  return out;
}

export function ownGlow(material) {
  if (material.userData.ownGlow) return material;
  const before = material.onBeforeCompile, prior = material.customProgramCacheKey;
  material.onBeforeCompile = function(shader, renderer) {
    before.call(this, shader, renderer);
    shader.fragmentShader = shader.fragmentShader.replace('#include <emissivemap_fragment>',
      '#include <emissivemap_fragment>\n\ttotalEmissiveRadiance *= diffuseColor.rgb;');
  };
  material.customProgramCacheKey = () => prior.call(material) + '|ownGlow';
  material.emissiveMap = null;
  material.userData.ownGlow = true;
  material.userData.castsShadow = false;
  material.needsUpdate = true;
  return material;
}

// These bindings are derived from the plan, never saved into model records.
const hostKey = host => JSON.stringify([host.kind, host.id, host.building || null]);
export function hostedGlowPartsByHost(plan) {
  const index = new Map();
  for (const rows of Object.values(plan?.light_fixtures || {})) for (const f of rows) {
    const host = f.anchor?.host;
    if (f.shape !== 'area' || !f.glow_part || !host) continue;
    const key = hostKey(host);
    if (!index.has(key)) index.set(key, []);
    index.get(key).push({part:f.glow_part, emitter:f.id});
  }
  return index;
}
export function hostedGlowParts(plan, host, index = hostedGlowPartsByHost(plan)) {
  return index.get(hostKey(host)) || [];
}

export function glowHostModel(plan, host) {
  if (!host) return null;
  const b = host.building && plan.buildings?.find(b => b.id === host.building);
  const piece = b ? (b[({item:'items',fixture:'fixtures',opening:'openings'})[host.kind]] || []).find(p => p.id === host.id)
    : host.kind === 'fixture' ? Object.values(plan.light_fixtures || {}).flat().find(f => f.id === host.id && f.shape === 'model')
    : host.kind === 'furniture' || host.kind === 'planting' ? plan.site?.[host.kind]?.find(p => p.id === host.id) : null;
  return piece && (piece.asset || piece.model) ? piece : null;
}
