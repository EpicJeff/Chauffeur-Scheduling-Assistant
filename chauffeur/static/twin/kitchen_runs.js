// Kitchen runs; keep services/twin_runs.py in step with this file.
import { wallFaceFrame, wallFaceLine } from './wall_face.js';
import { recordError as fireplaceRecordError } from './room_fireplaces.js';
import { porchFireplace } from './porch_fireplaces.js';

export const OPS=['add_run','update_run','delete_run'];
export const FIELDS=['kind','host','at','elements','style','uppers','corners','materials'];
export const STYLE_OPTIONS={door:['slab','shaker','raised','glass'],hardware:['bar','knob','cup','none']};
export const STYLE_DEFAULTS={door:'shaker',hardware:'bar',toe_kick:true,crown:false};
export const UPPERS={bottom_in:[48,60,54],height_in:[12,48,36]};
export const SIZES={counter_top_in:36,counter_thickness_in:1.5,base_depth_in:24,counter_depth_in:25.5,
  upper_depth_in:12,tall_depth_in:24,toe_kick_height_in:4,toe_kick_depth_in:3,crown_in:3,
  fridge_height_in:70,fridge_depth_in:30,minimum_upper_width_in:9};
export const SLOTS=['box','doors','counter','backsplash','hardware','appliance'];
export const ELEMENT_TYPES={};
for(const [type,name,width,variants] of [
  ['base','Base',[9,48,18],['doors','drawers']],['sink','Sink',[24,48,36],[]],
  ['dishwasher','Dishwasher',[18,24,24],[]],['range','Range',[24,48,30],[]],
  ['cooktop','Cooktop',[24,48,36],[]],['oven_tower','Oven tower',[27,33,30],['oven_micro','double_oven']],
  ['fridge','Fridge',[24,48,36],['bare','panel']],['pantry','Pantry',[12,36,24],[]],['filler','Filler',[1,6,3],[]]]){
  const hood=['range','cooktop'].includes(type),tall=['oven_tower','pantry'].includes(type);
  ELEMENT_TYPES[type]={name,width_in:width,variants,upper:hood?'hood':tall?'none':'cabinet',
    uppers:tall?['none']:['cabinet','glass','shelf','none',...(hood?['hood']:[])],model:['dishwasher','range','oven_tower','fridge'].includes(type)};
}
const EPS=1e-6, object=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);
const lost=r=>['ghost','proposal'].includes(r.state);
export const CHOOSE_WALL='Choose a wall for the kitchen run.';
export const NO_ROOM='Put the kitchen run on a wall inside a room.';

export function kitchenRun(run){
  const r=structuredClone(run);
  r.kind??='kitchen';r.style={...STYLE_DEFAULTS,...r.style};
  r.uppers={...Object.fromEntries(Object.entries(UPPERS).map(([k,v])=>[k,v[2]])),...r.uppers};
  r.corners={start:'blind',end:'blind',...r.corners};r.materials??={};
  for(const e of r.elements||[]){const s=ELEMENT_TYPES[e.type];e.width_in??=s.width_in[2];if(s.variants.length)e.variant??=s.variants[0];e.upper??={type:s.upper};}
  return r;
}

export function recordError(value){
  if(!object(value)||Object.keys(value).some(k=>![...FIELDS,'id'].includes(k)))return 'Choose valid kitchen run settings.';
  const h=value.host;
  if(!object(h)||Object.keys(h).sort().join(',')!=='side,wall'||typeof h.wall!=='string'||!['left','right'].includes(h.side))return 'Choose a wall and side for the kitchen run.';
  if(!Number.isFinite(value.at))return 'Choose a finite kitchen run position.';
  if('id' in value&&(typeof value.id!=='string'||!/^run:[0-9]+$/.test(value.id)))return 'Choose a kitchen run id like run:0.';
  if('kind' in value&&value.kind!=='kitchen')return 'Choose kitchen for the run kind.';
  if(!Array.isArray(value.elements)||value.elements.length<1)return 'Choose at least 1 kitchen run element.';
  const r=structuredClone(value);r.kind='kitchen';
  for(const e of r.elements){
    if(!object(e)||Object.keys(e).some(k=>!['type','width_in','variant','upper','model'].includes(k))||typeof e.type!=='string'||!Object.hasOwn(ELEMENT_TYPES,e.type))return 'Choose a valid kitchen run element.';
    const s=ELEMENT_TYPES[e.type],name=s.name;
    if('width_in' in e){const [lo,hi,d]=s.width_in;if(!Number.isFinite(e.width_in)||e.width_in<lo||e.width_in>hi)return `Choose a ${name} width from ${lo} to ${hi} in.`;if(e.width_in===d)delete e.width_in;}
    if('variant' in e){if(!s.variants.includes(e.variant))return `Choose a valid ${name} variant.`;if(e.variant===s.variants[0])delete e.variant;}
    if('upper' in e){if(!object(e.upper)||Object.keys(e.upper).join(',')!=='type'||!s.uppers.includes(e.upper.type))return `Choose a valid upper for ${name}.`;if(e.upper.type===s.upper)delete e.upper;}
    if('model' in e){if(!s.model)return 'Choose a Library model only for an appliance.';if(e.model===null)delete e.model;else if(typeof e.model!=='string'||!e.model||e.model.length>200)return 'Choose a Library model for the appliance.';}
  }
  if('style' in r){
    if(!object(r.style)||Object.keys(r.style).some(k=>!Object.hasOwn(STYLE_DEFAULTS,k)))return 'Choose valid kitchen run style settings.';
    for(const [k,v] of Object.entries(r.style)){if(k in STYLE_OPTIONS?!STYLE_OPTIONS[k].includes(v):typeof v!=='boolean')return 'Choose valid kitchen run style settings.';if(v===STYLE_DEFAULTS[k])delete r.style[k];}
    if(!Object.keys(r.style).length)delete r.style;
  }
  if('uppers' in r){
    if(!object(r.uppers)||Object.keys(r.uppers).some(k=>!Object.hasOwn(UPPERS,k)))return 'Choose valid kitchen run upper settings.';
    for(const [k,v] of Object.entries(r.uppers)){const [lo,hi,d]=UPPERS[k];if(!Number.isFinite(v)||v<lo||v>hi)return `Choose an upper ${k==='bottom_in'?'bottom height':'height'} from ${lo} to ${hi} in.`;if(v===d)delete r.uppers[k];}
    if(!Object.keys(r.uppers).length)delete r.uppers;
  }
  if('corners' in r){
    if(!object(r.corners)||Object.entries(r.corners).some(([k,v])=>!['start','end'].includes(k)||!['blind','lazy_susan'].includes(v)))return 'Choose blind or lazy_susan for each run corner.';
    r.corners=Object.fromEntries(Object.entries(r.corners).filter(([,v])=>v!=='blind'));if(!Object.keys(r.corners).length)delete r.corners;
  }
  if('materials' in r){
    const words='Choose null or a Library material for each kitchen run material slot.';
    if(!object(r.materials)||Object.keys(r.materials).some(k=>!SLOTS.includes(k)))return words;
    const clean={};
    for(const [k,v] of Object.entries(r.materials)){
      const f={host:{wall:'wall',side:'left'},at:0,materials:{surround:v}};
      if(fireplaceRecordError(f))return words;if(f.materials?.surround)clean[k]=f.materials.surround;
    }
    if(Object.keys(clean).length)r.materials=clean;else delete r.materials;
  }
  for(const k of Object.keys(value))delete value[k];Object.assign(value,r);return null;
}

export function runFrame(building,run){
  const value=Object.fromEntries(Object.entries(run).filter(([k])=>[...FIELDS,'id'].includes(k)));
  if(recordError(value))return null;
  const p=kitchenRun(value),f=wallFaceFrame(building,value.host,value.at);if(!f)return null;
  const line=wallFaceLine(building,value.host);
  const width=p.elements.reduce((n,e)=>n+e.width_in,0)/12,direction=value.host.side==='left'?-1:1;
  const at=Math.max(line.start+EPS,Math.min(line.end-EPS,value.at+direction*width/2)),probe=wallFaceFrame(building,value.host,at);
  if(probe?.room){f.room=probe.room;f.floor=probe.floor;}
  let cursor=value.at;
  const elements=p.elements.map((e,index)=>{const end=cursor+direction*e.width_in/12,s={index,type:e.type,lo_ft:Math.min(cursor,end),hi_ft:Math.max(cursor,end)};cursor=end;return s;});
  return {...f,line,width_ft:width,left_ft:Math.min(value.at,cursor),right_ft:Math.max(value.at,cursor),elements};
}
export function runError(building,run){
  const value=Object.fromEntries(Object.entries(run).filter(([k])=>[...FIELDS,'id'].includes(k))),error=recordError(value);if(error)return error;
  const f=runFrame(building,run);return !f?CHOOSE_WALL:!f.room?NO_ROOM:null;
}
export function runSlideAt(run,frame,at){
  const left=run.host.side==='left',lo=frame.line.start+(left?frame.width_ft:0),hi=frame.line.end-(left?0:frame.width_ft);
  return Math.max(Math.min(lo,hi),Math.min(Math.max(lo,hi),at));
}
const name=e=>e.type==='base'&&e.variant==='drawers'?'Drawers':ELEMENT_TYPES[e.type].name;
// All consumers, including drawing, map intervals through the same face line.
export function lineSpan(line,wall,lo,hi,side=null){
  const e=line.walls.find(e=>e.wall===wall&&(side===null||e.side===side));if(!e)return null;
  const sign=e.reversed?-1:1,a=e.offset_ft+sign*lo,b=e.offset_ft+sign*hi;return [Math.min(a,b),Math.max(a,b)];
}
export const hostSpan=(line,r,lo,hi)=>object(r.host)&&['left','right'].includes(r.host.side)?lineSpan(line,r.host.wall,lo,hi,r.host.side):null;
function lineEnds(building,f){
  return [f.line.a_point,f.line.b_point];
}
const overlap=(a,b,c,d)=>Math.max(0,Math.min(b,d)-Math.max(a,c));
const upperBottom=(p,e)=>e.type==='fridge'&&e.variant==='bare'?SIZES.fridge_height_in:p.uppers.bottom_in;

export function runUpperCuts(building,run){
  const f=runFrame(building,run);if(!f)return [];
  const p=kitchenRun(run),out=[];
  for(const s of f.elements){
    const e=p.elements[s.index];if(e.upper.type==='none')continue;
    let intervals=[[s.lo_ft,s.hi_ft]];
    for(const o of building.openings||[]){
      if(lost(o)||o.kind!=='window'||!['at','width','head'].every(k=>Number.isFinite(o[k]))||o.head*12<=(f.floor-(f.level?.elevation||0))*12+upperBottom(p,e))continue;
      const span=lineSpan(f.line,o.wall,o.at-o.width/2,o.at+o.width/2);if(!span)continue;
      const [lo,hi]=span;
      intervals=intervals.flatMap(([a,b])=>hi<=a+EPS||lo>=b-EPS?[[a,b]]:
        [[a,Math.min(b,lo)],[Math.max(a,hi),b]].filter(([a,b])=>b-a>=SIZES.minimum_upper_width_in/12-EPS));
    }
    for(const [a,b] of intervals)out.push({element:s.index,lo_ft:a,hi_ft:b});
  }
  return out;
}
export function runUpperMessages(building,run){
  const f=runFrame(building,run);if(!f)return [];
  const cuts=runUpperCuts(building,run),p=kitchenRun(run);
  return f.elements.filter(s=>p.elements[s.index].upper.type!=='none'&&cuts.filter(c=>c.element===s.index).reduce((v,c)=>v+c.hi_ft-c.lo_ft,0)<s.hi_ft-s.lo_ft-EPS).map(s=>`Upper over the ${name(p.elements[s.index]).toLowerCase()} stops at the window`);
}
const ends=(r,f)=>({start:r.at,end:r.at+(r.host.side==='left'?-1:1)*f.width_ft});
export const canOwnCorner=e=>e?.type==='base'&&e.width_in>=36;
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1],cross=(a,b)=>a[0]*b[1]-a[1]*b[0];
export function runCorners(building){
  const frames=(building.runs||[]).filter(r=>!lost(r)&&typeof r.id==='string'&&/^run:[0-9]+$/.test(r.id)).map(r=>[r,runFrame(building,r)]).filter(([,f])=>f?.room).sort(([a],[b])=>Number(a.id.split(':')[1])-Number(b.id.split(':')[1])),out=[];
  for(let i=0;i<frames.length;i++)for(const [other,g] of frames.slice(i+1)){
    const [owner,f]=frames[i];
    if(f.wall.id===g.wall.id||f.room.id!==g.room.id||f.wall.level!==g.wall.level||Math.abs(cross(f.along,g.along))<1e-4)continue;
    const d=g.face.map((v,j)=>v-f.face[j]),t=cross(d,g.along)/cross(f.along,g.along),corner=f.face.map((v,j)=>v+t*f.along[j]);
    const u=dot(corner.map((v,j)=>v-g.face[j]),g.along),af=owner.at+t,ag=other.at+u;
    const [distance,fi,gi]=lineEnds(building,f).flatMap((p,fi)=>lineEnds(building,g).map((q,gi)=>[Math.hypot(p[0]-q[0],p[1]-q[1]),fi,gi])).sort((a,b)=>a[0]-b[0])[0];
    if(distance>EPS)continue;
    const interiorF=f.along.map(v=>v*(fi===0?1:-1)),interiorG=g.along.map(v=>v*(gi===0?1:-1));
    if(dot(f.inward,interiorG)<=EPS||dot(g.inward,interiorF)<=EPS)continue;
    const [ef,of]=Object.entries(ends(owner,f)).sort((a,b)=>Math.abs(a[1]-af)-Math.abs(b[1]-af))[0],
      [eg,og]=Object.entries(ends(other,g)).sort((a,b)=>Math.abs(a[1]-ag)-Math.abs(b[1]-ag))[0],
      roomward=(og-ag)*(dot(f.inward,g.along)>0?1:-1);
    if(Math.abs(of-af)>1/12+EPS||roomward<-1/12-EPS||roomward>SIZES.base_depth_in/12+1/12+EPS)continue;
    let style=kitchenRun(owner).corners[ef];if(style==='lazy_susan'&&Math.min(f.width_ft,g.width_ft)<3-EPS)style='blind';
    out.push({owner:owner.id,owner_end:ef,other:other.id,other_end:eg,corner,style});
  }
  return out;
}
export function runFit(building,run,corners=null){
  const f=runFrame(building,run);if(!f?.room)return [];
  const p=kitchenRun(run),issues=[],cornerSpans=[];
  corners??=runCorners(building);
  const cornerOwners=new Set(corners.filter(c=>c.other===run.id).map(c=>c.owner));
  const otherFrames=(building.runs||[]).filter(r=>!lost(r)&&r.id!==run.id&&(cornerOwners.has(r.id)||hostSpan(f.line,r,0,0))).map(r=>[r,runFrame(building,r)]);
  const runSpans=otherFrames.flatMap(([r,g])=>{const span=g&&hostSpan(f.line,r,g.left_ft,g.right_ft);return span?[span]:[];});
  const openingSpans=[];
  for(const o of building.openings||[]){
    if(lost(o)||!['at','width'].every(k=>Number.isFinite(o[k]))||o.kind==='window'&&!Number.isFinite(o.sill))continue;
    const span=lineSpan(f.line,o.wall,o.at-o.width/2,o.at+o.width/2);if(span)openingSpans.push([o,span]);
  }
  const fireplaceSpans=[];
  for(const other of building.fireplaces||[]){
    if(lost(other)||!Number.isFinite(other.at))continue;
    const half=porchFireplace(other).width_ft/2,span=hostSpan(f.line,other,other.at-half,other.at+half);if(span)fireplaceSpans.push(span);
  }
  for(const pair of corners){
    if(pair.owner===run.id){
      const element=pair.owner_end==='start'?0:p.elements.length-1;
      if(!canOwnCorner(p.elements[element]))issues.push({element,kind:'corner',overrun_in:0,message:`${name(p.elements[element])} can't turn the corner; end the run with a base cabinet 36 in or wider.`});
    }
    if(pair.other!==run.id)continue;
    const [owner,ownerFrame]=otherFrames.find(([r])=>r.id===pair.owner)||[];if(!ownerFrame?.room)continue;
    const elements=kitchenRun(owner).elements;
    if(!canOwnCorner(elements[pair.owner_end==='start'?0:elements.length-1]))continue;
    const at=run.at+dot(pair.corner.map((v,j)=>v-f.face[j]),f.along),toward=(dot(ownerFrame.inward,f.along)>0?1:-1)*SIZES.base_depth_in/12;
    cornerSpans.push([Math.min(at,at+toward),Math.max(at,at+toward)]);
  }
  const add=(element,kind,inches,words)=>{if(inches<.05)return;inches=Math.round(inches*10)/10;issues.push({element,kind,overrun_in:inches,message:`${name(p.elements[element])} ${words.replace('{inches}',String(inches))}`});};
  let ceiling=f.room.flat_ceiling!==false?f.room.ceiling:null;if(!Number.isFinite(ceiling))ceiling=f.level?.ceiling;
  const ceilingIn=Number.isFinite(ceiling)?((f.level?.elevation||0)+ceiling-f.floor)*12:null;
  for(const s of f.elements){
    const i=s.index,e=p.elements[i],lo=s.lo_ft,hi=s.hi_ft;
    add(i,'wall_end',Math.max(f.line.start-lo,hi-f.line.end,0)*12,'runs {inches} in past the wall end.');
    const tall=['oven_tower','pantry'].includes(e.type)||e.type==='fridge'&&e.variant==='panel',base=!['oven_tower','pantry','fridge'].includes(e.type);
    let top=tall||e.upper.type!=='none'?p.uppers.bottom_in+p.uppers.height_in:e.type==='fridge'?SIZES.fridge_height_in:SIZES.counter_top_in+SIZES.counter_thickness_in;
    if(p.style.crown&&(tall||e.upper.type!=='none'))top+=SIZES.crown_in;
    if(e.type==='fridge'&&e.variant==='bare')top=Math.max(top,SIZES.fridge_height_in);
    for(const [o,span] of openingSpans){
      const hit=overlap(lo,hi,...span);if(hit<=EPS)continue;
      if(o.kind!=='window')add(i,'door',hit*12,'overlaps a door by {inches} in.');
      else if(o.kind==='window'&&base)add(i,'sill',SIZES.counter_top_in+SIZES.counter_thickness_in+(f.floor-(f.level?.elevation||0))*12-o.sill*12,'needs a window sill {inches} in higher.');
    }
    if(ceilingIn!==null)add(i,'ceiling',top-ceilingIn,'passes the ceiling by {inches} in.');
    for(const span of fireplaceSpans)add(i,'fireplace',overlap(lo,hi,...span)*12,'overlaps a fireplace by {inches} in.');
    for(const span of runSpans)add(i,'run',overlap(lo,hi,...span)*12,'overlaps another run by {inches} in.');
    for(const [a,b] of cornerSpans)add(i,'corner',overlap(lo,hi,a,b)*12,'overlaps the corner cabinet by {inches} in.');
  }
  return issues;
}
function freeSpans(building,wall,side){
  const f=wallFaceLine(building,{wall,side});if(!f)return [];
  const blocked=[];
  for(const o of building.openings||[])if(!lost(o)&&o.kind!=='window'&&['at','width'].every(k=>Number.isFinite(o[k]))){const span=lineSpan(f,o.wall,o.at-o.width/2,o.at+o.width/2);if(span)blocked.push(span);}
  for(const o of building.fireplaces||[])if(!lost(o)&&Number.isFinite(o.at)){const half=porchFireplace(o).width_ft/2,span=hostSpan(f,o,o.at-half,o.at+half);if(span)blocked.push(span);}
  for(const o of building.runs||[])if(!lost(o)){const g=runFrame(building,o),span=g&&hostSpan(f,o,g.left_ft,g.right_ft);if(span)blocked.push(span);}
  let cursor=f.start;const spans=[];
  for(const [a,b] of [...blocked.sort((a,b)=>a[0]-b[0]||a[1]-b[1]),[f.end,f.end]]){const stop=Math.min(a,f.end);if(stop>cursor+EPS&&wallFaceFrame(building,{wall,side},(cursor+stop)/2).room)spans.push([cursor,stop]);cursor=Math.max(cursor,b);}
  return spans;
}
export function defaultRunAt(building,wall,side='left',width_ft=3){
  wall=object(wall)?wall.id:wall;
  const spans=freeSpans(building,wall,side).filter(([a,b])=>b-a>=width_ft-EPS);
  spans.sort((a,b)=>(b[1]-b[0])-(a[1]-a[0])||(side==='left'?b[1]-a[1]:a[0]-b[0]));
  return spans.length?spans[0][side==='left'?1:0]:null;
}
export function defaultRunElements(span_ft){return span_ft>=6.5-EPS?[{type:'sink',width_in:36},{type:'dishwasher',width_in:24},{type:'base',width_in:18,variant:'drawers'}]:[{type:'base',width_in:36}];}
export function nextId(building){const ids=new Set((building.runs||[]).map(r=>r.id));let n=0;while(ids.has(`run:${n}`))n++;return `run:${n}`;}
export function applyRunOperation(building,op){
  const records=building.runs||[],adding=op.op===OPS[0],index=records.findIndex(r=>r.id===op.run);
  if(!adding&&index<0)return 'That kitchen run is missing.';
  if(op.op===OPS[2])records.splice(index,1);
  else{
    if(!adding&&!FIELDS.some(k=>k in op))return 'Choose kitchen run settings to change.';
    const previous=adding?{}:records[index],r=Object.fromEntries(Object.entries(previous).filter(([k])=>[...FIELDS,'id'].includes(k)));
    for(const k of FIELDS)if(k in op)r[k]=structuredClone(op[k]);
    if(adding){
      r.id=op.id??nextId(building);r.host=structuredClone(op.host??{wall:op.wall,side:op.side??'left'});
      if(records.some(o=>o.id===r.id))return 'That kitchen run id is already in use.';
      if(!('elements' in r)){const spans=object(r.host)?freeSpans(building,r.host.wall,r.host.side):[];r.elements=defaultRunElements(Math.max(0,...spans.map(([a,b])=>b-a)));}
    }
    const defaulting=adding&&r.at==null;if(defaulting)r.at=0;
    let error=recordError(r);if(error)return error;
    if(defaulting){const width=kitchenRun(r).elements.reduce((n,e)=>n+e.width_in,0)/12;let at=defaultRunAt(building,r.host.wall,r.host.side,width);if(at===null){const f=wallFaceLine(building,r.host);at=f?(r.host.side==='left'?f.end:f.start):0;}r.at=at;}
    error=runError(building,r);if(error)return error;
    for(const [k,v] of Object.entries(previous))if(![...FIELDS,'id','state','why','ghost_by','normalize_why'].includes(k))r[k]=v;
    (r.src||={}).person=true;if(adding)records.push(r);else records[index]=r;
  }
  building.runs=records;return null;
}
export function normalizeRuns(building){
  for(const r of building.runs||[]){
    const value=Object.fromEntries(Object.entries(r).filter(([k])=>[...FIELDS,'id'].includes(k)));let error=recordError(value);
    if(!error){for(const k of FIELDS)delete r[k];Object.assign(r,value);error=runError(building,r);}
    if(error){if(r.state!=='ghost'||r.ghost_by==='normalize')Object.assign(r,{state:'ghost',ghost_by:'normalize',why:error,normalize_why:error});}
    else if(r.ghost_by==='normalize'){r.state='settled';delete r.ghost_by;if(r.why===r.normalize_why)delete r.why;delete r.normalize_why;}
  }
}
