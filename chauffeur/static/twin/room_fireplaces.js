// Wall-hosted room fireplaces; mirrors services/twin_room_fireplaces.py.
// Pure building-local feet, shared by the editor, geometry and fire fixtures.
import { PORCH_FIREPLACE as P, porchFireplace } from './porch_fireplaces.js';

export const CHOOSE_WALL = 'Choose a wall for the fireplace.';
export const NO_ROOM = 'Put the fireplace on a wall inside a room.';
export const OUTSIDE_WALL = 'A flush fireplace needs an outside wall; use Breast on inside walls.';
export const DOES_NOT_FIT = 'The fireplace does not fit on this wall.';
export const OPENING = 'The fireplace overlaps a door or window.';
export const OTHER_FIREPLACE = 'The fireplace overlaps another fireplace.';
export const OPS = ['add_fireplace', 'update_fireplace', 'delete_fireplace'];
export const FIELDS = ['host','at','placement','width_ft','depth_ft','surround_ft','firebox','mantel','hearth','model','fire','materials'];
const EPS = 1e-6;
const object = v => v !== null && typeof v === 'object' && !Array.isArray(v);
const lost = v => ['ghost','proposal'].includes(v?.state);
const distance = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1]);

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
  const r=structuredClone(value);
  if(r.placement==='breast')delete r.placement;
  const rangeError=(v,ranges,words)=>{
    if(!object(v)||Object.keys(v).some(k=>!Object.hasOwn(ranges,k)))return words;
    for(const [k,range] of Object.entries(ranges))if(k in v){
      if(!Number.isFinite(v[k])||v[k]<range.min||v[k]>range.max)return `${words.slice(0,-1)}: ${k.replaceAll('_',' ')} from ${range.min} to ${range.max}.`;
      if(v[k]===range.fallback)delete v[k];
    }
    return null;
  };
  for(const [k,label] of [['width_ft','width'],['depth_ft','depth'],['surround_ft','surround height']])if(k in r){
    const range=P[k];
    if(!Number.isFinite(r[k])||r[k]<range.min||r[k]>range.max)return `Choose a fireplace ${label} from ${range.min} to ${range.max} ft.`;
    if(r[k]===range.fallback)delete r[k];
  }
  for(const [key,words] of [['firebox','Choose a valid firebox size.'],['mantel','Choose a valid mantel.'],['hearth','Choose a valid hearth.']])if(key in r){
    if(r[key]===null&&key!=='firebox'){delete r[key];continue;}
    const error=rangeError(r[key],P[key],words);if(error)return error;
    if(key==='firebox'&&!Object.keys(r[key]).length)delete r[key];
  }
  if(r.model===null)delete r.model;
  if('model' in r&&(typeof r.model!=='string'||!r.model||r.model.length>200))return 'Choose a Library model for the firebox.';
  if('fire' in r){
    const f=r.fire;
    if(!object(f)||Object.keys(f).some(k=>!['on','switch'].includes(k)))return 'Choose a fire switch or turn the fire on or off.';
    if(f.switch!=null&&(typeof f.switch!=='string'||!/^([a-z_]+)\.[a-z0-9_]{1,200}$/.test(f.switch)||!P.fireDomains.includes(f.switch.split('.')[0])))return 'Choose a switch, light, input boolean or fan for the fire.';
    if(f.switch==null)delete f.switch;
    if('on' in f&&typeof f.on!=='boolean')return 'Turn the fire on or off.';
    if(f.on===false)delete f.on;
    if(!Object.keys(f).length)delete r.fire;
  }
  if('materials' in r){
    const words='Choose null or a Library material for each fireplace material slot.';
    if(!object(r.materials)||Object.keys(r.materials).some(k=>!P.slots.includes(k)))return words;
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

function line(building,wall){
  if(wall.joints?.length===2){const points=new Map((building.joints||[]).map(j=>[j.id,j.at]));if(wall.joints.every(j=>points.has(j)))return wall.joints.map(j=>points.get(j));}
  return [wall.from,wall.to];
}
function contains(polygon,p){
  let hit=false;
  for(let i=0;i<polygon.length;i++){
    const a=polygon[i],b=polygon[(i+1)%polygon.length];
    if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<a[0]+(p[1]-a[1])*(b[0]-a[0])/(b[1]-a[1]))hit=!hit;
  }
  return polygon.length>=3&&hit;
}

export function roomFireplaceFrame(building,fp){
  const host=fp.host||{},wall=(building.walls||[]).find(w=>w.id===host.wall&&!lost(w)&&w.kind!=='separator');
  if(!wall||!['left','right'].includes(host.side)||!Number.isFinite(fp.at))return null;
  const [a,b]=line(building,wall);if(!a||!b)return null;
  const length=distance(a,b);if(length<=EPS)return null;
  const along=a.map((v,i)=>(b[i]-v)/length),normal=[-along[1],along[0]],sign=host.side==='left'?1:-1;
  const inward=normal.map(v=>v*sign+0),thickness=wall.thickness||0;
  let offset=0;
  if(wall.exterior&&!wall.footprint&&!wall.joints){
    const mid=a.map((v,i)=>(v+b[i])/2);
    let polys=(building.levels||[]).filter(l=>l.id===wall.level&&l.outline?.length).map(l=>l.outline);
    if(!polys.length)polys=(building.rooms||[]).filter(r=>r.level===wall.level&&!lost(r)).map(r=>r.polygon||[]);
    const positiveOut=!polys.some(p=>contains(p,mid.map((v,i)=>v-normal[i]*.1)));
    offset=(positiveOut?1:-1)*thickness/2;
  }
  const face=a.map((v,i)=>v+along[i]*fp.at+normal[i]*(offset+sign*thickness/2));
  const probe=face.map((v,i)=>v+inward[i]*.25);
  const room=(building.rooms||[]).find(r=>r.level===wall.level&&!lost(r)&&contains(r.polygon||[],probe))||null;
  const level=(building.levels||[]).find(l=>l.id===wall.level)||null;
  const clear=point=>Math.max(0,...(building.walls||[]).filter(w=>w!==wall&&w.level===wall.level&&!lost(w)&&w.kind!=='separator').map(w=>{
    const [c,d]=line(building,w);
    if(!c||!d||Math.min(distance(point,c),distance(point,d))>EPS)return 0;
    const length=distance(c,d);
    if(length<=EPS||Math.abs(along[0]*(d[1]-c[1])-along[1]*(d[0]-c[0]))/length<=1e-4)return 0;
    return (w.thickness||0)/2;
  }));
  const parsed=roomFireplace(fp);
  return {wall,room,level,a:[...a],b:[...b],along,inward,face,length,depth_ft:parsed.placement==='breast'?parsed.depth_ft:0,
    floor:(level?.elevation||0)+(room?.floor_offset_ft||0),exterior:wall.exterior||false,placement:parsed.placement,start:clear(a),end:length-clear(b)};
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
