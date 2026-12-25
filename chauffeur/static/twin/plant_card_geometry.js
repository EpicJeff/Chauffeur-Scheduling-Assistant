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
  // Columns of the crown frame: this quad's half-width, the crossed quad's
  // half-width, and half the height. UV locates each vertex within the frame.
  const x = width / 2 * Math.cos(angle), z = -width / 2 * Math.sin(angle);
  const frame = [x, 0, z, z, 0, -x, 0, height / 2, 0];
  const crown = new Float32Array(geometry.attributes.position.count * frame.length);
  for (let i = 0; i < crown.length; i += frame.length) crown.set(frame, i);
  geometry.setAttribute('plantCardCrown', new THREE.BufferAttribute(crown, 9));
  return geometry;
}

export function transformPlantCardCrown(attribute, matrix) {
  const linear = new THREE.Matrix3().setFromMatrix4(matrix);
  const axis = new THREE.Vector3();
  for (let i = 0; i < attribute.array.length; i += 3) {
    axis.fromArray(attribute.array, i).applyMatrix3(linear).toArray(attribute.array, i);
  }
}
