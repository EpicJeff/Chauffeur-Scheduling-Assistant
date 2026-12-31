// Renderer settings and deterministic selection, shared by the page and embeds.
export const TIERS = {
  low: { runDetail: 'high', occlusion: false, bakedRects: 2, pixelRatio: 1, antialias: false, shadows: false, shadowSize: 0, plantCards: true, edgeGrass: false, lawnBlades: 0, lawnSpacing: 0, realLights: {point: 4, spot: 1, area: 2, shadows: 0} },
  medium: { runDetail: 'high', plantCardScreenHeight: .16, occlusion: true, bakedRects: 4, pixelRatio: 1, antialias: true, shadows: true, shadowSize: 2048, plantCards: true, edgeGrass: false, lawnBlades: 60000, lawnSpacing: .43, realLights: {point: 8, spot: 2, area: 4, shadows: 1} },
  // Fully mapped + DFG + environment + 3 bake banks + LTC + sun leaves one lamp shadow on 16-sampler GPUs.
  high: { runDetail: 'high', plantCardScreenHeight: .08, occlusion: true, bakedRects: 8, pixelRatio: Math.min(globalThis.devicePixelRatio || 1, 2), antialias: true, shadows: true, shadowSize: 4096, plantCards: false, edgeGrass: true, lawnBlades: 200000, lawnSpacing: .2, realLights: {point: 12, spot: 4, area: 8, shadows: 1} },
  max: { runDetail: 'high', plantCardScreenHeight: .08, occlusion: true, bakedRects: 16, pixelRatio: Math.min(globalThis.devicePixelRatio || 1, 2), antialias: true, shadows: true, shadowSize: 4096, plantCards: false, edgeGrass: true, lawnBlades: 400000, lawnSpacing: .166, realLights: {point: 16, spot: 6, area: 12, shadows: 1} },
};

export function rendererName(gl) {
  const ext = gl?.getExtension('WEBGL_debug_renderer_info');
  return ext ? String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) || '') : '';
}

export function isWeakChip(gl, threads = globalThis.navigator?.hardwareConcurrency || 8) {
  return /videocore|v3d/i.test(rendererName(gl)) || threads <= 4;
}

export function livePlantCardsFor(search, gl) {
  const forced = search.get('plantlight');
  return forced === '1' ? true : forced === '0' ? false : !isWeakChip(gl);
}

export function reflectionPlaceLimit(search, gl) {
  const forced = search.get('reflections');
  return forced === 'panel' ? 3 : forced === 'full' ? Infinity : isWeakChip(gl) ? 3 : Infinity;
}

export function pickTier(search, gl) {
  const forced = search.get('tier');
  if (Object.hasOwn(TIERS, forced)) return forced;
  return isWeakChip(gl) ? 'low' : 'high';
}

export const QUALITY_STORAGE = 'chauffeur_twin_quality';
export const QUALITY_CHOICES = ['automatic', 'baked', 'cooked', 'high', 'medium', 'low'];

export function viewerQuality(search, stored) {
  const address = search.get('tier');
  if (address === 'cooked' || address === 'baked' || Object.hasOwn(TIERS, address)) return address;
  return QUALITY_CHOICES.includes(stored) && stored !== 'automatic' ? stored : null;
}
