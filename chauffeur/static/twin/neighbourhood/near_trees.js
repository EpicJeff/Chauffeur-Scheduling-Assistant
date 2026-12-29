// Near woods own their sources, instances and LOD; household yard caches never
// participate. Cards are already mounted before this controller is created.
import * as THREE from 'three';
import { WOOD_LOOKS, woodAutumnHue } from './plants.js';
import { plantCardDistance } from '../plant_card_lod.js';
import { TIERS } from '../twin_tiers.js';

export const NEAR_TREE_FT=120;
export const NEAR_TREE_LIMITS=Object.freeze({low:0,medium:0,high:24,max:40});
export const NEAR_TREE_LOOKS=3;
export const NEAR_SHRUB_LIMITS=Object.freeze({low:0,medium:0,high:24,max:40});
export const NEAR_SHRUB_TRIANGLES=3000;
// A shrub is shallow, so far less of it lies in its own shade than of a crown.
export const NEAR_SHRUB_SHADE=Object.freeze({leaves:1,branches:.75});
export const NEAR_SHRUB_LOOKS=2;
export const NEAR_TREE_TRIANGLES=150000;
// These models cast no shadows, so a crown never shades itself and would render
// brighter than its card. Set by eye in Chrome on High beside the same trees
// planted in the yard and the cards behind, from above, the yard and the wood
// edge, in summer, autumn, winter and snow.
export const NEAR_TREE_SHADE=Object.freeze({leaves:.62,branches:.75});
const HYSTERESIS=.1,DEFAULT_FOV=38,FT=.3048;
const MIN_FRAME_HEIGHT=2*120*FT*Math.tan(DEFAULT_FOV*Math.PI/360);
// Model-only cost reductions. The atlas always uses WOOD_LOOKS unchanged.
// Keep every branch/leaf type, seed and colour; reduce sections and leaf count.
export function nearTreeOptions(look){
  // Shrubs keep every branch level: dropping one leaves a bare sapling beside
  // its full card. Fewer, larger leaves hold the same cover.
  if(look.role==='yard'||look.role==='under'){
    const [count,size]=look.id==='brush-2'?[7,look.options.leaves.size]:[3,4.2];
    return {...look.options,branch:{...look.options?.branch,sections:{0:1,1:look.id==='brush-2'?2:1,2:1,3:1},segments:{0:3,1:3,2:3,3:3}},leaves:{...look.options?.leaves,count,size}};
  }
  const count={'oak-large':2,'oak-medium':4,ash:3,aspen:5,'pine-large':6,'pine-medium':9}[look.id];
  return {...look.options,
    ...(look.id==='aspen'?{}:{branch:{sections:look.id==='oak-large'?{0:4,1:2,2:1,3:1}:{0:6,1:3,2:2,3:1}}}),
    leaves:{...look.options?.leaves,count}};
}
function releaseParts(parts){
  const geometries=new Set(),materials=new Set();
  for(const p of parts){if(!geometries.has(p.geometry)){geometries.add(p.geometry);p.geometry.dispose();}
    if(!materials.has(p.material)){materials.add(p.material);p.material.dispose();}}
  // EZ-Tree's maps are page-wide borrowed textures, as in the yard. Never
  // dispose those when a neighbourhood instance/source is retired.
}

export async function buildWoodModel(look){
  const {presetTree,standardTree}=await import('../twin_yard.js');
  const options=nearTreeOptions(look),parts=[];let tree;
  try {
    tree=presetTree(look.preset,look.seed,options,look.season);
    standardTree(tree,null,look.season,look.options?look.preset:null);
    tree.updateMatrixWorld(true);
    const bounds=new THREE.Box3().setFromObject(tree),size=bounds.getSize(new THREE.Vector3()),centre=bounds.getCenter(new THREE.Vector3());
    const height=Math.max(.01,size.y),width=Math.max(size.x,size.z,height*.2);
    tree.traverse(o=>{if(!o.isMesh)return;
      // Match bakePreset's 1.08 frame and centre: the live tree occupies the
      // same padded height as the picture, including its small bottom margin.
      o.geometry.applyMatrix4(o.matrixWorld);
      o.geometry.translate(-centre.x,height*.54-centre.y,-centre.z).scale(1/(width*1.08),1/(height*1.08),1/(width*1.08));
      o.geometry.computeBoundingSphere();
      parts.push({geometry:o.geometry,material:o.material});
    });
    // Do not hide an opaque card for an unloaded leaf texture. Loading is outside
    // the render loop; a failed texture leaves the card, just like a failed bake.
    const maps=new Set(parts.flatMap(p=>[p.material.map,p.material.normalMap,p.material.alphaMap]).filter(Boolean));
    const deadline=performance.now()+5000;
    while([...maps].some(t=>!t.image||t.image.complete===false)){
      if(performance.now()>=deadline)throw Error('Near tree textures unavailable');
      await new Promise(r=>setTimeout(r,50));
    }
    const triangles=parts.reduce((n,p)=>n+(p.geometry.index?.count??p.geometry.attributes.position.count)/3,0);
    if(parts.length>2||triangles>(['under','yard'].includes(look.role)?NEAR_SHRUB_TRIANGLES:NEAR_TREE_TRIANGLES/NEAR_TREE_LIMITS.high))throw Error('Near tree exceeds model budget');
    return {parts,triangles,options};
  }catch(error){
    if(!parts.length)tree?.traverse(o=>{if(o.isMesh)parts.push({geometry:o.geometry,material:o.material});});
    releaseParts(parts);throw error;
  }
}

export function nearTreeCandidates(plants,rect,tier,shrubs=false){
  const limit=(shrubs?NEAR_SHRUB_LIMITS:NEAR_TREE_LIMITS)[tier]||0;
  if(!limit||!rect)return [];
  const candidates=[];
  for(let i=0;i<plants.count;i++){
    if(shrubs?!plants.shrubs?.[i]:plants.shrubs?.[i]||['under','yard'].includes(WOOD_LOOKS[plants.looks[i]].role))continue;
    const x=plants.offsets[3*i],z=plants.offsets[3*i+2];
    const distance=Math.hypot(Math.max(rect[0]-x,0,x-rect[2]),Math.max(rect[1]-z,0,z-rect[3]));
    if(distance<=NEAR_TREE_FT)candidates.push({i,distance});
  }
  candidates.sort((a,b)=>a.distance-b.distance||a.i-b.i);candidates.length=Math.min(limit,candidates.length);
  const frequencies=new Map();
  for(const {i} of candidates){const k=plants.looks[i];frequencies.set(k,(frequencies.get(k)||0)+1);}
  // Stable sort preserves the nearest occurrence as the tie break.
  const common=new Set([...frequencies].sort((a,b)=>b[1]-a[1]).slice(0,shrubs?NEAR_SHRUB_LOOKS:NEAR_TREE_LOOKS).map(([k])=>k));
  return candidates.filter(({i})=>common.has(plants.looks[i])).map(({i})=>i);
}

export function mountNearTrees(cards,{tier,rect,wait=()=>new Promise(r=>setTimeout(r,50)),canBuild=()=>true,buildModel=buildWoodModel,onChange=()=>{},tag=o=>o}={}){
  const plants=cards.userData.woodPlants,candidates=[...nearTreeCandidates(plants,rect,tier),...nearTreeCandidates(plants,rect,tier,true)],meshes=[],batches=[];
  const stats={checks:0,swaps:0,triangles:0,looks:[],errors:[]};
  const cardMatrices=cards.instanceMatrix.array.slice(),cameraMatrix=new Float64Array(16).fill(NaN),rootMatrix=new Float64Array(16).fill(NaN),cameraPose=new Float64Array(10).fill(NaN);
  const world=new Float64Array(candidates.length*3),heights=new Float64Array(candidates.length);
  let disposed=false,dirty=true,lastCamera=null,lastFov=NaN,lastZoom=NaN,lastFrame=NaN;
  const buckets=new Map();
  for(let j=0;j<candidates.length;j++){const i=candidates[j],k=plants.looks[i];if(!buckets.has(k))buckets.set(k,[]);buckets.get(k).push({i,j,slot:0,near:false});}
  const hidden=new THREE.Matrix4().makeScale(0,0,0),colour=new THREE.Color();
  function showCard(entry,visible){
    const start=entry.i*16,target=cards.instanceMatrix.array;
    for(let n=0;n<16;n++)target[start+n]=visible?cardMatrices[start+n]:n<12?0:cardMatrices[start+n];
    cards.instanceMatrix.needsUpdate=true;
  }
  function setNear(batch,entry,visible){
    entry.near=visible;showCard(entry,!visible);
    for(const mesh of batch.meshes){const start=entry.slot*16,target=mesh.instanceMatrix.array,source=batch.matrices;
      for(let n=0;n<16;n++)target[start+n]=visible?source[start+n]:n<12?0:source[start+n];
      mesh.instanceMatrix.needsUpdate=true;
      mesh.userData.activeNearTrees+=visible?1:-1;mesh.visible=mesh.userData.activeNearTrees>0;
    }
    stats.swaps++;
  }
  const controller={candidates,meshes,stats,ready:null,
    update(camera){
      if(disposed||!batches.length)return;
      // Controls can change the eye before Three's render updates matrixWorld.
      // Refresh it only for a changed local pose, without allocating a signature.
      const cp=camera.position,cq=camera.quaternion,cs=camera.scale;
      if(cp.x!==cameraPose[0]||cp.y!==cameraPose[1]||cp.z!==cameraPose[2]||cq.x!==cameraPose[3]||cq.y!==cameraPose[4]||cq.z!==cameraPose[5]||cq.w!==cameraPose[6]||cs.x!==cameraPose[7]||cs.y!==cameraPose[8]||cs.z!==cameraPose[9]){
        camera.updateWorldMatrix(true,false);
        cp.toArray(cameraPose,0);cq.toArray(cameraPose,3);cs.toArray(cameraPose,7);
      }
      const cm=camera.matrixWorld.elements,rm=cards.matrixWorld.elements;
      const fov=camera.fov??DEFAULT_FOV,zoom=camera.zoom??1,frame=camera.isOrthographicCamera?(camera.top-camera.bottom)/zoom:-1;
      let moved=dirty||camera!==lastCamera||fov!==lastFov||zoom!==lastZoom||frame!==lastFrame,rootMoved=dirty;
      for(let n=0;n<16;n++){if(cm[n]!==cameraMatrix[n])moved=true;if(rm[n]!==rootMatrix[n])rootMoved=moved=true;}
      if(!moved)return;
      dirty=false;lastCamera=camera;lastFov=fov;lastZoom=zoom;lastFrame=frame;
      for(let n=0;n<16;n++){cameraMatrix[n]=cm[n];rootMatrix[n]=rm[n];}
      if(rootMoved){
        const scale=Math.hypot(rm[4],rm[5],rm[6]);
        for(let j=0;j<candidates.length;j++){
          const i=candidates[j],x=plants.offsets[3*i],y=plants.offsets[3*i+1],z=plants.offsets[3*i+2];
          world[3*j]=rm[0]*x+rm[4]*y+rm[8]*z+rm[12];world[3*j+1]=rm[1]*x+rm[5]*y+rm[9]*z+rm[13];world[3*j+2]=rm[2]*x+rm[6]*y+rm[10]*z+rm[14];
          heights[j]=plants.heights[i]*scale;
        }
      }
      const share=TIERS[tier].plantCardScreenHeight;
      for(const batch of batches)for(const entry of batch.entries){
        stats.checks++;const j=entry.j,height=heights[j];let want;
        if(camera.isOrthographicCamera){
          const floor=plants.shrubs?.[entry.i]?60:120;
          const limit=Math.max(MIN_FRAME_HEIGHT*floor/120,height/share)*(entry.near?1:1-HYSTERESIS);
          want=frame<limit;
        }else {
          const distance=Math.hypot(cm[12]-world[3*j],cm[13]-world[3*j+1],cm[14]-world[3*j+2])/zoom;
          const floor=plants.shrubs?.[entry.i]?60:120;
          const limit=Math.max(floor*FT,plantCardDistance(height,share,fov))*(entry.near?1:1-HYSTERESIS);
          want=distance<limit;
        }
        if(want!==entry.near)setNear(batch,entry,want);
      }
    },
    dispose(){
      if(disposed)return;disposed=true;
      for(const batch of batches)for(const entry of batch.entries)if(entry.near)showCard(entry,true);
      releaseParts(meshes);
      for(const mesh of meshes){mesh.removeFromParent();mesh.dispose();}
      meshes.length=0;batches.length=0;
    },
  };
  controller.ready=(async()=>{
    for(const [k,entries] of buckets){
      do {if(disposed)return;await wait();if(disposed)return;}while(!canBuild());
      const start=performance.now(),staged=[];let source=null,adopted=false;
      try {
        source=await buildModel(WOOD_LOOKS[k]);
        while(!disposed&&!canBuild())await wait();
        if(disposed)return;
        if(!source?.parts?.length)continue;
        const matrices=new Float32Array(entries.length*16),season=new Float32Array(entries.length*3);
        entries.forEach((e,slot)=>{
          e.slot=slot;const i=e.i;
          // Geometry is normalised to the card's padded frame. Reuse the exact
          // card matrix, retaining height, aspect, yaw and ground position even
          // when the cheaper generator has a slightly different crown extent.
          matrices.set(cardMatrices.subarray(i*16,i*16+16),slot*16);
          season[3*slot]=woodAutumnHue(k,plants.seeds[i]);
        });
        const batch={entries,matrices,meshes:[]};
        for(const part of source.parts){
          const geometry=part.geometry;geometry.setAttribute('plantSeason',new THREE.InstancedBufferAttribute(season,3));
          const mesh=new THREE.InstancedMesh(geometry,part.material,entries.length);staged.push(mesh);tag(mesh);
          mesh.name='neighbourhood-near-tree-'+WOOD_LOOKS[k].id+'-'+part.material.name;
          mesh.userData.woodNear=true;mesh.userData.activeNearTrees=0;mesh.userData.woodLook=k;
          mesh.castShadow=false;mesh.receiveShadow=true;mesh.visible=false;
          // Draw before the cards behind them: halves the models' cost from the yard.
          mesh.renderOrder=-1;
          const shade=(plants.shrubs?.[entries[0].i]?NEAR_SHRUB_SHADE:NEAR_TREE_SHADE)[part.material.name]??1;
          entries.forEach((e,slot)=>{mesh.setMatrixAt(slot,hidden);colour.setScalar(plants.tints[e.i]*shade);mesh.setColorAt(slot,colour);});
          // Hidden instances have no volume. Bound the entire possible draw once,
          // then restore the initial hidden matrices without recomputing per move.
          mesh.instanceMatrix.array.set(matrices);mesh.computeBoundingSphere();
          entries.forEach((e,slot)=>mesh.setMatrixAt(slot,hidden));
          batch.meshes.push(mesh);
        }
        batches.push(batch);adopted=true;dirty=true;
        for(const mesh of staged){cards.parent?.add(mesh);meshes.push(mesh);}
        stats.triangles+=source.triangles*entries.length;
        stats.looks.push({look:WOOD_LOOKS[k].id,preset:WOOD_LOOKS[k].preset,seed:WOOD_LOOKS[k].seed,count:entries.length,triangles:source.triangles,buildMs:performance.now()-start,options:source.options});
        onChange(controller);
      }catch(error){stats.errors.push(String(error?.message||error));}
      finally {if(!adopted){for(const mesh of staged){mesh.removeFromParent();mesh.dispose();}if(source)releaseParts(source.parts||[]);}}
    }
  })().catch(error=>{stats.errors.push(String(error?.message||error));});
  return controller;
}
