// Synthesize fire effect fixtures for porch fireplaces so they reuse the
// existing fire visual, switch driver and warm firelight emitter pipeline.
import * as THREE from 'three';
import { allPorches } from '../gutter_presence.js';
import { PORCH_FIREPLACE, fireplaceRef, porchFireplace, porchFireplaceFrame, builtInFireRow } from '../porch_fireplaces.js';
import { buildingBase } from '../twin_ground.js';
import { FT } from '../twin_light_math.js';
import { DEFAULT_WALL_MOUNT, mountTransform, buildingTransformToWorld, modelFirePoints, worldToLot } from '../model_anchors.js';
import { fixScale, fixTurnRadians } from '../model_parts.js';
import { cachedModelRecord } from '../twin_library.js';

export function fireplaceOpeningBase(floor, parsed) {
  return floor + (parsed.hearth ? Math.max(1.5, parsed.hearth.raise_in) / 12 : 0);
}

/**
 * Compute the opening-fitted placement of a firebox model in both building-local
 * and world frames (metres for mountTransform/modelFirePoints, plus feet for
 * twin_generator's fitted wrapper).
 */
export function fireplaceModelPlacement(building, base, floor, frame, parsed, modelFrame, {
  fbHeightFt = null,
  copySizeMeters = null,
} = {}) {
  const fbBot = fireplaceOpeningBase(floor, parsed);
  const surroundTop = floor + parsed.surround_ft;
  const fbW = frame.firebox.width_ft;
  const fbH = fbHeightFt != null ? fbHeightFt : Math.max(0, Math.min(surroundTop, fbBot + frame.firebox.height_ft) - fbBot);
  const fbD = frame.firebox.depth_ft;
  if (!(fbW > 1e-4 && fbH > 1e-4 && fbD > 1e-4)) return null;

  let size = copySizeMeters;
  if (!size) {
    const raw = modelFrame?.size;
    if (!Array.isArray(raw) || raw.length < 3 || !(raw[0] > 0 && raw[1] > 0)) return null;
    const s = fixScale(modelFrame?.fix, raw);
    const turn = Math.round(fixTurnRadians(modelFrame?.fix) * 180 / Math.PI) % 360;
    const swap = turn === 90 || turn === 270;
    size = [raw[swap ? 2 : 0] * s, raw[1] * s, raw[swap ? 0 : 2] * s];
  }
  if (!(size[0] > 0 && size[1] > 0)) return null;

  const sx = fbW / size[0];
  const sy = fbH / size[1];
  const sz = Math.min(sx, sy, fbD / Math.max(1e-5, size[2]));
  const unitlessScale = [sx * FT, sy * FT, sz * FT];
  const backAt = [
    frame.face[0] + frame.out[0] * fbD,
    frame.face[1] + frame.out[1] * fbD,
    fbBot + fbH / 2,
  ];
  const normal = [frame.inward[0], frame.inward[1], 0];
  const { position, quaternion } = mountTransform(
    { at: backAt, normal, scale: unitlessScale, fallbackMount: DEFAULT_WALL_MOUNT },
    modelFrame || {},
  );
  const world = buildingTransformToWorld(building, base, { position, quaternion, scale: unitlessScale });
  return {
    local: { position, quaternion, scale: unitlessScale },
    world,
    feetScale: [sx, sy, sz],
    feetPosition: position.clone().divideScalar(FT),
  };
}

function makeFireFixture(id, from, to, entity, frame, face, inward) {
  const isPoint = Math.hypot(to[0] - from[0], to[1] - from[1], to[2] - from[2]) < 1e-4;
  const flameMax = Math.min(1.5, Math.max(0.5, frame.firebox.height_ft - PORCH_FIREPLACE.logLineFt - 0.35));
  const flameMin = Math.min(0.4, flameMax);
  return {
    id,
    type: 'fire',
    ref: 'absolute',
    ...(isPoint ? { at: from } : { path: [from, to] }),
    ...(entity ? { entity } : {}),
    size_min: flameMin,
    size_max: flameMax,
    // Keep flames on their authored row. Only their light moves to the opening,
    // halfway up the flame, so live and baked falloff share the same source.
    fireplace_light: { face, inward },
  };
}

/**
 * Synthesize one `fire` effect fixture per active fire row across every porch
 * fireplace in `plan`, in absolute lot feet.
 * - With a switch: always synthesized with `entity: fire.switch` (driver decides).
 * - Without a switch: synthesized only when `fire.on` is true (always active).
 * - Model firebox: one row per `effect`/`fire` anchor via `modelFirePoints`; none = no fire.
 */
export function porchFireplaceEffectFixtures(plan, { kit = null, modelFrames = null } = {}) {
  const out = [];
  for (const b of plan?.buildings || []) {
    const porches = allPorches(b);
    if (!porches.some(po => po?.fireplaces?.length)) continue;
    const base = buildingBase(plan, b);
    const angle = (b.rotation || 0) * Math.PI / 180;
    const cos = Math.cos(angle), sin = Math.sin(angle);
    const pos = b.position || [0, 0];
    const toLot = (floor, [x, y, z]) => [
      pos[0] + x * cos - y * sin,
      pos[1] + x * sin + y * cos,
      base + floor + z,
    ];
    for (const po of porches) {
      if (!po?.fireplaces?.length || po.state === 'ghost' || po.state === 'proposal') continue;
      const room = b.rooms?.find(r => r.id === po.id) || { ...po, kind: 'porch', level: po.level || b.levels?.[0]?.id };
      const level = b.levels?.find(l => l.id === room.level) || b.levels?.[0];
      const floor = (po.floor ?? level?.elevation ?? 0) + (room.floor_offset_ft || 0);
      for (const [i, rawFp] of po.fireplaces.entries()) {
        if (!rawFp || rawFp.state === 'ghost' || rawFp.state === 'proposal') continue;
        const parsed = porchFireplace(rawFp);
        if (!parsed.fire.switch && !parsed.fire.on) continue;
        const frame = porchFireplaceFrame(b, room, rawFp);
        if (!frame) continue;
        const ref = fireplaceRef(po, i);
        const entity = parsed.fire.switch || null;
        const face = toLot(floor, [...frame.face, 0]);
        const inward = [frame.inward[0] * cos - frame.inward[1] * sin,
          frame.inward[0] * sin + frame.inward[1] * cos];
        if (!parsed.model) {
          const row = builtInFireRow(frame, rawFp);
          out.push(makeFireFixture(`${ref}#fire`, toLot(floor, row.from), toLot(floor, row.to), entity, frame, face, inward));
          continue;
        }
        const key = `${b.id}:${ref}`;
        const recorded = modelFrames?.get(key);
        let modelFrame = recorded?.frame || null;
        let worldTransform = recorded?.transform || null;
        if (!modelFrame || !worldTransform) {
          modelFrame = modelFrame || cachedModelRecord(parsed.model, kit);
          if (!modelFrame) continue;
          const placed = fireplaceModelPlacement(b, base, floor, frame, parsed, modelFrame);
          if (!placed) continue;
          worldTransform = placed.world;
        }
        for (const pt of modelFirePoints(modelFrame, worldTransform)) {
          out.push(makeFireFixture(`${ref}#${pt.id || 'fire'}`, worldToLot(pt.from), worldToLot(pt.to), entity, frame, face, inward));
        }
      }
    }
  }
  return out;
}

export function allEffectFixtures(plan, opts = {}) {
  const authored = plan?.effect_fixtures || [];
  const fireplaces = porchFireplaceEffectFixtures(plan, opts);
  return fireplaces.length ? [...authored, ...fireplaces] : authored;
}
