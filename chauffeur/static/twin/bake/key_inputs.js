import { fingerprint } from './geometry_key.js';

// Shared with the exact atlas/cache keys. Advance the generator stamp whenever
// generated receiving geometry changes (including changes outside atlas.js).
export const ATLAS_VERSION = 'reach-atlas-13';
export const ATLAS_WORKER_VERSION = 'atlas-worker-reach-13';
export const BAKE_GENERATOR_VERSION = 'porch-beams-1';

// The freshness fast path can reuse a persisted bake before hashing geometry.
// Wall tops, roof tucks and ceilings under the roof changed receivers on every
// house (roof-ceilings-1). Stairwell ceilings and floor cut edges change only
// houses with a settled stair, so stair-free stamps stay roof-ceilings-1.
// Porch beams, aprons, closed ends and pents change only houses with a porch
// or an authored gable end (porch-beams-1).
const live = x => x && x.state !== 'ghost' && x.state !== 'proposal';
const planHasStairs = plan => (plan?.buildings || []).some(b => (b.stairs || []).some(live));
const planHasPorchEnds = plan => (plan?.buildings || []).some(b => live(b.porch)
  || [...b.porches || [], ...b.porches_detail || []].some(live)
  || (b.rooms || []).some(r => r?.kind === 'porch' && live(r))
  || (b.roof?.sections || []).some(s => Object.keys(s?.gable_ends || {}).length));
const generatorStamp = plan => planHasPorchEnds(plan) ? BAKE_GENERATOR_VERSION
  : planHasStairs(plan) ? 'stairwell-ceilings-1' : 'roof-ceilings-1';

const hash = value => { const h = fingerprint(); h.add(JSON.stringify(value)); return h.key(); };
export function keyInputs(view) {
  const plan = view.bakePlan || view.plan;
  // reach.js uses colour, material id and revision; alpha classification also
  // controls which surfaces exist. Never inspect drawn/faded editor materials.
  const materials = Object.entries(view.materialManifest || {}).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0)
    .map(([id, e]) => [id, e.revision ?? null, e.params?.tint ?? null, e.params?.alpha_mode || 'opaque',
      e.params?.opacity ?? null, e.params?.alpha_cutoff ?? null]);
  // Site (lat/lon/bearing) only drives sun and sky; it never feeds the atlas key.
  const stage = view.stage;
  return { atlas: ATLAS_VERSION, worker: ATLAS_WORKER_VERSION, generator: generatorStamp(plan),
    planGenerator: plan?.generatorVersion ?? null, materials: hash(materials),
    stage: hash([stage?.centre ?? null, stage?.radius ?? null]) };
}
export const sameKeyInputs = (a, b) => !!a && !!b && JSON.stringify(a) === JSON.stringify(b);
