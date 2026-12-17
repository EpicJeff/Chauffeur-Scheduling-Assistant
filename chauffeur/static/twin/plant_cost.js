import { groundAt } from './twin_ground.js';
import * as THREE from 'three';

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
  const frustum = new THREE.Frustum(), matrix = new THREE.Matrix4(), sphere = new THREE.Sphere();
  function refresh() {
    entries = [];
    root.updateWorldMatrix(true, true);
    const inverse = root.matrixWorld.clone().invert();
    for (const object of root.children) {
      // Imported hand plants can share a furniture material batch. Ownership
      // ranges preserve their cost without splitting that existing draw call.
      const ranges = object.userData.snapRanges?.filter(r => r.kind === 'planting') || [];
      if (object.isMesh && ranges.length) {
        const ids = new Set(ranges.map(r => r.pieceId));
        for (const id of ids) {
          const owned = ranges.filter(r => r.pieceId === id), box = new THREE.Box3(), point = new THREE.Vector3();
          const position = object.geometry.attributes.position;
          for (const range of owned) for (let i = range.start; i < range.start + range.count; i++)
            box.expandByPoint(point.fromBufferAttribute(position, i));
          const bounds = box.getBoundingSphere(new THREE.Sphere()).applyMatrix4(inverse.clone().multiply(object.matrixWorld));
          entries.push({object, piece:plan.site?.planting?.find(p => p.id === id), bedId:null, record:null,
            meshes:[{object, sphere:bounds, triangles:owned.reduce((n,r) => n+r.count/3,0), draws:1}], spheres:[bounds], lods:[]});
        }
        continue;
      }
      const bedId = object.userData.bedPlantsFor;
      const hand = !bedId && object.userData.kind === 'planting';
      if (!bedId && !hand) continue;
      const record = records.find(r => r.bed.id === bedId);
      const plants = record?.plants.filter(p => !!p.look.asset === (object.userData.yardPart === 'furniture')) || [];
      const piece = hand && plan.site?.planting?.find(p => p.id === object.userData.pieceId);
      const entry = {object, bedId, piece, record, meshes:[], spheres:[], lods:[]};
      object.traverse(o => {
        if (o.isLOD) entry.lods.push(o);
        if (!o.isMesh || !o.geometry?.attributes.position) return;
        if (!o.geometry.boundingSphere) o.geometry.computeBoundingSphere();
        entry.meshes.push({object:o, sphere:o.geometry.boundingSphere.clone().applyMatrix4(inverse.clone().multiply(o.matrixWorld)),
          triangles:(o.geometry.index?.count ?? o.geometry.attributes.position.count) / 3 * (o.isInstancedMesh ? o.count : 1),
          draws:Array.isArray(o.material) ? o.geometry.groups.length : 1});
      });
      if (!entry.meshes.length) continue;
      if (hand) {
        const box = new THREE.Box3().setFromObject(object);
        if (!box.isEmpty()) entry.spheres.push(box.getBoundingSphere(new THREE.Sphere()).applyMatrix4(inverse));
      } else for (const p of plants) {
        // Scatter dimensions are in plan feet; yard root supplies the feet scale.
        const [w,d,h] = p.size;
        entry.spheres.push(new THREE.Sphere(new THREE.Vector3(p.at[0], groundAt(plan, ...p.at) + (record.bed.elevation || 0) + .12 + h/2, -p.at[1]), Math.hypot(w,d,h)/2));
      }
      entries.push(entry);
    }
    groups = entries.map(entry => {
      const {object, record, bedId, piece} = entry;
      const fraction = record ? record.plants.filter(p => !p.pinned).length / Math.max(1,record.plants.length) : 0;
      entry.reducibleFraction = fraction;
      return entry.cost = {id:bedId || piece?.id || object.userData.pieceId, kind:bedId ? 'beds' : 'planting',
        label:record?.bed.name || bedId || piece?.species || piece?.preset || piece?.asset || 'Plant',
        look:piece?.species || piece?.preset || piece?.asset, triangles:0, draws:0,
        fill:record?.bed.plants?.fill ?? record?.mix.fill ?? 1, reducible:fraction > 0, reducibleTriangles:0};
    });
  }
  function update(camera) {
    current = {...empty(), hand, bed, placed:hand+bed};
    const drawnMeshes = new Set(), drawnPlants = new Set();
    root.updateWorldMatrix(true, false);
    camera.updateMatrixWorld();
    frustum.setFromProjectionMatrix(matrix.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
    for (const entry of entries) {
      const {object, bedId} = entry;
      entry.cost.triangles = entry.cost.draws = entry.cost.reducibleTriangles = 0;
      if (!shown(object)) continue;
      for (const lod of entry.lods) if (lod.autoUpdate) lod.update(camera);
      let triangles = 0, draws = 0;
      for (const mesh of entry.meshes) if (shown(mesh.object) && frustum.intersectsSphere(sphere.copy(mesh.sphere).applyMatrix4(root.matrixWorld))) {
        triangles += mesh.triangles; draws += mesh.draws;
        if (!drawnMeshes.has(mesh.object)) { current.draws += mesh.draws; drawnMeshes.add(mesh.object); }
      }
      let visible = 0;
      for (const bounds of entry.spheres) if (frustum.intersectsSphere(sphere.copy(bounds).applyMatrix4(root.matrixWorld))) visible++;
      if (!bedId && entry.piece?.id) {
        if (drawnPlants.has(entry.piece.id)) visible = 0;
        else if (visible) drawnPlants.add(entry.piece.id);
      }
      const far = object.isLOD ? object.levels.at(-1).object.visible : object.userData.yardPart === 'plants' && (tier === 'low' || !!bedId && tier === 'medium');
      current[far ? 'far' : 'near'] += visible;
      current.triangles += triangles;
      entry.cost.triangles = triangles; entry.cost.draws = draws;
      entry.cost.reducibleTriangles = triangles * entry.reducibleFraction;
    }
    current.drawnNow = current.near + current.far;
  }
  refresh();
  return {refresh, update, stats:() => ({...current}), groups:() => groups.filter(g => g.draws > 0).map(g => ({...g}))};
}
