"""Borrowed object material source lifetime and mounted viewer refresh."""
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_yard_reuse_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]

DRIVER = PREFIX + r"""
const THREE = await import('three');
const lib = await import(file('static/twin/twin_library.js'));
const { mountTwin } = await import(file('static/twin/twin_view.js'));
const { buildYard } = await import(file('static/twin/twin_yard.js'));
globalThis.__THREE_MESH = THREE.Mesh;
globalThis.__THREE_BOX = THREE.BoxGeometry;
globalThis.__THREE_STD = THREE.MeshStandardMaterial;
globalThis.ProgressEvent = class { constructor(type, values) { this.type = type; Object.assign(this, values); } };
window.location = { href: 'http://house.test/house/editor', search: '?test=1' };
window.chfBase = '../';

// Synthetic texture transport: track every master texture and every clone disposal.
const loadedMasters = [];
const disposedTextures = new WeakSet();
const origTexDispose = THREE.Texture.prototype.dispose;
THREE.Texture.prototype.dispose = function () {
  disposedTextures.add(this);
  return origTexDispose.call(this);
};
THREE.TextureLoader.prototype.load = function (url, done) {
  const t = new THREE.Texture({ width: 32, height: 32, url });
  t.name = url;
  loadedMasters.push(t);
  queueMicrotask(() => done(t));
  return t;
};

const settle = async () => {
  for (let i = 0; i < 12; i++) await new Promise(r => setTimeout(r, 5));
};

// Minimal valid two-part glTF (Brass + Shade) with UVs.
function makeTwoPartLampGltf() {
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
}

const lampDoc = makeTwoPartLampGltf();
const lampAssetDefault = 'import-' + '8'.repeat(32);
const lampAssetCopy = 'import-' + '9'.repeat(32);
const baseParts = [{ key: 'Brass', has_uv: true }, { key: 'Shade', has_uv: true }];
const lampAnchors = [{ id: 'bulb', kind: 'light', at: [0, 1.4, 0], dir: [0, -1, 0] }];

lib.rememberImport({
  id: lampAssetDefault, kind: 'furniture', model: 'lamp.gltf', files: { 'lamp.gltf': true },
  parts: baseParts, parts_version: 1, materials: { Shade: { material: 'linen' } },
  glow: ['Shade'], anchors: lampAnchors,
});
lib.rememberImport({
  id: lampAssetCopy, kind: 'furniture', model: 'lamp.gltf', files: { 'lamp.gltf': true },
  parts: baseParts, parts_version: 1, materials: {},
  glow: ['Shade'], anchors: lampAnchors,
});

globalThis.fetch = async inputUrl => {
  const url = typeof inputUrl === 'string' ? inputUrl : inputUrl.url;
  if (url.startsWith('data:')) return new Response(Buffer.from(url.split(',')[1], 'base64'));
  return new Response(JSON.stringify(lampDoc), { status: 200, headers: { 'content-type': 'model/gltf+json' } });
};

const linenEntry = (revision, tint, fileName) => ({
  kind: 'material',
  household: true,
  revision,
  params: { tint, roughness: 0.9 },
  maps: { base_color: `materials/linen/maps/${fileName}` },
});

const makeKit = (revision = 1, tint = '#e8dfd0', fileName = 'aaaaaaaaaaaa.jpg') => ({
  materials: {},
  manifest: { linen: linenEntry(revision, tint, fileName) },
});

const square = (x, y, w = 12) => [[x, y], [x + w, y], [x + w, y + w], [x, y + w]];

const houseLampPlan = (assetId, copyOverride, extra = {}) => ({
  units: 'ft',
  materials: {},
  site: { lot: square(-4, -4, 24), planting: [], furniture: [] },
  buildings: [{
    id: 'b1', position: [0, 0], levels: [{ id: 'L1', elevation: 0, ceiling: 9, outline: square(0, 0, 12) }],
    walls: [], openings: [], roof: { sections: [] },
    rooms: [{ id: 'r1', level: 'L1', state: 'settled', polygon: square(0, 0, 12) }],
    items: [{
      id: 'lamp-a', asset: assetId, object_kind: 'lamp', emissive: true, emissive_color: '#ffd89a',
      state: 'settled', host: { floor: 'r1', u: 0.5, v: 0.5 },
      ...(copyOverride ? { model_materials: copyOverride } : {}),
      ...extra,
    }],
  }],
});

const yardLampPlan = (assetId, copyOverride, { withProp = false, extra = {} } = {}) => ({
  units: 'ft',
  materials: {},
  buildings: [{
    id: 'b1', position: [0, 0], levels: [{ id: 'L1', elevation: 0, ceiling: 9, outline: square(0, 0, 12) }],
    walls: [], openings: [], roof: { sections: [] },
    rooms: [{ id: 'r1', level: 'L1', state: 'settled', polygon: square(0, 0, 12) }],
    items: [],
  }],
  site: {
    lot: square(-4, -4, 28),
    planting: [],
    furniture: [
      {
        id: 'yard-lamp-a', asset: assetId, at: [16, 4], object_kind: 'lamp', emissive: true, emissive_color: '#ffd89a',
        ...(copyOverride ? { model_materials: copyOverride } : {}),
        ...extra,
      },
      ...(withProp ? [{
        id: 'yard-prop-a', asset: assetId, at: [20, 4], object_kind: 'furniture',
        ...(copyOverride ? { model_materials: copyOverride } : {}),
      }] : []),
    ],
  },
});

const findShadeMeshes = root => {
  const out = [];
  root.traverse(o => {
    if (!o.isMesh) return;
    const mats = [].concat(o.material || []);
    if (mats.some(m => m?.userData?.objectLight)) out.push(o);
  });
  return out;
};

const findPartMeshes = (root, partKey) => {
  const out = [];
  root.traverse(o => {
    if (!o.isMesh) return;
    const keys = new Set([
      ...(o.userData?.partKey ? [o.userData.partKey] : []),
      ...(o.geometry?.userData?.partKey ? [o.geometry.userData.partKey] : []),
      ...((o.userData?.snapRanges || []).map(r => r.partKey).filter(Boolean)),
    ]);
    if (keys.has(partKey)) out.push(o);
  });
  return out;
};

async function mountView(plan, kit, editor) {
  location.search = '?test=1';
  const host = new Element();
  if (editor) {
    const shell = new Element();
    shell.className = 'editor-shell';
    shell.append(host);
  }
  const view = await mountTwin(host, { plan: structuredClone(plan), kit, tier: 'high', bake: false });
  view.materialWatcher?.stop();
  return view;
}

// 1. Lamp-only yard: after adoptParts, source material stays cached; revision-2 refresh updates shade colour + map.
await test('lamp_only_yard_keeps_source_after_adopt', async () => {
  for (const [label, assetId, copyOverride] of [
    ['model-default', lampAssetDefault, undefined],
    ['copy-override', lampAssetCopy, { Shade: { material: 'linen' } }],
  ]) {
    for (const viewing of [false, true]) {
      const k = makeKit(1, '#e8dfd0', 'aaaaaaaaaaaa.jpg');
      const plan = yardLampPlan(assetId, copyOverride);
      const yard = await buildYard(plan, k, 'high', { viewing });
      yard.group.userData.adoptParts();
      const source = [...yard.group.userData.materials.values()].find(m => m.userData.materialId === 'linen');
      assert.ok(source, `${label}/${viewing ? 'viewer' : 'editor'}: linen source stays cached after adoptParts`);
      const shadeMat = findShadeMeshes(yard.group)[0]?.material;
      assert.ok(shadeMat, 'lamp shade mesh exists');
      assert.equal(shadeMat.color.getHexString(), 'e8dfd0');
      assert.ok(shadeMat.map?.image?.url?.endsWith('aaaaaaaaaaaa.jpg'), 'initial map attached');

      // Apply rev 2 directly to the retained cached source (simulating Library refresh).
      const rev2 = linenEntry(2, '#123456', 'bbbbbbbbbbbb.jpg');
      k.manifest.linen = rev2;
      lib.refreshMaterials(['linen'], k.manifest);
      lib.applyMaterialParams(source, rev2, source.userData.materialRef, source.userData.materialRole || source.name, 'high');
      await source.userData.ready;
      assert.equal(shadeMat.color.getHexString(), '123456', `${label}: shade colour updated to rev 2`);
      assert.ok(shadeMat.map?.image?.url?.endsWith('bbbbbbbbbbbb.jpg'), `${label}: shade map updated to rev 2`);
      assert.equal(disposedTextures.has(shadeMat.map), false, `${label}: shade rev-2 map is live`);
      assert.equal(shadeMat.userData.objectLight?.id, 'site:yard-lamp-a');

      yard.group.userData.releasePlants();
      lib.disposeObject(yard.group);
    }
  }
});

// 2. Lamp + prop sharing linen -> remove prop -> adopt next yard -> release previous with keepMaterials:
//    source is kept and its map is NOT disposed while the lamp lives.
// 3. Remove the last lamp -> adopt empty yard -> release previous -> source disposed and textureOwners cleared.
await test('yard_prop_removal_keeps_source_and_last_lamp_removal_releases_it', async () => {
  const uniqueA = '111111111111.jpg';
  const uniqueB = '222222222222.jpg';
  const k = makeKit(1, '#e8dfd0', uniqueA);

  const planWithBoth = yardLampPlan(lampAssetDefault, undefined, { withProp: true });
  const yard1 = await buildYard(planWithBoth, k, 'high', { viewing: false });
  yard1.group.userData.adoptParts();

  const source = [...yard1.group.userData.materials.values()].find(m => m.userData.materialId === 'linen');
  assert.ok(source, 'yard1 caches linen source');
  let sourceDisposed = 0;
  source.addEventListener('dispose', () => sourceDisposed++);
  const map1 = source.map;
  assert.ok(map1?.image?.url?.endsWith(uniqueA), 'yard1 source has uniqueA map');
  let map1Disposed = 0;
  map1.addEventListener('dispose', () => map1Disposed++);

  const master1 = loadedMasters.find(t => t.image === map1.image);
  assert.ok(master1, 'master texture recorded for uniqueA');
  let master1Disposed = 0;
  master1.addEventListener('dispose', () => master1Disposed++);

  // Remove ONLY the prop; keep the lamp.
  const planLampOnly = yardLampPlan(lampAssetDefault, undefined, { withProp: false });
  const yard2 = await buildYard(planLampOnly, k, 'high', {
    viewing: false,
    previous: yard1.group,
    materials: new Map(yard1.group.userData.materials),
  });
  yard2.group.userData.adoptParts();

  const sourceInYard2 = [...yard2.group.userData.materials.values()].find(m => m.userData.materialId === 'linen');
  assert.equal(sourceInYard2, source, 'source stays in yard2 cache after removing prop');

  const keep2 = new Set(yard2.group.userData.materials.values());
  yard1.group.userData.releasePlants(keep2);
  lib.disposeObject(yard1.group, { keepMaterials: keep2 });

  assert.equal(sourceDisposed, 0, 'source not disposed while lamp lives');
  assert.equal(map1Disposed, 0, 'source map not disposed while lamp lives');
  const survivingShade = findShadeMeshes(yard2.group)[0]?.material;
  assert.ok(survivingShade, 'lamp still present in yard2');
  assert.equal(survivingShade.map, map1, 'surviving lamp still draws with the live source map');
  assert.equal(disposedTextures.has(survivingShade.map), false, 'surviving lamp map is not disposed');

  // Retire uniqueA now (simulating manifest moving to uniqueB) while lamp still lives: master must stay alive.
  lib.refreshMaterials(['linen'], { linen: linenEntry(2, '#123456', uniqueB) });
  await settle();
  assert.equal(master1Disposed, 0, 'retired master stays alive while lamp owns source');

  // Remove the LAST lamp: build empty yard3, adopt, release yard2.
  const planEmpty = yardLampPlan(lampAssetDefault, undefined, { withProp: false });
  planEmpty.site.furniture = [];
  const yard3 = await buildYard(planEmpty, k, 'high', {
    viewing: false,
    previous: yard2.group,
    materials: new Map(yard2.group.userData.materials),
  });
  yard3.group.userData.adoptParts();
  assert.equal([...yard3.group.userData.materials.values()].find(m => m.userData.materialId === 'linen'), undefined,
    'empty yard drops linen source from cache');

  const keep3 = new Set(yard3.group.userData.materials.values());
  yard2.group.userData.releasePlants(keep3);
  lib.disposeObject(yard2.group, { keepMaterials: keep3 });
  await settle();

  assert.equal(sourceDisposed, 1, 'source disposed once after last lamp removed');
  assert.ok(map1Disposed >= 1 && disposedTextures.has(map1), 'source map disposed after last lamp removed');
  assert.equal(master1Disposed, 1, 'retired master disposed once textureOwners entry is gone');

  yard3.group.userData.releasePlants();
  lib.disposeObject(yard3.group);
});

// 3b. Cold lamp-only yard: closing releases source ownership and completes retired-URL cleanup.
await test('cold_lamp_only_yard_close_releases_source_and_retires_url', async () => {
  const uniqueCold = '333333333333.jpg';
  const k = makeKit(1, '#e8dfd0', uniqueCold);
  const yard = await buildYard(yardLampPlan(lampAssetDefault, undefined), k, 'high', { viewing: true });
  yard.group.userData.adoptParts();
  const source = [...yard.group.userData.materials.values()].find(m => m.userData.materialId === 'linen');
  assert.ok(source, 'cold lamp-only yard retains linen source after adopt');
  let sourceDisposed = 0;
  source.addEventListener('dispose', () => sourceDisposed++);
  const master = loadedMasters.find(t => t.image === source.map?.image);
  assert.ok(master, 'cold master loaded');
  let masterDisposed = 0;
  master.addEventListener('dispose', () => masterDisposed++);

  lib.refreshMaterials(['linen'], { linen: linenEntry(2, '#123456', '444444444444.jpg') });
  await settle();
  assert.equal(masterDisposed, 0, 'retired master survives until yard closes');

  yard.group.userData.releasePlants();
  lib.disposeObject(yard.group);
  await settle();
  assert.equal(sourceDisposed, 1, 'cold lamp-only yard close disposes source');
  assert.equal(masterDisposed, 1, 'cold lamp-only yard close clears textureOwners and frees retired master');
});

// 4. Mounted viewer AND editor, house AND yard, model-default AND copy-override:
//    refreshMaterials(['linen']) -> shade colour 123456, map bbbbbbbbbbbb.jpg, glow tag still present.
await test('mounted_viewer_and_editor_refresh_all_eight_matrix_cases', async () => {
  for (const [overrideLabel, assetId, copyOverride] of [
    ['model-default', lampAssetDefault, undefined],
    ['copy-override', lampAssetCopy, { Shade: { material: 'linen' } }],
  ]) {
    for (const domain of ['house', 'yard']) {
      for (const editor of [true, false]) {
        const mode = editor ? 'editor' : 'viewer';
        const tag = `${overrideLabel}/${domain}/${mode}`;
        const k = makeKit(1, '#e8dfd0', 'aaaaaaaaaaaa.jpg');
        const plan = domain === 'house'
          ? houseLampPlan(assetId, copyOverride)
          : yardLampPlan(assetId, copyOverride);
        const view = await mountView(plan, k, editor);
        try {
          const shadesBefore = findShadeMeshes(view.scene);
          assert.equal(shadesBefore.length, 1, `${tag}: exactly one glowing shade mesh mounted`);
          const matBefore = shadesBefore[0].material;
          assert.equal(matBefore.color.getHexString(), 'e8dfd0', `${tag}: initial rev-1 colour`);
          assert.ok(matBefore.map?.image?.url?.endsWith('aaaaaaaaaaaa.jpg'), `${tag}: initial rev-1 map`);
          if (!editor && domain === 'house') {
            assert.equal(matBefore.transparent, true, `${tag}: viewer copy keeps transparent=true`);
            assert.ok(matBefore.clippingPlanes?.length === 1, `${tag}: viewer copy has clipping plane`);
          }

          // Update catalogue linen to rev 2 (#123456, bbbbbbbbbbbb.jpg) and refresh in place.
          k.manifest.linen = linenEntry(2, '#123456', 'bbbbbbbbbbbb.jpg');
          lib.refreshMaterials(['linen'], k.manifest);
          await view.refreshMaterials(['linen']);

          const shadesAfter = findShadeMeshes(view.scene);
          assert.equal(shadesAfter.length, 1, `${tag}: still one glowing shade mesh after refresh`);
          const matAfter = shadesAfter[0].material;
          assert.equal(matAfter, matBefore, `${tag}: updated in place without rebuilding`);
          assert.equal(matAfter.color.getHexString(), '123456', `${tag}: shade colour refreshed to 123456`);
          assert.ok(matAfter.map?.image?.url?.endsWith('bbbbbbbbbbbb.jpg'), `${tag}: shade map refreshed to bbbbbbbbbbbb.jpg`);
          assert.equal(disposedTextures.has(matAfter.map), false, `${tag}: refreshed map is not disposed`);
          assert.equal(matAfter.userData.sourceMaterialRevision, 2, `${tag}: sourceMaterialRevision updated to 2`);
          assert.equal(matAfter.userData.objectLight?.id, domain === 'house' ? 'b1:lamp-a' : 'site:yard-lamp-a', `${tag}: glow tag preserved`);
          assert.equal(matAfter.emissive.getHexString(), 'ffd89a', `${tag}: emissive colour preserved`);
          assert.equal(matAfter.emissiveIntensity, 1, `${tag}: emissiveIntensity preserved`);
          if (!editor && domain === 'house') {
            assert.equal(matAfter.transparent, true, `${tag}: viewer presentation transparent preserved`);
            assert.ok(matAfter.clippingPlanes?.length === 1, `${tag}: viewer clipping plane preserved`);
          }
        } finally {
          view.dispose();
        }
      }
    }
  }
});

// 5. Generic borrowed clones (tinted non-lamp AND tinted lamp) + editor styled copies (faint floor & room focus).
await test('generic_tinted_clones_and_styled_copies_follow_refresh', async () => {
  // 5a. Tinted non-lamp object in mounted viewer (house and yard).
  for (const domain of ['house', 'yard']) {
    const k = makeKit(1, '#e8dfd0', 'aaaaaaaaaaaa.jpg');
    const plan = domain === 'house'
      ? houseLampPlan(lampAssetDefault, undefined, { object_kind: 'furniture', emissive: false, tint: '#808080' })
      : yardLampPlan(lampAssetDefault, undefined, { extra: { object_kind: 'furniture', emissive: false, tint: '#808080' } });
    const view = await mountView(plan, k, false);
    try {
      const shadeMesh = findPartMeshes(view.scene, 'Shade')[0];
      assert.ok(shadeMesh, `${domain}: tinted non-lamp Shade mesh exists`);
      const mat = shadeMesh.material;
      assert.equal(mat.userData.objectLight, undefined, `${domain}: non-lamp has no objectLight`);
      const expectedBefore = new THREE.Color('#e8dfd0').multiply(new THREE.Color('#808080')).getHexString();
      assert.equal(mat.color.getHexString(), expectedBefore, `${domain}: initial tinted colour`);

      k.manifest.linen = linenEntry(2, '#123456', 'bbbbbbbbbbbb.jpg');
      lib.refreshMaterials(['linen'], k.manifest);
      await view.refreshMaterials(['linen']);

      const expectedAfter = new THREE.Color('#123456').multiply(new THREE.Color('#808080')).getHexString();
      assert.equal(mat.color.getHexString(), expectedAfter, `${domain}: tinted non-lamp keeps tint over rev-2 colour`);
      assert.ok(mat.map?.image?.url?.endsWith('bbbbbbbbbbbb.jpg'), `${domain}: tinted non-lamp gets rev-2 map`);
      assert.equal(disposedTextures.has(mat.map), false, `${domain}: tinted non-lamp map live`);
      assert.equal(mat.userData.objectLight, undefined, `${domain}: still no objectLight`);
    } finally {
      view.dispose();
    }
  }

  // 5b. Editor faint floor and room focus ghost keep fade opacity while updating borrowed lamp colour + map.
  for (const style of ['faint', 'room']) {
    const k = makeKit(1, '#e8dfd0', 'aaaaaaaaaaaa.jpg');
    const plan = houseLampPlan(lampAssetDefault, undefined, { tint: '#ccddee' });
    const view = await mountView(plan, k, true);
    try {
      const key = 'b1:L1';
      if (style === 'faint') view.showLevels([key], { faint: [key] });
      else {
        await view.setEditableLevel(key);
        view.setSelection({ selected: null, hover: null, room: { building: 'b1', level: 'L1', id: 'other-room', allowed: [], walls: [] } });
      }
      const shadeMesh = findShadeMeshes(view.scene)[0];
      assert.ok(shadeMesh, `${style}: styled glowing shade exists`);
      const mat = shadeMesh.material;
      const expectedOpacity = style === 'faint' ? 0.18 : 0.25;
      assert.equal(mat.transparent, true, `${style}: styled clone transparent`);
      assert.equal(mat.opacity, expectedOpacity, `${style}: styled clone opacity`);
      assert.equal(mat.depthWrite, false, `${style}: styled clone depthWrite`);

      k.manifest.linen = linenEntry(2, '#123456', 'bbbbbbbbbbbb.jpg');
      lib.refreshMaterials(['linen'], k.manifest);
      await view.refreshMaterials(['linen']);

      const expectedColor = new THREE.Color('#123456').multiply(new THREE.Color('#ccddee')).getHexString();
      assert.equal(mat.color.getHexString(), expectedColor, `${style}: styled clone gets tinted rev-2 colour`);
      assert.ok(mat.map?.image?.url?.endsWith('bbbbbbbbbbbb.jpg'), `${style}: styled clone gets rev-2 map`);
      assert.equal(mat.transparent, true, `${style}: transparent preserved`);
      assert.equal(mat.opacity, expectedOpacity, `${style}: opacity preserved`);
      assert.equal(mat.depthWrite, false, `${style}: depthWrite preserved`);
      assert.equal(mat.userData.objectLight?.id, 'b1:lamp-a', `${style}: glow tag preserved`);
    } finally {
      view.dispose();
    }
  }
});

// 6. Listener-order invariance: source already refreshed once before a lamp is added reusing that source,
//    then refreshed again -> mounted viewer lamp still updates to rev-3 colour and map.
await test('lamp_added_after_prior_refresh_still_follows_next_refresh_in_viewer', async () => {
  const k = makeKit(1, '#e8dfd0', 'aaaaaaaaaaaa.jpg');
  k.materials.floor = { id: 'linen' };
  const plan1 = houseLampPlan(lampAssetDefault, undefined);
  plan1.buildings[0].items = [];
  const view = await mountView(plan1, k, false);
  try {
    // First refresh binds twin_view's listener to linenSource before any lamp exists.
    k.manifest.linen = linenEntry(2, '#abcdef', 'bbbbbbbbbbbb.jpg');
    lib.refreshMaterials(['linen'], k.manifest);
    await view.refreshMaterials(['linen']);

    // Now add a glowing lamp that reuses the already-bound linenSource.
    const plan2 = houseLampPlan(lampAssetDefault, undefined);
    await view.rebuild(plan2);
    const shadeMat = findShadeMeshes(view.scene)[0]?.material;
    assert.ok(shadeMat, 'added lamp shade mounted in viewer');
    assert.equal(shadeMat.color.getHexString(), 'abcdef');

    // Second refresh: rev 2 -> rev 3.
    k.manifest.linen = linenEntry(3, '#654321', '555555555555.jpg');
    lib.refreshMaterials(['linen'], k.manifest);
    await view.refreshMaterials(['linen']);

    assert.equal(shadeMat.color.getHexString(), '654321', 'viewer shade updated to rev-3 colour');
    assert.ok(shadeMat.map?.image?.url?.endsWith('555555555555.jpg'), 'viewer shade updated to rev-3 map');
    assert.equal(disposedTextures.has(shadeMat.map), false, 'rev-3 map is live');
    assert.equal(shadeMat.userData.objectLight?.id, 'b1:lamp-a', 'glow tag preserved');
  } finally {
    view.dispose();
  }
});

// 7. Mounted viewer presentation state (cut/faded upper floor opacity & depthWrite) survives refresh,
//    and updated blend opacity takes effect when the floor returns to full alpha.
await test('mounted_viewer_preserves_floor_fade_and_updates_opacity_on_refresh', async () => {
  const k = {
    materials: {},
    manifest: {
      linen: {
        kind: 'material', household: true, revision: 1,
        params: { tint: '#e8dfd0', roughness: 0.9, alpha_mode: 'blend', opacity: 0.6 },
        maps: { base_color: 'materials/linen/maps/aaaaaaaaaaaa.jpg' },
      },
    },
  };
  const plan = {
    units: 'ft', materials: {},
    site: { lot: square(-4, -4, 24), planting: [], furniture: [] },
    buildings: [{
      id: 'b1', position: [0, 0],
      levels: [
        { id: 'L1', elevation: 0, ceiling: 9, outline: square(0, 0, 12) },
        { id: 'L2', elevation: 9, ceiling: 9, outline: square(0, 0, 12) },
      ],
      walls: [], openings: [], roof: { sections: [] },
      rooms: [
        { id: 'r1', level: 'L1', state: 'settled', polygon: square(0, 0, 12) },
        { id: 'r2', level: 'L2', state: 'settled', polygon: square(0, 0, 12) },
      ],
      items: [{
        id: 'upper-lamp', asset: lampAssetDefault, object_kind: 'lamp', emissive: true, emissive_color: '#ffd89a',
        state: 'settled', host: { floor: 'r2', u: 0.5, v: 0.5 },
      }],
    }],
  };
  const view = await mountView(plan, k, false);
  try {
    const shadeMat = findShadeMeshes(view.scene)[0]?.material;
    assert.ok(shadeMat, 'upper-floor lamp mounted in viewer');
    // Select L1 so L2 fades to alpha 0.
    view.levels.go({ level: 'floor', building: 'b1', floor: 'L1' }, { immediate: true });
    for (let i = 0; i < 6; i++) { await new Promise(r => setTimeout(r, 60)); view.render(); }
    assert.equal(view.levelShown('b1:L2'), false, 'L2 faded out when L1 selected');
    assert.equal(shadeMat.opacity, 0, 'faded upper-floor lamp has opacity 0');
    assert.equal(shadeMat.depthWrite, false, 'faded upper-floor lamp has depthWrite false');

    // Refresh linen to rev 2 (#123456, opacity 0.8, bbbbbbbbbbbb.jpg) while L2 is faded out.
    k.manifest.linen = {
      kind: 'material', household: true, revision: 2,
      params: { tint: '#123456', roughness: 0.9, alpha_mode: 'blend', opacity: 0.8 },
      maps: { base_color: 'materials/linen/maps/bbbbbbbbbbbb.jpg' },
    };
    lib.refreshMaterials(['linen'], k.manifest);
    await view.refreshMaterials(['linen']);

    assert.equal(shadeMat.color.getHexString(), '123456', 'faded lamp still gets rev-2 colour');
    assert.ok(shadeMat.map?.image?.url?.endsWith('bbbbbbbbbbbb.jpg'), 'faded lamp still gets rev-2 map');
    assert.equal(shadeMat.opacity, 0, 'faded floor opacity stays 0 during refresh');
    assert.equal(shadeMat.depthWrite, false, 'faded floor depthWrite stays false during refresh');
    assert.equal(shadeMat.userData.objectLight?.id, 'b1:upper-lamp', 'glow tag preserved');

    // Return to whole house: opacity reaches the new rev-2 blend opacity (0.8).
    view.levels.go({ level: 'house' }, { immediate: true });
    for (let i = 0; i < 6; i++) { await new Promise(r => setTimeout(r, 60)); view.render(); }
    assert.ok(Math.abs(shadeMat.opacity - 0.8) < 1e-6, `restored house uses rev-2 opacity 0.8, got ${shadeMat.opacity}`);
  } finally {
    view.dispose();
  }
});

lib.forgetImport(lampAssetDefault);
lib.forgetImport(lampAssetCopy);
finish();
"""


if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=120)
    print(out)
    sys.exit(code or 0)
