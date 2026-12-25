import * as THREE from 'three';

export function plantCardPlane(width, height, angle) {
  const geometry = new THREE.PlaneGeometry(width, height).translate(0, height / 2, 0).rotateY(angle);
  const normals = [];
  const outward = .5;
  const up = Math.sqrt(1 - outward * outward);
  for (let i = 0; i < geometry.attributes.uv.count; i++) {
    const edge = geometry.attributes.uv.getX(i) === 0 ? -outward : outward;
    normals.push(edge * Math.cos(angle), up, -edge * Math.sin(angle));
  }
  // Keep the geometric normal for shadow bias and ray hits.
  geometry.setAttribute('plantCardNormal', new THREE.Float32BufferAttribute(normals, 3));
  return geometry;
}
