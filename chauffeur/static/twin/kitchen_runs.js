// Kitchen runs; keep services/twin_runs.py in step with this file.
import { wallFaceFrame, wallFaceLine } from './wall_face.js';
import { recordError as fireplaceRecordError } from './room_fireplaces.js';
import { porchFireplace } from './porch_fireplaces.js';
import { planes } from './twin_roof.js';
import { roofPoint } from './roof_supports.js';

export const OPS=['add_run','update_run','delete_run'];
export const FIELDS=['kind','host','at','elements','style','uppers','corners','materials','fill','top'];
export const STYLE_OPTIONS={door:['slab','shaker','raised','glass'],hardware:['bar','knob','cup','none']};
export const STYLE_DEFAULTS={door:'shaker',hardware:'bar',toe_kick:true,crown:false};
export const UPPERS={bottom_in:[48,60,54],height_in:[12,48,36]};
export const SIZES={counter_top_in:36,counter_thickness_in:1.5,base_depth_in:24,counter_depth_in:25.5,
  upper_depth_in:12,tall_depth_in:24,toe_kick_height_in:4,toe_kick_depth_in:3,crown_in:3,
  fridge_height_in:70,fridge_depth_in:30,minimum_upper_width_in:9};
export const HOOK_RAIL_BAND_IN=[61.5,66.5];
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
export const BUILT_IN_SLOTS=['box','doors','top','back','seat','hardware','appliance'];
export const BUILT_IN_PRESETS=['bookcase_wall','fireplace_alcoves','mudroom_bench','laundry_wall','nook_bench','window_seat','desk','hook_rail'];
export const BUILT_IN_UPPERS=['cabinet','glass','shelf','stacked','panel','cubbies','lockers','hooks','none'];
export const BUILT_IN_TYPES={};
for(const [type,name,width,variants,depth,top,upper] of [
  ['cabinet','Cabinet',[9,48,24],['doors','drawers'],15,30,'cabinet'],
  ['shelves','Shelves',[12,48,30],[],12,30,'shelf'],['tall','Tall',[12,36,24],[],15,null,'none'],
  ['bookcase','Bookcase',[12,48,30],[],12,null,'none'],['desk','Desk',[30,72,42],[],24,30,'shelf'],
  ['seat','Seat',[24,96,48],['cubbies','drawers','doors','open'],18,18,'none'],
  ['media','Media',[36,96,60],['doors','open'],18,24,'panel'],
  ['laundry','Laundry',[27,66,60],['side_by_side','stacked'],30,40,'cabinet'],
  ['hook_rail','Hook rail',[12,96,36],[],1,0,'none'],['filler','Filler',[1,6,3],[],null,null,'none']]){
  BUILT_IN_TYPES[type]={name,width_in:width,variants,depth_in:depth,top_in:top,upper,
    uppers:['tall','bookcase','filler','hook_rail'].includes(type)?['none']:BUILT_IN_UPPERS,model:type==='laundry'};
}
const types=r=>r.kind==='built_in'?BUILT_IN_TYPES:ELEMENT_TYPES;
export const elementSpec=(r,e)=>r.kind==='built_in'&&e.type==='laundry'&&e.variant==='stacked'
  ?{...types(r)[e.type],upper:'none',uppers:['none'],top_in:80}:types(r)[e.type];
const spec=elementSpec;
const EPS=1e-6, object=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);
const lost=r=>['ghost','proposal'].includes(r.state);
export const CHOOSE_WALL='Choose a wall for the kitchen run.';
export const NO_ROOM='Put the kitchen run on a wall inside a room.';

export function kitchenRun(run){
  const r=structuredClone(run);
  r.kind??='kitchen';r.style={...STYLE_DEFAULTS,...r.style};
  if(r.kind==='built_in'){r.style.face_frame??=true;r.fill??=false;r.top??='ceiling';}else delete r.style.face_frame;
  if(r.kind!=='built_in'){r.uppers={...Object.fromEntries(Object.entries(UPPERS).map(([k,v])=>[k,v[2]])),...r.uppers};r.corners={start:'blind',end:'blind',...r.corners};}r.materials??={};
  for(const e of r.elements||[]){const s=spec(r,e);if(!(r.kind==='built_in'&&r.fill))e.width_in??=s.width_in[2];if(s.variants.length)e.variant??=s.variants[0];e.upper??={type:s.upper};}
  return r;
}

export function recordError(value){
  if(!object(value)||Object.keys(value).some(k=>![...FIELDS,'id'].includes(k)))return 'Choose valid kitchen run settings.';
  const h=value.host;
  if(!object(h)||Object.keys(h).sort().join(',')!=='side,wall'||typeof h.wall!=='string'||!['left','right'].includes(h.side))return 'Choose a wall and side for the kitchen run.';
  if(!Number.isFinite(value.at))return 'Choose a finite kitchen run position.';
  if('id' in value&&(typeof value.id!=='string'||!/^run:[0-9]+$/.test(value.id)))return 'Choose a kitchen run id like run:0.';
  if('kind' in value&&!['kitchen','built_in'].includes(value.kind))return 'Choose kitchen or built_in for the run kind.';
  if(!Array.isArray(value.elements)||value.elements.length<1)return 'Choose at least 1 kitchen run element.';
  const r=structuredClone(value);r.kind??='kitchen';const built=r.kind==='built_in';
  if(built){
    if('uppers' in r||'corners' in r)return 'Built-ins use element uppers and do not own corners; remove uppers and corners settings.';
    if('fill' in r){if(typeof r.fill!=='boolean')return 'Choose true or false for built-in fill.';if(!r.fill)delete r.fill;}
    if('top' in r){if(r.top==='ceiling')delete r.top;else if(!object(r.top)||Object.keys(r.top).join(',')!=='height_in'||!Number.isFinite(r.top.height_in)||r.top.height_in<48||r.top.height_in>144)return 'Choose ceiling or a built-in top height from 48 to 144 in.';}
  }else{delete r.fill;delete r.top;}
  for(const e of r.elements){
    if(!object(e)||Object.keys(e).some(k=>!['type','width_in','variant','upper','model'].includes(k))||typeof e.type!=='string'||!Object.hasOwn(types(r),e.type))return built?'Choose a valid built-in element; kitchen elements cannot be used on built-ins.':'Choose a valid kitchen run element.';
    const s=spec(r,e),name=s.name;
    if('width_in' in e){const [lo,hi,d]=s.width_in;if(!Number.isFinite(e.width_in)||e.width_in<lo||e.width_in>hi)return `Choose a ${name} width from ${lo} to ${hi} in.`;if(e.width_in===d&&!(built&&r.fill))delete e.width_in;}
    if('variant' in e){if(built&&e.type==='laundry'&&e.variant===null)delete e.variant;else{if(!s.variants.includes(e.variant))return `Choose a valid ${name} variant.`;if(e.variant===s.variants[0])delete e.variant;}}
    if(built&&e.type==='laundry'&&(e.variant??'side_by_side')==='side_by_side'&&(e.width_in??s.width_in[2])<54)return 'Choose a side-by-side Laundry width of at least 54 in.';
    if('upper' in e){if(!object(e.upper)||Object.keys(e.upper).join(',')!=='type'||!s.uppers.includes(e.upper.type))return `Choose a valid upper for ${name}.`;if(e.upper.type===s.upper)delete e.upper;}
    if('model' in e){if(!s.model)return 'Choose a Library model only for an appliance.';if(e.model===null)delete e.model;else if(typeof e.model!=='string'||!e.model||e.model.length>200)return 'Choose a Library model for the appliance.';}
  }
  if('style' in r){
    const defaults={...STYLE_DEFAULTS,face_frame:true};
    if(!object(r.style)||Object.keys(r.style).some(k=>!Object.hasOwn(defaults,k)))return 'Choose valid kitchen run style settings.';
    if(!built)delete r.style.face_frame;
    for(const [k,v] of Object.entries(r.style)){if(k in STYLE_OPTIONS?!STYLE_OPTIONS[k].includes(v):typeof v!=='boolean')return 'Choose valid kitchen run style settings.';if(v===defaults[k])delete r.style[k];}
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
    const words=built?'Choose null or a Library material for each built-in material slot.':'Choose null or a Library material for each kitchen run material slot.';
    if(!object(r.materials)||Object.keys(r.materials).some(k=>!(built?BUILT_IN_SLOTS:SLOTS).includes(k)))return words;
    const clean={};
    for(const [k,v] of Object.entries(r.materials)){
      const f={host:{wall:'wall',side:'left'},at:0,materials:{surround:v}};
      if(fireplaceRecordError(f))return words;if(f.materials?.surround)clean[k]=f.materials.surround;
    }
    if(Object.keys(clean).length)r.materials=clean;else delete r.materials;
  }
  for(const k of Object.keys(value))delete value[k];Object.assign(value,r);return null;
}

export function runSpan(building,run){
  const widths=run.elements.map(e=>e.width_in??spec(run,e).width_in[2]),direction=run.host.side==='left'?-1:1;
  let start=run.at;
  if(run.kind==='built_in'&&run.fill){
    const span=freeSpans(building,run.host.wall,run.host.side,run,true).find(([a,b])=>start>=a-EPS&&start<=b+EPS),[lo,hi]=span||[start,start];
    const shared=run.elements.map((e,i)=>'width_in' in e?null:i).filter(i=>i!==null),remaining=(hi-lo)*12-run.elements.reduce((n,e)=>n+(e.width_in??0),0);
    for(const i of shared)widths[i]=Math.max(0,remaining/shared.length);
    return {lo_ft:lo,hi_ft:hi,widths_in:widths};
  }
  const end=start+direction*widths.reduce((n,w)=>n+w,0)/12;
  return {lo_ft:Math.min(start,end),hi_ft:Math.max(start,end),widths_in:widths};
}
export function runFrame(building,run){
  const value=Object.fromEntries(Object.entries(run).filter(([k])=>[...FIELDS,'id'].includes(k)));
  if(recordError(value))return null;
  const p=kitchenRun(value),span=runSpan(building,value),start=value.host.side==='left'?span.hi_ft:span.lo_ft,f=wallFaceFrame(building,value.host,start);if(!f)return null;
  const line=wallFaceLine(building,value.host);
  const width=span.widths_in.reduce((n,w)=>n+w,0)/12,direction=value.host.side==='left'?-1:1;
  const at=Math.max(line.start+EPS,Math.min(line.end-EPS,start+direction*width/2)),probe=wallFaceFrame(building,value.host,at);
  if(probe?.room){f.room=probe.room;f.floor=probe.floor;}
  let cursor=start;
  const elements=p.elements.map((e,index)=>{const end=cursor+direction*span.widths_in[index]/12,s={index,type:e.type,lo_ft:Math.min(cursor,end),hi_ft:Math.max(cursor,end)};cursor=end;return s;});
  return {...f,line,start_ft:start,width_ft:width,left_ft:Math.min(start,cursor),right_ft:Math.max(start,cursor),elements};
}
export function runError(building,run){
  const value=Object.fromEntries(Object.entries(run).filter(([k])=>[...FIELDS,'id'].includes(k))),error=recordError(value);if(error)return error;
  const f=runFrame(building,run);return !f?CHOOSE_WALL:!f.room?NO_ROOM:null;
}
export function runSlideAt(run,frame,at){
  const fill=run.kind==='built_in'&&run.fill,left=run.host.side==='left';
  const lo=frame.line.start+(fill||!left?0:frame.width_ft),hi=frame.line.end-(fill||left?0:frame.width_ft);
  return Math.max(Math.min(lo,hi),Math.min(Math.max(lo,hi),at));
}
const name=e=>e.type==='base'&&e.variant==='drawers'?'Drawers':(ELEMENT_TYPES[e.type]||BUILT_IN_TYPES[e.type]).name;
// All consumers, including drawing, map intervals through the same face line.
export function lineSpan(line,wall,lo,hi,side=null){
  const e=line.walls.find(e=>e.wall===wall&&(side===null||e.side===side));if(!e)return null;
  const sign=e.reversed?-1:1,a=e.offset_ft+sign*lo,b=e.offset_ft+sign*hi;return [Math.min(a,b),Math.max(a,b)];
}
export const hostSpan=(line,r,lo,hi)=>object(r.host)&&['left','right'].includes(r.host.side)?lineSpan(line,r.host.wall,lo,hi,r.host.side):null;
export function faceWindows(line,building){
  return (building.openings||[]).filter(o=>!lost(o)&&o.kind==='window'&&Number.isFinite(o.at)).flatMap(o=>{const s=lineSpan(line,o.wall,o.at,o.at);return s?[s[0]]:[];});
}
function lineEnds(building,f){
  return [f.line.a_point,f.line.b_point];
}
const overlap=(a,b,c,d)=>Math.max(0,Math.min(b,d)-Math.max(a,c));
export const upperBottom=(p,e)=>p.kind==='built_in'?(spec(p,e).top_in||0)+(['cabinet','glass','stacked'].includes(e.upper.type)?18:0):e.type==='fridge'&&e.variant==='bare'?SIZES.fridge_height_in:p.uppers.bottom_in;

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
const ends=(r,f)=>r.host.side==='left'?{start:f.right_ft,end:f.left_ft}:{start:f.left_ft,end:f.right_ft};
export const runDepth=r=>{if(r.kind!=='built_in')return SIZES.base_depth_in;const p=kitchenRun(r);return Math.max(0,...p.elements.map(e=>Math.max(spec(p,e).depth_in||0,e.upper.type==='lockers'?15:e.upper.type!=='none'?12:0)));};
export const canOwnCorner=e=>e?.type==='base'&&e.width_in>=36;
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1],cross=(a,b)=>a[0]*b[1]-a[1]*b[0];
function cornerPairs(building,includeButts=false){
  const frames=(building.runs||[]).filter(r=>!lost(r)&&typeof r.id==='string'&&/^run:[0-9]+$/.test(r.id)).map(r=>[r,runFrame(building,r)]).filter(([,f])=>f?.room).sort(([a],[b])=>Number(a.id.split(':')[1])-Number(b.id.split(':')[1])),out=[];
  for(let i=0;i<frames.length;i++)for(const [other,g] of frames.slice(i+1)){
    const [owner,f]=frames[i];
    if(f.wall.id===g.wall.id||f.room.id!==g.room.id||f.wall.level!==g.wall.level||Math.abs(cross(f.along,g.along))<1e-4)continue;
    const d=g.face.map((v,j)=>v-f.face[j]),t=cross(d,g.along)/cross(f.along,g.along),corner=f.face.map((v,j)=>v+t*f.along[j]);
    const u=dot(corner.map((v,j)=>v-g.face[j]),g.along),af=ends(owner,f).start+t,ag=ends(other,g).start+u;
    const [distance,fi,gi]=lineEnds(building,f).flatMap((p,fi)=>lineEnds(building,g).map((q,gi)=>[Math.hypot(p[0]-q[0],p[1]-q[1]),fi,gi])).sort((a,b)=>a[0]-b[0])[0];
    if(distance>EPS)continue;
    const interiorF=f.along.map(v=>v*(fi===0?1:-1)),interiorG=g.along.map(v=>v*(gi===0?1:-1));
    if(dot(f.inward,interiorG)<=EPS||dot(g.inward,interiorF)<=EPS)continue;
    const [ef,of]=Object.entries(ends(owner,f)).sort((a,b)=>Math.abs(a[1]-af)-Math.abs(b[1]-af))[0],
      [eg,og]=Object.entries(ends(other,g)).sort((a,b)=>Math.abs(a[1]-ag)-Math.abs(b[1]-ag))[0],
      roomward=(og-ag)*(dot(f.inward,g.along)>0?1:-1);
    if(Math.abs(of-af)>1/12+EPS||roomward<-1/12-EPS||roomward>runDepth(owner)/12+1/12+EPS)continue;
    if(owner.kind==='built_in'||other.kind==='built_in'){
      if(includeButts)out.push({owner:owner.id,owner_end:ef,other:other.id,other_end:eg,corner,butt:true});continue;
    }
    let style=kitchenRun(owner).corners[ef];if(style==='lazy_susan'&&Math.min(f.width_ft,g.width_ft)<3-EPS)style='blind';
    out.push({owner:owner.id,owner_end:ef,other:other.id,other_end:eg,corner,style});
  }
  return out;
}
export function runCorners(building,{butts=false}={}){return cornerPairs(building,Boolean(butts));}
export function runFit(building,run,corners=null){
  const f=runFrame(building,run);if(!f?.room)return [];
  const p=kitchenRun(run),issues=[],cornerSpans=[];
  if(corners==null)corners=runCorners(building,{butts:true});
  else if((building.runs||[]).some(r=>r.kind==='built_in'&&!lost(r))&&!corners.some(p=>p.butt))corners=[...corners,...cornerPairs(building,true).filter(p=>p.butt)];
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
    if(pair.owner===run.id&&!pair.butt){
      const element=pair.owner_end==='start'?0:p.elements.length-1;
      if(!canOwnCorner(p.elements[element]))issues.push({element,kind:'corner',overrun_in:0,message:`${name(p.elements[element])} can't turn the corner; end the run with a base cabinet 36 in or wider.`});
    }
    if(pair.other!==run.id)continue;
    const [owner,ownerFrame]=otherFrames.find(([r])=>r.id===pair.owner)||[];if(!ownerFrame?.room)continue;
    const elements=kitchenRun(owner).elements;
    if(!pair.butt&&!canOwnCorner(elements[pair.owner_end==='start'?0:elements.length-1]))continue;
    const at=ends(run,f).start+dot(pair.corner.map((v,j)=>v-f.face[j]),f.along),toward=(dot(ownerFrame.inward,f.along)>0?1:-1)*runDepth(owner)/12;
    cornerSpans.push([Math.min(at,at+toward),Math.max(at,at+toward),Boolean(pair.butt)]);
  }
  const add=(element,kind,inches,words)=>{if(inches<.05)return;inches=Math.round(inches*10)/10;issues.push({element,kind,overrun_in:inches,message:`${name(p.elements[element])} ${words.replace('{inches}',String(inches))}`});};
  let ceiling=f.room.flat_ceiling!==false?f.room.ceiling:null;if(!Number.isFinite(ceiling))ceiling=f.level?.ceiling;
  const ceilingIn=Number.isFinite(ceiling)?((f.level?.elevation||0)+ceiling-f.floor)*12:null;
  const built=p.kind==='built_in',builtTop=built?runTop(building,run).top_in:null;
  const ceilingLimit=built?(object(run.top)?runTop(building,{...run,top:'ceiling'}).top_in:builtTop):ceilingIn;
  if(built&&run.fill){
    const free=freeSpans(building,run.host.wall,run.host.side,run,true).find(([a,b])=>run.at>=a-EPS&&run.at<=b+EPS);
    if(!free)issues.push({element:0,kind:'fill',overrun_in:0,message:'No free span at the built-in position.'});
    else add(0,'fill',f.width_ft*12-(free[1]-free[0])*12,'needs {inches} in more free space.');
    for(const s of f.elements)if(!('width_in' in run.elements[s.index])){
      const e=p.elements[s.index],minimum=e.type==='laundry'&&e.variant==='side_by_side'?54:spec(p,e).width_in[0];
      add(s.index,'fill',minimum-(s.hi_ft-s.lo_ft)*12,'needs {inches} in more width to reach its minimum.');
    }
  }
  for(const s of f.elements){
    const i=s.index,e=p.elements[i],lo=s.lo_ft,hi=s.hi_ft;
    add(i,'wall_end',Math.max(f.line.start-lo,hi-f.line.end,0)*12,'runs {inches} in past the wall end.');
    const tall=['oven_tower','pantry'].includes(e.type)||e.type==='fridge'&&e.variant==='panel',base=!['oven_tower','pantry','fridge'].includes(e.type);
    let top=tall||e.upper.type!=='none'?(built?builtTop:p.uppers.bottom_in+p.uppers.height_in):e.type==='fridge'?SIZES.fridge_height_in:SIZES.counter_top_in+SIZES.counter_thickness_in;
    if(p.style.crown&&(tall||e.upper.type!=='none'))top+=SIZES.crown_in;
    if(e.type==='fridge'&&e.variant==='bare')top=Math.max(top,SIZES.fridge_height_in);
    let lowerTop=null;
    if(built){lowerTop=spec(p,e).top_in??builtTop;if(e.type==='hook_rail')lowerTop=HOOK_RAIL_BAND_IN[1];top=e.upper.type!=='none'?builtTop:lowerTop;}
    for(const [o,span] of openingSpans){
      const hit=overlap(lo,hi,...span);if(hit<=EPS)continue;
      if(o.kind!=='window')add(i,'door',hit*12,'overlaps a door by {inches} in.');
      else if(built){
        const sill=o.sill*12-(f.floor-(f.level?.elevation||0))*12,head=(o.head??Infinity)*12-(f.floor-(f.level?.elevation||0))*12;
        const lowerBottom=e.type==='hook_rail'?HOOK_RAIL_BAND_IN[0]:0;
        if(lowerTop>sill+EPS&&head>lowerBottom+EPS){
          if(['tall','bookcase','filler'].includes(e.type)||e.type==='laundry'&&e.variant==='stacked')add(i,'window',hit*12,'crosses a window by {inches} in.');
          else add(i,'sill',lowerTop-sill,'needs a window sill {inches} in higher.');
        }
      }else if(base)add(i,'sill',SIZES.counter_top_in+SIZES.counter_thickness_in+(f.floor-(f.level?.elevation||0))*12-o.sill*12,'needs a window sill {inches} in higher.');
    }
    if(ceilingLimit!==null)add(i,'ceiling',Math.max(top,built&&object(run.top)?builtTop:top)-ceilingLimit,'passes the ceiling by {inches} in.');
    for(const span of fireplaceSpans)add(i,'fireplace',overlap(lo,hi,...span)*12,'overlaps a fireplace by {inches} in.');
    for(const span of runSpans)add(i,'run',overlap(lo,hi,...span)*12,'overlaps another run by {inches} in.');
    for(const [a,b,butt] of cornerSpans)add(i,'corner',overlap(lo,hi,a,b)*12,butt?'overlaps the corner run by {inches} in.':'overlaps the corner cabinet by {inches} in.');
  }
  return issues;
}
function freeSpans(building,wall,side,exclude=null,ignoreFill=false){
  const f=wallFaceLine(building,{wall,side});if(!f)return [];
  const blocked=[];
  for(const o of building.openings||[])if(!lost(o)&&o.kind!=='window'&&['at','width'].every(k=>Number.isFinite(o[k]))){const span=lineSpan(f,o.wall,o.at-o.width/2,o.at+o.width/2);if(span)blocked.push(span);}
  for(const o of building.fireplaces||[])if(!lost(o)&&Number.isFinite(o.at)){const half=porchFireplace(o).width_ft/2,span=hostSpan(f,o,o.at-half,o.at+half);if(span)blocked.push(span);}
  for(const o of building.runs||[])if(o!==exclude&&!(exclude&&o.id!=null&&o.id===exclude.id)&&!(ignoreFill&&o.kind==='built_in'&&o.fill)&&!lost(o)){const g=runFrame(building,o),span=g&&hostSpan(f,o,g.left_ft,g.right_ft);if(span)blocked.push(span);}
  let cursor=f.start;const spans=[];
  for(const [a,b] of [...blocked.sort((a,b)=>a[0]-b[0]||a[1]-b[1]),[f.end,f.end]]){const stop=Math.min(a,f.end);if(stop>cursor+EPS&&wallFaceFrame(building,{wall,side},(cursor+stop)/2).room)spans.push([cursor,stop]);cursor=Math.max(cursor,b);}
  return spans;
}
export function runTop(building,run){
  const f=runFrame(building,run);if(!f?.room)return null;
  const vaulted=f.room.flat_ceiling===false;
  if(object(run.top))return {top_in:run.top.height_in,vaulted};
  let ceiling=!vaulted?f.room.ceiling:null;if(!Number.isFinite(ceiling))ceiling=f.level?.ceiling??9;
  let top=((f.level?.elevation||0)+ceiling-f.floor)*12;
  if(vaulted){
    const depth=runDepth(run)/12,polygon=[[f.left_ft,0],[f.right_ft,0],[f.right_ft,depth],[f.left_ft,depth]]
      .map(([at,d])=>f.face.map((v,j)=>v+f.along[j]*(at-ends(run,f).start)+f.inward[j]*d)),heights=[];
    for(const section of building.roof?.sections||[]){
      if(lost(section))continue;
      let poly=polygon.map(p=>roofPoint(section,p,true));const rect=section.rect;
      for(const [axis,edge,sign] of [[0,rect[0],1],[0,rect[2],-1],[1,rect[1],1],[1,rect[3],-1]]){
        const clipped=[];
        poly.forEach((a,i)=>{const b=poly[(i+1)%poly.length],da=sign*(a[axis]-edge),db=sign*(b[axis]-edge);
          if(da>=-EPS)clipped.push(a);if((da<0)!==(db<0))clipped.push(a.map((v,j)=>v+(b[j]-v)*da/(da-db)));
        });poly=clipped;
      }
      if(!poly.length)continue;
      const ps=planes({...section,roof_frame:null,pitch:section.pitch??0});
      for(const p of poly){const height=Math.min(...ps.map(([a,b,c])=>a*p[0]+b*p[1]+c))-.25;if(height>f.floor+EPS)heights.push(height);}
    }
    if(heights.length)top=(Math.min(...heights)-f.floor)*12;
  }
  return {top_in:top,vaulted};
}
export function builtInPreset(building,wall,side,name,at=null){
  wall=object(wall)?wall.id:wall;
  if(!BUILT_IN_PRESETS.includes(name))return 'Choose a built-in preset.';
  const host={wall,side},line=wallFaceLine(building,host);if(!line)return 'Choose a wall for the built-in.';
  if(at!==null&&!Number.isFinite(at))return 'Choose a finite built-in position.';
  const probe=at??(line.start+line.end)/2;
  if(name==='fireplace_alcoves'){
    const fires=(building.fireplaces||[]).filter(o=>!lost(o)&&Number.isFinite(o.at)).flatMap(o=>{
      const half=porchFireplace(o).width_ft/2,s=hostSpan(line,o,o.at-half,o.at+half);return s?[s]:[];
    });
    if(!fires.length)return 'Put a fireplace on this wall face before adding fireplace alcoves.';
    fires.sort((a,b)=>Math.abs((a[0]+a[1])/2-probe)-Math.abs((b[0]+b[1])/2-probe));
    const [lo,hi]=fires[0],spans=freeSpans(building,wall,side),left=spans.findLast(s=>s[1]<=lo+EPS)||[lo,lo],right=spans.find(s=>s[0]>=hi-EPS)||[hi,hi];
    return [left,right].map(([a,b])=>({kind:'built_in',host:{...host},at:(a+b)/2,fill:true,elements:[{type:'cabinet',variant:'doors',upper:{type:'shelf'}}]}));
  }
  const elements={
    bookcase_wall:[{type:'bookcase'},{type:'media',width_in:60,upper:{type:'panel'}},{type:'bookcase'}],
    mudroom_bench:[{type:'seat',width_in:48,variant:'cubbies',upper:{type:'lockers'}}],
    laundry_wall:[{type:'tall'},{type:'laundry',width_in:60,variant:'side_by_side',upper:{type:'cabinet'}},{type:'tall'}],
    nook_bench:[{type:'seat',width_in:60,variant:'drawers',upper:{type:'stacked'}}],
    window_seat:[{type:'seat',width_in:48,variant:'drawers'}],
    desk:[{type:'cabinet',width_in:18,variant:'drawers',upper:{type:'shelf'}},{type:'desk',width_in:42,upper:{type:'shelf'}},{type:'cabinet',width_in:18,variant:'drawers',upper:{type:'shelf'}}],
    hook_rail:[{type:'hook_rail',width_in:36}]}[name];
  const r={kind:'built_in',host,at:probe,elements};
  if(['bookcase_wall','laundry_wall'].includes(name))r.fill=true;
  if(name==='mudroom_bench')r.top={height_in:84};if(name==='laundry_wall')r.style={crown:true};if(name==='hook_rail')r.style={face_frame:false};
  const width=elements.reduce((n,e)=>n+(e.width_in??BUILT_IN_TYPES[e.type].width_in[2]),0)/12;
  if(at===null)r.at=r.fill?defaultFillAt(building,wall,side,line):defaultRunAt(building,wall,side,width)??(side==='left'?line.end:line.start);
  if(name==='window_seat'){
    const windows=faceWindows(line,building);
    windows.sort((a,b)=>Math.abs(a-probe)-Math.abs(b-probe));if(windows.length)r.at=windows[0]+(side==='left'?width/2:-width/2);
  }
  return [r];
}
function widestSpan(building,wall,side='left',width_ft=0){
  wall=object(wall)?wall.id:wall;
  const spans=freeSpans(building,wall,side).filter(([a,b])=>b-a>=width_ft-EPS);
  spans.sort((a,b)=>(b[1]-b[0])-(a[1]-a[0])||(side==='left'?b[1]-a[1]:a[0]-b[0]));
  return spans[0]||null;
}
export function defaultRunAt(building,wall,side='left',width_ft=3){
  const s=widestSpan(building,wall,side,width_ft);
  return s?s[side==='left'?1:0]:null;
}
function defaultFillAt(building,wall,side='left',line=null){
  const s=widestSpan(building,wall,side,0);
  if(s)return (s[0]+s[1])/2;
  line??=wallFaceLine(building,{wall,side});
  return line?(line.start+line.end)/2:0;
}
export function defaultRunElements(span_ft){return span_ft>=6.5-EPS?[{type:'sink',width_in:36},{type:'dishwasher',width_in:24},{type:'base',width_in:18,variant:'drawers'}]:[{type:'base',width_in:36}];}
export function nextId(building){const ids=new Set((building.runs||[]).map(r=>r.id));let n=0;while(ids.has(`run:${n}`))n++;return `run:${n}`;}
export function applyRunOperation(building,op){
  const records=building.runs||[],adding=op.op===OPS[0],index=records.findIndex(r=>r.id===op.run);
  if(adding&&op.preset!=null){
    if((op.kind??'built_in')!=='built_in')return 'Choose built_in for a built-in preset.';
    const host=op.host??{wall:op.wall,side:op.side??'left'};if(!object(host))return 'Choose a wall and side for the built-in.';
    const presets=builtInPreset(building,host.wall,host.side,op.preset,op.at??null);if(typeof presets==='string')return presets;
    const trial=structuredClone(building);
    for(const [i,preset] of presets.entries()){
      const member={...op,...preset};delete member.preset;delete member.id;
      for(const k of FIELDS)if(k in op&&!['host','at'].includes(k)&&!(k==='kind'&&op[k]==null))member[k]=structuredClone(op[k]);
      if(i===0&&op.id!=null)member.id=op.id;
      const error=applyRunOperation(trial,member);if(error)return error;
    }
    building.runs=trial.runs;return null;
  }
  if(!adding&&index<0)return 'That kitchen or built-in is missing.';
  if(op.op===OPS[2])records.splice(index,1);
  else{
    if(!adding&&!FIELDS.some(k=>k in op))return 'Choose kitchen run settings to change.';
    const previous=adding?{}:records[index],r=Object.fromEntries(Object.entries(previous).filter(([k])=>[...FIELDS,'id'].includes(k)));
    if(!adding&&'kind' in op&&['kitchen','built_in'].includes(op.kind)){
      const currentKind=previous.kind||'kitchen';
      if(op.kind!==currentKind)return currentKind==='kitchen'
        ?"A kitchen can't become a built-in. Delete it and add a built-in instead."
        :"A built-in can't become a kitchen. Delete it and add a kitchen instead.";
    }
    for(const k of FIELDS)if(k in op)r[k]=structuredClone(op[k]);
    if(adding){
      r.id=op.id??nextId(building);r.host=structuredClone(op.host??{wall:op.wall,side:op.side??'left'});
      if(records.some(o=>o.id===r.id))return 'That kitchen run id is already in use.';
      if(!('elements' in r)){const spans=object(r.host)?freeSpans(building,r.host.wall,r.host.side):[];r.elements=r.kind==='built_in'?[{type:'cabinet'}]:defaultRunElements(Math.max(0,...spans.map(([a,b])=>b-a)));}
    }
    const defaulting=adding&&r.at==null;if(defaulting)r.at=0;
    let error=recordError(r);if(error)return error;
    if(defaulting){
      if(r.kind==='built_in'&&r.fill)r.at=defaultFillAt(building,r.host.wall,r.host.side);
      else{const width=kitchenRun(r).elements.reduce((n,e)=>n+(e.width_in??spec(r,e).width_in[2]),0)/12;let at=defaultRunAt(building,r.host.wall,r.host.side,width);if(at===null){const f=wallFaceLine(building,r.host);at=f?(r.host.side==='left'?f.end:f.start):0;}r.at=at;}
    }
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
