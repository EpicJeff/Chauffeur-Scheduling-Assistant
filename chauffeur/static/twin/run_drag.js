import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { buildKitchenRuns } from './kitchen_run_geometry.js';
import { runFrame, islandFrame, runSpan, runTop, runFit } from './kitchen_runs.js';
import { createPieceVisibility } from './twin_visibility.js';
import { offsetSurfaceUvs } from './twin_library.js';

// Geometry and materials belong to different lifetimes: a gesture owns only
// its new buffers, and borrows the exact settled slot materials.
export function createRunDrag({building,run,parent,parts,partsFor=()=>parts,boxGeometry,tier}){
  const island=run.kind==='island',f=island?islandFrame(building,run):runFrame(building,run);
  if(!f?.room||!parent)return null;
  // The public level registry points to a domain wrapper; its local child
  // carries this building's position, base elevation and yaw.
  const levelKey=`${building.id}:${f.room.level}`;
  parent=parent.children.find(g=>g.userData.levelKey===levelKey)||parent;
  const level=building.levels.find(l=>l.id===f.room.level),finishes=new Map(),sourceParts=new Map();
  const collect=r=>{
    const slots=new Map();for(const o of partsFor(r.id)){const slot=o.userData.bakePart?.replace(/^kitchen-run-/,'');if(slot)slots.set(slot,{finish:o.material,ref:o.userData.surfaceRef,source:o});}
    finishes.set(r.id,slots);sourceParts.set(r.id,partsFor(r.id));
  };
  for(const r of building.runs||[])collect(r);
  const group=new THREE.Group(),content=new THREE.Group();group.name='run-drag';group.add(content);
  const geometries=new Set();
  const ctx={THREE,boxGeometry,bakeMatrix:(g,m)=>g.applyMatrix4(m),
    mergeParts:parts=>{const gs=parts.map(g=>g.index?g.toNonIndexed():g),g=mergeGeometries(gs);for(const p of new Set([...parts,...gs]))p.dispose();return g;},
    settledFinish:(slot,r)=>{const slots=finishes.get(r.id);return slots?.get(slot)||slots?.get('box')||slots?.values().next().value;},
    mesh:(p,g,m,_unused,seed,ref,part)=>{
      offsetSurfaceUvs(g,m,seed);
      const slot=part.replace(/^kitchen-run-/,''),src=finishes.get(activeRun)?.get(slot)?.source?.geometry;
      for(const [name,attr] of Object.entries(src?.attributes||{}))if(!g.attributes[name]&&attr.count===g.attributes.position.count)g.setAttribute(name,attr.clone());
      const o=new THREE.Mesh(g,m);o.castShadow=true;o.receiveShadow=true;p.add(o);geometries.add(g);return o;
    },
    tagPart:o=>o,use:(_piece,_kind,id)=>{activeRun=id;},batch(){},buildApplianceModel(){}};
  let activeRun=run.id;
  buildKitchenRuns(ctx,{building,runs:[run],level,group:content,tier,seed:`${building.id}:${level.id}:kitchen-run`});
  // Preserve imported appliance leaves and their LOD policy. Their buffers
  // and materials are borrowed too, and never enter gesture disposal.
  const pose=(b,r)=>{
    const f=r.kind==='island'?islandFrame(b,r):runFrame(b,r);if(!f)return new THREE.Matrix4();
    const at=r.kind==='island'?f.centre:f.face,angle=r.kind==='island'?(r.rotation||0)*Math.PI/180:Math.atan2(f.along[1],f.along[0]);
    return new THREE.Matrix4().makeRotationY(angle).setPosition(at[0],f.floor,-at[1]);
  };
  const copyModels=(b,r)=>{
    const seen=new Set(),before=building.runs.find(n=>n.id===r.id);if(!before)return;
    const delta=pose(b,r).multiply(pose(building,before).invert());
    for(let o of sourceParts.get(r.id)||[]){
      let lod=null;for(let a=o.parent;a&&a!==parent;a=a.parent)if(a.isLOD)lod=a;
      if(!lod&&o.userData.bakePart!=='kitchen-run-model')continue;
      o=lod||o;if(seen.has(o))continue;seen.add(o);
      const copy=o.clone(),matrix=new THREE.Matrix4();
      if(o.parent){o.updateWorldMatrix(true,false);parent.updateWorldMatrix(true,false);matrix.copy(parent.matrixWorld).invert().multiply(o.matrixWorld);}
      else matrix.copy(o.matrix);
      matrix.premultiply(delta);matrix.decompose(copy.position,copy.quaternion,copy.scale);
      copy.traverse(o=>{o.userData={};});content.add(copy);
    }
  };
  copyModels(building,run);
  const pivot=island?[...f.centre]:[...f.face];
  content.position.set(-pivot[0],-f.floor,pivot[1]);group.position.set(pivot[0],f.floor,-pivot[1]);
  const visibility=createPieceVisibility();visibility.set([run.id],[]);visibility.apply(parent);parent.add(group);
  const shape=r=>JSON.stringify(Object.fromEntries(Object.entries(r).filter(([k])=>!['at','rotation','host'].includes(k))));
  const baseShape=shape(run),span=island?null:runSpan(building,run),top=island?null:runTop(building,run);
  return {group,
    update(b,r){
      if(!r||shape(r)!==baseShape||JSON.stringify(r.host)!==JSON.stringify(run.host))return false;
      if(!island){
        const next=runSpan(b,r),nextTop=runTop(b,r);
        if(JSON.stringify(next.widths_in)!==JSON.stringify(span.widths_in)||Math.abs(next.hi_ft-next.lo_ft-(span.hi_ft-span.lo_ft))>1e-6
          ||JSON.stringify(nextTop)!==JSON.stringify(top))return false;
        // A fill run's probe moves independently of its drawn start.
        const delta=run.fill?(next.lo_ft-span.lo_ft):(r.at-run.at);
        group.position.set(pivot[0]+f.along[0]*delta,f.floor,-pivot[1]-f.along[1]*delta);
      }else{
        group.position.set(r.at[0],f.floor,-r.at[1]);group.rotation.y=((r.rotation||0)-(run.rotation||0))*Math.PI/180;
      }
      group.updateMatrixWorld(true);return true;
    },
    fit:(b,r)=>runFit(b,r),
    // Shape/host changes need the ordinary complete kitchen build, including
    // corner neighbours. Stage it in the gesture so Escape can discard it
    // without paying for a second settle or disturbing the authored scene.
    preview(b){
      group.removeFromParent();visibility.restore();
      content.clear();for(const g of geometries)g.dispose();geometries.clear();
      const runs=b.runs.filter(r=>(r.kind==='island'?islandFrame(b,r)?.room?.level:runFrame(b,r)?.room?.level)===level.id);
      content.position.set(0,0,0);group.position.set(0,0,0);group.rotation.set(0,0,0);
      buildKitchenRuns(ctx,{building:b,runs,level,group:content,tier,seed:`${building.id}:${level.id}:kitchen-run`});
      for(const r of runs)copyModels(b,r);
      visibility.set(runs.map(r=>r.id),[]);visibility.apply(parent);parent.add(group);group.updateMatrixWorld(true);
    },
    dispose(){group.removeFromParent();visibility.restore();for(const g of geometries)g.dispose();},
  };
}
