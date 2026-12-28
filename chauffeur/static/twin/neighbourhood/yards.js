// Map-foot yard placement. No renderer, DOM, storage or household planting state.
import { typePlan } from './types.js';
import { woodMix } from './plants.js';
import { porchStairFootprint, porchStairFrame } from '../porch_stairs.js';
const plans=new WeakMap(),neighbours=new WeakMap();
// Broad phase stays page-local and immutable for a map envelope. Full polygon
// tests still make the decision; a dense street never scans every other house
// for every shrub trial.
function* prepareMap(data){
 if(neighbours.has(data))return;const bins=new Map();
 for(const house of data.houses||[]){const xs=house.outline.map(p=>p[0]),ys=house.outline.map(p=>p[1]);
  for(let x=Math.floor(Math.min(...xs)/64);x<=Math.floor(Math.max(...xs)/64);x++)for(let y=Math.floor(Math.min(...ys)/64);y<=Math.floor(Math.max(...ys)/64);y++){const k=x+':'+y;if(!bins.has(k))bins.set(k,[]);bins.get(k).push(house);}
  yield;
 }neighbours.set(data,bins);
}
function neighbourCollision(data,p,r,id){
 const bins=neighbours.get(data);
 for(let x=Math.floor((p[0]-r)/64);x<=Math.floor((p[0]+r)/64);x++)for(let y=Math.floor((p[1]-r)/64);y<=Math.floor((p[1]+r)/64);y++)for(const h of bins.get(x+':'+y)||[])if(h.id!==id&&touches(p,h.outline,r))return true;
 return false;
}
const hash=s=>{let n=2166136261;for(const c of String(s))n=Math.imul(n^c.charCodeAt(0),16777619);return n>>>0;};
const random=s=>hash(s)/4294967296;
const area=p=>p.reduce((s,a,i)=>{const b=p[(i+1)%p.length];return s+a[0]*b[1]-b[0]*a[1];},0);
const inside=(p,r)=>{let hit=false;for(let i=0,j=r.length-1;i<r.length;j=i++){const a=r[i],b=r[j];if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])hit=!hit;}return hit;};
const distance=(p,a,b)=>{const dx=b[0]-a[0],dy=b[1]-a[1],l=dx*dx+dy*dy,t=l?Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/l)):0;return Math.hypot(p[0]-a[0]-dx*t,p[1]-a[1]-dy*t);};
const touches=(p,r,margin)=>inside(p,r)||r.some((a,i)=>distance(p,a,r[(i+1)%r.length])<=margin);
const rectangle=r=>[[r[0],r[1]],[r[2],r[1]],[r[2],r[3]],[r[0],r[3]]];
const point=(e,u,v)=>e.a.map((a,i)=>a+e.u[i]*u+e.n[i]*v);
const box=(e,lo,hi,depth)=>[point(e,lo,0),point(e,hi,0),point(e,hi,depth),point(e,lo,depth)];
function edge(a,b,outline){const length=Math.hypot(b[0]-a[0],b[1]-a[1]),u=[(b[0]-a[0])/length,(b[1]-a[1])/length],n=[u[1],-u[0]];
 const mid=a.map((v,i)=>(v+b[i])/2+n[i]*.1);if(inside(mid,outline))n.forEach((v,i)=>n[i]=-v);return {a,b,u,n,length,windows:[]};}
// Same XY action as reflected geometry followed by batch.js's positive-Y
// compose: (x,height,-y), scale/FT, rotate, translate. Building pose is baked first.
export function yardTransform(p,fit={},building={}){
 const a=(building.rotation||0)*Math.PI/180,c=Math.cos(a),s=Math.sin(a),pos=building.position||[0,0];
 const x=(c*p[0]-s*p[1]+pos[0])*(fit.mirror?-1:1)*(fit.scale?.[0]??1),y=(s*p[0]+c*p[1]+pos[1])*(fit.scale?.[1]??1);
 const r=fit.rotation||0,cr=Math.cos(r),sr=Math.sin(r),o=fit.position||[0,0];return [o[0]+cr*x-sr*y,o[1]+sr*x+cr*y];
}
export function yardLayout(record,fit,type,building=null){
 const walls=[],solids=[],clearances=[];let front;
 const addPolygon=(polygon,bed=false)=>{if(!polygon?.length)return;solids.push(polygon);if(bed)polygon.forEach((a,i)=>walls.push(edge(a,polygon[(i+1)%polygon.length],polygon)));};
 if(type&&fit){
  let b=building||plans.get(type);if(!b){b=typePlan(type).buildings[0];plans.set(type,b);}
  const tx=p=>yardTransform(p,fit,b),levels=b.levels||[],bottom=Math.min(...levels.map(l=>l.elevation||0));
  const ground=levels.filter(l=>(l.elevation||0)<=bottom+4),ids=new Set(ground.map(l=>l.id));
  const outlines=ground.map(l=>l.outline.map(tx));outlines.forEach(p=>addPolygon(p));
  const f0=yardTransform([0,0],fit),f1=yardTransform([0,-1],fit);front=f1.map((v,i)=>v-f0[i]);const fl=Math.hypot(...front);front=front.map(v=>v/fl);
  for(const w of b.walls||[]){if(!ids.has(w.level)||w.exterior===false)continue;
   const outline=outlines[ground.findIndex(l=>l.id===w.level)];const e=edge(tx(w.from),tx(w.to),outline);e.thickness=(w.thickness||.5)*Math.max(...fit.scale)/2;
   if(w.footprint)addPolygon(w.footprint.map(tx));
   const len=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]),scale=e.length/len;
   for(const o of (b.openings||[]).filter(o=>o.wall===w.id)){
    const at=o.at*scale,width=o.width*scale;
    if(o.kind==='window')e.windows.push({at,width,sill:(b.base||0)+(levels.find(l=>l.id===w.level)?.elevation||0)+(o.sill||0)});
    else if(['door','garage','slider','french'].includes(o.kind)){
     clearances.push({polygon:box(e,at-width/2-1.5,at+width/2+1.5,1.5),pad:0});
     clearances.push({polygon:box(e,at-(o.kind==='garage'?width/2:2),at+(o.kind==='garage'?width/2:2),o.kind==='garage'?25:20),pad:0});
    }
   }walls.push(e);
  }
  for(const porch of [...(b.porches||[]),...(b.decks||[]),...(b.rooms||[]).filter(r=>r.kind==='porch'||r.kind==='deck')]){
   addPolygon(porch.polygon?.map(tx),true);
   for(const stair of porch.stairs||[]){const room={...porch,kind:porch.kind||'porch'},poly=porchStairFootprint(b,room,stair,porch,0),frame=porchStairFrame(b,room,stair);
    if(poly)clearances.push({polygon:poly.map(tx),pad:1.5});
    if(poly&&frame){const a=tx(poly[3]),z=tx(poly[2]),n0=tx(frame.a),n1=tx(frame.a.map((v,i)=>v+frame.out[i])),n=n1.map((v,i)=>v-n0[i]),nl=Math.hypot(...n);const e=edge(a,z,porch.polygon.map(tx));e.n=n.map(v=>v/nl);clearances.push({polygon:box(e,-1.5,e.length+1.5,20),pad:0});}
   }
  }
  for(const c of b.chimneys||[]){const [w,d]=c.size_ft||[2,2];addPolygon(rectangle([c.at[0]-w/2,c.at[1]-d/2,c.at[0]+w/2,c.at[1]+d/2]).map(tx));}
  for(const solid of b.solids||[])addPolygon((solid.polygon||solid.footprint||[]).map(tx));
 }else{
  const outline=record.outline;addPolygon(outline);outline.forEach((a,i)=>walls.push(edge(a,outline[(i+1)%outline.length],outline)));front=walls[record.front||0].n;
  for(const o of record.openings||[]){if(o.storey)continue;const e=walls[o.edge],at=o.at_ft,width=o.width_ft;if(!e)continue;
   if(o.kind==='window')e.windows.push({at,width,sill:o.sill_ft});
   else {clearances.push({polygon:box(e,at-width/2-1.5,at+width/2+1.5,1.5),pad:0});clearances.push({polygon:box(e,at-(o.kind==='garage'?width/2:2),at+(o.kind==='garage'?width/2:2),o.kind==='garage'?25:20),pad:0});}
  }
  const s=record.stoop;if(s){const e=walls[s.edge];clearances.push({polygon:box(e,s.at_ft-s.width_ft/2,s.at_ft+s.width_ft/2,s.depth_ft),pad:1.5});clearances.push({polygon:box(e,s.at_ft-Math.max(2,s.width_ft/2),s.at_ft+Math.max(2,s.width_ft/2),s.depth_ft+20),pad:0});}
 }
 return {walls:walls.filter(e=>e.n[0]*front[0]+e.n[1]*front[1]>.55),solids,clearances,front};
}
export function* yardPlantSteps({record,fit,type,plan,aspects=[],mix,latitude,data={},rect,radiusFt=data.radius_ft??450,centre=[0,0]}={}){
 const layout=yardLayout(record,fit,type,plan?.buildings?.[0]),{walls,solids,clearances,front}=layout,shrubs=[],trees=[];
 yield;
 yield* prepareMap(data);
 const allowed=(p,r,crown=r,stageWidth=crown)=>{
  if(Math.hypot(p[0]-centre[0],p[1]-centre[1])+stageWidth>radiusFt)return false;
  if(rect&&touches(p,rectangle(rect),r))return false;
  if(solids.some(poly=>touches(p,poly,crown+.05))||clearances.some(c=>touches(p,c.polygon,r+c.pad)))return false;
  if(neighbourCollision(data,p,crown,record.id))return false;
  if((data.cover||[]).some(c=>c.kind==='water'&&(inside(p,c.rings[0])&&!c.rings.slice(1).some(r=>inside(p,r))||c.rings.some(ring=>ring.some((a,i)=>distance(p,a,ring[(i+1)%ring.length])<=r)))))return false;
  return !(data.roads||[]).some(road=>road.points.slice(1).some((b,i)=>distance(p,road.points[i],b)<=road.width_ft/2+3+r));
 };
 const frontLength=walls.reduce((s,e)=>s+e.length,0),density=Math.max(.5,Math.min(1,(record.shrubs?.length||0)*10/frontLength));
 function shrubAt(e,u,look,id,minimum=false){
  const aspect=aspects[look]??1;
  // Include windows touched by the foliage, rather than just by its centre.
  let window=false,sill=Infinity;for(const w of e.windows)if(Math.abs(w.at-u)<w.width/2+5.5*aspect/2){window=true;sill=Math.min(sill,w.sill);}
  let h=minimum?(window?1.5:3.5):(window?1.5+1.5*random(id):3.5+2*random(id));h=Math.min(h,sill+.25);if(h<1.5)return null;
  let r=h*aspect/2,p=point(e,u,r+(e.thickness||0)+.2+(minimum?0:.35*random(id+':depth')));
  let valid=allowed(p,r);if(!valid&&window&&h>1.5){h=1.5;r=h*aspect/2;p=point(e,u,r+(e.thickness||0)+.2);valid=allowed(p,r);}
  if(minimum)return valid;
  return valid?{x:p[0],y:p[1],h,look,id,seed:random(id+':seed'),edge:0,yard:true,shrub:true}:null;
 }
 if(record.shrubs?.length)for(const [wi,e] of walls.entries()){
  // Measure free bed length at one-foot intervals using its smallest legal
  // foliage. Density is the saved record's style, applied to this free length.
  let free=0;for(let u=.5;u<e.length;u++){if(shrubAt(e,u,8,record.id+':free',true))free+=Math.min(1,e.length-u+.5);yield;}
  const target=free*density;let planted=0,u=.5,group=0;
  while(u<e.length-.5&&planted<target){
   const seed=record.id+':bed:'+wi+':'+group++,look=random(seed)<2/3?8:random(seed+':look')<.5?6:7,count=2+hash(seed+':count')%3;let accepted=0;
   for(let j=0;j<count&&u<e.length-.5&&planted<target;j++){
    const plant=shrubAt(e,u,look,hash(seed+':'+j));
    if(plant){shrubs.push(plant);accepted++;const width=plant.h*(aspects[look]??1)*.88;planted+=width;u+=Math.max(1,width);}
    else u+=.5;
    yield;
   }
   if(accepted)u+=1+random(seed+':gap')*2;
  }
 }
 // A narrow free interval can fall between the group's trial centres. Find
 // its smallest legal plant before leaving an otherwise plantable house bare.
 if(record.shrubs?.length&&!shrubs.length)search:for(const e of walls)for(let u=.5;u<e.length-.5;u+=.25){
  const windows=e.windows.filter(w=>Math.abs(w.at-u)<w.width/2+2),h=windows.length?1.5:3.5;
  if(windows.some(w=>h>w.sill+.25))continue;
  for(const look of [8,6,7]){const r=h*(aspects[look]??1)/2,p=point(e,u,r+(e.thickness||0)+.2);
   if(allowed(p,r)){const id=hash(record.id+':narrow-bed');shrubs.push({x:p[0],y:p[1],h,look,id,seed:random(id),edge:0,yard:true,shrub:true});break search;}
   yield;
  }
 }
 const keys=['oak','ash','aspen','pine'];let shares=keys.map(k=>Math.max(0,mix?.[k]||0));if(!shares.some(Boolean)){const auto=woodMix({latitude});shares=keys.map(k=>auto[k]);}const total=shares.reduce((a,b)=>a+b,0);
 for(const [i,[x,y,h]] of (record.trees||[]).entries()){
  const id=hash(record.id+':tree:'+i),seed=id/4294967296;let pick=seed*total,k=0;while(k<3&&pick>=shares[k])pick-=shares[k++];const look=k===0?(h>42?0:1):k===1?2:k===2?3:h>42?4:5;
  let p=[x,y];if(!allowed(p,3.5,h*.3,Math.max(h*.3,h*(aspects[look]??.75)/2))){
   p=null;const side=[-front[1],front[0]];
   for(let d=2;d<=radiusFt*2&&!p;d+=2)for(const [along,out] of [[d,0],[-d,0],[0,d],[d,d],[-d,d]]){const q=[x+side[0]*along+front[0]*out,y+side[1]*along+front[1]*out];if(allowed(q,3.5,h*.3,Math.max(h*.3,h*(aspects[look]??.75)/2))){p=q;break;}yield;}
  }if(p)trees.push({x:p[0],y:p[1],h,look,id,seed,edge:0,yard:true});
  yield;
 }
 return {shrubs,trees};
}
// Synchronous pure API for tools/tests; the view consumes the same generator
// with idle checkpoints, so cold/dense streets do not monopolise a task.
export function yardPlants(options){const steps=yardPlantSteps(options);let step;do{step=steps.next();}while(!step.done);return step.value;}
export const YARD_SHRUB_LIMITS=Object.freeze({low:160,medium:400,high:600,max:600});
