import { LOOK_DEFAULTS } from './model_parts.js';
// Where every object lamp stands: one record per lamp id, in a registry owned by the built scene part that draws
// it (a building model, or the yard group). A lamp's materials carry only its identity and look, so a selection
// tint, a faded copy or a cached material can never hold an old position.
//
// A record (objects.js lampRecord) is { ceiling, frame, seat, point, lit, lightAt, seatedFor }:
//   ceiling    the lamp hangs from a ceiling, so a light without a point stands under it;
//   frame      the model frame it is hung by, seat its distance from the stored point to the drawn face;
//   point      its light point in the model's own metres, or lit: the points of its lit parts (lit_extents.js);
//   lightAt    the drawn light point in the registry's frame: the feet of the building, or of the yard;
//   seatedFor  for a building lamp hung on a piece, what its seat was measured on: its own placement fields, and the
//              piece's record and frame. Compared with a plan to the last digit, so no plan on show can hide a move.
// Records are replaced, never changed. A builder writes to its own registry; the live one takes the records over
// when the patch is installed or the yard is adopted, so a build that is dropped changes nothing.
import { holdLitPoints, releaseLitPoints } from './lit_extents.js';
import { pieceFrame, pieceRecord } from './piece_frames.js';

export const lampRecordStats = { written: 0, compared: 0 };

export class LampRecords {
  #records = new Map(); #closed = false;
  get(id) { return this.#records.get(id); }
  has(id) { return this.#records.has(id); }
  set(id, record) {
    if (this.#closed) return;
    lampRecordStats.written++;
    holdLitPoints(record.lit); // Before the old record lets go: both may use one model.
    this.delete(id); this.#records.set(id, record);
  }
  delete(id) { releaseLitPoints(this.#records.get(id)?.lit); this.#records.delete(id); }
  // The records of a finished build replace those of the pieces it regenerated.
  take(built, owners = []) {
    for (const id of owners) this.delete(id);
    for (const [id, record] of built?.#records || []) this.set(id, record);
  }
  dispose() { for (const id of [...this.#records.keys()]) this.delete(id); this.#closed = true; }
}

// The registry belongs to the groups a building (or the yard) is placed by. A mesh finds its record through its
// ancestors, so geometry moved from a patch into the live scene reads the live registry from then on.
const bound = new WeakMap();
export const bindLampRecords = (group, records) => { bound.set(group, records); };
export const lampRecordsOf = group => bound.get(group) || null;
export function lampRecordAt(object, id) {
  for (let group = object; group; group = group.parent) {
    const records = bound.get(group);
    if (records) return records.has(id) ? { record: records.get(id), group } : null;
  }
  return null;
}

// A lamp hung on a piece is seated on that piece's drawn face, and its light is signed with that seat. A deform
// carries the old seat along, so such a lamp may only move through generation.
export const pieceLamp = item => item?.object_kind === 'lamp' && !!item.host?.piece;
const PLACEMENT = ['host', 'offset', 'position', 'elevation', 'level', 'rotation', 'pitch', 'roll', 'scale', 'scale_axes', 'mirror_x', 'mirror_y'];
// Alike to the last digit, leaving out provenance and Low-only appearance.
const ignored = key => key === 'src' || Object.hasOwn(LOOK_DEFAULTS, key);
export const equal = (a, b) => a === b || !!a && !!b && typeof a === 'object' && typeof b === 'object'
  && Object.keys(a).every(key => ignored(key) || equal(a[key], b[key])) && Object.keys(b).every(key => ignored(key) || key in a);

const withoutSource = value => Array.isArray(value) ? value.map(withoutSource) : value && typeof value === 'object'
  ? Object.fromEntries(Object.entries(value).filter(([key]) => key !== 'src').map(([key, v]) => [key, withoutSource(v)])) : value;
const hanging = (piece, home) => ({ ...Object.fromEntries(PLACEMENT.map(field => [field, piece[field]])),
  on: pieceRecord(home, piece.host.piece), frame: pieceFrame(home, piece.host.piece) });
export const seatedFor = (piece, building) => pieceLamp(piece) ? withoutSource(hanging(piece, building)) : null;

// Lamps the plan now places elsewhere than their seat was measured for, by themselves or by the piece under them:
// only generation can seat them. Null when every lamp has its seat.
export function unseatedLamps(records, building) {
  const ids = new Set();
  for (const item of building?.items || []) {
    const hung = pieceLamp(item), record = records?.get(`${building.id}:${item.id}`);
    if (!record || !hung && !record.seatedFor) continue;
    lampRecordStats.compared++;
    if (!hung || !equal(record.seatedFor, hanging(item, building))) ids.add(item.id);
  }
  return ids.size ? ids : null;
}

// The yard is built after the house is accepted, so while it is on its way its shown records are behind. Its lamps are
// compared with the plan it was last asked for (`before`), which no preview writes. Reads the hung lamps and the
// pieces under them, nothing else; a yard lamp's `at` only repeats its host, so it is left out.
const yardLamps = plan => [...plan?.site?.furniture || [], ...plan?.site?.planting || []]
  .filter(item => pieceLamp(item) && item.host.piece.site === true);
export function yardLampsMoved(before, after) {
  if (before?.site === after?.site) return false;
  const lamps = yardLamps(after), old = yardLamps(before);
  return lamps.length !== old.length || lamps.some((item, i) => {
    lampRecordStats.compared++;
    return old[i].id !== item.id || !equal(hanging(old[i], before), hanging(item, after));
  });
}
