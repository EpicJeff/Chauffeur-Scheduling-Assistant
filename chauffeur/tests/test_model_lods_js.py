"""Actual meshoptimizer reductions, immutable sources, and real THREE.LOD choices."""
import json
from pathlib import Path
import sys

from twin_live_node_rig import run


DRIVER = r'''
const {MeshoptSimplifier} = await import(file('static/vendor/meshoptimizer-1.3.0/meshopt_simplifier.js'));
const lods = await import(file('static/twin/model_lods.js'));
const {simplifyGeometry, makeLod, generateLevel, tierModel, lodLevel, idle,
  LOD_RATIOS, LOD_TEXTURE_SIZES, LOD_MAX_ERROR, LOD_SMALL_TRIANGLES,
  LOD_NEAR_RADII, LOD_FAR_RADII, LOD_HYSTERESIS} = lods;
assert.deepEqual(LOD_RATIOS, [.25, .05]);
assert.deepEqual(LOD_TEXTURE_SIZES, [1024, 512]);
assert.equal(LOD_SMALL_TRIANGLES, 1000);
assert.equal(LOD_MAX_ERROR, .01);
assert.equal(LOD_NEAR_RADII, 8); assert.equal(LOD_FAR_RADII, 24);
assert.equal(LOD_HYSTERESIS, .1);
await MeshoptSimplifier.ready;
const triangles = g => (g.index?.count || g.attributes.position.count) / 3;
const attrs = g => Object.fromEntries(Object.entries(g.attributes).map(([k,a]) => [k, Array.from(a.array)]));
const {DEFAULT_LOD_REDUCE} = await import(file('static/twin/model_parts.js'));
{
  // Digest of the GLB exported from this fixture before the reducer changes.
  globalThis.FileReader = class {
    readAsArrayBuffer(blob) { blob.arrayBuffer().then(value => { this.result = value; this.onloadend?.(); }); }
  };
  const {GLTFExporter} = await import('three/addons/exporters/GLTFExporter.js');
  const paint = new THREE.MeshStandardMaterial({ color: 0x567891 });
  paint.name = 'paint'; paint.userData.partKey = 'paint';
  const source = new THREE.Group();
  source.add(new THREE.Mesh(new THREE.SphereGeometry(2,32,32),paint), new THREE.Mesh(new THREE.BoxGeometry(2,1,4),paint));
  for (const row of [undefined, { ...DEFAULT_LOD_REDUCE }]) {
    const level = await generateLevel(source, 25, undefined, Infinity, row);
    const bytes = await new GLTFExporter().parseAsync(level, { binary: true });
    assert.equal(createHash('sha256').update(Buffer.from(bytes)).digest('hex'),
      '19f5156d8d4ba9396fc903925dd8c24e999fc3afa61abadb5290025d417446a3');
    assert.equal(level.userData.reduceResult, undefined);
  }
  const custom = await generateLevel(source, 8, undefined, Infinity, { ...DEFAULT_LOD_REDUCE, drift:.1 });
  assert.ok(Number.isFinite(custom.userData.reduceResult.error));
  console.log('ok default Careful matches the pre-change binary GLB digest');
}

const rowFor = (method, drift = 1, doubled = false) => ({ method, drift, doubled });
const part = (key, name = key) => {
  const material = new THREE.MeshStandardMaterial({ name });
  material.userData.partKey = key;
  return material;
};
const geometryFrom = points => new THREE.BufferGeometry().setAttribute('position',new THREE.Float32BufferAttribute(points,3));
const tri = [0,0,0, 1,0,0, 0,1,0];
const back = [0,0,0, 0,1,0, 1,0,0];
const face = mesh => Array.from(mesh.geometry.index.array, index => mesh.geometry.attributes.position.array.slice(index*3,index*3+3));
const meshFor = (root, key) => root.children.find(mesh => mesh.material.userData.partKey === key);
const details = model => model.children.map(({geometry,material}) => [material.userData, attrs(geometry), Array.from(geometry.index.array)]);
{
  const {simplifyModel} = await import(file('static/twin/lod_worker.js'));
  const position = array => ({itemSize:3, array:Float32Array.from(array)});
  const corners = (mesh, axis = 2) => Array.from(mesh.indices, i => mesh.attributes.normal.array[i*3+axis]);
  const reduce = async (points, indices, normals, method, doubled, ratio=1, simplifier=MeshoptSimplifier) => {
    const result = await simplifyModel({parts:[{slot:0,chunks:[{indices:Uint32Array.from(indices),
      attributes:{position:position(points),normal:position(normals)}}]}], ratio, reduce:rowFor(method, 10, doubled)},simplifier);
    return result.meshes[0];
  };
  for (const method of ['merge','crude']) for (const doubled of [false,true]) {
    const geometry = new THREE.PlaneGeometry(1,1,16,16);
    const points = geometry.attributes.position.array, indices = geometry.index.array;
    const normals = geometry.attributes.normal.array;
    const patch = await reduce(points,indices,normals.map(x=>-x),method,doubled,.25);
    assert.ok(patch.indices.length < indices.length, `${method} reduces the reversed patch`);
    assert.ok(corners(patch).every(z=>z===-1), `${method} keeps the reversed patch dark`);
    const normal = await reduce(tri,[0,1,2],[0,0,1,0,0,1,0,0,1],method,doubled);
    // d3d6cab9f emits these buffers for the ordinary triangle.
    assert.deepEqual(Buffer.from(normal.attributes.position.array.buffer),Buffer.from(Float32Array.from(tri).buffer));
    assert.deepEqual(Buffer.from(normal.attributes.normal.array.buffer),Buffer.from(Float32Array.from([0,0,1,0,0,1,0,0,1]).buffer));
    assert.deepEqual(normal.indices,Uint32Array.from([0,1,2]));
    const s = Math.fround(Math.SQRT1_2);
    const both = await reduce([...tri,0,0,1],[0,1,2,0,3,1],[0,-s,s,0,-s,s,0,0,1,0,-1,0],method,doubled);
    assert.deepEqual(corners(both,1),[-s,-s,0,-s,-1,-s], 'shared edge preserves both uses of authored normals');
    const opposite = await reduce(tri,[0,1,2,0,2,1],[0,0,-1,0,0,-1,0,0,-1],method,doubled);
    assert.deepEqual(corners(opposite), doubled ? [-1,-1,-1] : [-1,-1,-1,-1,-1,-1]);
    geometry.dispose();
  }
  for (const reversedFirst of [false,true]) {
    const points = [], indices = [], normals = [];
    for (const reversed of [reversedFirst,!reversedFirst]) {
      const patch = new THREE.PlaneGeometry(1,1,8,8).translate(reversed ? .5 : -.5,0,0);
      const offset = points.length/3;
      points.push(...patch.attributes.position.array);
      normals.push(...patch.attributes.normal.array.map(n=>reversed ? -n : n));
      indices.push(...patch.index.array.map(i=>i+offset));
      patch.dispose();
    }
    for (const method of ['merge','crude']) for (const ratio of [1,.25]) {
      const mesh = await reduce(points,indices,normals,method,false,ratio);
      assert.ok(ratio===1 ? mesh.indices.length===indices.length : mesh.indices.length<indices.length);
      const z = corners(mesh);
      for (let i=0; i<mesh.indices.length; i+=3) {
        const xs = Array.from(mesh.indices.subarray(i,i+3), id=>mesh.attributes.position.array[id*3]);
        if (Math.max(...xs)<=0 || ratio===1) {
          const expected = Math.max(...xs)<=0 ? 1 : -1;
          assert.deepEqual(z.slice(i,i+3),[expected,expected,expected],
            `${method} ratio ${ratio}, reversed first ${reversedFirst}, face at ${xs}`);
        }
      }
    }
  }
  const torus = new THREE.TorusGeometry(2, .3, 24, 64);
  const reversedNormals = torus.attributes.normal.array.map(n => -n);
  for (const method of ['merge', 'crude']) {
    const mesh = await reduce(torus.attributes.position.array, torus.index.array, reversedNormals, method, false, .05);
    assert.ok(mesh.indices.length < torus.index.count, `${method} reduces the reversed torus`);
    const point = id => new THREE.Vector3().fromArray(mesh.attributes.position.array, id * 3);
    const authored = id => new THREE.Vector3().fromArray(mesh.attributes.normal.array, id * 3);
    for (let i = 0; i < mesh.indices.length; i += 3) {
      const [a, b, c] = mesh.indices.subarray(i, i + 3);
      const geometric = point(b).sub(point(a)).cross(point(c).sub(point(a))).normalize();
      for (const id of [a, b, c]) {
        assert.ok(authored(id).dot(geometric) <= 1e-6, `${method} face ${i / 3} corner ${id} stays reversed`);
      }
    }
  }
  torus.dispose();
  // Force the precise winding change Crude can produce during a collapse.
  const geometry = new THREE.PlaneGeometry(1,1,16,16);
  const flip = {getScale:MeshoptSimplifier.getScale, simplifySloppy:input=>[Uint32Array.of(input[0],input[2],input[1]),0]};
  for (const doubled of [false,true]) {
    const mesh = await reduce(geometry.attributes.position.array,geometry.index.array,
      geometry.attributes.normal.array,'crude',doubled,.25,flip);
    assert.deepEqual(corners(mesh),[-1,-1,-1], 'a flipped result face uses its geometric fallback');
  }
  geometry.dispose();
  console.log('ok reversed original faces, shared corners, and flipped Crude faces');
}
{
  const paint = part('paint'), panel = part('panel'), glass = part('glass');
  paint.userData.viewingOpaque = true;
  const positions = geometryFrom([...tri,...tri,...tri]);
  positions.setAttribute('uv', new THREE.Float32BufferAttribute(Array(18).fill(.25),2));
  positions.setAttribute('color', new THREE.Float32BufferAttribute(Array(27).fill(.5),3));
  positions.setAttribute('tangent', new THREE.Float32BufferAttribute(Array(36).fill(1),4));
  positions.addGroup(0,6,0); positions.addGroup(6,3,1); positions.setDrawRange(3,6);
  const multi = new THREE.Mesh(positions,[paint,glass]);
  multi.scale.x = -1; multi.position.x = 2;
  const second = new THREE.Mesh(geometryFrom(tri),paint); second.position.x = 3;
  const hidden = new THREE.Group(); hidden.visible = false;
  hidden.add(new THREE.Mesh(geometryFrom(tri),part('hidden')));
  const directHidden = new THREE.Mesh(geometryFrom(tri),part('hidden-direct')); directHidden.visible = false;
  const assembly = new THREE.Group(); assembly.position.z = 4;
  assembly.add(multi,second);
  const model = new THREE.Group(); model.add(assembly,hidden,directHidden,new THREE.Mesh(new THREE.BoxGeometry(),panel));
  const merged = await generateLevel(model,100,undefined,Infinity,rowFor('merge'));
  assert.deepEqual(merged.children.map(mesh => mesh.material.userData.partKey),['paint','glass','panel']);
  const paintMesh = meshFor(merged,'paint'), points = face(paintMesh);
  assert.equal(triangles(paintMesh.geometry),2); assert.equal(triangles(meshFor(merged,'glass').geometry),1);
  assert.deepEqual(points.map(p => Array.from(p)),[[2,0,4],[2,1,4],[1,0,4],[3,0,4],[4,0,4],[3,1,4]]);
  assert.equal(paintMesh.geometry.attributes.normal.getZ(0),1,'mirroring preserves outward winding and normal');
  assert.deepEqual(attrs(paintMesh.geometry).uv,[.25,.25,.25,.25,.25,.25,0,0,0,0,0,0]);
  assert.deepEqual(attrs(paintMesh.geometry).color,[...Array(9).fill(.5),...Array(9).fill(1)]);
  assert.equal(paintMesh.geometry.attributes.tangent,undefined);
  assert.equal(paintMesh.material.userData.viewingOpaque,true);
  assert.equal(paint.userData.lodDoubled,undefined);
  for (const unsupported of [
    new THREE.SkinnedMesh(geometryFrom(tri),paint),
    new THREE.InstancedMesh(geometryFrom(tri),paint,1),
    new THREE.Mesh(geometryFrom(tri),paint),
  ]) {
    if (!unsupported.isSkinnedMesh && !unsupported.isInstancedMesh) unsupported.geometry.morphAttributes.position = [unsupported.geometry.attributes.position];
    await assert.rejects(generateLevel(unsupported,100,undefined,Infinity,rowFor('crude')), /Animated models/);
  }
  console.log('ok group ranges, draw ranges, mirrored hierarchy, visibility, part separation and missing attributes');
}
{
  const material = part('leaf');
  const both = new THREE.Mesh(geometryFrom([...tri,...tri, ...back, 0,0,0,0,0,0,1,0,0]),material);
  const two = await generateLevel(both,100,undefined,Infinity,rowFor('merge'));
  const one = await generateLevel(both,100,undefined,Infinity,rowFor('merge',1,true));
  assert.equal(two.userData.reduceResult.triangles,2);
  assert.equal(one.userData.reduceResult.triangles,1);
  assert.equal(one.children[0].material.side,THREE.DoubleSide);
  assert.equal(two.children[0].material.side,THREE.FrontSide);
  const {applyPartMaterials} = await import(file('static/twin/twin_library.js'));
  const override = new THREE.MeshStandardMaterial();
  const record = { id:'leaf', parts:[{ key:'leaf',has_uv:false }], materials:{ leaf:{material:'black_metal'} } };
  applyPartMaterials(one,record,{}, {modelMaterial:() => override});
  assert.equal(one.children[0].material.side,THREE.DoubleSide);
  assert.equal(override.side,THREE.FrontSide);
  override.color.set('red'); override.dispatchEvent({type:'materialparamschange'});
  assert.equal(one.children[0].material.color.getHex(),0xff0000);
  assert.equal(one.children[0].material.side,THREE.DoubleSide);
  applyPartMaterials(one,{...record,materials:{}},{}, {});
  assert.equal(one.children[0].material.userData.partKey,'leaf');
  assert.equal(one.children[0].material.side,THREE.DoubleSide);

  const edge = geometryFrom([...tri, 0,0,0, 0,0,1, 1,0,0, 3,0,0, 4,0,0, 3,1,0]);
  edge.setAttribute('normal',new THREE.Float32BufferAttribute([
    ...Array(3).fill([0,0,1]).flat(),...Array(6).fill([0,1,0]).flat(),
  ],3));
  edge.setAttribute('uv',new THREE.Float32BufferAttribute([...Array(6).fill(.25),...Array(12).fill(.75)],2));
  const hard = (await generateLevel(new THREE.Mesh(edge,material),100,undefined,Infinity,rowFor('merge'))).children[0].geometry;
  assert.deepEqual(Array.from(hard.index.array, index => hard.attributes.uv.getX(index)),[.25,.25,.25,.75,.75,.75,.75,.75,.75]);
  assert.deepEqual(Array.from(hard.index.array, index => hard.attributes.normal.getZ(index)),[1,1,1,0,0,0,1,1,1]);
  console.log('ok collapsed and same-winding faces are dropped, opposite faces and hard-edge attributes survive as requested');
}
const rowModel = new THREE.Group(), dense = part('dense'), tiny = part('tiny');
const exactPanel = new THREE.Mesh(new THREE.BoxGeometry(1,2,.05),dense); exactPanel.position.x = 4;
const tinyMesh = new THREE.Mesh(geometryFrom(tri),tiny);
tinyMesh.scale.setScalar(.00002); tinyMesh.position.set(6,0,0);
rowModel.add(new THREE.Mesh(new THREE.SphereGeometry(2,72,72),dense), exactPanel, tinyMesh);
const fallbackModels = [];
for (const method of ['merge','crude']) {
  const loose = await generateLevel(rowModel, 25, undefined, Infinity, rowFor(method, 3));
  const tight = await generateLevel(rowModel, 1, undefined, Infinity, rowFor(method, .1));
  assert.ok(loose.userData.reduceResult.reached, JSON.stringify(loose.userData.reduceResult));
  assert.ok(!tight.userData.reduceResult.reached, JSON.stringify(tight.userData.reduceResult));
  assert.ok(loose.userData.reduceResult.error <= 3);
  assert.ok(tight.userData.reduceResult.error <= .1);
  for (const model of [loose,tight]) {
    assert.equal(triangles(meshFor(model,'tiny').geometry),1,'a part smaller than the weld grid stays visible');
    const panels = face(meshFor(model,'dense')).filter(p => p[0] > 3);
    assert.equal(panels.length,36,'a simple panel stays exact beside a dense connected piece of the same part');
    assert.equal(Math.min(...panels.map(p=>p[0])),3.5);
    assert.equal(Math.max(...panels.map(p=>p[0])),4.5);
  }
  fallbackModels.push(loose);
}
console.log('ok model-wide goal, strict drift, exact panel and tiny-part fallback');

{
  const {simplifyModel} = await import(file('static/twin/lod_worker.js'));
  const attempts = [], emptyReducer = {
    ready: Promise.resolve(),
    getScale: () => .00002,
    simplify(indices, positions, stride, target, error, flags) {
      assert.deepEqual(flags,['Prune']);
      attempts.push(error);
      return [new Uint32Array(),0];
    },
  };
  const parts = [0,10].map((x,slot)=>({slot,chunks:[{
    indices:new Uint32Array([0,1,2]),
    attributes:{ position:{ itemSize:3, array:new Float32Array([x,0,0,x+.00002,0,0,x,.00002,0]) } },
  }]}));
  const welded = await simplifyModel({parts, ratio:.1, reduce:rowFor('merge')},emptyReducer);
  assert.equal(attempts.length,18,'each empty part gets eight half-error retries');
  assert.equal(attempts[1],attempts[0]/2);
  assert.equal(attempts[9],attempts[0],'both parts use the same model-space error');
  assert.equal(welded.stats.triangles,2,'both parts fall back to their welded faces');
  console.log('ok empty simplifier results halve the error eight times and keep the welded parts');
}

const sphere = new THREE.SphereGeometry(2, 224, 224), original = attrs(sphere), originalIndex = Array.from(sphere.index.array);
sphere.computeBoundingBox();
assert.ok(triangles(sphere) >= 99000 && triangles(sphere) <= 101000);
{
  const overLimit = new THREE.Group(), paint = part('limit');
  overLimit.add(...Array.from({length:3}, () => new THREE.Mesh(sphere,paint)));
  await assert.rejects(generateLevel(overLimit,25,undefined,Infinity,rowFor('merge')),e=>e.lodSkipped===true);
}
const reductions = [], reductionBounds = [];
for (const ratio of LOD_RATIOS) {
  const result = await simplifyGeometry(sphere, ratio), count = triangles(result);
  assert.ok(count <= triangles(sphere) * ratio * 1.10, `ratio ${ratio}: got ${count} of ${triangles(sphere)}`);
  assert.ok(count >= triangles(sphere) * ratio * .80, `ratio ${ratio}: unexpected over-reduction ${count}`);
  const size = sphere.boundingBox.getSize(new THREE.Vector3());
  for (const axis of ['x','y','z']) for (const edge of ['min','max'])
    assert.ok(Math.abs(result.boundingBox[edge][axis] - sphere.boundingBox[edge][axis]) <= size[axis] * .02,
      `${ratio} bounding ${edge}.${axis} differs by over 2%`);
  assert.ok([...result.attributes.normal.array].every(Number.isFinite), 'normals stay finite');
  assert.ok([...result.attributes.uv.array].every(Number.isFinite), 'UVs stay finite');
  assert.ok(result.attributes.position.count < sphere.attributes.position.count * .5, 'unused vertices are removed');
  reductions.push(count); reductionBounds.push([result.boundingBox.min.toArray(),result.boundingBox.max.toArray()]); result.dispose();
}
assert.deepEqual(attrs(sphere), original); assert.deepEqual(Array.from(sphere.index.array), originalIndex);
console.log(`ok real MeshoptSimplifier: ${triangles(sphere)} -> ${reductions.join(' / ')} triangles, bounds within 2%, finite normals/UVs, source unchanged`);

const small = new THREE.BoxGeometry(2,1,4), smallAttrs = attrs(small), smallIndex = Array.from(small.index.array);
for (const ratio of LOD_RATIOS) {
  const result = await simplifyGeometry(small, ratio);
  assert.notEqual(result, small); assert.equal(triangles(result), 12);
  assert.deepEqual(attrs(result), smallAttrs); assert.deepEqual(Array.from(result.index.array), smallIndex);
  result.dispose();
}
console.log('ok small meshes retain every vertex, attribute and triangle in both versions');

// Real isolated CPU work behind the browser Worker protocol. Transfer lists
// detach the COPIES; the original arrays must stay readable and unchanged.
const {Worker: NodeWorker} = await import('node:worker_threads');
window.chfLodWorker = {worker:file('static/twin/lod_worker.js')+'?v=worker-test', simplifier:file('static/vendor/meshoptimizer-1.3.0/meshopt_simplifier.js')+'?v=wasm-test'};
const workerInstances=[];
class LodWorker {
  constructor(url, options) {
    assert.equal(url,window.chfLodWorker.worker);assert.equal(options.type,'module');
    this.node=new NodeWorker(new URL('data:text/javascript,'+encodeURIComponent(`
      import {parentPort} from 'node:worker_threads';
      globalThis.WorkerGlobalScope=Object;
      globalThis.postMessage=(message,transfers)=>parentPort.postMessage(message,transfers);
      await import(${JSON.stringify(url)});
      parentPort.on('message',data=>globalThis.onmessage({data}));
    `)),{type:'module'});
    this.node.on('message',data=>this.onmessage?.({data}));
    this.node.on('error',error=>this.onerror?.(error));
    workerInstances.push(this);
  }
  postMessage(message, transfers) {
    this.sent=message;this.transfers=transfers;
    assert.equal(message.simplifierUrl,window.chfLodWorker.simplifier);
    if (message.mesh) {
      assert.equal(message.mesh.error,.01);assert.equal(message.mesh.lockBorder,true);
      assert.deepEqual(message.mesh.weights,[.5,.5,.5,.1,.1]);
    }
    const inputs = message.mesh ? [message.mesh] : message.model.parts.flatMap(part => part.chunks);
    for (const input of inputs) {
      assert.ok(transfers.includes(input.indices.buffer));
      for (const attr of Object.values(input.attributes)) assert.ok(transfers.includes(attr.array.buffer));
    }
    this.node.postMessage(message,transfers);assert.ok(transfers.every(b=>b.byteLength===0));
    this.onPosted?.();
  }
  terminate(){this.terminated=true;this.node.terminate();}
}
globalThis.Worker=LodWorker;
for (const [i, method] of ['merge','crude'].entries()) {
  const before = workerInstances.length;
  const fromWorker = await generateLevel(rowModel,25,undefined,Infinity,rowFor(method,3));
  assert.equal(workerInstances.length,before+1);
  assert.equal(workerInstances.at(-1).sent.model.parts.length,2,'a single transfer carries all parts');
  assert.ok(workerInstances.at(-1).terminated);
  assert.deepEqual(fromWorker.userData.reduceResult,fallbackModels[i].userData.reduceResult);
  assert.deepEqual(details(fromWorker),details(fallbackModels[i]));
}
console.log('ok whole-model worker and fallback match attributes, indices and statistics');
for(const [i,ratio] of LOD_RATIOS.entries()) {
  const result=await simplifyGeometry(sphere,ratio);
  assert.equal(triangles(result),reductions[i],'worker and fallback give identical triangle counts');
  assert.deepEqual([result.boundingBox.min.toArray(),result.boundingBox.max.toArray()],reductionBounds[i],'worker bounds equal fallback bounds');
  for(const edge of ['min','max']) for(const axis of ['x','y','z'])
    assert.ok(Math.abs(result.boundingBox[edge][axis]-sphere.boundingBox[edge][axis])<.08);
  assert.ok([...result.attributes.normal.array,...result.attributes.uv.array].every(Number.isFinite));
  result.dispose();
}
assert.ok(workerInstances.every(w=>w.terminated));
assert.deepEqual(attrs(sphere),original);assert.deepEqual(Array.from(sphere.index.array),originalIndex);
const beforeSmall=workerInstances.length;await simplifyGeometry(small,.25);
assert.equal(workerInstances.length,beforeSmall,'small mesh avoids worker entirely');
console.log('ok real module worker protocol: versioned WASM URL, transferred copies, exact fallback counts, bounds, source immutability and small-mesh bypass');

delete globalThis.Worker;
const noNormals=new THREE.SphereGeometry(2,48,48).toNonIndexed();noNormals.deleteAttribute('normal');
const colour=new Uint8Array(noNormals.attributes.position.count*3);
for(let i=0;i<colour.length;i+=3)colour.set([64,128,255],i);
noNormals.setAttribute('color',new THREE.BufferAttribute(colour,3,true));
const cpuNoNormals=await simplifyGeometry(noNormals,.25);
globalThis.Worker=LodWorker;
const workerNoNormals=await simplifyGeometry(noNormals,.25);
assert.deepEqual(attrs(workerNoNormals),attrs(cpuNoNormals));assert.deepEqual(Array.from(workerNoNormals.index.array),Array.from(cpuNoNormals.index.array));
assert.ok([...workerNoNormals.attributes.normal.array].every(Number.isFinite));
assert.equal(workerNoNormals.attributes.color.array[0],64,'normalised attributes retain their original representation');
assert.equal(noNormals.attributes.normal,undefined,'normal generation never mutates LOD0');
cpuNoNormals.dispose();workerNoNormals.dispose();noNormals.dispose();
const reuseSource=new THREE.Group(),reuseMaterial=new THREE.MeshStandardMaterial();
reuseSource.add(new THREE.Mesh(sphere,reuseMaterial),new THREE.Mesh(sphere,reuseMaterial));
const reuseBefore=workerInstances.length,reuseLod=await makeLod(reuseSource,1);
assert.equal(workerInstances.length-reuseBefore,1,'one worker handles all large meshes of a version');
assert.ok(workerInstances.at(-1).terminated);reuseLod.traverse(o=>{if(o.isMesh)o.geometry.dispose();});reuseLod.children[0].material.dispose();reuseMaterial.dispose();
console.log('ok worker and fallback agree for non-indexed missing-normal geometry and normalized colours; one worker is reused across meshes');

// Abort after transfer, while CPU work belongs to the worker, must terminate it.
const workerAbort=new AbortController();
class CancellingWorker extends LodWorker {
  postMessage(...args){this.onPosted=()=>workerAbort.abort();super.postMessage(...args);}
}
globalThis.Worker=CancellingWorker;
await assert.rejects(simplifyGeometry(sphere,.25,workerAbort.signal),e=>e.cancelled===true);
assert.equal(workerInstances.at(-1).terminated,true);
assert.equal(sphere.attributes.position.array.byteLength>0,true);
console.log('ok in-flight worker cancellation terminates CPU work and preserves LOD0');
const modelAbort = new AbortController();
globalThis.Worker = class extends LodWorker {
  postMessage(...args) { this.onPosted = () => modelAbort.abort(); super.postMessage(...args); }
};
await assert.rejects(generateLevel(rowModel,10,modelAbort.signal,Infinity,rowFor('merge')),e=>e.cancelled===true);
assert.equal(workerInstances.at(-1).terminated,true);
assert.ok(rowModel.children[0].geometry.attributes.position.array.byteLength);

// Failed worker startup, execution and postMessage all take the bounded fallback.
for(const FailureWorker of [
  class {constructor(){throw new Error('workers denied');}},
  class {postMessage(){queueMicrotask(()=>this.onerror({message:'worker crashed'}));} terminate(){this.terminated=true;}},
  class {postMessage(){throw new Error('transfer failed');} terminate(){this.terminated=true;}},
  class {postMessage({id}){queueMicrotask(()=>this.onmessage({data:{id,error:'WASM unavailable'}}));} terminate(){this.terminated=true;}},
]) {
  globalThis.Worker=FailureWorker;
  const result=await simplifyGeometry(sphere,.05);assert.equal(triangles(result),reductions[1]);result.dispose();
}
delete globalThis.Worker;
const heavy=new THREE.SphereGeometry(2,390,390).toNonIndexed();
assert.ok(triangles(heavy)>300000);
await assert.rejects(simplifyGeometry(heavy,.25),e=>e.lodSkipped&&e.message.includes('200,000'));
const nativeSimplify=MeshoptSimplifier.simplifyWithAttributes;
let synchronousMs=0;
MeshoptSimplifier.simplifyWithAttributes=(...args)=>{const start=performance.now();try{return nativeSimplify(...args);}finally{synchronousMs=performance.now()-start;}};
const bounded=new THREE.SphereGeometry(2,316,316),boundedLod=await simplifyGeometry(bounded,.05);
assert.ok(triangles(bounded)<200000);assert.ok(triangles(boundedLod)<triangles(bounded)*.1);
MeshoptSimplifier.simplifyWithAttributes=nativeSimplify;
bounded.dispose();boundedLod.dispose();
console.log(`timing bounded fallback (~199k triangles): single synchronous WASM call ${synchronousMs.toFixed(1)} ms`);
console.log('ok worker failures fall back without changing counts; unavailable workers skip a >300k mesh with a quiet note');

globalThis.Worker=LodWorker;
let ticks=0,last=performance.now(),maxGap=0;
const heartbeat=setInterval(()=>{const now=performance.now();maxGap=Math.max(maxGap,now-last);last=now;ticks++;},10);
const started=performance.now(),heavyLod=await simplifyGeometry(heavy,.25);
clearInterval(heartbeat);
assert.ok(ticks>2,'page event loop remains live during heavy simplification');
assert.ok(triangles(heavyLod)<triangles(heavy)*.3);
console.log(`timing heavy 300k non-indexed mesh: ${(performance.now()-started).toFixed(0)} ms total; parent heartbeat max gap ${maxGap.toFixed(1)} ms; ${ticks} interactive ticks`);
heavyLod.dispose();heavy.dispose();delete globalThis.Worker;

// A real Texture clone shares THREE.Source. The derived canvas must not replace
// LOD0's source image, including when two mesh/material slots share one texture.
globalThis.requestIdleCallback = fn => setTimeout(fn, 0);
globalThis.cancelIdleCallback = clearTimeout;
const image = {width:4096, height:2048}, texture = new THREE.Texture(image);
const material = new THREE.MeshStandardMaterial({map:texture, normalMap:texture});
const source = new THREE.Group();
source.add(new THREE.Mesh(small, material), new THREE.Mesh(small, material));
source.children[1].position.x = 10;
const derived = [];
for (const level of [1,2]) {
  const result = await makeLod(source, level);
  const a = result.children[0], b = result.children[1], limit = LOD_TEXTURE_SIZES[level-1];
  assert.equal(a.material, b.material, 'shared material is cloned once per version');
  assert.equal(a.material.type, material.type, 'switch retains the same material type');
  assert.notEqual(a.material, material); assert.notEqual(a.material.map, texture);
  assert.equal(a.material.map, a.material.normalMap, 'shared map remains shared within the version');
  assert.equal(a.material.map.image.width, limit); assert.equal(a.material.map.image.height, limit/2);
  assert.notEqual(a.material.map.source, texture.source, 'derived textures own their source');
  assert.equal(texture.image, image, 'the original source image identity is untouched');
  assert.equal(texture.image.width,4096); assert.equal(texture.image.height,2048);
  assert.deepEqual(attrs(small),smallAttrs); assert.equal(triangles(a.geometry),12);
  assert.equal(b.position.x,10); derived.push(result);
}
console.log('ok LOD1/2 resample to 1024/512, original texture stays 4096, materials retain types and sharing');

function level() { return new THREE.Mesh(new THREE.BoxGeometry(2,2,2), material); }
const levels = [level(),level(),level()], high = tierModel(levels,'high');
assert.ok(high.isLOD);
const radius = new THREE.Box3().setFromObject(levels[0]).getBoundingSphere(new THREE.Sphere()).radius;
assert.equal(high.levels[1].distance,radius*LOD_NEAR_RADII);
assert.equal(high.levels[2].distance,radius*LOD_FAR_RADII);
const camera = new THREE.PerspectiveCamera();
function update(model,distance) { camera.position.set(distance,0,0); camera.updateMatrixWorld(true); model.updateMatrixWorld(true); model.update(camera); return model.getCurrentLevel(); }
assert.equal(update(high, radius),0);
assert.equal(update(high, radius*LOD_NEAR_RADII*1.2),1);
assert.equal(update(high, radius*LOD_FAR_RADII*1.2),2);
assert.equal(update(high, radius),0);
assert.equal(update(high, radius*LOD_FAR_RADII*1.2),2);
for(const row of high.levels) assert.equal(row.object.material,material,'LOD switching never replaces materials');
for(const [tier,distance,index] of [['low',0,2],['medium',radius,0],['medium',radius*100,1],['high',radius,0],['high',radius*12,1],['high',radius*30,2]])
  assert.equal(lodLevel(tier,distance,radius),index);
const medium = tierModel([level(),level(),level()],'medium');
assert.equal(medium.levels.length,2); assert.equal(update(medium,radius*100),1);
const lowLevels=[level(),level(),level()]; assert.equal(tierModel(lowLevels,'low'),lowLevels[2]);
console.log('ok tier choices use radius constants, actual THREE.LOD switches near/mid/far twice with unchanged material objects/types');

const controller = new AbortController(); controller.abort();
await assert.rejects(makeLod(source,1,controller.signal), e=>e.cancelled === true);
assert.throws(()=>idle(controller.signal),e=>e.cancelled === true);
let sourceDisposals=0; small.addEventListener('dispose',()=>sourceDisposals++);
const inFlight = new AbortController();
globalThis.requestIdleCallback = fn => setTimeout(fn,1000);
const interrupted = makeLod(source,1,inFlight.signal); inFlight.abort();
await assert.rejects(interrupted,e=>e.cancelled === true);
assert.equal(sourceDisposals,0); assert.equal(source.children[0].geometry,small);
assert.equal(source.children[0].material,material); assert.equal(texture.image,image);
console.log('ok pre-abort and idle cancellation preserve original geometry, materials and image');

// Exercise the actual imported model cache and clone path with embedded glTF.
const {rememberImport,loadModel} = await import(file('static/twin/twin_library.js'));
window.location={href:'http://house.test/house/editor'};window.chfBase='../';
globalThis.ProgressEvent ||= class { constructor(type,values) { Object.assign(this,values); } };
const positions=new Float32Array([-1,0,0,1,0,0,0,2,1]);
const doc={asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0},material:0}]}],
 buffers:[{uri:'data:application/octet-stream;base64,'+Buffer.from(positions.buffer).toString('base64'),byteLength:positions.byteLength}],
 bufferViews:[{buffer:0,byteLength:positions.byteLength}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[-1,0,0],max:[1,2,1]}],materials:[{pbrMetallicRoughness:{baseColorFactor:[1,1,1,1]}}]};
const nativeFetch=globalThis.fetch;let requests=0;
globalThis.fetch=async input=>{
 const url=typeof input==='string'?input:input.url;
 if(url.startsWith('data:')||url.startsWith('blob:'))return nativeFetch(input);
 requests++;return new Response(JSON.stringify(doc));
};
const id='import-'+'b'.repeat(32);rememberImport({id,kind:'car',model:'car.gltf',files:{'car.gltf':true}});
const [carA,carB]=await Promise.all([loadModel(id,{},undefined,{shared:true}),loadModel(id,{},undefined,{shared:true})]);
assert.ok(carA&&carB);assert.notEqual(carA,carB);assert.equal(requests,1);
let meshA,meshB;carA.traverse(o=>{if(o.isMesh)meshA=o;});carB.traverse(o=>{if(o.isMesh)meshB=o;});
assert.notEqual(meshA,meshB);assert.equal(meshA.geometry,meshB.geometry);assert.equal(meshA.material,meshB.material);
carA.position.set(5,0,10);carA.rotation.y=.7;assert.equal(carB.position.x,0);assert.equal(carB.rotation.y,0);
console.log('ok two cars load one import once, clone scene transforms, share actual geometry and material objects');
const partial='import-'+'c'.repeat(32);rememberImport({id:partial,kind:'car',model:'car.gltf',triangles:570138,size:[2,2,1],lods:[{name:'lod1.glb'}],files:{'car.gltf':true,'lod1.glb':true}});
requests=0;const standIn=await loadModel(partial,{},undefined,{tier:'low'});
assert.equal(standIn.userData.heavyStandIn,true);assert.equal(requests,0,'a missing LOD2 never downloads the original on Low');
const farOnly=tierModel([level(),null,level()],'high');
assert.equal(farOnly.levels.length,2);assert.equal(update(farOnly,radius*100),1);
console.log('ok partial LOD sets keep Low stand-in and High can use an available far version');

// The real building path must retain THREE.LOD's hierarchy rather than flatten
// all three versions into a static batch (which would draw them together).
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const buildingPlan=structuredClone(config.flat), buildingKit=config.kit;
const building=buildingPlan.buildings.find(b=>b.openings.some(o=>o.wall&&o.state!=='ghost'));
const opening=building.openings.find(o=>o.wall&&o.state!=='ghost');
const room=building.rooms.find(r=>r.state!=='ghost');
const lodId='import-'+'c'.repeat(32);
rememberImport({id:lodId,kind:'car',model:'original.gltf',files:{'original.gltf':true,'lod1.glb':true,'lod2.glb':true},
 lods:[{name:'lod1.glb',triangles:1,bytes:1},{name:'lod2.glb',triangles:1,bytes:1}]});
const derivedDoc=structuredClone(doc);derivedDoc.nodes[0].translation=[0,0,-.5];
function binaryModel(json){
 const raw=Buffer.from(JSON.stringify(json));const size=(raw.length+3)&~3;
 const bytes=Buffer.alloc(size+20,32);bytes.write('glTF');bytes.writeUInt32LE(2,4);bytes.writeUInt32LE(bytes.length,8);
 bytes.writeUInt32LE(size,12);bytes.writeUInt32LE(0x4e4f534a,16);raw.copy(bytes,20);return bytes;
}
const binary=binaryModel(derivedDoc), lodFetched=[];
globalThis.fetch=async input=>{
 const url=typeof input==='string'?input:input.url;
 if(url.startsWith('data:')||url.startsWith('blob:'))return nativeFetch(input);
 lodFetched.push(url);return new Response(url.includes('.glb')?binary:JSON.stringify(doc));
};
opening.model=lodId;
building.items ||= [];
building.items.push({id:'lod-floor-car',asset:lodId,object_kind:'car',state:'settled',host:{floor:room.id,u:.5,v:.5}});
const openingSize=[opening.width,opening.head,opening.sill];
const built=buildTwin(buildingPlan,buildingKit,'high',{viewing:true});await built.ready;
const retained=[];built.root.traverse(o=>{if(o.isLOD)retained.push(o);});
assert.equal(retained.length,3,'full/cut opening domains and floor item retain separate LOD hierarchies');
for(const pieceId of [opening.id,'lod-floor-car']){
 const key=`${building.id}:${pieceId}`, meshes=built.pieces.get(key);
 assert.equal(meshes?.length,pieceId===opening.id?6:3,`${key} registers all three model levels in each viewing domain`);
 assert.ok(built.pieceBounds.has(key),`${key} retains bounds`);
 assert.ok(built.pickObjects.has(key),`${key} retains its selectable proxy`);
 for(const mesh of meshes){
  let ancestor=mesh.parent;while(ancestor&&!ancestor.isLOD)ancestor=ancestor.parent;
  assert.ok(ancestor,`${key} mesh stays beneath THREE.LOD through mergeStatic`);
  assert.equal(mesh.userData.modelLod,true);
 }
}
assert.deepEqual([opening.width,opening.head,opening.sill],openingSize);
assert.equal(lodFetched.filter(u=>u.includes('original.gltf')).length,1);
assert.equal(lodFetched.filter(u=>u.includes('lod1.glb')).length,1);
assert.equal(lodFetched.filter(u=>u.includes('lod2.glb')).length,1);
built.root.updateMatrixWorld(true);
for(const model of retained){
 const at=new THREE.Vector3().setFromMatrixPosition(model.matrixWorld), far=model.levels[2].distance*2;
 camera.position.copy(at).add(new THREE.Vector3(far,0,0));camera.updateMatrixWorld(true);model.update(camera);
 assert.equal(model.getCurrentLevel(),2);
 assert.equal(model.levels[0].object.visible,false);assert.equal(model.levels[1].object.visible,false);assert.equal(model.levels[2].object.visible,true);
 let shownMeshes=0;model.traverseVisible(o=>{if(o.isMesh)shownMeshes++;});assert.equal(shownMeshes,1);
}
console.log('ok actual buildTwin retains opening/item LOD subtrees, selective level visibility, piece identity/bounds/proxies, and one fetch per GLB');

// Follow the parked-car path: loadModel builds THREE.LOD, then the live layer
// clones it and placeCarModel supplies the parking translation and rotation.
const {placeCarModel}=await import(file('static/twin/live/cars.js'));
function checkParkedCar(source) {
  const clone=source.clone(true), parked=placeCarModel(clone,{at:[12,-24,3],rotation:37,width:9,depth:18});
  assert.ok(clone.isLOD); assert.equal(clone.levels.length,3);
  assert.equal(clone.levels[0].distance,0);
  const carRadius=new THREE.Box3().setFromObject(source.levels[0].object).getBoundingSphere(new THREE.Sphere()).radius;
  assert.equal(clone.levels[1].distance,carRadius*LOD_NEAR_RADII);
  assert.equal(clone.levels[2].distance,carRadius*LOD_FAR_RADII);
  assert.ok(clone.levels.slice(1).every(l=>l.hysteresis===LOD_HYSTERESIS));
  assert.deepEqual(parked.scale.toArray(),[1,1,1]);
  parked.updateMatrixWorld(true);
  const centre=clone.getWorldPosition(new THREE.Vector3()),near=clone.levels[1].distance,far=clone.levels[2].distance;
  const resources=clone.levels.map(l=>{let mesh;l.object.traverse(o=>{if(o.isMesh)mesh=o;});return [mesh,mesh.geometry,mesh.material];});
  for(const [distance,expected] of [[near*.5,0],[(near+far)*.5,1],[far*1.5,2],[near*.5,0]]) {
    camera.position.copy(centre).add(new THREE.Vector3(0,distance*.25,distance));camera.updateMatrixWorld(true);
    clone.update(camera);assert.equal(clone.getCurrentLevel(),expected);
    assert.deepEqual(clone.levels.map(l=>l.object.visible),[0,1,2].map(i=>i===expected));
  }
  for(const [mesh,geometry,material] of resources){assert.equal(mesh.geometry,geometry);assert.equal(mesh.material,material);}
  return clone;
}
checkParkedCar(await loadModel(lodId,{},undefined,{tier:'high',shared:true}));
console.log('ok real car load/clone/parking path selects LOD0/1/2/0 at near/mid/far/near with original resources');

const lateId='import-'+'d'.repeat(32);
rememberImport({id:lateId,kind:'car',model:'original.gltf',files:{'original.gltf':true,'lod1.glb':true,'lod2.glb':true},
 lods:[{name:'lod1.glb'},{name:'lod2.glb'}]});
let releaseOriginal;
const originalGate=new Promise(resolve=>{releaseOriginal=resolve;});
globalThis.fetch=async input=>{
 const url=typeof input==='string'?input:input.url;
 if(url.startsWith('data:')||url.startsWith('blob:'))return nativeFetch(input);
 if(url.includes(lateId)&&url.endsWith('original.gltf'))await originalGate;
 return new Response(url.includes('.glb')?binary:JSON.stringify(doc));
};
// Advance only the loader's optional-asset readiness budget; the real parse,
// late callback, LOD builder and car placement remain production code.
const nativeTimeout=globalThis.setTimeout;
globalThis.setTimeout=(fn,ms,...args)=>nativeTimeout(fn,ms===15000?25:ms,...args);
let deliverLate;
const lateCar=new Promise(resolve=>{deliverLate=resolve;});
try {
  assert.equal(await loadModel(lateId,{},deliverLate,{tier:'high',shared:true}),null,'late LOD0 initially leaves the icon fallback');
  releaseOriginal();
  const arrived=await Promise.race([lateCar,new Promise((_,reject)=>nativeTimeout(()=>reject(new Error('late LOD0 was not delivered')),1000))]);
  checkParkedCar(arrived);
} finally {globalThis.setTimeout=nativeTimeout;}
console.log('ok late LOD0 arrival builds ordered real car LOD levels and switches near/mid/far/near');
assert.deepEqual(escaped,[]); assert.deepEqual(domErrors,[]);
'''


if __name__ == '__main__':
    app = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(app))
    from services.twin_model_bridge import assemble, flatten
    fixture = json.loads((app / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text())
    kit = json.loads((app / 'twin_kits/modern_farmhouse.json').read_text())
    kit['manifest'] = {}
    sys.exit(run(DRIVER, {'flat': flatten(assemble(fixture)[0]), 'kit': kit}, prefix='.model_lods_', timeout=280))
