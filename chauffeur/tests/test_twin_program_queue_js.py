"""Viewer driver back-pressure, priority and cancellation."""
import subprocess
import tempfile
from pathlib import Path

from test_twin_baker_js import node


DRIVER = r"""
import assert from 'node:assert/strict';
const {createProgramQueue, PROGRAM_BATCH_SIZE, ALTERNATE_BATCH_SIZE, ProgramPriority} = await import(process.argv[2]);
const tasks = [];
const queue = createProgramQueue({schedule: fn => tasks.push(fn)});
const driver = [], order = [];
let time = 0, longestWait = 0, biggestBatch = 0;
function submit(label, priority, count, signal) {
  return queue.submit((function* () {
    for (let index = 0; index < count; index++) {
      order.push(label);
      const linkedAt = Math.max(time, driver.at(-1)?.linkedAt || 0) + 1;
      const program = {linkedAt, isReady: () => time >= linkedAt,
        getUniforms() {
          if (!this.used) {
            this.used = true;
            const wait = Math.max(0, (driver.at(-1)?.linkedAt || 0) - time);
            longestWait = Math.max(longestWait, wait);
            time += wait;
          }
        }};
      driver.push(program);
      biggestBatch = Math.max(biggestBatch, driver.filter(p => !p.isReady()).length);
      yield program;
    }
  })(), {priority, signal});
}
const old = new AbortController();
const stale = submit('stale', ProgramPriority.alternate, 100, old.signal);
tasks.shift()();
old.abort();
const models = submit('models', ProgramPriority.model, 24);
const bake = submit('bake', ProgramPriority.bake, 14);
const next = submit('next picture', ProgramPriority.picture, 66);
while (tasks.length) {
  time++;
  tasks.shift()();
}
await Promise.all([stale, models, bake, next]);
assert.ok(ALTERNATE_BATCH_SIZE < PROGRAM_BATCH_SIZE);
assert.equal(biggestBatch, PROGRAM_BATCH_SIZE);
assert.equal(longestWait, 0);
assert.ok(driver.every(program => program.used));
assert.deepEqual([...new Set(order)], ['stale', 'next picture', 'bake', 'models']);
assert.equal(order.filter(label => label === 'stale').length, ALTERNATE_BATCH_SIZE, 'work nobody waits for stays in small batches');
assert.equal(queue.linking(), false);

// A house is a long walk of cheap steps: only the time slice ends a task.
{
  let clock = 0;
  const tasks = [], queue = createProgramQueue({schedule: fn => tasks.push(fn), now: () => clock += .01});
  const walked = queue.submit((function* () { for (let n = 0; n < 20000; n++) yield; })());
  let count = 0;
  while (tasks.length) { count++; tasks.shift()(); }
  assert.equal(await walked, true);
  assert.ok(count < 60, `20000 cheap steps took ${count} tasks`);
}
// Before the first picture one batch fills over many tasks, then links as a whole.
{
  let clock = 0, limit = Infinity, linked = false, made = 0, waits = 0;
  const used = new Set(), tasks = [];
  const queue = createProgramQueue({schedule: fn => tasks.push(fn), now: () => clock++, batchSize: () => limit});
  const all = queue.submit((function* () {
    for (let n = 0; n < 81; n++) { made++; yield {n, isReady: () => linked, getUniforms() { used.add(n); }}; }
  })());
  while (made < 81 || waits < 3) {
    tasks.shift()();
    if (made === 81) waits++;
    assert.equal(used.size, 0);
    assert.ok(waits < 100);
  }
  linked = true;
  while (tasks.length) tasks.shift()();
  assert.equal(await all, true);
  assert.equal(used.size, 81);
}

const {createBakeExpectation,createPoolWarmup} =
  await import(new URL('live/viewer_lighting.js',process.argv[2]));
for (const scenario of ['published','none','late','lights toggle','time look','models']) {
  let time = 0, shown = 'hidden', look = 0, displayedLook = 0, baked = false;
  const tasks = [], pending = [], cache = new Map(), frames = [];
  const queue = createProgramQueue({schedule: fn => tasks.push(fn)});
  const bake = createBakeExpectation(scenario !== 'none', {status(){}});
  function program(key) {
    if (cache.has(key)) return cache.get(key);
    const linkedAt = Math.max(time,pending.at(-1)?.linkedAt || 0) + 1;
    const entry = {linkedAt, ready:false, isReady:()=>time>=linkedAt,
      getUniforms(){
        assert.ok(!pending.some(program=>!program.isReady()),'first use waits for the complete batch');
        entry.ready = true;
      }};
    pending.push(entry);cache.set(key,entry);
    assert.ok(pending.filter(program=>!program.isReady()).length <= PROGRAM_BATCH_SIZE);
    return entry;
  }
  function warm(set, category, count, options) {
    const capturedLook = look;
    return queue.submit((function*(){
      for(let i=0;i<count;i++) yield program([set,category,capturedLook,i].join(':'));
    })(), options);
  }
  const pool = createPoolWarmup({bake,caster:()=> 'point',current:()=>shown,
    show(set){shown=set;displayedLook=look;},
    covered:mesh=>mesh.covered,
    compile(set,options) {
      const next = options.include({covered:true}) ? 'direct' : 'uncovered';
      return warm(set,next,10,options);
    },
    afterFrames(count,fn){
      const wait={at:time+count,fn};frames.push(wait);
      return ()=>{wait.cancelled=true;};
    }});
  pool.intent(true);
  let installation;
  function install() {
    let releasePages;
    const pagesReady = new Promise(resolve=>{releasePages=resolve;});
    installation = bake.install((set,{signal})=>warm(set,'bake',14,{priority:ProgramPriority.bake,signal}),
      ()=>{baked=true;displayedLook=look;}, {pagesReady});
    return releasePages;
  }
  let releasePages;
  let lookChangedDuringLink = false;
  if (scenario!=='late' && scenario!=='none') { bake.found(); releasePages=install(); }
  if (scenario==='models') warm('point','models',72,{priority:ProgramPriority.model});
  for(time=0;time<300;time++){
    if (scenario==='late' && time===30) { bake.found(); releasePages=install(); }
    if (scenario==='lights toggle' && time===8) pool.intent(false);
    if (scenario==='lights toggle' && time===12) pool.intent(true);
    if (scenario==='time look' && !lookChangedDuringLink && cache.get('point:bake:0:3')?.isReady()===false) {
      lookChangedDuringLink = true; look++; pool.invalidate();
    }
    if(time===40) releasePages?.(true);
    tasks.shift()?.();
    for(let n=0;n<12;n++) await Promise.resolve();
    if (shown==='point') {
      const part=baked?'bake':'direct';
      assert.ok(cache.get(`point:${part}:${displayedLook}:0`)?.ready,scenario);
      assert.ok(cache.get(`point:${part}:${displayedLook}:${baked ? 13 : 9}`)?.ready,scenario);
    }
    // A cold synchronous driver answer in a frame can wait on the queue.
    assert.ok(Math.max(0,(pending.at(-1)?.linkedAt || 0)-time) <= PROGRAM_BATCH_SIZE);
    for (const frame of frames) if (!frame.cancelled && frame.at===time) frame.fn();
  }
  await installation;
  assert.equal(shown,'point',scenario);
  assert.equal(baked,scenario!=='none',scenario);
  if (scenario==='time look') assert.equal(lookChangedDuringLink,true);
  pool.stop(); bake.stop(); queue.stop();
}

// Exercise the actual r187 key calculator, material cache and render path.
// Only the WebGL calls below the renderer are simulated.
const THREE = await import(process.argv[3]);
const {WebGLRenderer,Scene,PerspectiveCamera,BoxGeometry,Mesh,InstancedMesh,
  MeshStandardMaterial,MeshNormalMaterial,WebGLRenderTarget,WebGLCubeRenderTarget,Plane,Vector3,
  SkinnedMesh,Bone,Skeleton,Uint16BufferAttribute,Float32BufferAttribute,
  PointLight,SpotLight,PCFShadowMap,DataTexture,Matrix4} = THREE;
function fakeGL() {
  const enums = {}, state = {created:0, firstUse:0, draws:0};
  const canvas = {width:128,height:128,style:{},addEventListener(){},setAttribute(){}};
  const methods = {canvas, drawingBufferWidth:128,drawingBufferHeight:128,
    getExtension(name) {
      if (name === 'KHR_parallel_shader_compile') return {COMPLETION_STATUS_KHR: -1};
      return name === 'EXT_color_buffer_float' ? {} : null;
    },
    getContextAttributes:()=>({alpha:false}),
    getParameter(parameter) {
      if (parameter === enums.VERSION) return 'WebGL 2.0';
      if (parameter === enums.SCISSOR_BOX || parameter === enums.VIEWPORT) return [0,0,128,128];
      if (parameter === enums.ALIASED_LINE_WIDTH_RANGE || parameter === enums.ALIASED_POINT_SIZE_RANGE) return [1,4];
      return 16;
    },
    getShaderPrecisionFormat:()=>({precision:23}), createProgram(){state.created++;return {};},
    getProgramParameter(_program,param){return param===-1 || param===enums.LINK_STATUS ? true : 0;},
    getProgramInfoLog(){state.firstUse++;return '';}, getShaderInfoLog:()=>'', isContextLost:()=>false,
    drawElements(){state.draws++;}, drawElementsInstanced(){state.draws++;}};
  const gl = new Proxy(methods,{get(target,key){
    if (key in target) return target[key];
    if (/^[A-Z][A-Z_0-9]+$/.test(key)) return enums[key] ??= Object.keys(enums).length+1;
    return key.startsWith('create') ? () => ({}) : () => {};
  }});
  return {gl,state,canvas};
}
{
  const {gl,state,canvas} = fakeGL();
  const renderer = new WebGLRenderer({canvas,context:gl});
  renderer.localClippingEnabled = true;
  const scene = new Scene(), camera = new PerspectiveCamera(45,1,.1,100);
  camera.position.z = 4;
  const geometry = new BoxGeometry();
  const color = geometry.clone();
  color.setAttribute('color', new Float32BufferAttribute(new Float32Array(color.attributes.position.count * 4), 4));
  let hooks = 0;
  const material = options => {
    const basic = new THREE.MeshBasicMaterial(options);
    basic.onBeforeCompile = () => { hooks++; };
    return basic;
  };
  const meshes = [new Mesh(geometry, material({vertexColors: true})), new Mesh(geometry, material({vertexColors: true})),
    new Mesh(color, material({vertexColors: true})),
    new Mesh(geometry, material({vertexColors: true, clippingPlanes: [new Plane()]})),
    new Mesh(geometry, material({vertexColors: true, side: THREE.BackSide}))];
  const programKeys = new Set();
  for (const program of renderer.createProgramWarmup(meshes, camera, scene, {destination: null, programKeys, prepare() {}})) {
    program?.getUniforms();
  }
  assert.equal(programKeys.size, 4, 'clipping, vertex alpha, and side get distinct keys');
  assert.equal(hooks, 4, 'two equivalent objects submit one warm-up');
  assert.equal(state.created, 4);
  scene.add(...meshes);
  renderer.render(scene, camera);
  assert.equal(state.created, 4, 'the real renderer selects the prepared programs on first draw');
}
for (const variant of ['medium', 'low', 'look change', 'low look change', 'house', 'yard', 'remount', 'no pool']) {
  const {gl,state,canvas} = fakeGL();
  const renderer = new WebGLRenderer({canvas,context:gl});
  const scene = new Scene(), camera = new PerspectiveCamera(45,1,.1,100);
  camera.position.z = 4;
  const light = new PointLight(0xffffff,1,20);
  light.visible = false;
  scene.add(light);
  const original = new MeshStandardMaterial(), geometry = new BoxGeometry(), oldHouse = new THREE.Group();
  const wall = new Mesh(geometry,original);
  oldHouse.add(wall);scene.add(oldHouse);
  let shown = 'hidden', clock = 0, held = 0, initialHidden = true;
  const tasks = [], queue = createProgramQueue({schedule:fn=>tasks.push(fn), now:()=>clock++});
  function compile(set, {signal,priority,include,materials} = {}) {
    const visible = light.visible;
    light.visible = set !== 'hidden';
    try {
      return queue.submit(renderer.createProgramWarmup(scene,camera,scene,{destination:null,include,materials,
        prepare(mesh,material) {assert.ok(!material.userData.disposed,`${variant}: visited a disposed material`);}}),{signal,priority});
    } finally { light.visible = visible; }
  }
  async function drain() {
    for (let n=0; n<120; n++) {
      tasks.shift()?.();
      for(let tick=0;tick<12;tick++) await Promise.resolve();
    }
    assert.equal(tasks.length,0,variant+' queue finished');
  }
  function draw() {
    if (held) return;
    const {created,firstUse} = state;
    renderer.render(scene,camera);
    assert.equal(state.created,created,variant+' draw creates no programs');
    assert.equal(state.firstUse,firstUse,variant+' draw initializes no programs');
  }
  compile('hidden');await drain();draw();
  const bake = createBakeExpectation(true,{status(){},lampsWhileLoading:variant.startsWith('low'),
    hold(work){held++;work.finally(()=>held--);}});
  const mount = () => createPoolWarmup({bake,queued:true,caster:()=> 'point',current:()=>shown,covered:mesh=>mesh===wall,
    show(set){shown=set;light.visible=set!=='hidden';},compile,initialHiddenReady:()=>initialHidden,
    alternate:()=>[]});
  let pool = variant === 'no pool' ? null : mount();
  pool?.intent(true);
  async function install() {
    const clone = wall.material.clone();
    clone.customProgramCacheKey = ()=>'baked';
    const materials = new Map([[wall,clone]]);
    const adopted = bake.install((set,options)=>compile(set,{...options,include:mesh=>materials.has(mesh),materials}),
      ()=>{wall.material=clone;});
    await drain();await adopted;
    assert.equal(wall.material,clone);draw();
    return clone;
  }
  const first = await install();
  if (variant === 'remount' || variant === 'no pool') {
    pool?.stop();shown='hidden';light.visible=false;
    pool=mount();pool.intent(true);await drain();
    assert.equal(shown,'point','new pool links while the bake is on screen');
    draw();
  }
  if (variant.endsWith('look change')) {
    initialHidden = false;scene.fog = new THREE.Fog(0xffffff,1,10);pool.invalidate();
    await drain();draw();
  }
  const replacingScene = variant==='house' || variant==='yard';
  if (replacingScene) {
    // Make a real traversal retain the old subtree's child iterator across tasks.
    for(let n=0;n<24;n++) oldHouse.add(new Mesh(geometry,original));
    pool.invalidate();
    for(let n=0;n<4;n++) tasks.shift()();
  }
  const replacement = replacingScene ? bake.replaceScene() : null;
  bake.restoreOriginals();wall.material=original;first.dispose();
  if (replacingScene) {
    replacement.holdPicture();
    const next = new MeshStandardMaterial({alphaTest:.31});
    scene.remove(oldHouse);scene.add(wall);wall.material=next;
    original.dispose();original.userData.disposed=true;
    initialHidden=false;replacement.resume(true);
  }
  assert.equal(shown,variant==='low'?'point':'hidden',variant);
  if (variant.endsWith('look change')) assert.ok(held,'keep the last picture for a new hidden look');
  draw();
  await drain();assert.equal(shown,'point');draw();
  await install();
  pool.stop();bake.stop();queue.stop();
}
for (const Light of [PointLight, SpotLight]) {
  const {gl,state,canvas} = fakeGL();
  const renderer = new WebGLRenderer({canvas,context:gl});
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = PCFShadowMap;
  renderer.stableShadowProgramLights = true;
  const scene = new Scene(), camera = new PerspectiveCamera(45, 1, .1, 100);
  camera.position.z = 4;
  const caster = new Light(0xffffff, 1, 20);
  caster.castShadow = true; caster.position.z = 3; caster.shadow.mapSize.set(8,8);
  scene.add(caster);
  const geometry = new BoxGeometry();
  const alpha = new DataTexture(new Uint8Array([255,255,255,255]),1,1);
  scene.background = alpha;
  const material = new MeshStandardMaterial({map:alpha, alphaTest:.5});
  const solid = new Mesh(geometry, material);
  const instanced = new InstancedMesh(geometry, material, 1);
  instanced.setMatrixAt(0,new Matrix4().makeTranslation(.5,0,0));
  solid.castShadow = instanced.castShadow = true;
  solid.frustumCulled = instanced.frustumCulled = false;
  const skinGeometry = geometry.clone(), vertices = geometry.attributes.position.count;
  const weights = new Float32Array(vertices * 4);
  for(let vertex=0;vertex<vertices;vertex++) weights[vertex*4]=1;
  skinGeometry.setAttribute('skinIndex',new Uint16BufferAttribute(new Uint16Array(vertices * 4),4));
  skinGeometry.setAttribute('skinWeight',new Float32BufferAttribute(weights,4));
  const skinned = new SkinnedMesh(skinGeometry,material), bone = new Bone();
  skinned.add(bone); skinned.bind(new Skeleton([bone]));
  skinned.castShadow = true; skinned.frustumCulled = false;
  scene.add(solid, instanced, skinned);
  for(let n=0;n<96;n++) scene.add(new Mesh(geometry,material));

  const normal = new MeshNormalMaterial(), normalTarget = new WebGLRenderTarget(8,8);
  let clock = 0;
  const tasks = [], queue = createProgramQueue({schedule: fn => tasks.push(fn),now:()=>clock++});
  let meshes = 0, maxMeshes = 0;
  const ready = queue.submit(renderer.createProgramWarmup(scene, camera, scene, {
    shadows:true, destination:null, linearTarget:{}, background:[scene.background],
    normal:{target:normalTarget,material:()=>normal},prepare(){meshes++;},
  }));
  while (tasks.length) {
    meshes = 0;
    tasks.shift()();
    maxMeshes = Math.max(maxMeshes,meshes);
  }
  assert.equal(await ready,true);
  assert.ok(maxMeshes <= 32);
  assert.equal(state.draws,0);
  const type = caster.isPointLight ? 'MeshDistanceMaterial' : 'MeshDepthMaterial';
  assert.equal(renderer.info.programs.filter(p=>p.type===type).length,3);
  const {created,firstUse} = state;
  renderer.render(scene,camera);
  assert.ok(state.draws >= 4, 'beauty and shadow passes both ran');
  assert.equal(state.created,created,Light.name+' first frame creates no program');
  assert.equal(state.firstUse,firstUse,Light.name+' first frame initializes no program');
  const savedBackground = scene.background;
  renderer.shadowMap.enabled = false;
  renderer.setRenderTarget(normalTarget);
  scene.background = null;
  scene.overrideMaterial = normal;
  renderer.render(scene,camera);
  assert.equal(state.created,created,Light.name+' normal pass creates no program');
  assert.equal(state.firstUse,firstUse,Light.name+' normal pass initializes no program');
  scene.overrideMaterial = null;
  scene.background = savedBackground;
  renderer.setRenderTarget(null);
  renderer.shadowMap.enabled = true;
  if (caster.isPointLight) {
    // A bath mirror gets a newly captured cube and a clip plane on its drawn
    // material. The first PMREM conversion nests renderer calls in preparation.
    renderer.localClippingEnabled = true;
    const mirror = new Mesh(geometry,new MeshStandardMaterial({
      name:'bath-mirror',clippingPlanes:[new Plane(new Vector3(0,1,0),3)],
    }));
    scene.add(mirror);
    const cube = new WebGLCubeRenderTarget(16).texture;
    cube.needsPMREMUpdate = true;
    const mirrorReady = queue.submit(renderer.createProgramWarmup([mirror], camera, scene, {
      destination:null, environmentMaps:new Map([[mirror.material,cube]]),prepare() {},
    }));
    while (tasks.length) tasks.shift()();
    assert.equal(await mirrorReady,true);
    assert.equal(mirror.material.envMap,null);
    mirror.material.envMap = cube; mirror.material.needsUpdate = true;
    const bound = state.created;
    renderer.render(scene,camera);
    assert.equal(state.created,bound,'the clipped probe material draws with its prepared program');
  }
  const beforeCold = state.created;
  instanced.material = new MeshStandardMaterial({alphaTest:.23});
  renderer.render(scene,camera);
  assert.ok(state.created > beforeCold, 'the fake GL records a cold variant');
  console.log(`${Light.name}: maximum ${maxMeshes} meshes prepared per queue task`);
}
"""


if __name__ == '__main__':
    static = Path(__file__).resolve().parents[1] / 'static'
    module = static / 'twin/program_queue.js'
    three = static / 'vendor/three-r187/three.module.js'
    with tempfile.TemporaryDirectory(prefix='twin_program_queue_') as directory:
        driver = Path(directory) / 'queue.mjs'
        driver.write_text(DRIVER, encoding='utf-8')
        raise SystemExit(subprocess.run([node(), str(driver), module.as_uri(), three.as_uri()], timeout=45).returncode)
