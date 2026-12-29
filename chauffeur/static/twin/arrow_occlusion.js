import * as THREE from 'three';

// Boolean-only static-house ray test. Keep three's material sidedness and draw
// ranges, but return at the first triangle instead of collecting/sorting hits.
export function createArrowOcclusion() {
  const inverse = new THREE.Matrix4(), ray = new THREE.Ray(), sphere = new THREE.Sphere();
  const instance = new THREE.Matrix4(), instanceWorld = new THREE.Matrix4();
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), hit = new THREE.Vector3();
  function test(caster, mesh, matrixWorld) {
    const g = mesh.geometry, p = g?.attributes.position;
    if (!p || !mesh.material) return false;
    const bounds = mesh.isSkinnedMesh ? mesh : g;
    if (!bounds.boundingSphere) bounds.computeBoundingSphere();
    sphere.copy(bounds.boundingSphere).applyMatrix4(matrixWorld);
    if (!caster.ray.intersectsSphere(sphere)) return false;
    inverse.copy(matrixWorld).invert(); ray.copy(caster.ray).applyMatrix4(inverse);
    if (!bounds.boundingBox) bounds.computeBoundingBox();
    if (!ray.intersectsBox(bounds.boundingBox)) return false;
    const morphing = mesh.isSkinnedMesh || mesh.morphTargetInfluences?.some(value => value !== 0);
    const index = g.index, n = index ? index.count : p.count;
    const groups = Array.isArray(mesh.material) ? g.groups : [{start:0, count:n, materialIndex:0}];
    for (const group of groups) {
      const material = Array.isArray(mesh.material) ? mesh.material[group.materialIndex] : mesh.material;
      if (!material) continue;
      const end = Math.min(n, group.start + group.count, g.drawRange.start + g.drawRange.count);
      for (let i = Math.max(group.start, g.drawRange.start); i < end; i += 3) {
        const ia=index ? index.getX(i) : i, ib=index ? index.getX(i+1) : i+1, ic=index ? index.getX(i+2) : i+2;
        if (morphing) { mesh.getVertexPosition(ia,a); mesh.getVertexPosition(ib,b); mesh.getVertexPosition(ic,c); }
        else { a.fromBufferAttribute(p,ia); b.fromBufferAttribute(p,ib); c.fromBufferAttribute(p,ic); }
        const point = material.side === THREE.BackSide ? ray.intersectTriangle(c,b,a,true,hit)
          : ray.intersectTriangle(a,b,c,material.side !== THREE.DoubleSide,hit);
        if (!point) continue;
        hit.applyMatrix4(matrixWorld);
        const d = hit.distanceTo(caster.ray.origin);
        if (d >= caster.near && d <= caster.far) return true;
      }
    }
    return false;
  }
  return (caster, meshes) => {
    for (const mesh of meshes) {
      if (!mesh.layers.test(caster.layers)) continue;
      if (mesh.isInstancedMesh) {
        for (let i=0;i<mesh.count;i++) {
          mesh.getMatrixAt(i,instance); instanceWorld.multiplyMatrices(mesh.matrixWorld,instance);
          if (test(caster,mesh,instanceWorld)) return true;
        }
      } else if (test(caster,mesh,mesh.matrixWorld)) return true;
    }
    return false;
  };
}
