import { allPorches } from './gutter_presence.js';

// Unique authored ids keep their historic keys. Imported porch children can
// repeat an id, in which case every registry reader needs the porch identity.
export function createPieceOwnerKey(building) {
  const porchIds = new Map();
  for (const porch of allPorches(building)) for (const list of ['columns', 'stairs', 'doors', 'fireplaces'])
    for (const piece of porch[list] || []) if (piece.id) {
      if (!porchIds.has(piece.id)) porchIds.set(piece.id, new Set());
      porchIds.get(piece.id).add(porch.id);
    }
  return data => `${building.id}:${data.pieceId}` + (data.kind?.startsWith('porch_') && porchIds.get(data.pieceId)?.size > 1 ? `:${data.parentPieceId}` : '');
}
