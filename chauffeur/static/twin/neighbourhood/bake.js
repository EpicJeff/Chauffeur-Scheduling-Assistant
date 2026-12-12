import * as THREE from 'three';
import { mergeGeometries, mergeVertices, toCreasedNormals } from 'three/addons/utils/BufferGeometryUtils.js';
import { buildTwin, PICK_LAYER } from '../twin_generator.js';
import { disposeObject } from '../twin_library.js';
import { simplifyMesh } from '../lod_worker.js';
import { MeshoptSimplifier } from '../../vendor/meshoptimizer-1.3.0/meshopt_simplifier.js';

// Closed role allowlist, shared with task 13. Unknown roles never become walls.
const high = {
  siding:'cladding', cladding:'cladding', roof:'roof', trim:'trim', fascia:'trim',
  casing:'trim', window_frame:'trim', soffit:'trim', glass:'glass', pane:'glass',
  door:'door', garage_door:'garage', garage_hardware:'garage', base:'foundation',
  foundation:'foundation', foundation_wall:'foundation', foundation_cap:'foundation',
  patio_concrete:'porch', porch_floor:'porch', porch_ceiling:'porch',
  porch_post:'porch', porch_beam:'porch', railing:'porch', lattice:'porch', screen:'porch',
  column:'porch', stair_tread:'porch', stair_rail:'porch', support:'trim', underside:'porch',
};
export const SLOTS = Object.freeze({high:Object.freeze(high),low:Object.freeze(Object.fromEntries(
  Object.entries(high).map(([role,slot])=>[role,['cladding','foundation','porch','door','garage'].includes(slot)?'walls':slot])))});
// Metres, strict upper bounds. Roof perimeter fascia/eaves and structural rims
// are deliberately absent: even a short edge still closes the building shell.
export const B_DROP = Object.freeze([
  Object.freeze({parts:Object.freeze(['batten','corner_board','casing','window_frame','door_frame','sill','fascia_detail','trim']),roles:Object.freeze(['trim','casing','window_frame','fascia','siding','cladding']),maxExtent:1.5}),
  Object.freeze({parts:Object.freeze(['column','porch_post','railing','baluster','stair:rail','porch-sides-lower']),thickness:.2}),
  Object.freeze({parts:Object.freeze(['stair:nosing','step_nosing']),always:true}),
]);
const dropB = (part,role,size) => B_DROP.some(rule=>rule.parts.includes(part)&&(!rule.roles||rule.roles.includes(role))&&
  (rule.always||rule.maxExtent!==undefined&&Math.max(size.x,size.y,size.z)<rule.maxExtent||rule.thickness!==undefined&&Math.min(size.x,size.y,size.z)<rule.thickness));
const cancelled = signal => {if(signal?.aborted)throw Object.assign(new Error('Neighbour bake cancelled.'),{name:'AbortError'});};
const triangles = g => (g.index?.count||g.attributes.position.count)/3;
const disposeSlots = slots => Object.values(slots||{}).forEach(g=>g.dispose());
const now = () => performance.now();
const yieldFrame = signal => new Promise((resolve,reject)=>{
  cancelled(signal);
  let handle,timer;
  const finish=()=>{signal?.removeEventListener('abort',abort);globalThis.cancelIdleCallback?.(handle);clearTimeout(timer);try{cancelled(signal);resolve();}catch(e){reject(e);}};
  const abort=()=>{globalThis.cancelIdleCallback?.(handle);clearTimeout(timer);signal?.removeEventListener('abort',abort);reject(Object.assign(new Error('Neighbour bake cancelled.'),{name:'AbortError'}));};
  if(globalThis.requestIdleCallback){handle=requestIdleCallback(finish,{timeout:50});timer=setTimeout(finish,60);}else timer=setTimeout(finish,0);
  signal?.addEventListener('abort',abort,{once:true});
});

function excluded(object) {
  for(let o=object;o;o=o.parent){
    const d=o.userData;
    if(o.visible===false||['site','lights','gableCut'].includes(o.name)||d.viewingWalls==='cut'||d.ghost||d.effectFixture||d.fixtureModel||d.fixtureModelBatch||d.fireFlame||d.fireSmoke)return true;
    if(['room','furniture','light','fixture','effect','yard'].includes(d.kind))return true;
  }
  return false;
}
function sliceGeometry(object,start,count) {
  const src=object.geometry,g=new THREE.BufferGeometry();
  for(const [name,size]of [['position',3],['normal',3],['uv',2]]){
    const attr=src.attributes[name],values=new Float32Array(count*size);
    if(attr)for(let i=0;i<count;i++){
      const index=src.index?src.index.getX(start+i):start+i;
      for(let c=0;c<size;c++)values[i*size+c]=attr.getComponent(index,c);
    }
    g.setAttribute(name,new THREE.BufferAttribute(values,size));
  }
  // Garage skins are in their closed bind pose; bake that pose before world space.
  if(object.isSkinnedMesh){
    object.skeleton.update();const p=new THREE.Vector3();
    for(let i=0;i<count;i++){
      const index=src.index?src.index.getX(start+i):start+i;
      p.fromBufferAttribute(src.attributes.position,index);object.applyBoneTransform(index,p);
      g.attributes.position.setXYZ(i,p.x,p.y,p.z);
    }
  }
  if(!src.attributes.normal)g.computeVertexNormals();
  g.applyMatrix4(object.matrixWorld);g.computeBoundingBox();
  return g;
}

// Exported for focused filter tests; bakeType is the ownership boundary.
export function extractExterior(twin, plan, tier, {lod='source',byPart=false}={}) {
  const roles=SLOTS[tier==='low'?'low':'high'],pieces=new Map();
  const interior=new Set((plan.buildings||[]).flatMap(b=>{
    const walls=new Set((b.walls||[]).filter(w=>!w.exterior).map(w=>w.id));
    return [...walls,...(b.openings||[]).filter(o=>walls.has(o.wall)).map(o=>o.id)].map(id=>`${b.id}:${id}`);
  }));
  // Synthetic callers may have a single unnamed building.
  const insideIds=new Set((plan.buildings||[]).flatMap(b=>(b.walls||[]).filter(w=>!w.exterior).map(w=>w.id)));
  twin.root.updateMatrixWorld(true);
  try{
    twin.root.traverse(o=>{
      if(!o.isMesh||o.isInstancedMesh||!o.geometry?.attributes.position||o.layers.isEnabled(PICK_LAYER)||excluded(o))return;
      const total=o.geometry.index?.count||o.geometry.attributes.position.count;
      const ranges=o.userData.snapRanges||o.geometry.userData.snapRanges||[{...o.userData,start:0,count:total}];
      const groups=Array.isArray(o.material)?o.geometry.groups:[{start:0,count:total,materialIndex:0}];
      for(const range of ranges){
        if(range.ghost||['room','furniture','light','fixture','effect','yard'].includes(range.kind)||['ceiling','gutter'].includes(range.part||range.bakePart))continue;
        if(interior.has(`${range.buildingId}:${range.pieceId}`)||(!range.buildingId&&insideIds.has(range.pieceId)))continue;
        for(const group of groups){
          const material=Array.isArray(o.material)?o.material[group.materialIndex]:o.material;
          // Semantic parts retain their role even when the kit supplies a
          // fallback material (garage_door uses the ordinary door material).
          const part=range.part||range.bakePart||o.userData.part;
          // buildTwin caps lower walls .8 ft below the next floor, then fills
          // that band with mitred wall-footprint strips in the siding material.
          // Those exact rim pieces carry part=floor too; ordinary slab bodies
          // (interior_wall) and floor finishes must still be excluded.
          if(part==='floor'&&material?.name!=='siding')continue;
          const role=Object.hasOwn(roles,part)?part:material?.name;
          const slot=roles[role];if(!slot)continue;
          const start=Math.max(range.start,group.start,o.geometry.drawRange.start),end=Math.min(range.start+range.count,group.start+group.count,total,o.geometry.drawRange.start+o.geometry.drawRange.count);
          if(end-start<3)continue;
          const geometry=sliceGeometry(o,start,end-start),size=geometry.boundingBox.getSize(new THREE.Vector3());
          if(Math.max(size.x,size.y,size.z)<.3-1e-7){geometry.dispose();continue;}
          const semantic=range.bakePart||o.userData.bakePart||part;
          const kind=part==='floor'?'storey_rim':semantic==='batten'?'batten':
            ['siding','cladding'].includes(role)?'wall_skin':semantic||role;
          if(lod==='B'&&dropB(semantic||role,role,size)){geometry.dispose();continue;}
          geometry.userData.partKind=kind;
          const key=byPart?`${slot}/${kind}`:slot;
          if(!pieces.has(key))pieces.set(key,[]);pieces.get(key).push(geometry);
        }
      }
    });
    const result={};
    try{
      for(const [slot,parts]of pieces){
        const merged=mergeGeometries(parts,false);
        if(!merged)throw new Error(`Cannot merge neighbour slot ${slot}.`);
        try{
          result[slot]=mergeVertices(merged,1e-4);
          let start=0;
          result[slot].userData.partRanges=parts.map(g=>{const count=g.attributes.position.count;const range={kind:g.userData.partKind,start,count};start+=count;return range;});
        }finally{merged.dispose();}
      }
      return result;
    }catch(error){disposeSlots(result);throw error;}
  }finally{for(const parts of pieces.values())parts.forEach(g=>g.dispose());}
}

// Release attached resources, detached pick geometry and unused material-cache
// entries, once each. Textures obey the library's borrowed-map ownership rules.
export function disposeBuiltTwin(twin) {
  if(!twin||twin.root.userData.disposed)return;
  twin.fixtureModels?.dispose?.();
  for(const e of twin.buildings?.values()||[])for(const p of e.model.pendingFireplaceModels?.values()||[])p.cancel?.();
  const geometries=new Set(),materials=new Set(),detached=new Set();
  const collect=o=>{if(o.geometry)geometries.add(o.geometry);};
  twin.root.traverse(collect);
  const cache=new Set(twin.materials?.values()||[]);
  for(const e of twin.buildings?.values()||[]){
    for(const m of e.model.materials.values())cache.add(m);
    for(const registry of [e.model.pieces,e.model.pickObjects])for(const values of registry?.values()||[])
      for(const o of [].concat(values||[]))if(o?.traverse)detached.add(o);
    for(const g of e.model.postGeometry?.values()||[])if(g?.dispose)detached.add(g);
  }
  disposeObject(twin.root,{skipMaterials:materials});
  for(const o of detached){
    if(o.isBufferGeometry){if(!geometries.has(o)){o.dispose();geometries.add(o);}continue;}
    if(o.userData.disposed)continue;
    const fresh=[];o.traverse(c=>{if(c.geometry&&!geometries.has(c.geometry))fresh.push(c.geometry);});
    disposeObject(o,{keepGeometries:geometries,skipMaterials:materials});fresh.forEach(g=>geometries.add(g));
  }
  for(const m of cache)if(!materials.has(m)){materials.add(m);m.dispose();}
}

function workerSession(signal) {
  const urls=globalThis.window?.chfLodWorker;let worker,pending,serial=0,disabled=false;
  const close=()=>{worker?.terminate();worker=null;clearTimeout(pending?.timer);};
  const abort=()=>{close();pending?.reject(Object.assign(new Error('Neighbour bake cancelled.'),{name:'AbortError'}));pending=null;};
  signal?.addEventListener('abort',abort,{once:true});
  return {
    async run(mesh){
      cancelled(signal);if(disabled||!globalThis.Worker||!urls)return null;
      try{
        if(!worker){
          worker=new Worker(urls.worker,{type:'module',name:'neighbour-lods'});
          worker.onmessage=({data})=>{if(data.id!==pending?.id)return;const p=pending;pending=null;clearTimeout(p.timer);data.error?p.reject(new Error(data.error)):p.resolve(data);};
          worker.onerror=worker.onmessageerror=()=>pending?.reject(new Error('Neighbour LOD worker failed.'));
        }
        // Structured clone keeps the source usable if a worker fails and the
        // bounded main-thread fallback has to take over.
        return await new Promise((resolve,reject)=>{const id=++serial;pending={id,resolve,reject,timer:setTimeout(()=>reject(new Error('Neighbour LOD worker timed out.')),30000)};worker.postMessage({id,mesh,simplifierUrl:urls.simplifier});});
      }catch(error){close();pending=null;disabled=true;cancelled(signal);return null;}
    },
    dispose(){close();signal?.removeEventListener('abort',abort);},
  };
}
async function simplify(source,ratio,error,areaTolerance,session,signal,yieldWork) {
  // The generator deliberately splits every hard normal/UV seam. Welding all
  // attributes would lock the faces of every board and leave the house intact.
  // Build a position-welded topology for simplification only. Its averaged
  // attributes constrain collapse; output shading is rebuilt at 30° creases.
  const positions=source.attributes.position,normal=source.attributes.normal,uv=source.attributes.uv;
  const hashes=new Map(),remap=new Uint32Array(positions.count),points=[],normals=[],uvs=[],counts=[];
  for(let i=0;i<positions.count;i++){
    const p=[positions.getX(i),positions.getY(i),positions.getZ(i)],key=p.map(v=>Math.round(v*1e4)).join(',');
    let id=hashes.get(key);
    if(id===undefined){id=counts.length;hashes.set(key,id);points.push(...p);normals.push(0,0,0);uvs.push(0,0);counts.push(0);}
    remap[i]=id;counts[id]++;
    for(let c=0;c<3;c++)normals[id*3+c]+=normal.getComponent(i,c);
    for(let c=0;c<2;c++)uvs[id*2+c]+=uv.getComponent(i,c);
    if(i%2048===2047)await yieldWork();
  }
  for(let i=0;i<counts.length;i++){
    const length=Math.hypot(...normals.slice(i*3,i*3+3))||1;
    for(let c=0;c<3;c++)normals[i*3+c]/=length;
    for(let c=0;c<2;c++)uvs[i*2+c]/=counts[i];
  }
  const attributes={position:{array:Float32Array.from(points),itemSize:3},normal:{array:Float32Array.from(normals),itemSize:3},uv:{array:Float32Array.from(uvs),itemSize:2}};
  // Feet-scaled UVs otherwise outweigh geometric error on a small facade.
  // Keep both normal and UV constraints, weighted for metre-scale buildings.
  const mesh={indices:Uint32Array.from(source.index.array,v=>remap[v]),attributes,ratio,error,areaTolerance,weights:[.05,.05,.05,.01,.01],lockBorder:true,errorAbsolute:true};
  let result=await session.run(mesh);
  if(!result)result=await simplifyMesh(mesh,MeshoptSimplifier,yieldWork);
  cancelled(signal);
  const g=new THREE.BufferGeometry();
  try{
    g.setIndex(new THREE.BufferAttribute(result.indices,1));
    for(const [name,a]of Object.entries(attributes)){
      const values=new Float32Array(result.vertices.length*a.itemSize);
      for(let i=0;i<result.vertices.length;i++)for(let c=0;c<a.itemSize;c++)values[i*a.itemSize+c]=a.array[result.vertices[i]*a.itemSize+c];
      g.setAttribute(name,new THREE.BufferAttribute(values,a.itemSize));
    }
    const creased=toCreasedNormals(g,Math.PI/6);g.dispose();return creased;
  }catch(error){g.dispose();throw error;}
}

export async function bakeType(plan, kit, tier, {signal}={}) {
  cancelled(signal);
  let twin,source,A,B=plan.neighbourhoodType?.own?null:{},bParts,session;
  const stats={build_ms:0,extract_ms:0,simplify_ms:0,triangles:{source:{},A:{},B:B?{}:null},B_parts:B?{}:null};
  try{
    let start=now();twin=buildTwin(plan,kit,tier,{viewing:true});stats.build_ms=now()-start;
    await twin.ready;cancelled(signal);
    start=now();
    try{
      source=extractExterior(twin,plan,tier);
      if(B)bParts=extractExterior(twin,plan,tier,{lod:'B',byPart:true});
    }finally{disposeBuiltTwin(twin);}
    stats.extract_ms=now()-start;cancelled(signal);
    // A borrows source, including its authored normals. The returned dispose()
    // is the sole ownership boundary for source and both LODs, and is idempotent.
    A=source;
    if(B)session=workerSession(signal);
    const yieldWork=()=>yieldFrame(signal);
    for(const [slot,g]of Object.entries(source)){
      stats.triangles.source[slot]=triangles(g);stats.triangles.A[slot]=triangles(g);
    }
    start=now();
    // Merge by slot AND semantic kind before simplifying. Keeping these few
    // groups distinct preserves shell area checks and useful per-part counts.
    const simplified=new Map();
    try{
      for(const [key,g]of Object.entries(bParts||{})){
        await yieldWork();
        const [slot,kind]=key.split('/'),part=await simplify(g,.15,.05,.08,session,signal,yieldWork);
        if(!simplified.has(slot))simplified.set(slot,[]);
        simplified.get(slot).push({kind,geometry:part});
        stats.B_parts[kind]=(stats.B_parts[kind]||0)+triangles(part);
      }
      for(const [slot,parts]of simplified){
        B[slot]=mergeGeometries(parts.map(p=>p.geometry),false);
        if(!B[slot])throw new Error(`Cannot merge neighbour B slot ${slot}.`);
        let start=0;
        B[slot].userData.partRanges=parts.map(({kind,geometry})=>{const count=geometry.index?.count||geometry.attributes.position.count;const range={kind,start,count};start+=count;return range;});
        stats.triangles.B[slot]=triangles(B[slot]);
      }
    }finally{for(const parts of simplified.values())parts.forEach(p=>p.geometry.dispose());}
    stats.simplify_ms=B?now()-start:0;
    const sourceTriangles=Object.values(stats.triangles.source).reduce((a,b)=>a+b,0);
    stats.B_ratio=B?Object.values(stats.triangles.B).reduce((a,b)=>a+b,0)/sourceTriangles:null;
    let disposed=false;
    return {source,lods:[A,B],slots:Object.keys(source),stats,dispose(){
      if(disposed)return;disposed=true;disposeSlots(source);disposeSlots(B);
    }};
  }catch(error){disposeSlots(source);disposeSlots(B);throw error;}
  finally{disposeSlots(bParts);session?.dispose();disposeBuiltTwin(twin);}
}
