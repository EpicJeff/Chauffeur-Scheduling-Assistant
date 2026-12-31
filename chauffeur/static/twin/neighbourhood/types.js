import {resolveSurfaceMaterial} from '../surface_material.js';
import { fitPoint } from './placement.js';
import {houseFromKit, houseSpecProblems, outlineRects, kitForLot, kitColours, roll, WALL_MATERIALS, WALL_FALLBACK, ROOF_FALLBACK} from './kit.js';
import {pickTemplate, pickShrunkTemplate, templateFootprint, stretchPoints, stretchPlan} from './templates.js';
// Pure neighbour types. Feet throughout; fit.rotation is radians in the plan
// XY frame (Three uses a positive Y rotation). Plans are centred on their
// front-aligned bounding box, with the street in -Y. Mirror negates local X.
const copy = value => JSON.parse(JSON.stringify(value));
const clamp = v => Math.max(.9, Math.min(1.1, v));
const cross = (a, b, c) => (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
const signedArea = p => p.reduce((a, v, i) => a+v[0]*p[(i+1)%p.length][1]-v[1]*p[(i+1)%p.length][0], 0)/2;
const area = p => Math.abs(signedArea(p));
const bounds = p => [Math.min(...p.map(v=>v[0])), Math.min(...p.map(v=>v[1])), Math.max(...p.map(v=>v[0])), Math.max(...p.map(v=>v[1]))];
function frame(record) {
  const p=record.outline, a=p[record.front], b=p[(record.front+1)%p.length];
  // Winding can change under a mirrored map footprint; the outward side may not.
  const sign=signedArea(p)<0?-1:1, angle=Math.atan2(sign*(b[1]-a[1]),sign*(b[0]-a[0]));
  const c=Math.cos(angle),s=Math.sin(angle),raw=p.map(([x,y])=>[c*x+s*y,-s*x+c*y]),box=bounds(raw);
  const centre=[(box[0]+box[2])/2,(box[1]+box[3])/2];
  return {angle,origin:[c*centre[0]-s*centre[1],s*centre[0]+c*centre[1]],point:([x,y])=>[c*x+s*y-centre[0],-s*x+c*y-centre[1]],
    outline:raw.map(([x,y])=>[x-centre[0],y-centre[1]])};
}
export const housePosition=record=>frame(record).origin;
// Ear clipping + convex triangle clipping gives exact symmetric difference for
// both concave Ls and rectangles, including arbitrary rotations (no raster fit).
function triangles(poly) {
  const p=signedArea(poly)<0?[...poly].reverse():[...poly],out=[];
  while(p.length>3){
    let found=false;
    for(let i=0;i<p.length;i++){
      const a=p[(i+p.length-1)%p.length],b=p[i],c=p[(i+1)%p.length];
      if(cross(a,b,c)<=1e-9)continue;
      if(p.some(v=>v!==a&&v!==b&&v!==c&&cross(a,b,v)>=-1e-9&&cross(b,c,v)>=-1e-9&&cross(c,a,v)>=-1e-9))continue;
      out.push([a,b,c]);p.splice(i,1);found=true;break;
    }
    if(!found)throw new Error('Neighbour outline cannot be triangulated.');
  }
  if(p.length===3)out.push(p);return out;
}
function intersection(subject,clip) {
  let p=subject;
  for(let i=0;i<3&&p.length;i++){
    const a=clip[i],b=clip[(i+1)%3],next=[];
    for(let j=0;j<p.length;j++){
      const u=p[j],v=p[(j+1)%p.length],du=cross(a,b,u),dv=cross(a,b,v),iu=du>=-1e-9,iv=dv>=-1e-9;
      if(iu)next.push(u);
      if(iu!==iv){const t=du/(du-dv);next.push([u[0]+t*(v[0]-u[0]),u[1]+t*(v[1]-u[1])]);}
    }
    p=next;
  }
  return p.length>=3?area(p):0;
}
function fitTarget(outline) {
  return {outline, box:bounds(outline), triangles:triangles(outline), area:area(outline)};
}

function fitOrientation(target, type, rotation, mirror, best=null, shrink=null) {
  const {outline:p,box}=target,q=type.record.outline,b=bounds(q);
  const shrinkScale=shrink||[1,1];
  const initial=[clamp((box[2]-box[0])/(b[2]-b[0])),clamp((box[3]-box[1])/(b[3]-b[1]))];
  // Overlap of orthogonal outlines is piecewise bilinear between these
  // alignments. Own templates have already stretched their elastic zones.
  const flip=mirror?-1:1;
  const candidates=axis=>shrink?[shrinkScale[axis]]:type.own&&type.spec?.template?[1]:[...new Set([initial[axis],.9,1,1.1,
    ...p.flatMap(v=>q.map(w=>v[axis]/(w[axis]*(axis===0?flip:1))))].filter(v=>Number.isFinite(v)&&v>=.9&&v<=1.1))];
  for(const sx of candidates(0))for(const sy of candidates(1)){
    const shape=q.map(([x,y])=>[x*sx*flip,y*sy]),ts=triangles(shape);
    const overlap=target.triangles.reduce((sum,a)=>sum+ts.reduce((n,b)=>n+intersection(a,b),0),0);
    const error=Math.max(0,(target.area+area(shape)-2*overlap)/target.area);
    if(!best||error<best.error-1e-9)best={type:type.id,rotation,scale:[sx,sy],mirror,error};
  }
  return best;
}

function fitInFrame(target, rotation, types) {
  const p=target.outline;
  const exact=types.find(t=>t.record.outline.length===p.length&&t.record.outline.every((v,i)=>v.every((n,k)=>Math.abs(n-p[i][k])<1e-6)));
  if(exact)return {type:exact.id,rotation,scale:[1,1],mirror:false,error:0};
  let best=null;
  for(const type of types)for(const mirror of [false,true])best=fitOrientation(target,type,rotation,mirror,best);
  return best;
}

export function fitHouse(record, types) {
  const f=frame(record);
  return fitInFrame(fitTarget(f.outline),f.angle,types);
}

function localGaragePoint(type) {
  if(!type.spec.template){
    const garage=type.spec.garage;
    if(!garage)return null;
    const [left,front,right]=type.spec.parts[garage.part??0].rect;
    return [(left+right)/2,front];
  }
  if(!type.template.plan.buildings[0].openings?.some(o=>o.kind==='garage'))return null;
  // Use the same stretched, option-pruned openings that are sent to the baker.
  const {walls,openings}=typePlan(type).buildings[0];
  const doors=openings.filter(o=>o.kind==='garage');
  if(!doors.length)return null;
  let x=0,y=0;
  for(const door of doors){
    const wall=walls.find(w=>w.id===door.wall);
    if(!wall)return null;
    const dx=wall.to[0]-wall.from[0],dy=wall.to[1]-wall.from[1],t=door.at/Math.hypot(dx,dy);
    x+=wall.from[0]+t*dx;
    y+=wall.from[1]+t*dy;
  }
  return [x/doors.length,y/doors.length];
}

export function garagePoint(type,fit=null){const point=localGaragePoint(type);return point&&fit?fitPoint(point,fit):point;}

function overhang(target, footprint, {scale:[sx,sy],mirror}) {
  let furthest=0;
  for(const [x,y] of footprint){
    const point=[x*sx*(mirror?-1:1),y*sy];
    if(target.triangles.some(([a,b,c])=>cross(a,b,point)>=-1e-9&&cross(b,c,point)>=-1e-9&&cross(c,a,point)>=-1e-9))continue;
    let nearest=Infinity;
    for(const [i,[ax,ay]] of target.outline.entries()){
      const [bx,by]=target.outline[(i+1)%target.outline.length],dx=bx-ax,dy=by-ay;
      const px=point[0]-ax,py=point[1]-ay,lengthSquared=dx*dx+dy*dy;
      const t=lengthSquared?Math.max(0,Math.min(1,(px*dx+py*dy)/lengthSquared)):0;
      nearest=Math.min(nearest,Math.hypot(px-t*dx,py-t*dy));
    }
    furthest=Math.max(furthest,nearest);
  }
  return furthest;
}

function downhillFit(fit, type, target, origin, garage, height, shrink=null) {
  if(!garage||Math.abs(garage[0])<=2)return fit;
  const other=fitOrientation(target,type,fit.rotation,!fit.mirror,null,shrink);
  if(Math.abs(fit.error-other.error)>.05)return fit.error>other.error?other:fit;
  const sample=pose=>height(...fitPoint(garage,{...pose,rotation:fit.rotation,position:origin}));
  const current=sample(fit),alternate=sample(other);
  if(!Number.isFinite(current)||!Number.isFinite(alternate)||current-alternate<1)return fit;
  const footprint=type.record.outline;
  return overhang(target,footprint,other)-overhang(target,footprint,fit)<=2?other:fit;
}

export function palette(record, spec) {
  return {wall:spec.colours.wall,trim:spec.colours.trim,roof:spec.colours.roof,door:spec.colours.door};
}

const rectangle=([x0,y0,x1,y1])=>[[x0,y0],[x1,y0],[x1,y1],[x0,y1]];
const inRect=(r,x,y)=>x>r[0]-1e-6&&x<r[2]+1e-6&&y>r[1]-1e-6&&y<r[3]+1e-6;
// Trace the exposed cell edges of a rectangle union. Shared edges cancel,
// so the builder receives one exterior wall loop, never interior block walls.
function unionOutline(rects,all=false) {
  const xs=[...new Set(rects.flatMap(r=>[r[0],r[2]]))].sort((a,b)=>a-b),ys=[...new Set(rects.flatMap(r=>[r[1],r[3]]))].sort((a,b)=>a-b),edges=new Map();
  const key=p=>JSON.stringify(p);
  for(let i=0;i<xs.length-1;i++)for(let j=0;j<ys.length-1;j++){
    if(!rects.some(r=>inRect(r,(xs[i]+xs[i+1])/2,(ys[j]+ys[j+1])/2)))continue;
    const p=rectangle([xs[i],ys[j],xs[i+1],ys[j+1]]);
    p.forEach((a,k)=>{const b=p[(k+1)%4],reverse=key([b,a]);if(edges.has(reverse))edges.delete(reverse);else edges.set(key([a,b]),[a,b]);});
  }
  const next=new Map([...edges.values()].map(([a,b])=>[key(a),b])),loops=[];
  while(next.size){
    const start=JSON.parse(next.keys().next().value),p=[start];
    for(let i=0;i<=edges.size;i++){const k=key(p.at(-1)),v=next.get(k);next.delete(k);if(!v||key(v)===key(start))break;p.push(v);}
    loops.push(p.filter((v,i)=>Math.abs(cross(p[(i+p.length-1)%p.length],v,p[(i+1)%p.length]))>1e-6));
  }
  return all?loops:loops[0];
}
function shellLevel(p,storey,plate=9) {
  const id='L'+storey;
  // The generator's upper-floor siding rims use the connected model's mitred
  // wall footprints. Without them the lower wall stops .8 ft below the next
  // level but there is no rim to close that band (plain brick exposes it).
  const offset=distance=>p.map((v,i)=>{
    const a=p[(i+p.length-1)%p.length],b=p[(i+1)%p.length];
    const before=Math.hypot(v[0]-a[0],v[1]-a[1]),after=Math.hypot(b[0]-v[0],b[1]-v[1]);
    const n=[-(v[1]-a[1])/before,(v[0]-a[0])/before],m=[-(b[1]-v[1])/after,(b[0]-v[0])/after];
    const scale=distance/(1+n[0]*m[0]+n[1]*m[1]);
    return [v[0]+(n[0]+m[0])*scale,v[1]+(n[1]+m[1])*scale];
  });
  const sign=Math.sign(signedArea(p)),middle=offset(sign*.25),inner=offset(sign*.5);
  const left=sign>0?inner:p,right=sign>0?p:inner;
  // The builder finds each wall's outside by probing .1 ft off its centreline
  // against the level outline, so the outline is the centreline ring: an
  // outer-face outline turns every wall's siding and battens inward.
  const levels=[{id,name:'Level '+(storey+1),elevation:storey*plate,ceiling:plate,outline:copy(middle)}];
  const walls=levels.flatMap(l=>middle.map((from,i)=>({id:`${l.id}:w${i}`,level:l.id,from,to:middle[(i+1)%p.length],exterior:true,height:plate,thickness:.5,
    footprint:copy([left[i],left[(i+1)%p.length],right[(i+1)%p.length],right[i]]),
    // A face slot makes the builder give the inside its interior material.
    faces:{left:{},right:{}}})));
  return {level:levels[0],walls};
}

export const KIT_MATERIALS=Object.freeze({brick:'brick_red',brick_brown:'brick_brown',brick_buff:'brick_buff',painted_brick:'brick_painted',
  stone:'stacked_stone_wall',stucco:'white_plaster_02',plaster:'white_plaster_02',lap_siding:'lap_siding_cedar',
  lap_siding_smooth:'lap_siding_smooth',dutch_lap:'dutch_lap_vinyl',shingle_siding:'shingle_siding',board_and_batten:'board_and_batten',
  asphalt_shingle:'architectural_shingle',three_tab:'three_tab_shingle',slate:'slate_roof',cedar_shake:'cedar_shake_roof',
  clay_tile:'clay_roof_tiles',standing_seam:'standing_seam'});
// These authored albedos carry their own colour. Keep this pure builder usable
// without a fetched manifest (workers and the template compiler use it too).
export const UNTINTED_MATERIALS=Object.freeze(['brick_red','brick_brown','brick_buff']);
// Linear image averages encoded as sRGB, used only by flat scenery.
export const FLAT_MATERIAL_COLOURS=Object.freeze({brick_red:'#a97160',brick_brown:'#886e5c',brick_buff:'#bb9d70'});
// A saved street house lists the brick colours its plan came with, by brick
// (`natural_bricks`). Any other colour on a brick was picked by a person, and
// tints it. A shipped plan has no list, so its bricks keep their own hue.
export const paintedBrick=(natural,id,color)=>!!natural&&UNTINTED_MATERIALS.includes(id)&&typeof color==='string'
  &&color.toLowerCase()!=='#ffffff'&&!natural[id]?.includes(color.toLowerCase());
export const materialRef=(key,color,roof=false)=>{
  const id=KIT_MATERIALS[key]||KIT_MATERIALS[roof?ROOF_FALLBACK:WALL_FALLBACK];
  return {id,color:UNTINTED_MATERIALS.includes(id)?'#ffffff':color};
};
const rectArea=r=>(r[2]-r[0])*(r[3]-r[1]);
const outlineKind=p=>outlineRects(p)?.length??1;
function signature(r,s) {
  if(s.template)return [s.kit,'template',s.template,...s.delta.map(d=>Math.round(d/2)),s.optional];
  return [s.kit,s.composition,s.mirror,s.parts.map(p=>[p.role,p.storeys,p.floor_ft,p.roof?.form,p.place]),s.garage?.doors||0,s.porch?.kind||'',Math.floor(area(r.outline)/500)];
}
const median=rows=>[...rows].sort((a,b)=>area(a.record.outline)-area(b.record.outline)||a.record.id.localeCompare(b.record.id))[Math.floor(rows.length/2)];

export function houseTypes(records,options){
  const steps=houseTypeSteps(records,options);let next;do{next=steps.next();}while(!next.done);return next.value;
}

export function* houseTypeSteps(records,{kits=new Map(),templates=new Map(),mix=[],tier='high',distance=null,seed=0,near=12,height=null}={}) {
  const cap=16;
  distance??=r=>Math.hypot(...frame(r).origin);
  let dropped_specs=0;
  let template_lots=0,fallback_lots=0;
  const sampledPoints=[];
  const samples=height?{sampledPoints}:{};
  if(!mix.length||!kits.size)return {types:[],assign:{},dropped_specs,template_lots,fallback_lots,...samples};
  const sampleHeight=(x,y)=>{sampledPoints.push([x,y]);return height(x,y);};
  function makeRow(original){
    const f=frame(original);let kit=kits.get(kitForLot(mix,`${seed}|${original.id}`));
    if(!kit)return [];
    const key=`${seed}|${original.id}`,rolled=kit;
    let list=templates.get(kit.id)||[],pick=list.length?pickTemplate(list,f.outline,key):null;
    if(!pick){
      const choose=picker=>{
        const can=id=>kits.has(id)&&picker(templates.get(id)||[],f.outline,key);
        let candidates=mix.filter(e=>can(e.kit));
        if(!candidates.length)candidates=[...kits.keys()].sort().filter(can).map(kit=>({kit,weight:1}));
        if(!candidates.length)return false;
        kit=kits.get(kitForLot(candidates,`${key}|fit`));list=templates.get(kit.id)||[];pick=picker(list,f.outline,key);return true;
      };
      if(!choose(pickTemplate)){
        pick=pickShrunkTemplate(templates.get(rolled.id)||[],f.outline,key);
        if(pick){kit=rolled;list=templates.get(kit.id);}
        else choose(pickShrunkTemplate);
      }
    }
    if(pick){
      const template=list.find(t=>t.id===pick.id),outline=stretchPoints(templateFootprint(template),template,pick.delta);
      const spec={kit:kit.id,template:pick.id,delta:pick.delta,
        optional:template.optional.filter(o=>roll(`${key}|opt|${o.id}`)<o.chance).map(o=>o.id),colours:kitColours(kit,key)};
      return [{original,record:{...copy(original),outline},spec,template,shrink:pick.scale,borrowed:kit.id!==rolled.id,kind:outlineKind(outline)}];
    }
    const spec=houseFromKit(kit,f.outline,`${seed}|${original.id}`);
    if(spec&&houseSpecProblems(spec).length){dropped_specs++;return [];}
    return spec?[{original,record:{...copy(original),outline:f.outline},spec,kind:outlineKind(f.outline)}]:[];
  }
  const rows=[];
  for(const original of [...records].sort((a,b)=>a.id.localeCompare(b.id))){rows.push(...makeRow(original));yield;}
  // Preserve individual near houses even as more kits join the library.
  // Shared clusters merge only within one kit and template (undefined = volume).
  const nearest=[...rows].sort((a,b)=>distance(a.original)-distance(b.original)||a.record.id.localeCompare(b.record.id))
    .slice(0,Math.max(0,Math.min(near,rows.length,cap-(rows.length>near?1:0))));
  const own=new Set(nearest.map(r=>r.record.id)),groups=new Map();
  for(const row of rows.filter(r=>!own.has(r.record.id))){const key=JSON.stringify(signature(row.record,row.spec));if(!groups.has(key))groups.set(key,[]);groups.get(key).push(row);}
  const clusters=[...groups.entries()].sort(([a],[b])=>a.localeCompare(b)).map(([,v])=>v);
  const templateClusters=clusters.filter(g=>g[0].spec.template);
  for(let i=clusters.length-1;i>=0;i--)if(clusters[i][0].spec.template)clusters.splice(i,1);
  const volumeOwn=nearest.filter(r=>!r.spec.template).length;
  while(clusters.length>cap-volumeOwn){
    let pair=null,best=Infinity;
    for(let i=0;i<clusters.length;i++)for(let j=0;j<i;j++){
      const a=median(clusters[i]),b=median(clusters[j]);
      if(a.spec.kit!==b.spec.kit||a.spec.template!==b.spec.template)continue;
      const d=a.spec.template?Math.hypot(...a.spec.delta.map((d,k)=>d-b.spec.delta[k]))
        : Math.abs(area(a.record.outline)-area(b.record.outline))/500+(a.kind!==b.kind?100:0)
          +(a.spec.composition!==b.spec.composition?50:0)+Math.abs(a.spec.parts[0].storeys-b.spec.parts[0].storeys)*20;
      if(d<best){best=d;pair=[j,i];}
    }
    if(pair){clusters[pair[0]].push(...clusters[pair[1]]);clusters.splice(pair[1],1);}
    else{
      // Evict a whole cluster; its rows still receive fits below.
      let victim=0;
      for(let i=1;i<clusters.length;i++)if(clusters[i].length<clusters[victim].length||
        (clusters[i].length===clusters[victim].length&&median(clusters[i]).record.id.localeCompare(median(clusters[victim]).record.id)<0))victim=i;
      clusters.splice(victim,1);
    }
  }
  clusters.push(...templateClusters);
  const make=(group,own)=>{const row=median(group),type={id:(own?'own:':'type:')+row.record.id,
    key:JSON.stringify([signature(row.record,row.spec),row.spec,...(row.template?.rev?[row.template.rev]:[])]),own,record:row.record,spec:row.spec};
    if(row.template){
      Object.defineProperty(type,'template',{value:row.template});
      if(row.template.accent_finishes||row.template.street_slab)type.accentJitter=kits.get(row.spec.kit).palette.jitter;
    }
    return type;};
  const types=[...nearest.map(r=>make([r],true)),...clusters.map(rs=>make(rs,false))],assign={},used=new Map(),typeById=new Map(types.map(t=>[t.id,t]));
  const garages=new Map();
  for(const row of rows){
    yield;
    const candidates=own.has(row.record.id)?types.filter(t=>t.own&&t.record.id===row.record.id)
      :types.filter(t=>!t.own&&t.spec.kit===row.spec.kit);
    if(row.spec.template&&!own.has(row.record.id)){
      const signatureKey=JSON.stringify(signature(row.record,row.spec));
      candidates.splice(0,candidates.length,...types.filter(t=>!t.own&&JSON.stringify(signature(t.record,t.spec))===signatureKey));
    }
    const matching=candidates.filter(t=>t.spec.template===row.spec.template);
    const sameClass=candidates.filter(t=>!!t.spec.template===!!row.spec.template);
    const f=frame(row.original),target=fitTarget(f.outline);
    let fit=fitInFrame(target,f.angle,matching.length?matching:sameClass.length?sameClass:candidates.length?candidates:types.filter(t=>!t.own));if(!fit)continue;
    if(row.shrink){
      const type=typeById.get(fit.type);
      fit=fitOrientation(target,type,f.angle,false,null,row.shrink);
      fit=fitOrientation(target,type,f.angle,true,fit,row.shrink);
    }
    if(height){
      const type=typeById.get(fit.type);
      if(!garages.has(type)){
        let point=null;
        try {point=garagePoint(type);}
        catch { /* The outline fit still works without a garage point. */ }
        garages.set(type,point);
      }
      fit=downhillFit(fit,type,target,f.origin,garages.get(type),sampleHeight,row.shrink);
    }
    const colors=palette(row.original,row.spec);
    const taken=used.get(fit.type)||new Set(),base=parseInt(colors.wall.slice(1),16);let nonce=0;
    while(taken.has(JSON.stringify(colors)))colors.wall='#'+((base+(++nonce))&0xffffff).toString(16).padStart(6,'0');
    taken.add(JSON.stringify(colors));used.set(fit.type,taken);
    assign[row.record.id]={...fit,position:f.origin,palette:colors,...(row.borrowed?{borrowed:true}:{}),...(row.shrink?{shrunk:true}:{})};
    // Lot counters describe the assigned type, including fits after eviction.
    if(typeById.get(fit.type).spec.template)template_lots++;else fallback_lots++;
  }
  return {types,assign,dropped_specs,template_lots,fallback_lots,...samples};
}

function blocksFromSpec(spec) {
  const blocks=copy(spec.parts).map((p,index)=>({...p,index,name:index?p.role:'main',count:Math.ceil(p.storeys),ceiling:9}));
  // Independent depth/setback rolls can leave a return thinner than its wall
  // (Pueblo's rear wing can miss the main by .1 ft). Resolve these joints on
  // the copied volumes, before both roofs and walls are made. Surveyed map
  // partitions stay exact; the main and already attached volumes are anchors.
  for(const [i,b] of blocks.entries())if(b.place!=='map')for(const a of blocks.slice(0,i))if(a.place!=='map'){
    for(const axis of [0,1]){const other=1-axis;
      const attached=[0,2].some(end=>Math.abs(a.rect[axis+end]-b.rect[axis+2-end])<1e-6)
        &&Math.min(a.rect[other+2],b.rect[other+2])-Math.max(a.rect[other],b.rect[other])>0;
      if(attached)for(const end of [0,2])if(Math.abs(a.rect[other+end]-b.rect[other+end])<.5)b.rect[other+end]=a.rect[other+end];
    }
  }
  return blocks;
}
function roofSection(block,index) {
  const r=block.roof,ridge=r.ridge==='along'?'x':'y',span=ridge==='x'?block.rect[3]-block.rect[1]:block.rect[2]-block.rect[0];
  const s={id:'r'+index,roof:'r'+index,level:block.floor_ft>0?`V${index}L${block.count-1}`:'L'+(block.count-1),kind:['gambrel','saltbox'].includes(r.form)?'gable':r.form,
    rect:copy(block.rect),ridge,plate:block.floor_ft+(block.count-1)*9+(block.storeys%1?(r.form==='gambrel'?0:4.5):9),pitch:r.pitch,overhang:r.eave_ft,
    gutters:{x0:false,x1:false,y0:false,y1:false}};
  if(r.form==='gambrel'){
    s.pitch=Math.max(1,s.pitch);s.gambrel=gambrelFor(span,s.pitch);
  }
  if(r.form==='saltbox'){const sides=ridge==='x'?['y0','y1']:['x0','x1'];s.pitches={[sides[0]]:Math.max(1,r.pitch),[sides[1]]:Math.max(1,r.pitch*.5)};}
  if(s.kind==='shed')s.low_side=ridge==='x'?'y0':'x0';
  return s;
}
function gambrelFor(span,pitch){
  const lower_pitch=Math.min(30,Math.max(18,3*pitch));
  return {break_ft:Math.max(1,Math.min(12,.3*(span/2)*lower_pitch/12)),lower_pitch};
}
function ridgeHeight(s) {
  const span=s.ridge==='x'?s.rect[3]-s.rect[1]:s.rect[2]-s.rect[0];
  if(s.kind==='flat')return s.plate;
  if(s.gambrel)return s.plate+s.gambrel.break_ft+(span/2-s.gambrel.break_ft*12/s.gambrel.lower_pitch)*s.pitch/12;
  if(s.pitches){const [a,b]=Object.values(s.pitches);return s.plate+span*a*b/(12*(a+b));}
  return s.plate+span*s.pitch/(s.kind==='shed'?12:24);
}

// outline is accepted for callers; volumes come from spec.
export function specPlan(spec,{outline=rectangle(spec.parts[0].rect)}={}) {
  const problems=houseSpecProblems(spec);if(problems.length)throw Error('Invalid house spec: '+problems.join(', '));
  const blocks=blocksFromSpec(spec),solid=blocks,main=solid[0];
  const levels=[],walls=[],openings=[],porches=[],sections=solid.map(roofSection);
  const capRidge=s=>{
    const limit=ridgeHeight(sections[0])-.5;
    while(ridgeHeight(s)>limit&&s.pitch>1){s.pitch=Math.max(1,s.pitch-.25);
      if(s.gambrel){const span=s.ridge==='x'?s.rect[3]-s.rect[1]:s.rect[2]-s.rect[0];
        s.gambrel=gambrelFor(span,s.pitch);}
      if(s.pitches)for(const side of Object.keys(s.pitches))s.pitches[side]=Math.max(1,s.pitches[side]-.25);}
    s.plate-=Math.max(0,ridgeHeight(s)-limit);
    // Level ownership is assigned after the physical elevation bands exist.
  };
  for(let i=1;i<sections.length;i++){
    capRidge(sections[i]);
    if(blocks[i].floor_ft>0&&sections[i].plate-(blocks[i].floor_ft+(blocks[i].count-1)*9)<7){
      blocks[i].floor_ft=0;sections[i]=roofSection(blocks[i],i);capRidge(sections[i]);
    }
  }
  const colours=spec.colours,lower=materialRef(spec.cladding.lower,colours.wall),upper=materialRef(spec.cladding.upper,colours.wall);
  const split=spec.cladding.split==='none'?null:{height_ft:spec.cladding.split==='storey'?9:3,material:lower};
  const edgesByStorey=[];
  const reserve=(e,kind,at,width,extra={})=>{if(!e||width<=0)return false;
    if(at-width/2<.75||at+width/2>e.length-.75||e.placed.some(o=>Math.abs(o.at-at)<(o.width+width)/2+(kind==='door'||o.kind==='door'?2:1)))return false;
    e.placed.push({kind,at,width,...extra});return true;};
  function emit(e,o){const {a,dx,dy,wall}=e,shift=(a[0]-wall.from[0])*dx+(a[1]-wall.from[1])*dy;
    const sill=o.kind==='window'?2.5:0,height=o.kind==='window'?Math.min(spec.windows.height_ft,6):7;
    openings.push({...o,id:'o'+openings.length,wall:wall.id,at:o.at+shift,sill,head:sill+height});
  }
  let entry=null,groundEdges=[];
  // Trace the union in each physical height band. Merge a volume's vertical
  // runs across other volumes' floor breaks, so an entry has a full-height
  // wall and raised floors never create duplicate siding on the main block.
  const top=b=>b.floor_ft+(b.count-1)*9+(b.storeys%1?4.5:9);
  const cuts=[...new Set([0,...solid.flatMap(b=>[b.floor_ft,...Array.from({length:b.count},(_,k)=>b.floor_ft+k*9),top(b)])])].sort((a,b)=>a-b);
  const runs=[];
  for(let band=0;band<cuts.length-1;band++){
    const elevation=cuts[band],ceiling=cuts[band+1]-elevation,active=solid.filter(b=>top(b)>elevation+.001);
    if(!active.length)continue;
    for(const p of unionOutline(active.map(b=>b.rect),true)){const shell=shellLevel(p,band,ceiling);
    p.forEach((start,i)=>{
      const end=p[(i+1)%p.length],len=Math.hypot(end[0]-start[0],end[1]-start[1]),dx=(end[0]-start[0])/len,dy=(end[1]-start[1])/len;
      const axis=Math.abs(dx)>.9?0:1,delta=end[axis]-start[axis],cuts=[0,1];
      for(const block of active)for(const value of [block.rect[axis],block.rect[axis+2]]){const t=(value-start[axis])/delta;if(t>1e-6&&t<1-1e-6)cuts.push(t);}
      const ts=[...new Set(cuts)].sort((a,b)=>a-b),spans=[],point=t=>start.map((n,k)=>n+(end[k]-n)*t);
      // A remote volume's X/Y boundary is not a joint in this wall. Keep only
      // ownership changes, so a disappearing volume cannot repartition the
      // same physical wall at its roof line.
      ts.slice(1).forEach((t,j)=>{
        const lo=ts[j],mid=point((lo+t)/2);mid[0]-=dy*.1;mid[1]+=dx*.1;
        const owner=active.find(b=>inRect(b.rect,...mid))||main,previous=spans.at(-1);
        if(previous?.owner===owner)previous.t=t;else spans.push({lo,t,owner});
      });
      spans.forEach(({lo,t,owner})=>{
        const a=point(lo),b=point(t),length=len*(t-lo),original=shell.walls[i],front=dx>.9;
        const fp=original.footprint,foundation=elevation<owner.floor_ft;
        // Slice at real plan stations, rather than scaling the mitred ends
        // with the full edge length (which shifts a shared joint sideways).
        const slice=(a,b,t)=>{if(t===0)return a;if(t===1)return b;
          const v=point(t);v[1-axis]=a[1-axis];return v;};
        const from=slice(original.from,original.to,lo),to=slice(original.from,original.to,t),storey=Math.floor((elevation-owner.floor_ft)/9);
        const previous=runs.find(e=>e.owner===owner&&e.storey===storey&&e.foundation===foundation&&Math.abs(e.elevation+e.wall.height-elevation)<.001&&
          ((e.wall.from.every((n,k)=>Math.abs(n-from[k])<1e-6)&&e.wall.to.every((n,k)=>Math.abs(n-to[k])<1e-6))||
           // A lower neighbour changes the corner mitre at its roof line,
           // but not the continuing owner's physical wall span.
           (e.a.every((n,k)=>Math.abs(n-a[k])<1e-6)&&e.b.every((n,k)=>Math.abs(n-b[k])<1e-6))));
        if(previous){previous.wall.height+=ceiling;return;}
        const wall={...original,from,to,footprint:[slice(fp[0],fp[1],lo),slice(fp[0],fp[1],t),slice(fp[3],fp[2],t),slice(fp[3],fp[2],lo)]};
        if(foundation)wall.faces={left:{id:'patio_concrete'},right:{id:'patio_concrete'}};
        if(split&&spec.cladding.front_only)wall.cladding_split=!elevation&&front?copy(split):null;
        runs.push({a,b,length,dx,dy,owner,wall,front,placed:[],foundation,storey,elevation,outline:shell.level.outline});
      });
    });
  }
  }
  for(const elevation of [...new Set(runs.map(e=>e.elevation))].sort((a,b)=>a-b)){
    const atHeight=runs.filter(e=>e.elevation===elevation),remaining=[...new Set(atHeight.map(e=>e.owner))],groups=[];
    while(remaining.length){
      const connected=[remaining.shift()];let change=true;
      while(change){change=false;for(let i=0;i<remaining.length;i++)if(connected.some(a=>{
        const b=remaining[i],x=Math.min(a.rect[2],b.rect[2])-Math.max(a.rect[0],b.rect[0]),y=Math.min(a.rect[3],b.rect[3])-Math.max(a.rect[1],b.rect[1]);
        // A wall exposed above a lower garage still belongs to the raised
        // wing's storey, not the taller main's ceiling and floor outline.
        return (!elevation||a.floor_ft===b.floor_ft)&&x>=-.001&&y>=-.001&&(x>.001||y>.001);
      })){connected.push(remaining.splice(i--,1)[0]);change=true;}}
      groups.push(atHeight.filter(e=>connected.includes(e.owner)));
    }
    for(const edges of groups){
    const owners=[...new Set(edges.map(e=>e.owner))],raised=owners.find(b=>b.floor_ft>0&&elevation>=b.floor_ft&&Math.abs((elevation-b.floor_ft)%9)<.001);
    let id=raised?`V${raised.index}L${Math.round((elevation-raised.floor_ft)/9)}`:Math.abs(elevation%9)<.001?'L'+Math.round(elevation/9):'B'+elevation;
    if(levels.some(l=>l.id===id))id=`V${owners[0].index}${id}`;
    const level={id,name:'Level '+id,elevation,ceiling:Math.max(...edges.map(e=>e.wall.height)),outline:shellLevel(unionOutline(owners.map(b=>b.rect)),0).level.outline};
    if(edges.every(e=>e.owner.storeys%1&&e.storey===e.owner.count-1))level.half=true;
    if(!elevation&&split)level.materials={cladding_split:copy(split)};
    levels.push(level);
    for(const e of edges){Object.assign(e.wall,{id:`${id}:w${walls.length}`,level:id});walls.push(e.wall);}
    const storey=Math.floor(elevation/9);
    edgesByStorey.push({storey,edges});
    if(!elevation||elevation===main.floor_ft){
      if(!elevation)groundEdges=edges;
      const fronts=edges.filter(e=>e.front);
      let doorEdge=fronts.find(e=>e.owner===main&&!e.foundation&&e.length>=5);
      // Placement changes the position within the main street face.
      const g=!elevation&&spec.garage,garageBlock=g&&(g.part===null?main:blocks.find(b=>b.index===g.part));
      if(g&&garageBlock){
        const width=g.doors*g.width_ft+(g.doors-1)*2;
        const away=garageBlock.rect[0]+garageBlock.rect[2]>=main.rect[0]+main.rect[2]?1:-1;
        const sides=edges.filter(e=>e.owner===garageBlock&&Math.abs(e.dy)>.9&&Math.sign(e.dy)===away&&e.length>=width+4);
        const eligible=(garageBlock.side_entry&&sides.length?sides:fronts.filter(e=>e.owner===garageBlock&&e.length>=width+4));
        let e=eligible.find(e=>e!==doorEdge)||eligible[0];
        if(e===doorEdge){const alternate=fronts.find(f=>f!==e&&f.owner===main&&f.front&&f.length>=5);if(alternate)doorEdge=alternate;}
        if(e){let start=(e.length-width)/2;
          if(e===doorEdge){if(e.length>=width+9){start=2;}else e=null;}
          if(e)for(let j=0;j<g.doors;j++)reserve(e,'garage',start+j*(g.width_ft+2)+g.width_ft/2,g.width_ft,{style:({panel:'raised',carriage:'carriage',flush:'flat'})[g.style]});
        }
      }
      if(doorEdge){
        const desired=doorEdge.length*(spec.door.place==='offset'?1/3:spec.door.place==='side'?.2:.5);
        const options=[desired,...Array.from({length:Math.ceil(doorEdge.length*2)},(_,i)=>2.25+i*.5)];
        for(const e of [doorEdge,...edges.filter(e=>e!==doorEdge&&e.owner===main&&!e.foundation&&e.front).sort((a,b)=>Number(b.front)-Number(a.front)||b.length-a.length)]){
          const at=options.find(at=>reserve(e,'door',at,3,{style:spec.door.style}));if(at!==undefined){entry={e,at};break;}
        }
      }
    }
    for(const e of edges)for(const o of e.placed)emit(e,o);
  }
  }
  // Porches attach only to the main street face. Skip a segment
  // if its plan overlaps a garage aperture on that same facade.
  function porch(rect,kind='shed',axis=0,lowSide='y0'){
    const [x0,y0,x1,y1]=rect;
    if(x1-x0<3||y1-y0<2)return;
    if(openings.some(o=>{if(o.kind!=='garage')return false;
      const w=walls.find(w=>w.id===o.wall),len=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]),dx=(w.to[0]-w.from[0])/len,dy=(w.to[1]-w.from[1])/len;
      const cx=w.from[0]+dx*o.at,cy=w.from[1]+dy*o.at,hx=Math.abs(dx)*o.width/2+Math.abs(dy)*.5,hy=Math.abs(dy)*o.width/2+Math.abs(dx)*.5;
      return x1>cx-hx&&x0<cx+hx&&y1>cy-hy&&y0<cy+hy;
    }))return;
    const id='porch'+porches.length,width=axis?y1-y0:x1-x0,spans=Math.ceil((width-1)/10);
    const columns=kind==='stoop'?[]:Array.from({length:spans+1},(_,i)=>({at:axis
      ?[lowSide==='x1'?x1-.5:x0+.5,y0+.5+(width-1)*i/spans]:[x0+.5+(width-1)*i/spans,y0+.5],size:.5}));
    const floor=main.floor_ft||1,level=main.floor_ft?entry.e.wall.level:'L0';
    const stairs=main.floor_ft&&porches.length===0?[{id:id+'-steps',at:[Math.max(x0+2,Math.min(x1-2,entry.e.a[0]+entry.at)),y0],width_ft:4,riser_in:7,tread_in:11}]:[];
    porches.push({id,name:'Front porch',level,polygon:rectangle(rect),floor,columns,stairs,gutter:false});
    if(kind!=='stoop'){const s={id:id+'-roof',roof:id+'-roof',level,kind:kind==='portico'?'gable':'shed',rect:copy(rect),ridge:(kind==='portico')!==!!axis?'y':'x',plate:main.floor_ft+8,pitch:kind==='portico'?4:2,low_side:lowSide,overhang:.5,porch:true,support:{kind:'post',count:0},gutters:{x0:false,x1:false,y0:false,y1:false}};
      s.plate-=Math.max(0,ridgeHeight(s)-ridgeHeight(sections[0])+.5);sections.push(s);return s;}
  }
  // An elevated entry always has a landing, even when the kit rolls no porch.
  const entryPorch=spec.porch||(main.floor_ft?{kind:'stoop',depth_ft:4}:null);
  if(entryPorch&&entry){
    const front=groundEdges.filter(e=>e.front&&e.owner===main).sort((a,b)=>Number(b.owner===main)-Number(a.owner===main)||b.length-a.length)[0];
    const placement=entry.e.front?entry:front?{e:front,at:front.length/2}:null;
    if(placement){
    const {e,at}=placement,{a,dx}=e;
    if(dx>.9){const [x0,y0,x1]=main.rect,depth=entryPorch.depth_ft,kind=entryPorch.kind,cx=a[0]+at;
      const width=kind==='stoop'?6:kind==='portico'?Math.min(8,e.length-1):kind==='shed'?(x1-x0)*2/3:x1-x0;
      const centre=['stoop','portico'].includes(kind)?cx:(x0+x1)/2;
      const frontRoof=porch([Math.max(a[0],centre-width/2),a[1]-depth,Math.min(e.b[0],centre+width/2),a[1]],kind);
      const touches=side=>solid.slice(1).some(b=>Math.abs(b.rect[side==='left'?2:0]-(side==='left'?x0:x1))<.01&&Math.min(b.rect[3],main.rect[3])-Math.max(b.rect[1],y0)>0);
      if(kind==='wrap'&&(!touches('left')||!touches('right'))){
        const right=touches('left'),edge=right?x1:x0;
        const corner=porches.length;
        const cornerRoof=porch(right?[x1,y0-depth,x1+depth,y0]:[x0-depth,y0-depth,x0,y0],kind);
        const sideRoof=porch(right?[x1,y0,x1+depth,y0+(main.rect[3]-y0)/2]:[x0-depth,y0,x0,y0+(main.rect[3]-y0)/2],kind,1,right?'x1':'x0');
        if(cornerRoof&&sideRoof&&porches.length===corner+2){
          const joinsFront=frontRoof&&Math.abs(frontRoof.rect[right?2:0]-edge)<.01;
          const frontLeg=joinsFront?frontRoof:cornerRoof;
          if(joinsFront){
            sections.splice(sections.indexOf(cornerRoof),1); // Keep its floor; the legs cover its roof.
            const floor=porches[corner];
            floor.columns=floor.columns.filter(c=>Math.hypot(c.at[0]-(edge+(right?.5:-.5)),c.at[1]-(y0-depth+.5))>.01);
          }
          // Both sheds extend over the corner. The ordinary outside-corner
          // mitre keeps min(front plane, side plane), with one owner at ties.
          // Shared low-edge plate/pitch makes the two runs meet on a hip.
          frontLeg.rect[right?2:0]=edge+(right?depth:-depth);
          sideRoof.rect[1]=y0-depth;
          const plate=Math.min(frontLeg.plate,sideRoof.plate);
          for(const roof of [frontLeg,sideRoof])Object.assign(roof,{plate,pitch:2,roof:'wrap-roof',roof_group:'wrap-roof'});
        }
      }
    } else if(['stoop','portico'].includes(entryPorch.kind)){
      const {kind,depth_ft:depth}=entryPorch,width=Math.min(kind==='stoop'?6:8,e.length-1);
      const centre=[e.a[0]+e.dx*at,e.a[1]+e.dy*at],out=e.dy>0?1:-1;
      const xs=[centre[0],centre[0]+out*depth],ys=[centre[1]-width/2,centre[1]+width/2];
      porch([Math.min(...xs),ys[0],Math.max(...xs),ys[1]],kind,1,out>0?'x1':'x0');
    }
  }
  }
  // Sections reference a real physical band after ridge caps, including offsets.
  for(const [i,section] of sections.entries()){if(section.porch)continue;
    const owned=runs.filter(e=>e.owner.index===i&&!e.foundation&&e.elevation<=section.plate+.001)
      .sort((a,b)=>b.storey-a.storey||a.elevation-b.elevation);
    section.level=owned[0]?.wall.level||levels[0].id;}
  const chimneys=[];
  let chimneyWall=null;
  if(spec.chimney){const s=sections[0],[x0,y0,x1,y1]=main.rect,cx=(x0+x1)/2,cy=(y0+y1)/2,ridge=s.ridge==='x';
    const place=spec.chimney.place;
    if(place==='ridge')chimneys.push({at:ridge?[x0+(x1-x0)/3,cy]:[cx,y0+(y1-y0)/3],size_ft:[2.5,2]});
    else {
      // Street-facing y0 is never a candidate. Try the requested face, the
      // opposite gable, then the remaining non-street faces, each just once.
      const right={at:[x1+1,ridge?cy:y0+(y1-y0)/3],axis:0};
      const left={at:[x0-1,ridge?cy:y0+(y1-y0)/3],axis:0};
      const back={at:[ridge?x0+(x1-x0)/3:cx,y1+1],axis:1};
      const side={at:[x0-1,cy],axis:0};
      const candidates=ridge?(place==='end_wall'?[right,left,back]:[back,right,left])
        :(place==='end_wall'?[back,left,right]:[side,back,left,right]);
      // A volume can put an ell or an entry at the old preferred point while
      // leaving room farther along that same exterior face.
      for(const face of [...candidates]){
        const along=1-face.axis,lo=main.rect[along]+2,hi=main.rect[along+2]-2;
        for(let value=lo;value<=hi;value+=2){const at=face.at.slice();at[along]=value;candidates.push({...face,at});}
      }
      const obstacles=[...solid.map(b=>b.rect),...porches.map(p=>bounds(p.polygon)),...sections.filter(s=>s.porch).map(s=>s.rect)];
      // Across-ridge dormers sit on the x0 slope from its wall line; keep a
      // stack (plus 1 ft) out from in front of each one.
      for(const d of dormerSpans(s))if(d.across)obstacles.push([d.rect[0]-3,d.rect[1]-1,d.rect[2],d.rect[3]+1]);
      for(const candidate of candidates){
        const {at,axis}=candidate,along=1-axis,size_ft=axis?[4,2]:[2,4];
        const box=[at[0]-size_ft[0]/2,at[1]-size_ft[1]/2,at[0]+size_ft[0]/2,at[1]+size_ft[1]/2];
        if(box[along]<main.rect[along]-.05||box[along+2]>main.rect[along+2]+.05
          ||obstacles.some(rect=>[0,1].every(k=>Math.min(box[k+2],rect[k+2])-Math.max(box[k],rect[k])>.05)))continue;
        const face=at[axis]<main.rect[axis]?main.rect[axis]:main.rect[axis+2];
        // Garage and entry spans already exist; a stack must not displace them.
        if(openings.some(o=>{const w=walls.find(w=>w.id===o.wall);
          if(Math.abs(w.from[axis]-face)>.3||Math.abs(w.to[axis]-face)>.3)return false;
          const length=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
          const centre=w.from[along]+(w.to[along]-w.from[along])*o.at/length;
          return Math.abs(centre-at[along])<3+o.width/2+(o.kind==='door'?2:1);
        }))continue;
        chimneyWall={axis,face,at};
        chimneys.push({at,size_ft});break;
      }
    }
    for(const c of chimneys)Object.assign(c,{id:'chimney',top_ft:2.5,material:materialRef(spec.chimney.material,colours.wall),cap:true});
  }
  // Windows fall around the chosen stack on every storey. Garage/entry and
  // porch placement are complete before choosing it, so none can be lost.
  for(const {storey,edges} of edgesByStorey){
    if(chimneyWall){const {axis,face,at}=chimneyWall;
      for(const e of edges){
        if(Math.abs(e.a[axis]-face)>.05||Math.abs(e.b[axis]-face)>.05)continue;
        const centre=(at[0]-e.a[0])*e.dx+(at[1]-e.a[1])*e.dy;
        // Reserve the 4-ft stack plus 1 ft each side, across split edges and
        // on every storey. Reservations are never emitted as openings.
        if(centre+3>0&&centre-3<e.length)e.placed.push({kind:'chimney',at:centre,width:6});
      }
    }
    for(const e of edges){
      const {length,owner,front}=e,w=spec.windows;if(e.foundation)continue;
      const half=owner.storeys%1&&owner.count-1===e.storey;
      const width=w.width_ft,slot=w.paired?2*width+.5:width,spacing=Math.max(w.spacing_ft,slot+2)*(front?1:2);
      if(!half&&e.wall.height>=2.5+Math.min(w.height_ft,6)){const n=Math.max(0,Math.floor((length-3-slot)/spacing)+1);
        for(let i=0;i<n;i++){const at=length/2+(i-(n-1)/2)*spacing;
          if(at-slot/2<1.5||at+slot/2>length-1.5||e.placed.some(o=>Math.abs(o.at-at)<(o.width+slot)/2+1.5))continue;
          const ats=w.paired?[at-width/2-.25,at+width/2+.25]:[at];
          // Reserve a pair as a single slot; its two panes have the specified .5-ft gap.
          for(const pos of ats)e.placed.push({kind:'window',at:pos,width,...(front&&w.shutters?{shutters:{style:w.shutters}}:{})});
        }
      }
      for(const o of e.placed.filter(o=>o.kind==='window'))emit(e,o);
    }
  }
  function dormerSpans(s){
    if(!spec.dormers)return [];
    const [x0,y0,x1,y1]=s.rect,across=s.ridge==='y',length=across?y1-y0:x1-x0,span=across?x1-x0:y1-y0;
    const depth=span/2,width=Math.min(6,length/(spec.dormers.count+1)-2);
    if(width<3||depth<3)return [];
    return Array.from({length:spec.dormers.count},(_,i)=>{const c=(across?y0:x0)+length*(i+1)/(spec.dormers.count+1);
      return {across,width,rect:across?[x0,c-width/2,x0+depth,c+width/2]:[c-width/2,y0,c+width/2,y0+depth]};});
  }
  if(spec.dormers){
    const s=sections[0],width=Math.min(6,(s.ridge==='y'?s.rect[3]-s.rect[1]:s.rect[2]-s.rect[0])/(spec.dormers.count+1)-2);
    const pitch=Math.max(1,Math.min(6,(ridgeHeight(s)-s.plate-1)*24/Math.max(3,width)));
    for(const [i,{across,rect}] of dormerSpans(s).entries()){
      const d={id:'d'+i,roof:s.roof,level:s.level,rect,ridge:across?'x':'y',kind:spec.dormers.form,plate:s.plate,pitch,low_side:across?'x0':'y0',overhang:.25,dormer_of:copy(s.rect),gutters:{x0:false,x1:false,y0:false,y1:false}};
      d.plate-=Math.max(0,ridgeHeight(d)-ridgeHeight(s)+1);sections.push(d);
    }
  }
  return {schema:'chauffeur.twin.plan/2',units:'ft',materials:{},site:{},neighbourhoodType:{id:spec.kit,volume:true},buildings:[{
    id:'neighbour',name:'Neighbour house',position:[0,0],rotation:0,base:0,levels,walls,openings,rooms:[],porches,chimneys,
    roof:{sections,extensions:[]},roofs:[],materials:{siding:upper,roof:materialRef(spec.roof_material,colours.roof,true),
      trim:{id:'painted_trim',color:colours.trim},door:{id:'painted_trim',color:colours.door}},furniture:[],lights:[]}]};
}

export function typePlan(type, picks=null, main=null) {
  let plan,natural=type.spec.template?type.template.natural_bricks:undefined;
  if(type.spec.template){
    const template=type.template,kept=new Set(type.spec.optional);
    const removed=new Set(template.optional.filter(o=>!kept.has(o.id)).flatMap(o=>o.records));
    // Optional groups name ordinary plan record ids, including nested roof
    // sections, porch columns and openings. Preserve all other plan fields.
    const prune=value=>{
      if(Array.isArray(value))return value.filter(r=>!r||typeof r!=='object'||!removed.has(r.id)).map(prune);
      if(value&&typeof value==='object')for(const key of Object.keys(value))value[key]=prune(value[key]);
      return value;
    };
    plan=stretchPlan(template.plan,template,type.spec.delta);
    // These paths are into the compiled plan, before optional records are pruned.
    for(const path of template.accent_finishes||[]){
      const ref=path.reduce((value,key)=>value?.[key],plan);
      if(typeof ref?.color!=='string')continue;
      ref.color=ref.color.toLowerCase();
      ref.accent=true;
    }
    plan=prune(plan);
    const building=plan.buildings[0];
    // A trace can supply a street finish for the default household concrete.
    if(template.street_slab){
      const foundation=building.foundation;
      foundation.materials={...foundation.materials,slab:{...template.street_slab,accent:true}};
    }
    const materials=building.materials||{};
    for(const [role,colour]of Object.entries({siding:'wall',trim:'trim',door:'door',roof:'roof'})){
      const ref=materials[role];if(ref&&!ref.accent)ref.color=UNTINTED_MATERIALS.includes(ref.id)?'#ffffff':type.spec.colours[colour];
    }
  }else plan=specPlan(type.spec,{outline:type.record.outline});
  if(picks && Object.keys(picks).length){
    // Parts belong to the authored house, before stretch and optional pruning.
    // The viewer passes the light-file measurement; standalone callers use the
    // same authored dimensions and retain every optional piece to measure it.
    if(!main&&type.spec.template)main=planMainFinishes(typePlan({...type,template:type.template,spec:{...type.spec,delta:[0,0],optional:type.template.optional.map(o=>o.id)}}));
    replacePlanMaterials(plan,picks,main);
    // Another brick chosen for one house does not take the plan's paint.
    if(natural)for(const part of ['wall','roof']){
      const id=KIT_MATERIALS[picks[part]],old=main?.[part];
      if(old?.accent&&id!==old.id&&UNTINTED_MATERIALS.includes(id))natural={...natural,[id]:[...natural[id]||[],old.accent]};
    }
  }
  plan.neighbourhoodType={id:type.id,own:!!type.own,...(type.spec.template?{}:{volume:true}),...(natural?{naturalBricks:natural}:{})};plan.buildings[0].id=type.id;return plan;
}

// Work on the fresh stretched plan only. Fixed colours are part of finish
// identity; masonry below the house and chimney records are never traversed.
export function replacePlanMaterials(plan,picks,main=null) {
  for(const b of plan.buildings){
    const original=main||planMainFinishes(plan,b);
    const change=(value,context='')=>{
      if(!value||typeof value!=='object')return;
      if(Array.isArray(value)){value.forEach(v=>change(v,context));return;}
      if(context==='foundation'&&/brick|stone/.test(value.id||''))return;
      for(const part of ['wall','roof']){
        const target=KIT_MATERIALS[picks[part]],old=original[part];
        if(target&&old&&value.id===old.id&&(value.accent?value.color?.toLowerCase():null)===old.accent){
          value.id=target;value.part=part;
        }
      }
      for(const [key,v]of Object.entries(value)){
        if(['chimneys','furniture','lights','openings','rooms'].includes(key))continue;
        if(key==='foundation'&&/brick|stone/.test(v?.material?.id||v?.materials?.slab?.id||''))continue;
        change(v,context==='foundation'?context:key);
      }
    };
    change(b);
  }
}

// Used by standalone plan callers; the viewer supplies its authored light-file
// measurements, which also include the cut openings and tiny porch surfaces.
export function planMainFinishes(plan,b=plan.buildings[0]) {
  const rows=[];
  const add=(role,level,ref,area)=>{
    if(!(area>0))return;
    const r=resolveSurfaceMaterial(plan,{building:b,level,role,ref,preserveAccent:true}).ref;
    rows.push({slot:{slot:role==='roof'?'roof':'cladding',id:r.id,...(r.accent?{accent:r.color}:{})},area});
  };
  for(const w of b.walls||[]){
    if(!w.exterior)continue;
    const l=b.levels.find(l=>l.id===w.level),length=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
    const split=w.cladding_split||l?.materials?.cladding_split,height=w.height??l?.ceiling??9;
    const lower=Math.min(height,split?.height_ft||0);
    add('siding',l,split?.material,length*lower);
    add('siding',l,w.faces?.right||w.faces?.left||w.materials?.siding,length*(height-lower));
  }
  for(const r of b.roof?.sections||[]){
    const l=b.levels.find(l=>l.id===r.level),rect=r.rect;
    if(rect)add('roof',l,r.materials?.roof,(rect[2]-rect[0])*(rect[3]-rect[1]));
  }
  const wallIds=new Set(WALL_MATERIALS.map(key=>KIT_MATERIALS[key]));
  const largest=slot=>{
    const groups=new Map();
    for(const row of rows){
      if(row.slot.slot!==slot||slot==='cladding'&&!wallIds.has(row.slot.id))continue;
      const key=JSON.stringify([row.slot.id,row.slot.accent||null]);
      const g=groups.get(key)||{key,id:row.slot.id,accent:row.slot.accent||null,area:0};g.area+=row.area;groups.set(key,g);
    }
    const g=[...groups.values()].sort((a,b)=>b.area-a.area||a.key.localeCompare(b.key))[0];
    return g&&{id:g.id,accent:g.accent};
  };
  const measured={wall:largest('cladding'),roof:largest('roof')};
  for(const [part,role]of [['wall','siding'],['roof','roof']])if(!measured[part]){
    const ref=b.materials?.[role]||plan.materials?.[role];
    measured[part]=ref&&{id:ref.id,accent:ref.accent?ref.color?.toLowerCase():null};
  }
  return measured;
}
