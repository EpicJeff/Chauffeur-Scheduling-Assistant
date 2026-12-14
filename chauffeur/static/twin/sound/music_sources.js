// Music uses the media player's placed live marker, including its terrain datum.
import { markerLotPoint } from '../live/marker_position.js';
import { resolveEmitters } from '../live/emitters.js';
import { isIndoor } from './walls.js';

const caches = new WeakMap();
export function musicSources(plan, layout, states, stale, out, musicId = null, now = Date.now) {
  if (!layout || stale) return;
  const revision = plan.revision ?? plan.rev;
  let cache = caches.get(plan);
  if (!cache || cache.layout !== layout || cache.revision !== revision) {
    const seen = new Set(), rows = [];
    const fixtures = new Map(resolveEmitters(layout, {}, plan, {firePits: false, effectRows: []})
      .filter(row => row.entity_id?.startsWith('media_player.')).map(row => [row.entity_id, row]));
    for (const marker of [...(layout.markers || []), ...(layout.devices || []), ...fixtures.values()]) {
      const entities = [...new Set([marker.entity_id, ...(marker.entities || [])]
        .filter(id => id?.startsWith('media_player.')))];
      const fixture = entities.map(id => fixtures.get(id)).find(Boolean);
      if (!entities.length || (!fixture && !marker.at) || entities.some(id => seen.has(id)) ||
          ['ghost', 'proposal'].includes(marker.state)) continue;
      for (const id of entities) seen.add(id);
      const at = fixture ? fixture.at || [fixture.position[0] / .3048, -fixture.position[2] / .3048, fixture.position[1] / .3048]
        : markerLotPoint(plan, marker);
      rows.push({entities, signature: null, source: {id: `music:${entities[0]}`, type: 'music', entity_id: entities[0],
        room: marker.room || marker.device_id || entities[0], at, indoor: isIndoor(plan, at), t: 1, size_ft: 1, version: 0}});
    }
    cache = {layout, revision, rows}; caches.set(plan, cache);
  }
  for (const row of cache.rows) {
    // Playing beats paused, an MA entity beats a plain one, and twin players are never picked.
    const pick = {};
    for (const id of row.entities) {
      const state = states[id], pid = String(state?.attributes?.mass_player_id || '');
      if (pid.startsWith('chauffeur-twin-')) continue;
      const tier = pid ? 'ma' : 'any';
      if (state?.state === 'playing' || state?.state === 'paused') pick[`${tier}|${state.state}`] ||= id;
      if (pid) pick.ma ||= id;
    }
    const entity = pick['ma|playing'] || pick['any|playing'] || pick['ma|paused'] || pick['any|paused'] ||
      pick.ma || row.entities[0];
    const state = states[entity];
    if ((state?.state !== 'playing' && state?.state !== 'paused') || state.stale || state.reachable === false) continue;
    const a = state.attributes || {};
    if (row.source.entity_id !== entity) {
      row.source.entity_id = entity; row.signature = null; row.position = null;
    }
    if (state.state === 'paused' && row.source.id !== musicId ||
        String(a.mass_player_id || '').startsWith('chauffeur-twin-') ||
        String(a.friendly_name || '').startsWith('Chauffeur twin')) continue;
    // Compare live positions, so normal HA position refreshes never renew.
    const signature = [state.state, a.media_content_id, a.media_title, a.media_artist].join('|');
    const stamp = now(), updated = Date.parse(a.media_position_updated_at);
    const validPosition = state.state === 'playing' && typeof a.media_position === 'number' &&
      Number.isFinite(a.media_position) && Number.isFinite(updated);
    const live = validPosition ? a.media_position + Math.max(0, (stamp - updated) / 1000) : null;
    const jumped = live !== null && row.position &&
      Math.abs(live - row.position.live - (stamp - row.position.stamp) / 1000) > 5;
    if (row.signature !== signature || jumped) { row.signature = signature; ++row.source.version; }
    row.position = live !== null ? {live, stamp} : null;
    out.push(row.source);
  }
}
