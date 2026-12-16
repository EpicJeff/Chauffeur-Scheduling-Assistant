import { allPorches } from '../gutter_presence.js';
import { porchSides } from '../porch_sides.js';
import { fingerprint } from './geometry_key.js';
import { hasMultipleLineRuns } from '../live/fixture_geometry.js';
import { porchFireplace } from '../porch_fireplaces.js';
import { dormerParentsMap } from '../twin_roof.js';
import { flatCeilingOn } from '../ceiling_slots.js';

// Shared with the exact atlas/cache keys. Advance the generator stamp whenever
// generated receiving geometry changes (including changes outside atlas.js).
export const ATLAS_VERSION = 'reach-atlas-13';
export const ATLAS_WORKER_VERSION = 'atlas-worker-reach-13';
// Continuous exterior wall/slab contacts, below-plate gable clipping, door leaves
// leaving the atlas and real window panes change receiving/occluding geometry; rebake once.
export const BAKE_GENERATOR_VERSION = 'windows-wall-cap-1';

// The freshness fast path can reuse a persisted bake before hashing geometry.
// Keep the current stamp for open porches; only screened/railed houses
// invalidate their persisted bake once for the new framed sides, and only
// houses with an enclosed porch foundation for the flush skirt. Post/beam
// materials and feet UVs invalidate houses with non-solid foundations once;
// a porch with no stored foundation builds posts. Only ghosts skip the bake;
// a proposal porch's posts are baked receivers.
const generatorStamp = plan => {
  const porches = (plan?.buildings || []).flatMap(b => [...allPorches(b), ...(b.porches_detail || [])]);
  const dormerBuildings=(plan?.buildings || []).filter(b=>b.dormers?.some(d=>!['ghost','proposal'].includes(d.state))
    || dormerParentsMap((b.roof?.sections || []).filter(s=>!['ghost','proposal'].includes(s.state))));
  const openDormers=!!dormerBuildings.length;
  // The flat-plane cap changes baked receivers only in these buildings.
  const flatDormers=dormerBuildings.some(b=>b.rooms?.some(r=>
    !['ghost','proposal'].includes(r.state) && r.kind!=='porch' && flatCeilingOn(r)));
  // Only lines that change direction need a rebake for run-aligned rectangles.
  const lineCorners = Object.values(plan?.light_fixtures || {}).some(rows => rows.some(f => f.shape === 'line' && f.path?.length >= 3 && hasMultipleLineRuns(f)));
  const fireplaces = porches.filter(p => p?.state !== 'ghost' && p?.state !== 'proposal').flatMap(p => p?.fireplaces || []);
  const shutters = (plan?.buildings || []).some(b => b.openings?.some(o => o.kind === 'window' && o.shutters));
  return BAKE_GENERATOR_VERSION + (openDormers ? '+dormer-open-1' : '')
    + (flatDormers ? '+dormer-flat-1' : '')
    + (porches.some(p => porchSides(p).type !== 'open') ? '+porch-sides-1' : '')
    + (porches.some(p => p?.foundation?.type === 'enclosed') ? '+porch-skirt-2' : '')
    + (porches.some(p => p && p.state !== 'ghost' && p.foundation?.type !== 'solid') ? '+porch-posts-1' : '')
    + (porches.some(p => p?.state !== 'ghost' && p?.state !== 'proposal' && (p?.doors || []).length > 0) ? '+porch-doors-1' : '')
    + (fireplaces.length ? (fireplaces.some(fp => !porchFireplace(fp).model) ? '+porch-fireplaces-4' : '+porch-fireplaces-3') : '')
    + (fireplaces.some(fp => porchFireplace(fp).model) ? '+fireplace-model-fit-1' : '')
    + (fireplaces.length ? '+fireplace-battens-1' : '')
    + (lineCorners ? '+line-corners-1' : '')
    + (shutters ? '+shutters-1' : '')
    + (plan?.site?.grade_marks?.length ? '+marks-over-pads-1' : '');
};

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
