// Pure descriptions of placed fans and the visual climate resolver's vents.
import { markerLotPoint } from '../live/marker_position.js';
import { resolveClimateZones, climateThermostats, climateRoomKey } from '../live/climate.js';
import { buildingBase } from '../twin_ground.js';
import { centroid } from '../levels.js';
import { isIndoor } from './walls.js';

const caches = new WeakMap();
const CLIMATE_KEYS = ['hvac_action', 'current_temperature', 'temperature', 'target_temp_low', 'target_temp_high'];
const present = row => !['ghost', 'proposal'].includes(row.state);
function describe(plan, layout) {
  const revision = plan.revision ?? plan.rev ?? null;
  let cache = caches.get(plan);
  if (cache?.revision === revision && cache.layout === layout) return cache;
  const fans = [], vents = [];
  for (const device of layout.devices || []) {
    const entity = [device.entity_id, ...(device.entities || [])].find(id => id?.startsWith('fan.'));
    if (!present(device) || !entity) continue;
    const marker = layout.markers?.find(m => m.device_id === device.device_id && m.entity_id === device.entity_id) || device;
    if (!marker.at || !present(marker)) continue;
    const at = markerLotPoint(plan, marker);
    fans.push({entity, source: {id: `fan:${device.device_id || entity}`, device_id: device.device_id, type: 'fan', at,
      indoor: isIndoor(plan, at), size_ft: 1, t: 0}});
  }
  for (const room of layout.rooms || []) {
    if (!present(room) || room.yard) continue;
    const building = plan.buildings?.find(b => b.id === room.building);
    const raw = building?.rooms?.find(r => r.id === room.room);
    const level = building?.levels?.find(l => l.id === room.level);
    if (!building || !present(building) || !raw?.polygon?.length || !present(raw) || !level) continue;
    const [x, y] = centroid(raw.polygon), a = (building.rotation || 0) * Math.PI / 180, pos = building.position || [0, 0];
    const key = climateRoomKey(room);
    vents.push({key, source: {id: `hvac:${key}`, type: 'hvac', at: [pos[0] + x * Math.cos(a) - y * Math.sin(a),
      pos[1] + x * Math.sin(a) + y * Math.cos(a), buildingBase(plan, building) + (level.elevation ?? 0) + (level.ceiling ?? 8) - .5],
    indoor: true, t: 1, size_ft: 1, level: {building: building.id, level: level.id}}});
  }
  cache = {revision, layout, fans, vents, zones: null, stale: null,
    thermostats: climateThermostats(layout).map(t => ({entity: t.entity, state: undefined, stale: undefined,
      values: new Array(CLIMATE_KEYS.length)}))};
  caches.set(plan, cache);
  return cache;
}

export function machineSources(plan, layout, states, stale, out) {
  if (!layout) return;
  const cache = describe(plan, layout);
  for (const {entity, source} of cache.fans) {
    const state = states[entity];
    if (stale || state?.stale || state?.state !== 'on') continue;
    const speed = state.attributes?.percentage;
    source.t = typeof speed === 'number' && Number.isFinite(speed) && speed > 0 ? speed / 100 : 1;
    out.push(source);
  }
  // HA keeps the states dictionary. Compare just the resolver's action inputs,
  // including mutable snapshots, without running its allocating policy per frame.
  let changed = !cache.zones || cache.stale !== stale;
  for (const thermostat of cache.thermostats) {
    const state = states[thermostat.entity];
    if (thermostat.state !== state?.state || thermostat.stale !== state?.stale) changed = true;
    thermostat.state = state?.state; thermostat.stale = state?.stale;
    for (let i = 0; i < CLIMATE_KEYS.length; i++) {
      const value = state?.attributes?.[CLIMATE_KEYS[i]];
      if (thermostat.values[i] !== value) {thermostat.values[i] = value; changed = true;}
    }
  }
  if (changed) {cache.zones = resolveClimateZones(layout, states, stale); cache.stale = stale;}
  for (const {key, source} of cache.vents) {
    const action = cache.zones.get(key)?.action;
    if (action === 'heat' || action === 'cool') out.push(source);
  }
}
