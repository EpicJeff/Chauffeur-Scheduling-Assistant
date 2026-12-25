import { LOOK_DEFAULTS, validateTextureDensity, validateKeepMaterials, validateNormalMaps } from './model_parts.js';
// Porch fireplaces: a full-height wall with a firebox on an open porch side,
// inset into the porch or bumped out past its edge. Contract shared by the
// generator, the editor and services/twin_porch_fireplaces.py
// (docs/design/porch-options.md, piece 3). Pure plan geometry in
// building-local feet; no THREE, no DOM.
import { allPorches } from './gutter_presence.js';
import { stairSide, porchStairFrame, sideHandleEdges, roomSide, openSpans, stairHandleChange } from './porch_stairs.js';
import { porchDoorFrame } from './porch_doors.js';

export const PORCH_FIREPLACE = Object.freeze({
  width_ft: { min: 3, max: 12, fallback: 6 },
  depth_ft: { min: 1, max: 4, fallback: 2 },
  // Capped again by the wall height where it is built.
  band_in: { min: 0, max: 12, fallback: 0 },
  mantelStyles: ['shelf', 'full'],
  surround_ft: { min: 2.5, max: 20, fallback: 4.5 },
  firebox: { width_in: { min: 18, max: 72, fallback: 36 }, height_in: { min: 18, max: 48, fallback: 30 } },
  mantel: { height_in: { min: 30, max: 96, fallback: 54 }, depth_in: { min: 4, max: 16, fallback: 8 },
    thick_in: { min: 4, max: 12, fallback: 8 } },
  hearth: { depth_in: { min: 12, max: 36, fallback: 18 }, raise_in: { min: 0, max: 18, fallback: 0 } },
  placements: ['inset', 'bump_out'],
  slots: ['surround', 'upper', 'outside', 'mantel', 'hearth'],
  // The firebox recess and its sides: the opening keeps this much surround each side and above.
  fireboxDepthFt: 16 / 12,
  fireboxMarginFt: 4 / 12,
  // The firebox back keeps at least this much body behind it.
  backFt: 2 / 12,
  // The mantel overhangs the surround by this each side; the hearth the firebox.
  mantelOverhangFt: 2 / 12,
  hearthOverhangFt: 4 / 12,
  // The built-in firebox's fire: a row this long on the log line, this high above the hearth.
  fireRowFt: 2,
  logLineFt: 4 / 12,
  fireDomains: ['switch', 'light', 'input_boolean', 'fan'],
  attachFt: 1,
});

const EPS = 1e-6;
const clampRange = (v, r) => Number.isFinite(v) ? Math.min(r.max, Math.max(r.min, v)) : r.fallback;
const pick = (raw, ranges) => Object.fromEntries(Object.entries(ranges).map(([k, r]) => [k, clampRange(raw?.[k], r)]));
const overlaps = (a, b) => Math.min(a[1], b[1]) > Math.max(a[0], b[0]) + 1e-9;

export function fireplaceRef(porch, index) {
  return porch.fireplaces[index].id || `pfire:${porch.id}:${index}`;
}

const FIREPLACE_FIELDS=['at','placement','width_ft','depth_ft','surround_ft','band_in','firebox','mantel','hearth','model','fire','materials',...Object.keys(LOOK_DEFAULTS)];
const object=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);

/** Canonicalize a valid porch record; shared by room and outdoor fireplaces. */
export function recordError(value) {
  if(!object(value)||Object.keys(value).some(k=>![...FIREPLACE_FIELDS,'id'].includes(k)))return 'Choose valid fireplace settings.';
  try {
    if ('texture_density' in value) validateTextureDensity(value.texture_density);
    if ('keep_materials' in value) validateKeepMaterials(value.keep_materials, {perCopy:true});
    if ('normal_maps' in value) validateNormalMaps(value.normal_maps, {perCopy:true});
  } catch (error) { return error.message; }
  if(!Array.isArray(value.at)||value.at.length!==2||!value.at.every(Number.isFinite))return 'Choose a finite fireplace position.';
  if('id' in value&&(typeof value.id!=='string'||!value.id.startsWith('pfire:')||[...value.id].length>120))return 'Choose a fireplace id starting with pfire: and at most 120 characters.';
  if('placement' in value&&!PORCH_FIREPLACE.placements.includes(value.placement))return 'Choose inset or bump-out for the fireplace.';
  const r=structuredClone(value);
  if(r.placement==='inset')delete r.placement;
  const rangeError=(v,ranges,words)=>{
    if(!object(v)||Object.keys(v).some(k=>!Object.hasOwn(ranges,k)))return words;
    for(const [k,range] of Object.entries(ranges))if(k in v){
      if(!Number.isFinite(v[k])||v[k]<range.min||v[k]>range.max)return `${words.slice(0,-1)}: ${k.replaceAll('_',' ')} from ${range.min} to ${range.max}.`;
      if(v[k]===range.fallback)delete v[k];
    }
    return null;
  };
  for(const [k,label] of [['width_ft','width'],['depth_ft','depth'],['surround_ft','surround height']])if(k in r){
    const range=PORCH_FIREPLACE[k];
    if(!Number.isFinite(r[k])||r[k]<range.min||r[k]>range.max)return `Choose a fireplace ${label} from ${range.min} to ${range.max} ft.`;
    if(r[k]===range.fallback)delete r[k];
  }
  if('band_in' in r){
    if(!Number.isFinite(r.band_in))return 'Choose a stone band width from 0 to 12 in.';
    r.band_in=Math.max(0,Math.min(12,r.band_in));if(!r.band_in)delete r.band_in;
  }
  let mantelStyle='shelf';
  if(object(r.mantel)&&'style' in r.mantel){
    mantelStyle=r.mantel.style;if(!PORCH_FIREPLACE.mantelStyles.includes(mantelStyle))return 'Choose shelf or full for the mantel style.';
    delete r.mantel.style;
  }
  for(const [key,words] of [['firebox','Choose a valid firebox size.'],['mantel','Choose a valid mantel.'],['hearth','Choose a valid hearth.']])if(key in r){
    if(r[key]===null&&key!=='firebox'){delete r[key];continue;}
    const error=rangeError(r[key],PORCH_FIREPLACE[key],words);if(error)return error;
    if(key==='firebox'&&!Object.keys(r[key]).length)delete r[key];
  }
  if(mantelStyle==='full')r.mantel.style='full';
  if(r.model===null)delete r.model;
  if('model' in r&&(typeof r.model!=='string'||!r.model||r.model.length>200))return 'Choose a Library model for the firebox.';
  if('fire' in r){
    const f=r.fire;
    if(!object(f)||Object.keys(f).some(k=>!['on','switch'].includes(k)))return 'Choose a fire switch or turn the fire on or off.';
    if(f.switch!=null&&(typeof f.switch!=='string'||!/^([a-z_]+)\.[a-z0-9_]{1,200}$/.test(f.switch)||!PORCH_FIREPLACE.fireDomains.includes(f.switch.split('.')[0])))return 'Choose a switch, light, input boolean or fan for the fire.';
    if(f.switch==null)delete f.switch;
    if('on' in f&&typeof f.on!=='boolean')return 'Turn the fire on or off.';
    if(f.on===false)delete f.on;
    if(!Object.keys(f).length)delete r.fire;
  }
  if('materials' in r){
    const words='Choose null or a Library material for each fireplace material slot.';
    if(!object(r.materials)||Object.keys(r.materials).some(k=>!PORCH_FIREPLACE.slots.includes(k)))return words;
    const clean={};
    for(const [k,v] of Object.entries(r.materials)){
      if(v===null||object(v)&&!Object.keys(v).length)continue;
      if(!object(v)||Object.keys(v).some(k=>!['id','color','uv'].includes(k))
        ||'id' in v&&(typeof v.id!=='string'||!v.id)||'color' in v&&(typeof v.color!=='string'||!v.color.trim()))return words;
      clean[k]=structuredClone(v);
      if('uv' in v){const u=v.uv;
        if(!object(u)||Object.keys(u).sort().join(',')!=='rot,u,v'||!Number.isFinite(u.u)||u.u<0||u.u>1||!Number.isFinite(u.v)||u.v<0||u.v>1||![0,90,180,270].includes(u.rot))return words;
        clean[k].uv={u:u.u%1,v:u.v%1,rot:u.rot};
      }
    }
    if(Object.keys(clean).length)r.materials=clean;else delete r.materials;
  }
  for(const k of Object.keys(value))delete value[k];Object.assign(value,r);
  return null;
}

/** Every porch fireplace of a building, in porch and stored order. */
export function porchFireplaces(building) {
  return allPorches(building).flatMap(porch => (porch.fireplaces || []).map((piece, index) => ({
    kind: 'porch_fireplace', id: fireplaceRef(porch, index), porchId: porch.id, buildingId: building.id, index, piece, porch,
  })));
}

export function findPorchFireplace(building, ref) {
  return porchFireplaces(building).find(f => f.id === ref) || null;
}

/**
 * The fireplace record with defaults; out-of-range numbers clamp. `mantel` and
 * `hearth` are null when the record has none; `fire.switch` null = no switch.
 */
export function porchFireplace(fp) {
  const P = PORCH_FIREPLACE;
  return { ...fp,
    placement: P.placements.includes(fp?.placement) ? fp.placement : 'inset',
    width_ft: clampRange(fp?.width_ft, P.width_ft), depth_ft: clampRange(fp?.depth_ft, P.depth_ft),
    band_in: clampRange(fp?.band_in, P.band_in),
    surround_ft: clampRange(fp?.surround_ft, P.surround_ft),
    firebox: pick(fp?.firebox, P.firebox),
    mantel: fp?.mantel && typeof fp.mantel === 'object' ? {...pick(fp.mantel, P.mantel), style: P.mantelStyles.includes(fp.mantel.style) ? fp.mantel.style : 'shelf'} : null,
    hearth: fp?.hearth && typeof fp.hearth === 'object' ? pick(fp.hearth, P.hearth) : null,
    model: typeof fp?.model === 'string' && fp.model ? fp.model : null,
    fire: { switch: typeof fp?.fire?.switch === 'string' && fp.fire.switch ? fp.fire.switch : null, on: fp?.fire?.on === true },
    materials: { surround: null, upper: null, outside: null, mantel: null, hearth: null, ...(fp?.materials || {}) } };
}

/**
 * The fireplace on its side. `a` is its start on the side line, `axis` runs
 * along the side, `out` points away from the porch, `length` the clamped
 * width. `inward` = -out. `face` is the centre of the firebox face on the
 * floor line: inset = side line moved `depth` inward, bump-out = the side line.
 * `footprint` is the body's plan rectangle (4 points, side line first).
 * `firebox` is clamped to the body: width <= length - 2 margins, height <=
 * surround - margin, depth <= body depth - backFt; it recesses from `face`
 * towards `out`.
 * Null when the fireplace is lost (no open side within attachFt).
 */
export function porchFireplaceFrame(building, room, fp) {
  const side = stairSide(building, room, fp);
  if (!side) return null;
  const d = porchFireplace(fp), P = PORCH_FIREPLACE;
  const length = Math.min(side.span[1] - side.span[0], d.width_ft);
  const start = Math.max(side.span[0], Math.min(side.span[1] - length, side.along - length / 2));
  const a = [side.a[0] + side.axis[0] * start, side.a[1] + side.axis[1] * start];
  const b = [a[0] + side.axis[0] * length, a[1] + side.axis[1] * length];
  const inward = [-side.out[0] + 0, -side.out[1] + 0], depth = d.depth_ft;
  const sign = d.placement === 'inset' ? 1 : -1;
  const shift = p => [p[0] + inward[0] * depth * sign, p[1] + inward[1] * depth * sign];
  const mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const firebox = { width_ft: Math.max(0, Math.min(d.firebox.width_in / 12, length - 2 * P.fireboxMarginFt)),
    height_ft: Math.max(0, Math.min(d.firebox.height_in / 12, d.surround_ft - P.fireboxMarginFt)),
    depth_ft: Math.min(P.fireboxDepthFt, depth - P.backFt) };
  return { edge: side.edge, a, axis: side.axis, out: side.out, inward, length, start, span: side.span,
    placement: d.placement, depth_ft: depth,
    face: d.placement === 'inset' ? shift(mid) : mid,
    footprint: [a, b, shift(b), shift(a)],
    firebox };
}

/** Intervals [start, end] the porch's fireplaces take on each side, by edge. */
export function fireplaceGaps(building, room, porch) {
  const gaps = new Map();
  for (const fp of porch?.fireplaces || []) {
    const frame = porchFireplaceFrame(building, room, fp);
    if (!frame) continue;
    if (!gaps.has(frame.edge)) gaps.set(frame.edge, []);
    gaps.get(frame.edge).push([frame.start, frame.start + frame.length]);
  }
  return gaps;
}

/**
 * A fireplace overlaps another fireplace, a door or stairs on the same side;
 * touching ends do not. Doors and stair ops call this too.
 */
export function porchFireplaceOverlapError(building, room, porch) {
  const fires = (porch?.fireplaces || []).map(f => porchFireplaceFrame(building, room, f)).filter(Boolean);
  const others = [...(porch?.doors || []).map(d => porchDoorFrame(building, room, d)),
    ...(porch?.stairs || []).map(s => porchStairFrame(building, room, s))].filter(Boolean);
  const hit = (f, o) => o.edge === f.edge && overlaps([f.start, f.start + f.length], [o.start, o.start + o.length]);
  if (fires.some((f, i) => fires.slice(0, i).some(o => hit(f, o)))) return 'Those fireplaces overlap each other on this porch.';
  if (fires.some(f => others.some(o => hit(f, o)))) return 'A fireplace cannot overlap a door or stairs on this porch.';
  return null;
}

/**
 * Whether the fire burns. A linked switch decides (stale, unavailable,
 * unknown or missing = off); with no switch, the record's own `fire.on`.
 */
export function fireplaceLit(fp, states = {}, stale = false) {
  const fire = porchFireplace(fp).fire;
  if (!fire.switch) return fire.on;
  const row = states?.[fire.switch];
  if (stale || !row || row.stale || row.reachable === false) return false;
  return row.state === 'on';
}

export const BUMP_OUT_TOO_DEEP_ERROR = 'The bump-out is too deep for the porch eave height; make it shallower.';

/**
 * Resolve a bump-out shed roof's slope so its low-edge underside stays at or
 * above `framingBottom`. Keeps `porchPitch` when it clears; otherwise uses the
 * steepest pitch down to 1:12 that clears. If even 1:12 cannot clear, keeps
 * 1:12 and returns BUMP_OUT_TOO_DEEP_ERROR.
 */
export function bumpOutShedPitch(zHighTop, thick, framingBottom, run, porchPitch) {
  const minSlope = 1 / 12;
  const rawSlope = porchPitch / 12;
  const availDrop = (zHighTop - thick) - framingBottom;
  if (!(run > 1e-6)) {
    return { slope: rawSlope, flattened: false, error: availDrop >= -1e-9 ? null : BUMP_OUT_TOO_DEEP_ERROR };
  }
  if (availDrop >= rawSlope * run - 1e-9) {
    return { slope: rawSlope, flattened: false, error: null };
  }
  if (availDrop >= minSlope * run - 1e-9) {
    return { slope: Math.max(minSlope, availDrop / run), flattened: true, error: null };
  }
  return { slope: minSlope, flattened: true, error: BUMP_OUT_TOO_DEEP_ERROR };
}

/**
 * The built-in firebox's fire row in building-local feet, z above the porch
 * floor: { from, to } on the log line, centred in the firebox, the row
 * clamped to the firebox width less 6 in.
 */
export function builtInFireRow(frame, fp) {
  const d = porchFireplace(fp), P = PORCH_FIREPLACE;
  const half = Math.max(0, Math.min(P.fireRowFt, frame.firebox.width_ft - .5)) / 2;
  const back = frame.firebox.depth_ft / 2, z = (d.hearth?.raise_in || 0) / 12 + P.logLineFt;
  const c = [frame.face[0] + frame.inward[0] * -back, frame.face[1] + frame.inward[1] * -back];
  return { from: [c[0] - frame.axis[0] * half, c[1] - frame.axis[1] * half, z],
    to: [c[0] + frame.axis[0] * half, c[1] + frame.axis[1] * half, z] };
}


/** Centre of the longest free open gap, shared with server default_at. */
export function defaultFireplaceAt(building, room, porch, width=6, edge=null) {
  const open=sideHandleEdges(building,room), sides=edge==null?open:[edge];
  if(sides.some(e=>!Number.isInteger(e)||!open.includes(e))) return null;
  const frames=[...(porch.fireplaces||[]).map(x=>porchFireplaceFrame(building,room,x)),
    ...(porch.doors||[]).map(x=>porchDoorFrame(building,room,x)),
    ...(porch.stairs||[]).map(x=>porchStairFrame(building,room,x))].filter(Boolean);
  let best=null;
  for(const e of sides) {
    const side=roomSide(room,e), intervals=frames.filter(f=>f.edge===e).map(f=>[f.start,f.start+f.length]).sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
    for(const [lo,hi] of openSpans(building,room,e)) {
      let cursor=lo;
      for(const [start,end] of [...intervals,[hi,hi]]) {
        const gap=Math.min(start,hi)-cursor;
        if(gap>=3-EPS && (!best||gap>best.gap)) best={gap,side,along:(cursor+Math.min(start,hi))/2};
        cursor=Math.max(cursor,end);
      }
    }
  }
  return best?{at:best.side.a.map((v,i)=>v+best.side.axis[i]*best.along),width_ft:Math.max(3,Math.min(width,best.gap))}:null;
}

export function fireplaceHandleChange(side, fireplace, kind, delta, free=false, end=1, exact=null) {
  const change=stairHandleChange(side,{...fireplace,width_ft:porchFireplace(fireplace).width_ft},kind.replace('porch_fireplace_','porch_stair_'),delta,free,end,exact);
  if('width_ft' in change)change.width_ft=Math.max(3,Math.min(12,change.width_ft));
  return change;
}
