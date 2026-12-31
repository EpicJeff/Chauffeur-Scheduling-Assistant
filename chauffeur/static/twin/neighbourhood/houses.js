// Compact scenery in feet. No renderer, DOM, randomness or saved-plan mutations.
import { housePoint } from './contract.js';
import { planes, sectionHeight } from '../twin_roof.js';
import { distanceFromLot } from '../yard_bounds.js';
import { KIT_MATERIALS, UNTINTED_MATERIALS, FLAT_MATERIAL_COLOURS } from './types.js';
import { jitter } from './kit.js';
import {houseParts as colourParts, meshAreaFt2, pickedFinish} from './colours.js';

// Cache on the authored light meshes, shared by every quality and every lot.
const partCache=new WeakMap();
export function resolveHouseParts(meshes) {
  if(!partCache.has(meshes))partCache.set(meshes,colourParts(meshes.map(m=>({slot:m.slot,area:meshAreaFt2(m)}))));
  return partCache.get(meshes);
}
export const pickedColour=(slot,parts,picks)=>pickedFinish(slot,parts,picks).colour;
export const pickedSlot=(slot,parts,picks)=>{
  const {id}=pickedFinish(slot,parts,picks);
  return {...slot,id,...(slot.painted&&id!==slot.id?{painted:false}:{})};
};
export function exactTint(hex,reference=null,materialTint=null) {
  const base=reference?colour(reference):[1,1,1];
  return colour(hex).map((v,i)=>v/Math.max(1e-9,base[i]*(materialTint?.[i]??1)));
}

const EPS=1e-7;
const linear=n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4;
const colour=hex=>[1,3,5].map(i=>linear(parseInt(hex.slice(i,i+2),16)/255));
export function tint(finishHex,materialHex=null,mapped=false,materialTint=null,detailed=false) {
  const finish=colour(finishHex);
  if(!materialHex)return finish;
  const base=colour(materialHex);
  const ratios=finish.map((v,i)=>v/Math.max(1e-9,base[i]));
  // Detailed batches paint flat swatches directly; shell callers retain their
  // bounded correction. The mapped path below is shared and unchanged.
  if(!mapped)return detailed?ratios:ratios.map(v=>Math.max(.6,Math.min(1.4,v)));
  // Limit the map correction as a whole, then compensate for the material's
  // own tint. Black stays black because it has no hue to scale.
  const peak=Math.max(...ratios);
  // Neutral authored maps can need a ratio below .1 for ordinary roof colours.
  const scale=peak?Math.max(mapped==='authored'?0:.1,Math.min(6,peak))/peak:1;
  return ratios.map((v,i)=>v*scale/Math.max(1e-9,materialTint?.[i]??1));
}

// The texture loader emits the same event when it attaches a map or falls
// back to flat colour. Refresh only when the effective reference changes.
export function watchTintReference({material,colour,meanColor,authoredMap},update,{skipInitialUnmapped=false}={}) {
  if(!meanColor)return;
  let previous;
  function refresh() {
    // The mean is fixed, so a change in these channels changes mean × tint.
    const materialTint=material.map?material.color.toArray():null;
    if(materialTint?previous&&materialTint.every((v,i)=>v===previous[i]):previous===null)return;
    const skip=previous===undefined&&materialTint===null&&skipInitialUnmapped;
    previous=materialTint;
    if(!skip)update(materialTint?meanColor:colour,materialTint?(authoredMap?'authored':true):false,materialTint);
  }
  material.addEventListener('texturesattached',refresh);
  material.addEventListener('materialparamschange',refresh);
  refresh();
  return ()=>{
    material.removeEventListener('texturesattached',refresh);
    material.removeEventListener('materialparamschange',refresh);
  };
}
const value=(p,[x,y])=>p[0]*x+p[1]*y+p[2];
const mix=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*t);
const area=r=>r.reduce((s,p,i)=>{const q=r[(i+1)%r.length];return s+p[0]*q[1]-q[0]*p[1];},0)/2;
function centroid(r) {
  let x=0,y=0,a=0;
  for(let i=0;i<r.length;i++){const p=r[i],q=r[(i+1)%r.length],c=p[0]*q[1]-q[0]*p[1];a+=c;x+=(p[0]+q[0])*c;y+=(p[1]+q[1])*c;}
  return [x/(3*a),y/(3*a)];
}
export function houseGround(record,height) {return Math.min(...record.outline.map(p=>height(...p)),height(...centroid(record.outline)));}
function clip(poly,signed) {
  const out=[];
  for(let i=0;i<poly.length;i++){
    const a=poly[i],b=poly[(i+1)%poly.length],u=signed(a),v=signed(b);
    if(u>=-EPS)out.push(a);
    if((u>EPS&&v<-EPS)||(u<-EPS&&v>EPS))out.push(mix(a,b,u/(u-v)));
  }
  return out.filter((p,i,r)=>!i||Math.hypot(p[0]-r[i-1][0],p[1]-r[i-1][1])>EPS);
}
function hash(text){let h=2166136261;for(const c of text){h^=c.charCodeAt(0);h=Math.imul(h,16777619);}return h>>>0;}
function random(seed){let h=hash(seed);h=Math.imul(h^(h>>>16),0x85ebca6b);h=Math.imul(h^(h>>>13),0xc2b2ae35);return ((h^(h>>>16))>>>0)/4294967296;}
// Unpainted brick keeps its authored hue, including in the instance colour
// texture. A seeded, linear value multiply is bounded to +/-6% per house.
export function finishTint(finish,reference,id,seed,mapped=false,materialTint=null,detailed=false) {
  if(UNTINTED_MATERIALS.includes(id))return Array(3).fill(.94+.12*random(seed+':material-value'));
  return tint(finish,reference,mapped,materialTint,detailed);
}
export function accentTint(finish,reference,id,seed,amount,materialTint=null) {
  if(UNTINTED_MATERIALS.includes(id))return finishTint(finish,reference,id,seed);
  const authored=colour(jitter(finish,amount,seed+':accent'));
  if(!reference)return authored;
  const base=colour(reference);
  return authored.map((v,i)=>v/Math.max(1e-9,base[i]*(materialTint?.[i]??1)));
}
// Paint a person picked on brick multiplies the brick's own colours, as it does
// in the editor. `id` is the brick it was picked on, whatever it is drawn with.
export function brickPaint(finish,id,seed,amount,reference=null,materialTint=null) {
  const brick=colour(FLAT_MATERIAL_COLOURS[id]),base=reference?colour(reference):[1,1,1];
  return colour(jitter(finish,amount,seed+':accent')).map((v,i)=>v*brick[i]/Math.max(1e-9,base[i]*(materialTint?.[i]??1)));
}
// Shared finish roles for full batches and the packed Low meshes.
export const NEUTRAL_CONCRETE='#9d9991';
export const GLASS_COLOUR='#3a4651';
export function slotPaletteKey(slot,palette) {
  const porchTrim=slot.slot==='porch'&&slot.id==='painted_trim'&&!slot.accent&&!slot.naturalFloor;
  return slot.slot==='roof'?'roof':slot.slot==='door'&&palette.door?'door':['trim','door','garage'].includes(slot.slot)||porchTrim?'trim':'wall';
}
export function catalogueColour(value) {return typeof value==='string'?value:value?.meanColor||value?.colour||'#999999';}
export function slotFinish(slot,palette,colourFor=()=>null) {
  return slot.naturalFloor?catalogueColour(colourFor(slot.id,slot.role))
    :slot.slot==='foundation'&&slot.id==='painted_trim'?NEUTRAL_CONCRETE:palette[slotPaletteKey(slot,palette)];
}
export function slotColour(slot,palette,house,jitterAmount,colourFor) {
  if(slot.slot==='glass')return colour(GLASS_COLOUR);
  if(slot.naturalFloor&&!slot.accent)return colour(catalogueColour(colourFor(slot.id,slot.role)));
  if(slot.painted)return brickPaint(slot.accent,slot.id,house,jitterAmount??0);
  if(UNTINTED_MATERIALS.includes(slot.id)){
    const base=colour(FLAT_MATERIAL_COLOURS[slot.id]||catalogueColour(colourFor(slot.id,slot.role))),value=finishTint('#ffffff',null,slot.id,house);
    return base.map((v,i)=>v*value[i]);
  }
  if(slot.accent)return accentTint(slot.accent,null,slot.id,house,jitterAmount??0);
  // Brick bases and recorded base colours are handled above. A base clad in the
  // house's siding (porch pedestals) takes the wall paint; any other is concrete.
  if(slot.slot==='foundation'&&!/siding|batten|vinyl/.test(slot.id))return colour(NEUTRAL_CONCRETE);
  return tint(slotFinish(slot,palette,colourFor));
}
export const occupied = id => random(id+':occupied')<.35;
export function litWindows(id,windows) {
  return new Set(occupied(id)?windows.map((op,i)=>({op,rank:random(id+':window:'+i)}))
    .sort((a,b)=>a.rank-b.rank).slice(0,1+Math.floor(random(id+':lit-count')*3)).map(v=>v.op):[]);
}
const empty=()=>({positions:[],normals:[],uvs:[],colours:[],indices:[]});
function face(part,points,uvs,c) {
  if(points.length<3)return;
  const a=points[1].map((v,i)=>v-points[0][i]),b=points[2].map((v,i)=>v-points[0][i]);
  const n=[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],len=Math.hypot(...n);
  if(len<EPS)return;
  const start=part.positions.length/3;
  points.forEach((p,i)=>{part.positions.push(...p);part.normals.push(...n.map(v=>v/len));part.uvs.push(...uvs[i]);part.colours.push(...c);});
  for(let i=1;i<points.length-1;i++)part.indices.push(start,start+i,start+i+1);
}

// Lot-edge Low openings need a shorter reach now that yard-padding neighbours
// are retained. Without a lot, preserve the legacy 300 ft centre cutoff.
export function* houseParts(data,height,{radiusFt=450,rect=height.rect,centre,lotRect=null,tier='high',nearFt=200,lowOpeningsFt=lotRect?100:300,colourFor=()=>null,picksFor=()=>null}={}) {
  if(!rect)throw Error('Neighbourhood houses require rect');
  if(height.rect&&rect.some((v,i)=>v!==height.rect[i]))throw Error('rect option must match height.rect');
  centre??=[(rect[0]+rect[2])/2,(rect[1]+rect[3])/2];
  const radius=Math.max(0,Math.min(radiusFt,data.radius_ft)),high=tier!=='low';
  // Terrain padding is a blend surface, not part of the owner's lot. Keep
  // neighbours on that surface; only the actual lot excludes map houses.
  const exclusion=lotRect||rect;
  const result={parts:new Map(),trees:[],houses:0};
  // Internal replacement metadata is not part of the shell builder's value contract.
  Object.defineProperties(result,{ranges:{value:new Map()},records:{value:[]},drawn:{value:new Map()}});
  const part=key=>{if(!result.parts.has(key))result.parts.set(key,empty());return result.parts.get(key);};
  for(const record of data.houses||[]) {
    const pickedMaterials=picksFor(record.id)?.materials||{};
    const h=Object.keys(pickedMaterials).length?{...record,finish:{...record.finish,
      cladding:KIT_MATERIALS[pickedMaterials.wall]||record.finish.cladding,
      roof_material:KIT_MATERIALS[pickedMaterials.roof]||record.finish.roof_material}}:record;
    const outline=h.outline,ar=area(outline);
    if(Math.abs(ar)<EPS){yield;continue;}
    const mid=centroid(outline),over=Math.max(...h.sections.map(s=>s.overhang));
    // Keep the whole shell, including grown section corners on irregular plans.
    const roofCorners=h.sections.flatMap(sec=>{
      const [x0,y0,x1,y1]=sec.rect,o=sec.overhang;
      return [[x0-o,y0-o],[x1+o,y0-o],[x1+o,y1+o],[x0-o,y1+o]].map(p=>housePoint(h,p));
    });
    if(outline.some(p=>Math.hypot(p[0]-centre[0],p[1]-centre[1])+over>radius)||roofCorners.some(p=>Math.hypot(p[0]-centre[0],p[1]-centre[1])>radius)
        ||mid[0]>exclusion[0]&&mid[0]<exclusion[2]&&mid[1]>exclusion[1]&&mid[1]<exclusion[3]){yield;continue;}
    const starts=new Map([...result.parts].map(([key,p])=>[key,p.indices.length]));
    const vertexStarts=new Map([...result.parts].map(([key,p])=>[key,p.positions.length/3]));
    result.records.push(record);
    result.drawn.set(record.id,{wall:h.finish.cladding,roof:h.finish.roof_material});
    // Detail follows the lot edge, falling back to the stage centre without a lot.
    const distance=distanceFromLot(mid,lotRect,centre),detail=high&&distance<=nearFt;
    // Far high houses keep every opening (2 tris each) so backs never read blank;
    // only their trim borders, stoop and fine shell detail drop.
    const openings=h.openings.filter(op=>high||distance<=lowOpeningsFt&&op.edge===h.front);
    const base=houseGround(h,height),plate=Math.min(...h.sections.map(s=>s.plate));
    const wall=part('wall:'+h.finish.cladding),roof=part('roof:'+h.finish.roof_material);
    const picks={...(picksFor(h.id)?.colours||{})};
    if(UNTINTED_MATERIALS.includes(h.finish.cladding))delete picks.wall;
    if(UNTINTED_MATERIALS.includes(h.finish.roof_material))delete picks.roof;
    const wc=picks.wall?exactTint(picks.wall,colourFor(h.finish.cladding,'walls')):finishTint(h.finish.wall,colourFor(h.finish.cladding,'walls'),h.finish.cladding,h.id),rc=picks.roof?exactTint(picks.roof,colourFor(h.finish.roof_material,'roof')):finishTint(h.finish.roof,colourFor(h.finish.roof_material,'roof'),h.finish.roof_material,h.id),tc=colour(picks.trim||h.finish.trim);
    const angle=h.local.angle_deg*Math.PI/180,c=Math.cos(angle),s=Math.sin(angle);
    const local=p=>{const x=p[0]-h.local.origin[0],y=p[1]-h.local.origin[1];return [x*c+y*s,-x*s+y*c];};
    const world=(p,z)=>[p[0],base+z,-p[1]],roofWorld=(p,z)=>world(housePoint(h,p),z);
    // Edge coordinates also handle clockwise outlines without changing edge ids.
    function edgeFrame(i) {
      const a=outline[i],b=outline[(i+1)%outline.length],length=Math.hypot(b[0]-a[0],b[1]-a[1]),u=[(b[0]-a[0])/length,(b[1]-a[1])/length];
      const n=ar>0?[u[1],-u[0]]:[-u[1],u[0]];
      const at=(x,z,out=0)=>world([a[0]+u[0]*x+n[0]*out,a[1]+u[1]*x+n[1]*out],z);
      function quad(p,x0,x1,z0,z1,col,out=0){let ps=[at(x0,z0,out),at(x1,z0,out),at(x1,z1,out),at(x0,z1,out)],uv=[[x0,z0],[x1,z0],[x1,z1],[x0,z1]];if(ar<0){ps.reverse();uv.reverse();}face(p,ps,uv,col);}
      return {a,b,length,at,quad};
    }
    for(let i=0;i<outline.length;i++) {
      const e=edgeFrame(i),nx=Math.ceil(e.length/(detail?3.5:6)),nz=Math.ceil((plate+1)/8);
      for(let x=0;x<nx;x++)for(let z=0;z<nz;z++)e.quad(wall,e.length*x/nx,e.length*(x+1)/nx,-1+(plate+1)*z/nz,-1+(plate+1)*(z+1)/nz,wc);
      // Split at section boundaries and all plane crossings: linear top edges
      // then meet the twin roof exactly, including two-section cross gables.
      const a=local(e.a),b=local(e.b),cuts=[0,1];
      for(const sec of h.sections){
        for(let axis=0;axis<2;axis++)for(const v of [sec.rect[axis],sec.rect[axis+2]])if(Math.abs(b[axis]-a[axis])>EPS)cuts.push((v-a[axis])/(b[axis]-a[axis]));
        const ps=planes(sec);for(let j=0;j<ps.length;j++)for(let k=j+1;k<ps.length;k++){const d=ps[j].map((v,i)=>v-ps[k][i]),va=value(d,a),vb=value(d,b);if(Math.abs(va-vb)>EPS)cuts.push(va/(va-vb));}
      }
      const ts=[...new Set(cuts.filter(t=>t>=0&&t<=1))].sort((a,b)=>a-b);
      for(let j=1;j<ts.length;j++){
        const t0=ts[j-1],t1=ts[j],m=mix(a,b,(t0+t1)/2);
        const sec=h.sections.filter(sec=>m[0]>=sec.rect[0]-EPS&&m[0]<=sec.rect[2]+EPS&&m[1]>=sec.rect[1]-EPS&&m[1]<=sec.rect[3]+EPS);
        const top=t=>Math.max(plate,...sec.map(sec=>sectionHeight(sec,...mix(a,b,t))??plate));
        const z0=top(t0),z1=top(t1);if(Math.max(z0,z1)<=plate+EPS)continue;
        let ps=[e.at(e.length*t0,plate),e.at(e.length*t1,plate),e.at(e.length*t1,z1),e.at(e.length*t0,z0)],uv=[[e.length*t0,plate],[e.length*t1,plate],[e.length*t1,z1],[e.length*t0,z0]];
        // Collapse triangle tips before computing the flat normal.
        const ids=ps.map((_,i)=>i).filter((i)=>!i||Math.hypot(...ps[i].map((v,k)=>v-ps[i-1][k]))>EPS);ps=ids.map(i=>ps[i]);uv=ids.map(i=>uv[i]);
        if(Math.hypot(...ps[0].map((v,k)=>v-ps.at(-1)[k]))<EPS){ps.pop();uv.pop();}
        if(ar<0){ps.reverse();uv.reverse();}face(wall,ps,uv,wc);
      }
    }
    for(const sec of h.sections){
      const o=sec.overhang,[x0,y0,x1,y1]=sec.rect,r=[[x0-o,y0-o],[x1+o,y0-o],[x1+o,y1+o],[x0-o,y1+o]],ps=planes(sec);
      for(const p of ps){
        let poly=r;
        for(const q of ps)if(q!==p)poly=clip(poly,v=>value(q,v)-value(p,v));
        if(poly.length<3||Math.abs(area(poly))<EPS)continue;
        // Small edge segments give stable interpolation of normals/UVs at the
        // long, low-detail eaves without introducing a grid of internal cuts.
        const boundary=[];
        for(let i=0;i<poly.length;i++){const a=poly[i],b=poly[(i+1)%poly.length],n=detail?Math.ceil(Math.hypot(b[0]-a[0],b[1]-a[1])/6):1;for(let j=0;j<n;j++)boundary.push(mix(a,b,j/n));}
        const uv=v=>{const slope=Math.hypot(p[0],p[1]);return slope<EPS?v:[(-p[1]*v[0]+p[0]*v[1])/slope,(p[0]*v[0]+p[1]*v[1])/slope*Math.sqrt(1+slope*slope)];};
        const mid=centroid(poly);
        if(detail)for(let i=0;i<boundary.length;i++){const vs=[mid,boundary[i],boundary[(i+1)%boundary.length]];face(roof,vs.map(v=>roofWorld(v,value(p,v))),vs.map(uv),rc);}
        else face(roof,poly.map(v=>roofWorld(v,value(p,v))),poly.map(uv),rc);
        // Only section boundary edges get fascia, never ridges or hip seams.
        if(detail&&sec.kind!=='flat')for(let i=0;i<poly.length;i++){
          const a=poly[i],b=poly[(i+1)%poly.length];
          if(![0,1].some(axis=>[r[0][axis],r[2][axis]].some(v=>Math.abs(a[axis]-v)<EPS&&Math.abs(b[axis]-v)<EPS)))continue;
          const za=value(p,a),zb=value(p,b),len=Math.hypot(b[0]-a[0],b[1]-a[1]);
          face(part('trim'),[roofWorld(a,za-.6),roofWorld(b,zb-.6),roofWorld(b,zb),roofWorld(a,za)],[[0,0],[len,0],[len,.6],[0,.6]],tc);
        }
      }
      if(sec.kind==='flat')for(let i=0;i<4;i++){
        const a=r[i],b=r[(i+1)%4],len=Math.hypot(b[0]-a[0],b[1]-a[1]),inset=.5;
        const n=[-(b[1]-a[1])/len,(b[0]-a[0])/len],aa=a.map((v,k)=>v+n[k]*inset),bb=b.map((v,k)=>v+n[k]*inset);
        for(const [vs,uv] of [
          [[roofWorld(a,sec.plate),roofWorld(b,sec.plate),roofWorld(b,sec.plate+2),roofWorld(a,sec.plate+2)],[[0,0],[len,0],[len,2],[0,2]]],
          [[roofWorld(bb,sec.plate),roofWorld(aa,sec.plate),roofWorld(aa,sec.plate+2),roofWorld(bb,sec.plate+2)],[[0,0],[len,0],[len,2],[0,2]]],
          [[roofWorld(a,sec.plate+2),roofWorld(b,sec.plate+2),roofWorld(bb,sec.plate+2),roofWorld(aa,sec.plate+2)],[[0,0],[len,0],[len,inset],[0,inset]]]])face(wall,vs,uv,wc);
      }
    }
    // Pick from this house's visible windows, independently of doors/garages.
    // Separate stable salts keep occupancy, count and window choice uncorrelated.
    const windows=openings.filter(op=>op.kind==='window');
    const lit=litWindows(h.id,windows);
    for(const op of openings){
      const e=edgeFrame(op.edge),lo=Math.max(0,op.at_ft-op.width_ft/2),hi=Math.min(e.length,op.at_ft+op.width_ft/2),floor=op.storey*h.plate_ft,z0=floor+op.sill_ft,z1=Math.min(floor+h.plate_ft,z0+op.height_ft);
      if(hi<=lo||z1<=z0)continue;
      const col=op.kind==='window'?colour('#3a4651'):picks[op.kind==='garage'?'garage':'door']?colour(picks[op.kind==='garage'?'garage':'door']):op.kind==='garage'?tc:tc.map(v=>v*.6);
      e.quad(part(op.kind==='garage'?'trim':lit.has(op)?'opening-lit':'opening'),lo,hi,z0,z1,col,.02);
      if(detail){const t=.35,tr=part('trim');e.quad(tr,lo-t,lo,z0-t,z1+t,tc,.025);e.quad(tr,hi,hi+t,z0-t,z1+t,tc,.025);e.quad(tr,lo,hi,z0-t,z0,tc,.025);e.quad(tr,lo,hi,z1,z1+t,tc,.025);}
    }
    if(h.stoop&&detail){
      const st=h.stoop,e=edgeFrame(st.edge),lo=st.at_ft-st.width_ft/2,hi=st.at_ft+st.width_ft/2,d=st.depth_ft,z=st.height_ft;
      const vs=[e.at(lo,0),e.at(hi,0),e.at(hi,0,d),e.at(lo,0,d),e.at(lo,z),e.at(hi,z),e.at(hi,z,d),e.at(lo,z,d)];
      for(const ids of [[0,3,2,1],[4,5,6,7],[0,1,5,4],[1,2,6,5],[2,3,7,6],[3,0,4,7]]){
        const order=ar>0?[...ids].reverse():ids;
        face(part('trim'),order.map(i=>vs[i]),[[0,0],[st.width_ft,0],[st.width_ft,z],[0,z]],colour('#a7a39b'));
      }
    }
    h.trees.forEach(([x,y,z],i)=>result.trees.push([x,y,z,hash(h.id+':tree:'+i)/4294967296]));
    for(const [key,p]of result.parts){
      const start=starts.get(key)||0,count=p.indices.length-start;
      if(!count)continue;
      if(!result.ranges.has(key))result.ranges.set(key,[]);
      const first=vertexStarts.get(key)||0;
      result.ranges.get(key).push({house:h.id,start,count,first,vertices:p.positions.length/3-first,sourceKey:key});
    }
    result.houses++;yield;
  }
  return result;
}
