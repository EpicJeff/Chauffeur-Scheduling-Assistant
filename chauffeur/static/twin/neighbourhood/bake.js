import * as THREE from 'three';
import { mergeGeometries, mergeVertices } from 'three/addons/utils/BufferGeometryUtils.js';
import { buildTwin, buildTwinSteps, PICK_LAYER } from '../twin_generator.js';
import { disposeObject } from '../twin_library.js';
import { endKind } from '../twin_roof.js';
import { paintedBrick } from './types.js';

// Closed role allowlist, shared with task 13.
const high = {
  siding:'cladding', cladding:'cladding', chimney:'cladding', roof:'roof', trim:'trim', fascia:'trim',
  casing:'trim', window_frame:'trim', soffit:'trim', glass:'glass', pane:'glass',
  door:'door', door_hardware:'trim', garage_door:'garage', garage_hardware:'garage', base:'foundation',
  foundation:'foundation', foundation_wall:'foundation', foundation_cap:'foundation',
  patio_concrete:'porch', porch_floor:'porch', porch_ceiling:'porch',
  porch_post:'porch', porch_beam:'porch', railing:'porch', lattice:'porch', screen:'porch',
  column:'porch', stair_tread:'porch', stair_rail:'porch', support:'trim', underside:'porch',
};
export const SLOTS = Object.freeze({high:Object.freeze(high),low:Object.freeze(Object.fromEntries(
  Object.entries(high).map(([role,slot])=>[role,['cladding','foundation','porch','door','garage'].includes(slot)?'walls':slot])))});
const cancelled = signal => {if(signal?.aborted)throw Object.assign(new Error('Neighbour bake cancelled.'),{name:'AbortError'});};
const triangles = g => (g.index?.count||g.attributes.position.count)/3;
const disposeSlots = slots => Object.values(slots||{}).forEach(g=>g.dispose());
const now = () => performance.now();
function excluded(object) {
  for(let o=object;o;o=o.parent){
    const d=o.userData;
    if(o.visible===false||['site','lights','gableCut'].includes(o.name)||d.viewingWalls==='cut'||d.ghost||d.effectFixture||d.fixtureModel||d.fixtureModelBatch||d.fireFlame||d.fireSmoke)return true;
    if(d.kind==='room'&&d.bakePart==='porch-floor')continue;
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

// Put all upright lap courses at world height in feet. Repair U only
// where the original frame is measurable and does not follow the boards.
function alignLapCourses(geometry) {
  const {position,uv}=geometry.attributes;
  const ft=.3048;
  const origin=new THREE.Vector3(),edge=new THREE.Vector3(),other=new THREE.Vector3(),normal=new THREE.Vector3();
  for(let i=0;i<position.count;i+=3){
    origin.fromBufferAttribute(position,i);
    edge.fromBufferAttribute(position,i+1).sub(origin);
    other.fromBufferAttribute(position,i+2).sub(origin);
    normal.crossVectors(edge,other).normalize();
    if(Math.abs(normal.y)>1e-4)continue;
    const {x:nx,z:nz}=normal;
    const station=j=>(position.getX(j)*nz-position.getZ(j)*nx)/ft;
    const height=j=>position.getY(j)/ft;
    const a=i+1,b=i+2,dx=station(a)-station(i),dy=station(b)-station(i);
    const dz=height(a)-height(i),dw=height(b)-height(i),det=dx*dw-dy*dz;
    let repairU=false;
    if(Math.abs(det)>=1e-7){
      const u=uv.getX(a)-uv.getX(i),v=uv.getX(b)-uv.getX(i);
      const du=(u*dw-v*dz)/det, tilt=(dx*v-dy*u)/det;
      const s=uv.getY(a)-uv.getY(i),t=uv.getY(b)-uv.getY(i);
      const across=(s*dw-t*dz)/det, up=(dx*t-dy*s)/det;
      repairU=Math.max(Math.abs(Math.abs(du)-1),Math.abs(tilt),Math.abs(across),Math.abs(up-1))>=.004;
    }
    for(let j=i;j<i+3;j++)uv.setXY(j,repairU?station(j):uv.getX(j),height(j));
  }
}

function gableWindowIds(building) {
  const walls=new Map(building.walls?.filter(w=>w.exterior).map(w=>[w.id,w]));
  const levels=new Map(building.levels?.map(l=>[l.id,l]));
  return (building.openings||[]).filter(o=>{
    if(o.kind!=='window')return false;
    if(o.section)return !!o.gable;
    const w=walls.get(o.wall);
    const l=levels.get(w?.level);
    if(!l?.outline?.length)return false;
    return building.roof?.sections?.some(s=>{
      if(s.level!==w.level||!['gable','hip'].includes(s.kind)||l.elevation+o.head<=s.plate)return false;
      const ridge=s.ridge??'x',axis=ridge==='x'?0:1,along=1-axis;
      if(Math.min(w.from[along],w.to[along])>=s.rect[along+2]||
         Math.max(w.from[along],w.to[along])<=s.rect[along])return false;
      // Reversed wall carriers still belong to the end at their station.
      return [0,1].some(end=>{
        const station=s.rect[axis+2*end];
        return endKind(s,ridge+end)==='gable'&&Math.abs(w.from[axis]-station)<.001&&
          Math.abs(w.to[axis]-station)<.001;
      });
    });
  }).map(o=>`${building.id}:${o.id}`);
}

// Exported for focused filter tests; bakeType is the ownership boundary.
export function extractExterior(twin, plan, tier) {
  const roles=SLOTS[tier==='low'?'low':'high'],pieces=new Map();
  const tracedStreet=plan.neighbourhoodType&&!plan.neighbourhoodType.volume;
  const interior=new Set((plan.buildings||[]).flatMap(b=>{
    const walls=new Set((b.walls||[]).filter(w=>!w.exterior).map(w=>w.id));
    return [...walls,...(b.openings||[]).filter(o=>walls.has(o.wall)).map(o=>o.id)].map(id=>`${b.id}:${id}`);
  }));
  // Synthetic callers may have a single unnamed building.
  const windows=new Set((plan.buildings||[]).flatMap(b=>(b.openings||[]).filter(o=>o.kind==='window').map(o=>o.id)));
  const gableWindows=new Set(tracedStreet?(plan.buildings||[]).flatMap(gableWindowIds):[]);
  const insideIds=new Set((plan.buildings||[]).flatMap(b=>(b.walls||[]).filter(w=>!w.exterior).map(w=>w.id)));
  twin.root.updateMatrixWorld(true);
  try{
    twin.root.traverse(o=>{
      if(!o.isMesh||o.isInstancedMesh||!o.geometry?.attributes.position||o.layers.isEnabled(PICK_LAYER)||excluded(o))return;
      const total=o.geometry.index?.count||o.geometry.attributes.position.count;
      const ranges=o.userData.snapRanges||o.geometry.userData.snapRanges||[{...o.userData,start:0,count:total}];
      const groups=Array.isArray(o.material)?o.geometry.groups:[{start:0,count:total,materialIndex:0}];
      for(const range of ranges){
        if(range.ghost||range.kind==='room'&&range.bakePart!=='porch-floor'||
          ['furniture','light','fixture','effect','yard'].includes(range.kind)||['ceiling','gutter'].includes(range.part||range.bakePart))continue;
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
          const bakePart=range.bakePart||o.userData.bakePart;
          const materialRole=Object.hasOwn(roles,part)?part:Object.hasOwn(roles,bakePart)?bakePart:material?.name;
          const role=tracedStreet&&range.kind==='foundation'&&!roles[materialRole]?'foundation':materialRole;
          // Solid porch steps can inherit a finish whose name has no street role.
          const foundationStair=!roles[role]&&range.kind==='porch_stair'&&
            (bakePart==='stair:tread'||bakePart==='stair:riser');
          const slot=foundationStair?roles.foundation:roles[role];
          if(!slot)continue;
          const start=Math.max(range.start,group.start,o.geometry.drawRange.start),end=Math.min(range.start+range.count,group.start+group.count,total,o.geometry.drawRange.start+o.geometry.drawRange.count);
          if(end-start<3)continue;
          const semantic=range.bakePart||o.userData.bakePart||part;
          const kind=part==='floor'?'storey_rim':semantic==='batten'?'batten':
            ['siding','cladding'].includes(role)?'wall_skin':semantic||role;
          const geometry=sliceGeometry(o,start,end-start),size=geometry.boundingBox.getSize(new THREE.Vector3());
          const openingId=range.pieceId||o.userData.pieceId;
          // Roof and opening cuts can leave structural siding in tiny panels.
          // Keep those panels so the street bake cannot open a hole at the rake.
          const structural=range.kind==='wall'&&kind==='wall_skin'||
            tracedStreet&&(kind==='storey_rim'||semantic==='roof-step'||semantic==='gable-skin');
          // A narrow gable aperture can lose its glass or perimeter trim to the
          // small-detail cutoff. Those pieces close the same cut in the wall.
          const closesGable=range.kind==='opening'&&gableWindows.has(`${range.buildingId}:${openingId}`)&&
            (slot==='glass'||part==='window_frame'||part==='casing');
          if(!structural&&!foundationStair&&!closesGable&&Math.max(size.x,size.y,size.z)<.3-1e-7){geometry.dispose();continue;}
          geometry.userData.partKind=kind;
          geometry.userData.pieceId=range.kind==='opening'?`${range.buildingId}:${openingId}`:undefined;
          geometry.userData.openingId=slot==='glass'&&windows.has(openingId)?openingId:undefined;
          const id=material?.userData.materialId||material?.userData.bakeMaterialId||role;
          if(tracedStreet&&['wall_skin','storey_rim'].includes(kind)&&/^lap_siding_/.test(id))alignLapCourses(geometry);
          const accent=tracedStreet?material?.userData.neighbourAccent:undefined;
          const pickedPart=tracedStreet?material?.userData.neighbourPart:undefined;
          // Stair bodies that share the solid foundation resolve to the
          // foundation slot. The porch slot also contains posts and beams.
          const naturalFloor=!accent&&slot==='porch'&&
            (semantic==='porch-floor'||role==='porch_floor'||role==='stair_tread'||
              range.kind==='porch_stair'&&['stair:tread','stair:riser'].includes(semantic));
          geometry.userData.slot={slot,id,role:material?.userData.materialRole||material?.name||role,
            ...(pickedPart?{part:pickedPart}:{}),
            ...(accent?{accent,...(paintedBrick(plan.neighbourhoodType.naturalBricks,id,accent)?{painted:true}:{})}:naturalFloor?{naturalFloor}: {})};
          const key=JSON.stringify([...(accent?[slot,id,accent]:naturalFloor?[slot,id,'natural-floor']:[slot,id]),...(pickedPart?[pickedPart]:[])]);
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
          // Canonical ridge intersections can leave opposite sides a few
          // ulps apart. Remove only zero dust, retaining exact wall heights.
          // Deliberate Float32 contact fudge for the continuity check:
          // a sub-millimetre roof margin covers rounded eave edges;
          // mapped roofs cannot rely on seam strips to close those contacts.
          const positions=merged.attributes.position;
          for(let i=0;i<positions.array.length;i++){
            if(Math.abs(positions.array[i])<1e-8)positions.array[i]=0;
            if(parts[0].userData.slot.slot==='roof'&&i%3!==1)positions.array[i]*=1.0000002;
          }
          // Clipped lap faces need the finer weld to preserve their UV gradients.
          const lap=tracedStreet&&/^lap_siding_/.test(parts[0].userData.slot.id);
          result[slot]=mergeVertices(merged,lap?1e-6:1e-4);
          result[slot].userData.slot=parts[0].userData.slot;
          let start=0;
          result[slot].userData.partRanges=parts.map(g=>{const count=g.attributes.position.count;const range={kind:g.userData.partKind,openingId:g.userData.openingId,pieceId:g.userData.pieceId,start,count};start+=count;return range;});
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

// Source is LOD A. The caller owns it through this idempotent boundary.
// Each synchronous build/extraction is measured for task 14's scheduling work.
export async function bakeType(plan, kit, tier, {signal,pause,beforeExtract=async()=>{}}={}) {
  cancelled(signal);
  let twin,source;
  const stats={build_ms:0,extract_ms:0,dispose_ms:0,simplify_ms:0,triangles:{source:{},A:{}}};
  try {
    let start=now();
    if(pause){
      const steps=buildTwinSteps(plan,kit,tier,{viewing:true,exteriorBake:true});
      let step,label='start',active=0,last=now();stats.build_step_ms=0;
      try{
        do{
          cancelled(signal);
          const began=now();step=steps.next();const elapsed=now()-began;active+=elapsed;
          if(elapsed>stats.build_step_ms){stats.build_step_ms=elapsed;stats.build_step=String(label);}
          label=step.value;
          // The generator owns unfinished resources until it returns a twin;
          // return() below also releases them on an aborted pause.
          if(!step.done&&now()-last>=25){await pause();cancelled(signal);last=now();}
        }while(!step.done);
        twin=step.value;stats.build_ms=active;
      }finally{steps.return();}
    }else{twin=buildTwin(plan,kit,tier,{viewing:true,exteriorBake:true});stats.build_ms=now()-start;}
    await twin.ready;await beforeExtract();cancelled(signal);
    start=now();source=extractExterior(twin,plan,tier);stats.extract_ms=now()-start;
    cancelled(signal);
    for(const [key,g]of Object.entries(source))stats.triangles.source[key]=stats.triangles.A[key]=triangles(g);
    let disposed=false;
    return {source,slots:Object.fromEntries(Object.entries(source).map(([key,g])=>[key,g.userData.slot])),stats,
      dispose(){if(disposed)return;disposed=true;disposeSlots(source);}};
  } catch(error) {disposeSlots(source);throw error;}
  finally {const start=now();disposeBuiltTwin(twin);stats.dispose_ms=now()-start;}
}
