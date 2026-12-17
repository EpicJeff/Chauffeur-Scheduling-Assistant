// Numeric measurements only: no scene resources or material ownership.
const metrics = new Map();
const keyFor = (look, seed) => JSON.stringify([look, seed]);
export const bedPlantMetric = (look, seed) => metrics.get(keyFor(look, seed));
export function rememberBedPlantMetric(look, seed, value) {
  metrics.set(keyFor(look, seed), value);
  return value;
}

// Same effective material identity as standardTree, stable across independent
// measurement generations and already-built variants. Imported finishes retain
// their model-owned identity instead of being treated as procedural tree slots.
export function bedPlantMaterialKey(material, look) {
  if (look.asset) return `${look.asset}:${material.uuid}`;
  return JSON.stringify([material.name, material.map?.uuid, material.normalMap?.uuid,
    material.alphaMap?.uuid, material.alphaTest > 0 ? Math.max(.5, material.alphaTest) : 0,
    material.side, look.speciesLook || !material.map ? material.color?.getHex() : 0xffffff,
    look.seasonKind, look.speciesLook]);
}
