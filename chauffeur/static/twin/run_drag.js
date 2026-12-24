import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { buildKitchenRuns } from './kitchen_run_geometry.js';
import { TIERS } from './twin_tiers.js';
import { floorPiece, runFrame, islandFrame, runSpan, runTop, runFit, runUpperCuts, runCorners, lineSpan, hostSpan, lost, runOverlapNeighbours, satOverlapFt, wallRunFootprint, applianceHandleRight } from './kitchen_runs.js';
import { porchFireplace } from './porch_fireplaces.js';
import { createPieceVisibility } from './twin_visibility.js';
import { offsetSurfaceUvs, offsetSurfaceUvParts } from './twin_library.js';

// Geometry and materials belong to different lifetimes: a gesture owns only
// its new buffers, and borrows the exact settled slot materials.
export function createRunDrag({building,run,parent,parts,partsFor=()=>parts,boxGeometry,tier}){
  const detail=TIERS[tier]?.runDetail;
  const island=floorPiece(run),f=island?islandFrame(building,run):runFrame(building,run);
  if(!f?.room||!parent)return null;
  // The public level registry points to a domain wrapper; its local child
  // carries this building's position, base elevation and yaw.
  const levelKey=`${building.id}:${f.room.level}`;
  parent=parent.children.find(g=>g.userData.levelKey===levelKey)||parent;
  const level=building.levels.find(l=>l.id===f.room.level),finishes=new Map(),sourceParts=new Map(),settledFrames=new Map();
  const collect=r=>{
    const slots=new Map();for(const o of partsFor(r.id)){const slot=o.userData.bakePart?.replace(/^kitchen-run-/,'');if(slot)slots.set(o.userData.runFinishSlot||slot,{finish:o.material,ref:o.userData.surfaceRef,source:o});}
    finishes.set(r.id,slots);sourceParts.set(r.id,partsFor(r.id));
  };
  for(const r of building.runs||[]){
    const frame=floorPiece(r)?islandFrame(building,r):runFrame(building,r);
    if(r.id!==run.id&&frame)settledFrames.set(r.id,frame);
    if(frame?.room?.level===level.id)collect(r);
  }
  const group=new THREE.Group(),original=new THREE.Group(),fallback=new THREE.Group();group.name='run-drag';group.add(original,fallback);fallback.visible=false;
  let content=original,inFallback=false,mask='';
  const shared=parent.userData.runDragMaterials||{},uvParts=[];
  const geometries=new Set(),boxes=new Map();let activeRun=null;
  // Repeated fallback frames use the same cabinet dimensions. Keep immutable
  // unindexed box templates so each part needs one copy, rather than a fresh
  // BoxGeometry build followed by another copy during slot merging.
  const dragBox=(...dimensions)=>{
    const key=JSON.stringify(dimensions);
    if(!boxes.has(key)){
      const g=boxGeometry(...dimensions),flat=g.index?g.toNonIndexed():g;
      if(flat!==g)g.dispose();boxes.set(key,flat);
    }
    return boxes.get(key).clone();
  };
  const ctx={THREE,boxGeometry:dragBox,bakeMatrix:(g,m)=>g.applyMatrix4(m),
    mergeParts:parts=>{const gs=parts.map(g=>g.index?g.toNonIndexed():g),g=mergeGeometries(gs);for(const p of new Set([...parts,...gs]))p.dispose();return g;},
    settledFinish:(slot,r)=>{
      const slots=finishes.get(r.id),own=slots?.get(slot);
      if(own)return own;
      if(['hood','top','back'].includes(slot)&&slots?.has('box'))return slots.get('box');
      if(slot==='sink'&&!r.materials?.sink&&slots?.has('appliance'))return slots.get('appliance');
      const across=[...finishes.values()].map(s=>s.get(slot)).find(Boolean);
      const finish=across?.finish||shared[slot]||slots?.get('box')?.finish||[...finishes.values()].map(s=>s.get('box')?.finish).find(Boolean)||shared.hood;
      if(!finish)throw new Error(`No settled material for run slot ${slot}.`);
      const parsed=r.materials||{},ref=parsed[slot]??(slot==='sink'?parsed.appliance:['hood','top','back'].includes(slot)?parsed.box:null)??across?.ref;
      return {finish,ref};
    },
    mesh:(p,g,m,_unused,seed,ref,part)=>{
      if(ref?.uv)uvParts.push({geometry:g,material:m,seed,offset:ref.uv,key:JSON.stringify([seed,part,ref.uv])});
      else offsetSurfaceUvs(g,m,seed);
      const o=new THREE.Mesh(g,m);o.userData={pieceId:activeRun,bakePart:part};o.castShadow=true;o.receiveShadow=true;p.add(o);geometries.add(g);return o;
    },
    tagPart:o=>o,use:r=>{activeRun=r.id;},batch(){},
    buildApplianceModel:slot=>parent.userData.runDragModelPlacement?.(slot.element.model,slot)??null};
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
    const f=floorPiece(r)?islandFrame(b,r):runFrame(b,r);if(!f)return new THREE.Matrix4();
    const at=floorPiece(r)?f.centre:f.face,angle=floorPiece(r)?(r.rotation||0)*Math.PI/180:Math.atan2(f.along[1],f.along[0]);
    return new THREE.Matrix4().makeRotationY(angle).setPosition(at[0],f.floor,-at[1]);
  };
  const modelCopies=new Map();
  const copyModels=(b,r)=>{
    const key=content;let copies=modelCopies.get(key);if(!copies){copies=new Map();modelCopies.set(key,copies);}
    for(const copy of copies.get(r.id)||[])copy.removeFromParent();
    const nextCopies=[];copies.set(r.id,nextCopies);
    sourceParts.set(r.id,partsFor(r.id));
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
      copy.traverse(o=>{o.userData={};});content.add(copy);nextCopies.push(copy);
    }
  };
  copyModels(building,run);
  const pivot=island?[...f.centre]:[...f.face];
  content.position.set(-pivot[0],-f.floor,pivot[1]);group.position.set(pivot[0],f.floor,-pivot[1]);
  const visibility=createPieceVisibility();
  // Imports attach to the settled kitchen container (or level after a patch).
  // Remember additions even when they replace a placeholder without changing
  // the child count; unchanged frames only check this flag.
  let maskDirty=false,maskQueued=false,disposed=false,maskedIds=[],previewBuilding=building;
  const maskRoots=new Set([parent,...parent.children.filter(o=>o.userData.kitchenBatch)]);
  const onChildAdded=event=>{
    if(disposed||event.child===group)return;
    maskDirty=true;
    if(!maskQueued){maskQueued=true;queueMicrotask(()=>{maskQueued=false;if(!disposed&&maskDirty)refreshModels();});}
    if(event.child.userData.kitchenBatch&&!maskRoots.has(event.child)){
      maskRoots.add(event.child);event.child.addEventListener('childadded',onChildAdded);
    }
  };
  for(const root of maskRoots)root.addEventListener('childadded',onChildAdded);
  const setMask=ids=>{
    const key=JSON.stringify(ids);if(key===mask&&!maskDirty)return;
    group.removeFromParent();visibility.set(ids,[]);visibility.apply(parent);parent.add(group);mask=key;maskedIds=ids;maskDirty=false;
  };
  const refreshModels=()=>{
    // Refresh both groups: returning from a fallback must not resurrect a placeholder.
    visibility.restore();
    const previous=content;
    content=original;copyModels(building,run);
    if(inFallback){content=fallback;for(const id of maskedIds){const r=previewBuilding.runs.find(r=>r.id===id);if(r)copyModels(previewBuilding,r);}}
    content=previous;setMask(maskedIds);
  };
  setMask([run.id]);
  const shape=r=>JSON.stringify(Object.fromEntries(Object.entries(r).filter(([k])=>!['at','rotation','host'].includes(k))));
  const baseShape=shape(run),span=island?null:runSpan(building,run),top=island?null:runTop(building,run);
  const initialCorners=runCorners(building,{butts:true});
  const fixedCorners=initialCorners.filter(c=>c.owner!==run.id&&c.other!==run.id);
  const cornersFor=b=>island?fixedCorners:[...fixedCorners,...runCorners(b,{butts:true,involving:run.id,settledFrames})];
  const neighbours=corners=>corners.filter(c=>c.owner===run.id||c.other===run.id).flatMap(c=>[c.owner,c.other]);
  const initialNeighbours=[...neighbours(initialCorners),...runOverlapNeighbours(building,run,f,settledFrames)];
  const EPS=1e-6;
  const round=v=>Math.round(v*1e6)/1e6;
  let lastBuilding,lastRun,lastCorners,lastIssues,lastNeighbours;
  const eligibility=(b,r,s)=>{
    const corners=cornersFor(b),frame=floorPiece(r)?null:runFrame(b,r),spans=[];
    const add=span=>{if(span&&span[1]>s.lo_ft+EPS&&span[0]<s.hi_ft-EPS)spans.push(span.map(v=>round(v-s.lo_ft)));};
    if(frame){
      for(const o of b.openings||[])if(!lost(o))add(lineSpan(frame.line,o.wall,o.at-o.width/2,o.at+o.width/2));
      for(const o of b.fireplaces||[])if(!lost(o)){
        const half=porchFireplace(o).width_ft/2;add(hostSpan(frame.line,o,o.at-half,o.at+half));
      }
      for(const o of b.runs||[])if(o.id!==r.id&&!floorPiece(o)&&!lost(o)&&hostSpan(frame.line,o,0,0)){
        const f=settledFrames.get(o.id)||runFrame(b,o);if(f)add(hostSpan(frame.line,o,f.left_ft,f.right_ft));
      }
      for(const end of [frame.line.start,frame.line.end])if(end>s.lo_ft+EPS&&end<s.hi_ft-EPS)add([end,end]);
    }
    lastBuilding=b;lastRun=r;lastCorners=corners;lastIssues=runFit(b,r,corners,{buttsIncluded:true});
    // A wall run has no island issue of its own, but can change an island's
    // red geometry. Include those dependants in transform eligibility too.
    lastNeighbours=runOverlapNeighbours(b,r,frame,settledFrames);
    let fp=null;const footprint=()=>fp||=(floorPiece(r)?islandFrame(b,r).footprint:wallRunFootprint(r,frame));
    const islands=lastNeighbours.flatMap(id=>{
      const other=b.runs.find(o=>o.id===id);if(!floorPiece(other))return [];
      const g=settledFrames.get(id)||islandFrame(b,other);return [[id,satOverlapFt(footprint(),g.footprint)*12>=.05]];
    });
    const handles=detail==='high'&&frame?frame.elements.filter(e=>(e.type==='beverage_fridge'||e.type==='wine_column'&&r.elements[e.index].variant!=='double')&&!r.elements[e.index].model)
      .map(e=>applianceHandleRight(r,frame,e.lo_ft,e.hi_ft)):[];
    return JSON.stringify({islands,handles,cuts:floorPiece(r)?[]:runUpperCuts(b,r).map(c=>({...c,lo_ft:round(c.lo_ft-s.lo_ft),hi_ft:round(c.hi_ft-s.lo_ft)})),
      corners:corners.filter(c=>c.owner===r.id||c.other===r.id).map(c=>({...c,relative_ft:round(c.corner.reduce((n,v,i)=>n+(v-frame.face[i])*frame.along[i],0))})),
      spans,issues:lastIssues.filter(i=>i.kind!=='walkway').map(i=>[i.kind,i.element,i.overrun_in])});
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
      if(inFallback){original.visible=true;fallback.visible=false;inFallback=false;maskedIds=[run.id];if(maskDirty)refreshModels();else setMask([run.id]);}
      else if(maskDirty)refreshModels();
      group.updateMatrixWorld(true);return true;
    },
    fit:(b,r)=>b===lastBuilding&&r===lastRun?lastIssues:runFit(b,r,cornersFor(b),{buttsIncluded:true}),
    // Shape/host changes rebuild the affected runs, including
    // corner neighbours. Stage it in the gesture so Escape can discard it
    // without paying for a second settle or disturbing the authored scene.
    preview(b){
      visibility.restore();maskDirty=true;
      previewBuilding=b;content=fallback;modelCopies.delete(fallback);
      fallback.traverse(o=>{if(o.isMesh&&geometries.delete(o.geometry))o.geometry.dispose();});fallback.clear();
      original.visible=false;fallback.visible=true;inFallback=true;
      const moved=b.runs.find(r=>r.id===run.id),corners=b===lastBuilding&&moved===lastRun?lastCorners:cornersFor(b);
      const affected=new Set([run.id,...initialNeighbours,...neighbours(corners),...(moved?(b===lastBuilding&&moved===lastRun?lastNeighbours:runOverlapNeighbours(b,moved,null,settledFrames)):[])]);
      const runs=b.runs.filter(r=>affected.has(r.id)&&(floorPiece(r)?islandFrame(b,r)?.room?.level:runFrame(b,r)?.room?.level)===level.id);
      const settledBounds=[];
      for(const [id,parts] of sourceParts)if(!affected.has(id))for(const o of parts){
        const {surfaceUvBounds:bounds,surfaceUvKey:key}=o.geometry?.userData||{};if(bounds)settledBounds.push({key,bounds});
      }
      content.position.set(0,0,0);group.position.set(0,0,0);group.rotation.set(0,0,0);
      try{
        buildKitchenRuns(ctx,{building:b,runs,level,group:content,tier,detail,seed:`${building.id}:${level.id}:kitchen-run`,corners});
        offsetSurfaceUvParts(uvParts,settledBounds);
        for(const r of runs)copyModels(b,r);
      }finally{uvParts.length=0;}
      setMask(runs.map(r=>r.id));group.updateMatrixWorld(true);
    },
    dispose(){disposed=true;for(const root of maskRoots)root.removeEventListener('childadded',onChildAdded);group.removeFromParent();visibility.restore();for(const g of geometries)g.dispose();for(const g of boxes.values())g.dispose();},
  };
}
