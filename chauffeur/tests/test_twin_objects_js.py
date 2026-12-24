"""Real three.js/GLTFLoader geometry, the shared schema, handles and history."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from test_twin_drag_js import DRIVER as BASE

DRIVER = BASE.split('const {createDrag, piecesOnMovedJoints}')[0] + r"""
const THREE = await import(three);
const objects = await import(file('static/twin/objects.js'));
window.twinObjectSchema = JSON.parse(readFileSync(root + '/static/twin/object_schema.json'));
const { GLTFLoader } = await import(file('static/vendor/three-r187/addons/loaders/GLTFLoader.js'));
globalThis.ProgressEvent = class {constructor(type, values){this.type=type;Object.assign(this,values);}};
const vertices = new Float32Array([-1,0,-.1,1,0,-.1,0,2,.1]);
const documentGLTF = {asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
  meshes:[{primitives:[{attributes:{POSITION:0}}]}], buffers:[{uri:'data:application/octet-stream;base64,'+Buffer.from(vertices.buffer).toString('base64'),byteLength:36}],
  bufferViews:[{buffer:0,byteLength:36}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[-1,0,-.1],max:[1,2,.1]}]};
const loaded = await new GLTFLoader().parseAsync(JSON.stringify(documentGLTF),'');
const normal = objects.normaliseModel(loaded.scene);
const box = new THREE.Box3().setFromObject(normal), size = box.getSize(new THREE.Vector3());
const near=(a,b)=>assert.ok(Math.abs(a-b)<.00001,`${a} near ${b}`);
near(box.min.y,0);near(box.min.x+box.max.x,0);near(box.min.z+box.max.z,0);near(size.y,2);
assert.equal(objects.modelBudget(normal,{resizeTextures:false}).triangles,1);
assert.equal(objects.suggestKind([.9,2.1,.1]),'door');
assert.equal(objects.suggestKind([1.4,1,.1]),'window');
assert.equal(objects.suggestKind([1,1,1]),'furniture');
const fitted = objects.fitOpening(normal,4,7,.25);
{
  const source = () => new THREE.Mesh(new THREE.BoxGeometry(2, 3, .2));
  const reference = objects.fitOpening(source(), 4, 7, .25);
  const lod = new THREE.LOD();
  const full = source();
  lod.addLevel(full, 0);
  lod.addLevel(new THREE.Mesh(new THREE.BoxGeometry(8, 12, 1).translate(3, 4, 2)), 50);
  const fittedLOD = objects.fitOpening(lod, 4, 7, .25);
  const box = mesh => new THREE.Box3().setFromObject(mesh);
  fittedLOD.updateMatrixWorld(true);
  reference.updateMatrixWorld(true);
  assert.deepEqual(box(full), box(reference), 'the far LOD does not move or scale the opening');
}
const fitBox = new THREE.Box3().setFromObject(fitted), dimensions = fitBox.getSize(new THREE.Vector3());
near(dimensions.x,4);near(dimensions.y,7);near(dimensions.z,.2*((4/2+7/2)/2));near(fitBox.min.y,0);
// A leaf hinged at a thin jamb contaminates that strip; with two open sashes
// both jamb strips are contaminated and the head must locate the wall plane.
for (const bifold of [false, true]) for (const swing of [1, -1]) for (const turned of [false, true]) {
  const source = new THREE.Group(), frame = [];
  source.position.set(3, 4, 5);
  if (turned) { source.rotation.y = Math.PI; source.scale.set(1.25, .8, 1.5); }
  for (const x of [-.43, .43]) {
    const jamb = new THREE.Mesh(new THREE.BoxGeometry(.04, 2, .1));
    jamb.position.set(x, 1, 0); source.add(jamb); frame.push(jamb);
  }
  const head = new THREE.Mesh(new THREE.BoxGeometry(.9, .04, .1));
  head.position.set(0, 1.98, 0); source.add(head); frame.push(head);
  for (const x of bifold ? [-.41, .41] : [-.41]) {
    const leaf = new THREE.Mesh(new THREE.BoxGeometry(.8, 1.84, .04));
    leaf.rotation.y = -Math.PI / 2; leaf.position.set(x, .94, .4); source.add(leaf);
  }
  const fitted = objects.fitOpening(source, 3, 7, .33);
  fitted.scale.z *= swing; fitted.updateMatrixWorld(true);
  const frameBox = new THREE.Box3();
  frame.forEach(mesh => frameBox.union(new THREE.Box3().setFromObject(mesh)));
  assert.ok(Math.abs(frameBox.getCenter(new THREE.Vector3()).z) < .001,
    `thin-jamb ${bifold ? 'bifold' : 'door'} frame centred within 1 mm; swing=${swing}, transformed=${turned}`);
}
console.log('ok thin jamb, outward bifold head, mirrored swing and transformed source centring');
// Jambs locate the wall plane even when an open leaf dominates the depth.
for (const swing of [1, -1]) {
  const source = new THREE.Group(), authored = new THREE.Group();
  authored.position.set(3, 4, 5); source.add(authored);
  const jambs = [-.475, .475].map(x => {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(.05, 2, .1));
    mesh.position.set(x, 1, 0); authored.add(mesh); return mesh;
  });
  const leaf = new THREE.Mesh(new THREE.BoxGeometry(.8, 1.9, .04));
  leaf.rotation.y = -Math.PI/2; leaf.position.set(-.35, 1, .4); authored.add(leaf);
  const open = objects.fitOpening(source, 3, 7, .33);
  open.scale.z *= swing; open.updateMatrixWorld(true);
  const frameBox = new THREE.Box3(); jambs.forEach(j => frameBox.union(new THREE.Box3().setFromObject(j)));
  assert.ok(Math.abs(frameBox.getCenter(new THREE.Vector3()).z) < .001, 'jamb slab centred within 1 mm, including mirrored swing');
  const leafBox = new THREE.Box3().setFromObject(leaf), openBox = new THREE.Box3().setFromObject(open);
  assert.ok(Math.max(Math.abs(leafBox.min.z), Math.abs(leafBox.max.z)) > .33/2, 'leaf reaches past wall face');
  near(openBox.getSize(new THREE.Vector3()).z, .85*((3+7/2)/2));
  near(openBox.getSize(new THREE.Vector3()).x, 3); near(openBox.min.y, 0);
}
const flatModel = new THREE.Mesh(new THREE.BoxGeometry(1, 2, .1));
const flatFit = new THREE.Box3().setFromObject(objects.fitOpening(flatModel, 3, 7, .33));
near(flatFit.getSize(new THREE.Vector3()).x, 3); near(flatFit.getSize(new THREE.Vector3()).y, 7);
near(flatFit.min.y, 0); near(flatFit.min.z + flatFit.max.z, 0);
assert.deepEqual(Object.keys(objects.propertyFields({object_kind:'lamp'})).sort(),[...Object.keys(window.twinObjectSchema.common),...Object.keys(window.twinObjectSchema.kinds.lamp)].sort());
assert.deepEqual(objects.propertyValue({},'visible_in'),['viewer','editor']);
const shared = new THREE.MeshStandardMaterial({color:'#ffffff'}), chair = new THREE.Mesh(new THREE.BoxGeometry(1,1,1),shared);
objects.applyObject(chair,{scale:1.5,rotation:90,pitch:15,roll:10,tint:'#224466',casts_shadow:false},{units:1});
near(chair.scale.x,1.5);near(chair.rotation.y,Math.PI/2);assert.equal(chair.castShadow,false);
assert.equal(shared.color.getHexString(),'ffffff');assert.equal(chair.material.color.getHexString(),'224466');
console.log('ok glTF metres, bottom-centre, budget, kind suggestion, opening fit, schema and isolated material properties');

// Exercise the actual import loader including its URL authentication for a
// nested glTF and relative buffer, rather than just calling the geometry helper.
const {rememberImport,loadModel,forgetImport,disposeObject} = await import(file('static/twin/twin_library.js'));
window.location={href:'http://house.test/ingress/house/editor'};window.chfBase='/ingress/';
window.chfAuthUrl=url=>url+(url.includes('?')?'&':'?')+'member_token=test';
const asset='import-'+ '1'.repeat(32), doc=structuredClone(documentGLTF);doc.buffers[0].uri='../mesh.bin';
rememberImport({id:asset,model:'nested/model.gltf',files:{'nested/model.gltf':true,'mesh.bin':true}});
const fetched=[];globalThis.fetch=async input=>{
 const url=typeof input==='string'?input:input.url;fetched.push(url);
 return new Response(url.includes('mesh.bin')?Buffer.from(vertices.buffer):JSON.stringify(doc),{status:200,headers:{'content-type':url.includes('mesh.bin')?'application/octet-stream':'model/gltf+json'}});
};
const imported=await loadModel(asset,{});assert.ok(imported);
assert.ok(fetched.some(u=>u.includes('/imports/'+asset+'/mesh.bin?member_token=test')));
near(new THREE.Box3().setFromObject(imported).min.y,0);
console.log('ok authenticated nested glTF import loads its included relative buffer');
// The real pages use a page-relative base ('../'): the model URL must resolve against the
// page, not the model's folder, or the loader refuses its own file (browser bug 2026-11-12).
window.location={href:'http://house.test/house/editor'};window.chfBase='../';
const relativeAsset='import-'+'2'.repeat(32);
rememberImport({id:relativeAsset,model:'nested/model.gltf',files:{'nested/model.gltf':true,'mesh.bin':true}});
fetched.length=0;
assert.ok(await loadModel(relativeAsset,{}),'a page-relative base still loads the import');
assert.ok(fetched.some(u=>u.includes('/imports/'+relativeAsset+'/nested/model.gltf')),fetched.join(' '));
window.location={href:'http://house.test/ingress/house/editor'};window.chfBase='/ingress/';
console.log('ok a page-relative base loads an import');

// Heavy stand-in loader branches (early metadata shortcut + cached-model fallback)
// must present the same copy frame as the full model so lamp light points and drawn
// bounds agree under size fix, fix turn, and rotated + mirrored placements.
{
  const makeGltf = (min, max) => {
    const [x0, y0, z0] = min, [x1, y1, z1] = max;
    const verts = new Float32Array([
      x0, y0, z0, x1, y0, z0, x1, y0, z1,  x0, y0, z0, x1, y0, z1, x0, y0, z1,
      x0, y1, z0, x1, y1, z1, x1, y1, z0,  x0, y1, z0, x0, y1, z1, x1, y1, z1,
    ]);
    return {
      asset: { version: '2.0' }, scene: 0, scenes: [{ nodes: [0] }], nodes: [{ mesh: 0 }],
      meshes: [{ primitives: [{ attributes: { POSITION: 0 }, material: 0 }] }],
      materials: [{ pbrMetallicRoughness: { baseColorFactor: [1, 1, 1, 1] } }],
      buffers: [{ uri: 'data:application/octet-stream;base64,' + Buffer.from(verts.buffer).toString('base64'), byteLength: verts.byteLength }],
      bufferViews: [{ buffer: 0, byteLength: verts.byteLength }],
      accessors: [{ bufferView: 0, componentType: 5126, count: 12, type: 'VEC3', min, max }],
    };
  };
  const unitDoc = makeGltf([-0.5, 0, -0.5], [0.5, 1, 0.5]);
  const asymDoc = makeGltf([-0.5, 0, -1], [0.5, 1, 1]);
  const earlyId = 'import-' + 'a'.repeat(32);
  const fallbackId = 'import-' + 'b'.repeat(32);
  const asymTurnId = 'import-' + 'c'.repeat(32);
  const asymTurnFallbackId = 'import-' + 'd'.repeat(32);
  const asymPlainId = 'import-' + 'e'.repeat(32);
  const lampAnchors = [{ id: 'bulb', kind: 'light', at: [0.25, 0.5, 0.1], dir: [0, -1, 0] }];
  const lampFix = { height_m: 2, turn: 90 };
  rememberImport({ id: earlyId, kind: 'furniture', model: 'lamp.gltf', files: { 'lamp.gltf': true }, triangles: 300001, size: [1, 1, 1], fix: lampFix, anchors: lampAnchors });
  rememberImport({ id: fallbackId, kind: 'furniture', model: 'lamp.gltf', files: { 'lamp.gltf': true }, triangles: 300001, fix: lampFix, anchors: lampAnchors });
  rememberImport({ id: asymTurnId, kind: 'furniture', model: 'asym.gltf', files: { 'asym.gltf': true }, triangles: 300001, size: [1, 1, 2], fix: lampFix });
  rememberImport({ id: asymTurnFallbackId, kind: 'furniture', model: 'asym.gltf', files: { 'asym.gltf': true }, triangles: 300001, fix: lampFix });
  rememberImport({ id: asymPlainId, kind: 'furniture', model: 'asym.gltf', files: { 'asym.gltf': true }, triangles: 300001, size: [1, 1, 2], fix: { height_m: 2, turn: 0 } });
  const prevFetch = globalThis.fetch, modelFetches = [];
  globalThis.fetch = async input => {
    const url = typeof input === 'string' ? input : input.url;
    if (url.startsWith('data:')) return new Response(Buffer.from(url.split(',')[1], 'base64'));
    modelFetches.push(url);
    const body = url.includes('asym.gltf') ? asymDoc : unitDoc;
    return new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'model/gltf+json' } });
  };
  const nearV = (a, b, eps = 1e-6) => b.forEach((v, i) => assert.ok(Math.abs(a[i] - v) <= eps, `${a} != ${b}`));
  const { LampRecords, bindLampRecords } = await import(file('static/twin/lamp_records.js'));
  // What a builder does with a lamp it has placed: its record goes to the registry of the group it stands in.
  const placeLamp = (group, model, piece, id) => {
    const records = new LampRecords();
    bindLampRecords(group, records); records.set(id, objects.lampRecord(model, piece, id)); group.add(model);
  };
  const worldLightOf = root => {
    let found = null;
    root.traverse(o => {
      if (o.isMesh && o.material?.userData?.objectLight && !found) found = objects.objectLightAt(o, o.material.userData.objectLight);
    });
    assert.ok(found, 'lamp has an objectLightAt position');
    return found.toArray();
  };
  try {
    // 1. Exact review probe: size [1,1,1], fix {height_m:2, turn:90}, anchor [0.25,0.5,0.1], rotation 0, units 1 -> [0.2, 1, -0.5]
    const fullProbe = await loadModel(earlyId, {}, undefined, { tier: 'high' });
    modelFetches.length = 0;
    const earlyProbe = await loadModel(earlyId, {}, undefined, { tier: 'low' });
    assert.equal(earlyProbe.userData.heavyStandIn, true);
    assert.equal(modelFetches.length, 0, 'early stand-in skips model fetch');
    const fallbackProbe = await loadModel(fallbackId, {}, undefined, { tier: 'low' });
    assert.equal(fallbackProbe.userData.heavyStandIn, true);
    for (const [label, m] of [['full', fullProbe], ['early', earlyProbe], ['fallback', fallbackProbe]]) {
      const probe = { id: 'probe-' + label, object_kind: 'lamp', emissive: true, rotation: 0 };
      objects.applyObject(m, probe, { units: 1 });
      placeLamp(new THREE.Group(), m, probe, probe.id);
      m.updateMatrixWorld(true);
      nearV(worldLightOf(m), [0.2, 1, -0.5], 1e-6);
      disposeObject(m);
    }

    // 2. Rotated + mirrored + scaled placement inside a transformed host: both stand-in branches match full model.
    const piece = { id: 'lamp-rm', object_kind: 'lamp', emissive: true, scale: 1.5, scale_axes: [1.2, 0.8, 0.9], mirror_x: true, mirror_y: false, rotation: 37, pitch: 12, roll: -8 };
    const placeAndRead = m => {
      const host = new THREE.Group();
      host.scale.setScalar(.3048); host.position.set(3, 1, -4); host.rotation.y = Math.PI / 5;
      objects.applyObject(m, piece, { id: 'b:lamp-rm' });
      m.position.set(2, 0.5, -3);
      placeLamp(host, m, piece, 'b:lamp-rm'); host.updateMatrixWorld(true);
      const pt = worldLightOf(m);
      disposeObject(m);
      return pt;
    };
    const fullPt = placeAndRead(await loadModel(earlyId, {}, undefined, { tier: 'high' }));
    const earlyPt = placeAndRead(await loadModel(earlyId, {}, undefined, { tier: 'low' }));
    const fallbackPt = placeAndRead(await loadModel(fallbackId, {}, undefined, { tier: 'low' }));
    nearV(earlyPt, fullPt, 1e-6);
    nearV(fallbackPt, fullPt, 1e-6);

    // 3. Non-lamp asymmetric object: early & fallback stand-ins draw with the same bounds as the full model
    // both before and after applyObject (with turn: 90 preserved and turn: 0 unchanged).
    const boxMetrics = m => {
      m.updateMatrixWorld(true);
      const b = new THREE.Box3().setFromObject(m);
      return [...b.min.toArray(), ...b.max.toArray()];
    };
    for (const [id, fbId] of [[asymTurnId, asymTurnFallbackId], [asymPlainId, null]]) {
      const fullA = await loadModel(id, {}, undefined, { tier: 'high' });
      const earlyA = await loadModel(id, {}, undefined, { tier: 'low' });
      const fbA = fbId ? await loadModel(fbId, {}, undefined, { tier: 'low' }) : null;
      nearV(boxMetrics(earlyA), boxMetrics(fullA), 1e-5);
      if (fbA) nearV(boxMetrics(fbA), boxMetrics(fullA), 1e-5);
      const nonLamp = { id: 'box', scale: 1.25, rotation: 30, mirror_x: true };
      for (const m of [fullA, earlyA, ...(fbA ? [fbA] : [])]) {
        objects.applyObject(m, nonLamp, { units: 1 });
        m.position.set(4, 0, -2);
      }
      nearV(boxMetrics(earlyA), boxMetrics(fullA), 1e-5);
      if (fbA) nearV(boxMetrics(fbA), boxMetrics(fullA), 1e-5);
      for (const m of [fullA, earlyA, ...(fbA ? [fbA] : [])]) disposeObject(m);
    }
  } finally {
    globalThis.fetch = prevFetch;
    for (const id of [earlyId, fallbackId, asymTurnId, asymTurnFallbackId, asymPlainId]) forgetImport(id);
  }
  console.log('ok heavy stand-in branches match full model light point and drawn bounds under fix turn and mirrored placement');
}

// Lamp objects with model record glow part keys light and tag only glow parts,
// splitting shared materials; lamps without a glow list keep lighting all parts.
{
  const makeLamp = ({ sharedMat = false, glow = undefined, anchors = [{ id: 'bulb', kind: 'light', at: [0, 1.2, 0], dir: [0, -1, 0] }] } = {}) => {
    const root = new THREE.Group();
    const poleMat = new THREE.MeshStandardMaterial({ color: '#886644' });
    poleMat.userData.partKey = 'Brass';
    const shadeMat = sharedMat ? poleMat : new THREE.MeshStandardMaterial({ color: '#eeddcc' });
    if (!sharedMat) shadeMat.userData.partKey = 'Shade';
    const pole = new THREE.Mesh(new THREE.BoxGeometry(0.1, 1.5, 0.1), poleMat);
    pole.userData.partKey = 'Brass';
    const shade = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.3, 0.3), shadeMat);
    shade.userData.partKey = 'Shade';
    root.add(pole, shade);
    root.userData.modelRecord = { ...(glow !== undefined ? { glow } : {}), anchors };
    return { root, pole, shade, poleMat, shadeMat };
  };

  // 1. glow: ['Shade'] -> only Shade is emissive + tagged; Pole stays authored (not cloned, not emissive, not tagged).
  {
    const { root, pole, shade, poleMat, shadeMat } = makeLamp({ glow: ['Shade'] });
    objects.applyObject(root, { id: 'floor-lamp', object_kind: 'lamp', emissive: true, emissive_color: '#ffd89a' }, { units: 1 });
    assert.equal(pole.material, poleMat, 'non-glow pole material stays authored and uncloned when no tint/shadow override');
    assert.equal(pole.material.userData.objectLight, undefined, 'pole carries no objectLight tag');
    assert.equal(pole.material.emissiveIntensity, 1, 'authored default emissiveIntensity untouched');
    assert.equal(pole.material.emissive.getHexString(), '000000', 'pole emissive stays black');
    assert.notEqual(shade.material, shadeMat, 'glow shade material is cloned');
    assert.equal(shade.material.emissive.getHexString(), 'ffd89a');
    assert.equal(shade.material.emissiveIntensity, 1);
    assert.equal(shade.material.userData.objectLight?.id, 'floor-lamp');
    assert.deepEqual(objects.lampRecord(root, { id: 'floor-lamp', object_kind: 'lamp' }, 'floor-lamp').lightAt, [0, 1.2, 0], 'the lamp record carries the anchor');
    assert.equal(shadeMat.userData.objectLight, undefined, 'original shade material untouched');
  }

  // 2. Shared material between Brass (non-glow) and Shade (glow): split so dark part does not glow.
  {
    const { root, pole, shade, poleMat } = makeLamp({ sharedMat: true, glow: ['Shade'] });
    objects.applyObject(root, { id: 'shared-lamp', object_kind: 'lamp', emissive: true, emissive_color: '#ffaa55' }, { units: 1 });
    assert.equal(pole.material, poleMat, 'non-glow part keeps uncloned shared material');
    assert.equal(pole.material.userData.objectLight, undefined, 'dark part has no objectLight');
    assert.equal(pole.material.emissive.getHexString(), '000000', 'dark part does not glow');
    assert.notEqual(shade.material, pole.material, 'shared material is split for glow part');
    assert.equal(shade.material.emissive.getHexString(), 'ffaa55');
    assert.equal(shade.material.userData.objectLight?.id, 'shared-lamp');
  }

  // 3. Shared material + tint: both parts get tinted independently, only glow part gets emissive + objectLight.
  {
    const { root, pole, shade, poleMat } = makeLamp({ sharedMat: true, glow: ['Shade'] });
    objects.applyObject(root, { id: 'tinted-lamp', object_kind: 'lamp', emissive: true, emissive_color: '#ffcc88', tint: '#808080' }, { units: 1 });
    assert.notEqual(pole.material, poleMat, 'non-glow part cloned for tint');
    assert.notEqual(shade.material, poleMat, 'glow part cloned for tint + glow');
    assert.notEqual(shade.material, pole.material, 'tinted non-glow and glow materials stay split');
    assert.equal(poleMat.color.getHexString(), '886644', 'original shared material color untouched');
    assert.notEqual(pole.material.color.getHexString(), '886644', 'pole material tinted');
    assert.equal(pole.material.color.getHexString(), shade.material.color.getHexString(), 'both parts receive tint');
    assert.equal(pole.material.userData.objectLight, undefined, 'tinted pole has no objectLight');
    assert.equal(pole.material.emissive.getHexString(), '000000', 'tinted pole does not glow');
    assert.equal(shade.material.emissive.getHexString(), 'ffcc88', 'tinted shade glows');
    assert.equal(shade.material.userData.objectLight?.id, 'tinted-lamp');
  }

  // 4. No glow list (undefined or empty []) -> all materials emissive + tagged (today's behaviour).
  for (const glowVal of [undefined, []]) {
    const { root, pole, shade } = makeLamp({ glow: glowVal });
    objects.applyObject(root, { id: 'plain-lamp', object_kind: 'lamp', emissive: true, emissive_color: '#ffe0aa' }, { units: 1 });
    assert.equal(pole.material.userData.objectLight?.id, 'plain-lamp');
    assert.equal(shade.material.userData.objectLight?.id, 'plain-lamp');
    assert.equal(pole.material.emissive.getHexString(), 'ffe0aa');
    assert.equal(shade.material.emissive.getHexString(), 'ffe0aa');
  }
  console.log('ok lamp object glow list lights only glow parts, splits shared materials, preserves tint and no-glow fallback');
}

// Lamp with glow ['Shade'] + Shade material override (both model default and copy override):
// glow clone + emissive + objectLight must apply to the final resolved part materials without
// mutating the shared override material, in direct calls and in both buildTwin and buildYard
// (editor and viewer).
{
  const { applyPartMaterials, modelMaterialKit, kitMaterial, materialKey } = await import(file('static/twin/twin_library.js'));
  const { objectLightsOf } = await import(file('static/twin/bake/runtime.js'));
  const { buildTwin } = await import(file('static/twin/twin_generator.js'));
  registerHooks({
    resolve(spec, ctx, next) {
      if (spec === '@dgreenheck/ez-tree') return { url: data(`import {Group} from '${three}'; export class Tree extends Group {}`), shortCircuit: true };
      return next(spec, ctx);
    },
  });
  const { buildYard } = await import(file('static/twin/twin_yard.js'));

  const makeDirectLamp = (record) => {
    const root = new THREE.Group();
    const brassMat = new THREE.MeshStandardMaterial({ name: 'Brass', color: '#886644' });
    brassMat.userData.partKey = 'Brass';
    const shadeMat = new THREE.MeshStandardMaterial({ name: 'Shade', color: '#eeddcc' });
    shadeMat.userData.partKey = 'Shade';
    const brass = new THREE.Mesh(new THREE.BoxGeometry(0.1, 1.5, 0.1), brassMat);
    brass.userData.partKey = 'Brass';
    const shade = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.3, 0.3), shadeMat);
    shade.userData.partKey = 'Shade';
    root.add(brass, shade);
    root.userData.modelRecord = record;
    return { root, brass, shade, brassMat, shadeMat };
  };

  // Direct sequence: test both override sources (model default & copy override) and both call orders.
  for (const sourceKind of ['model-default', 'copy-override']) {
    for (const order of ['parts-then-object', 'object-then-parts']) {
      const matCache = new Map();
      const baseKit = {
        manifest: {
          linen: { kind: 'material', household: true, revision: 1, params: { tint: '#e8dfd0', roughness: 0.9 } },
        },
        materials: {},
      };
      const roleMat = r => {
        const key = materialKey(baseKit.materials?.[r] || {}, r, 'high', baseKit.manifest);
        if (!matCache.has(key)) matCache.set(key, kitMaterial(r, baseKit, 'high'));
        return matCache.get(key);
      };
      const mKit = modelMaterialKit(baseKit, 'high', matCache, roleMat);
      const sharedLinen = mKit.modelMaterial('linen');
      const record = {
        id: `direct-${sourceKind}-${order}`,
        parts: [{ key: 'Brass', has_uv: true }, { key: 'Shade', has_uv: true }],
        materials: sourceKind === 'model-default' ? { Shade: { material: 'linen' } } : {},
        glow: ['Shade'],
        anchors: [{ id: 'bulb', kind: 'light', at: [0, 1.4, 0], dir: [0, -1, 0] }],
      };
      const copyMats = sourceKind === 'copy-override' ? { Shade: { material: 'linen' } } : {};

      const lamp1 = makeDirectLamp(record);
      const piece1 = { id: 'lamp-1', object_kind: 'lamp', emissive: true, emissive_color: '#ffd89a', tint: '#ccddee', casts_shadow: false };
      if (order === 'parts-then-object') {
        applyPartMaterials(lamp1.root, record, copyMats, mKit);
        objects.applyObject(lamp1.root, piece1, { units: 1, id: 'b:lamp-1' });
      } else {
        objects.applyObject(lamp1.root, piece1, { units: 1, id: 'b:lamp-1' });
        applyPartMaterials(lamp1.root, record, copyMats, mKit);
      }

      const found = objectLightsOf(lamp1.root, {});
      assert.equal(found.lights.length, 1, `${sourceKind}/${order}: exactly one object light`);
      assert.equal(found.lights[0].device, 'object:b:lamp-1');
      assert.equal(lamp1.brass.material.userData.objectLight, undefined, `${sourceKind}/${order}: Brass untagged`);
      assert.equal(lamp1.brass.material.emissive.getHexString(), '000000', `${sourceKind}/${order}: Brass dark`);
      assert.notEqual(lamp1.shade.material, sharedLinen, `${sourceKind}/${order}: Shade cloned from shared override`);
      assert.equal(lamp1.shade.material.userData.objectLight?.id, 'b:lamp-1');
      assert.equal(lamp1.shade.material.emissive.getHexString(), 'ffd89a');
      assert.equal(lamp1.shade.material.emissiveIntensity, 1);
      assert.equal(lamp1.shade.material.userData.castsShadow, false, `${sourceKind}/${order}: casts_shadow preserved`);
      assert.equal(lamp1.brass.material.userData.castsShadow, false);
      const expectedTinted = new THREE.Color('#e8dfd0').multiply(new THREE.Color('#ccddee')).getHexString();
      assert.equal(lamp1.shade.material.color.getHexString(), expectedTinted, `${sourceKind}/${order}: tint preserved on overridden shade`);
      assert.equal(sharedLinen.userData.objectLight, undefined, `${sourceKind}/${order}: shared override untagged`);
      assert.equal(sharedLinen.emissive.getHexString(), '000000', `${sourceKind}/${order}: shared override dark`);
      assert.equal(sharedLinen.color.getHexString(), 'e8dfd0', `${sourceKind}/${order}: shared override color untouched`);

      // A second lamp copy (turned off) and a non-lamp object using the same override do not glow.
      const lamp2 = makeDirectLamp(record);
      applyPartMaterials(lamp2.root, record, copyMats, mKit);
      objects.applyObject(lamp2.root, { id: 'lamp-2', object_kind: 'lamp', emissive: false, emissive_color: '#ffd89a' }, { units: 1, id: 'b:lamp-2' });
      assert.notEqual(lamp2.shade.material, sharedLinen);
      assert.notEqual(lamp2.shade.material, lamp1.shade.material);
      assert.equal(lamp2.shade.material.emissiveIntensity, 0, `${sourceKind}/${order}: second off lamp does not glow`);
      assert.equal(lamp2.shade.material.userData.objectLight?.id, 'b:lamp-2');

      const chair = makeDirectLamp(record);
      applyPartMaterials(chair.root, record, copyMats, mKit);
      objects.applyObject(chair.root, { id: 'chair-1', object_kind: 'furniture' }, { units: 1, id: 'b:chair-1' });
      assert.equal(chair.shade.material, sharedLinen, `${sourceKind}/${order}: non-lamp reuses shared override`);
      assert.equal(chair.shade.material.userData.objectLight, undefined);
      assert.equal(chair.shade.material.emissive.getHexString(), '000000');

      disposeObject(lamp1.root, { keepMaterials: new Set(matCache.values()) });
      disposeObject(lamp2.root, { keepMaterials: new Set(matCache.values()) });
      disposeObject(chair.root, { keepMaterials: new Set(matCache.values()) });
    }
  }

  // Real buildTwin and buildYard (editor & viewer) with a real two-part glTF lamp.
  const makeTwoPartLampGltf = () => {
    const verts = new Float32Array([
      -0.05, 0, -0.05,  0.05, 0, -0.05,  0, 1.2, 0.05,
      -0.2, 1.2, -0.2,  0.2, 1.2, -0.2,  0, 1.6, 0.2,
    ]);
    const uvs = new Float32Array([0, 0, 1, 0, 0.5, 1, 0, 0, 1, 0, 0.5, 1]);
    const buf = Buffer.concat([Buffer.from(verts.buffer), Buffer.from(uvs.buffer)]);
    return {
      asset: { version: '2.0' }, scene: 0, scenes: [{ nodes: [0, 1] }],
      nodes: [{ name: 'BrassNode', mesh: 0 }, { name: 'ShadeNode', mesh: 1 }],
      meshes: [
        { primitives: [{ attributes: { POSITION: 0, TEXCOORD_0: 2 }, material: 0 }] },
        { primitives: [{ attributes: { POSITION: 1, TEXCOORD_0: 3 }, material: 1 }] },
      ],
      materials: [
        { name: 'Brass', pbrMetallicRoughness: { baseColorFactor: [0.55, 0.4, 0.25, 1] } },
        { name: 'Shade', pbrMetallicRoughness: { baseColorFactor: [0.95, 0.9, 0.8, 1] } },
      ],
      buffers: [{ uri: 'data:application/octet-stream;base64,' + buf.toString('base64'), byteLength: buf.byteLength }],
      bufferViews: [
        { buffer: 0, byteOffset: 0, byteLength: 36 },
        { buffer: 0, byteOffset: 36, byteLength: 36 },
        { buffer: 0, byteOffset: 72, byteLength: 24 },
        { buffer: 0, byteOffset: 96, byteLength: 24 },
      ],
      accessors: [
        { bufferView: 0, componentType: 5126, count: 3, type: 'VEC3', min: [-0.05, 0, -0.05], max: [0.05, 1.2, 0.05] },
        { bufferView: 1, componentType: 5126, count: 3, type: 'VEC3', min: [-0.2, 1.2, -0.2], max: [0.2, 1.6, 0.2] },
        { bufferView: 2, componentType: 5126, count: 3, type: 'VEC2' },
        { bufferView: 3, componentType: 5126, count: 3, type: 'VEC2' },
      ],
    };
  };
  const lampDoc = makeTwoPartLampGltf();
  const prevFetch = globalThis.fetch;
  const lampAssetDefault = 'import-' + '6'.repeat(32);
  const lampAssetCopy = 'import-' + '7'.repeat(32);
  const baseParts = [{ key: 'Brass', has_uv: true }, { key: 'Shade', has_uv: true }];
  const lampAnchors = [{ id: 'bulb', kind: 'light', at: [0, 1.4, 0], dir: [0, -1, 0] }];
  rememberImport({
    id: lampAssetDefault, kind: 'furniture', model: 'lamp.gltf', files: { 'lamp.gltf': true },
    parts: baseParts, parts_version: 1, materials: { Shade: { material: 'linen' } },
    glow: ['Shade'], anchors: lampAnchors,
  });
  rememberImport({
    id: lampAssetCopy, kind: 'furniture', model: 'lamp.gltf', files: { 'lamp.gltf': true },
    parts: baseParts, parts_version: 1, materials: {},
    glow: ['Shade'], anchors: lampAnchors,
  });
  globalThis.fetch = async input => {
    const url = typeof input === 'string' ? input : input.url;
    if (url.startsWith('data:')) return new Response(Buffer.from(url.split(',')[1], 'base64'));
    return new Response(JSON.stringify(lampDoc), { status: 200, headers: { 'content-type': 'model/gltf+json' } });
  };
  try {
    const testKit = {
      ...structuredClone(kit),
      manifest: {
        linen: { kind: 'material', household: true, revision: 1, params: { tint: '#e8dfd0', roughness: 0.9 } },
        oak: { kind: 'material', household: true, revision: 1, params: { tint: '#8b5a2b', roughness: 0.7 } },
      },
    };
    const collectMeshes = root => { const out = []; root.traverse(o => { if (o.isMesh) out.push(o); }); return out; };
    const partKeysOfMesh = m => new Set([
      ...(m.userData.partKey ? [m.userData.partKey] : []),
      ...(m.geometry?.userData?.partKey ? [m.geometry.userData.partKey] : []),
      ...((m.userData.snapRanges || []).map(r => r.partKey).filter(Boolean)),
    ]);

    for (const [label, assetId, copyOverride] of [
      ['model-default', lampAssetDefault, undefined],
      ['copy-override', lampAssetCopy, { Shade: { material: 'linen' } }],
    ]) {
      for (const viewing of [false, true]) {
        const mode = viewing ? 'viewer' : 'editor';

        // 1. buildTwin: one glowing lamp + one non-lamp using the same Shade override
        const housePlan = {
          units: 'ft', materials: {}, site: {},
          buildings: [{
            id: 'b1', position: [0, 0], levels: [{ id: 'L1', elevation: 0, ceiling: 9 }],
            walls: [], openings: [], roof: { sections: [] },
            rooms: [{ id: 'r1', level: 'L1', state: 'settled', polygon: [[0, 0], [12, 0], [12, 12], [0, 12]] }],
            items: [
              { id: 'lamp-a', asset: assetId, object_kind: 'lamp', emissive: true, emissive_color: '#ffd89a', state: 'settled', host: { floor: 'r1', u: 0.3, v: 0.5 }, ...(copyOverride ? { model_materials: copyOverride } : {}) },
              { id: 'prop-a', asset: assetId, object_kind: 'furniture', state: 'settled', host: { floor: 'r1', u: 0.7, v: 0.5 }, ...(copyOverride ? { model_materials: copyOverride } : {}) },
            ],
          }],
        };
        const twin = buildTwin(housePlan, testKit, 'high', { viewing });
        await twin.ready;
        const twinLights = objectLightsOf(twin.root, {}).lights;
        assert.equal(twinLights.length, 1, `buildTwin/${label}/${mode}: exactly one object light`);
        assert.equal(twinLights[0].device, 'object:b1:lamp-a');
        const twinMeshes = collectMeshes(twin.root);
        const taggedTwin = twinMeshes.filter(m => m.material?.userData?.objectLight);
        assert.ok(taggedTwin.length > 0, `buildTwin/${label}/${mode}: tagged shade mesh exists`);
        for (const m of taggedTwin) {
          assert.deepEqual([...partKeysOfMesh(m)], ['Shade'], `buildTwin/${label}/${mode}: only Shade tagged`);
          assert.equal(m.material.emissive.getHexString(), 'ffd89a');
          assert.equal(m.material.emissiveIntensity, 1);
        }
        const sharedTwinLinen = [...twin.materials.values()].find(m => m.userData.materialId === 'linen');
        assert.ok(sharedTwinLinen, `buildTwin/${label}/${mode}: shared linen material exists`);
        assert.equal(sharedTwinLinen.userData.objectLight, undefined, `buildTwin/${label}/${mode}: shared linen untagged`);
        assert.equal(sharedTwinLinen.emissive.getHexString(), '000000', `buildTwin/${label}/${mode}: shared linen dark`);
        const propMeshes = twin.pieces.get('b1:prop-a') || [];
        assert.ok(propMeshes.length > 0, `buildTwin/${label}/${mode}: non-lamp piece rendered`);
        for (const m of propMeshes) {
          assert.equal(m.material.userData.objectLight, undefined, `buildTwin/${label}/${mode}: non-lamp untagged`);
          assert.equal(m.material.emissive.getHexString(), '000000', `buildTwin/${label}/${mode}: non-lamp dark`);
        }

        // Rebuild with a second lamp (emissive: false) sharing the same override & reusing materials.
        const housePlan2 = structuredClone(housePlan);
        housePlan2.buildings[0].items.push({
          id: 'lamp-b', asset: assetId, object_kind: 'lamp', emissive: false, emissive_color: '#ffd89a', state: 'settled',
          host: { floor: 'r1', u: 0.5, v: 0.8 }, ...(copyOverride ? { model_materials: copyOverride } : {}),
        });
        const twin2 = buildTwin(housePlan2, testKit, 'high', { viewing, reuseMaterials: twin.materials });
        await twin2.ready;
        const lampAMats = (twin2.pieces.get('b1:lamp-a') || []).map(m => m.material).filter(m => m.userData.objectLight);
        const lampBMats = (twin2.pieces.get('b1:lamp-b') || []).map(m => m.material).filter(m => m.userData.objectLight);
        assert.equal(lampAMats.length, 1); assert.equal(lampBMats.length, 1);
        assert.notEqual(lampAMats[0], lampBMats[0], `buildTwin/${label}/${mode}: two lamps own distinct glow clones`);
        assert.equal(lampAMats[0].emissiveIntensity, 1);
        assert.equal(lampBMats[0].emissiveIntensity, 0, `buildTwin/${label}/${mode}: second lamp copy off does not glow`);
        assert.equal(sharedTwinLinen.userData.objectLight, undefined);
        assert.equal(sharedTwinLinen.emissive.getHexString(), '000000');
        disposeObject(twin.root, { keepMaterials: new Set(twin2.materials.values()) });
        disposeObject(twin2.root);

        // 2. buildYard: one glowing lamp + one non-lamp using the same Shade override
        const yardPlan = {
          units: 'ft', buildings: [], materials: {},
          site: {
            furniture: [
              { id: 'yard-lamp-a', asset: assetId, at: [2, 2], object_kind: 'lamp', emissive: true, emissive_color: '#ffd89a', ...(copyOverride ? { model_materials: copyOverride } : {}) },
              { id: 'yard-prop-a', asset: assetId, at: [6, 2], object_kind: 'furniture', ...(copyOverride ? { model_materials: copyOverride } : {}) },
            ],
          },
        };
        const yard = await buildYard(yardPlan, testKit, 'high', { viewing });
        const yardLights = objectLightsOf(yard.group, {}).lights;
        assert.equal(yardLights.length, 1, `buildYard/${label}/${mode}: exactly one object light`);
        assert.equal(yardLights[0].device, 'object:site:yard-lamp-a');
        const yardMeshes = collectMeshes(yard.group);
        const taggedYard = yardMeshes.filter(m => m.material?.userData?.objectLight);
        assert.ok(taggedYard.length > 0, `buildYard/${label}/${mode}: tagged shade mesh exists`);
        for (const m of taggedYard) {
          assert.deepEqual([...partKeysOfMesh(m)], ['Shade'], `buildYard/${label}/${mode}: only Shade tagged`);
          assert.equal(m.material.emissive.getHexString(), 'ffd89a');
          assert.equal(m.material.emissiveIntensity, 1);
        }
        const sharedYardLinen = [...yard.group.userData.materials.values()].find(m => m.userData.materialId === 'linen');
        assert.ok(sharedYardLinen, `buildYard/${label}/${mode}: shared linen material exists`);
        assert.equal(sharedYardLinen.userData.objectLight, undefined, `buildYard/${label}/${mode}: shared linen untagged`);
        assert.equal(sharedYardLinen.emissive.getHexString(), '000000', `buildYard/${label}/${mode}: shared linen dark`);
        const yardPropMeshes = yardMeshes.filter(m => m.userData.pieceId === 'yard-prop-a' || (m.userData.snapRanges || []).some(r => r.pieceId === 'yard-prop-a'));
        assert.ok(yardPropMeshes.length > 0, `buildYard/${label}/${mode}: non-lamp piece rendered`);
        for (const m of yardPropMeshes) {
          assert.equal(m.material.userData.objectLight, undefined, `buildYard/${label}/${mode}: non-lamp untagged`);
          assert.equal(m.material.emissive.getHexString(), '000000', `buildYard/${label}/${mode}: non-lamp dark`);
        }

        // Second yard lamp copy (emissive: false) using the same override does not glow.
        const yardPlan2 = structuredClone(yardPlan);
        yardPlan2.site.furniture.push({
          id: 'yard-lamp-b', asset: assetId, at: [10, 2], object_kind: 'lamp', emissive: false, emissive_color: '#ffd89a',
          ...(copyOverride ? { model_materials: copyOverride } : {}),
        });
        const yard2 = await buildYard(yardPlan2, testKit, 'high', { viewing, materials: yard.group.userData.materials });
        const yard2Meshes = collectMeshes(yard2.group);
        const yardLampAMat = yard2Meshes.find(m => m.material?.userData?.objectLight?.id === 'site:yard-lamp-a')?.material;
        const yardLampBMat = yard2Meshes.find(m => m.material?.userData?.objectLight?.id === 'site:yard-lamp-b')?.material;
        assert.ok(yardLampAMat && yardLampBMat, `buildYard/${label}/${mode}: both yard lamps tagged independently`);
        assert.notEqual(yardLampAMat, yardLampBMat);
        assert.equal(yardLampAMat.emissiveIntensity, 1);
        assert.equal(yardLampBMat.emissiveIntensity, 0, `buildYard/${label}/${mode}: second off yard lamp does not glow`);
        assert.equal(sharedYardLinen.userData.objectLight, undefined);
        assert.equal(sharedYardLinen.emissive.getHexString(), '000000');
        disposeObject(yard.group, { keepMaterials: new Set(yard2.group.userData.materials.values()) });
        disposeObject(yard2.group);
      }
    }

    // Material revision update + model-default switch do not serve stale cached glow clones on rebuild.
    const revPlan = {
      units: 'ft', materials: {}, site: {},
      buildings: [{
        id: 'b1', position: [0, 0], levels: [{ id: 'L1', elevation: 0, ceiling: 9 }],
        walls: [], openings: [], roof: { sections: [] },
        rooms: [{ id: 'r1', level: 'L1', state: 'settled', polygon: [[0, 0], [12, 0], [12, 12], [0, 12]] }],
        items: [{ id: 'lamp-rev', asset: lampAssetDefault, object_kind: 'lamp', emissive: true, emissive_color: '#ffd89a', state: 'settled', host: { floor: 'r1', u: 0.5, v: 0.5 } }],
      }],
    };
    const rev1 = buildTwin(revPlan, testKit, 'high', { viewing: true }); await rev1.ready;
    const rev1Shade = collectMeshes(rev1.root).find(m => m.material?.userData?.objectLight)?.material;
    assert.equal(rev1Shade.color.getHexString(), 'e8dfd0');
    const kitRev2 = structuredClone(testKit);
    kitRev2.manifest.linen = { kind: 'material', household: true, revision: 2, params: { tint: '#aabbcc', roughness: 0.9 } };
    const rev2 = buildTwin(revPlan, kitRev2, 'high', { viewing: true, reuseMaterials: rev1.materials }); await rev2.ready;
    const rev2Shade = collectMeshes(rev2.root).find(m => m.material?.userData?.objectLight)?.material;
    assert.notEqual(rev2Shade, rev1Shade, 'revised override material builds fresh glow clone');
    assert.equal(rev2Shade.color.getHexString(), 'aabbcc');
    assert.equal(rev2Shade.userData.objectLight?.id, 'b1:lamp-rev');
    disposeObject(rev1.root, { keepMaterials: new Set(rev2.materials.values()) });
    disposeObject(rev2.root);
  } finally {
    globalThis.fetch = prevFetch;
    forgetImport(lampAssetDefault);
    forgetImport(lampAssetCopy);
  }
  console.log('ok lamp glow with Shade model default and copy overrides in direct calls, buildTwin and buildYard (editor and viewer)');
}

const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const openingBuilding=flat.buildings.find(b=>b.openings.some(o=>o.wall && o.state!=='ghost'));
const opening=openingBuilding.openings.find(o=>o.wall && o.state!=='ghost');
const dimensionsBefore=[opening.width,opening.head,opening.sill];opening.model=asset;
const built=buildTwin(flat,kit,'low');await built.ready;
const rendered=built.pieces.get(`${openingBuilding.id}:${opening.id}`);
assert.ok(rendered?.length,'modelled opening remains a selectable piece');
assert.ok(rendered.some(o=>!o.userData.pendingImport),'the real opening builder replaced its placeholder');
assert.deepEqual([opening.width,opening.head,opening.sill],dimensionsBefore);
disposeObject(built.root);delete opening.model;
console.log('ok actual asynchronous opening builder replaces its placeholder and retains the opening cut dimensions');

// Real canvas rays reach both object handles. The editor's existing history
// owns undo/redo, so each release must be exactly one history.perform.
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const {createGizmo}=await import(file('static/twin/editor/gizmo.js'));
const {createHistory}=await import(file('static/twin/editor/history.js'));
const nodes=new Map();document.getElementById=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};document.querySelector=()=>null;
const view=await mountTwin(new Element(),{plan:flat,kit,tier:'low',preserveCamera:true});
let source=flat, round=1;source.site.furniture=[{id:'free-chair',at:[0,0],scale:1,rotation:0}];
const snapshots=new Map([[1,structuredClone(source)]]), abort=new AbortController();
const selected={kind:'furniture',id:'free-chair',building:null};
const history=createHistory({getRound:()=>round,getBuild:()=>null,canEdit:()=>true,refresh:async()=>{},signal:abort.signal});
let commits=0;
let tool='rotate';const handles=createGizmo({view,layer:view.renderer3.domElement.parentElement,getTool:()=>tool,getPlan:()=>source,getSelection:()=>selected,canEdit:()=>true,
 op:operation=>history.perform(async()=>{commits++;assert.equal(operation.op,'set_object');Object.assign(source.site.furniture[operation.index],operation.properties);snapshots.set(++round,structuredClone(source));})});
view.camera.position.set(0,30,.01);view.camera.lookAt(0,0,0);view.camera.updateMatrixWorld(true);
function event(at){const p=new THREE.Vector3(at[0]*.3048,at[2]*.3048,-at[1]*.3048).project(view.camera);return {clientX:(p.x+1)*720,clientY:(1-p.y)*450};}
let handle=handles.handles().find(h=>h.kind==='gizmo_turn');assert.ok(handle);
assert.ok(handles.begin(event(handle.at)));handles.update(event([0,2,0]));await handles.finish();
near(source.site.furniture[0].rotation,90);assert.equal(commits,1);
tool='scale';handle=handles.handles().find(h=>h.kind==='gizmo_scale');assert.ok(handles.begin(event(handle.at)));
handles.update(event(handle.at.map(n=>n*1.5)));await handles.finish();near(source.site.furniture[0].scale,1.5);assert.equal(commits,2);
const scaleBeforeCancel=source.site.furniture[0].scale;
tool='scale';handle=handles.handles().find(h=>h.kind==='gizmo_scale');handles.begin(event(handle.at));handles.update(event(handle.at.map(n=>n*2)));await handles.finish(true);
assert.equal(commits,2);near(source.site.furniture[0].scale,scaleBeforeCancel);
globalThis.fetch=async(_url,options)=>{const body=JSON.parse(options.body);source=structuredClone(snapshots.get(body.round));snapshots.set(++round,structuredClone(source));return {ok:true,text:async()=>JSON.stringify({round})};};
nodes.get('rail-undo').dispatchEvent(new Event('click'));await new Promise(resolve=>setTimeout(resolve,10));near(source.site.furniture[0].scale,1);
nodes.get('rail-redo').dispatchEvent(new Event('click'));await new Promise(resolve=>setTimeout(resolve,10));near(source.site.furniture[0].scale,1.5);
assert.deepEqual(objects.transformObject({rotation:0},'rotate',true),{rotation:345});
near(objects.transformObject({scale:1},'scale').scale,1.1);
abort.abort();view.dispose();console.log('ok real rotate/scale handle gestures post once, cancel, undo and redo');
"""


def run():
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text())
    sys.path.insert(0, str(ROOT))
    from services.twin_model_bridge import assemble, flatten
    flat = flatten(assemble(fixture)[0])
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text()); kit['manifest'] = {}
    with tempfile.TemporaryDirectory(prefix='twin_objects_node_') as temp:
        driver, config = Path(temp) / 'driver.mjs', Path(temp) / 'config.json'
        driver.write_text(DRIVER, encoding='utf-8'); config.write_text(json.dumps({'root': ROOT.as_posix(), 'flat': flat, 'kit': kit}), encoding='utf-8')
        result = subprocess.run([shutil.which('node'), str(driver), str(config)], capture_output=True, text=True, timeout=90)
        print(result.stdout, end='')
        if result.returncode:
            raise AssertionError(result.stderr)


if __name__ == '__main__':
    run()
