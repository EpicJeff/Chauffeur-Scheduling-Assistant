import {fitScale} from './placement.js';
import * as THREE from 'three';
import { accentTint, brickPaint, tint, finishTint, houseGround, litWindows, watchTintReference, slotFinish } from './houses.js';
import {pickedFinish} from './colours.js';
import {KIT_MATERIALS, FLAT_MATERIAL_COLOURS} from './types.js';
import {exactTint, pickedColour, resolveHouseParts} from './houses.js';

const FT=.3048;
// Count street-wide usage, then fold the rarest finish into its slot's most
// common finish. Aliases only affect materials; instance colours and geometry
// remain intact. Stable ties make expanding the library deterministic.
export function materialAliases(finishes,budget) {
  const groups=new Map(),aliases=new Map(),protectedKeys=new Set(finishes.filter(f=>f.picked).map(f=>JSON.stringify([f.slot,f.id])));
  for(const {slot,id,count=1} of finishes){if(!['cladding','roof','porch','foundation'].includes(slot))continue;
    if(!groups.has(slot))groups.set(slot,new Map());const rows=groups.get(slot);rows.set(id,(rows.get(id)||0)+count);}
  const size=()=>[...groups.values()].reduce((n,g)=>n+g.size,0);
  while(size()>Math.max(groups.size,budget)){
    // Preserve the house's cladding and roof until secondary finishes each
    // have just one draw left. Within either tier, fold the rarest first.
    const secondary=[...groups].some(([slot,rows])=>['porch','foundation'].includes(slot)&&rows.size>1&&[...rows.keys()].some(id=>!protectedKeys.has(JSON.stringify([slot,id]))));
    const candidates=[...groups].flatMap(([slot,rows])=>rows.size>1&&(!secondary||['porch','foundation'].includes(slot))?[...rows].filter(([id])=>!protectedKeys.has(JSON.stringify([slot,id]))).map(([id,count])=>({slot,id,count})):[])
      .sort((a,b)=>a.count-b.count||a.slot.localeCompare(b.slot)||a.id.localeCompare(b.id));
    if(!candidates.length)break;
    const rare=candidates[0],rows=groups.get(rare.slot),common=[...rows].filter(([id])=>id!==rare.id).sort(([a,x],[b,y])=>y-x||a.localeCompare(b))[0][0];
    aliases.set(JSON.stringify([rare.slot,rare.id]),common);rows.set(common,rows.get(common)+rare.count);rows.delete(rare.id);
    for(const [key,id] of aliases)if(id===rare.id&&JSON.parse(key)[0]===rare.slot)aliases.set(key,common);
  }
  return aliases;
}
// Count sampler uniforms, even when multiple maps share the same texture.
export function textureUnits(material) {
  return 3+Object.keys(material).filter(key=>/Map$|^map$/.test(key)&&material[key]?.isTexture).length;
}
// The colour texture's alpha packs up to three 7-bit window indices, with
// zero as the empty code. Both passes share full type geometry; each pane
// survives exactly one pass. No extra sampler or per-house geometry is needed.
export function installGlassWindows(material,glow) {
  const before=material.onBeforeCompile,key=material.customProgramCacheKey.bind(material);
  material.onBeforeCompile=function(shader,renderer) {
    before.call(this,shader,renderer);
    shader.vertexShader='attribute float neighbourWindow; varying float neighbourLit;\n'+shader.vertexShader;
    shader.vertexShader=shader.vertexShader.replace('#include <color_vertex>',`#include <color_vertex>
      float neighbourMask=getBatchingColor(getIndirectIndex(gl_DrawID)).a;
      vec3 neighbourChoice=mod(floor(neighbourMask/vec3(1.,128.,16384.)),128.)-1.;
      neighbourLit=neighbourWindow>=0.&&any(lessThan(abs(vec3(neighbourWindow)-neighbourChoice),vec3(.1)))?1.:0.;
      vColor.a=1.;`);
    shader.fragmentShader='varying float neighbourLit;\n'+shader.fragmentShader;
    shader.fragmentShader=shader.fragmentShader.replace('#include <clipping_planes_fragment>',
      '#include <clipping_planes_fragment>\nif(neighbourLit'+(glow?'<':'>')+'.5)discard;');
  };
  material.customProgramCacheKey=()=>key()+'|neighbour-windows-'+(glow?'lit':'cool');material.needsUpdate=true;
}
function windowGeometry(source) {
  const g=source.clone(),ranges=source.userData.partRanges||[],windows=[...new Set(ranges.map(r=>r.openingId).filter(Boolean))].slice(0,127);
  const values=new Float32Array(g.attributes.position.count).fill(-1);
  for(const range of ranges){const window=windows.indexOf(range.openingId);if(window<0)continue;
    for(let i=range.start;i<range.start+range.count;i++)values[g.index.getX(i)]=window;
  }
  g.setAttribute('neighbourWindow',new THREE.BufferAttribute(values,1));return {geometry:g,windows};
}
function reflected(source) {
  const g=source.clone();g.scale(-1,1,1);
  // BatchedMesh cannot change front-face state per instance. Bake reflection
  // and reverse the indices once per type, then use positive instance scales.
  const index=g.index;
  for(let i=0;i<index.count;i+=3){const b=index.getX(i+1);index.setX(i+1,index.getX(i+2));index.setX(i+2,b);}
  return g;
}

// Owns batch buffers/textures AND the bake results. Materials remain owned by
// view.js's existing material sweep. Geometry is copied by addGeometry.
export function createTypeBatches({assign,records,height,materialFor,colourFor=()=>null,picksFor=()=>null,partsFor=null,onPaint=()=>{},aliases=new Map(),tag=o=>o}) {
  const batches=new Map(),bakes=new Set(),pending=new Map(),meshes=[];let disposed=false;
  const byId=new Map(records.map(r=>[r.id,r]));
  const paints=new Map(),live=[],drawn=new Map();
  const all=Object.entries(assign);
  function* addSteps(type,baked,{hidden=false,only=null,token=type.id,materialPicks=null,geometryKey=null}={}) {
    const created=[],uploaded=[];let complete=false;
    try {
    if(disposed){baked.dispose();return [];}
    bakes.add(baked);if(hidden)pending.set(token,created);
    const parts=partsFor?.(type,baked)||resolveHouseParts(Object.entries(baked.source).map(([key,g])=>({slot:baked.slots[key],position:g.attributes.position.array,index:g.index.array})));
    const houses=all.filter(([id,f])=>f.type===type.id&&(!only||only.includes(id)));
    const captured=new Map(houses.map(([id])=>[id,materialPicks?{...picksFor(id),materials:materialPicks}:picksFor(id)]));
    // Only the wall and roof slots say what a house wears. A porch piece in the
    // wall finish folds by its own slot and may be drawn in another material.
    const automatic=(slot,main)=>main?aliases.get(JSON.stringify([slot,main.id]))||main.id:null;
    created.stamps=new Map(houses.map(([id])=>{const m=captured.get(id)?.materials;return [id,{
      wall:KIT_MATERIALS[m?.wall]||automatic('cladding',parts.main.wall),roof:KIT_MATERIALS[m?.roof]||automatic('roof',parts.main.roof)}];}));
    for(const [key,source]of Object.entries(baked.source)) {
      const glass=baked.slots[key].slot==='glass',windowed=glass?windowGeometry(source):null;
      const lighting=new Map(houses.map(([id])=>[id,[...litWindows(id,windowed?.windows||[])].map(w=>windowed.windows.indexOf(w))]));
      try {
        for(const glow of (glass?[false,true]:[false])){
          const original=baked.slots[key];
          const groups=new Map();
          for(const row of houses){
            if(glow&&!lighting.get(row[0]).length)continue;
            const id=pickedFinish(original,parts,captured.get(row[0])).id;
            if(!groups.has(id))groups.set(id,[]);groups.get(id).push(row);
          }
          for(const [materialId,chosen]of groups){
          const descriptor={...original,id:materialId};if(glow)descriptor.slot='glass-lit';
          if(!chosen.some(([id])=>captured.get(id)?.materials?.[parts.partOf(original)]))descriptor.id=aliases.get(JSON.stringify([descriptor.slot,descriptor.id]))||descriptor.id;
          const batchKey=JSON.stringify([descriptor.slot,descriptor.id]);
          let entry=batches.get(batchKey);
          if(!entry){
            const supplied=materialFor(batchKey,descriptor),mesh=tag(new THREE.BatchedMesh(all.length,0,0,supplied.material));
            mesh.name='neighbourhood-house-batch:'+batchKey;mesh.receiveShadow=true;mesh.castShadow=false;
            mesh.userData.slot=descriptor.slot;mesh.userData.materialId=descriptor.id;
            Object.assign(mesh.userData,{instances:[],geometryCount:0,triangles:0,textureUnits:textureUnits(mesh.material)});
            entry={mesh,colour:supplied.colour,mapped:false,recolour:[],geometries:new Map(),vertices:0,indices:0,vertexCapacity:0,indexCapacity:0};
            batches.set(batchKey,entry);meshes.push(mesh);
            if(!glass)entry.unwatch=watchTintReference(supplied,(colour,mapped,materialTint)=>{
              Object.assign(entry,{colour,mapped,materialTint});
              for(const paint of entry.recolour)paint();
              if(entry.recolour.length)onPaint();
            });
            // Natural brick needs no reference; paint on brick does.
            if(!glass&&!entry.unwatch&&FLAT_MATERIAL_COLOURS[descriptor.id])entry.unwatch=watchTintReference({...supplied,meanColor:FLAT_MATERIAL_COLOURS[descriptor.id]},(colour,_,materialTint)=>{
              entry.brick={colour,materialTint};
              const painted=entry.recolour.filter(paint=>paint.brick);
              for(const paint of painted)paint();
              if(painted.length)onPaint();
            });
          }
          const {mesh}=entry,geometryIds=new Map(),cacheKey=geometryKey?JSON.stringify([geometryKey,key]):source;
          let cached=entry.geometries.get(cacheKey);if(!cached){cached=new Map();entry.geometries.set(cacheKey,cached);}
          // Collapsing finishes can put several pieces of one house into the
          // same batch. Capacity must count those pieces, not just houses.
          if(mesh.instanceCount+chosen.length>mesh.maxInstanceCount)
            mesh.setInstanceCount(Math.max(mesh.maxInstanceCount*2,mesh.instanceCount+chosen.length));
          for(const mirror of new Set(chosen.map(([,f])=>f.mirror))){
            if(cached.has(mirror)){geometryIds.set(mirror,cached.get(mirror).id);continue;}
            const base=windowed?.geometry||source,g=mirror?reflected(base):base;
            try{
              entry.vertices+=g.attributes.position.count;entry.indices+=g.index.count;
              if(entry.vertices>entry.vertexCapacity||entry.indices>entry.indexCapacity){
                entry.vertexCapacity=Math.max(entry.vertices,entry.vertexCapacity*2);
                entry.indexCapacity=Math.max(entry.indices,entry.indexCapacity*2);
                mesh.setGeometrySize(entry.vertexCapacity,entry.indexCapacity);
              }
              const id=mesh.addGeometry(g),resource={id,users:0,vertices:g.attributes.position.count,indices:g.index.count};
              geometryIds.set(mirror,id);cached.set(mirror,resource);uploaded.push({entry,source:cacheKey,mirror,resource});mesh.userData.geometryCount++;
            }finally{if(mirror)g.dispose();}
          }
          let added=0;
          for(const [house,f]of chosen){
            const record=byId.get(house),mid=f.position;
            const ground=houseGround(record,height);
            const matrix=new THREE.Matrix4().compose(new THREE.Vector3(mid[0],ground,-mid[1]),
              new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),f.rotation),
              new THREE.Vector3(...fitScale(f).map(v=>v/FT)));
            const geometryId=geometryIds.get(f.mirror),id=mesh.addInstance(geometryId);
            mesh.setVisibleAt(id,!hidden);
            const resource=cached.get(f.mirror);resource.users++;
            const allocation={mesh,id,house,entry,baked,source:cacheKey,mirror:f.mirror,resource,triangles:0,active:true};created.push(allocation);
            mesh.setMatrixAt(id,matrix);
            if(descriptor.slot==='roof'){
              const placement=matrix.clone();if(f.mirror)placement.scale(new THREE.Vector3(-1,1,1));
              (mesh.userData.birdRidges??=[]).push({id,geometry:source,matrix:placement,house});
            }
            const lit=lighting.get(house);
            if(glass){
              const mask=lit.reduce((mask,window,i)=>mask+(window+1)*128**i,0);
              mesh.setColorAt(id,new THREE.Vector4(1,1,1,mask));
            }else if(original.naturalFloor&&original.id===descriptor.id){
              // The shared material supplies its own swatch, including after
              // a load failure, and its own tint once the map is attached.
              mesh.setColorAt(id,new THREE.Color(1,1,1));
            }else{
              const paint=()=>{
                if(!allocation.active)return;
                const finish=slotFinish(original,f.palette,colourFor);
                const latest=picksFor(house),same=JSON.stringify(latest?.materials||{})===JSON.stringify(captured.get(house)?.materials||{});
                const picked=pickedColour(original,parts,same?latest:{...latest,materials:captured.get(house)?.materials});
                const base=entry.brick||entry;
                const rgb=picked?exactTint(picked,base.colour,base.materialTint)
                  :original.painted&&materialId===original.id?brickPaint(original.accent,original.id,house,type.accentJitter??0,base.colour,base.materialTint):original.accent
                  ?accentTint(original.accent,entry.colour,descriptor.id,house,type.accentJitter??0,entry.materialTint)
                  :original.naturalFloor?tint(finish,entry.colour,entry.mapped,entry.materialTint,true):finishTint(finish,entry.colour,descriptor.id,house,entry.mapped,entry.materialTint,true);
                mesh.setColorAt(id,new THREE.Color().fromArray(rgb));
              };
              paint.allocation=allocation;paint.brick=!!(entry.brick&&original.painted);paint();
              if(!paints.has(house))paints.set(house,[]);paints.get(house).push(paint);
              if(entry.unwatch)entry.recolour.push(paint);
            }
            mesh.userData.instances.push({house,type:type.id,id,geometryId,...(glass?{litWindows:lit}: {})});mesh.userData.triangles+=source.index.count/3;allocation.triangles=source.index.count/3;
            if(++added%8===0)yield;
          }
          yield;
          mesh.computeBoundingSphere(); // New types may lie outside the previous live bounds.
          }
        }
      }finally{windowed?.geometry.dispose();}
    }
    if(hidden)pending.set(token,created);else {live.push(...created);for(const [id,stamp]of created.stamps)drawn.set(id,JSON.stringify(stamp));}
    complete=true;return houses.map(([id])=>id);
    } finally {
      if(!complete&&!disposed){
        for(const allocation of created)remove(allocation);
        // Both parities are uploaded before instances yield. One may still
        // have no users when an addition to a shared batch is cancelled.
        for(const upload of uploaded)if(!upload.resource.users&&meshes.includes(upload.entry.mesh))removeGeometry(upload);
      }
    }
  }
  function add(type,baked){const steps=addSteps(type,baked);let next;do{next=steps.next();}while(!next.done);return next.value;}
  function removeGeometry({entry,resource,source,mirror}){
    if(entry.geometries.get(source)?.get(mirror)!==resource)return;
    const {mesh}=entry;
    mesh.deleteGeometry(resource.id);entry.vertices-=resource.vertices;entry.indices-=resource.indices;
    entry.geometries.get(source).delete(mirror);if(!entry.geometries.get(source).size)entry.geometries.delete(source);
    mesh.userData.geometryCount--;mesh.optimize();
    if(entry.vertexCapacity>Math.max(1,entry.vertices)*2||entry.indexCapacity>Math.max(1,entry.indices)*2){
      entry.vertexCapacity=entry.vertices;entry.indexCapacity=entry.indices;mesh.setGeometrySize(entry.vertices,entry.indices);
    }
  }
  function remove(a){
    if(!a.active)return;a.active=false;
    const {mesh,id,entry,resource,source,mirror}=a;
    mesh.deleteInstance(id);mesh.userData.triangles-=a.triangles;
    mesh.userData.instances=mesh.userData.instances.filter(i=>i.id!==id);
    if(mesh.userData.birdRidges)mesh.userData.birdRidges=mesh.userData.birdRidges.filter(i=>i.id!==id);
    if(--resource.users===0)removeGeometry({entry,resource,source,mirror});
    // Paint closures for deleted instances must not keep bake geometries alive.
    entry.recolour=entry.recolour.filter(p=>p.allocation!==a);
    const rows=paints.get(a.house)||[];paints.set(a.house,rows.filter(p=>p.allocation!==a));
    if(!mesh.userData.instances.length){
      entry.unwatch?.();mesh.removeFromParent();mesh.dispose();
      for(const [key,value]of batches)if(value===entry)batches.delete(key);
      meshes.splice(meshes.indexOf(mesh),1);
    }
  }
  function collect(){
    const used=new Set([...live,...[...pending.values()].flat()].filter(a=>a.active).map(a=>a.baked));
    for(const b of bakes)if(!used.has(b)){b.dispose();bakes.delete(b);}
  }
  return {meshes,add,addSteps,materialStamp:id=>drawn.get(id)||'{}',repaint(house){if(disposed)return;for(const paint of paints.get(house)||[])paint();},show(token){
    const added=pending.get(token)||[];
    for(const {mesh,id}of added)mesh.setVisibleAt(id,true);
    live.push(...added);for(const [id,stamp]of added.stamps||[])drawn.set(id,JSON.stringify(stamp));pending.delete(token);
  },replace(token,house){
    for(let i=live.length-1;i>=0;i--)if(live[i].house===house){remove(live[i]);live.splice(i,1);}
    this.show(token);collect();
  },cancel(token){for(const a of pending.get(token)||[])remove(a);pending.delete(token);collect();},
  dispose(){
    if(disposed)return;disposed=true;pending.clear();paints.clear();
    for(const {mesh,unwatch,recolour} of batches.values()){
      unwatch?.();recolour.length=0;mesh.removeFromParent();mesh.dispose();
    }
    for(const baked of bakes)baked.dispose();bakes.clear();
  }};
}
