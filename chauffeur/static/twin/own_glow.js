// Own-image emission reuses diffuseColor, after the existing base-map sample.
// No emissiveMap or extra sampler; Library and bake shader hooks remain chained.
import * as THREE from '../vendor/three-r187/three.module.js';

const screenColours = new WeakMap();
const decode = c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4;
const encode = c => c <= .0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - .055;

// Static model images only. Cache successful reads by image, so cloned textures
// and materials pay for one tiny CPU sample, with no GPU resources or readback.
export function screenColour(material) {
  const fallback = () => {
    const c = material?.color?.getRGB(new THREE.Color(), THREE.SRGBColorSpace);
    return c ? [c.r, c.g, c.b].map(v => Math.round(v * 255)) : [255, 255, 255];
  };
  const image = material?.map?.image;
  if (!image || typeof image !== 'object') return fallback();
  if (screenColours.has(image)) return screenColours.get(image);
  if (image.complete === false || !(image.naturalWidth ?? image.width) || !(image.naturalHeight ?? image.height)) return fallback();
  try {
    const canvas = typeof OffscreenCanvas !== 'undefined' ? new OffscreenCanvas(8, 8) : document.createElement('canvas');
    canvas.width = canvas.height = 8;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(image, 0, 0, 8, 8);
    const {data} = ctx.getImageData(0, 0, 8, 8), mean = [0, 0, 0];
    for (let i = 0; i < data.length; i += 4)
      for (let k = 0; k < 3; k++) mean[k] += decode(data[i + k] / 255) / 64;
    const srgb = mean.map(encode), peak = Math.max(...srgb);
    // A black picture has no hue. Keep light output with emission(), not its darkness.
    const rgb = peak > 0 ? srgb.map(v => Math.round(255 * v / peak)) : [255, 255, 255];
    screenColours.set(image, rgb);
    return rgb;
  } catch {
    // Loading and cross-origin images may become readable later. Never cache a failure.
    return fallback();
  }
}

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
