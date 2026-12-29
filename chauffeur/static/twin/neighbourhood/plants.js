import * as THREE from 'three';
import { plantCardPlane } from '../plant_card_geometry.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import {WOOD_STAND_SHADE} from '../plant_card_light.js';
export {WOOD_STAND_SHADE} from '../plant_card_light.js';

export const WOOD_LOOKS=Object.freeze([
  ['oak-large','Oak Large',31,[48,72],'canopy'],['oak-medium','Oak Medium',59,[28,42],'edge'],
  ['ash','Ash Medium',73,[38,58],'canopy'],['aspen','Aspen Medium',107,[24,38],'canopy'],
  ['pine-large','Pine Large',131,[46,68],'canopy'],['pine-medium','Pine Medium',163,[22,36],'edge'],
  ['brush-1','Bush 1',191,[5,11],'under'],['brush-2','Bush 2',223,[4,9],'under'],
  ['yard-evergreen','Bush 1',257,[1.5,5.5],'yard'],
].map(([id,preset,seed,height_ft,role])=>Object.freeze({id,preset,seed,season:(preset.startsWith('Pine')||id==='yard-evergreen')?'evergreen':'deciduous',height_ft:Object.freeze(height_ft),role,
  // The aspen leaf picture is already gold; the season shader does the autumn.
  ...(id==='yard-evergreen'?{options:{leaves:{tint:0xa9c79a,size:2.4},branch:{length:{0:3,1:2,2:1}}}}:{}),
  ...(['aspen','brush-2'].includes(id)?{options:{leaves:{type:'ash',size:3.6,tint:0xf4ffd0}}}:{})})));
const hash=s=>{let n=2166136261;for(const c of String(s))n=Math.imul(n^c.charCodeAt(0),16777619);return n>>>0;};
const rand=n=>{n=Math.imul(n^(n>>>16),0x21f0aaad);n=Math.imul(n^(n>>>15),0x735a2d97);return ((n^(n>>>15))>>>0)/4294967296;};
const ringContains=(x,y,r)=>{let hit=false;for(let i=0,j=r.length-1;i<r.length;j=i++){const a=r[i],b=r[j];if((a[1]>y)!==(b[1]>y)&&x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0])hit=!hit;}return hit;};
const contains=(x,y,c)=>ringContains(x,y,c.rings[0])&&!c.rings.slice(1).some(r=>ringContains(x,y,r));
const inRect=(x,y,r)=>r&&x>r[0]&&x<r[2]&&y>r[1]&&y<r[3];
function segmentDistance(x,y,a,b){const dx=b[0]-a[0],dy=b[1]-a[1],d=dx*dx+dy*dy,t=d?Math.max(0,Math.min(1,((x-a[0])*dx+(y-a[1])*dy)/d)):0;return Math.hypot(x-a[0]-dx*t,y-a[1]-dy*t);}
function edgeDistance(x,y,c){
  let distance=Infinity;
  for(const ring of c.rings)for(let i=0;i<ring.length;i++)distance=Math.min(distance,segmentDistance(x,y,ring[i],ring[(i+1)%ring.length]));
  return distance;
}
function noise(x,y){x/=100;y/=100;const i=Math.floor(x),j=Math.floor(y),smooth=t=>t*t*(3-2*t),u=smooth(x-i),v=smooth(y-j),at=(a,b)=>rand(hash(`${a}:${b}`));return (at(i,j)*(1-u)+at(i+1,j)*u)*(1-v)+(at(i,j+1)*(1-u)+at(i+1,j+1)*u)*v;}

const TREE_FAMILIES=['oak','ash','aspen','pine'];
const MIX_ROWS=[
  [25,.55,.30,0,.05,.10],[33,.45,.20,0,.25,.10],
  [41,.35,.20,.10,.25,.10],[50,.20,.10,.25,.35,.10],[60,.05,0,.30,.55,.10],
];
// Inputs are resolved planting records (custom species supply their base), not
// a live catalogue. Computing a mix neither reads nor changes household state.
export function woodMix({latitude,plants=[],hand=null}={}){
  if(hand){const total=Object.values(hand).reduce((a,b)=>a+b,0);if(total>0)return Object.fromEntries([...TREE_FAMILIES,'brush'].map(k=>[k,hand[k]/total]));}
  const lat=typeof latitude==='number'&&Number.isFinite(latitude)?Math.abs(latitude):41;
  let a=MIX_ROWS[0],b=a;
  for(const row of MIX_ROWS){b=row;if(lat<=row[0])break;a=row;}
  const blend=a===b?0:Math.max(0,Math.min(1,(lat-a[0])/(b[0]-a[0])));
  const mix=Object.fromEntries([...TREE_FAMILIES,'brush'].map((key,i)=>[key,a[i+1]+(b[i+1]-a[i+1])*blend]));
  const counts={oak:0,ash:0,aspen:0,pine:0};let total=0;
  for(const p of plants){
    if(p.kind==='bush'||p.kind==='shrub'||p.asset)continue;
    const family=/^(Oak|Ash|Aspen|Pine)(?:\s|$)/.exec(p.base||p.preset||'')?.[1].toLowerCase();
    if(family){counts[family]++;total++;}
  }
  if(total>=3)for(const key of TREE_FAMILIES)mix[key]=.4*mix[key]+.6*(1-mix.brush)*counts[key]/total;
  return mix;
}

function applyWoodMix(candidates,mix){
  // Rank the low-frequency field over the actual planted area. Raw noise is
  // concentrated around .5; raw cutoffs would starve the end species. Empirical
  // quantiles change patch area without turning patches into white noise.
  const brush=Math.max(0,Number(mix.brush)||0);
  for(let i=candidates.length-1;i>=0;i--)if(WOOD_LOOKS[candidates[i].look].role==='under'&&(!brush||rand(candidates[i].id^0x183)>Math.min(1,brush/.1)))candidates.splice(i,1);
  if(brush>.1){
    const keep=(1-brush)/.9;
    for(const p of candidates)if(WOOD_LOOKS[p.look].role!=='under'&&rand(p.id^0x981)>keep){
      p.look=rand(p.id)>.5?6:7;const range=WOOD_LOOKS[p.look].height_ft;p.h=range[0]+(range[1]-range[0])*rand(p.id^0x383);
    }
  }
  const trees=candidates.filter(p=>WOOD_LOOKS[p.look].role!=='under');
  trees.sort((a,b)=>noise(a.x+1307,a.y-419)-noise(b.x+1307,b.y-419)||a.id-b.id);
  const shares=TREE_FAMILIES.map(k=>Math.max(0,Number(mix[k])||0)),total=shares.reduce((a,b)=>a+b,0);
  if(!total){
    for(let i=candidates.length-1;i>=0;i--)if(WOOD_LOOKS[candidates[i].look].role!=='under'){
      if(!brush)candidates.splice(i,1);
      else {const p=candidates[i];p.look=rand(p.id)>.5?6:7;const range=WOOD_LOOKS[p.look].height_ft;p.h=range[0]+(range[1]-range[0])*rand(p.id^0x383);}
    }
    return;
  }
  let end=0,index=0;
  for(let k=0;k<shares.length;k++){
    end+=shares[k]/total;
    const stop=Math.round(end*trees.length);
    while(index<stop){const p=trees[index++];p.look=k===0?(p.edge<30?1:0):k===1?2:k===2?3:p.edge<30?5:4;
      const range=WOOD_LOOKS[p.look].height_ft;p.h=range[0]+(range[1]-range[0])*rand(p.id^0x383);}
  }
}

const placementCandidates=new WeakMap();
export function woodPlacements(data,height,{radiusFt=450,tier='high',rect=height.rect,centre,mix}={},extraTrees=[]){
  if(!rect)throw Error('Woods require rect');
  if(height.rect&&height.rect.some((v,i)=>v!==rect[i]))throw Error('rect option must match height.rect');
  centre??=[(rect[0]+rect[2])/2,(rect[1]+rect[3])/2];
  const radius=Math.max(0,Math.min(radiusFt,data.radius_ft)),cap=tier==='low'?1500:6000;
  const woods=(data.cover||[]).filter(c=>c.kind==='wood'),water=(data.cover||[]).filter(c=>c.kind==='water');
  const roads=(data.roads||[]).flatMap(r=>r.points.slice(1).map((b,i)=>({a:r.points[i],b,clear:r.width_ft/2+3})));
  const allowed=(x,y)=>!inRect(x,y,rect)&&!water.some(c=>contains(x,y,c))&&!(data.houses||[]).some(h=>ringContains(x,y,h.outline))&&!roads.some(r=>segmentDistance(x,y,r.a,r.b)<=r.clear);
  const candidates=[],bins=new Map(),cell=8;
  function add(p){const i=Math.floor(p.x/cell),j=Math.floor(p.y/cell);for(let a=i-1;a<=i+1;a++)for(let b=j-1;b<=j+1;b++)for(const q of bins.get(`${a}:${b}`)||[])if(Math.hypot(q.x-p.x,q.y-p.y)<5)return;const key=`${i}:${j}`;if(!bins.has(key))bins.set(key,[]);bins.get(key).push(p);candidates.push(p);}
  // Uniform candidates, accepted in correlated patches. There is no lattice in
  // the emitted coordinates. Each cover's stream is stable under exclusions.
  for(const c of [...woods].sort((a,b)=>JSON.stringify(a.rings).localeCompare(JSON.stringify(b.rings)))){
    const r=c.rings[0],xs=r.map(p=>p[0]),ys=r.map(p=>p[1]);
    const x0=Math.max(Math.min(...xs),centre[0]-radius),x1=Math.min(Math.max(...xs),centre[0]+radius),y0=Math.max(Math.min(...ys),centre[1]-radius),y1=Math.min(Math.max(...ys),centre[1]+radius);
    const seed=hash(JSON.stringify(c.rings)),attempts=Math.max(0,Math.ceil((x1-x0)*(y1-y0)/225));
    for(let n=0;n<attempts;n++){
      const id=hash(`${seed}:${n}`),x=x0+(x1-x0)*rand(id),y=y0+(y1-y0)*rand(id^0xa721);
      if(Math.hypot(x-centre[0],y-centre[1])>radius||!contains(x,y,c)||rand(id^0x8223)>.3+.7*noise(x,y))continue;
      const edge=edgeDistance(x,y,c),patch=noise(x+1307,y-419),choices=edge<30?[1,5,6,7]:[0,2,3,4];
      const look=choices[Math.min(choices.length-1,Math.floor((patch*.8+rand(id^0x83)*.2)*choices.length))];
      const range=WOOD_LOOKS[look].height_ft,h=range[0]+(range[1]-range[0])*rand(id^0x383);
      add({x,y,id,look,h,edge,seed:rand(id^0x777)});
    }
    // Understory: a thick hem of brush at the edge, a little inside, so the
    // wood does not stand on bare trunks.
    const brush=Math.ceil((x1-x0)*(y1-y0)/110);
    for(let n=0;n<brush;n++){
      const id=hash(`${seed}:brush:${n}`),x=x0+(x1-x0)*rand(id),y=y0+(y1-y0)*rand(id^0xa721);
      if(Math.hypot(x-centre[0],y-centre[1])>radius||!contains(x,y,c))continue;
      const edge=edgeDistance(x,y,c),keep=rand(id^0x8223);
      if(keep>(edge<30?.35+.65*noise(x,y):tier==='low'?0:.12))continue;
      const look=noise(x-733,y+211)*.7+rand(id^0x83)*.3<.5?6:7,range=WOOD_LOOKS[look].height_ft;
      add({x,y,id,look,h:range[0]+(range[1]-range[0])*rand(id^0x383),edge,seed:rand(id^0x777)});
    }
  }
  for(let i=candidates.length-1;i>=0;i--)if(!allowed(candidates[i].x,candidates[i].y))candidates.splice(i,1);
  if(mix)applyWoodMix(candidates,mix);
  candidates.sort((a,b)=>a.id-b.id||a.x-b.x||a.y-b.y);
  const result=selectPlants(candidates,height,{radius,centre,cap},extraTrees,allowed);
  placementCandidates.set(result,candidates);return result;
}
// Keep the candidate stream so cap resampling matches a single original pass.
export function appendYardPlants(first,height,{tier='high'}={},yards=[]){
  return selectPlants(placementCandidates.get(first),height,{radius:first.radius,centre:first.centre,cap:tier==='low'?1500:6000},yards);
}
function selectPlants(candidates,height,{radius,centre,cap},extraTrees,allowed=()=>true){
  // Front trees reserve their places within the same cap and keep authored data.
  const authored=extraTrees.filter(p=>Array.isArray(p)),yards=extraTrees.filter(p=>!Array.isArray(p));
  const front=authored.filter(([x,y,h])=>Math.hypot(x-centre[0],y-centre[1])+h*.375<=radius&&allowed(x,y)).map(([x,y,h,seed])=>({x,y,h,seed,id:hash(seed),look:h>42?0:1,edge:0}));
  front.push(...yards.filter(p=>!p.shrub));
  const treeCount=Math.min(cap,candidates.length+front.length),selected=front.slice(0,treeCount),room=treeCount-selected.length;
  for(let i=0;i<room;i++)selected.push(candidates[Math.floor(i*candidates.length/room)]);
  selected.push(...yards.filter(p=>p.shrub));
  const count=selected.length;
  const offsets=new Float32Array(count*3),heights=new Float32Array(count),rotations=new Float32Array(count),seeds=new Float32Array(count),looks=new Uint8Array(count),tints=new Float32Array(count),edges=new Float32Array(count),shrubs=new Uint8Array(count);
  selected.forEach((p,i)=>{shrubs[i]=p.shrub?1:0;offsets.set([p.x,height(p.x,p.y),-p.y],3*i);heights[i]=p.h;rotations[i]=Math.PI*2*rand(p.id^0x71ea);seeds[i]=p.seed;looks[i]=p.look;edges[i]=p.edge;tints[i]=.94+.12*rand(p.id^0x51);});
  return {count,offsets,heights,rotations,seeds,looks,tints,edges,shrubs,radius,centre:[...centre]};
}

const woodBounds=new WeakMap();
export function woodGroundColour(data,x,y,old,rect){
  if(inRect(x,y,rect))return old;
  let strength=0;
  let woods=woodBounds.get(data);
  if(!woods){
    woods=(data.cover||[]).filter(c=>c.kind==='wood').map(c=>{
      let x0=Infinity,y0=Infinity,x1=-Infinity,y1=-Infinity;
      for(const [x,y] of c.rings[0]){x0=Math.min(x0,x);y0=Math.min(y0,y);x1=Math.max(x1,x);y1=Math.max(y1,y);}
      return {c,x0,y0,x1,y1};
    });woodBounds.set(data,woods);
  }
  for(const {c,x0,y0,x1,y1} of woods){
    if(x<x0-10||x>x1+10||y<y0-10||y>y1+10)continue;
    if(contains(x,y,c)){strength=1;break;}
    strength=Math.max(strength,Math.max(0,1-edgeDistance(x,y,c)/10));
  }
  const litter=[.047,.061,.025];return old.map((v,i)=>v+(litter[i]-v)*strength);
}

export function woodAtlasLayout(){
  const padding=16,w=256,h=512,pair=2*(w+padding*2),row=h+padding*2,width=pair*4,height=row*3;
  return {width,height,padding,tiles:WOOD_LOOKS.map((look,i)=>{const x=i%4*pair+padding,y=Math.floor(i/4)*row+padding;return {look:look.id,summer:{x,y,width:w,height:h},bare:{x:x+w+padding*2,y,width:w,height:h}};})};
}
let shared=null;
async function defaultBake(look,owner){
  const {bakePreset,releaseCardBakeMaterials}=await import('../twin_yard.js');
  owner.releaseBakeMaterials=releaseCardBakeMaterials;
  owner.renderer??=new THREE.WebGLRenderer({alpha:true,antialias:true});
  if(owner.renderer.getContext().isContextLost())throw Error('Woods bake context lost');
  const draw=()=>!owner.cancelled&&[...owner.clients].some(c=>c.canBake());
  if(!draw())return null;
  let surfacePixels=null,surfaceBakeMs=0,surfaceBakeError=null;
  const card=await bakePreset(look.preset,look.seed,owner.renderer,look.options,look.season,{seasonKind:look.season,draw,
    onSource:async sourceVariant=>{
      const start=performance.now();let surface;
      try {
        surface=await bakePreset(look.preset,look.seed,owner.renderer,look.options,look.season,{
          seasonKind:look.season,draw,sourceVariant,useRenderTarget:true,captureSurface:true,skipPlantCaster:true,
          readSurface:target=>{
            const data=new Uint8Array(target.width*target.height*4);
            owner.renderer.readRenderTargetPixels(target,0,0,target.width,target.height,data);
            surfacePixels={data,width:target.width,height:target.height};
          },
        });
      } catch(error) { surfacePixels=null;surfaceBakeError=String(error?.message||error).slice(0,160); } finally {
        surface?.texture.dispose();surface?.surfaceTexture?.dispose();surface?.plantCaster?.dispose();surface?.material.dispose();
        surfaceBakeMs=performance.now()-start;
      }
    }});
  if(!card)return null;
  if(owner.renderer.getContext().isContextLost()||look.season==='deciduous'&&card?.material.userData.seasonCardAtlas!==2){card?.texture.dispose();card?.material.dispose();throw Error('Incomplete woods card');}
  return {...card,surfacePixels,surfaceBakeMs,surfaceBakeError};
}
// Readback rows are bottom-up, as are DataTexture UVs. Canvas atlas rows are
// top-down and flipped on upload: reverse the tile row, never the surface bytes.
export function packWoodSurface(cards,scale=.5){
  const steps=packWoodSurfaceSteps(cards,scale);let step;
  do {step=steps.next();}while(!step.done);
  return step.value;
}
function* packWoodSurfaceSteps(cards,scale){
  if(scale!==1&&scale!==.5)throw Error('Invalid woods surface scale');
  if(cards.some(c=>!c.surfacePixels))return null;
  const layout=woodAtlasLayout(),width=layout.width*scale,height=layout.height*scale;
  const data=new Uint8Array(width*height*4);
  const texels=new Uint32Array(data.buffer);
  for(let i=0;i<cards.length;i++){
    const card=cards[i],source=card.surfacePixels,pair=card.material.userData.seasonCardAtlas>0;
    const sourceTexels=new Uint32Array(source.data.buffer,source.data.byteOffset,source.data.byteLength/4);
    for(const [j,t] of [layout.tiles[i].summer,layout.tiles[i].bare].entries()){
      const x=t.x*scale,y=(layout.height-t.y-t.height)*scale,w=t.width*scale,h=t.height*scale;
      for(let row=0;row<h;row++)for(let col=0;col<w;col++){
        const sx=(j&&pair?256:0)+Math.floor(col/scale),sy=Math.floor(row/scale);
        texels[(y+row)*width+x+col]=sourceTexels[sy*source.width+sx];
      }
    }
    yield;
  }
  const texture=new THREE.DataTexture(data,width,height,THREE.RGBAFormat,THREE.UnsignedByteType);
  texture.colorSpace=THREE.NoColorSpace;texture.flipY=false;texture.premultiplyAlpha=false;
  texture.generateMipmaps=true;texture.minFilter=THREE.LinearMipmapLinearFilter;texture.magFilter=THREE.LinearFilter;texture.needsUpdate=true;
  return texture;
}
async function packAtlas(cards,surfaceScale=.5,pause=async()=>{}){
  const layout=woodAtlasLayout(),canvas=document.createElement('canvas');canvas.width=layout.width;canvas.height=layout.height;
  const ctx=canvas.getContext('2d');if(!ctx)throw Error('No woods atlas canvas');
  cards.forEach((card,i)=>{const source=card.texture.image,pair=card.material.userData.seasonCardAtlas>0;for(const [j,t] of [layout.tiles[i].summer,layout.tiles[i].bare].entries())ctx.drawImage(source,j&&pair?256:0,0,256,512,t.x,t.y,t.width,t.height);});
  const texture=new THREE.CanvasTexture(canvas);texture.colorSpace=THREE.SRGBColorSpace;
  let surfaceTexture=null,surfacePackError=null;
  try {const steps=packWoodSurfaceSteps(cards,surfaceScale);let step;do {await pause();step=steps.next();}while(!step.done);surfaceTexture=step.value;}catch(error) {surfacePackError=String(error?.message||error).slice(0,160); }
  return {texture,surfaceTexture,surfacePackError,aspects:cards.map(c=>c.aspect),dispose(){texture.dispose();surfaceTexture?.dispose();}};
}
// One page-wide atlas. Subscribers contribute their own idle/paused gate; an
// unmounted view cannot hold another mounted view's bake queue hostage.
export function woodAtlas({bake=defaultBake,pack=packAtlas,surfaceScale=.5,wait=()=>new Promise(r=>setTimeout(r,50)),canBake=()=>true}={}){
  if(!shared){const owner={clients:new Set(),atlas:null,renderer:null,cancelled:false};shared=owner;
    owner.ready=Promise.resolve().then(async()=>{const cards=[];try{
      for(let index=0;index<WOOD_LOOKS.length;index++){
        const look=WOOD_LOOKS[index];
        let client;
        do {client=[...owner.clients].find(c=>c.canBake())||[...owner.clients][0];if(!client||owner.cancelled)return null;await client.wait();}while(!client.canBake());
        if(owner.cancelled)return null;
        const card=await bake(look,owner);if(!card){if(owner.cancelled)return null;index--;continue;}cards.push(card);
        if(look.season==='deciduous'&&card.material.userData.seasonCardAtlas===1)throw Error('Missing bare woods image');
      }
      if(owner.cancelled)return null;
      const pause=async()=>{
        let client;
        do {client=[...owner.clients].find(c=>c.canBake())||[...owner.clients][0];
          if(!client||owner.cancelled)throw Error('Woods packing cancelled');
          await client.wait();
        }while(!client.canBake());
        if(owner.cancelled)throw Error('Woods packing cancelled');
        if(owner.renderer?.getContext().isContextLost())throw Error('Woods bake context lost');
      };
      const packed=await pack(cards,surfaceScale,pause);
      if(owner.cancelled){packed.dispose();return null;}
      owner.atlas={...packed,layout:woodAtlasLayout(),bakeMs:cards.map(c=>c.bakeMs),surfaceBakeMs:cards.map(c=>c.surfaceBakeMs||0),surfaceBakeError:cards.map(c=>c.surfaceBakeError||null)};
      return owner.atlas;
    }catch(error){if(!owner.cancelled){owner.error=String(error?.message||error);if(shared===owner)shared=null;}return null;}finally{
      for(const c of cards){c.texture?.dispose();c.surfaceTexture?.dispose();c.plantCaster?.dispose();c.material?.dispose();}
      if(owner.renderer)owner.releaseBakeMaterials?.(owner.renderer);
      owner.renderer?.dispose();owner.renderer?.forceContextLoss();owner.renderer=null;
    }});
  }
  const owner=shared,client={wait,canBake};owner.clients.add(client);let released=false;
  return {ready:owner.ready,get error(){return owner.error;},release(){if(released)return;released=true;owner.clients.delete(client);if(!owner.clients.size){owner.cancelled=true;owner.atlas?.dispose();if(shared===owner)shared=null;}}};
}

// map + environment + DFG + LTC pair + sun shadow + one lamp shadow.
// Cloud shadow is procedural.
// One additional linear surface sampler; no alpha,
// depth, lightmap or instance-data samplers; matrices/tiles/colours are buffers.
export const WOOD_TEXTURE_UNITS=8;
// Autumn hue on the shared 0 gold, .5 orange, 1 deep red scale. A wood is mostly
// gold and rust with the odd red crown; aspens stay gold.
export const woodAutumnHue=(look,seed)=>WOOD_LOOKS[look].id==='aspen'?seed*.12:seed<.92?seed*.45:.6+(seed-.92)*3;
export function woodMesh(plants,atlas){
  // Preserve the old whole-card stage cull, now using each baked silhouette's
  // actual aspect instead of a fixed 24-foot crown. Never squash a rim tree.
  const selected=Array.from({length:plants.count},(_,i)=>i).filter(i=>
    Math.hypot(plants.offsets[3*i]-plants.centre[0],-plants.offsets[3*i+2]-plants.centre[1])+
      plants.heights[i]*atlas.aspects[plants.looks[i]]/2<=plants.radius);
  plants={...plants,count:selected.length,...Object.fromEntries([
    ...(plants.shrubs?[['shrubs',1]]:[]),['offsets',3],['heights',1],['rotations',1],['seeds',1],['looks',1],['tints',1],['edges',1],
  ].map(([key,size])=>[key,new plants[key].constructor(selected.flatMap(i=>Array.from(plants[key].slice(i*size,(i+1)*size))))]))};
  const planes=[0,Math.PI/2].map((a,i)=>{const g=plantCardPlane(1,1,a);g.setAttribute('seasonLeaf',new THREE.Float32BufferAttribute(Array.from({length:4},()=>[i,0]).flat(),2));return g;});
  const geo=mergeGeometries(planes);planes.forEach(g=>g.dispose());
  const tiles=new Float32Array(plants.count*4),season=new Float32Array(plants.count*3),dummy=new THREE.Object3D(),layout=atlas.layout;
  const material=new THREE.MeshStandardMaterial({name:'neighbourhood-woods',map:atlas.texture,alphaTest:.45,side:THREE.DoubleSide,roughness:1});
  Object.assign(material.userData,{seasonFoliage:'card',seasonCardAtlas:2,woodAtlas:true,plantWind:'card'});
  material.defines={PLANT_CARD_INSTANCING:1,WOOD_TREE_ATLAS:1,WOOD_PLANT_LIGHT:1};
  if(atlas.surfaceTexture)material.defines.USE_PLANT_SURFACE_MAP=1;
  const programKey=`wood-plant-light-2:${!!atlas.surfaceTexture}`;
  material.customProgramCacheKey=()=>programKey;
  // Environment bindings wrap this callback without replacing it.
  material.onBeforeCompile=shader=>{
    if(atlas.surfaceTexture)shader.uniforms.plantSurfaceMap={value:atlas.surfaceTexture};
  };
  const mesh=new THREE.InstancedMesh(geo,material,plants.count);mesh.name='neighbourhood-woods';mesh.castShadow=false;mesh.receiveShadow=true;
  for(let i=0;i<plants.count;i++){
    const k=plants.looks[i],look=WOOD_LOOKS[k],tile=layout.tiles[k].summer;
    // Canvas textures flip vertically on upload. Keep rects in UV coordinates.
    tiles.set([tile.x/layout.width,1-(tile.y+tile.height)/layout.height,plants.tints[i],plants.shrubs?.[i]||look.role==='under'||look.role==='yard'?0:Math.max(0,Math.min(1,(plants.edges[i]||0)/WOOD_STAND_SHADE.depthFt))],i*4);
    const evergreen=look.season==='evergreen';season.set([woodAutumnHue(k,plants.seeds[i]),evergreen?-1:rand(hash(`${plants.seeds[i]}:0`)),evergreen?-1:rand(hash(`${plants.seeds[i]}:1`))],i*3);
    dummy.position.fromArray(plants.offsets,i*3);dummy.rotation.y=plants.rotations[i];dummy.scale.set(plants.heights[i]*atlas.aspects[k],plants.heights[i],plants.heights[i]*atlas.aspects[k]);dummy.updateMatrix();mesh.setMatrixAt(i,dummy.matrix);
  }
  geo.setAttribute('woodTile',new THREE.InstancedBufferAttribute(tiles,4));geo.setAttribute('plantSeason',new THREE.InstancedBufferAttribute(season,3));
  // The near controller must address the filtered card instance, not the input
  // placement index: whole silhouettes at the stage rim were removed above.
  Object.defineProperty(mesh.userData,'woodPlants',{value:plants});
  mesh.userData.textureUnits=WOOD_TEXTURE_UNITS;mesh.computeBoundingSphere();return mesh;
}
