import { markLiveOverlay } from '../baked/scene_membership.js';
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { FT } from '../twin_light_math.js';
import { paletteColour, validPalette } from './light_colours.js';

import { fixturePoint, fixtureRotation, linePieces } from './fixture_geometry.js';
export { fixturePoint, fixtureRotation, facingNormal, linePieces } from './fixture_geometry.js';
const materials = new Map();
function materialFor(key, channels, vertexColors = false) {
  if (!materials.has(key)) materials.set(key, {refs: 0, material: new THREE.MeshBasicMaterial({
    color: new THREE.Color(...channels.map(v => v / 255)), toneMapped: false, side: THREE.DoubleSide, vertexColors})});
  const entry = materials.get(key); entry.refs++; return entry.material;
}

export function createFixtureGlow(scene, emitter, gain = 1) {
  if (emitter.shape === 'area' && emitter.glow_part) return {mesh:null, update() {}, stop() {}};
  let geometry;
  const sections = [];
  if (emitter.shape === 'line') {
    const radius = emitter.width_in / 24 * FT, parts = [];
    let offset = 0, previousDirection;
    for (const piece of linePieces(emitter)) {
      const points = piece.path;
      points.slice(1).forEach((end, i) => {
        const start = points[i];
        if (end.equals(start)) return;
        const direction = end.clone().sub(start).normalize();
        parts.push(new THREE.TubeGeometry(new THREE.LineCurve3(start, end), 1, radius, 8, false));
        // The joint belongs to the segment starting there, including its piece's palette colour.
        if (previousDirection && previousDirection.distanceToSquared(direction) > 1e-12)
          parts.push(new THREE.SphereGeometry(radius, 8, 4).translate(start.x, start.y, start.z));
        previousDirection = direction;
      });
      const vertexEnd = parts.reduce((sum, part) => sum + part.attributes.position.count, 0);
      sections.push({start: offset, end: vertexEnd, t: piece.t}); offset = vertexEnd;
    }
    geometry = parts.length ? mergeGeometries(parts) : new THREE.BufferGeometry();
    for (const part of parts) part.dispose();
  } else geometry = new THREE.PlaneGeometry(emitter.size_ft[0] * FT, emitter.size_ft[1] * FT);
  let bucket = '0,0,0', paletteKey = '';
  const mesh = new THREE.Mesh(geometry, materialFor(bucket, [0, 0, 0])); mesh.visible = false; mesh.userData.fixtureGlow = emitter.fixture_id;
  if (emitter.shape === 'area') { mesh.position.copy(fixturePoint(emitter.at)); mesh.quaternion.copy(fixtureRotation(emitter)); }
  scene.add(markLiveOverlay(mesh));
  function release() {
    if (!bucket) return;
    const entry = materials.get(bucket);
    if (--entry.refs === 0) { entry.material.dispose(); materials.delete(bucket); }
    bucket = null;
  }
  return {
    mesh,
    update(rgb, brightness, shown, palette) {
      mesh.visible = !!shown && brightness > 0;
      if (!mesh.visible) return;
      const multicolour = emitter.shape === 'line' && validPalette(palette) && palette.length > 1;
      const nextPalette = multicolour ? JSON.stringify(palette) : '';
      if (multicolour && nextPalette !== paletteKey) {
        if (!geometry.attributes.color) geometry.setAttribute('color',
          new THREE.Float32BufferAttribute(new Float32Array(geometry.attributes.position.count * 3), 3));
        const colors = geometry.attributes.color;
        for (const section of sections) {
          const color = new THREE.Color().setRGB(...paletteColour(palette, section.t).map(v => v / 255), THREE.SRGBColorSpace);
          for (let i = section.start; i < section.end; i++) colors.setXYZ(i, color.r, color.g, color.b);
        }
        colors.needsUpdate = true;
      }
      paletteKey = nextPalette;
      const color = new THREE.Color().setRGB(...(multicolour ? [255, 255, 255] : rgb).map(v => v / 255), THREE.SRGBColorSpace).multiplyScalar(brightness * gain);
      const channels = color.toArray().map(v => Math.round(v * 255));
      const key = (multicolour ? 'palette:' : '') + channels.join(',');
      if (key === bucket) return;
      release();
      mesh.material = materialFor(key, channels, multicolour); bucket = key;
    },
    stop() { mesh.removeFromParent(); geometry.dispose(); release(); },
  };
}
