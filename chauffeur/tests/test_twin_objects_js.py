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
const fitBox = new THREE.Box3().setFromObject(fitted), dimensions = fitBox.getSize(new THREE.Vector3());
near(dimensions.x,4);near(dimensions.y,7);assert.ok(dimensions.z<=.250001);near(fitBox.min.y,0);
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
      objects.applyObject(m, { id: 'probe-' + label, object_kind: 'lamp', emissive: true, rotation: 0 }, { units: 1 });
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
      host.add(m); host.updateMatrixWorld(true);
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
    assert.ok(Array.isArray(shade.material.userData.objectLight?.lightAt), 'shade carries anchor lightAt');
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
