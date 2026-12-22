import { fingerprint } from './geometry_key.js';
import { lightSource } from './reach.js';
import { occluderHash } from './model_occluders.js';
import { GRID_MASK_RULE } from './grid_layout.js';

// Reach stores range in metres; authored absolute lamps store it in feet.
// Never use lightSource's converted range for an already reached light.
export function lightOccluders(plan, light, copies, inputs) {
  const source = lightSource(plan, light);
  const range = light.reach && light.receivers ? light.range : source.range;
  return {current: occluderHash(copies, source.source, range, inputs),
    legacy: occluderHash(copies, source.source, range)};
}

// An idle editor has cheap evidence; a pressed runner additionally has exact
// geometry/address evidence. Exact proof may renew conservative input stamps,
// but never bypasses model shadows, page health, scale or a pending force run.
export function lightFreshness({light, entry, expected, manifest, cheap, occluders,
  present, pageErrors, currentInputs = true, forceRound = manifest?.forceRound,
  gridLayout, presentGrids}) {
  const stale = reason => ({fresh: false, gridFresh: false, reason});
  if (!entry) {
    if (!expected && currentInputs && realtimeCurrent(manifest, light.device, cheap))
      return {fresh: true, gridFresh: true, reason: null};
    return stale('never baked');
  }
  if (occluders && occluders.current !== (entry.occluders ?? occluders.legacy))
    return stale('model shadows changed');
  if (light.kind === 3 && !(entry.scale > 0)) return stale('scale missing');
  if (forceRound && entry.forceRound !== forceRound) return stale('re-bake pending');
  const pages = entry.pages || [entry.page];
  if (pages.some(p => pageErrors?.has(p))) return stale('page damaged');
  if (present && pages.some(p => !present.has(p))) return stale('page missing');
  if (expected ? !matchesEntry(expected, entry) : !currentInputs || entry.cheap !== cheap)
    return stale('inputs changed');
  const gridFresh = gridLayout == null || entry.gridLayout === gridLayout &&
    entry.gridRule === GRID_MASK_RULE && (!expected || entry.grid === expected.grid) &&
    (!presentGrids || presentGrids.has(entry.grid));
  return {fresh: true, gridFresh, reason: gridFresh ? null : 'grid out of date'};
}

// Exact freshness inside a pressed run and in the unchanged viewer.
export function matchesEntry(expected, stored) {
  return !!expected && !!stored && expected.key === stored.key && expected.location === stored.location &&
    expected.channel === stored.channel && expected.scale === stored.scale &&
    JSON.stringify(expected.pages) === JSON.stringify(stored.pages);
}

export function pageDamage(manifest, page, digest, size) {
  const saved = manifest?.pageIntegrity?.[page];
  return saved && ((saved.digest && digest && saved.digest !== digest) ||
    (size != null && saved.size !== size)) ? `Lightmap page ${page}: damaged stored page` : null;
}
// Chip-only evidence. Never walks geometry, computes reach or assigns channels.
// The recorded ownership and the entire light set make additions/removals
// conservative; a press still uses matchesEntry to decide what actually bakes.
export function cheapSignatures(lights, ownership, entries = {}) {
  const hash = fingerprint();
  hash.add(JSON.stringify(['editor-lights-1', lights.map(l => l.device).sort(), ownership || null]));
  const slots = hash.key();
  return Object.fromEntries(lights.map(l => {
    const h = fingerprint(), e = entries[l.device];
    h.add(JSON.stringify([slots, l.device, l.members || null, l.at, l.building, l.level, l.room, !!l.yard,
      !!l.absolute, l.range ?? null, l.kind || 0, l.signature || null, e?.channel,
      l.kind === 3 ? e?.scale : null]));
    return [l.device, h.key()];
  }));
}

// Current by design, but never a baked light: keep its live pool slot.
export function realtimeCurrent(manifest, id, cheap, reason = null) {
  const e = manifest?.realtime?.[id];
  return !!e && e.cheap === cheap && ['fallback', 'no reach'].includes(e.reason) && (!reason || e.reason === reason);
}
