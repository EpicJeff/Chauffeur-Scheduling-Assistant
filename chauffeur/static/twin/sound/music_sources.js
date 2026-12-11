// Music uses the media player's placed live marker, including its terrain datum.
import { markerLotPoint } from '../live/marker_position.js';
import { resolveEmitters } from '../live/emitters.js';
import { isIndoor } from './walls.js';

const caches = new WeakMap();
export function musicSources(plan, layout, states, stale, out, musicId = null) {
  if (!layout || stale) return;
  const revision = plan.revision ?? plan.rev;
  let cache = caches.get(plan);
  if (!cache || cache.layout !== layout || cache.revision !== revision) {
    const seen = new Set(), rows = [];
    const fixtures = new Map(resolveEmitters(layout, {}, plan, {firePits: false, effectRows: []})
      .filter(row => row.entity_id?.startsWith('media_player.')).map(row => [row.entity_id, row]));
    for (const marker of [...(layout.markers || []), ...(layout.devices || []), ...fixtures.values()]) {
      const entity = [marker.entity_id, ...(marker.entities || [])].find(id => id?.startsWith('media_player.'));
      const fixture = fixtures.get(entity);
      if (!entity || (!fixture && !marker.at) || seen.has(entity) || ['ghost', 'proposal'].includes(marker.state)) continue;
      seen.add(entity);
      const at = fixture ? fixture.at || [fixture.position[0] / .3048, -fixture.position[2] / .3048, fixture.position[1] / .3048]
        : markerLotPoint(plan, marker);
      rows.push({entity, signature: null, source: {id: `music:${entity}`, type: 'music', entity_id: entity,
        room: marker.room || marker.device_id || entity, at, indoor: isIndoor(plan, at), t: 1, size_ft: 1, version: 0}});
    }
    cache = {layout, revision, rows}; caches.set(plan, cache);
  }
  for (const row of cache.rows) {
    const state = states[row.entity], a = state?.attributes || {};
    if (!['playing', 'paused'].includes(state?.state) || state.stale || state.reachable === false ||
        state.state === 'paused' && row.source.id !== musicId ||
        String(a.mass_player_id || '').startsWith('chauffeur-twin-') ||
        String(a.friendly_name || '').startsWith('Chauffeur twin')) continue;
    // Item and playback changes renew immediately; position-only reports wait for the lease renewal.
    const signature = [state.state, a.media_content_id, a.media_title, a.media_artist].join('|');
    if (row.signature !== signature) { row.signature = signature; ++row.source.version; }
    out.push(row.source);
  }
}
