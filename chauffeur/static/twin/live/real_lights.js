import * as THREE from 'three';
import { TIERS } from '../twin_tiers.js';
import { CANDELA, FT } from '../twin_light_math.js';
import { fixturePoint, fixtureRotation, linePieces } from './fixture_glow.js';

import { paletteColour } from './light_colours.js';
export { lightColor } from './light_colours.js';
export { CANDELA };
// A baked entity has one tint. Keep a line's multi-colour look in the live pool.
export function paletteLineEntities(lamps) {
  const palettes = new Set(lamps.filter(l => (l.palette || l.emitter?.palette)?.length > 1).map(l => l.emitter?.entity_id));
  return new Set(lamps.filter(l => l.emitter?.shape === 'line' && palettes.has(l.emitter.entity_id)).map(l => l.emitter.entity_id));
}
const clamp = (value, max = 255) => Math.max(0, Math.min(max, value));

export function lightIntensity(attributes = {}) {
  const value = Number(attributes?.brightness ?? 255);
  return Number.isFinite(value) ? clamp(value) / 255 : 1;
}

export function pickReal(candidates, target, cap) {
  const distance = row => row.at.reduce((sum, value, i) => sum + (value - target[i]) ** 2, 0);
  return candidates.filter(row => row.intensity > 0)
    .sort((a, b) => distance(a) - distance(b) || (b.output ?? b.intensity) - (a.output ?? a.intensity))
    .slice(0, Math.max(0, Math.floor(cap))).map(row => row.device);
}

// Preserve distance competition for slots, then keep each line's winners contiguous.
function pickArea(rows, target, cap) {
  const ids = pickReal(rows, target, cap), selected = new Set(ids), lines = new Map();
  for (const row of rows) if (row.piece && row.intensity > 0) {
    if (!lines.has(row.owner)) lines.set(row.owner, []);
    lines.get(row.owner).push({row,
      distance: Math.hypot(...row.at.map((value, i) => value - target[i]))});
  }
  const replacements = new Map();
  for (const [owner, pieces] of lines) {
    const count = pieces.filter(p => selected.has(p.row.device)).length;
    if (!count || count === pieces.length) continue;
    let nearest = 0;
    pieces.forEach((p, i) => { if (p.distance < pieces[nearest].distance) nearest = i; });
    let best = 0, bestSum = pieces.slice(0, count).reduce((sum, p) => sum + p.distance, 0);
    for (let start = 1; start <= pieces.length - count; start++) {
      const sum = pieces.slice(start, start + count).reduce((total, p) => total + p.distance, 0);
      const containsNearest = start <= nearest && nearest < start + count;
      const bestContainsNearest = best <= nearest && nearest < best + count;
      if (sum < bestSum || sum === bestSum && containsNearest && !bestContainsNearest) {
        best = start; bestSum = sum;
      }
    }
    replacements.set(owner, pieces.slice(best, best + count).map(p => p.row.device));
  }
  const byId = new Map(rows.map(row => [row.device, row]));
  return ids.map(id => replacements.get(byId.get(id).owner)?.shift() ?? id);
}

export function createRealLights(view, { tier = view.tier || 'low', fixtures = true, deferCaster = false } = {}) {
  // A fixture-free house keeps the original point-only profile, including its shadows.
  const quotas = fixtures ? (TIERS[tier] || TIERS.low).realLights
    : {point: {low: 4, medium: 8, high: 16, max: 16}[tier] || 4, spot: 0, area: 0, shadows: ['high', 'max'].includes(tier) ? 2 : 0};
  // three.js keys programs on the number of visible lights and shadow casters, so
  // per-type counts stay fixed and both distributions of the single caster are warmed.
  // Outside Lights/All the pool is hidden: every lit fragment would otherwise loop
  // over dark lights (Low measured +17% frame time in All). mountModes warms the
  // pool variant with the current environment before the first Lights entry.
  const pools = Object.fromEntries(['point', 'spot', 'area'].map(type => [type, Array.from({ length: quotas[type] }, (_, index) => {
    const light = type === 'area' ? new THREE.RectAreaLight('#fff1c9', 0, 1, 1)
      : type === 'spot' ? new THREE.SpotLight('#fff1c9', 0, 1, Math.PI / 4, .3, 2) : new THREE.PointLight('#fff1c9', 0, 1, 2);
    light.visible = false;
    light.castShadow = type === 'point' && index < quotas.shadows;
    if (light.shadow) {
      light.shadow.mapSize.set(512, 512);
      light.shadow.bias = -.0002; light.shadow.normalBias = .025;
      light.shadow.camera.near = .05;
      light.shadow.autoUpdate = false;
    }
    if (light.isSpotLight) view.scene.add(light.target);
    view.scene.add(light);
    return light;
  })]));
  const pool = Object.values(pools).flat();
  const assignments = new Map();
  let shown = false, overflow = false, caster = 'point', chosen = 'point';
  const warmSets = quotas.shadows && pools.spot.length ? ['point', 'spot'] : ['point'];
  function shadows(type) {
    caster = type;
    for (const [kind, lights] of Object.entries(pools)) lights.forEach((light, index) => {
      const cast = kind === type && index < quotas.shadows;
      if (light.castShadow !== cast) { light.castShadow = cast; if (cast) light.shadow.needsUpdate = true; }
    });
  }
  function show(on) { shown = !!on; for (const light of pool) light.visible = shown; }
  function useSet(set) {
    if (set !== 'hidden') shadows(set);
    show(set !== 'hidden');
  }
  return {
    update(candidates, target, fresh = view.bake?.fresh() || []) {
      assignments.clear();
      const baked = new Set(fresh);
      for (const id of paletteLineEntities(candidates)) baked.delete(id);
      const expanded = {point: [], spot: [], area: []};
      for (const row of candidates) {
        const e = row.emitter;
        if (baked.has(e && !e.legacy ? e.entity_id : row.device)) continue;
        const type = !e || e.legacy ? 'point' : e.shape === 'line' ? 'area' : e.shape;
        const pieces = e?.shape === 'line' ? linePieces(e) : [null];
        const lineWidth = e?.shape === 'line' ? pieces.reduce((sum, piece) => sum + piece.width, 0) : 0;
        pieces.forEach((piece, i) => expanded[type].push({...row, piece,
          device: `${row.device}:${i}`, owner: row.device,
          rgb: piece && (row.palette || e.palette) ? paletteColour(row.palette || e.palette, piece.t) : row.rgb,
          at: piece ? [piece.position.x / FT, -piece.position.z / FT, piece.position.y / FT] : row.at,
          output: !e || e.legacy ? row.intensity * CANDELA * 4 * Math.PI : e.output_lm_share * (piece ? piece.width / lineWidth : 1),
          intensity: !e || e.legacy ? row.intensity : e.shape === 'point' || e.shape === 'spot' ? e.cd : e.luminance}));
      }
      const nearest = pickReal([...expanded.point, ...expanded.spot], target, 1)[0];
      chosen = warmSets.includes('spot') && expanded.spot.some(row => row.device === nearest) ? 'spot' : 'point';
      if (!deferCaster) shadows(chosen);
      const selected = new Set(); overflow = false;
      for (const [type, lights] of Object.entries(pools)) {
        const rows = expanded[type], byId = new Map(rows.map(row => [row.device, row]));
        const ids = type === 'area' ? pickArea(rows, target, quotas[type]) : pickReal(rows, target, quotas[type]);
        overflow ||= fixtures && rows.some(row => row.emitter && !row.emitter.legacy && row.intensity > 0 && !ids.includes(row.device));
        lights.forEach((light, index) => {
          const row = byId.get(ids[index]);
          if (!row) { light.intensity = 0; return; }
          selected.add(row.owner);
          const e = row.emitter, position = row.piece?.position || row.position;
          const aim = e?.shape === 'spot' ? fixturePoint(e.aim) : null;
          const moved = !light.position.equals(position) || light.distance !== row.distance || light.intensity === 0 ||
            aim && (!light.target.position.equals(aim) || light.angle !== e.cone_deg * Math.PI / 360 || light.penumbra !== e.softness);
          light.position.copy(position);
          light.color.setRGB(...row.rgb.map(value => value / 255), THREE.SRGBColorSpace);
          light.intensity = !e || e.legacy ? row.intensity * CANDELA : row.intensity;
          if (!assignments.has(row.owner)) assignments.set(row.owner, []);
          assignments.get(row.owner).push({light, steady: light.intensity});
          if (type !== 'area') light.distance = row.distance;
          if (type === 'spot') { light.target.position.copy(aim); light.angle = e.cone_deg * Math.PI / 360; light.penumbra = e.softness; }
          if (type === 'area') {
            light.width = row.piece?.width ?? e.size_ft[0] * FT;
            light.height = row.piece?.height ?? e.size_ft[1] * FT;
            light.quaternion.copy(row.piece?.rotation || fixtureRotation(e));
          }
          if ((light.castShadow || deferCaster && type !== 'area' && index < quotas.shadows) && (moved || light.shadow.camera.far !== row.distance)) {
            light.shadow.camera.far = row.distance;
            light.shadow.camera.updateProjectionMatrix();
            light.shadow.needsUpdate = true;
          }
        });
      }
      return selected;
    },
    // Apply-only animation; photometry, pool selection and shadow dirtiness stay steady.
    scale(device, factor) {
      for (const {light, steady} of assignments.get(device) || []) light.intensity = steady * factor;
    },
    overflow: () => overflow,
    warm(compile) {
      const type = caster;
      try {
        for (const set of warmSets) { shadows(set); compile(); }
      } finally { shadows(type); }
    },
    withSet(set, compile) {
      const previous = caster, visible = shown;
      try { useSet(set); return compile(); }
      finally { shadows(previous); show(visible); }
    },
    caster: () => chosen,
    set: () => shown ? caster : 'hidden',
    warmSets: () => warmSets,
    useSet, show,
    shown: () => shown,
    stop() {
      for (const light of pool) { light.removeFromParent(); light.target?.removeFromParent(); light.shadow?.dispose(); }
    },
  };
}
