import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { buildKitchenRuns } from './kitchen_run_geometry.js';
import { runFrame, islandFrame, runSpan, runTop, runFit, runUpperCuts, runCorners } from './kitchen_runs.js';
import { createPieceVisibility } from './twin_visibility.js';
import { offsetSurfaceUvs, offsetSurfaceUvParts } from './twin_library.js';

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
  for(const r of building.runs||[])if((r.kind==='island'?islandFrame(building,r)?.room?.level:runFrame(building,r)?.room?.level)===level.id)collect(r);
  const group=new THREE.Group(),original=new THREE.Group(),fallback=new THREE.Group();group.name='run-drag';group.add(original,fallback);fallback.visible=false;
  let content=original,inFallback=false,mask='';
  const shared=parent.userData.runDragMaterials||{},uvParts=[];
  const geometries=new Set();
  const ctx={THREE,boxGeometry,bakeMatrix:(g,m)=>g.applyMatrix4(m),
    mergeParts:parts=>{const gs=parts.map(g=>g.index?g.toNonIndexed():g),g=mergeGeometries(gs);for(const p of new Set([...parts,...gs]))p.dispose();return g;},
    settledFinish:(slot,r)=>{
      const slots=finishes.get(r.id),own=slots?.get(slot);
      if(own)return own;
      const across=[...finishes.values()].map(s=>s.get(slot)).find(Boolean);
      const finish=across?.finish||shared[slot]||slots?.get('box')?.finish||[...finishes.values()].map(s=>s.get('box')?.finish).find(Boolean)||shared.hood;
      if(!finish)throw new Error(`No settled material for run slot ${slot}.`);
      const parsed=r.materials||{},ref=parsed[slot]??(['hood','top','back'].includes(slot)?parsed.box:null)??across?.ref;
      return {finish,ref};
    },
    mesh:(p,g,m,_unused,seed,ref,part)=>{
      if(ref?.uv)uvParts.push({geometry:g,material:m,seed,offset:ref.uv,key:JSON.stringify([seed,part,ref.uv])});
      else offsetSurfaceUvs(g,m,seed);
      const o=new THREE.Mesh(g,m);o.castShadow=true;o.receiveShadow=true;p.add(o);geometries.add(g);return o;
    },
    tagPart:o=>o,use(){},batch(){},buildApplianceModel(){}};
  // The settled per-run parts are in level-local feet. Clone all attributes,
  // including authored UV rotation/offset, before masking the static batches.
  for(const o of parts){
    if(!o.userData.bakePart?.startsWith('kitchen-run-')||o.userData.bakePart==='kitchen-run-model')continue;
    let model=false;for(let a=o.parent;a&&a!==parent;a=a.parent)model ||= !!a.isLOD;
    if(model)continue;
    const g=o.geometry.clone(),copy=new THREE.Mesh(g,o.material);
    copy.castShadow=o.castShadow;copy.receiveShadow=o.receiveShadow;content.add(copy);geometries.add(g);
  }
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
  const visibility=createPieceVisibility();
  const setMask=ids=>{
    const key=JSON.stringify(ids);if(key===mask)return;
    group.removeFromParent();visibility.set(ids,[]);visibility.apply(parent);parent.add(group);mask=key;
  };
  setMask([run.id]);
  const shape=r=>JSON.stringify(Object.fromEntries(Object.entries(r).filter(([k])=>!['at','rotation','host'].includes(k))));
  const baseShape=shape(run),span=island?null:runSpan(building,run),top=island?null:runTop(building,run);
  const eligibility=(b,r,s)=>{
    const corners=runCorners(b,{butts:true}),frame=r.kind==='island'?null:runFrame(b,r);
    return JSON.stringify({cuts:r.kind==='island'?[]:runUpperCuts(b,r).map(c=>({...c,lo_ft:Math.round((c.lo_ft-s.lo_ft)*1e6)/1e6,hi_ft:Math.round((c.hi_ft-s.lo_ft)*1e6)/1e6})),
      corners:corners.filter(c=>c.owner===r.id||c.other===r.id).map(c=>({...c,relative_ft:Math.round(c.corner.reduce((n,v,i)=>n+(v-frame.face[i])*frame.along[i],0)*1e6)/1e6})),issues:[...new Set(runFit(b,r,corners).map(i=>i.kind))].sort()});
  };
  const baseEligibility=eligibility(building,run,span);
  return {group,
    update(b,r){
      if(!r||shape(r)!==baseShape||JSON.stringify(r.host)!==JSON.stringify(run.host))return false;
      const next=island?null:runSpan(b,r);
      if(eligibility(b,r,next)!==baseEligibility)return false;
      if(!island){
        const nextTop=runTop(b,r);
        if(JSON.stringify(next.widths_in)!==JSON.stringify(span.widths_in)||Math.abs(next.hi_ft-next.lo_ft-(span.hi_ft-span.lo_ft))>1e-6
          ||JSON.stringify(nextTop)!==JSON.stringify(top))return false;
        // A fill run's probe moves independently of its drawn start.
        const delta=run.fill?(next.lo_ft-span.lo_ft):(r.at-run.at);
        group.position.set(pivot[0]+f.along[0]*delta,f.floor,-pivot[1]-f.along[1]*delta);
      }else{
        const centre=islandFrame(b,r).centre;group.position.set(centre[0],f.floor,-centre[1]);group.rotation.y=((r.rotation||0)-(run.rotation||0))*Math.PI/180;
      }
      if(inFallback){original.visible=true;fallback.visible=false;inFallback=false;setMask([run.id]);}
      group.updateMatrixWorld(true);return true;
    },
    fit:(b,r)=>runFit(b,r),
    // Shape/host changes need the ordinary complete kitchen build, including
    // corner neighbours. Stage it in the gesture so Escape can discard it
    // without paying for a second settle or disturbing the authored scene.
    preview(b){
      content=fallback;
      fallback.traverse(o=>{if(o.isMesh&&geometries.delete(o.geometry))o.geometry.dispose();});fallback.clear();
      original.visible=false;fallback.visible=true;inFallback=true;
      const runs=b.runs.filter(r=>(r.kind==='island'?islandFrame(b,r)?.room?.level:runFrame(b,r)?.room?.level)===level.id);
      content.position.set(0,0,0);group.position.set(0,0,0);group.rotation.set(0,0,0);
      buildKitchenRuns(ctx,{building:b,runs,level,group:content,tier,seed:`${building.id}:${level.id}:kitchen-run`});
      offsetSurfaceUvParts(uvParts.splice(0));
      for(const r of runs)copyModels(b,r);
      setMask(runs.map(r=>r.id));group.updateMatrixWorld(true);
    },
    dispose(){group.removeFromParent();visibility.restore();for(const g of geometries)g.dispose();},
  };
}
