import { groundAt } from './twin_ground.js';
import * as THREE from 'three';
import { BED_SLAB_TOP_FT } from './yard_surface_constants.js';
import { plantSpeciesMap } from './plant_species.js';
import { cachedModelRecord } from './twin_library.js';

const empty = () => ({placed:0, hand:0, bed:0, drawnNow:0, near:0, far:0, triangles:0, draws:0});
const shown = object => {
  for (let p = object; p; p = p.parent) if (!p.visible) return false;
  return true;
};

// Index geometry only at build/adoption and after late models/cards arrive.
// Frame work visits this flat index, never traverses the scene or generates trees.
export function createPlantCosts(root, plan, records, tier) {
  const hand = plan.site?.planting?.length || 0, bed = records.reduce((n,r) => n+r.plants.length,0);
  let entries = [], current = {...empty(), hand, bed, placed:hand+bed}, groups = [];
  const frustum = new THREE.Frustum(), matrix = new THREE.Matrix4(), relative = new THREE.Matrix4();
  const inverse = new THREE.Matrix4(), box = new THREE.Box3(), point = new THREE.Vector3();
  const drawnMeshes = new Set(), drawnPlants = new Set();
  const updatedLods = new Set(), instanceVisibility = new WeakMap();
  function activeInstances(mesh) {
    const attr=mesh.instanceMatrix;
    let cached=instanceVisibility.get(mesh);
    if(cached?.version===attr.version&&cached.count===mesh.count)return cached.active;
    const active=new Set(),array=attr.array;
    for(let i=0;i<mesh.count;i++) {
      const a=i*16;
      if(array[a]||array[a+1]||array[a+2]||array[a+4]||array[a+5]||array[a+6]||array[a+8]||array[a+9]||array[a+10])active.add(i);
    }
    instanceVisibility.set(mesh,{version:attr.version,count:mesh.count,active});return active;
  }
  let revision = 0, cachedRevision = -1, cachedFrame;
  const cachedCamera = new THREE.Matrix4(), cachedProjection = new THREE.Matrix4(), cachedRoot = new THREE.Matrix4();
  function refresh() {
    revision++;
    entries = [];
    root.updateWorldMatrix(true, true);
    inverse.copy(root.matrixWorld).invert();
    const planting = new Map((plan.site?.planting || []).map(p => [p.id,p]));
    const bedRecords = new Map(records.map(r => [r.bed.id,r]));
    for (const object of root.children) {
      if (object.userData.handPlantCell) {
        const owned = new Map(object.userData.handPlantEntries.map(p => [p.index,
          {object, bedId:null, piece:p.p, record:null, meshes:[], spheres:[], lods:object.isLOD ? [object] : []}]));
        object.traverse(mesh => {
          if (!mesh.isInstancedMesh || !mesh.userData.plantInstances) return;
          if (!mesh.geometry.boundingSphere) mesh.geometry.computeBoundingSphere();
          if (!mesh.boundingSphere) mesh.computeBoundingSphere();
          const frame=relative.multiplyMatrices(inverse,mesh.matrixWorld).clone();
          const sphere=mesh.boundingSphere.clone().applyMatrix4(frame);
          const transform=new THREE.Matrix4();
          mesh.userData.plantInstances.forEach((owner,i) => {
            const entry=owned.get(owner.yardPlantIndex);if(!entry)return;
            mesh.getMatrixAt(i,transform);
            const bounds=mesh.geometry.boundingSphere.clone().applyMatrix4(transform.premultiply(frame));
            entry.spheres.push(bounds);
            entry.meshes.push({object:mesh,sphere,triangles:(mesh.geometry.index?.count ?? mesh.geometry.attributes.position.count)/3,
              draws:1,instanceIndex:i});
          });
        });
        for (const entry of owned.values()) {
          const bounds=new THREE.Sphere().makeEmpty();entry.spheres.forEach(s=>bounds.union(s));entry.spheres=[bounds];
          if(entry.meshes.length)entries.push(entry);
        }
        continue;
      }
      // Imported hand plants can share a furniture material batch. Ownership
      // ranges preserve their cost without splitting that existing draw call.
      const ranges = object.userData.snapRanges?.filter(r => r.kind === 'planting') || [];
      if (object.isMesh && ranges.length) {
        const ownership = new Map();
        for (const range of ranges) {
          if (!ownership.has(range.pieceId)) ownership.set(range.pieceId, []);
          ownership.get(range.pieceId).push(range);
        }
        for (const [id, owned] of ownership) {
          box.makeEmpty();
          const position = object.geometry.attributes.position;
          for (const range of owned) for (let i = range.start; i < range.start + range.count; i++)
            box.expandByPoint(point.fromBufferAttribute(position, i));
          const bounds = box.getBoundingSphere(new THREE.Sphere()).applyMatrix4(relative.multiplyMatrices(inverse,object.matrixWorld));
          entries.push({object, piece:planting.get(id), bedId:null, record:null,
            meshes:[{object, sphere:bounds, triangles:owned.reduce((n,r) => n+r.count/3,0), draws:1}], spheres:[bounds], lods:[]});
        }
        continue;
      }
      const bedId = object.userData.bedPlantsFor;
      const hand = !bedId && object.userData.kind === 'planting';
      if (!bedId && !hand) continue;
      const record = bedRecords.get(bedId);
      const plants = record?.plants.filter(p => !!p.look.asset === (object.userData.yardPart === 'furniture')) || [];
      const piece = hand && planting.get(object.userData.pieceId);
      const entry = {object, bedId, piece, record, plants, meshes:[], spheres:[], lods:[]};
      object.traverse(o => {
        if (o.isLOD) entry.lods.push(o);
        if (!o.isMesh || !o.geometry?.attributes.position) return;
        if (!o.geometry.boundingSphere) o.geometry.computeBoundingSphere();
        entry.meshes.push({object:o, sphere:o.geometry.boundingSphere.clone().applyMatrix4(relative.multiplyMatrices(inverse,o.matrixWorld)),
          triangles:(o.geometry.index?.count ?? o.geometry.attributes.position.count) / 3 * (o.isInstancedMesh ? o.count : 1),
          draws:Array.isArray(o.material) ? o.geometry.groups.length : 1});
      });
      if (!entry.meshes.length) continue;
      if (hand) {
        const bounds = new THREE.Sphere().makeEmpty();
        for (const mesh of entry.meshes) bounds.union(mesh.sphere);
        if (!bounds.isEmpty()) entry.spheres.push(bounds);
      } else for (const p of plants) {
        // Scatter dimensions are in plan feet; yard root supplies the feet scale.
        const [w,d,h] = p.size;
        entry.spheres.push(new THREE.Sphere(new THREE.Vector3(p.at[0], groundAt(plan, ...p.at) + (record.bed.elevation || 0) + BED_SLAB_TOP_FT + h/2, -p.at[1]), Math.hypot(w,d,h)/2));
      }
      entries.push(entry);
    }
    groups = entries.map(entry => {
      const {object, record, bedId, piece} = entry;
      const fraction = record ? entry.plants.filter(p => !p.pinned).length / Math.max(1,entry.plants.length) : 0;
      entry.reducibleFraction = fraction;
      return entry.cost = {id:bedId || piece?.id || object.userData.pieceId, kind:bedId ? 'beds' : 'planting',
        label:record?.bed.name || bedId || plantSpeciesMap()[piece?.species]?.name || cachedModelRecord(piece?.asset)?.name || piece?.preset || 'Plant',
        look:piece?.species || piece?.preset || piece?.asset, triangles:0, draws:0,
        placed:bedId ? entry.plants.length : 1, authoredTriangles:entry.meshes.reduce((n,m) => n+m.triangles,0),
        fill:record?.bed.plants?.fill ?? record?.mix.fill ?? 1, reducible:fraction > 0, reducibleTriangles:0};
    });
  }
  function update(camera, frame) {
    root.updateWorldMatrix(true, false);
    camera.updateMatrixWorld();
    if (frame !== undefined && frame === cachedFrame && cachedRevision === revision && cachedCamera.equals(camera.matrixWorld)
        && cachedProjection.equals(camera.projectionMatrix) && cachedRoot.equals(root.matrixWorld)) return;
    cachedFrame = frame;cachedRevision = revision;cachedCamera.copy(camera.matrixWorld);cachedProjection.copy(camera.projectionMatrix);cachedRoot.copy(root.matrixWorld);
    current = {...empty(), hand, bed, placed:hand+bed};
    drawnMeshes.clear();drawnPlants.clear();updatedLods.clear();
    frustum.setFromProjectionMatrix(matrix.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse).multiply(root.matrixWorld));
    for (const entry of entries) {
      const {object, bedId} = entry;
      entry.cost.triangles = entry.cost.draws = entry.cost.reducibleTriangles = 0;
      if (!shown(object)) continue;
      for (const lod of entry.lods) if (lod.autoUpdate && !updatedLods.has(lod)) { lod.updateWorldMatrix(true, false); lod.update(camera);updatedLods.add(lod); }
      let triangles = 0, draws = 0, costDraws = 0;
      for (const mesh of entry.meshes) if (shown(mesh.object) && frustum.intersectsSphere(mesh.sphere)) {
        const active=mesh.instanceIndex===undefined?null:activeInstances(mesh.object);
        if(active&&!active.has(mesh.instanceIndex))continue;
        triangles += mesh.triangles; draws += mesh.draws;
        costDraws += active ? mesh.draws/active.size : mesh.draws;
        if (!drawnMeshes.has(mesh.object)) { current.draws += mesh.draws; drawnMeshes.add(mesh.object); }
      }
      if (!draws) continue;
      let visible = 0;
      for (const bounds of entry.spheres) if (frustum.intersectsSphere(bounds)) visible++;
      if (!bedId && entry.piece?.id) {
        if (drawnPlants.has(entry.piece.id)) visible = 0;
        else if (visible) drawnPlants.add(entry.piece.id);
      }
      const far = (bedId || object.userData.handPlantCell) && object.isLOD ? object.levels.at(-1).object.visible : object.userData.yardPart === 'plants' && (tier === 'low' || !!bedId && tier === 'medium');
      current[far ? 'far' : 'near'] += visible;
      current.triangles += triangles;
      entry.cost.triangles = triangles; entry.cost.draws = costDraws;
      entry.cost.reducibleTriangles = triangles * entry.reducibleFraction;
    }
    current.drawnNow = current.near + current.far;
  }
  refresh();
  return {refresh, update, stats:() => ({...current}), groups:(livePlan = plan) => {
    const beds = new Map((livePlan.site?.beds || []).map(b => [b.id,b]));
    return groups.map(g => ({...g, label:g.kind === 'beds' ? beds.get(g.id)?.name || g.label : g.label}));
  }};
}
