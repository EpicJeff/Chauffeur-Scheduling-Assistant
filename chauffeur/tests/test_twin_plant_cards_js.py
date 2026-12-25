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
const {installPlantWind} = await import(file('static/twin/sky/wind.js'));
const {installSeasons} = await import(file('static/twin/sky/seasons.js'));
const {disposeObject} = await import(file('static/twin/twin_library.js'));
const {handCardGeometry, handPlantHit} = await import(file('static/twin/hand_plant_scene.js'));
const {plantCardPlane} = await import(file('static/twin/plant_card_geometry.js'));
const {mergeStatic} = await import(file('static/twin/twin_generator.js'));
const {createSeasonTouches} = await import(file('static/twin/sky/season_touches.js'));
const {createHash} = await import('node:crypto');
const ft = .3048, kit = {materials:{}};
const meshes = root => { const out = []; root.traverse(o => { if(o.isMesh) out.push(o); }); return out; };
const cells = root => root.children.filter(o => o.userData.handPlantCell);
const release = (root, keep = new Set()) => {
  disposeObject(root, {keepMaterials:keep, skipMaterials:root.userData.releasePlants(keep)});
};
const build = async (plan, tier, options = {}) => (await buildYard(plan, kit, tier, {
  viewing:true, renderer:new Renderer(), canPrebake:() => false, ...options,
})).group;
const keyDigest = keys => createHash('sha256').update(JSON.stringify([...new Set(keys)].sort())).digest('hex');
const occurrences = (source, anchor) => source.split(anchor).length - 1;
const xyz = (x,y,z) => new THREE.Vector3(x,y,z);
function crownBounds(geometry, first, count, transform) {
  const position = geometry.attributes.position;
  const points = Array.from({length:count}, (_,i) =>
    new THREE.Vector3().fromBufferAttribute(position, first+i).applyMatrix4(transform));
  const box = new THREE.Box3().setFromPoints(points);
  const centre = box.getCenter(new THREE.Vector3());
  const radius = Math.max(...points.map(p => Math.hypot(p.x-centre.x, p.z-centre.z)));
  return {centre, radius, top:box.max.y};
}
function checkCrown(geometry, first, count, transform, bounds, directions, exit, wall) {
  const {position, plantCardCrown, uv} = geometry.attributes;
  assert.equal(plantCardCrown?.itemSize, 9, 'each card vertex carries its crown axes');
  const linear = new THREE.Matrix3().setFromMatrix4(transform);
  const horizontal = v => new THREE.Vector2(v.x,v.z);
  const {centre,radius,top} = bounds;
  const offsets = new Map();
  for (let i=first; i<first+count; i++) {
    const axes = [0,3,6].map(k => new THREE.Vector3()
      .fromArray(plantCardCrown.array, i*9+k).applyMatrix3(linear));
    const [edge, cross, up] = axes;
    const radial = edge.clone().multiplyScalar(2*uv.getX(i)-1).addScaledVector(up, 2*uv.getY(i)-1);
    const extent = axis => Math.max(horizontal(up.clone().add(axis)).lengthSq(),
      horizontal(up.clone().sub(axis)).lengthSq());
    const radiusSquared = Math.max(extent(edge), extent(cross));
    const halfHeight = Math.abs(up.y) + Math.max(Math.abs(edge.y), Math.abs(cross.y));
    const point = new THREE.Vector3().fromBufferAttribute(position,i).applyMatrix4(transform);
    assert.ok(point.clone().sub(radial).distanceTo(centre)<1e-5, 'axes find this crown centre after the transforms');
    assert.ok(Math.abs(Math.sqrt(radiusSquared)-radius)<1e-5 && Math.abs(centre.y+halfHeight-top)<1e-5);
    offsets.set(i, directions.map(sun => exit(horizontal(radial),radiusSquared,radial.y,halfHeight,horizontal(sun),sun.y)));
  }
  const bottom = 2 * centre.y - top;
  const inside = p => p.y>=bottom-1e-6 && p.y<=top+1e-6 &&
    Math.hypot(p.x-centre.x,p.z-centre.z)<=radius+1e-6;
  const index = geometry.index;
  for (let i=0; i<(index?.count ?? position.count); i+=3) {
    const indices = [0,1,2].map(j => index ? index.getX(i+j) : i+j);
    if (!indices.every(j => offsets.has(j))) continue;
    for (let a=0; a<=8; a++) for (let b=0; b<=8-a; b++) {
      const weights = [a/8,b/8,(8-a-b)/8];
      const point = indices.reduce((p,j,k) => p.addScaledVector(
        xyz(0,0,0).fromBufferAttribute(position,j).applyMatrix4(transform),weights[k]),xyz(0,0,0));
      for (const [k,sun] of directions.entries()) {
        const t = indices.reduce((sum,j,n) => sum + weights[n] * offsets.get(j)[k],0);
        const start = point.clone().addScaledVector(sun,t);
        assert.ok(t>=0 && !inside(start), 'interpolated shadow lookup leaves the world crown throughout each quad');
        if (wall) {
          assert.ok(new THREE.Ray(start,sun).intersectBox(wall,xyz(0,0,0)),
            'the wall still occludes the displaced receiver');
        }
      }
    }
  }
}
function checkCardShadowGeometry(glsl) {
  // Run the shader's scalar exit function in Node with the world-space axes
  // from real card geometry. Compare the resulting points to independent bounds.
  const body = glsl.match(/float plantCardExitDistance\([\s\S]*?\)\s*\{([\s\S]*?)\n\}/)?.[1];
  assert.ok(body, 'assembled shader has the exit calculation');
  const exit = new Function('p','radiusSquared','y','halfHeight','d','dy','dot','sqrt','max','min','abs','sign',
    body.replace(/\bfloat\b/g,'let'));
  const distance = (...args) => exit(...args,(a,b)=>a.dot(b),Math.sqrt,Math.max,Math.min,Math.abs,Math.sign);
  const directions = [10,45,80].flatMap(height => [0,37,91,163,270].map(azimuth => {
    const a = THREE.MathUtils.degToRad(azimuth), h = THREE.MathUtils.degToRad(height);
    return xyz(Math.cos(h)*Math.cos(a),Math.sin(h),Math.cos(h)*Math.sin(a));
  }));
  directions.push(xyz(0,1,0),xyz(1,0,0));
  const card = new THREE.InstancedMesh(handCardGeometry(.72),new THREE.MeshStandardMaterial(),1);
  card.position.set(7,2,-9); card.scale.set(.3048,.45,.38); card.rotation.set(.05,.48,-.03);
  card.setMatrixAt(0,new THREE.Matrix4().compose(xyz(3,2,4),
    new THREE.Quaternion().setFromEuler(new THREE.Euler(.08,-.65,.12)),xyz(13,27,16)));
  card.updateMatrixWorld(true);
  const world = new THREE.Matrix4();
  card.getMatrixAt(0,world); world.premultiply(card.matrixWorld);
  checkCrown(card.geometry,0,8,world,crownBounds(card.geometry,0,8,world),directions,distance);

  const group = new THREE.Group(), material = new THREE.MeshStandardMaterial();
  group.scale.setScalar(ft);
  const bed = new THREE.Group(); group.add(bed);
  const bounds = [];
  for (const [x, width, height, scale, rotation] of [[0,2,3,xyz(1,1,1),.0],[10,4,6,xyz(-1.2,.9,1.5),.61]]) {
    const shrub = new THREE.Group(); bed.add(shrub);
    shrub.position.x=x; shrub.scale.copy(scale); shrub.rotation.y=rotation;
    // The real bed builder authors the dimensions before merging.
    const crossed = handCardGeometry(width / height).scale(height,height,height);
    shrub.updateWorldMatrix(true,false);
    bounds.push(crownBounds(crossed,0,8,shrub.matrixWorld));
    crossed.dispose();
    for (const angle of [0,Math.PI/2]) shrub.add(new THREE.Mesh(plantCardPlane(width,height,angle),material));
  }
  mergeStatic(bed);
  group.updateMatrixWorld(true);
  const merged = meshes(bed);
  assert.equal(merged.length,1);
  for (let i=0; i<bounds.length; i++) {
    checkCrown(merged[0].geometry,i*12,12,merged[0].matrixWorld,bounds[i],directions,distance);
  }
  const wall = new THREE.Box3(xyz(3*ft,0,-3*ft),xyz(3.25*ft,9*ft,3*ft));
  checkCrown(merged[0].geometry,0,12,merged[0].matrixWorld,bounds[0],[xyz(1,1,0).normalize()],distance,wall);
  const centre = new THREE.Vector2();
  assert.equal(distance(centre,4,0,3,new THREE.Vector2(1,0),0),2.05);
  assert.equal(distance(centre,4,0,3,centre,-1),3.05);
  assert.equal(distance(centre,4,0,3,centre,0),.05);
}
function checkMipAlpha(glsl) {
  const gain = glsl.match(/const float PLANT_ALPHA_MIP_GAIN = ([\d.]+);/)?.[1];
  assert.equal(Number(gain),.18);
  const body = glsl.match(/float plantMipAlpha\(float alpha, float lod\) \{([\s\S]*?)\n\}/)?.[1];
  assert.ok(body);
  const alpha = new Function('alpha','lod','min','max','PLANT_ALPHA_MIP_GAIN',body);
  const sample = (coverage,lod) => alpha(coverage,lod,Math.min,Math.max,Number(gain));
  assert.equal(sample(.4,0),.4);
  assert.equal(sample(.4,-1),.4);
  assert.ok(Math.abs(sample(.4,1)-.472)<1e-9);
  assert.equal(sample(.6,4),1);
  assert.equal(sample(0,8),0);
}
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
  installPlantWind(scene,{tier}).prepare();
  seasons.prepare();
  const cache = programs(renderer), lights = makeLights();
  lights.hemi = [{}]; lights.directional = [{}];
  if (renderer.shadowMap.enabled) lights.directionalShadowMap = [{}];
  const cards = meshes(root).filter(o => o.material.name.startsWith('plant card:'));
  const keys = new Set(cards.map(o => programSource(renderer, cache, scene, o, lights).key));
  const plantMeshes = meshes(root).filter(o => o.material.userData.plantWind);
  const meshSources = plantMeshes.map(o => programSource(renderer, cache, scene, o, lights));
  const meshKeys = new Set(meshSources.map(source => source.key));
  console.log('MESH_PLANT_PROGRAMS ' + JSON.stringify({tier, colour:meshKeys.size}));
  const shadowKeys = ['customDepthMaterial','customDistanceMaterial'].map(type => keyDigest(
    cards.filter(card => card[type]).map(card =>
      cache.getProgramCacheKey(cache.getParameters(card[type], makeLights(), [], scene, card, [])))));
  console.log('CARD_PROGRAMS ' + JSON.stringify({tier, colour:keys.size, colourKeys:keyDigest(keys), shadowKeys}));
  if (!input.baseline) {
    assert.equal(meshKeys.size,{low:0,medium:3,high:5,max:5}[tier], 'mesh plants retain program sharing');
    assert.equal(keys.size, tier === 'low' ? 3 : 2, 'card looks share colour programs within each draw type');
    assert.equal(keyDigest(keys), tier === 'low'
      ? 'a76e7a4f8e7b1f79c9bd31428bcc4e3b657d9f2c2ae7e10b6adda79e4ab5160e'
      : '7ce9f7f91bf55555bcbb3ed4cf1beecc8193e38fe18548f9e681cec755dc0371');
    assert.deepEqual(shadowKeys, [
      '2b28127c21262901177fc6ffaee6cc824de4f47bf02c0c0de8caf33a91687fab',
      '36b2a3b26c46deb73a0369dd7cb7916ddb564eb1a4c55598345ff09111ad8d09',
    ]);
    assert.ok(cards.some(o => o.isInstancedMesh) && cards.some(o => !o.isInstancedMesh));
    const shadows = makeLights();
    shadows.directional = [{}]; shadows.point = [{}]; shadows.spot = [{}];
    shadows.directionalShadowMap = [{}]; shadows.pointShadowMap = [{}]; shadows.spotShadowMap = [{}];
    const hand = cards.find(card => card.isInstancedMesh);
    const allLights = programSource(renderer,cache,scene,hand,tier === 'low' ? lights : shadows);
    const activeVertex = preprocess(allLights[1]);
    const activeFragment = preprocess(allLights[2]);
    checkMipAlpha(activeFragment);
    assert.match(activeFragment,/const float PLANT_CARD_LEAF_SUN = 0\.55;/);
    assert.match(activeFragment,/const float PLANT_CARD_BARE_SUN = 0\.8;/);
    assert.equal(occurrences(activeFragment,'directLight.color *= seasonCardBare ?'),1);
    assert.match(activeFragment,/getDirectionalLightInfo\( directionalLight, directLight \);\s*directLight.color \*= seasonCardBare \? PLANT_CARD_BARE_SUN : PLANT_CARD_LEAF_SUN;/);
    if (tier === 'low') {
      assert.equal(occurrences(activeVertex,'plantCardExitDistance'),0);
      assert.ok(!activeVertex.includes('plantCardCrown'));
    } else {
      assert.equal(occurrences(activeVertex,'plantCardExitDistance('),2, 'one definition, one directional call');
      assert.ok(activeVertex.includes('mat3(instanceMatrix) * cardWorldFrame'));
      assert.match(activeVertex,/vDirectionalShadowCoord\[ 0 \] = directionalShadowMatrix\[ 0 \] \* vec4\( worldPosition.xyz \+ cardSunDirection \* cardExit, 1.0 \);/);
      const stock = THREE.ShaderChunk.shadowmap_vertex;
      const local = stock.indexOf('#if NUM_POINT_LIGHT_SHADOWS > 0');
      assert.ok(local >= 0 && allLights.shader.vertexShader.includes(stock.slice(local)),
        'point and spot shadow coordinate blocks match r187');
      if (tier === 'medium') {
        checkCardShadowGeometry(activeVertex);
        shadows.directional = [{},{}];
        shadows.directionalShadowMap = [{},{}];
        const twoShadows = programSource(renderer,cache,scene,hand,shadows)[1];
        assert.ok(!twoShadows.includes('#pragma unroll_loop_'), 'Three unrolls the full loops with inner braces');
        const blocks = [...preprocess(twoShadows).matchAll(/\{\s*vec3 cardSunDirection = directionalLights\[ (\d) \][^{}]+?vDirectionalShadowCoord\[ (\d) \][^{}]+?;\s*\}/g)];
        assert.deepEqual(blocks.map(match => match.slice(1)), [['0','0'],['1','1']],
          'each directional shadow coordinate declares its locals in its own block');
        shadows.directionalShadowMap = [];
        const localOnly = preprocess(programSource(renderer,cache,scene,hand,shadows)[1]);
        assert.ok(localOnly.includes('vPointShadowCoord[ 0 ] ='));
        assert.ok(localOnly.includes('vSpotLightCoord[ 0 ] ='));
        assert.ok(!localOnly.includes('plantCardCrown'));
      }
    }
    for (const [i, source] of meshSources.entries()) {
      const material = plantMeshes[i].material;
      const fragment = preprocess(source[2]);
      const amplified = material.userData.plantWind === 'leaves' && tier !== 'low';
      assert.equal(occurrences(fragment,'const float PLANT_ALPHA_MIP_GAIN'),Number(amplified));
      if (!amplified) continue;
      const boost = fragment.indexOf('diffuseColor.a = min(opacity, plantMipAlpha(');
      assert.ok(boost >= 0 && boost < fragment.indexOf('if ( diffuseColor.a < alphaTest ) discard;'));
      assert.match(fragment,/textureSize\(map, 0\)/);
      for (const shadow of [plantMeshes[i].customDepthMaterial,plantMeshes[i].customDistanceMaterial]) {
        if (!shadow) continue;
        const shader = {...THREE.ShaderLib.depth, uniforms:{}};
        shadow.onBeforeCompile(shader, renderer);
        assert.ok(!shader.fragmentShader.includes('PLANT_ALPHA_MIP_GAIN'));
      }
    }
    for (const card of cards) {
      const source = programSource(renderer, cache, scene, card, lights);
      assert.ok(source.shader.vertexShader.includes('plantCardNormal'));
      assert.ok(source.shader.fragmentShader.includes('normal = normalize(vPlantCardNormal)'));
      assert.ok(source.shader.fragmentShader.includes('plantCardCoverage'));
      assert.ok(source.shader.fragmentShader.includes('plantMipAlpha(plantCardCoverage,'));
      assert.ok(!source.shader.fragmentShader.includes('cardNoise'));
      assert.equal(source.shader.fragmentShader.includes('#include <lights_fragment_begin>'),false);
      assert.equal(source.shader.vertexShader.includes('#include <shadowmap_vertex>'),false);
      const attribute = card.geometry.attributes.plantCardNormal;
      assert.equal(attribute.count, card.geometry.attributes.position.count);
      assert.equal(card.geometry.attributes.plantCardCrown.count, attribute.count);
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
        assert.ok(!shader.fragmentShader.includes('PLANT_ALPHA_MIP_GAIN'));
        assert.ok(!shader.fragmentShader.includes('plantCardCoverage'));
        assert.ok(!shader.vertexShader.includes('plantCardCrown'));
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
