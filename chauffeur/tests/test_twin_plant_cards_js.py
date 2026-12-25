"""Real plant card scene, viewing, and r187 program-key census under Node."""
import sys
from pathlib import Path

from test_twin_seasons_js import CENSUS_PREFIX
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
LOAD_TEXTURES = r"""
globalThis.fetch = async () => new Response('{}', {status:404});
THREE.TextureLoader.prototype.load = function(url, done) {
  const texture = new THREE.Texture({width:16, height:16});
  queueMicrotask(() => done?.(texture));
  return texture;
};
"""
DRIVER = CENSUS_PREFIX.replace(
    "const THREE=await import('three');", "const THREE=await import('three');\n" + LOAD_TEXTURES, 1
) + r"""
const {buildYard} = await import(file('static/twin/twin_yard.js'));
const {setPlantMixes} = await import(file('static/twin/plant_mixes.js'));
const {setPlantSpecies} = await import(file('static/twin/plant_species.js'));
const {installSeasons} = await import(file('static/twin/sky/seasons.js'));
const {disposeObject} = await import(file('static/twin/twin_library.js'));
const {handPlantHit} = await import(file('static/twin/hand_plant_scene.js'));
const {createSeasonTouches} = await import(file('static/twin/sky/season_touches.js'));
const ft = .3048, kit = {materials:{}};
const meshes = root => { const out = []; root.traverse(o => { if(o.isMesh) out.push(o); }); return out; };
const cells = root => root.children.filter(o => o.userData.handPlantCell);
const release = (root, keep = new Set()) => {
  disposeObject(root, {keepMaterials:keep, skipMaterials:root.userData.releasePlants(keep)});
};
const build = async (plan, tier, options = {}) => (await buildYard(plan, kit, tier, {
  viewing:true, renderer:new Renderer(), canPrebake:() => false, ...options,
})).group;
setPlantMixes(input.mixes);
setPlantSpecies(Object.fromEntries(input.species.map(species => [species.id, species])));
for (const [name, plan] of Object.entries(input.demos)) {
  for (const viewing of name === 'plant-cost' ? [true, false] : [true]) {
    const root = await build(plan, 'low', {viewing});
    const camera = new THREE.OrthographicCamera(-2000, 2000, 2000, -2000, 1, 6000);
    camera.position.set(0, 2000, 0); camera.up.set(0, 0, -1); camera.lookAt(0, 0, 0);
    root.userData.plantCosts.update(camera);
    const stats = root.userData.plantCosts.stats();
    assert.ok(stats.draws > 0 && stats.drawnNow > 0);
    console.log('LOW_DRAWS ' + JSON.stringify({name, viewing, draws:stats.draws, plants:stats.drawnNow,
      triangles:stats.triangles, cells:cells(root).length}));
    release(root);
  }
}

const plan = input.focus;
for (const tier of ['low', 'medium', 'high', 'max']) {
  const scene = new THREE.Scene(), model = buildTwin(plan, kit, tier, {viewing:true});
  await model.ready;
  const root = await build(plan, tier);
  model.groups.site.add(root); scene.add(model.root);
  await Promise.all(root.children.map(o => o.userData.ensureBedPlantCards?.()));
  const camera = new THREE.PerspectiveCamera(38), target = new THREE.Vector3(15, 1, -10).multiplyScalar(ft);
  camera.position.set(75, 4, -10).multiplyScalar(ft);
  camera.lookAt(target); camera.updateMatrixWorld(true);
  const renderer = new Renderer();
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.shadowMap.enabled = tier !== 'low';
  renderer.shadowMap.type = THREE.PCFShadowMap;
  const view = {plan, scene, camera, controls:{target}, renderer3:renderer, roomLights:[]};
  const viewing = createViewing(view, model, () => 0, () => {}, {explicit:true});
  const seasons = installSeasons(scene);
  seasons.prepare();
  const cache = programs(renderer), lights = makeLights();
  lights.hemi = [{}]; lights.directional = [{}];
  if (renderer.shadowMap.enabled) lights.directionalShadowMap = [{}];
  const cards = meshes(root).filter(o => o.material.name.startsWith('plant card:'));
  const keys = new Set(cards.map(o => programSource(renderer, cache, scene, o, lights).key));
  console.log('CARD_PROGRAMS ' + JSON.stringify({tier, colour:keys.size}));
  if (!input.baseline) {
    assert.equal(keys.size, tier === 'low' ? 3 : 2, 'card looks share colour programs within each draw type');
    assert.ok(cards.some(o => o.isInstancedMesh) && cards.some(o => !o.isInstancedMesh));
    for (const card of cards) {
      const source = programSource(renderer, cache, scene, card, lights);
      assert.ok(source.shader.vertexShader.includes('plantCardNormal'));
      assert.ok(source.shader.fragmentShader.includes('normal = normalize(vPlantCardNormal)'));
      assert.ok(source.shader.fragmentShader.includes('plantCardCoverage'));
      const attribute = card.geometry.attributes.plantCardNormal;
      assert.equal(attribute.count, card.geometry.attributes.position.count);
      scene.updateMatrixWorld(true);
      const transform = card.matrixWorld.clone();
      if (card.isInstancedMesh) {
        const instance = new THREE.Matrix4(); card.getMatrixAt(0, instance); transform.multiply(instance);
      }
      const normalMatrix = new THREE.Matrix3().getNormalMatrix(transform);
      for (let i = 0; i < attribute.count; i++) {
        const normal = new THREE.Vector3().fromBufferAttribute(attribute, i);
        assert.ok(Math.abs(normal.length() - 1) < 1e-6);
        normal.applyNormalMatrix(normalMatrix);
        assert.ok(Math.abs(normal.length() - 1) < 1e-6 && normal.y > 0);
      }
      const shadow = card.customDepthMaterial;
      if (card.material.userData.seasonFoliage === 'card') {
        assert.ok(shadow);
        const shader = {...THREE.ShaderLib.depth, uniforms:{}};
        shadow.onBeforeCompile(shader, renderer);
        assert.ok(shader.fragmentShader.includes('diffuseColor.a < 0.20'));
        assert.ok(!shader.fragmentShader.includes('plantCardCoverage'));
      } else assert.equal(shadow, undefined);
    }
    const bed = root.children.find(o => o.userData.bedPlantsFor === 'short-bed');
    assert.equal(bed.userData.viewingTree, true);
    viewing.select('focus:floor'); viewing.update(0); viewing.update(1000);
    assert.equal(bed.visible, false, 'even a short bed can hide itself on a low line of sight');
    if (tier === 'low') {
      const byPlant = id => cells(root).find(o => o.userData.handPlantEntries.some(p => p.id === id));
      const blocking = byPlant('blocker'), distant = byPlant('other'), short = byPlant('bush');
      assert.equal(cells(root).length, 3);
      assert.equal(byPlant('scaled-bush'), short, 'scaled plant is exactly six feet');
      assert.equal(blocking.visible, false);
      assert.equal(distant.visible, true);
      assert.equal(short.visible, true);
      assert.equal(root.userData.plantCosts.stats().hand, 4);
      for (const batch of cells(root)) {
        for (const mesh of meshes(batch)) for (let i = 0; i < mesh.count; i++) {
          const instance = new THREE.Matrix4(); mesh.getMatrixAt(i, instance);
          instance.premultiply(mesh.matrixWorld);
          const point = new THREE.Vector3(0, .5, 0).applyMatrix4(instance);
          const direction = new THREE.Vector3(0, 0, -1).transformDirection(instance);
          const ray = new THREE.Raycaster(point.clone().addScaledVector(direction, -1), direction);
          const hit = handPlantHit(ray.intersectObject(mesh, false).find(hit => hit.instanceId === i));
          assert.equal(hit.object.userData.pieceId, plan.site.planting[hit.object.userData.yardPlantIndex].id);
        }
        for (const {carrier} of batch.userData.handPlantEntries) {
          assert.ok(carrier.userData.plantRenderCell === batch);
          if (carrier.userData.seasonKind === 'deciduous') assert.ok(carrier.seasonLeaves?.count > 0);
        }
      }
      const touches = createSeasonTouches(scene, {tier, random:() => .417});
      touches.setPlan(plan);
      const overhead = new THREE.OrthographicCamera(-40, 40, 40, -40, 1, 100);
      overhead.position.set(5, 40, 0); overhead.up.set(0, 0, -1); overhead.lookAt(5, 0, 0);
      const options = {plants:root, extent:100, target, lawn:false};
      const autumn = {presence:.5, autumn:1};
      const update = now => touches.update(now, autumn, {temperatureC:15}, overhead, options);
      update(0);
      assert.ok(touches.info().sources.some(({object}) => object.userData.pieceId === 'scaled-bush'));
      assert.ok(!touches.info().sources.some(({object}) => object.userData.pieceId === 'blocker'));
      viewing.select('ext'); viewing.update(2000); viewing.update(3000);
      for (let time = 1; time <= 12; time++) update(time);
      assert.ok(touches.info().sources.some(({object}) => object.userData.pieceId === 'blocker'));
      assert.ok(touches.info().falling.length > 0);
      touches.dispose();

      viewing.dispose();
      const moved = structuredClone(plan);
      moved.site.planting.find(o => o.id === 'blocker').at = [95, 10];
      const carrier = blocking.userData.handPlantEntries[0].carrier;
      const oldCell = carrier.userData.plantRenderCell, oldDraw = meshes(oldCell)[0];
      let retired = 0, textureDisposals = 0;
      oldDraw.geometry.addEventListener('dispose', () => retired++);
      oldDraw.material.map.addEventListener('dispose', () => textureDisposals++);
      const next = await build(moved, tier, {previous:root});
      assert.ok(carrier.userData.plantRenderCell === oldCell);
      next.userData.adoptParts();
      assert.ok(carrier.parent === next);
      assert.equal(carrier.userData.plantRenderCell.userData.handPlantCell, '2,0');
      assert.ok(meshes(carrier.userData.plantRenderCell)[0].material.map === oldDraw.material.map);
      release(root, new Set(next.userData.materials.values()));
      assert.equal(retired, 1);
      assert.equal(textureDisposals, 0);
      release(next);
      assert.equal(textureDisposals, 1);
      root.removeFromParent(); disposeObject(model.root);
      continue;
    }
  }
  viewing.dispose(); release(root); root.removeFromParent(); disposeObject(model.root);
}
process.exit(0);
"""


def main():
    sys.path.insert(0, str(ROOT))
    from tools.demo_capture import isolated_data
    from tools import demo_seed
    from services.twin_model_bridge import flatten

    with isolated_data():
        from services import twin_plant_mixes, twin_plants, twin_store

        twin_store.push_round(demo_seed.demo_plan(), 'build')
        demo_seed.seed_plant_costs()
        cost = flatten(twin_store.published_model())
        mixes = twin_plant_mixes.catalogue()['mixes']
        species = twin_plants.catalogue()['species']

    kitchen = flatten(demo_seed.kitchen_demo_model())
    kitchen['site']['planting'] = [
        dict(id=f'tree-{i}', at=at, height=height, seed=i, preset=preset)
        for i, (at, height, preset) in enumerate(zip(
            [(48, -22), (-22, -30), (-20, 30), (60, 40), (18, 44), (52, 8)],
            [20, 22, 24, 27, 30, 32], ['Oak Medium', 'Pine Small'] * 3))
    ] + [dict(id=f'bush-{i}', at=at, height=3, seed=i, preset='Bush 1')
         for i, at in enumerate([(26, -5), (30, -5), (34, -5), (3, -5)])]
    outline = [[0, 0], [30, 0], [30, 20], [0, 20]]
    focus = dict(buildings=[dict(id='focus', position=[0, 0], levels=[
        dict(id='floor', outline=outline, elevation=0, ceiling=10)], walls=[], openings=[], rooms=[])],
        site=dict(planting=[
            dict(id='blocker', preset='Oak Medium', at=[55, 10], height=25, seed=1, scale_axes=[1.2, 1, .8]),
            dict(id='other', preset='Pine Small', at=[-20, 10], height=20, seed=2),
            dict(id='bush', preset='Bush 1', at=[55, 10], height=3, seed=3),
            dict(id='scaled-bush', preset='Bush 1', at=[-20, -15], height=3, seed=3, scale=2)],
            beds=[dict(id='short-bed', polygon=[[37, 6], [45, 6], [45, 14], [37, 14]],
                       elevation=0, height=.5, plants=dict(mix=mixes[0]['id'], seed=1))]))
    code, output = run_node(DRIVER, dict(root=str(ROOT), baseline='--baseline' in sys.argv,
        demos={'plant-cost':cost, 'kitchen-yard':kitchen}, mixes=mixes, species=species, focus=focus),
        timeout=180)
    print(output.strip())
    return int(code != 0)


if __name__ == '__main__':
    sys.exit(main())
