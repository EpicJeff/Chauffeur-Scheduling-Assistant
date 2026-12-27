export const SHARED_PREFIX = 'shared:';

export function sharedLightMembers(id) {
  return id.startsWith(SHARED_PREFIX) ? id.slice(SHARED_PREFIX.length).split('+') : [id];
}

export function lampBakeId(lamp) {
  return lamp.emitter && !lamp.emitter.legacy ? lamp.emitter.entity_id : lamp.marker.device_id;
}

export function bakeEmitterCounts(lamps) {
  const counts = new Map();
  for (const lamp of lamps) {
    if (lamp.emitter && !lamp.emitter.legacy) {
      const id = lampBakeId(lamp);
      counts.set(id, (counts.get(id) || 0) + 1);
    }
  }
  return counts;
}

// Multi-source layers already carry each emitter's share, including fire's
// reduced output. Use the entity level once and share Low's tint tie-break.
export function pickBakeTint(tints, id, lamp, shown, counts) {
  const combined = lamp.emitter && !lamp.emitter.legacy && counts.get(id) > 1;
  const intensity = shown ? (combined ? lamp.emitter.brightness : lamp.intensity) : 0;
  const previous = tints.get(id);
  if (!previous || intensity > previous.intensity || intensity === previous.intensity && lamp.intensity > 0 && !lamp.emitter?.fire_pit)
    tints.set(id, {rgb: lamp.rgb, intensity, lamp});
}
