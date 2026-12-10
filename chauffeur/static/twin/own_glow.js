// Own-image emission reuses diffuseColor, after the existing base-map sample.
// No emissiveMap or extra sampler; Library and bake shader hooks remain chained.
import * as THREE from '../vendor/three-r187/three.module.js';

const screenColours = new WeakMap();
const decode = c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4;
const encode = c => c <= .0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - .055;
const uvBounds = new WeakMap();
let screenCanvas;

function normaliseScreen(mean) {
  const peak = Math.max(...mean);
  // A near-black picture has no hue. Only emission() sets light output.
  return peak >= 1e-4 ? mean.map(v => Math.round(255 * encode(v / peak))) : [255, 255, 255];
}

// UV bounds of the set the base map reads (map.channel, e.g. TEXCOORD_1), memoised
// per geometry and attribute version so cached frames skip the vertex scan.
function geometryUvBounds(part, name) {
  const uv = part?.getAttribute?.(name);
  if (!uv?.count) return null;
  const memo = uvBounds.get(uv);
  if (memo && memo.version === uv.version) return memo.bounds;
  let bounds = [Infinity, Infinity, -Infinity, -Infinity];
  for (let i = 0; i < uv.count; i++) {
    const u = uv.getX(i), v = uv.getY(i);
    if (!Number.isFinite(u) || !Number.isFinite(v)) { bounds = null; break; }
    bounds[0] = Math.min(bounds[0], u); bounds[2] = Math.max(bounds[2], u);
    bounds[1] = Math.min(bounds[1], v); bounds[3] = Math.max(bounds[3], v);
  }
  uvBounds.set(uv, {version: uv.version, bounds});
  return bounds;
}

// A shared material can appear on several meshes; sample the union of their UVs.
function screenRect(map, geometry, width, height) {
  const whole = [0, 0, 1, 1];
  if (!geometry) return whole;
  const name = ['uv', 'uv1', 'uv2', 'uv3'][map.channel] ?? 'uv';
  let u0 = Infinity, v0 = Infinity, u1 = -Infinity, v1 = -Infinity;
  for (const part of Array.isArray(geometry) ? geometry : [geometry]) {
    const b = geometryUvBounds(part, name);
    if (!b) return whole;
    u0 = Math.min(u0, b[0]); v0 = Math.min(v0, b[1]);
    u1 = Math.max(u1, b[2]); v1 = Math.max(v1, b[3]);
  }
  if (map.matrixAutoUpdate) map.updateMatrix();
  const bounds = [Infinity, Infinity, -Infinity, -Infinity];
  for (const u of [u0, u1]) for (const v of [v0, v1]) {
    const p = new THREE.Vector2(u, v).applyMatrix3(map.matrix);
    if (map.flipY) p.y = 1 - p.y;
    bounds[0] = Math.min(bounds[0], p.x); bounds[2] = Math.max(bounds[2], p.x);
    bounds[1] = Math.min(bounds[1], p.y); bounds[3] = Math.max(bounds[3], p.y);
  }
  // Exporters write atlas-edge UVs a hair outside [0,1]; allow half a texel.
  const tx = .5 / width, ty = .5 / height;
  if (bounds[0] >= -tx) bounds[0] = Math.max(bounds[0], 0);
  if (bounds[1] >= -ty) bounds[1] = Math.max(bounds[1], 0);
  if (bounds[2] <= 1 + tx) bounds[2] = Math.min(bounds[2], 1);
  if (bounds[3] <= 1 + ty) bounds[3] = Math.min(bounds[3], 1);
  const [x0, y0, x1, y1] = bounds;
  return bounds.every(Number.isFinite) && x0 >= 0 && y0 >= 0 && x1 <= 1 && y1 <= 1 &&
    (x1 - x0) * width >= 1 && (y1 - y0) * height >= 1 ? bounds : whole;
}

const drawableScreen = image =>
  (typeof ImageBitmap !== 'undefined' && image instanceof ImageBitmap) ||
  (typeof HTMLImageElement !== 'undefined' && image instanceof HTMLImageElement) ||
  (typeof HTMLCanvasElement !== 'undefined' && image instanceof HTMLCanvasElement) ||
  (typeof OffscreenCanvas !== 'undefined' && image instanceof OffscreenCanvas) ||
  (typeof VideoFrame !== 'undefined' && image instanceof VideoFrame);

function dataMean(data, width, rect, linear) {
  const [x0, y0, x1, y1] = rect, mean = [0, 0, 0];
  const area = (x1 - x0) * (y1 - y0);
  for (let y = Math.floor(y0); y < Math.ceil(y1); y++) for (let x = Math.floor(x0); x < Math.ceil(x1); x++) {
    const weight = (Math.min(x + 1, x1) - Math.max(x, x0)) * (Math.min(y + 1, y1) - Math.max(y, y0)) / area;
    for (let k = 0; k < 3; k++) {
      const value = data[4 * (y * width + x) + k];
      mean[k] += (linear ? value : decode(value / 255)) * weight;
    }
  }
  return mean;
}

// Static model images only: cache linear means by image + UV rect, independently
// of material tint. Drawable sources use a filtered 32x32 downsample; typed image
// data is averaged directly. Permanent failures are cached; loading images retry.
export function screenColour(material, geometry) {
  const color = material?.color;
  const tint = color ? [color.r, color.g, color.b] : [1, 1, 1]; // THREE.Color is linear.
  const fallback = () => normaliseScreen(tint);
  const map = material?.map, image = map?.image;
  if (!image || typeof image !== 'object') return fallback();
  if (screenColours.get(image) === null) return fallback();
  const width = image.naturalWidth ?? image.displayWidth ?? image.width;
  const height = image.naturalHeight ?? image.displayHeight ?? image.height;
  if (image.complete === false || !(width > 0) || !(height > 0)) return fallback();
  const rect = screenRect(map, geometry, width, height), key = rect.join(',');
  let samples = screenColours.get(image);
  let mean = samples?.get(key);
  try {
    if (!mean) {
      const {data} = image;
      const linear = data instanceof Float32Array || data instanceof Float64Array;
      if ((linear || data instanceof Uint8Array || data instanceof Uint8ClampedArray) && data.length >= width * height * 4) {
        mean = dataMean(data, width, rect.map((v, i) => v * (i % 2 ? height : width)), linear);
      } else if (drawableScreen(image)) {
        screenCanvas ||= typeof OffscreenCanvas !== 'undefined' ? new OffscreenCanvas(32, 32) : document.createElement('canvas');
        // Resizing clears pixels and state, never taint; a failed read drops the canvas below.
        screenCanvas.width = screenCanvas.height = 32;
        const ctx = screenCanvas.getContext('2d', {willReadFrequently: true});
        ctx.imageSmoothingQuality = 'high';
        const [x0, y0, x1, y1] = rect;
        ctx.drawImage(image, x0 * width, y0 * height, (x1 - x0) * width, (y1 - y0) * height, 0, 0, 32, 32);
        mean = dataMean(ctx.getImageData(0, 0, 32, 32).data, 32, [0, 0, 32, 32], false);
      } else {
        screenColours.set(image, null);
        return fallback();
      }
      if (!samples) screenColours.set(image, samples = new Map());
      samples.set(key, mean);
    }
    return normaliseScreen(mean.map((v, i) => v * tint[i]));
  } catch {
    // A tainted canvas stays tainted; start the next image on a fresh one.
    screenCanvas = undefined;
    screenColours.set(image, null);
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
