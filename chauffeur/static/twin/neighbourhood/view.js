import * as THREE from 'three';
import { base } from '../twin_library.js';
import { yardRect } from '../yard_bounds.js';
import { validateNeighbourhood } from './contract.js';
import { neighbourhoodHeight, terrainGeometry, forgetTerrain, roadGeometry, houseGeometry, woodCards, TIER_LIMITS, COVER_COLOURS } from './geometry.js';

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
function windows(material) {
  material.customProgramCacheKey=()=> 'neighbourhood-windows-1';
  material.onBeforeCompile=shader=>{
    shader.vertexShader='attribute float base; varying vec3 vTwinWindow; varying vec3 vTwinWallNormal; varying float vTwinBase;\n'+shader.vertexShader;
    shader.vertexShader=shader.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\nvTwinWindow=position; vTwinWallNormal=normal; vTwinBase=base;');
    shader.fragmentShader='varying vec3 vTwinWindow; varying vec3 vTwinWallNormal; varying float vTwinBase;\n'+shader.fragmentShader;
    shader.fragmentShader=shader.fragmentShader.replace('#include <color_fragment>',`#include <color_fragment>
      float twinWindowHeight=mod(max(0.0,vTwinWindow.y-vTwinBase),9.0);
      float twinWindowBand=step(3.0,twinWindowHeight)*(1.0-step(6.0,twinWindowHeight));
      vec2 twinWallNormal=abs(normalize(vTwinWallNormal).xz);
      float twinWindowAlong=twinWallNormal.x>twinWallNormal.y ? vTwinWindow.z : vTwinWindow.x;
      float twinWindow=twinWindowBand*step(1.3,mod(twinWindowAlong,6.0));
      diffuseColor.rgb*=mix(1.0,.32,twinWindow);`);
  };
}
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

export function mountNeighbourhood(scene, {plan,tier,stage,edgeHeight,
  fetchData=()=>fetch(base()+'api/house/twin/neighbourhood').then(r=>r.json()),onChange=()=>{},
  stageFor=null,isGestureActive=()=>false,getLawnMaterial=()=>null}) {
  const group=tag(new THREE.Group());group.name='neighbourhood';group.scale.setScalar(FT);
  let stopped=false,epoch=0,fetchEpoch=0,timer=null,key=null,hidden=false,payload=null,texture=null;
  let settleStage=null;
  let shellsKey=null,builtPayload=null;
  function release(objects,keep=[]) {
    const geometries=new Set(keep.map(o=>o.geometry)),materials=new Set(keep.map(o=>o.material));
    for(const o of objects) {
      if(!geometries.has(o.geometry)){o.geometry.dispose();geometries.add(o.geometry);}
      if(!materials.has(o.material)){o.material.dispose();materials.add(o.material);}
    }
  }
  function clear(keep=[]) {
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
  function buildKey(shells=shellKey()) {return JSON.stringify([shells,plan.site?.terraces,plan.site?.grade_marks,lawnColour(getLawnMaterial())]);}
  async function build() {
    const version=++epoch,buildPlan=plan,buildStage={centre:[...stage.centre],radius:stage.radius},data=payload,rect=yardRect(buildPlan);
    if(stopped||!data)return false;
    if(!rect){const attached=!!group.parent;clear();if(attached)onChange(handle);return false;}
    const nextShellsKey=shellKey(),nextKey=buildKey(nextShellsKey);
    if(key===nextKey&&builtPayload===data&&group.parent)return true;
    const reuse=builtPayload===data&&shellsKey===nextShellsKey
      ? group.children.filter(o=>['neighbourhood-walls','neighbourhood-roofs','neighbourhood-woods'].includes(o.name)) : [];
    const local=tag(new THREE.Group());
    const current=()=>!stopped&&version===epoch&&data===payload;
    const opts={rect,centre:[buildStage.centre[0],-buildStage.centre[1]],radiusFt:buildStage.radius,tier,lawnColour:lawnColour(getLawnMaterial())};
    // A new callable invalidates terrain's cache when authored grade changes.
    const h=neighbourhoodHeight(data,rect,edgeHeight);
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
      const terrain=terrainGeometry(data,{...opts,height:h});add(terrain,'terrain').material.userData.seasonLawn=true;
      await wait();if(!current()){discard();return false;}
      const roads=add(roadGeometry(data,h,{...opts,lot:buildPlan.site.lot}),'roads');
      Object.assign(roads.material,{polygonOffset:true,polygonOffsetFactor:0,polygonOffsetUnits:2});
      if(!reuse.length) {
        await wait();if(!current()){discard();return false;}
        const houses=houseGeometry(data,h,opts),walls=add(houses.walls,'walls');add(houses.roofs,'roofs');
        if(tier!=='low')windows(walls.material);else walls.material.customProgramCacheKey=()=> 'neighbourhood-walls-low-1';
        await wait();if(!current()){discard();return false;}
        const cards=woodCards(data,h,opts);
        await wait();if(!current()){discard();return false;}
        texture??=acquireCanopy();const trees=tag(cardMesh(cards,texture,buildStage));trees.name='neighbourhood-woods';local.add(trees);
      }
      const next=[...local.children,...reuse];clear(next);for(const o of next)group.add(o);
      group.visible=!hidden;scene.add(group);group.updateMatrixWorld(true);key=nextKey;shellsKey=nextShellsKey;builtPayload=data;onChange(handle);return true;
    } catch(error) {discard();if(current()){clear();payload=null;onChange(handle);}return false;}
  }
  const handle={group,ready:null,get data(){return payload;},
    setStage(next,{plan:nextPlan=plan}={}) {
      plan=nextPlan;stage=next;
      if(stopped||!payload)return Promise.resolve(false);
      if(key===buildKey()&&builtPayload===payload)return Promise.resolve(true);
      ++epoch;clearTimeout(timer);settleStage?.(false);
      return new Promise(resolve=>{settleStage=resolve;timer=setTimeout(()=>{settleStage=null;build().then(resolve);},40);});
    },
    async reload() {
      const version=++fetchEpoch;++epoch;clearTimeout(timer);settleStage?.(false);settleStage=null;
      let data;try {data=await fetchData();}catch {data=null;}
      if(stopped||version!==fetchEpoch)return false;
      let valid=false;
      try {valid=data?.status==='ready'&&!validateNeighbourhood(data).length;}catch {valid=false;}
      if(!valid) {
        clear();payload=null;onChange(handle);return false;
      }
      if(stageFor)stage=stageFor(data);
      if(group.parent&&builtPayload?.stamp===data.stamp&&key===buildKey()) {
        payload=data;builtPayload=data;onChange(handle);return true;
      }
      payload=data;
      return build();
    },
    setWireframe(value){hidden=!!value;group.visible=!hidden;},
    counts(){let draws=0,triangles=0;const programs=new Set();group.traverse(o=>{
      if(!o.isMesh)return;const count=o.isInstancedMesh?o.count:1;
      if(count&&(o.geometry.index?.count??o.geometry.attributes.position.count)){draws++;programs.add(o.material);triangles+=(o.geometry.index?.count??o.geometry.attributes.position.count)/3*count;}
    });return {draws,triangles,programs:programs.size};},
    dispose(){if(stopped)return;stopped=true;++epoch;++fetchEpoch;clearTimeout(timer);settleStage?.(false);settleStage=null;clear();payload=null;if(texture){releaseCanopy();texture=null;}}
  };
  handle.ready=handle.reload();return handle;
}
