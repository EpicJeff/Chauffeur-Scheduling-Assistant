import {createHousePicker} from './house_pick.js';
import {lowHouseSteps} from './low_houses.js';
import {loadLight, lightBake, lightKey} from './light.js';
import { yardLayout, yardPlantSteps, YARD_SHRUB_LIMITS } from './yards.js';
import { appendYardPlants, woodPlacements, woodAtlas, woodMesh, woodMix } from './plants.js';
import { mountNearTrees, buildWoodModel } from './near_trees.js';
import { mountBirds, birdPerchSteps, birdPlanSteps } from './birds.js';
import * as THREE from 'three';
import { base, copyMaterialParams } from '../twin_library.js';
import { yardRect, lotRect, distanceFromLot } from '../yard_bounds.js';
import { validateNeighbourhood } from './contract.js';
import { neighbourhoodHeight, terrainGeometry, forgetTerrain, roadGeometry, TIER_LIMITS, COVER_COLOURS } from './geometry.js';

import { finishTint, houseGround, houseParts, litWindows, watchTintReference } from './houses.js';
import { houseTypeSteps, typePlan, housePosition, FLAT_MATERIAL_COLOURS } from './types.js';
import { loadKits, defaultMix } from './kits.js';
import { mixProblems } from './kit.js';
import { withDraft } from '../draft_mode.js';
import { bakeType } from './bake.js';
import { createTypeBatches, textureUnits, installGlassWindows, materialAliases } from './batch.js';
import {cleanPicks, meshAreaFt2, pickedFinish} from './colours.js';
import {exactTint, pickedColour, pickedSlot, resolveHouseParts, slotColour} from './houses.js';
import {KIT_MATERIALS, UNTINTED_MATERIALS} from './types.js';

export const NEAR_FT=100;
// Twelve individual near types leave four shared types within the High cap.
export const NEAR_MAX=12;
export const HOUSE_TRIANGLES=350000;
export const FULL_TRIANGLES=16000;
// A street over the budget gives up full bakes before traced houses: one full
// house costs about fifteen light ones. Keep this many in the estimate;
// an actual bake can still exceed its reserve and fall back to light.
export const FULL_MIN=4;

const FT = .3048;
const later = (paused, current) => new Promise(resolve => {
  // Each expensive builder gets its own task, outside revision polling/render.
  const run=()=>{
    if(current()&&paused()) {setTimeout(run,50);return;}
    resolve();
  };
  if(globalThis.requestIdleCallback) requestIdleCallback(run,{timeout:100});
  else setTimeout(run,0);
});
function material(name) {
  const m=new THREE.MeshStandardMaterial({vertexColors:true,roughness:.9,metalness:0});
  m.name=name;m.userData.materialRole='solid';return m;
}
const lawnMeans=new WeakMap();
const lawnByteLinear=Array.from({length:256},(_,n)=>{const c=n/255;return c<=.04045?c/12.92:((c+.055)/1.055)**2.4;});
function lawnLook(material) {
  const v=material?.userData?.lawnGroundUniforms?.lawnGround?.value;
  return v?[v.x,v.y,v.z,v.w]:null;
}
function terrainLight(m,uniform) {
  m.roughness=1;
  m.onBeforeCompile=shader=>{
    const line='vec3 totalSpecular = reflectedLight.directSpecular + reflectedLight.indirectSpecular;';
    if(!shader.fragmentShader.includes(line))throw new Error('Neighbourhood terrain: missing totalSpecular shader line');
    shader.uniforms.terrainSpecular=uniform;
    shader.fragmentShader='uniform float terrainSpecular;\n'+shader.fragmentShader.replace(line,line+'\ntotalSpecular *= terrainSpecular;');
  };
  m.customProgramCacheKey=()=> 'neighbourhood-terrain-specular-1';
}
function lawnColour(material) {
  if(!material)return COVER_COLOURS.ground;
  const map=material.map,image=map?.image;
  if(!map)return material.color.toArray(); // Plain lawn already stores linear colour.
  if(!image||image.complete===false)return COVER_COLOURS.ground;
  let cached=lawnMeans.get(image);
  if(!cached||cached.version!==map.version||cached.colorSpace!==map.colorSpace) {
    try {
      let {data,width,height}=image;
      width=image.naturalWidth||width;height=image.naturalHeight||height;
      if(!(width>0&&height>0))return COVER_COLOURS.ground;
      if(!data) {
        const canvas=globalThis.document?.createElement('canvas');
        if(!canvas)return COVER_COLOURS.ground;
        canvas.width=Math.min(512,width);canvas.height=Math.min(512,height);
        const ctx=canvas.getContext('2d',{willReadFrequently:true});
        width=canvas.width;height=canvas.height;
        ctx.drawImage(image,0,0,width,height);data=ctx.getImageData(0,0,width,height).data;
      }
      const mean=[0,0,0],colour=new THREE.Color();
      const byte=data instanceof Uint8Array||data instanceof Uint8ClampedArray;
      if(!(byte||data instanceof Float32Array||data instanceof Float64Array)||data.length<width*height*4)return COVER_COLOURS.ground;
      const space=map.colorSpace===THREE.SRGBColorSpace?THREE.SRGBColorSpace:THREE.LinearSRGBColorSpace;
      for(let i=0;i<width*height;i++) {
        if(byte)for(let k=0;k<3;k++)mean[k]+=space===THREE.SRGBColorSpace?lawnByteLinear[data[4*i+k]]:data[4*i+k]/255;
        else {colour.setRGB(data[4*i],data[4*i+1],data[4*i+2],space);mean[0]+=colour.r;mean[1]+=colour.g;mean[2]+=colour.b;}
      }
      cached={version:map.version,colorSpace:map.colorSpace,mean:mean.map(v=>v/(width*height))};lawnMeans.set(image,cached);
    } catch {return COVER_COLOURS.ground;} // Unreadable/tainted images keep the grass fallback.
  }
  const tint=material.color.toArray();return cached.mean.map((v,i)=>v*tint[i]);
}
function tag(object) {
  object.castShadow=object.receiveShadow=false;
  Object.assign(object.userData,{neighbourhood:true,distantGround:true,noBake:true,reflectionExclude:true});return object;
}

export function mountNeighbourhood(scene, {plan,kit=null,tier,stage,edgeHeight,nearFt=NEAR_FT,
  fetchLightBytes,fetchData=()=>fetch(base()+withDraft('api/house/twin/neighbourhood')).then(r=>r.json()),fetchKitJson,onChange:onStreetChange=()=>{},
  stageFor=null,isGestureActive=()=>false,isPaused=()=>false,acquireWoods=woodAtlas,getLawnMaterial=()=>null,colourFor=()=>null,materialFor=()=>({material:null,colour:null}),
  getWoodContext=()=>({plants:plan.site?.planting||[]}),buildNearTree=buildWoodModel,viewer=false,warmBirds=()=>Promise.resolve()}) {
  const group=tag(new THREE.Group());group.name='neighbourhood';group.scale.setScalar(FT);
  const housePicker=createHousePicker(group);
  const onChange=handle=>{housePicker.changed();onStreetChange(handle);};
  let stopped=false,epoch=0,fetchEpoch=0,timer=null,key=null,hidden=false,payload=null,atlasLease=null;
  let settleStage=null,hiddenDepth=0,captureParent=null,woodsRetryAt=0,building=null;
  let waitingWoods=null,woodsRetryTimer=null,automaticRetryUsed=false,retryRequested=false;
  // Only the epoch that requested placements may take an unchanged shortcut.
  const woodsOwned=()=>waitingWoods===null||waitingWoods===epoch;
  const woodsRetryDue=()=>!atlasLease&&woodsRetryAt>0&&Date.now()>=woodsRetryAt;
  const materials=new Map();
  let fetchedPicks=new Map(),picksStamp=null,paintFrame=null,picksRevision=0,plainRebuildQueued=false;
  // Saves answered while a fetch was already under way, by house: that fetch may
  // still carry the older picks for them, but its map is wanted.
  const savedPicks=new Map();
  const heldPicks=new Map(),looks=new Map(),drawnMaterials=new Map(),swaps=new Map();
  // What the plain shells are drawn in, for when they are shown again.
  let plainMaterials=new Map();
  // A pick never retries a house that failed with the same inputs, or the end of
  // each build would start the next one. A rebuild for any other reason (stage,
  // styles, map) has its own cause, so it tries every house again.
  const failedHouses=new Map();
  const houseInputs=id=>JSON.stringify([payload?.stamp,cleanPicks(picksFor(id))]);
  const houseFailed=id=>failedHouses.get(id)===houseInputs(id);
  const failHouse=id=>failedHouses.set(id,houseInputs(id));
  // A material picked after the shells were drawn still needs its own rebuild.
  const failBuild=id=>{if(materialStamp(id)===drawnMaterials.get(id))failHouse(id);};
  let replaceHouse=null,builtMaterials=null;
  const stampOf=(wall,roof)=>JSON.stringify({wall:wall||null,roof:roof||null});
  const materialStamp=id=>{
    const picks=picksFor(id)?.materials||{},look=looks.get(id),main=look?.resolver.main;
    const record=builtRecords.find(r=>r.id===id)||payload?.houses?.find(r=>r.id===id);
    return stampOf(KIT_MATERIALS[picks.wall]||look?.automatic?.wall||main?.wall?.id||record?.finish.cladding,
      KIT_MATERIALS[picks.roof]||look?.automatic?.roof||main?.roof?.id||record?.finish.roof_material);
  };
  // Materials stay out of the street key: changeHouse already swaps the house or
  // queues the rebuild, and the viewer sends its stage back on every repaint. A
  // pick still being swapped in must not read there as a street out of date.
  function stampMaterials(){builtMaterials=streetMaterials();}
  const streetMaterials=()=>tier==='low'?null:JSON.stringify((payload?.houses||[]).map(h=>[h.id,materialStamp(h.id)]));
  function changeHouse(id){
    repaintHouse(id);
    if(houseFailed(id))return;
    if(tier==='low'&&lowHouses?.ids.includes(id))return;
    // Saved picks can name a house outside the stage or gone from the map.
    if(!drawnMaterials.has(id)||materialStamp(id)===drawnMaterials.get(id))return;
    if(typeBatches?.meshes.some(m=>m.userData.instances.some(i=>i.house===id))&&replaceHouse&&typesComplete){void replaceHouse(id);return;}
    const plain=group.children.filter(m=>m.userData.shellRanges?.some(r=>r.house===id)&&!m.userData.typed?.has(id));
    if(tier==='low'&&plain.length&&plain.every(m=>m.name==='neighbourhood-house-plain-low'))return;
    if(typesComplete)queuePlainRebuild();
  }
  // A stage edit or refresh cancels a running swap. If it is then undone, no
  // build follows to draw the pick, so the swap has to start again.
  const lostSwaps=new Set();
  function resumeSwaps(){
    if(stopped||timer!==null||building||!typesComplete||!lostSwaps.size)return;
    const ids=[...lostSwaps];lostSwaps.clear();ids.forEach(changeHouse);
  }
  const picksFor=id=>heldPicks.has(id)?heldPicks.get(id):fetchedPicks.get(id)||null;
  const samePicks=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  function changedPaint(){
    if(stopped||paintFrame!==null)return;
    const schedule=globalThis.requestAnimationFrame||((fn)=>setTimeout(fn,16));
    paintFrame=schedule(()=>{paintFrame=null;if(!stopped)onChange(handle);});
  }
  function repaintHouse(id){
    typeBatches?.repaint(id);lowHouses?.repaint(id);
    const generated=new Map();
    for(const mesh of group.children)if(!mesh.userData.typed?.has(id))mesh.userData.repaintHouse?.(id,generated);
  }
  function queuePlainRebuild(id){
    if(id!==undefined&&houseFailed(id))return;
    if(plainRebuildQueued)return;
    plainRebuildQueued=true;
    queueMicrotask(()=>{plainRebuildQueued=false;if(!stopped){key=null;shellsKey=null;void build();}});
  }
  async function receivePicks(data){
    const rows=data?.house_colours?.houses;
    const next=new Map();
    if(rows&&typeof rows==='object'&&!Array.isArray(rows))for(const [id,value] of Object.entries(rows)){const p=cleanPicks(value);if(p)next.set(id,p);}
    const changed=[...new Set([...fetchedPicks.keys(),...next.keys()])].filter(id=>!heldPicks.has(id)&&!samePicks(fetchedPicks.get(id)||null,next.get(id)||null));
    fetchedPicks=next;picksStamp=data?.house_colours?.stamp??null;
    if(changed.length)picksRevision++;
    let start=performance.now();
    for(const id of changed){if(stopped)return;changeHouse(id);if(performance.now()-start>=3){changedPaint();await later(()=>isGestureActive()||isPaused(),()=>!stopped);start=performance.now();}}
    if(changed.length)changedPaint();
  }
  // receivePicks yields while repainting. An acknowledgement can arrive in
  // that gap, so payload installation always reads the latest live map.
  const liveColours=house_colours=>({...house_colours,stamp:picksStamp,houses:Object.fromEntries(fetchedPicks)});
  // The answer itself is kept when nothing newer arrived.
  const withLiveColours=data=>{
    const rows=Object.fromEntries(Object.entries(data.house_colours?.houses||{}).map(([id,value])=>[id,cleanPicks(value)]).filter(([,value])=>value));
    const same=(data.house_colours?.stamp??null)===picksStamp&&Object.keys(rows).length===fetchedPicks.size&&Object.entries(rows).every(([id,value])=>samePicks(value,fetchedPicks.get(id)||null));
    return same?data:{...data,house_colours:liveColours(data.house_colours)};
  };
  const terrainSpecular={value:1};
  let nightGlow=0,typeBatches=null,lowHouses=null,garageSamples=[],typesComplete=true,nearTreeController=null,nearTreesLoading=null,fetching=0;
  let birds=null,birdsReady=false,birdsPending=null,birdToken=0,birdContext=null;
  let kitsPromise=null,loadedKits=null,kitsFailed=false,kitsRetryAt=0;
  let kitsRetry=null,kitsArrival=false,kitsWaiters=0;
  function rebuildForKits(){
    // A pending stage edit builds with the new styles anyway.
    if(stopped||!kitsArrival||kitsWaiters||building||timer||!payload)return;
    kitsArrival=false;
    if(builtStyle!==styleKey(payload))void build();
  }
  const kitsRetryDue=()=>kitsFailed&&!kitsRetry&&Date.now()>=kitsRetryAt;
  // Arrival ownership is independent of who starts or awaits the retry.
  function retryKits(){
    if(stopped||!kitsRetryDue())return kitsRetry;
    let changed=false;
    // Retrying a failed file is read-only until new kits or templates arrive.
    kitsRetry=loadKits(fetchKitJson).then(result=>{
      if(stopped)return;
      const old=loadedKits;
      const arrived=[...result.kits.keys()].some(id=>!old?.kits.has(id))||[...result.templates].some(([id,rows])=>rows.some(t=>!old?.templates.get(id)?.some(o=>o.id===t.id)));
      kitsFailed=!result.kits.size||!!result.kitProblems.length;kitsRetryAt=kitsFailed?Date.now()+30000:0;
      if(arrived||!kitsFailed){loadedKits=result;kitsPromise=Promise.resolve(result);changed=true;}else kitsPromise=null;
    },()=>{kitsFailed=true;kitsRetryAt=Date.now()+30000;}).finally(()=>{
      kitsRetry=null;if(changed)kitsArrival=true;
      queueMicrotask(rebuildForKits);
    });
    return kitsRetry;
  }
  const lightCache=new Map(),lightFailures=new Map();
  let screenLightErrors=[],woodsStale=false;
  const typeLightKey=type=>lightKey(type?.spec.template,type?.template?.rev);
  const lightsArrived=()=>(tier==='low'?screenLightErrors:metrics.lightErrors||[]).some(({id,rev})=>lightCache.has(lightKey(id,rev)));
  let lightRetryTimer=null,lightAutomaticUsed=false,lightRetry=null,lightRebuildPending=false,lightAutomaticPending=false,lightRetryIds=new Set();
  function armLightRetry(){
    if(stopped||lightAutomaticUsed||lightRetryTimer)return;
    lightRetryTimer=setTimeout(()=>{lightRetryTimer=null;lightAutomaticUsed=true;retryLights(true);},30000);
  }
  function rebuildForLights(){
    if(stopped||!lightRebuildPending||building||lightRetry||!payload)return;
    lightRebuildPending=false;void build();
  }
  // The one automatic retry takes every failed file: a timer may fire just
  // before the wall clock is due, and later failures have no timer of their own.
  function retryLights(all=false,only=null){
    if(stopped)return;
    if(lightRetry){if(all)lightAutomaticPending=true;return lightRetry;}
    const ids=[...lightFailures].filter(([id,f])=>(!only||only.has(id))&&(all||Date.now()>=f.retryAt)).map(([id])=>id);
    if(!ids.length)return;
    lightRetryIds=new Set(ids);let cursor=0;
    lightRetry=Promise.all(Array.from({length:Math.min(6,ids.length)},async()=>{
      while(!stopped&&cursor<ids.length){const key=ids[cursor++],failure=lightFailures.get(key);if(!failure)continue;
        const {id,rev}=failure;
        try{const house=await loadLight(id,fetchLightBytes,rev);if(stopped)return;
          lightCache.set(key,house);lightFailures.delete(key);lightRebuildPending=true;
        }catch(error){if(!stopped&&lightFailures.has(key))lightFailures.set(key,{id,rev,error,retryAt:Date.now()+30000});}
      }
    })).finally(()=>{lightRetry=null;if(lightAutomaticPending){lightAutomaticPending=false;retryLights(true,new Set([...lightFailures.keys()].filter(id=>!lightRetryIds.has(id))));}rebuildForLights();});
    return lightRetry;
  }
  let metrics={longestStepMs:0,firstViewMs:0,shellsMs:0};
  function houseMaterial(key) {
    if(!materials.has(key)) {
      const [kind,...id]=key.split(':'),role=kind==='wall'?'walls':'roof';
      const supplied=(kind==='wall'||kind==='roof')?materialFor(id.join(':'),role):null;
      const m=supplied?.material||material(kind==='roof'?'roof':'neighbourhood-'+kind);
      m.vertexColors=true;m.needsUpdate=true;
      if(kind==='wall'||kind==='roof'){m.name=role;m.userData.materialRole=role;}
      else {
        const opening=kind==='opening'||kind==='opening-lit';
        m.roughness=opening ? .15 : .8;m.metalness=0;
        if(opening){m.emissive.set(kind==='opening-lit'?'#ffc98a':'#1b2733');m.emissiveIntensity=kind==='opening-lit'?nightGlow:.15;}
      }
      // An absent catalogue swatch is still a coloured library material.
      // Use its actual tint as the reference, so dark finishes are not squared.
      materials.set(key,{material:m,meanColor:supplied?.meanColor,authoredMap:supplied?.authoredMap,
        colour:supplied?.colour??(supplied?.material?'#'+m.color.getHexString():null)});
    }
    return materials.get(key);
  }
  function typeMaterial(key,descriptor) {
    key='batch:'+key;
    if(!materials.has(key)) {
      const supplied=materialFor(descriptor.id,descriptor.role);
      const source=supplied?.material;
      const m=source?.clone()||material('neighbourhood-'+descriptor.slot);
      const glass=['glass','glass-lit'].includes(descriptor.slot);
      const configure=()=>{
        if(source)copyMaterialParams(source,m);
        // Baked types carry no colour attribute; the batch colour texture tints.
        m.vertexColors=false;m.needsUpdate=true;
        if(glass){m.color.set('#3a4651');m.transparent=false;m.opacity=1;m.roughness=.15;m.metalness=0;
          m.emissive.set(descriptor.slot==='glass-lit'?'#ffc98a':'#1b2733');
          m.emissiveIntensity=descriptor.slot==='glass-lit'?nightGlow:.15;
        }
      };
      const meanColor=glass?null:supplied?.meanColor,brick=!!FLAT_MATERIAL_COLOURS[descriptor.id];
      const update=()=>{
        configure();
        if(meanColor||brick)m.dispatchEvent({type:'texturesattached'});
      };
      if(source){
        // Keep the provider alive while clones borrow its maps; late catalogue
        // attachments/edits reach every slot variant, including warm glass.
        m.onBeforeCompile=source.onBeforeCompile;m.customProgramCacheKey=source.customProgramCacheKey;
        source.addEventListener('texturesattached',update);source.addEventListener('materialparamschange',update);
        m.addEventListener('dispose',()=>{source.removeEventListener('texturesattached',update);source.removeEventListener('materialparamschange',update);});
        materials.set('source:'+key,{material:source,colour:supplied.colour});
      }
      configure();if(glass)installGlassWindows(m,descriptor.slot==='glass-lit');
      materials.set(key,{material:m,source,meanColor,authoredMap:supplied?.authoredMap,
        colour:supplied?.colour??(source?'#'+source.color.getHexString():null),glow:descriptor.slot==='glass-lit'});
    }
    return materials.get(key);
  }
  function sweep() {
    const used=new Set(group.children.map(o=>o.material)),retired=new Set();
    for(const value of materials.values())if(used.has(value.material)&&value.source)used.add(value.source);
    for(const [key,value]of materials)if(!used.has(value.material)){
      materials.delete(key);
      if(!retired.has(value.material)){retired.add(value.material);value.material.dispose();}
    }
  }
  const houseTriangles=()=>group.children.filter(o=>o.name.startsWith('neighbourhood-house-')).reduce((n,o)=>n+(o.isBatchedMesh?o.userData.triangles:Math.min(o.geometry.drawRange.count,o.geometry.index.count)/3),0);
  function drawnTriangles(o){
    if(!o.isMesh||o.visible===false)return 0;
    const count=o.userData.woodNear?o.userData.activeNearTrees:o.isInstancedMesh?o.count:1;
    const n=o.isBatchedMesh?o.userData.triangles*3:Math.min(o.geometry.drawRange.count,o.geometry.index?.count??o.geometry.attributes.position.count);
    return count&&n?n/3*count:0;
  }
  const budgetDraws=()=>group.children.filter(o=>!o.userData.woodNear&&!o.userData.birds&&drawnTriangles(o)>0).length+(viewer?1:0);
  function swapShells(ids,reset=false) {
    for(const mesh of group.children.filter(o=>o.userData.shellRanges)) {
      const d=mesh.userData,previous=reset?new Set(d.typed):null;if(reset)d.typed.clear();ids.forEach(id=>d.typed.add(id));
      const visible=d.shellRanges.filter(r=>!d.typed.has(r.house));
      if(previous)for(const id of new Set(visible.map(r=>r.house)))if(previous.has(id))d.repaintHouse?.(id);
      let count=0;for(const r of visible){mesh.geometry.index.array.set(d.shellIndices.subarray(r.start,r.start+r.count),count);count+=r.count;}
      mesh.geometry.index.needsUpdate=true;mesh.geometry.setDrawRange(0,count);
      d.activeShells=visible.map(r=>r.house);
    }
  }
  let shellsKey=null,builtPayload=null,builtStyle=null,builtRecords=[],builtYardFits=new Map(),builtWoodMixKey=null,builtGroundKey=null,builtRequestKey=null;
  function release(objects,keep=[]) {
    const geometries=new Set(keep.map(o=>o.geometry)),keptMaterials=new Set([...keep.map(o=>o.material),...[...materials.values()].map(v=>v.material)]);
    for(const o of objects) {
      if(o.userData.birds)continue; // The bird controller owns its GPU resources.
      if(o.userData.woodNear||o.userData.lowHouseOwned)continue; // Its card controller owns these resources.
      if(!keep.includes(o))o.userData.woodNearTrees?.dispose();
      if(o.isBatchedMesh){if(!keep.includes(o))continue;}
      if(!keep.includes(o))o.userData.unwatchTint?.();
      if(!keep.includes(o)){delete o.userData.repaintHouse;delete o.userData.unwatchTint;}
      if(!geometries.has(o.geometry)){o.geometry.dispose();geometries.add(o.geometry);}
      if(!keptMaterials.has(o.material)){o.material.dispose();keptMaterials.add(o.material);}
      if(!keep.includes(o))o.dispose?.(); // Instanced matrix/colour GPU buffers.
    }
  }
  function dropBirds(){++birdToken;birdsPending=null;birds?.dispose();birds=null;birdsReady=false;}
  function ensureBirds(){
    if(!viewer||stopped||building||birds||birdsPending!==null||!birdContext)return;
    const token=birdToken,context=birdContext;birdsPending=token;
    const current=()=>!stopped&&birdToken===token;
    const wait=()=>later(()=>isGestureActive()||isPaused(),current);
    const {data,opts,h,measured}=context;
    async function sliced(iterator){
      let result,slice=performance.now();
      try {
        await wait();if(!current())return null;slice=performance.now();
        do {
          const start=performance.now();result=iterator.next();
          const elapsed=performance.now()-start;
          measured.birdsLongestStepMs=Math.max(measured.birdsLongestStepMs||0,elapsed);measured.birdsCpuMs=(measured.birdsCpuMs||0)+elapsed;
          measured.birdsLongestSliceMs=Math.max(measured.birdsLongestSliceMs||0,performance.now()-slice);
          if(!result.done&&performance.now()-slice>=3){await wait();if(!current())return null;slice=performance.now();}
        }while(!result.done);
        return result.value;
      }finally{iterator.return();}
    }
    void (async()=>{
      try {
        while(waitingWoods!==null||nearTreesLoading&&nearTreesLoading===nearTreeController){await wait();if(!current())return;}
        const perches=await sliced(birdPerchSteps(group));if(!current()||!perches)return;
        const woods=(data.cover||[]).filter(c=>c.kind==='wood').map(c=>{
          const ring=c.rings[0];let area=0,x=0,z=0;for(let i=0;i<ring.length;i++){const p=ring[i],q=ring[(i+1)%ring.length];area+=p[0]*q[1]-q[0]*p[1];x+=p[0];z-=p[1];}return {area:Math.abs(area),x:x/ring.length,z:z/ring.length,rings:c.rings.map(r=>r.map(p=>[p[0],-p[1]]))};
        });
        const options={seed:data.seed??0,tier,lotRect:opts.lotRect,centre:[opts.centre[0],-opts.centre[1]],radiusFt:Math.min(opts.radiusFt,data.radius_ft),height:h,perches,treeTops:perches.filter(p=>p.tree),woods,tag};
        const plan=await sliced(birdPlanSteps(options));if(!current()||!plan)return;
        await wait();if(!current())return;
        birds=mountBirds(group,{...options,plan});birdsReady=false;
        birdsPending=null;
        const warming=birds;onChange(handle);
        await Promise.resolve().then(()=>warmBirds(warming.mesh)).catch(()=>{});
        if(current()&&birds===warming){birdsReady=true;onChange(handle);}
      }catch(error){if(current()){birds?.dispose();birds=null;birdsReady=false;measured.birdsError=String(error?.message||error);}}
      finally{if(birdsPending===token)birdsPending=null;}
    })().catch(()=>{});
  }
  function clear(keep=[],keepBirdStep=false) {
    if(!keepBirdStep){dropBirds();birdContext=null;}
    waitingWoods=null;
    // A rebuild swaps meshes through here too; it must not cancel the one retry.
    if(!keep.length){clearTimeout(woodsRetryTimer);woodsRetryTimer=null;woodsRetryAt=0;retryRequested=false;}
    if(!keep.some(o=>o.userData.woodNearTrees===nearTreeController))nearTreeController=null;
    if(typeBatches&&!typeBatches.meshes.some(o=>keep.includes(o))){replaceHouse=null;typeBatches.dispose();typeBatches=null;looks.clear();garageSamples=[];}
    if(lowHouses&&!lowHouses.meshes.some(o=>keep.includes(o))){lowHouses.dispose();lowHouses=null;}
    const terrain=group.getObjectByName('neighbourhood-terrain')?.geometry;
    if(terrain&&!keep.some(o=>o.geometry===terrain))forgetTerrain(builtPayload,terrain);
    release(group.children,keep);
    for(const o of [...group.children])o.removeFromParent();
    group.removeFromParent();key=null;shellsKey=null;builtPayload=null;
  }
  function shellKey() {
    const rect=yardRect(plan),perimeter=[],step=TIER_LIMITS[tier==='low'?'low':'high'].ringStepFt;
    if(rect) {
      const corners=[[rect[0],rect[1]],[rect[2],rect[1]],[rect[2],rect[3]],[rect[0],rect[3]]];
      for(let k=0;k<4;k++) {
        const a=corners[k],b=corners[(k+1)%4],n=Math.ceil(Math.hypot(b[0]-a[0],b[1]-a[1])/step);
        // Match the terrain ring's edge spacing; quantise to 0.05 ft so only
        // grade reaching the blend band invalidates baked shell/card heights.
        for(let i=0;i<n;i++)perimeter.push(Math.round(edgeHeight(a[0]+(b[0]-a[0])*i/n,a[1]+(b[1]-a[1])*i/n)*20));
      }
    }
    return JSON.stringify([stage.centre,stage.radius,tier,rect,perimeter]);
  }
  const copyKey=(kits=loadedKits)=>[...new Map([...(kits?.templates.values()||[])].flat().filter(t=>t.rev).map(t=>[t.id,t.rev]))].sort(([a],[b])=>a.localeCompare(b));
  const styleKey=(data,kits=loadedKits)=>JSON.stringify([[...(kits?.kits.keys()||[])],[...(kits?.templates||[])].map(([id,rows])=>[id,rows.map(t=>lightKey(t.id,t.rev))]),data?.mix??null,data?.seed??0]);
  const withoutRevisions=style=>style.replace(/@[a-f0-9]{64}/g,'');
  // A build that has not chosen its styles yet will take the newest ones.
  const activeBuildCovers=data=>building?.version===epoch&&building.key===requestKey(data)&&(building.style===null||building.style===styleKey(data));
  const garageHeight=(height,x,y)=>{
    const value=height(x,y);
    return Number.isFinite(value)?Math.round(value*20):null;
  };
  // Payload stamp covers map elevation, roads, cover and footprints. Roads also
  // clip against the full authored lot, not just its bounding rectangle.
  function groundKey(shells=shellKey(),data=payload) {return JSON.stringify([data?.stamp,shells,plan.site?.lot,plan.site?.terraces,plan.site?.grade_marks,lawnColour(getLawnMaterial()),lawnLook(getLawnMaterial())]);}
  function buildKey(shells=shellKey(),data=payload,kits=loadedKits) {return JSON.stringify([groundKey(shells,data),styleKey(data,kits),data?.woods_mix??null]);}
  // Kit arrival changes the final cache key, but is part of the active build.
  const requestKey=(data=payload)=>JSON.stringify([groundKey(shellKey(),data),data?.mix??null,data?.seed??0,data?.woods_mix??null,copyKey()]);
  async function build() {
    if(kitsRetryDue())void retryKits();
    const started=performance.now(),version=++epoch,buildPlan=plan,buildStage={centre:[...stage.centre],radius:stage.radius},data=payload,rect=yardRect(buildPlan);
    if(stopped||!data)return false;
    if(!rect){const attached=!!group.parent;clear();if(attached)onChange(handle);return false;}
    const nextShellsKey=shellKey(),nextKey=buildKey(nextShellsKey),nextGroundKey=groundKey(nextShellsKey);
    if(key===nextKey&&builtMaterials===streetMaterials()&&builtPayload===data&&group.parent&&waitingWoods===null&&typesComplete&&!kitsRetryDue()&&!woodsRetryDue()&&!lightsArrived()){ensureBirds();return true;}
    // Planting edits alone are deliberately absent from buildKey. Read the
    // latest household mix only when something else actually rebuilds the view.
    const requested=requestKey(),startStyle=styleKey(data);
    building={version,key:requested,style:null};lightRebuildPending=false; // This build reads the cache itself.
    const woodContext=getWoodContext(),mix=woodMix({...woodContext,hand:data.woods_mix}),woodMixKey=JSON.stringify(mix);
    const local=tag(new THREE.Group());
    const measured={longestStepMs:0,firstViewMs:0,shellsMs:0,full_lots:0,light_lots:0,plain_lots:0,borrowed_lots:0,shrunk_lots:0,lightLoadMs:0,lightErrors:[],budget_lots:0,houseTriangles:0};
    const step=fn=>{const start=performance.now();try{return fn();}finally{measured.longestStepMs=Math.max(measured.longestStepMs,performance.now()-start);}};
    let records=[],shellMaterials=null;
    const current=()=>!stopped&&version===epoch&&data.stamp===payload?.stamp;
    async function finishStreet(){
      resolveYards();
      // Materials picked while this street was being built, on houses that stay plain.
      for(const {id}of builtRecords)if(materialStamp(id)!==drawnMaterials.get(id))changeHouse(id);
      stampMaterials();
      measured.firstViewMs=performance.now()-started;metrics=measured;sweep();
      if(building?.version===version)building=null;
      birdContext={data,opts,h,measured};ensureBirds();
      rebuildForLights();rebuildForKits();
      return current();
    }
    const lot=lotRect(buildPlan);
    // Match opts.centre / house positions: plan y becomes neighbourhood -y.
    const opts={rect,lotRect:lot&&[lot[0],-lot[3],lot[2],-lot[1]],centre:[buildStage.centre[0],-buildStage.centre[1]],radiusFt:buildStage.radius,tier,lawnColour:lawnColour(getLawnMaterial()),lawnLook:lawnLook(getLawnMaterial()),mix};
    // A new callable invalidates terrain's cache when authored grade changes.
    const h=neighbourhoodHeight(data,rect,edgeHeight);
    // Garage samples may fall between the quantised perimeter samples.
    const reuseHouses=typesComplete&&!kitsRetryDue()&&!lightsArrived()&&builtPayload?.stamp===data.stamp&&shellsKey===nextShellsKey&&builtStyle===styleKey(data)&&builtMaterials===streetMaterials()
      &&garageSamples.every(([x,y,grade])=>garageHeight(h,x,y)===grade);
    if(reuseHouses){
      for(const name of ['full_lots','light_lots','plain_lots','borrowed_lots','shrunk_lots','budget_lots','houseTriangles','lowHouseTriangles','bufferBytes'])measured[name]=metrics[name]||0;
      for(const name of ['picked_draws_over','materialAliases','unfoldedDraws'])if(Object.hasOwn(metrics,name))measured[name]=metrics[name];
    }
    // Reused houses keep the styles they were chosen from, even if one lands now.
    if(reuseHouses){building.style=startStyle;measured.lightErrors=[...(metrics.lightErrors||[])];}
    const replacingLow=tier==='low'&&!!lowHouses&&!reuseHouses&&builtPayload?.stamp===data.stamp&&shellsKey===nextShellsKey
      &&garageSamples.every(([x,y,grade])=>garageHeight(h,x,y)===grade);
    // A house saved in the editor, or put back to its original, changes nothing else.
    const plansOnly=!reuseHouses&&!!builtStyle&&builtStyle!==startStyle&&withoutRevisions(builtStyle)===withoutRevisions(startStyle);
    const reuseGround=(reuseHouses||replacingLow||plansOnly)&&builtGroundKey===nextGroundKey
      &&!!group.getObjectByName('neighbourhood-terrain')&&!!group.getObjectByName('neighbourhood-roads');
    const reuseWoods=reuseHouses&&woodMixKey===builtWoodMixKey&&(reuseGround||builtPayload===data);
    // Yard plants belong to the houses. When only their plans change, the planting
    // stays on screen until the one that fits the new houses replaces it.
    const holdWoods=plansOnly&&reuseGround&&woodMixKey===builtWoodMixKey&&!!group.getObjectByName('neighbourhood-woods');
    const reuse=group.children.filter(o=>(reuseHouses||replacingLow)&&(o.name.startsWith('neighbourhood-house-')||o.isBatchedMesh)
      ||reuseGround&&(o.name==='neighbourhood-terrain'||o.name==='neighbourhood-roads')
      ||(reuseWoods||holdWoods||replacingLow)&&(o.name==='neighbourhood-woods'||o.userData.woodNear));
    if(replacingLow)measured.lightErrors=[...screenLightErrors];
    if(replacingLow)for(const name of ['full_lots','light_lots','plain_lots','borrowed_lots','shrunk_lots','budget_lots','houseTriangles','lowHouseTriangles','bufferBytes'])measured[name]=metrics[name]||0;
    function add(geo,name) {const m=material(name==='roofs'?'roof':'neighbourhood-'+name),o=tag(new THREE.Mesh(geo,m));o.name='neighbourhood-'+name;if(name==='terrain')terrainLight(m,terrainSpecular);local.add(o);return o;}
    // Cache results are read-only. Protect a shared live geometry on cancellation,
    // and retire replaced terrain at adoption rather than retaining old surfaces.
    function discard() {
      const terrain=local.getObjectByName('neighbourhood-terrain')?.geometry;
      if(terrain&&!group.children.some(o=>o.geometry===terrain))forgetTerrain(data,terrain);
      release(local.children,group.children);
    }
    const wait=()=>later(()=>isGestureActive()||isPaused(),current);
    let pendingPlants=null;
    let resolveYards;const yardReady=new Promise(r=>resolveYards=r),yardFits=reuseHouses?builtYardFits:new Map(replacingLow?builtYardFits:[]);
    const yardRecords=reuseHouses?builtRecords:null;
    async function placeYards(atlas){
      const all=[],start=performance.now();let slice=start,cpu=0,longest=0;
      const layouts=new Map(),failed=new Set();measured.yardErrors=[];
      const report=(record,error)=>{failed.add(record.id);measured.yardErrors.push({id:record.id,message:String(error?.message||error)});};
      for(const record of (yardRecords||records)){
        try{const assignment=yardFits.get(record.id);layouts.set(record.id,step(()=>yardLayout(record,assignment?.fit,assignment?.type,assignment?.plan?.buildings?.[0])));}catch(error){report(record,error);}
        if(performance.now()-slice>=3){await wait();if(!current())return null;slice=performance.now();}
      }
      for(const record of (yardRecords||records)){
        if(failed.has(record.id))continue;
        try{
        const assignment=yardFits.get(record.id),steps=yardPlantSteps({record,...assignment,layouts,height:h,aspects:atlas.aspects,mix,latitude:woodContext.latitude,data,rect:opts.lotRect,radiusFt:Math.min(opts.radiusFt,data.radius_ft),centre:opts.centre});
        let placed,houseCpu=0;
        do{
          const began=performance.now();placed=step(()=>steps.next());const elapsed=performance.now()-began;houseCpu+=elapsed;
          measured.yardLongestStepMs=Math.max(measured.yardLongestStepMs||0,elapsed);
          if(!placed.done&&performance.now()-slice>=3){await wait();if(!current()){steps.return();return null;}slice=performance.now();}
        }while(!placed.done);
        cpu+=houseCpu;longest=Math.max(longest,houseCpu);const yards=placed.value;
        all.push(...yards.shrubs,...yards.trees);
        }catch(error){report(record,error);}
        if(performance.now()-slice>=3){await wait();if(!current())return null;slice=performance.now();}
      }
      const distance=p=>distanceFromLot([p.x,p.y],opts.lotRect,opts.centre);
      const shrubs=all.filter(p=>p.shrub).sort((a,b)=>distance(a)-distance(b)||a.id-b.id).slice(0,YARD_SHRUB_LIMITS[tier]||600);
      measured.yardShrubs=shrubs.length;measured.yardTrees=all.filter(p=>!p.shrub).length;measured.yardPlacementMs=performance.now()-start;measured.yardPlacementCpuMs=cpu;measured.yardLongestHouseMs=longest;
      return step(()=>appendYardPlants(pendingPlants,h,opts,[...all.filter(p=>!p.shrub),...shrubs]));
    }
    try {
      await wait();if(!current())return false;
      if(!reuseGround){
        const terrain=step(()=>terrainGeometry(data,{...opts,height:h}));add(terrain,'terrain').material.userData.seasonLawn=true;
        await wait();if(!current()){discard();return false;}
        const roads=add(step(()=>roadGeometry(data,h,{...opts,lot:buildPlan.site.lot})),'roads');
        Object.assign(roads.material,{polygonOffset:true,polygonOffsetFactor:0,polygonOffsetUnits:2});
      }
      if(!reuseHouses&&!replacingLow) {
        await wait();if(!current()){discard();return false;}
        const plainOptions={...opts,picksFor,colourFor:(id,role)=>houseMaterial((role==='walls'?'wall:':'roof:')+id).colour};
        const plainRevision=picksRevision;
        const flatReference=key=>{const supplied=houseMaterial(key),id=key.slice(key.indexOf(':')+1);
          return new THREE.Color(FLAT_MATERIAL_COLOURS[id]||(supplied.material.map?(supplied.meanColor||supplied.colour||'#ffffff'):'#'+supplied.material.color.getHexString())).toArray();};
        const generator=houseParts(data,h,plainOptions);
        let houseStep,slice=performance.now(),longestHouse=2.5;
        do {
          const start=performance.now();
          houseStep=generator.next();
          const now=performance.now();measured.longestStepMs=Math.max(measured.longestStepMs,now-start);
          // Decay and cap the estimate: a GC pause must not leave the rest of
          // a dense build yielding after every house for several seconds.
          longestHouse=Math.max(2.5,Math.min(3,Math.max(longestHouse*.9,now-start)));
          // A house is atomic. Reserve its observed cost before starting the
          // next one, as well as yielding whenever the 4 ms budget is spent.
          if(!houseStep.done&&(now-slice>=4||now-slice+longestHouse>=4)) {
            await wait();if(!current()){generator.return();discard();return false;}
            slice=performance.now();
          }
        } while(!houseStep.done);
        const houses=houseStep.value;records=houses.records;
        shellMaterials=new Map([...houses.drawn].map(([id,m])=>[id,stampOf(m.wall,m.roof)]));
        if(tier==='low'&&houses.parts.size+5>15){
          const sizes={positions:0,normals:0,uvs:0,colours:0,indices:0},ranges=[];
          step(()=>{for(const [key,part]of houses.parts)if(key!=='opening-lit')for(const name of Object.keys(sizes))sizes[name]+=part[name].length;});
          const combined=step(()=>Object.fromEntries(Object.entries(sizes).map(([name,size])=>[name,name==='indices'?new (sizes.positions/3>65535?Uint32Array:Uint16Array)(size):new Float32Array(size)])));
          const offsets={positions:0,normals:0,uvs:0,colours:0,indices:0};let slice=performance.now();
          measured.plainMergeSteps=0;
          for(const [key,part] of [...houses.parts]){
            if(key==='opening-lit')continue;
            const reference=step(()=>flatReference(key));
            const vertex=offsets.positions/3,start=offsets.indices;
            for(const name of Object.keys(sizes)){
              for(let first=0;first<part[name].length;first+=2048){
                step(()=>{const end=Math.min(first+2048,part[name].length),offset=offsets[name];
                  for(let i=first;i<end;i++)combined[name][offset+i]=name==='colours'?part[name][i]*reference[i%3]:name==='indices'?part[name][i]+vertex:part[name][i];
                });measured.plainMergeSteps++;
                if(performance.now()-slice>=3){await wait();if(!current()){discard();return false;}slice=performance.now();}
              }
              offsets[name]+=part[name].length;
            }
            step(()=>{for(const r of houses.ranges.get(key)||[])ranges.push({...r,start:r.start+start,first:r.first+vertex,reference});});
            houses.parts.delete(key);houses.ranges.delete(key);
            if(performance.now()-slice>=3){await wait();if(!current()){discard();return false;}slice=performance.now();}
          }
          houses.parts.set('plain-low',combined);houses.ranges.set('plain-low',ranges);
        }
        const byId=new Map(records.map(h=>[h.id,h]));
        for(const [key,part] of houses.parts) {
          if(!part.indices.length)continue;
          const geo=new THREE.BufferGeometry();
          for(const [name,values,size] of [['position',part.positions,3],['normal',part.normals,3],['uv',part.uvs,2],['color',part.colours,3]])geo.setAttribute(name,new THREE.Float32BufferAttribute(values,size));
          geo.setIndex(ArrayBuffer.isView(part.indices)?new THREE.BufferAttribute(part.indices,1):part.indices);geo.computeBoundingSphere();
          const supplied=houseMaterial(key),mesh=tag(new THREE.Mesh(geo,supplied.material));
          mesh.name='neighbourhood-house-'+key;mesh.receiveShadow=true;
          Object.assign(mesh.userData,{shellRanges:houses.ranges.get(key)||[],shellIndices:geo.index.array.slice(),typed:new Set(),activeShells:(houses.ranges.get(key)||[]).map(r=>r.house)});
          const ranges=mesh.userData.shellRanges,attribute=geo.attributes.color;
          let liveReference=null;
          mesh.userData.repaintHouse=(id,generated=new Map())=>{
            const own=ranges.filter(r=>r.house===id);if(!own.length)return;
            const record=byId.get(id),finish=/^(wall|roof):(.*)$/.exec(key);
            if(finish){
              // One colour per house here. A texture arrival repaints the whole
              // street, so it must never regenerate house geometry.
              const roof=finish[1]==='roof',pick=picksFor(id)?.colours?.[finish[1]],reference=liveReference?.reference??supplied.colour;
              const rgb=pick&&!UNTINTED_MATERIALS.includes(finish[2])?exactTint(pick,reference,liveReference?.materialTint)
                :finishTint(roof?record.finish.roof:record.finish.wall,reference,finish[2],id,liveReference?.mapped,liveReference?.materialTint);
              for(const r of own){for(let v=r.first;v<r.first+r.vertices;v++)attribute.setXYZ(v,...rgb);attribute.addUpdateRange(r.first*3,r.vertices*3);}
              attribute.needsUpdate=true;return;
            }
            let result=generated.get(plainOptions);
            if(!result){const steps=houseParts({...data,houses:[record]},h,plainOptions);let n;do{n=steps.next();}while(!n.done);result=n.value;generated.set(plainOptions,result);}
            // Check every count before writing. A future colour-dependent shape
            // must rebuild rather than overwrite a neighbouring house.
            const sourceKey=r=>{
              const match=/^(wall|roof):/.exec(r.sourceKey),part=match?.[1],key=picksFor(id)?.materials?.[part];
              return part?part+':'+(KIT_MATERIALS[key]||record.finish[part==='roof'?'roof_material':'cladding']):r.sourceKey;
            };
            if(own.some(r=>result.parts.get(sourceKey(r))?.colours.length!==r.vertices*3)){
              queuePlainRebuild(id);
              return;
            }
            for(const r of own){
              const values=result.parts.get(sourceKey(r)).colours,part=/^(wall|roof):/.exec(r.sourceKey)?.[1],pick=part&&picksFor(id)?.colours?.[part];
              const pickedId=KIT_MATERIALS[picksFor(id)?.materials?.[part]];
              const effectiveId=pickedId||record.finish[part==='roof'?'roof_material':'cladding'];
              const rgb=pick&&!UNTINTED_MATERIALS.includes(effectiveId)?exactTint(pick):pickedId?slotColour({slot:part==='roof'?'roof':'cladding',id:pickedId},record.finish,id,0,colourFor):null;
              const reference=sourceKey(r)===r.sourceKey?r.reference:flatReference(sourceKey(r));
              for(let j=0;j<r.vertices;j++)for(let c=0;c<3;c++)attribute.array[(r.first+j)*3+c]=rgb?rgb[c]:values[j*3+c]*(reference?.[c]??1);
              attribute.addUpdateRange(r.first*3,r.vertices*3);
            }
            attribute.needsUpdate=true;
          };
          if(supplied.meanColor)mesh.userData.unwatchTint=watchTintReference(supplied,(reference,mapped,materialTint)=>{
            liveReference={reference,mapped,materialTint};
            for(const id of new Set(ranges.map(r=>r.house)))mesh.userData.repaintHouse(id);
            changedPaint();
          },{skipInitialUnmapped:true});
          mesh.userData.picksRevision=plainRevision;
          for(const id of new Set(ranges.map(r=>r.house)))if(picksFor(id)||plainRevision!==picksRevision)mesh.userData.repaintHouse(id);
          local.add(mesh);
        }
        await wait();if(!current()){discard();return false;}
        pendingPlants=step(()=>woodPlacements(data,h,opts));

      }
      if(replacingLow){records=builtRecords;pendingPlants=step(()=>woodPlacements(data,h,opts));}
      // A terrain edit can arrive while the shared atlas is still baking.
      // Reusing houses must not orphan the superseded build's pending woods.
      // Woods kept through a replacement still fit the houses before it.
      if(reuseHouses&&(woodsStale||!reuse.some(o=>o.name==='neighbourhood-woods')))
        pendingPlants=step(()=>woodPlacements(data,h,opts));
      if(birds&&reuseGround&&reuseWoods)reuse.push(birds.mesh);
      const next=[...local.children,...reuse];clear(next,reuseGround&&reuseWoods);for(const o of next)group.add(o);
      for(const mesh of group.children)if(mesh.userData.repaintHouse&&mesh.userData.picksRevision!==picksRevision){for(const id of new Set(mesh.userData.shellRanges.map(r=>r.house)))mesh.userData.repaintHouse(id);mesh.userData.picksRevision=picksRevision;}
      woodsStale=(woodsStale||replacingLow||holdWoods)&&reuse.some(o=>o.name==='neighbourhood-woods');
      sweep();
      group.visible=!hidden;if(!hiddenDepth)scene.add(group);group.updateMatrixWorld(true);key=nextKey;shellsKey=nextShellsKey;builtPayload=payload?.stamp===data.stamp?payload:data;
      measured.shellsMs=performance.now()-started;metrics=measured;
      builtRequestKey=requested;builtGroundKey=nextGroundKey;builtStyle=startStyle;builtRecords=yardRecords||records;
      // Kept shells keep their record: they may be drawn in an older pick.
      if(shellMaterials){plainMaterials=shellMaterials;drawnMaterials.clear();for(const [id,stamp]of plainMaterials)drawnMaterials.set(id,stamp);}
      if(!reuseHouses)builtMaterials=streetMaterials();
      builtYardFits=yardFits;builtWoodMixKey=woodMixKey;
      typesComplete=!kit||reuseHouses||!records.length;
      if(!reuseHouses&&!replacingLow){measured.plain_lots=records.length;screenLightErrors=[];}
      const hasPlanting=!!pendingPlants&&!!(pendingPlants.count||(yardRecords||records).some(r=>r.shrubs?.length||r.trees?.length));
      if(hasPlanting&&Date.now()>=woodsRetryAt)waitingWoods=version;
      else if(pendingPlants&&!hasPlanting){woodsRetryAt=0;clearTimeout(woodsRetryTimer);woodsRetryTimer=null;}
      measured.houseTriangles=houseTriangles();
      onChange(handle); // Every house has a shell before any type starts.
      if(!current())return false;
      if(hasPlanting&&Date.now()>=woodsRetryAt) {
        clearTimeout(woodsRetryTimer);woodsRetryTimer=null;
        if(!atlasLease&&(retryRequested||woodsRetryDue())){automaticRetryUsed=true;retryRequested=false;}
        atlasLease??=acquireWoods({wait:()=>later(()=>isGestureActive()||isPaused(),()=>!stopped),canBake:()=>!stopped&&!isPaused()&&!isGestureActive()});
        const lease=atlasLease;
        lease.ready.then(async atlas=>{
          if(!atlas){
            if(waitingWoods===version)waitingWoods=null;
            // Release a failed lease even when a newer build has superseded this one.
            if(lease.error&&!stopped){
              woodsRetryAt=Date.now()+30000;
              if(!automaticRetryUsed&&woodsRetryTimer===null)woodsRetryTimer=setTimeout(()=>{
                woodsRetryTimer=null;if(stopped)return;retryRequested=true;
                // A timer may fire a moment before the wall clock says so.
                woodsRetryAt=Math.min(woodsRetryAt,Date.now());build();
              },30000);
              if(atlasLease===lease){atlasLease=null;lease.release();}
            }
            if(current())measured.woodsError=lease.error||'Woods atlas unavailable';
            return;
          }
          if(!current())return;
          woodsRetryAt=0;clearTimeout(woodsRetryTimer);woodsRetryTimer=null;
          await yardReady;if(!current())return;
          const plants=await placeYards(atlas);if(!plants||!current())return;
          await wait();if(!current())return;
          if(waitingWoods===version)waitingWoods=null;
          try {
            const trees=tag(woodMesh(plants,atlas));trees.receiveShadow=true;
            const oldWoods=group.children.filter(o=>o.name==='neighbourhood-woods'||o.userData.woodNear);
            release(oldWoods);for(const old of oldWoods)old.removeFromParent();
            dropBirds();
            group.add(trees);woodsStale=false;group.updateMatrixWorld(true);measured.woodsBakeMs=atlas.bakeMs;measured.woodsSurfaceError=atlas.surfacePackError||atlas.surfaceBakeError?.find(Boolean)||null;measured.woodsPlants=plants.count;
            const nearTrees=mountNearTrees(trees,{tier,rect:opts.lotRect,tag,buildModel:buildNearTree,
              wait:()=>later(()=>isGestureActive()||isPaused(),()=>!stopped&&trees.parent===group),
              canBuild:()=>!isGestureActive()&&!isPaused(),
              onChange(controller){if(stopped||trees.parent!==group)return;group.updateMatrixWorld(true);measured.nearTrees=controller.stats;onChange(handle);}});
            Object.defineProperty(trees.userData,'woodNearTrees',{value:nearTrees});
            nearTreeController=nearTreesLoading=nearTrees;
            nearTrees.ready.then(()=>{if(nearTreesLoading===nearTrees){nearTreesLoading=null;ensureBirds();}});
            measured.nearTrees=nearTrees.stats;
            // A subscriber may synchronously dispose the view on this event.
            // Install the card's owner first so that disposal also cancels it.
            onChange(handle);
          } catch(error) {measured.woodsError=String(error?.message||error);}
        }).catch(error=>{if(waitingWoods===version)waitingWoods=null;measured.woodsError=String(error?.message||error);});
      }

      if(!current())return false;
      if(!typesComplete) {
        const distance=f=>distanceFromLot(f.position,opts.lotRect,opts.centre);
        let selected,sampledGrades;
        try {
          // A street that has styles uses them. A retry that falls due meanwhile
          // runs beside the build and brings its own rebuild.
          if(loadedKits?.kits.size)void retryKits();
          else if(!kitsPromise&&(!kitsFailed||kitsRetryDue()))kitsPromise=loadKits(fetchKitJson).then(result=>{
            loadedKits=result; // Kept even if the build that asked is superseded.
            kitsFailed=!result.kits.size||!!result.kitProblems.length;
            if(kitsFailed){kitsPromise=null;kitsRetryAt=Date.now()+30000;}
            else kitsRetryAt=0;
            return result;
          },error=>{kitsPromise=null;kitsFailed=true;kitsRetryAt=Date.now()+30000;throw error;});
          const selectionKits=kitsPromise?await kitsPromise:loadedKits;
          if(!current())return false;
          building.style=styleKey(data,selectionKits);
          building.key=requestKey(data);builtRequestKey=building.key;
          if(!selectionKits?.kits.size)throw Error(selectionKits?.problems.join('; ')||metrics.error||'No neighbourhood kits loaded.');
          if(selectionKits.problems.length)measured.error=selectionKits.problems.join('; ');
          const ids=[...selectionKits.kits.keys()],seen=new Set();
          const validMix=(Array.isArray(data.mix)?data.mix:[]).filter(entry=>{
            if(mixProblems([entry],ids).length||seen.has(entry.kit))return false;
            seen.add(entry.kit);return true;
          });
          const mix=validMix.length?validMix:defaultMix(selectionKits.kits);
          await wait();if(!current())return false;
          const recordDistance=r=>distance({position:housePosition(r)});
          const selecting=houseTypeSteps(records,{kits:selectionKits.kits,templates:selectionKits.templates,mix,tier,distance:recordDistance,seed:data.seed??0,near:NEAR_MAX,height:h});
          let selection,slice=performance.now();
          try{do{
            selection=step(()=>selecting.next());
            if(!selection.done&&performance.now()-slice>=3){await wait();if(!current())return false;slice=performance.now();}
          }while(!selection.done);selected=selection.value;}
          finally{selecting.return();}
          sampledGrades=selected.sampledPoints.map(([x,y])=>[x,y,garageHeight(h,x,y)]);
          measured.dropped_specs=selected.dropped_specs;
          measured.template_lots=selected.template_lots;
          measured.fallback_lots=selected.fallback_lots;
          key=buildKey(nextShellsKey,data,selectionKits);
          builtStyle=styleKey(data,selectionKits);failedHouses.clear();
        } catch(error) {
          if(!current())return false;
          for(const record of records)failBuild(record.id);
          measured.error=String(error?.message||error);
          typesComplete=true;resolveYards();metrics=measured;onChange(handle);return await finishStreet();
        }
        const nearIds=new Set(Object.entries(selected.assign).filter(([,f])=>distance(f)<=nearFt)
          .sort(([a,f],[b,g])=>distance(f)-distance(g)||a.localeCompare(b)).slice(0,NEAR_MAX).map(([id])=>id));
        const byType=new Map(selected.types.map(t=>[t.id,t]));
        const assign=Object.fromEntries(Object.entries(selected.assign).filter(([id,f])=>nearIds.has(id)||byType.get(f.type).spec.template));
        const full=new Set(Object.entries(tier==='low'?{}:assign).filter(([id,f])=>nearIds.has(id)&&byType.get(f.type).own).map(([,f])=>f.type));
        const distances=new Map(),nearestByType=new Map(),assignedTypes=new Set();
        for(const [id,f]of Object.entries(assign))step(()=>{const d=distance(f);distances.set(id,d);assignedTypes.add(f.type);nearestByType.set(f.type,Math.min(nearestByType.get(f.type)??Infinity,d));});
        const nearest=t=>nearestByType.get(t.id)??Infinity;
        const types=step(()=>selected.types.filter(t=>assignedTypes.has(t.id))
          .sort((a,b)=>Number(full.has(a.id))-Number(full.has(b.id))||nearest(a)-nearest(b)||a.id.localeCompare(b.id)));
        if(!replacingLow)measured.plain_lots=records.length;
        // Fetch ahead with six workers. Store errors as values so a missing file
        // cannot reject an unrelated type or leave an unhandled rejection.
        const lightFiles=new Map(),lightIds=[...new Map(types.filter(t=>t.spec.template).map(t=>[typeLightKey(t),{id:t.spec.template,rev:t.template?.rev}]))];
        const lightStart=performance.now();let cursor=0;
        const fetching=Promise.all(Array.from({length:Math.min(6,lightIds.length)},async()=>{
          while(current()&&cursor<lightIds.length){const [key,{id,rev}]=lightIds[cursor++];
            if(lightCache.has(key)){lightFiles.set(key,{id,rev,house:lightCache.get(key)});continue;}
            const failure=lightFailures.get(key);
            if(failure){lightFiles.set(key,failure);continue;}
            try{const house=await loadLight(id,fetchLightBytes,rev);if(stopped)return;lightCache.set(key,house);lightFailures.delete(key);lightFiles.set(key,{id,rev,house});}
            catch(error){if(stopped)return;const failure={id,rev,error,retryAt:Date.now()+30000};lightFailures.set(key,failure);lightFiles.set(key,failure);armLightRetry();}
          }
        })).then(()=>{measured.lightLoadMs=performance.now()-lightStart;});
        if(tier==='low'){
          let replacement=null;
          try {
            await fetching;if(!current())return false;
            const nextLightErrors=[];
            for(const file of lightFiles.values())if(file.error)nextLightErrors.push({id:file.id,rev:file.rev,message:String(file.error?.message||file.error)});
            const shellCosts=new Map();let plainTriangles=0;
            for(const mesh of group.children)for(const r of mesh.userData.shellRanges||[]){shellCosts.set(r.house,(shellCosts.get(r.house)||0)+r.count/3);plainTriangles+=r.count/3;}
            // Reserve real pending woods/front trees plus the per-street shrub
            // limit. The tree cap is shared with woods, shrubs are additional.
            const frontTrees=records.reduce((n,r)=>n+(r.trees?.length||0),0);
            const plantReserve=(Math.min(1500,(pendingPlants?.count||0)+frontTrees)+YARD_SHRUB_LIMITS.low)*4;
            const onScreenPlants=group.children.filter(o=>o.name==='neighbourhood-woods'||o.userData.woodNear).reduce((n,o)=>n+(o.isInstancedMesh?o.count:1)*(o.geometry?.index?.count??o.geometry?.attributes.position.count??0)/3,0);
            const otherTriangles=Math.max(plantReserve,onScreenPlants)+group.children.filter(o=>!o.name.startsWith('neighbourhood-house-')&&o.name!=='neighbourhood-woods'&&!o.userData.woodNear).reduce((n,o)=>n+(o.geometry?.index?.count??o.geometry?.attributes.position.count??0)/3,0);
            const merging=lowHouseSteps({selected,records,height:h,centre:opts.centre,lightFiles,colourFor,picksFor,litMaterial:houseMaterial('opening-lit').material,distance,plainTriangles,shellCosts,otherTriangles});
            let next,slice=performance.now();
            try{do{const began=performance.now();next=step(()=>merging.next());measured.lowLongestStepMs=Math.max(measured.lowLongestStepMs||0,performance.now()-began);if(!next.done&&performance.now()-slice>=3){await wait();if(!current())return false;slice=performance.now();}}while(!next.done);replacement=next.value;}
            finally{merging.return();}
            if(!current())return false;
            // Samples include every ground contact, not only garage probes.
            for(const record of records){step(()=>houseGround(record,(x,y)=>{sampledGrades.push([x,y,garageHeight(h,x,y)]);return h(x,y);}));if(performance.now()-slice>=3){await wait();if(!current())return false;slice=performance.now();}}
            const yardPlans=new Map(),nextFits=new Map();
            for(const id of replacement.ids){step(()=>{const fit=selected.assign[id],type=byType.get(fit.type);if(!yardPlans.has(type.id))yardPlans.set(type.id,typePlan(type));nextFits.set(id,{fit,type,plan:yardPlans.get(type.id)});});if(performance.now()-slice>=3){await wait();if(!current())return false;slice=performance.now();}}
            step(()=>{
              lowHouses?.dispose();lowHouses=replacement;replacement=null;
              for(const id of lowHouses.ids)lowHouses.repaint(id);
              for(const mesh of lowHouses.meshes){tag(mesh);mesh.receiveShadow=true;group.add(mesh);}
              swapShells(lowHouses.ids,true);
              yardFits.clear();for(const [id,fit] of nextFits)yardFits.set(id,fit);
            });
            measured.lightErrors=nextLightErrors;Object.assign(measured,lowHouses.stats);measured.houseTriangles=houseTriangles();
            measured.light_lots=lowHouses.ids.length;measured.plain_lots=records.length-lowHouses.ids.length;
            measured.borrowed_lots=lowHouses.ids.filter(id=>selected.assign[id].borrowed).length;
            measured.shrunk_lots=lowHouses.ids.filter(id=>selected.assign[id].shrunk).length;
            garageSamples=sampledGrades;screenLightErrors=[...measured.lightErrors];typesComplete=true;resolveYards();group.updateMatrixWorld(true);
            onChange(handle);return await finishStreet();
          }catch(error){if(!current())return false;for(const id of Object.keys(assign))failBuild(id);measured.error=String(error?.message||error);typesComplete=true;resolveYards();onChange(handle);return await finishStreet();}
          finally{replacement?.dispose();}
        }
        let controller=null;
        try {
          const plans=new Map(),finishes=[];
          await fetching;if(!current())return false;
          for(const type of types){
            try {plans.set(type.id,typePlan(type));}
            catch(error) {for(const [id,fit]of Object.entries(assign))if(fit.type===type.id)failBuild(id);measured.error=String(error?.message||error);}
            await wait();if(!current())return false;
          }
          await fetching;if(!current())return false;
          for(const file of lightFiles.values())if(file.error)measured.lightErrors.push({id:file.id,rev:file.rev,message:String(file.error?.message||file.error)});
          // Keep one distance frontier, chosen once before batches capture assign.
          const shells=new Map(),costs=new Map(),lotsByType=new Map();
          const entries=Object.entries(assign);
          const lightCost=id=>costs.get(id)||0;
          const near=([a],[b])=>distances.get(a)-distances.get(b)||a.localeCompare(b);
          const lotsFor=type=>lotsByType.get(type.id)||[];
          // Budget work is measured just like geometry work. Cache each lot's
          // distance and light cost once; never scan the street in a comparator.
          function* budgetSteps(){
            for(const mesh of group.children)for(const r of mesh.userData.shellRanges||[]){
              shells.set(r.house,(shells.get(r.house)||0)+r.count/3);yield;
            }
            for(const [id,f]of entries){
              const house=lightFiles.get(typeLightKey(byType.get(f.type)))?.house;
              costs.set(id,house?.meshes.reduce((n,m)=>n+m.index.length/3*(m.slot.slot==='glass'&&litWindows(id,[...new Set(m.ranges.map(r=>r.openingId).filter(Boolean))].slice(0,127)).size?2:1),0)??0);yield;
            }
            const extra=id=>{const cost=lightCost(id);return cost?cost-(shells.get(id)||0):0;};
            let budgetTotal=[...shells.values()].reduce((a,b)=>a+b,0);
            for(const [id,f]of entries){if(full.has(f.type))budgetTotal+=FULL_TRIANGLES-(shells.get(id)||0);yield;}
            let wanted=budgetTotal;
            for(const [id,f]of entries){if(!full.has(f.type))wanted+=extra(id);yield;}
            const fullEntries=entries.filter(([,f])=>full.has(f.type)).sort(near).slice(FULL_MIN).reverse();yield;
            for(const [id,f]of fullEntries){
              if(wanted<=HOUSE_TRIANGLES)break;
              if(!lightCost(id))continue;
              const saved=FULL_TRIANGLES-(shells.get(id)||0);
              full.delete(f.type);budgetTotal-=saved;wanted+=extra(id)-saved;yield;
            }
            const lightEntries=entries.filter(([,f])=>!full.has(f.type)).sort(near);yield;
            let atLimit=false;
            for(const [id,f]of lightEntries){
              const cost=lightCost(id);
              if(!cost){delete assign[id];yield;continue;}
              const next=budgetTotal+cost-(shells.get(id)||0);
              if(atLimit||next>HOUSE_TRIANGLES){atLimit=true;delete assign[id];measured.budget_lots++;}
              else budgetTotal=next;
              yield;
            }
            for(const [id,f]of Object.entries(assign)){
              if(!lotsByType.has(f.type))lotsByType.set(f.type,[]);
              lotsByType.get(f.type).push([id,f]);yield;
            }
            return types.filter(t=>plans.has(t.id)&&lotsFor(t).length)
              .sort((a,b)=>Number(full.has(a.id))-Number(full.has(b.id))||nearest(a)-nearest(b)||a.id.localeCompare(b.id));
          }
          const budgeting=budgetSteps();let budgetStep,slice=performance.now();
          try{do{
            const start=performance.now();budgetStep=step(()=>budgeting.next());
            measured.budgetLongestStepMs=Math.max(measured.budgetLongestStepMs||0,performance.now()-start);
            if(!budgetStep.done&&performance.now()-slice>=3){await wait();if(!current())return false;slice=performance.now();}
          }while(!budgetStep.done);}finally{budgeting.return();}
          const planned=budgetStep.value;
          // Actual rendered triangle count, including the second glass pass.
          const bakeCost=(baked,lots)=>lots.reduce((sum,[id])=>sum+Object.entries(baked.source).reduce((n,[key,g])=>{
            const windows=[...new Set((g.userData.partRanges||[]).map(r=>r.openingId).filter(Boolean))].slice(0,127);
            return n+g.index.count/3*(baked.slots[key].slot==='glass'&&litWindows(id,windows).size?2:1);
          },0),0);
          const updateHouseTriangles=()=>{measured.houseTriangles=houseTriangles();};
          updateHouseTriangles();
          const fixed=new Set(),foldable=new Set(['cladding','roof','porch','foundation']);
          let fullBudgetReached=false;
          const slotKey=d=>JSON.stringify([d.slot,d.id]),litGlass=(ranges,lots)=>{
            const windows=[...new Set((ranges||[]).map(r=>r.openingId).filter(Boolean))].slice(0,127);
            return lots.some(([id])=>litWindows(id,windows).size);
          };
          const note=(d,ranges,lots)=>{
            if(foldable.has(d.slot)){finishes.push({...d,count:lots.length});return;}
            fixed.add(slotKey(d));
            if(d.slot==='glass'&&litGlass(ranges,lots))fixed.add(slotKey({slot:'glass-lit',id:d.id}));
          };
          // Finishes are planned from the light files, so light houses never
          // wait for a full bake. A full bake draws the same finishes and its
          // door hardware; anything else it brings is settled when it arrives.
          for(const type of planned){
            const lots=lotsFor(type),file=lightFiles.get(typeLightKey(type));
            step(()=>{
              if(file?.house){const resolver=resolveHouseParts(file.house.meshes);
                for(const m of file.house.meshes)for(const lot of lots){
                  const finish=pickedFinish(m.slot,resolver,picksFor(lot[0]));
                  note({...m.slot,id:finish.id,picked:!!picksFor(lot[0])?.materials?.[resolver.partOf(m.slot)]},m.ranges,[lot]);
                }}
              else{
                const b=plans.get(type.id).buildings[0];
                for(const id of new Set([b.materials.siding,...b.levels.map(l=>l.materials?.cladding_split?.material),
                  ...b.walls.map(w=>w.cladding_split?.material),...(b.chimneys||[]).map(c=>c.material)].filter(Boolean).map(r=>r.id)))note({slot:'cladding',id},null,lots);
                note({slot:'roof',id:b.materials.roof.id},null,lots);
                for(const slot of ['trim','door'])note({slot,id:'painted_trim'},null,lots);
                note({slot:'glass',id:'pane'},null,lots);
                if((b.openings||[]).some(o=>o.kind==='garage'))note({slot:'garage',id:'painted_trim'},null,lots);
              }
              if(full.has(type.id))note({slot:'trim',id:'door_hardware'},null,lots);
            });
          }
          // Reserve only final scene draws: terrain/roads/plants plus shell
          // batches with lots outside the planned frontier. Near wood models
          // keep their separate budget. Transient replacement shells may peak.
          const plannedIds=new Set(planned.filter(t=>lightFiles.get(typeLightKey(t))?.house).flatMap(t=>lotsFor(t).map(([id])=>id)));
          const existing=step(()=>Number(hasPlanting&&!group.getObjectByName('neighbourhood-woods'))+group.children.filter(o=>{
            if(!o.isMesh||o.userData.woodNear||o.userData.birds)return false;
            if(o.userData.shellRanges)return o.userData.shellRanges.some(r=>!plannedIds.has(r.house));
            return (!o.isInstancedMesh||o.count>0)&&Math.min(o.geometry.drawRange.count,o.geometry.index?.count??o.geometry.attributes.position.count)>0;
          }).length);
          const finishBudget=30-(viewer?1:0)-existing-fixed.size;
          const aliases=step(()=>materialAliases(finishes,finishBudget));
          measured.unfoldedDraws=existing+fixed.size+new Set(finishes.map(slotKey)).size;
          const drawn=new Set([...fixed,...finishes.map(d=>slotKey({slot:d.slot,id:aliases.get(slotKey(d))||d.id}))]);
          const committed=new Set(),pickedKeys=new Set(finishes.filter(f=>f.picked).map(slotKey));
          const settle=(baked,lots)=>{
            for(const [key,g]of Object.entries(baked.source)){
              const d=baked.slots[key],k=slotKey(d);if(!g.index.count)continue;
              if(d.part&&lots.some(([id])=>picksFor(id)?.materials?.[d.part]))pickedKeys.add(k);
              const warm=d.slot==='glass'&&litGlass(g.userData.partRanges,lots);
              if(warm)drawn.add(slotKey({slot:'glass-lit',id:d.id}));
              const known=aliases.has(k)||drawn.has(k);if(known&&!warm)continue;
              if(!known){drawn.add(k);finishes.push({...d,count:lots.length});}
              while(existing+drawn.size>30-(viewer?1:0)){
                const groups=new Map();
                for(const f of finishes){
                  const id=aliases.get(slotKey(f))||f.id;
                  if(!groups.has(f.slot))groups.set(f.slot,new Map());
                  const rows=groups.get(f.slot);rows.set(id,(rows.get(id)||0)+f.count);
                }
                const candidates=[...groups].flatMap(([slot,rows])=>foldable.has(slot)&&rows.size>1?[...rows].filter(([id])=>!committed.has(slotKey({slot,id}))&&!pickedKeys.has(slotKey({slot,id}))).map(([id,count])=>({slot,id,count})):[]);
                const secondary=candidates.some(f=>['porch','foundation'].includes(f.slot));
                const rare=candidates.filter(f=>!secondary||['porch','foundation'].includes(f.slot)).sort((a,b)=>a.count-b.count||a.slot.localeCompare(b.slot)||a.id.localeCompare(b.id))[0];
                // Already drawn porch/foundation batches cannot be folded away.
                // A completely new slot has no compatible target and is drawn even at 30.
                if(!rare)break;
                const target=[...groups.get(rare.slot)].filter(([id])=>id!==rare.id).sort(([a,x],[b,y])=>y-x||a.localeCompare(b))[0][0];
                const from=slotKey(rare);aliases.set(from,target);drawn.delete(from);
                for(const [key,id]of aliases)if(id===rare.id&&JSON.parse(key)[0]===rare.slot)aliases.set(key,target);
              }
            }
            measured.picked_draws_over=Math.max(0,existing+drawn.size+(viewer?1:0)-30);
            measured.materialAliases=[...aliases];
          };
          measured.picked_draws_over=Math.max(0,existing+drawn.size+(viewer?1:0)-30);
          measured.materialAliases=[...aliases];
          const partsFor=(type,baked)=>{
            const meshes=lightFiles.get(typeLightKey(type))?.house?.meshes||Object.entries(baked.source).map(([key,g])=>({slot:baked.slots[key],position:g.attributes.position.array,index:g.index.array}));
            const resolver=resolveHouseParts(meshes);
            for(const [id,fit] of lotsFor(type))if(looks.get(id)?.type!==type)looks.set(id,{resolver,meshes,fit,type,full:full.has(type.id),automatic:Object.fromEntries(['wall','roof'].map(part=>{const original=resolver.main[part]?.id;return [part,aliases.get(slotKey({slot:part==='wall'?'cladding':'roof',id:original}))||original];}))});
            return resolver;
          };
          controller=createTypeBatches({assign,records,height:h,materialFor:typeMaterial,colourFor,picksFor,partsFor,onPaint:changedPaint,aliases,tag});typeBatches=controller;garageSamples=[];
          replaceHouse=async id=>{
            // One worker per house. Its desired material is read again after every
            // wait; changing back to the visible material cancels pending work.
            if(swaps.has(id)||houseFailed(id))return;
            const owner=controller,version=epoch,look=looks.get(id);if(!look)return;
            const alive=()=>!stopped&&epoch===version&&typeBatches===owner;
            const token={id};swaps.set(id,token);
            try{while(alive()&&materialStamp(id)!==drawnMaterials.get(id)){
              const stamp=materialStamp(id),materials=picksFor(id)?.materials||{},valid=()=>alive()&&materialStamp(id)===stamp;
              let baked=null,adding=null;
              try{
                await later(()=>isGestureActive()||isPaused(),alive);if(!valid())continue;
                let isFull=look.full;
                baked=isFull?await bakeType(typePlan(look.type,materials,look.resolver.main),kit,tier,{beforeExtract:async()=>{await later(()=>isGestureActive()||isPaused(),alive);if(!valid())throw Object.assign(Error('Superseded'),{name:'AbortError'});}}):lightBake(look.type,lightFiles.get(typeLightKey(look.type)).house);
                if(!valid()){baked.dispose();baked=null;continue;}
                // A finished street never disappears for a pick. Shared batches
                // bound extra draws; the next load folds automatic finishes.
                const newCost=bakeCost(baked,[[id,look.fit]]),oldCost=owner.meshes.reduce((n,m)=>n+m.userData.instances.filter(i=>i.house===id).reduce((v,i)=>v+m.getGeometryRangeAt(i.geometryId,{}).count/3,0),0);
                const light=lightFiles.get(typeLightKey(look.type))?.house;
                if(isFull&&light&&houseTriangles()-oldCost+newCost>HOUSE_TRIANGLES*1.1){baked.dispose();baked=lightBake(look.type,light);isFull=false;}
                adding=owner.addSteps(look.type,baked,{hidden:true,only:[id],token,geometryKey:isFull?null:look.type.id});baked=null;let n,slice=performance.now();
                do{n=adding.next();if(!n.done&&performance.now()-slice>=3){await later(()=>isGestureActive()||isPaused(),alive);if(!valid())break;slice=performance.now();}}while(!n.done);
                adding.return();adding=null;
                if(!valid()){owner.cancel(token);continue;}
                for(const mesh of owner.meshes)if(mesh.parent!==group)group.add(mesh);
                // No yield between showing the new house and retiring the old one.
                owner.replace(token,id);drawnMaterials.set(id,stamp);owner.repaint(id);
                failedHouses.delete(id);stampMaterials();metrics.houseTriangles=houseTriangles();metrics.picked_draws_over=Math.max(0,budgetDraws()-30);group.updateMatrixWorld(true);onChange(handle);
              }catch(error){if(valid()){failHouse(id);metrics.error=String(error?.message||error);stampMaterials();break;}}
              finally{adding?.return();baked?.dispose();owner.cancel(token);}
            }}finally{if(swaps.get(id)===token)swaps.delete(id);if(epoch!==version){lostSwaps.add(id);resumeSwaps();}changedPaint();}
          };
          for(const type of planned) {
            try {
            await wait();if(!current())return false;
            const lots=lotsFor(type),file=lightFiles.get(typeLightKey(type));let baked,isFull=full.has(type.id),bakedMaterials=null;
            if(isFull&&!fullBudgetReached){
              try{
                const meshes=file?.house?.meshes,picked=picksFor(lots[0]?.[0])?.materials;
                bakedMaterials=structuredClone(picked||{});
                const bakedPlan=picked&&Object.keys(picked).length?typePlan(type,picked,meshes?resolveHouseParts(meshes).main:null):plans.get(type.id);
                baked=await bakeType(bakedPlan,kit,tier,{beforeExtract:async()=>{await wait();if(!current())throw Object.assign(new Error('Superseded'),{name:'AbortError'});}});
                if(!current()){baked.dispose();return false;}
                if(houseTriangles()-lots.reduce((n,[id])=>n+(shells.get(id)||0),0)+bakeCost(baked,lots)>HOUSE_TRIANGLES){baked.dispose();baked=null;fullBudgetReached=true;}
              }catch(error){if(!current())return false;measured.error=String(error?.message||error);}
            }
            if(!baked){
              isFull=false;if(!file?.house)continue; // Missing files keep their existing bounded retry policy.
              baked=step(()=>lightBake(type,file.house));
            }
            measured.longestStepMs=Math.max(measured.longestStepMs,baked.stats.build_ms,baked.stats.extract_ms+(baked.stats.dispose_ms||0));
            await wait();if(!current()){baked.dispose();return false;}
            if(isFull)step(()=>settle(baked,lots));
            // Yield on time spent, not on every piece: an idle wait costs a frame.
            const adding=controller.addSteps(type,baked,{hidden:true,materialPicks:isFull?bakedMaterials:null,geometryKey:isFull?null:type.id});let next,slice=performance.now();
            try{do{next=step(()=>adding.next());if(!next.done&&performance.now()-slice>=3){await wait();if(!current())return false;slice=performance.now();}}while(!next.done);}
            finally{adding.return();}
            const ids=next.value;
            for(const mesh of controller.meshes)committed.add(slotKey({slot:mesh.userData.slot,id:mesh.userData.materialId}));
            for(const id of ids)if(looks.has(id))looks.get(id).full=isFull;
            measured[isFull?'full_lots':'light_lots']+=ids.length;measured.plain_lots-=ids.length;
            measured.borrowed_lots+=ids.filter(id=>assign[id].borrowed).length;
            measured.shrunk_lots+=ids.filter(id=>assign[id].shrunk).length;
            for(const mesh of controller.meshes)if(mesh.parent!==group)group.add(mesh);
            for(const id of ids)yardFits.set(id,{fit:assign[id],type,plan:plans.get(type.id)});
            step(()=>{for(const id of ids)controller.repaint(id);controller.show(type.id);for(const id of ids)drawnMaterials.set(id,controller.materialStamp(id));swapShells(ids);updateHouseTriangles();});group.updateMatrixWorld(true);onChange(handle);
            } catch(error) {
              if(!current())return false;
              for(const [id]of lotsFor(type)){looks.delete(id);failBuild(id);}
              controller.cancel(type.id);
              updateHouseTriangles();measured.error=String(error?.message||error);onChange(handle);
            }
          }
          if(!current())return false;
          if(controller.meshes.length)garageSamples=sampledGrades;
          typesComplete=true;
          for(const id of Object.keys(assign))changeHouse(id);
        } catch(error) {
          // Batch setup failure leaves complete, usable shells for every house.
          if(!current())return false;
          controller?.dispose();yardFits.clear();typeBatches=null;replaceHouse=null;looks.clear();garageSamples=[];swapShells([],true);
          for(const [id,stamp]of plainMaterials)drawnMaterials.set(id,stamp);
          for(const id of Object.keys(assign))failBuild(id);
          measured.error=String(error?.message||error);typesComplete=true;onChange(handle);
        } finally {if(controller!==typeBatches)controller?.dispose();}
      }
      resolveYards();
      return await finishStreet();
    } catch(error) {discard();if(current()){clear();payload=null;onChange(handle);}return false;}
    finally {resolveYards();if(building?.version===version)building=null;ensureBirds();rebuildForLights();rebuildForKits();resumeSwaps();}
  }
  const handle={group,ready:null,
    houseAt:raycaster=>housePicker.houseAt(raycaster),
    houseBox:id=>housePicker.houseBox(id),
    async acceptHouseColours(house_colours,house){
      if(stopped)return;
      if(house!==undefined){
        if(fetching)savedPicks.set(house,{picks:cleanPicks(house_colours?.houses?.[house]),fetch:fetchEpoch});
        // Other houses may have acknowledged newer writes while this answer
        // travelled. Only this write's house is authoritative in its snapshot.
        const houses=Object.fromEntries(fetchedPicks),saved=cleanPicks(house_colours?.houses?.[house]);
        if(saved)houses[house]=saved;else delete houses[house];
        house_colours={...house_colours,houses};
      }
      await receivePicks({house_colours});
      if(payload){const previous=payload;payload={...payload,house_colours:liveColours(house_colours)};if(builtPayload===previous)builtPayload=payload;}
    },
    housePicks(id){return cleanPicks(picksFor(id));},
    setHousePicks(id,value){
      if(stopped)return;
      const before=picksFor(id),next=cleanPicks(value);heldPicks.set(id,next);
      if(!samePicks(before,next)){picksRevision++;changeHouse(id);changedPaint();}
    },
    releaseHousePicks(id){
      if(stopped)return;
      const ids=id===undefined?[...heldPicks.keys()]:[id];let changed=false;
      for(const key of ids){const before=picksFor(key);heldPicks.delete(key);if(!samePicks(before,picksFor(key))){changeHouse(key);changed=true;}}
      if(changed){picksRevision++;changedPaint();}
    },
    houseLook(id){
      if(stopped)return null;
      const record=builtRecords.find(h=>h.id===id)||payload?.houses?.find(h=>h.id===id);if(!record)return null;
      const picked=cleanPicks(picksFor(id)),colours={},materials={};
      const kitName=material=>Object.keys(KIT_MATERIALS).find(key=>KIT_MATERIALS[key]===material)||material;
      const typed=lowHouses?.ids.includes(id)||typeBatches?.meshes.some(m=>m.userData.instances.some(i=>i.house===id));
      let look=typed?looks.get(id):null;
      if(typed&&!look){const row=builtYardFits.get(id),meshes=lightCache.get(typeLightKey(row?.type))?.meshes;if(meshes)look={...row,meshes,resolver:resolveHouseParts(meshes)};}
      if(look){
        const {resolver,meshes,fit}=look;
        // A part shows its largest surface, not whichever the file lists first.
        const areas=new Map(meshes.map(m=>[m,meshAreaFt2(m)]));
        for(const {slot} of [...meshes].sort((a,b)=>areas.get(b)-areas.get(a))){const part=resolver.partOf(slot);if(!part||colours[part])continue;
          const finish=pickedSlot(slot,resolver,picked),pick=pickedColour(slot,resolver,picked);
          colours[part]=pick||(UNTINTED_MATERIALS.includes(finish.id)&&!finish.painted&&FLAT_MATERIAL_COLOURS[finish.id])||'#'+new THREE.Color().fromArray(slotColour(finish,fit.palette,'',0,colourFor)).getHexString();
        }
        for(const part of ['wall','roof'])materials[part]=picked?.materials[part]||kitName(resolver.main[part]?.id);
        // A brick the plan's owner painted takes a colour here too.
        const painted=['wall','roof'].filter(part=>resolver.main[part]?.painted&&KIT_MATERIALS[materials[part]]===resolver.main[part].id);
        return {parts:[...resolver.parts],colours,materials,picked,planId:look.type?.spec.template || null,...(painted.length?{painted}:{})};
      }
      const parts=['wall','trim','roof',...['door','garage'].filter(kind=>record.openings.some(op=>op.kind===kind))];
      for(const part of parts)colours[part]=picked?.colours[part]||(part==='garage'?picked?.colours.trim||record.finish.trim:part==='door'?'#'+new THREE.Color().fromArray(exactTint(picked?.colours.trim||record.finish.trim).map(v=>v*.6)).getHexString():record.finish[part]);
      materials.wall=picked?.materials.wall||kitName(record.finish.cladding);materials.roof=picked?.materials.roof||kitName(record.finish.roof_material);
      for(const part of ['wall','roof']){const id=KIT_MATERIALS[materials[part]];if(FLAT_MATERIAL_COLOURS[id])colours[part]=FLAT_MATERIAL_COLOURS[id];}
      return {parts,colours,materials,picked};
    },
    // Whole houses are on the street. Trees, birds and fetches do not matter here.
    get housesReady(){return !stopped&&!!payload&&!!group.parent&&typesComplete&&!building;},
    houseUpdating(id){return !stopped&&(swaps.has(id)||plainRebuildQueued||!!building);},
    get settled(){
      if(stopped)return true;
      if(fetching||swaps.size||plainRebuildQueued)return false;
      if(!payload)return true;
      return timer===null&&!building&&birdsPending===null&&typesComplete&&waitingWoods===null&&woodsRetryTimer===null
        &&!(nearTreesLoading&&nearTreesLoading===nearTreeController)
        &&!kitsRetry&&!kitsArrival&&!kitsWaiters&&!lightRetry&&!lightRetryTimer
        &&!lightRebuildPending&&!lightAutomaticPending;
    },
    get metrics(){return metrics;},get data(){return payload;},get woodsMixHand(){return builtPayload?.woods_mix??null;},get woodsMix(){return group.parent&&builtWoodMixKey?JSON.parse(builtWoodMixKey):null;},get capturing(){return hiddenDepth>0&&!!builtPayload;},
    setStage(next,{plan:nextPlan=plan}={}) {
      plan=nextPlan;stage=next;
      if(stopped||!payload)return Promise.resolve(false);
      if(building?.version===epoch&&building.key===requestKey())return Promise.resolve(true);
      if(woodsOwned()&&key===buildKey()&&builtPayload===payload&&!kitsRetryDue()&&!woodsRetryDue()&&!lightsArrived()){
        // Only a running build is out of date here; pending woods belong to this epoch.
        if(building?.version===epoch)++epoch;
        clearTimeout(timer);timer=null;settleStage?.(false);settleStage=null;resumeSwaps();
        return Promise.resolve(true);
      }
      // A slow style file must not hold up an edit: it rebuilds when it arrives.
      if(kitsRetryDue())void retryKits();
      retryLights();
      ++epoch;clearTimeout(timer);settleStage?.(false);
      return new Promise(resolve=>{settleStage=resolve;timer=setTimeout(()=>{timer=null;settleStage=null;build().then(resolve);},40);});
    },
    async reload() {
      if(stopped)return false;
      retryLights();
      const version=++fetchEpoch;
      // A stage edit owns its timer/build until replacement data arrives.
      // A failed fetch must not strand that edit or a partially filled street.
      let data;fetching=version;
      try {
      try {data=await fetchData();}catch {if(!stopped&&version===fetchEpoch&&!payload)onChange(handle);return false;}
      if(stopped||version!==fetchEpoch)return false;
      let valid=false;
      try {valid=data?.status==='ready'&&!validateNeighbourhood(data).length;}catch {valid=false;}
      if(!valid) {
        ++epoch;clearTimeout(timer);timer=null;settleStage?.(false);settleStage=null;clear();payload=null;onChange(handle);return false;
      }
      if(kit&&loadedKits){
        // The map stamp describes terrain, not saved plans. Read only the
        // overlay before any unchanged-map or colour-only shortcut.
        const result=await loadKits(fetchKitJson,{refreshCopies:true,from:loadedKits});
        if(stopped||version!==fetchEpoch)return false;
        loadedKits=result;kitsPromise=Promise.resolve(result);
        kitsFailed=!result.kits.size||!!result.kitProblems.length;
        const wanted=new Set([...result.templates.values()].flat().map(t=>lightKey(t.id,t.rev)));
        for(const key of lightFailures.keys())if(!wanted.has(key))lightFailures.delete(key);
        if(!lightFailures.size){clearTimeout(lightRetryTimer);lightRetryTimer=null;lightAutomaticUsed=false;}
        // Surface copy problems even when the built-ins still match the screen.
        if(result.copyProblems.length)metrics.error=result.problems.join('; ');
      }
      for(const [id,saved]of savedPicks){
        if(version>saved.fetch){savedPicks.delete(id);continue;}
        const houses={...data.house_colours?.houses};
        if(saved.picks)houses[id]=saved.picks;else delete houses[id];
        data={...data,house_colours:{...data.house_colours,houses}};
      }
      const withoutPicks=value=>{const {house_colours,...rest}=value;return JSON.stringify(rest);};
      // A refresh can also undo a stage edit whose build is still running.
      const sameStage=!stageFor||JSON.stringify(stageFor(data))===JSON.stringify(stage);
      const coloursOnly=payload&&sameStage&&withoutPicks(payload)===withoutPicks(data)
        &&(typesComplete&&builtRequestKey===requestKey(data)&&builtStyle===styleKey(data)||activeBuildCovers(data))
        &&woodsOwned()&&!kitsRetryDue()&&!woodsRetryDue()&&!lightsArrived();
      await receivePicks(data);
      if(stopped||version!==fetchEpoch)return false;
      data=withLiveColours(data);
      if(coloursOnly){const previous=payload;payload=data;if(builtPayload===previous)builtPayload=data;return true;}
      clearTimeout(timer);timer=null;settleStage?.(false);settleStage=null;
      if(stageFor)stage=stageFor(data);
      // Only a truly unchanged request can wait for a style retry, and only while
      // its street is finished or being built: an undone edit may have left neither.
      if(kitsRetry||kitsRetryDue()){
        if((building?.version===epoch||typesComplete&&woodsOwned())&&builtPayload?.stamp===data.stamp&&requestKey(data)===(building?.version===epoch?building.key:builtRequestKey)){
          kitsWaiters++;
          try{await retryKits();}finally{kitsWaiters--;}
          if(stopped||version!==fetchEpoch){queueMicrotask(rebuildForKits);return false;}
        }else void retryKits();
      }
      data=withLiveColours(data);
      if((typesComplete||activeBuildCovers(data))&&woodsOwned()&&(group.parent||hiddenDepth)&&builtPayload?.stamp===data.stamp&&(activeBuildCovers(data)||key===buildKey(shellKey(),data))&&!kitsRetryDue()&&!woodsRetryDue()&&!lightsArrived()) {
        if(building?.version===epoch&&!activeBuildCovers(data))++epoch;
        const previous=payload;payload=data;if(builtPayload===previous)builtPayload=data;if(fetching===version)fetching=0;resumeSwaps();onChange(handle);return true;
      }
      payload=data;
      return build();
      } finally {if(fetching===version)fetching=0;}
    },
    async hiddenFor(fn) {
      if(!hiddenDepth++){captureParent=group.parent;group.removeFromParent();}
      try {return await fn();}
      finally {if(!--hiddenDepth){if(!stopped&&builtPayload&&!group.parent)(captureParent??scene).add(group);captureParent=null;}}
    },
    setWireframe(value){hidden=!!value;group.visible=!hidden;},
    setBakedLight(on){terrainSpecular.value=on?0:1;},
    setNightGlow(value){nightGlow=Math.max(0,Number.isFinite(value)?value:0);const m=materials.get('opening-lit')?.material;if(m)m.emissiveIntensity=nightGlow;for(const value of materials.values())if(value.glow)value.material.emissiveIntensity=nightGlow;},
    update(camera){nearTreeController?.update(camera);},
    resetBirds(){birds?.reset();},
    updateBirds(t,weather,sunAltDeg,enabled,winter){if(birdsReady)birds?.update(t,weather,sunAltDeg,enabled&&!hidden&&hiddenDepth===0&&group.visible,winter);},
    counts(){let draws=0,triangles=0;const programs=new Set();group.traverse(o=>{
      if(o.isBatchedMesh)o.userData.textureUnits=textureUnits(o.material);
      const n=drawnTriangles(o);if(n){draws++;programs.add(o.material);triangles+=n;}
    });return {draws,triangles,programs:programs.size};},
    dispose(){if(stopped)return;housePicker.clear();stopped=true;++epoch;++fetchEpoch;if(paintFrame!==null){(globalThis.cancelAnimationFrame||clearTimeout)(paintFrame);paintFrame=null;}heldPicks.clear();savedPicks.clear();fetchedPicks.clear();looks.clear();clearTimeout(timer);clearTimeout(lightRetryTimer);settleStage?.(false);settleStage=null;clear();payload=null;for(const m of new Set([...materials.values()].map(v=>v.material)))m.dispose();materials.clear();lightCache.clear();lightFailures.clear();atlasLease?.release();atlasLease=null;}
  };
  handle.ready=handle.reload();return handle;
}
