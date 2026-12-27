import * as THREE from 'three';
import { base, copyMaterialParams } from '../twin_library.js';
import { yardRect, lotRect, distanceFromLot } from '../yard_bounds.js';
import { validateNeighbourhood } from './contract.js';
import { neighbourhoodHeight, terrainGeometry, forgetTerrain, roadGeometry, woodCards, TIER_LIMITS, COVER_COLOURS } from './geometry.js';

import { finishTint, houseParts, watchTintReference } from './houses.js';
import { houseTypes, typePlan, housePosition } from './types.js';
import { loadKits, defaultMix } from './kits.js';
import { mixProblems } from './kit.js';
import { withDraft } from '../draft_mode.js';
import { bakeType } from './bake.js';
import { createTypeBatches, textureUnits, installGlassWindows, materialAliases } from './batch.js';

export const NEAR_FT=100;
// Twelve individual near types leave four shared types within the High cap.
export const NEAR_MAX=12;

const FT = .3048;
// One small canopy per page, shared by mounted views. Retire its GPU reference
// when the final view releases it; the canvas pixels remain reusable.
let canopyImage = null, canopyTexture = null, canopyRefs = 0;
function acquireCanopy() {
  if (!canopyImage) {
    const size=64, pixels=new Uint8Array(size*size*4);
    for(let y=0;y<size;y++) for(let x=0;x<size;x++) {
      const u=(x-32)/29,v=(y-34)/27,angle=Math.atan2(v,u);
      const leaf=Math.hypot(u,v)<.82+.1*Math.sin(7*angle)+.06*Math.cos(11*angle);
      const i=4*(y*size+x),tone=.8+.2*((x*13+y*7)%17)/16;
      const twig=Math.abs(u)<.055||Math.abs(Math.sin(7*angle+Math.hypot(u,v)*3))<.22;
      const alpha=leaf?(twig?255:Math.round(134+44*((x*37+y*19)%23)/22)):0;
      pixels.set([Math.round(88*tone),Math.round(131*tone),Math.round(61*tone),alpha],i);
    }
    const canvas=globalThis.document?.createElement('canvas'),ctx=canvas?.getContext?.('2d');
    const image=ctx?.createImageData?.(size,size);
    if(image?.data) {
      canvas.width=canvas.height=size;
      image.data.set(pixels);ctx.putImageData(image,0,0);canopyImage=canvas;
    } else canopyImage={data:pixels,width:size,height:size}; // CPU-only tests.
  }
  if(!canopyTexture) {
    canopyTexture=canopyImage.data ? new THREE.DataTexture(canopyImage.data,64,64) : new THREE.CanvasTexture(canopyImage);
    canopyTexture.colorSpace=THREE.SRGBColorSpace;canopyTexture.needsUpdate=true;
  }
  canopyRefs++;return canopyTexture;
}
function releaseCanopy() { if(!--canopyRefs) {canopyTexture.dispose();canopyTexture=null;} }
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
        canvas.width=canvas.height=32;
        const ctx=canvas.getContext('2d',{willReadFrequently:true});
        ctx.drawImage(image,0,0,32,32);data=ctx.getImageData(0,0,32,32).data;width=height=32;
      }
      const mean=[0,0,0],colour=new THREE.Color();
      const byte=data instanceof Uint8Array||data instanceof Uint8ClampedArray;
      if(!(byte||data instanceof Float32Array||data instanceof Float64Array)||data.length<width*height*4)return COVER_COLOURS.ground;
      const scale=byte?255:1,space=map.colorSpace===THREE.SRGBColorSpace?THREE.SRGBColorSpace:THREE.LinearSRGBColorSpace;
      for(let i=0;i<width*height;i++) {
        colour.setRGB(data[4*i]/scale,data[4*i+1]/scale,data[4*i+2]/scale,space);
        mean[0]+=colour.r;mean[1]+=colour.g;mean[2]+=colour.b;
      }
      cached={version:map.version,colorSpace:map.colorSpace,mean:mean.map(v=>v/(width*height))};lawnMeans.set(image,cached);
    } catch {return COVER_COLOURS.ground;} // Unreadable/tainted images keep the grass fallback.
  }
  const tint=material.color.toArray();return cached.mean.map((v,i)=>v*tint[i]);
}
function cardMesh(cards,texture,stage) {
  // A whole card fits or is culled; never squeeze its canopy into a rim sliver.
  const indices=Array.from({length:cards.count},(_,i)=>i).filter(i=>
    Math.hypot(cards.offsets[i*3]-stage.centre[0],cards.offsets[i*3+2]-stage.centre[1])+12*cards.scales[i]<=stage.radius);
  cards={count:indices.length,...Object.fromEntries([['offsets',3],['scales',1],['rotations',1],['seeds',1]].map(([key,size])=>
    [key,new Float32Array(indices.flatMap(i=>Array.from(cards[key].slice(i*size,(i+1)*size))))]))};
  const geo=new THREE.BufferGeometry(),positions=[],uvs=[],colours=[];
  for(const axis of [0,2]) {
    for(const [u,v] of [[0,0],[1,0],[1,1],[0,0],[1,1],[0,1]]) {
      positions.push(axis===0?(u-.5)*24:0,v*32,axis===2?(u-.5)*24:0);
      uvs.push(u,v);colours.push(1,1,1);
    }
  }
  geo.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
  geo.setAttribute('normal',new THREE.Float32BufferAttribute(Array.from({length:12},(_,i)=>i<6?[0,0,1]:[1,0,0]).flat(),3));
  geo.setAttribute('uv',new THREE.Float32BufferAttribute(uvs,2));
  geo.setAttribute('color',new THREE.Float32BufferAttribute(colours,3));
  geo.setAttribute('seasonLeaf',new THREE.InstancedBufferAttribute(new Float32Array(cards.count*2).map((_,i)=>
    i%2?cards.seeds[Math.floor(i/2)]*.999:(cards.seeds[Math.floor(i/2)]<.3?1:0)),2));
  // Keep the placement attributes available for inspection, alongside the matrix.
  for(const [key,array,size] of [['offset',cards.offsets,3],['scale',cards.scales,1],['rotation',cards.rotations,1],['seed',cards.seeds,1]])
    geo.setAttribute(key,new THREE.InstancedBufferAttribute(array,size));
  const m=material('neighbourhood-canopy');m.map=texture;m.alphaTest=.5;m.side=THREE.DoubleSide;m.userData.seasonFoliage='bare';
  const mesh=new THREE.InstancedMesh(geo,m,cards.count),dummy=new THREE.Object3D();
  for(let i=0;i<cards.count;i++) {
    dummy.position.fromArray(cards.offsets,i*3);dummy.rotation.y=cards.rotations[i];
    dummy.scale.setScalar(cards.scales[i]);
    dummy.updateMatrix();mesh.setMatrixAt(i,dummy.matrix);
  }
  mesh.instanceMatrix.needsUpdate=true;return mesh;
}
function tag(object) {
  object.castShadow=object.receiveShadow=false;
  Object.assign(object.userData,{neighbourhood:true,distantGround:true,noBake:true,reflectionExclude:true});return object;
}

function shrubGeometry() {
  const geo=new THREE.BufferGeometry(),positions=[],normals=[],colours=[],indices=[];
  // Flattened hemisphere: six segments, two rings, a shared pole (18 tris).
  for(let ring=0;ring<2;ring++)for(let i=0;i<6;i++) {
    const latitude=ring*Math.PI/4,y=.75*Math.sin(latitude),r=Math.cos(latitude),a=i*Math.PI/3;
    const x=r*Math.cos(a),z=r*Math.sin(a),ny=y/(.75*.75),len=Math.hypot(x,ny,z);
    positions.push(x,y,z);normals.push(x/len,ny/len,z/len);colours.push(...Array(3).fill(ring?1:.75));
    const j=(i+1)%6;
    if(!ring)indices.push(i,i+6,j+6,i,j+6,j);
    else indices.push(i+6,12,j+6);
  }
  positions.push(0,.75,0);normals.push(0,1,0);colours.push(1,1,1);
  for(const [key,values] of [['position',positions],['normal',normals],['color',colours]])geo.setAttribute(key,new THREE.Float32BufferAttribute(values,3));
  geo.setIndex(indices);geo.computeBoundingSphere();return geo;
}

export function mountNeighbourhood(scene, {plan,kit=null,tier,stage,edgeHeight,nearFt=NEAR_FT,
  fetchData=()=>fetch(base()+withDraft('api/house/twin/neighbourhood')).then(r=>r.json()),fetchKitJson,onChange=()=>{},
  stageFor=null,isGestureActive=()=>false,getLawnMaterial=()=>null,materialFor=()=>({material:null,colour:null})}) {
  const group=tag(new THREE.Group());group.name='neighbourhood';group.scale.setScalar(FT);
  let stopped=false,epoch=0,fetchEpoch=0,timer=null,key=null,hidden=false,payload=null,texture=null;
  let settleStage=null,hiddenDepth=0,captureParent=null;
  const materials=new Map();
  let nightGlow=0,typeBatches=null,garageSamples=[],typesComplete=true;
  let kitsPromise=null,loadedKits=null,kitsFailed=false,kitsRetryAt=0;
  const kitsRetryDue=()=>kitsFailed&&Date.now()>=kitsRetryAt;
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
      const meanColor=glass?null:supplied?.meanColor;
      const update=()=>{
        configure();
        if(meanColor)m.dispatchEvent({type:'texturesattached'});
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
  function swapShells(ids,reset=false) {
    for(const mesh of group.children.filter(o=>o.userData.shellRanges)) {
      const d=mesh.userData;if(reset)d.typed.clear();ids.forEach(id=>d.typed.add(id));
      const visible=d.shellRanges.filter(r=>!d.typed.has(r.house));
      let count=0;for(const r of visible){mesh.geometry.index.array.set(d.shellIndices.subarray(r.start,r.start+r.count),count);count+=r.count;}
      mesh.geometry.index.needsUpdate=true;mesh.geometry.setDrawRange(0,count);
      d.activeShells=visible.map(r=>r.house);
    }
  }
  let shellsKey=null,builtPayload=null,builtStyle=null;
  function release(objects,keep=[]) {
    const geometries=new Set(keep.map(o=>o.geometry)),keptMaterials=new Set([...keep.map(o=>o.material),...[...materials.values()].map(v=>v.material)]);
    for(const o of objects) {
      if(o.isBatchedMesh){if(!keep.includes(o))continue;}
      if(!keep.includes(o))o.userData.unwatchTint?.();
      if(!geometries.has(o.geometry)){o.geometry.dispose();geometries.add(o.geometry);}
      if(!keptMaterials.has(o.material)){o.material.dispose();keptMaterials.add(o.material);}
      if(!keep.includes(o))o.dispose?.(); // Instanced matrix/colour GPU buffers.
    }
  }
  function clear(keep=[]) {
    if(typeBatches&&!typeBatches.meshes.some(o=>keep.includes(o))){typeBatches.dispose();typeBatches=null;garageSamples=[];}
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
  const styleKey=data=>JSON.stringify([[...(loadedKits?.kits.keys()||[])],data?.mix??null,data?.seed??0]);
  const garageHeight=(height,x,y)=>{
    const value=height(x,y);
    return Number.isFinite(value)?Math.round(value*20):null;
  };
  function buildKey(shells=shellKey(),data=payload) {return JSON.stringify([shells,plan.site?.terraces,plan.site?.grade_marks,lawnColour(getLawnMaterial()),styleKey(data)]);}
  async function build() {
    const started=performance.now(),version=++epoch,buildPlan=plan,buildStage={centre:[...stage.centre],radius:stage.radius},data=payload,rect=yardRect(buildPlan);
    if(stopped||!data)return false;
    if(!rect){const attached=!!group.parent;clear();if(attached)onChange(handle);return false;}
    const nextShellsKey=shellKey(),nextKey=buildKey(nextShellsKey);
    if(key===nextKey&&builtPayload===data&&group.parent&&typesComplete&&!kitsRetryDue())return true;
    const local=tag(new THREE.Group());
    const measured={longestStepMs:0,firstViewMs:0,shellsMs:0};
    const step=fn=>{const start=performance.now();try{return fn();}finally{measured.longestStepMs=Math.max(measured.longestStepMs,performance.now()-start);}};
    let records=[];
    const current=()=>!stopped&&version===epoch&&data.stamp===payload?.stamp;
    const lot=lotRect(buildPlan);
    // Match opts.centre / house positions: plan y becomes neighbourhood -y.
    const opts={rect,lotRect:lot&&[lot[0],-lot[3],lot[2],-lot[1]],centre:[buildStage.centre[0],-buildStage.centre[1]],radiusFt:buildStage.radius,tier,lawnColour:lawnColour(getLawnMaterial())};
    // A new callable invalidates terrain's cache when authored grade changes.
    const h=neighbourhoodHeight(data,rect,edgeHeight);
    // Garage samples may fall between the quantised perimeter samples.
    const reuse=typesComplete&&!kitsRetryDue()&&builtPayload===data&&shellsKey===nextShellsKey&&builtStyle===styleKey(data)
      &&garageSamples.every(([x,y,grade])=>garageHeight(h,x,y)===grade)
      ? group.children.filter(o=>o.name.startsWith('neighbourhood-house-')||['neighbourhood-shrubs','neighbourhood-woods'].includes(o.name)) : [];
    function add(geo,name) {const m=material(name==='roofs'?'roof':'neighbourhood-'+name),o=tag(new THREE.Mesh(geo,m));o.name='neighbourhood-'+name;local.add(o);return o;}
    // Cache results are read-only. Protect a shared live geometry on cancellation,
    // and retire replaced terrain at adoption rather than retaining old surfaces.
    function discard() {
      const terrain=local.getObjectByName('neighbourhood-terrain')?.geometry;
      if(terrain&&!group.children.some(o=>o.geometry===terrain))forgetTerrain(data,terrain);
      release(local.children,group.children);
    }
    const wait=()=>later(isGestureActive,current);
    try {
      await wait();if(!current())return false;
      const terrain=step(()=>terrainGeometry(data,{...opts,height:h}));add(terrain,'terrain').material.userData.seasonLawn=true;
      await wait();if(!current()){discard();return false;}
      const roads=add(step(()=>roadGeometry(data,h,{...opts,lot:buildPlan.site.lot})),'roads');
      Object.assign(roads.material,{polygonOffset:true,polygonOffsetFactor:0,polygonOffsetUnits:2});
      if(!reuse.length) {
        await wait();if(!current()){discard();return false;}
        const generator=houseParts(data,h,{...opts,colourFor:(id,role)=>houseMaterial((role==='walls'?'wall:':'roof:')+id).colour});
        let step,slice=performance.now(),longestHouse=2.5;
        do {
          const start=performance.now();
          step=generator.next();
          const now=performance.now();measured.longestStepMs=Math.max(measured.longestStepMs,now-start);
          // Decay and cap the estimate: a GC pause must not leave the rest of
          // a dense build yielding after every house for several seconds.
          longestHouse=Math.max(2.5,Math.min(3,Math.max(longestHouse*.9,now-start)));
          // A house is atomic. Reserve its observed cost before starting the
          // next one, as well as yielding whenever the 4 ms budget is spent.
          if(!step.done&&(now-slice>=4||now-slice+longestHouse>=4)) {
            await wait();if(!current()){generator.return();discard();return false;}
            slice=performance.now();
          }
        } while(!step.done);
        const houses=step.value;records=houses.records;
        const byId=new Map(records.map(h=>[h.id,h]));
        for(const [key,part] of houses.parts) {
          if(!part.indices.length)continue;
          const geo=new THREE.BufferGeometry();
          for(const [name,values,size] of [['position',part.positions,3],['normal',part.normals,3],['uv',part.uvs,2],['color',part.colours,3]])geo.setAttribute(name,new THREE.Float32BufferAttribute(values,size));
          geo.setIndex(part.indices);geo.computeBoundingSphere();
          const supplied=houseMaterial(key),mesh=tag(new THREE.Mesh(geo,supplied.material));
          mesh.name='neighbourhood-house-'+key;mesh.receiveShadow=true;
          Object.assign(mesh.userData,{shellRanges:houses.ranges.get(key)||[],shellIndices:geo.index.array.slice(),typed:new Set(),activeShells:(houses.ranges.get(key)||[]).map(r=>r.house)});
          if(supplied.meanColor){
            const {shellRanges:ranges,shellIndices:indices}=mesh.userData,attribute=geo.attributes.color;
            const roof=key.startsWith('roof:'),id=key.slice(5);
            mesh.userData.unwatchTint=watchTintReference(supplied,(reference,mapped,materialTint)=>{
              // House faces append their own vertices. Use the original indices
              // so even hidden shells are ready if they replace a type again.
              ranges.forEach(({house,start},i)=>{
                const h=byId.get(house),rgb=finishTint(roof?h.finish.roof:h.finish.wall,reference,id,house,mapped,materialTint);
                const first=indices[start],end=i+1<ranges.length?indices[ranges[i+1].start]:attribute.count;
                for(let j=first;j<end;j++)attribute.setXYZ(j,...rgb);
              });
              attribute.needsUpdate=true;
            },{skipInitialUnmapped:true});
          }
          local.add(mesh);
        }
        if(houses.shrubs.rotations.length) {
          const geo=shrubGeometry();
          const shrubs=tag(new THREE.InstancedMesh(geo,houseMaterial('trim').material,houses.shrubs.rotations.length)),dummy=new THREE.Object3D(),colour=new THREE.Color();
          houses.shrubs.rotations.forEach((yaw,i)=>{
            dummy.position.fromArray(houses.shrubs.offsets,i*3);dummy.scale.fromArray(houses.shrubs.scales,i*3);dummy.rotation.y=yaw;dummy.updateMatrix();shrubs.setMatrixAt(i,dummy.matrix);
            colour.fromArray(houses.shrubs.colours,i*3);shrubs.setColorAt(i,colour);
          });
          shrubs.instanceMatrix.needsUpdate=true;shrubs.instanceColor.needsUpdate=true;
          shrubs.name='neighbourhood-shrubs';shrubs.receiveShadow=true;local.add(shrubs);
        }
        await wait();if(!current()){discard();return false;}
        const cards=woodCards(data,h,opts,houses.trees);
        await wait();if(!current()){discard();return false;}
        texture??=acquireCanopy();const trees=tag(cardMesh(cards,texture,buildStage));trees.name='neighbourhood-woods';local.add(trees);
      }
      const next=[...local.children,...reuse];clear(next);for(const o of next)group.add(o);
      sweep();
      group.visible=!hidden;if(!hiddenDepth)scene.add(group);group.updateMatrixWorld(true);key=nextKey;shellsKey=nextShellsKey;builtPayload=data;
      measured.shellsMs=performance.now()-started;metrics=measured;
      builtStyle=styleKey(data);
      typesComplete=!kit||tier==='low'||!!reuse.length||!records.length;
      onChange(handle); // Every house has a shell before any type starts.
      if(!typesComplete) {
        const distance=f=>distanceFromLot(f.position,opts.lotRect,opts.centre);
        let selected,sampledGrades;
        try {
          if(!kitsPromise&&(!kitsFailed||kitsRetryDue()))kitsPromise=loadKits(fetchKitJson).then(result=>{
            kitsFailed=!result.kits.size||!!result.problems.length;
            if(kitsFailed){kitsPromise=null;kitsRetryAt=Date.now()+30000;}
            else kitsRetryAt=0;
            return result;
          },error=>{kitsPromise=null;kitsFailed=true;kitsRetryAt=Date.now()+30000;throw error;});
          if(kitsPromise)loadedKits=await kitsPromise;
          if(!current())return false;
          if(!loadedKits?.kits.size)throw Error(loadedKits?.problems.join('; ')||metrics.error||'No neighbourhood kits loaded.');
          if(loadedKits.problems.length)measured.error=loadedKits.problems.join('; ');
          const ids=[...loadedKits.kits.keys()],seen=new Set();
          const validMix=(Array.isArray(data.mix)?data.mix:[]).filter(entry=>{
            if(mixProblems([entry],ids).length||seen.has(entry.kit))return false;
            seen.add(entry.kit);return true;
          });
          const mix=validMix.length?validMix:defaultMix(loadedKits.kits);
          await wait();if(!current())return false;
          const recordDistance=r=>distance({position:housePosition(r)});
          selected=step(()=>houseTypes(records,{kits:loadedKits.kits,templates:loadedKits.templates,mix,tier,distance:recordDistance,seed:data.seed??0,near:NEAR_MAX,height:h}));
          sampledGrades=selected.sampledPoints.map(([x,y])=>[x,y,garageHeight(h,x,y)]);
          measured.dropped_specs=selected.dropped_specs;
          measured.template_lots=selected.template_lots;
          measured.fallback_lots=selected.fallback_lots;
          kitsFailed=!!loadedKits.problems.length;
          key=buildKey(nextShellsKey,data);
          builtStyle=styleKey(data);
        } catch(error) {
          if(!current())return false;
          measured.error=String(error?.message||error);
          typesComplete=true;metrics=measured;onChange(handle);return true;
        }
        const assign=Object.fromEntries(Object.entries(selected.assign).filter(([,f])=>distance(f)<=nearFt)
          .sort(([a,f],[b,g])=>distance(f)-distance(g)||a.localeCompare(b)).slice(0,NEAR_MAX));
        const types=selected.types.filter(t=>Object.values(assign).some(f=>f.type===t.id));
        let controller=null;
        try {
          const plans=new Map(),finishes=[];
          for(const type of types){
            try {plans.set(type.id,typePlan(type));}
            catch(error) {measured.error=String(error?.message||error);}
          }
          const planned=types.filter(t=>plans.has(t.id));
          for(const type of planned){const b=plans.get(type.id).buildings[0],count=Object.values(assign).filter(f=>f.type===type.id).length;
            const wallRefs=[b.materials.siding,...b.levels.map(l=>l.materials?.cladding_split?.material),
              ...b.walls.map(w=>w.cladding_split?.material),...(b.chimneys||[]).map(c=>c.material)].filter(Boolean);
            const accents=[...b.levels.map(l=>l.materials?.siding),
              ...b.walls.flatMap(w=>Object.values(w.faces||{})),
              ...b.roof.sections.map(s=>s.materials?.siding)].filter(ref=>ref?.accent);
            wallRefs.push(...accents);
            for(const id of new Set(wallRefs.map(r=>r.id)))finishes.push({slot:'cladding',id,count});
            finishes.push({slot:'roof',id:b.materials.roof.id,count});
          }
          // Nine fixed type slots (trim, door, garage, two glass and porch
          // finishes), plus the existing terrain/road/shell/plant draws.
          const existing=group.children.filter(o=>o.isMesh&&(o.isInstancedMesh?o.count>0:o.geometry.drawRange.count>0)).length;
          const aliases=materialAliases(finishes,22-existing-9);
          controller=createTypeBatches({assign,records,height:h,materialFor:typeMaterial,aliases,tag});typeBatches=controller;garageSamples=[];
          for(const type of planned) {
            try {
            await wait();if(!current())return false;
            const start=performance.now(),baking=bakeType(plans.get(type.id),kit,tier,{beforeExtract:async()=>{await wait();if(!current())throw Object.assign(new Error('Superseded'),{name:'AbortError'});}});
            measured.longestStepMs=Math.max(measured.longestStepMs,performance.now()-start);
            const baked=await baking;
            measured.longestStepMs=Math.max(measured.longestStepMs,baked.stats.build_ms,baked.stats.extract_ms+(baked.stats.dispose_ms||0));
            if(!current()){baked.dispose();return false;}
            await wait();if(!current()){baked.dispose();return false;}
            const ids=step(()=>controller.add(type,baked));
            for(const mesh of controller.meshes)if(mesh.parent!==group)group.add(mesh);
            step(()=>swapShells(ids));group.updateMatrixWorld(true);onChange(handle);
            } catch(error) {
              if(!current())return false;
              measured.error=String(error?.message||error);onChange(handle);
            }
          }
          if(!current())return false;
          if(controller.meshes.length)garageSamples=sampledGrades;
          typesComplete=true;
        } catch(error) {
          // Batch setup failure leaves complete, usable shells for every house.
          if(!current())return false;
          controller?.dispose();typeBatches=null;garageSamples=[];swapShells([],true);
          measured.error=String(error?.message||error);typesComplete=true;onChange(handle);
        }
      }
      measured.firstViewMs=performance.now()-started;metrics=measured;sweep();return current();
    } catch(error) {discard();if(current()){clear();payload=null;onChange(handle);}return false;}
  }
  const handle={group,ready:null,get metrics(){return metrics;},get data(){return payload;},get capturing(){return hiddenDepth>0&&!!builtPayload;},
    setStage(next,{plan:nextPlan=plan}={}) {
      plan=nextPlan;stage=next;
      if(stopped||!payload)return Promise.resolve(false);
      if(key===buildKey()&&builtPayload===payload&&!kitsRetryDue())return Promise.resolve(true);
      ++epoch;clearTimeout(timer);settleStage?.(false);
      return new Promise(resolve=>{settleStage=resolve;timer=setTimeout(()=>{settleStage=null;build().then(resolve);},40);});
    },
    async reload() {
      if(stopped)return false;
      const version=++fetchEpoch;clearTimeout(timer);settleStage?.(false);settleStage=null;
      let data;try {data=await fetchData();}catch {data=null;}
      if(stopped||version!==fetchEpoch)return false;
      let valid=false;
      try {valid=data?.status==='ready'&&!validateNeighbourhood(data).length;}catch {valid=false;}
      if(!valid) {
        ++epoch;clear();payload=null;onChange(handle);return false;
      }
      if(stageFor)stage=stageFor(data);
      if((group.parent||hiddenDepth)&&builtPayload?.stamp===data.stamp&&key===buildKey(shellKey(),data)&&!kitsRetryDue()) {
        payload=data;builtPayload=data;onChange(handle);return true;
      }
      payload=data;
      return build();
    },
    async hiddenFor(fn) {
      if(!hiddenDepth++){captureParent=group.parent;group.removeFromParent();}
      try {return await fn();}
      finally {if(!--hiddenDepth){if(!stopped&&builtPayload&&!group.parent)(captureParent??scene).add(group);captureParent=null;}}
    },
    setWireframe(value){hidden=!!value;group.visible=!hidden;},
    setNightGlow(value){nightGlow=Math.max(0,Number.isFinite(value)?value:0);const m=materials.get('opening-lit')?.material;if(m)m.emissiveIntensity=nightGlow;for(const value of materials.values())if(value.glow)value.material.emissiveIntensity=nightGlow;},
    counts(){let draws=0,triangles=0;const programs=new Set();group.traverse(o=>{
      if(!o.isMesh)return;if(o.isBatchedMesh)o.userData.textureUnits=textureUnits(o.material);const count=o.isInstancedMesh?o.count:1;
      const n=o.isBatchedMesh?o.userData.triangles*3:Math.min(o.geometry.drawRange.count,o.geometry.index?.count??o.geometry.attributes.position.count);
      if(count&&n){draws++;programs.add(o.material);triangles+=n/3*count;}
    });return {draws,triangles,programs:programs.size};},
    dispose(){if(stopped)return;stopped=true;++epoch;++fetchEpoch;clearTimeout(timer);settleStage?.(false);settleStage=null;clear();payload=null;for(const m of new Set([...materials.values()].map(v=>v.material)))m.dispose();materials.clear();if(texture){releaseCanopy();texture=null;}}
  };
  handle.ready=handle.reload();return handle;
}
