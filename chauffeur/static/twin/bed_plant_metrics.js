// Numeric measurements only: no scene resources or material ownership.
const metrics = new Map();
const keyFor = (look, seed) => JSON.stringify([look, seed]);
export const bedPlantMetric = (look, seed) => metrics.get(keyFor(look, seed));
export function rememberBedPlantMetric(look, seed, value) {
  metrics.set(keyFor(look, seed), value);
  return value;
}
