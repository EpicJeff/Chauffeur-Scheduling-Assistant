import * as THREE from 'three';
import { base } from '../twin_library.js';
import { yardRect } from '../yard_bounds.js';
import { validateNeighbourhood } from './contract.js';
import { neighbourhoodHeight, terrainGeometry, roadGeometry, houseGeometry, woodCards } from './geometry.js';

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
      pixels.set([Math.round(88*tone),Math.round(131*tone),Math.round(61*tone),leaf?255:0],i);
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
const later = () => new Promise(resolve => {
  // Each expensive builder gets its own task, outside revision polling/render.
  if(globalThis.requestIdleCallback) requestIdleCallback(resolve,{timeout:100});
  else setTimeout(resolve,0);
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
function cardMesh(cards,texture,stage) {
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
  geo.setAttribute('seasonLeaf',new THREE.InstancedBufferAttribute(new Float32Array(cards.count*2).map((_,i)=>cards.seeds[Math.floor(i/2)]*.999),2));
  // Keep the placement attributes available for inspection, alongside the matrix.
  for(const [key,array,size] of [['offset',cards.offsets,3],['scale',cards.scales,1],['rotation',cards.rotations,1],['seed',cards.seeds,1]])
    geo.setAttribute(key,new THREE.InstancedBufferAttribute(array,size));
  const m=material('neighbourhood-canopy');m.map=texture;m.alphaTest=.5;m.side=THREE.DoubleSide;m.userData.seasonFoliage=true;
  const mesh=new THREE.InstancedMesh(geo,m,cards.count),dummy=new THREE.Object3D();
  for(let i=0;i<cards.count;i++) {
    dummy.position.fromArray(cards.offsets,i*3);dummy.rotation.y=cards.rotations[i];
    // Clip the card corners too, not just their placement points.
    const remaining=Math.max(0,stage.radius-Math.hypot(dummy.position.x-stage.centre[0],dummy.position.z-stage.centre[1]));
    dummy.scale.set(Math.min(cards.scales[i],remaining/12),cards.scales[i],Math.min(cards.scales[i],remaining/12));
    dummy.updateMatrix();mesh.setMatrixAt(i,dummy.matrix);
  }
  mesh.instanceMatrix.needsUpdate=true;return mesh;
}
function tag(object) {
  object.castShadow=object.receiveShadow=false;
  Object.assign(object.userData,{neighbourhood:true,distantGround:true,noBake:true,reflectionExclude:true});return object;
}

export function mountNeighbourhood(scene, {plan,tier,stage,edgeHeight,
  fetchData=()=>fetch(base()+'api/house/twin/neighbourhood').then(r=>r.json()),onChange=()=>{}}) {
  const group=tag(new THREE.Group());group.name='neighbourhood';group.scale.setScalar(FT);
  let stopped=false,epoch=0,fetchEpoch=0,timer=null,key=null,hidden=false,payload=null,texture=null;
  let settleStage=null;
  const surfaces=new Set(),cachedSurfaces=new WeakSet();
  function clear(retire=false) {
    for(const o of [...group.children]) {o.removeFromParent();if(!cachedSurfaces.has(o.geometry))o.geometry.dispose();o.material.dispose();}
    if(retire) {for(const g of surfaces)g.dispose();surfaces.clear();}
    group.removeFromParent();key=null;
  }
  function buildKey() {return JSON.stringify([stage.centre,stage.radius,tier,yardRect(plan),plan.site?.terraces,plan.site?.grade_marks]);}
  async function build() {
    const version=++epoch,buildPlan=plan,buildStage={centre:[...stage.centre],radius:stage.radius},data=payload,rect=yardRect(buildPlan),nextKey=buildKey();
    if(stopped||!data||!rect)return false;
    if(key===nextKey&&group.parent)return true;
    const local=tag(new THREE.Group());
    const current=()=>!stopped&&version===epoch&&data===payload;
    const opts={rect,centre:[buildStage.centre[0],-buildStage.centre[1]],radiusFt:buildStage.radius,tier};
    // A new callable invalidates terrain's cache when authored grade changes.
    const h=neighbourhoodHeight(data,rect,edgeHeight);
    function add(geo,name) {const m=material(name==='roofs'?'roof':'neighbourhood-'+name),o=tag(new THREE.Mesh(geo,m));o.name='neighbourhood-'+name;local.add(o);return o;}
    function discard() {for(const o of local.children){if(!cachedSurfaces.has(o.geometry))o.geometry.dispose();o.material.dispose();}}
    try {
      await later();if(!current())return false;
      const terrain=terrainGeometry(data,{...opts,height:h});surfaces.add(terrain);cachedSurfaces.add(terrain);add(terrain,'terrain');
      await later();if(!current()){discard();return false;}
      const roads=add(roadGeometry(data,h,{...opts,lot:buildPlan.site.lot}),'roads');
      Object.assign(roads.material,{polygonOffset:true,polygonOffsetFactor:1.5,polygonOffsetUnits:1.5});
      await later();if(!current()){discard();return false;}
      const houses=houseGeometry(data,h,opts),walls=add(houses.walls,'walls');add(houses.roofs,'roofs');
      if(tier!=='low')windows(walls.material);else walls.material.customProgramCacheKey=()=> 'neighbourhood-walls-low-1';
      await later();if(!current()){discard();return false;}
      const cards=woodCards(data,h,opts);
      await later();if(!current()){discard();return false;}
      texture??=acquireCanopy();const trees=tag(cardMesh(cards,texture,buildStage));trees.name='neighbourhood-woods';local.add(trees);
      clear();for(const o of [...local.children])group.add(o);
      group.visible=!hidden;scene.add(group);group.updateMatrixWorld(true);key=nextKey;onChange(handle);return true;
    } catch(error) {discard();if(current()){clear(true);payload=null;onChange(handle);}return false;}
  }
  const handle={group,ready:null,get data(){return payload;},
    setStage(next,{plan:nextPlan=plan}={}) {
      plan=nextPlan;stage=next;
      if(stopped||!payload)return Promise.resolve(false);
      if(key===buildKey())return Promise.resolve(true);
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
        clear(true);payload=null;onChange(handle);return false;
      }
      if(data!==payload){clear(true);payload=data;}
      return build();
    },
    setWireframe(value){hidden=!!value;group.visible=!hidden;},
    counts(){let draws=0,triangles=0;const programs=new Set();group.traverse(o=>{
      if(!o.isMesh)return;const count=o.isInstancedMesh?o.count:1;
      if(count&&(o.geometry.index?.count??o.geometry.attributes.position.count)){draws++;programs.add(o.material);triangles+=(o.geometry.index?.count??o.geometry.attributes.position.count)/3*count;}
    });return {draws,triangles,programs:programs.size};},
    dispose(){if(stopped)return;stopped=true;++epoch;++fetchEpoch;clearTimeout(timer);settleStage?.(false);settleStage=null;clear(true);payload=null;if(texture){releaseCanopy();texture=null;}}
  };
  handle.ready=handle.reload();return handle;
}
