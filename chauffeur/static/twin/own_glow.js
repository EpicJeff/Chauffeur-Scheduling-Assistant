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
  const before = material.onBeforeCompile, key = material.customProgramCacheKey();
  material.onBeforeCompile = function(shader, renderer) {
    before.call(this, shader, renderer);
    shader.fragmentShader = shader.fragmentShader.replace('#include <emissivemap_fragment>',
      '#include <emissivemap_fragment>\n\ttotalEmissiveRadiance *= diffuseColor.rgb;');
  };
  material.customProgramCacheKey = () => key + '|ownGlow';
  material.emissiveMap = null;
  material.userData.ownGlow = true;
  material.userData.castsShadow = false;
  material.needsUpdate = true;
  return material;
}

// These bindings are derived from the plan, never saved into model records.
export function hostedGlowParts(plan, host) {
  return Object.values(plan?.light_fixtures || {}).flat().filter(f => {
    const h = f.anchor?.host;
    return f.shape === 'area' && f.glow_part && h?.kind === host.kind && h.id === host.id && (h.building || null) === (host.building || null);
  }).map(f => ({part:f.glow_part, emitter:f.id}));
}

export function glowHostModel(plan, host) {
  if (!host) return null;
  const b = host.building && plan.buildings?.find(b => b.id === host.building);
  const piece = b ? (b[({item:'items',fixture:'fixtures'})[host.kind]] || []).find(p => p.id === host.id)
    : host.kind === 'fixture' ? Object.values(plan.light_fixtures || {}).flat().find(f => f.id === host.id && f.shape === 'model')
    : host.kind === 'furniture' || host.kind === 'planting' ? plan.site?.[host.kind]?.find(p => p.id === host.id) : null;
  return piece && (piece.asset || piece.model) ? piece : null;
}
