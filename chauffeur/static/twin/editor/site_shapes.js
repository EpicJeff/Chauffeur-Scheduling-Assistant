import { sitePoints } from '../objects.js';

export const shapeKey = piece => ['polygon', 'points', 'polyline'].find(key => piece[key]);
export const closedShape = record => record.piece.kind !== 'path' && record.kind !== 'fence' && (record.kind !== 'edges' || !!record.piece.polygon);
export function shapeCentre(piece) {
  const points = sitePoints(piece);
  if (piece.polygon) {
    let area = 0, x = 0, y = 0;
    points.forEach((p, i) => {
      const q = points[(i + 1) % points.length], a = p[0] * q[1] - q[0] * p[1];
      area += a; x += (p[0] + q[0]) * a; y += (p[1] + q[1]) * a;
    });
    if (Math.abs(area) > 1e-9) return [x / (3 * area), y / (3 * area)];
  }
  return [0, 1].map(i => points.reduce((n, p) => n + p[i], 0) / points.length);
}
export function shapeSize(piece) {
  const points = sitePoints(piece);
  return [0, 1].map(i => Math.max(...points.map(p => p[i])) - Math.min(...points.map(p => p[i])));
}
const clean = v => Math.round(v * 1e9) / 1e9;
const clampWidth = v => Math.max(1, Math.min(30, clean(v)));
export function transformShape(piece, { rotation, scale = [1, 1], centre = shapeCentre(piece) } = {}) {
  const origin = shapeCentre(piece), deltaDeg = (rotation ?? piece.rotation ?? 0) - (piece.rotation || 0), angle = deltaDeg * Math.PI / 180;
  const key = shapeKey(piece);
  const placed = p => {
    const x = (p[0] - origin[0]) * scale[0], y = (p[1] - origin[1]) * scale[1];
    return [clean(centre[0] + x * Math.cos(angle) - y * Math.sin(angle)), clean(centre[1] + x * Math.sin(angle) + y * Math.cos(angle))];
  };
  const points = sitePoints(piece).map(placed);
  const uniformPath = piece.kind === 'path' && Math.abs(scale[0] - scale[1]) < 1e-12 && Math.abs(scale[0] - 1) > 1e-12;
  // Resizing a bed scales hole and pin positions with the outline, while
  // keeping hole radii at their original physical feet by decision.
  const nextPlants = piece.plants && (piece.plants.holes?.length || piece.plants.pins?.length) ? {
    ...structuredClone(piece.plants),
    ...(Array.isArray(piece.plants.holes) ? { holes: piece.plants.holes.map(([x, y, r]) => [...placed([x, y]), r]) } : {}),
    ...(Array.isArray(piece.plants.pins) ? { pins: piece.plants.pins.map(pin => ({
      ...pin,
      at: placed(pin.at),
      rotation: clean((((pin.rotation || 0) + deltaDeg) % 360 + 360) % 360),
      ...(Array.isArray(pin.from) && pin.from.length === 3 ? { from: [...placed([pin.from[0], pin.from[1]]), pin.from[2]] } : {}),
    })) } : {}),
  } : null;
  return { ...(key ? { [key]: points } : { at: points[0] }),
    ...(piece.features ? { features: piece.features.map(f => ({ ...f, polygon: f.polygon.map(placed) })) } : {}),
    ...(nextPlants ? { plants: nextPlants } : {}),
    ...(uniformPath ? {
      width: clampWidth((piece.width ?? 3) * scale[0]),
      ...(Array.isArray(piece.widths) ? { widths: piece.widths.map(w => w == null ? null : clampWidth(w * scale[0])) } : {}),
    } : {}),
    ...(rotation === undefined ? {} : { rotation: (rotation % 360 + 360) % 360 }) };
}
export const shapeOperation = (record, change) => ['ledge', 'steps', 'spa'].includes(record.kind)
  ? { op: 'update_pool_feature', id: record.piece.id, ...change }
  : { op: 'update_site_shape', list: record.kind, index: record.index, ...change };
