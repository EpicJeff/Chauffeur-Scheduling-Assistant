import * as THREE from '../../vendor/three-r187/three.module.js';
import { buildAtlas } from './atlas.js';
import { geometryFrom, covered, packAtlas, buffers } from './atlas_transport.js';
import { setPlantSpecies } from '../plant_species.js';
import { setPlantMixes } from '../plant_mixes.js';

self.onmessage = event => {
  try {
    setPlantSpecies(event.data.plantSpecies || {});
    setPlantMixes(event.data.plantMixes || {});
    const { meshes, plan, layout, generator } = event.data, root = new THREE.Group();
    for (const m of meshes) {
      const mesh = new THREE.Mesh(geometryFrom(m.geometry), new THREE.MeshStandardMaterial({ name: m.name }));
      mesh.matrixAutoUpdate = false; mesh.matrix.fromArray(m.matrix);
      mesh.userData = { merged: true, buildingId: m.buildingId, atlasPart: m.atlasPart }; root.add(mesh);
    }
    const atlas = buildAtlas(root, plan, {...layout, generator}), data = packAtlas(atlas, covered(root));
    self.postMessage(data, buffers(data));
  } catch (error) { self.postMessage({ error: error.message || String(error) }); }
};
