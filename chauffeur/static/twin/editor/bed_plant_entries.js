import { BED_SLAB_TOP_FT } from '../yard_surface_constants.js';
import { bedPlantRecords } from '../bed_plants.js';
import { groundAt } from '../twin_ground.js';
import { bedPlantMetric, rememberBedPlantMetric, bedPlantMaterialKey } from '../bed_plant_metrics.js';

// Measure each of the scene's three High variants once, rather than generating
// a new tree for every placement. Measurements own no rendering resources.
const measurements = new Map();
async function measure(look, seed, kit) {
  const sceneMetric = !look.asset && bedPlantMetric(look, seed);
  if (sceneMetric) return sceneMetric;
  const { modelAssetKey } = await import('../twin_library.js');
  const key = JSON.stringify([look, look.asset ? null : seed, look.asset ? modelAssetKey(look.asset, kit) : null]);
  if (measurements.has(key)) return measurements.get(key);
  const pending = (async () => {
    const THREE = await import('three');
    const { presetTree } = await import('../twin_yard.js');
    const { loadModel, disposeObject } = await import('../twin_library.js');
    let source;
    if (look.asset) {
      source = await new Promise((resolve, reject) => {
        let finished = false;
        const timer = setTimeout(() => { finished = true; reject(new Error('The plant model took too long to load. Try again.')); }, 30000);
        const done = model => {
          if (!model) return;
          if (finished) { disposeObject(model); return; }
          finished = true; clearTimeout(timer); resolve(model);
        };
        const fail = error => { if (!finished) { finished = true; clearTimeout(timer); reject(error || new Error('The plant model could not load. Choose another plant or try again.')); } };
        loadModel(look.asset, kit, done, {tier:'high', editor:true, onFailure:() => fail()}).then(done).catch(fail);
      });
    } else source = presetTree(look.preset, seed, look.options, look.season);
    try {
      source.updateMatrixWorld(true);
      const { cloneBedAsset } = await import('../bed_plant_scene.js');
      const measured = look.asset ? cloneBedAsset(source, 'high') : source;
      measured.updateMatrixWorld(true);
      const bounds = new THREE.Box3().setFromObject(measured), size = bounds.getSize(new THREE.Vector3()), centre = bounds.getCenter(new THREE.Vector3());
      let triangles = 0, draws = 0;
      const materialIds = new Set();
      const high = measured;
      high.traverse(o => { if (o.isMesh) { triangles += (o.geometry.index?.count || o.geometry.attributes.position?.count || 0) / 3; draws += Array.isArray(o.material) ? o.geometry.groups.length : 1; for (const material of [o.material].flat()) materialIds.add(bedPlantMaterialKey(material, look)); } });
      const metric = {size:[size.x, size.y, size.z], centre:[centre.x, bounds.min.y, centre.z], triangles, draws, materials:[...materialIds]};
      return look.asset ? metric : rememberBedPlantMetric(look, seed, metric);
    } finally {
      if (look.asset) disposeObject(source);
      else { // EZ-Tree textures are module-owned, as in the yard renderer.
        const materials = new Set(); source.traverse(o => { for (const m of [o.material].flat().filter(Boolean)) materials.add(m); });
        disposeObject(source, {keepMaterials:materials}); materials.forEach(m => m.dispose());
      }
    }
  })();
  measurements.set(key, pending);
  pending.catch(() => measurements.delete(key));
  return pending;
}

async function plantToEntry(plan, bed, record, plant, kit, measurePlant) {
  const seed = plant.look.asset ? plant.seed : 1000 + plant.seed % 3;
  const metric = await measurePlant(plant.look, seed, kit), [w, d, h] = plant.size;
  const [x, y, z] = metric.size.map(n => Math.max(.01, n));
  const factors = [w / x, h / y, d / z], angle = plant.rotation * Math.PI / 180;
  const [cx, , cz] = metric.centre;
  const dx = cx * factors[0], dz = cz * factors[2];
  const at = [plant.at[0] - dx * Math.cos(angle) - dz * Math.sin(angle), plant.at[1] - dx * Math.sin(angle) + dz * Math.cos(angle)];
  const ref = record.mix.rows.find(r => r.id === plant.row).plant;
  // Hand trees normalize by height and add a seeded yaw. Express the
  // scatter's dimensions in their existing axes, and cancel that extra yaw.
  const imported = !!ref.asset, unit = imported ? 1 / .3048 : h / y;
  return {
    entry: {asset:ref.asset || ref.species || ref.preset, at,
      ...(imported ? {} : {height:h}), scale_axes:factors.map(n => n / unit),
      rotation:((plant.rotation - (imported ? 0 : seed * 2.39996 * 180 / Math.PI)) % 360 + 360) % 360,
      seed, elevation:(bed.elevation || 0) + BED_SLAB_TOP_FT - (imported ? metric.centre[1] * factors[1] : 0)
        + groundAt(plan, ...plant.at) - groundAt(plan, ...at)},
    metric,
  };
}

export async function editableBedPlant(plan, bed, plantKey, mixes, kit = {}, measurePlant = measure) {
  const record = bedPlantRecords(plan, mixes).find(r => r.bed.id === bed.id);
  if (!record) throw new Error('Choose a mix for this bed first.');
  const plant = record.plants.find(p => p.key === plantKey);
  if (!plant) throw new Error('That plant is no longer in the bed.');
  const { entry } = await plantToEntry(plan, bed, record, plant, kit, measurePlant);
  return { entry, plant };
}

export async function editableBedPlants(plan, bed, mixes, kit = {}, measurePlant = measure) {
  const record = bedPlantRecords(plan, mixes).find(r => r.bed.id === bed.id);
  if (!record) throw new Error('Choose a mix for this bed first.');
  let triangles = 0, draws = 0;
  const materials = new Set();
  const entries = [];
  for (const plant of record.plants) {
    const { entry, metric } = await plantToEntry(plan, bed, record, plant, kit, measurePlant);
    entries.push(entry);
    triangles += metric.triangles;
    draws += metric.draws || 0;
    for (const material of metric.materials || []) materials.add(material);
  }
  return {entries, count:entries.length, triangles, draws, bedDraws:materials.size, truncated:record.truncated};
}
