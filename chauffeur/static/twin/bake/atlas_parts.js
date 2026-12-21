// Additive diagnostics. None of these values participates in the atlas key.
import { fingerprint } from './geometry_key.js';
import { ATLAS_VERSION, ATLAS_WORKER_VERSION } from './atlas_versions.js';
import { isBakeRoot } from './source.js';

const digest = value => { const h = fingerprint(); h.add(value); return h.key().slice(0, 16); };
const text = value => String(value).slice(0, 200);
const segment = value => encodeURIComponent(String(value));
const boundedId = value => value.length <= 200 ? value : value.slice(0, 183) + ':' + digest(value);
const words = value => { const s = String(value).replace(/[_-]/g, ' '); return s.charAt(0).toUpperCase() + s.slice(1); };

// Preserve the generator's hierarchy when the worker flattens meshes.
export function receiverPart(mesh) {
  if (mesh.userData.atlasPart) return mesh.userData.atlasPart;
  let buildingId, levelId;
  const path = [];
  for (let p = mesh; p; p = p.parent) {
    buildingId ??= p.userData.buildingId;
    levelId ??= p.userData.levelId ?? (p.userData.levelKey && p.userData.levelKey.slice(String(buildingId).length + 1));
    if (p !== mesh && !isBakeRoot(p) && p.name) path.unshift(p.name);
  }
  const ranges = mesh.userData.snapRanges || mesh.geometry.userData.snapRanges || [];
  levelId ??= ranges.find(r => r.levelId)?.levelId;
  // Roof and gable domains are independent receiver groups without a floor.
  const domain = path.find(name => buildingId && name.startsWith(buildingId + ':'));
  levelId ??= domain?.slice(String(buildingId).length + 1).split(':')[0];
  const local = path.filter(name => !['site', 'levels'].includes(name) && name !== `${buildingId}:${levelId}`);
  const batch = [...local, mesh.material.name || 'surface'].join('/');
  const kitchen = /kitchen|cabinet/.test(batch) || ranges.some(r => r.kind === 'run');
  return { buildingId, levelId, batch, name: kitchen ? 'Kitchen cabinets' : words(mesh.name || mesh.material.name || local.at(-1) || 'Surfaces'),
    runIds: [...new Set(ranges.filter(r => r.kind === 'run').map(r => r.pieceId))],
    roomIds: [...new Set(ranges.map(r => r.parentPieceId).filter(Boolean))] };
}

export function atlasParts(plan, authored, roomInput, generator) {
  const parts = [
    {id: 'plan', label: 'Authored plan', key: digest(authored)},
    {id: 'generator', label: 'House generator', key: digest(JSON.stringify([ATLAS_VERSION, ATLAS_WORKER_VERSION, generator, plan.generatorVersion ?? null]))},
    {id: 'rooms', label: 'Room data', key: digest(roomInput)},
  ];
  const site = fingerprint(), buildings = new Map(), batches = [], occurrences = new Map();
  // Authored site geometry and generated site receivers both matter.
  site.add(JSON.stringify(JSON.parse(authored).site ?? null));
  for (const b of plan.buildings || []) {
    const entry = {id: `building:${segment(b.id)}`, label: b.name || b.label || b.id, hash: fingerprint(), levels: new Map()};
    buildings.set(b.id, entry);
    for (const l of b.levels || []) entry.levels.set(l.id, {id: `${entry.id}/level:${segment(l.id)}`, label: l.name || l.label || l.id, hash: fingerprint()});
  }
  return {
    add(info, key) {
      const b = buildings.get(info.buildingId);
      if (!b) site.add(key);
      else {
        b.hash.add(key);
        if (!b.levels.has(info.levelId)) b.levels.set(info.levelId, {
          id: `${b.id}/level:${segment(info.levelId ?? 'outside')}`, label: info.levelId || 'Outside', hash: fingerprint(),
        });
        b.levels.get(info.levelId).hash.add(key);
      }
      const l = b?.levels.get(info.levelId), parent = l?.id || 'site';
      const base = `${parent}/batch:${segment(info.batch)}`, n = occurrences.get(base) || 0;
      occurrences.set(base, n + 1);
      const id = base + (n ? `:${n + 1}` : '');
      const building = (plan.buildings || []).find(p => p.id === info.buildingId);
      const kinds = new Set((building?.runs || []).filter(r => info.runIds?.includes(r.id)).map(r => r.kind || 'kitchen'));
      let name = kinds.size === 1 && kinds.has('built_in') ? 'Built-in cabinets'
        : kinds.size === 1 && kinds.has('bath') ? 'Bathroom fixtures' : info.name;
      if (info.roomIds?.length === 1) {
        const room = building?.rooms?.find(r => r.id === info.roomIds[0]);
        if (room) name = `${room.name || room.label || room.id} ${name === 'Kitchen cabinets' ? 'cabinets' : name.toLowerCase()}`;
      }
      const label = b ? `${name} on ${l.label} in ${b.label}` : `${name} in the yard`;
      batches.push({id: boundedId(id), label: text(label), key: key.slice(0, 16)});
    },
    finish() {
      parts.push({id: 'site', label: 'Yard and site', key: site.key().slice(0, 16)});
      for (const b of buildings.values()) {
        parts.push({id: boundedId(b.id), label: text(b.label), key: b.hash.key().slice(0, 16)});
        for (const l of b.levels.values()) parts.push({id: boundedId(l.id), label: text(`${l.label} in ${b.label}`), key: l.hash.key().slice(0, 16)});
      }
      // Keep whole levels when a large house would overflow the wire contract.
      if (parts.length + batches.length <= 400) parts.push(...batches);
      return parts.slice(0, 400);
    },
  };
}
