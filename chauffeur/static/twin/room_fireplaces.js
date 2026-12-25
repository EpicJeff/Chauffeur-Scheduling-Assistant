import { LOOK_DEFAULTS } from './model_parts.js';
import { wallFaceFrame } from './wall_face.js';
// Wall-hosted room fireplaces; mirrors services/twin_room_fireplaces.py.
// Pure building-local feet, shared by the editor, geometry and fire fixtures.
import { PORCH_FIREPLACE as P, porchFireplace, recordError as porchRecordError } from './porch_fireplaces.js';

export const CHOOSE_WALL = 'Choose a wall for the fireplace.';
export const NO_ROOM = 'Put the fireplace on a wall inside a room.';
export const OUTSIDE_WALL = 'A flush fireplace needs an outside wall; use Breast on inside walls.';
export const DOES_NOT_FIT = 'The fireplace does not fit on this wall.';
export const OPENING = 'The fireplace overlaps a door or window.';
export const OTHER_FIREPLACE = 'The fireplace overlaps another fireplace.';
export const OPS = ['add_fireplace', 'update_fireplace', 'delete_fireplace'];
export const FIELDS = ['host','at','placement','width_ft','depth_ft','surround_ft','band_in','firebox','mantel','hearth','model','fire','materials',...Object.keys(LOOK_DEFAULTS)];
const EPS = 1e-6;
const object = v => v !== null && typeof v === 'object' && !Array.isArray(v);
const lost = v => ['ghost','proposal'].includes(v?.state);

export function roomFireplace(fp) {
  return {...porchFireplace(fp), placement:fp?.placement==='flush'?'flush':'breast'};
}

/** Canonicalize only a valid record. Refusals never partially change it. */
export function recordError(value) {
  if(!object(value)||Object.keys(value).some(k=>![...FIELDS,'id'].includes(k)))return 'Choose valid fireplace settings.';
  const host=value.host;
  if(!object(host)||Object.keys(host).sort().join(',')!=='side,wall'||typeof host.wall!=='string'||!['left','right'].includes(host.side))return CHOOSE_WALL;
  if(!Number.isFinite(value.at))return 'Choose a finite fireplace position.';
  if('id' in value&&(typeof value.id!=='string'||!/^fire:[0-9]+$/.test(value.id)))return 'Choose a fireplace id like fire:0.';
  if('placement' in value&&!['breast','flush'].includes(value.placement))return 'Choose breast or flush for the fireplace.';
  const shared=structuredClone(value);delete shared.host;delete shared.id;delete shared.placement;shared.at=[0,0];
  const error=porchRecordError(shared);if(error)return error;
  delete shared.at;
  const result=structuredClone(value);
  if(result.placement==='breast')delete result.placement;
  for(const k of Object.keys(result))if(!['host','at','id','placement'].includes(k)){
    if(k in shared)result[k]=shared[k];else delete result[k];
  }
  for(const k of Object.keys(value))delete value[k];Object.assign(value,result);return null;
}

export function roomFireplaceFrame(building,fp){
  const frame=wallFaceFrame(building,fp.host,fp.at,fp.placement==='flush');if(!frame)return null;
  delete frame.normal;
  const parsed=roomFireplace(fp);
  return {...frame,depth_ft:parsed.placement==='breast'?parsed.depth_ft:0,placement:parsed.placement};
}

function obstacles(building,fp,frame){
  const result=[];
  for(const o of building.openings||[])if(o.wall===frame.wall.id&&!lost(o)&&['at','width','sill'].every(k=>Number.isFinite(o[k]))&&(frame.placement==='flush'||o.sill<(frame.level?.ceiling||0)))result.push([o.at-o.width/2,o.at+o.width/2,OPENING]);
  for(const o of building.fireplaces||[]){
    if(o===fp||fp.id!=null&&o.id===fp.id||lost(o))continue;
    if(o.host?.wall===frame.wall.id&&(frame.placement==='flush'||roomFireplace(o).placement==='flush'||o.host.side===fp.host.side)&&Number.isFinite(o.at)){
      const half=roomFireplace(o).width_ft/2;result.push([o.at-half,o.at+half,OTHER_FIREPLACE]);
    }
  }
  return result;
}

export function roomFireplaceError(building,fp){
  const frame=roomFireplaceFrame(building,fp);if(!frame)return CHOOSE_WALL;
  if(!frame.room)return NO_ROOM;
  if(frame.placement==='flush'&&!frame.exterior)return OUTSIDE_WALL;
  const half=roomFireplace(fp).width_ft/2,lo=fp.at-half,hi=fp.at+half;
  if(lo<frame.start-EPS||hi>frame.end+EPS)return DOES_NOT_FIT;
  for(const [start,end,words] of obstacles(building,fp,frame))if(Math.min(end,hi)>Math.max(start,lo)+1e-9)return words;
  return null;
}

/** Adapt a validated host frame to the shared body/model/fire coordinate frame. */
export function roomFireplaceBodyFrame(building, fp) {
  const host = roomFireplaceFrame(building, fp);
  if (!host) return null;
  const parsed = roomFireplace(fp);
  const depth = host.placement === 'flush' ? (host.wall.thickness || 0) + 2 : host.depth_ft;
  return { ...host, axis: [-host.inward[1], host.inward[0]], out: host.inward.map(v => -v),
    face: host.face.map((v, i) => v + host.inward[i] * host.depth_ft), length: parsed.width_ft,
    firebox: { width_ft: Math.max(0, Math.min(parsed.firebox.width_in / 12, parsed.width_ft - 2 * P.fireboxMarginFt)),
      height_ft: Math.max(0, Math.min(parsed.firebox.height_in / 12, parsed.surround_ft - P.fireboxMarginFt)),
      depth_ft: Math.min(P.fireboxDepthFt, depth - P.backFt) } };
}

export function defaultRoomFireplaceAt(building,wall,side='left',width=P.width_ft.fallback,placement='breast'){
  const fp={host:{wall:object(wall)?wall.id:wall,side},at:0,width_ft:width,placement},frame=roomFireplaceFrame(building,fp);
  if(!frame)return null;
  const intervals=obstacles(building,fp,frame).map(([a,b])=>[a,b]).sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
  let cursor=frame.start,best=null;
  for(const [start,end] of [...intervals,[frame.end,frame.end]]){
    const stop=Math.min(start,frame.end),at=(cursor+stop)/2;
    if(stop-cursor>=width-EPS&&(!best||stop-cursor>best.gap)&&!roomFireplaceError(building,{...fp,at}))best={gap:stop-cursor,at};
    cursor=Math.max(cursor,end);
  }
  return best?.at??null;
}

export function nextId(building){
  const used=new Set((building.fireplaces||[]).map(f=>f.id));let n=0;while(used.has(`fire:${n}`))n++;return `fire:${n}`;
}

// One wall-local gesture contract for pointer, typed handles and keyboard moves.
// Refused previews remain at the last valid record, just like the server edit.
export function roomFireplaceHandleChange(building,fp,kind,delta,free=false,end=1,exact=null){
  const frame=roomFireplaceFrame(building,fp),parsed=roomFireplace(fp);
  if(!frame)return {};
  const snap=v=>free?v:Math.round(v*12)/12;
  let patch;
  if(kind.endsWith('_end')){
    const max=Math.min(12,2*Math.min(fp.at-frame.start,frame.end-fp.at));
    patch={width_ft:Math.max(3,Math.min(max,exact??snap(parsed.width_ft+2*delta*end)))};
  }else patch={at:Math.max(frame.start+parsed.width_ft/2,Math.min(frame.end-parsed.width_ft/2,fp.at+(exact??snap(delta))))};
  return roomFireplaceError(building,{...fp,...patch}) ? kind.endsWith('_end')?{width_ft:parsed.width_ft}:{at:fp.at} : patch;
}

export function normalizeRoomFireplaces(building){
  for(const record of building.fireplaces||[]){
    const value=Object.fromEntries(Object.entries(record).filter(([k])=>[...FIELDS,'id'].includes(k)));
    let error=recordError(value);
    if(!error){for(const k of FIELDS)delete record[k];Object.assign(record,value);error=roomFireplaceError(building,record);}
    if(error){
      if(record.state!=='ghost'||record.ghost_by==='normalize')Object.assign(record,{state:'ghost',ghost_by:'normalize',why:error,normalize_why:error});
    }else if(record.ghost_by==='normalize'){
      record.state='settled';delete record.ghost_by;
      if(record.why===record.normalize_why)delete record.why;
      delete record.normalize_why;
    }
  }
}
