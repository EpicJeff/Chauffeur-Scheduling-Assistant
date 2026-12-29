// Viewer render domains. Carriers remain separate for seasons and plant ownership.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { applyObject, objectMaterialKey } from './objects.js';
import { cacheModelMaterials } from './twin_library.js';
import { seasonHash } from './sky/seasons.js';
import { addPlantCardLevels, handPlantHeight, handPlantLodGroups } from './plant_card_lod.js';
import { plantCardPlane } from './plant_card_geometry.js';
import { branchInstance } from './plant_generations.js';

export function handCardGeometry(aspect) {
  const planes = [0, Math.PI / 2].map((angle, i) => {
    const g = plantCardPlane(aspect, 1, angle);
    g.setAttribute('seasonLeaf', new THREE.Float32BufferAttribute(Array.from({length:4}, () => [i, 0]).flat(), 2));
    return g;
  });
  const geometry = mergeGeometries(planes); planes.forEach(g => g.dispose());
  return geometry;
}

function instances(parent, entries) {
  const buckets = new Map();
  for (const entry of entries) for (const mesh of entry.meshes) {
    const mirrored=entry.matrix.determinant()*mesh.matrix.determinant()<0;
    const key = mesh.geometry.uuid + ':' + mesh.material.uuid + ':' + mirrored;
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push({entry, mesh, mirrored});
  }
  for (const bucket of buckets.values()) {
    const first = bucket[0], source = first.mesh.geometry;
    // Share heavy source buffers, keeping exposure and instance attributes private.
    const geometry = first.entry.generation ? branchInstance(source, first.entry.generation) : source.clone();
    // Three chooses front-face winding per draw, not per instance. Keep
    // mirrored objects in their own draw and reverse only their small index
    // buffer; the heavy position/normal/UV buffers remain shared.
    if(first.mirrored && geometry.index){
      geometry.index=geometry.index.clone();
      const index=geometry.index.array;
      for(let i=0;i<index.length;i+=3)[index[i+1],index[i+2]]=[index[i+2],index[i+1]];
    }
    const values = bucket.flatMap(({entry}) => [entry.hue,
      seasonHash(entry.id + ':card:0'), seasonHash(entry.id + ':card:' + Math.PI / 2)]);
    geometry.setAttribute('plantSeason', new THREE.InstancedBufferAttribute(new Float32Array(values), 3));
    const mesh = new THREE.InstancedMesh(geometry, first.mesh.material, bucket.length);
    mesh.castShadow = first.mesh.castShadow ?? true; mesh.receiveShadow = true;
    mesh.userData.kind = 'planting';
    mesh.userData.plantInstances = bucket.map(({entry}) => ({...entry.carrier.userData,yardPlantIndex:entry.index}));
    mesh.userData.instances = mesh.userData.plantInstances;
    if (bucket.some(({entry}) => entry.casterPlacement)) {
      Object.defineProperty(mesh.userData, 'plantCasterPlacements', {
        value: bucket.map(({entry}) => entry.casterPlacement || null),
        configurable: true,
      });
    }
    if(first.mirrored && source.index){
      const renderIndex=geometry.index;
      // CPU ray tests already invert each instance transform and need the
      // authored winding, as an ordinary mirrored Mesh does.
      mesh.raycast=function(raycaster,hits){
        geometry.index=source.index;
        try{return THREE.InstancedMesh.prototype.raycast.call(this,raycaster,hits);}
        finally{geometry.index=renderIndex;}
      };
    }
    bucket.forEach(({entry, mesh:part}, i) => mesh.setMatrixAt(i, entry.matrix.clone().multiply(part.matrix)));
    mesh.computeBoundingBox(); mesh.computeBoundingSphere();
    parent.add(mesh);
  }
}

// Preserve the ordinary piece-based pick contract without mutating a shared draw.
export function handPlantHit(hit) {
  const owner = hit.object.userData.plantInstances?.[hit.instanceId];
  return owner ? {...hit, object:Object.assign(Object.create(hit.object), {
    userData:{...hit.object.userData, ...owner},
  })} : hit;
}

const LOW_NONBLOCKING_HEIGHT = 6;

// Low shrubs share a yard-wide draw. Tall plants on every tier can fade by cell.
export async function instanceHandPlants(group, entries, {tier, cardFor, mats, getMaterials = () => mats, cardsReady, useVariant, canPrebake = () => true}) {
  if (!entries.length) return;
  const low = tier === 'low';
  const cells = new Map();
  for (const entry of entries) {
    const short = low && handPlantHeight(entry.p) <= LOW_NONBLOCKING_HEIGHT;
    const key = short ? 'all' : entry.at.map(v => Math.floor(v / 40)).join(',');
    if (!cells.has(key)) cells.set(key, []);
    cells.get(key).push(entry);
  }
  const batches = [...cells].flatMap(([key, plants]) =>
    (low ? [plants] : handPlantLodGroups(plants)).map(batch => [key, batch]));
  for (const [key, plants] of batches) {
    const high = new THREE.Group(), cards = new THREE.Group(), cell = low ? cards : new THREE.LOD();
    Object.assign(cell.userData, {handPlantCell:key, viewingTree:key !== 'all'});
    Object.defineProperty(cell.userData,'handPlantEntries',{value:plants});
    for(const entry of plants)if(entry.carrier.parent===group)
      Object.defineProperty(entry.carrier.userData,'plantRenderCell',{value:cell,writable:true,configurable:true});
    const variants = new Set(plants.map(p => p.generation).filter(Boolean));
    Object.defineProperty(cell.userData, 'bedVariants', {value:variants});
    variants.forEach(useVariant);
    if (!low) {
      const [x,y] = key.split(',').map(Number);cell.position.set(x*40+20,0,-(y*40+20));
      addPlantCardLevels(cell, high, cards, plants.map(entry => handPlantHeight(entry.p)), tier);
    }
    group.add(cell);
    const offset = new THREE.Matrix4().makeTranslation(-cell.position.x,0,-cell.position.z);
    const local = plants.map(p => ({...p, matrix:offset.clone().multiply(p.matrix)}));
    if (!low) instances(high,local);
    let ready=false, pending=null, idleBusy=null, cancelIdle=null, timer=null, failures=0, lookIndex=0;
    const looks=[...new Map(plants.map(p=>[JSON.stringify([p.look.key,p.seed,p.look.seasonKind]),p])).values()];
    const stopIdle=()=>{cancelIdle?.();cancelIdle=null;clearTimeout(timer);timer=null;};
    async function buildCards() {
      const cardEntries=[], geometries=new Map(), leafData=new Map();
      try {
      for (const entry of plants) {
        if (cell.userData.disposed) return;
        const card = await cardFor(entry.look, entry.seed, cell, entry.generation);
        if (cell.userData.disposed || !card) return;
        if (!geometries.has(entry.look.key)) geometries.set(entry.look.key,handCardGeometry(card.aspect));
        const holder = new THREE.Group(), part = new THREE.Mesh(geometries.get(entry.look.key),card.material);
        holder.add(part);holder.scale.setScalar(entry.p.height*1.08);
        applyObject(holder,entry.p,{units:1});holder.rotateY((entry.p.seed||0)*2.39996);
        holder.position.copy(entry.position);
        holder.position.y-=entry.carrier.userData.plantBaseOffset||0;
        holder.updateMatrix();
        const kind = card.material.userData?.plantCardKind || (card.material.userData?.plantSurfaceMap ? 'baked' : 'plain');
        const cardTag = kind === 'baked' ? ':baked' : kind === 'live' ? ':live' : '';
        cacheModelMaterials(holder,'plant-card-instance:'+entry.look.key+':'+entry.look.seasonKind+':'+entry.seed+cardTag+':'+objectMaterialKey(entry.p,entry.id),getMaterials(cell));
        part.updateMatrix();
        let casterPlacement = null;
        const caster = card.material.userData?.plantCaster;
        if (caster) {
          // Exact same matrix High computes in twin_yard.js (scale, tilt, mirror, seeded facing, baseOffset).
          const bounds = caster.bounds, h = bounds.max.y - bounds.min.y, scale = entry.p.height / Math.max(0.01, h);
          const mObj = new THREE.Object3D();
          mObj.scale.setScalar(scale);
          applyObject(mObj, entry.p, {units: 1});
          const baseOffset = -bounds.min.y * scale * (entry.p.scale ?? 1) * (entry.p.scale_axes?.[1] ?? 1);
          mObj.position.copy(entry.position);
          mObj.position.y -= entry.carrier.userData.plantBaseOffset || 0;
          mObj.position.y += baseOffset;
          mObj.rotateY((entry.p.seed || 0) * 2.39996);
          mObj.updateMatrix();
          casterPlacement = {
            caster,
            matrix: offset.clone().multiply(mObj.matrix),
            material: part.material,
            castsShadow: entry.p.casts_shadow !== false,
          };
        }
        cardEntries.push({...entry,generation:null,matrix:offset.clone().multiply(holder.matrix),meshes:[part],casterPlacement});
        if (low && card.seasonLeaves && !entry.carrier.seasonLeaves) {
          const data=card.seasonLeaves,h=entry.p.height;
          // Particle emitters read this metadata; transforms and hues live on
          // carriers. Equal card looks/heights can share these immutable arrays.
          const key=JSON.stringify([entry.look.key,entry.seed,h]);
          if(!leafData.has(key))leafData.set(key,{...data,positions:Float32Array.from(data.positions,x=>x*h),sizes:Float32Array.from(data.sizes,x=>x*h),canopyArea:data.canopyArea*h*h});
          entry.carrier.seasonLeaves=leafData.get(key);
        }
      }
      if (cell.userData.disposed) return;
      instances(cards,cardEntries);ready=true;cardsReady(cell);
      } finally { geometries.forEach(g=>g.dispose()); }
    }
    const failed=()=>{
      if(cell.userData.disposed)return;
      failures++;
      if(!low&&failures<4&&!timer)timer=setTimeout(()=>{timer=null;if(!cell.userData.disposed)schedule();},[1000,5000,30000][failures-1]);
    };
    const ensure=()=>{
      stopIdle();
      if(cell.userData.disposed||ready||failures>=4)return Promise.resolve();
      if(pending)return pending;
      const inflight=idleBusy;
      pending=(async()=>{
        if(inflight)await inflight;
        if(!cell.userData.disposed)await buildCards();
      })().then(()=>{pending=null;},error=>{pending=null;failed();throw error;});
      return pending;
    };
    const schedule=()=>{
      if(ready||pending||idleBusy||cancelIdle||timer||cell.userData.disposed||failures>=4)return;
      const run=()=>{
        cancelIdle=null;
        if(cell.userData.disposed||ready||pending||idleBusy||timer)return;
        if(!canPrebake()){schedule();return;}
        if(lookIndex===looks.length){ensure().catch(()=>{});return;}
        const entry=looks[lookIndex];
        const step=Promise.resolve().then(()=>cell.userData.disposed?null:cardFor(entry.look,entry.seed,cell,entry.generation));
        idleBusy=step;
        step.then(card=>{
          if(idleBusy===step)idleBusy=null;
          if(cell.userData.disposed||!card)return;
          lookIndex++;
          if(!pending)schedule();
        },()=>{if(idleBusy===step)idleBusy=null;if(!pending)failed();});
      };
      if(typeof globalThis.requestIdleCallback==='function'){
        const id=globalThis.requestIdleCallback(run);cancelIdle=()=>globalThis.cancelIdleCallback?.(id);
      }else if(canPrebake()){
        const id=setTimeout(run,50);cancelIdle=()=>clearTimeout(id);
      }
    };
    Object.defineProperties(cell.userData, {
      ensureBedPlantCards:{value:ensure}, scheduleBedPlantCards:{value:schedule},
      onDispose:{value:stopIdle},
    });
    if (low) {
      await ensure();
      if(cell.userData.disposed)return;
    }
    else {
      const update=cell.update;
      cell.update=function(camera){
        if(cell.userData.disposed)return;
        update.call(this,camera);
        if(cards.visible&&!ready){high.visible=true;cards.visible=false;if(failures<4&&!timer)ensure().catch(()=>{});}
        else schedule();
      };
    }
  }
}
