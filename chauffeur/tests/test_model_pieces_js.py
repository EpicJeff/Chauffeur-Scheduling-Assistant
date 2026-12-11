"""Tests for model_pieces.js (findPieces, exportPiece) and piece_grid.js (pickPieces)."""
from pathlib import Path
import sys

from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]

DRIVER = PRELUDE + r"""
globalThis.ProgressEvent = class { constructor(type, values) { Object.assign(this, values); } };
globalThis.FileReader = class {
  readAsArrayBuffer(blob) { blob.arrayBuffer().then(value => { this.result = value; this.onloadend?.(); }); }
  readAsDataURL(blob) {
    blob.arrayBuffer().then(value => {
      this.result = 'data:' + blob.type + ';base64,' + Buffer.from(value).toString('base64');
      this.onloadend?.();
    });
  }
};
window.location = globalThis.location;
for (const name of ['alert', 'confirm', 'prompt']) window[name] = () => { throw new Error('browser dialog forbidden'); };

const THREE = await import('three');
const { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js');
const piecesMod = await import(file('static/twin/model_pieces.js'));
const gridMod = await import(file('static/twin/library_page/piece_grid.js'));

const near = (a, b, eps = 1e-4) => assert.ok(Math.abs(a - b) <= eps, `${a} != ${b} (eps=${eps})`);

function countTriangles(obj) {
  let tris = 0;
  obj.traverse(o => {
    if (o.isMesh && o.geometry) {
      tris += (o.geometry.index?.count || o.geometry.attributes.position?.count || 0) / 3;
    }
  });
  return Math.round(tris);
}

await test('wrapper_chain_walk_and_meshless_drop', () => {
  const root = new THREE.Group();
  const rootNode = new THREE.Group(); rootNode.name = 'RootNode';
  const pack = new THREE.Group(); pack.name = 'LampPack';
  root.add(rootNode);
  rootNode.add(pack);

  const lampA = new THREE.Group(); lampA.name = 'FloorLamp';
  lampA.add(new THREE.Mesh(new THREE.BoxGeometry(1, 2, 1), new THREE.MeshStandardMaterial({ name: 'Brass' })));
  lampA.add(new THREE.Mesh(new THREE.CylinderGeometry(0.4, 0.5, 0.4, 12), new THREE.MeshStandardMaterial({ name: 'Shade' })));

  const emptyGroup = new THREE.Group(); emptyGroup.name = 'CameraRig';
  emptyGroup.add(new THREE.Group());

  const unnamedMesh = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.5, 0.5), new THREE.MeshStandardMaterial({ name: 'Ceramic' }));
  unnamedMesh.name = '';

  const lampC = new THREE.Mesh(new THREE.SphereGeometry(0.3, 8, 8), new THREE.MeshStandardMaterial({ name: 'Glass' }));
  lampC.name = 'GlobeLamp';

  pack.add(lampA, emptyGroup, unnamedMesh, lampC);

  const found = piecesMod.findPieces(root);
  assert.equal(found.length, 3, 'mesh-less CameraRig is dropped');
  assert.equal(found[0].node, lampA);
  assert.equal(found[0].name, 'FloorLamp');
  assert.equal(found[0].triangles, countTriangles(lampA));
  assert.equal(found[1].node, unnamedMesh);
  assert.equal(found[1].name, 'Piece 2', 'empty name falls back to Piece <n>');
  assert.equal(found[1].triangles, 12);
  assert.equal(found[2].node, lampC);
  assert.equal(found[2].name, 'GlobeLamp');
  assert.equal(found[2].triangles, countTriangles(lampC));
});

await test('one_piece_files_return_one', () => {
  // Single mesh under a wrapper chain
  const root = new THREE.Group();
  const w1 = new THREE.Group();
  const w2 = new THREE.Group();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial());
  mesh.name = 'SoloChair';
  root.add(w1); w1.add(w2); w2.add(mesh);

  const found = piecesMod.findPieces(root);
  assert.equal(found.length, 1);
  assert.equal(found[0].node, mesh);
  assert.equal(found[0].name, 'SoloChair');
  assert.equal(found[0].triangles, 12);

  // Branching node with one mesh child and one empty child -> returns one
  const root2 = new THREE.Group();
  const onlyMesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial());
  onlyMesh.name = '';
  root2.add(onlyMesh, new THREE.Group());
  const found2 = piecesMod.findPieces(root2);
  assert.equal(found2.length, 1);
  assert.equal(found2[0].node, onlyMesh);
  assert.equal(found2[0].name, 'Piece 1');

  // Empty root -> returns []
  assert.deepEqual(piecesMod.findPieces(new THREE.Group()), []);
});

await test('export_piece_bakes_scaled_wrapper_reloads_triangles_and_preserves_userdata', async () => {
  const root = new THREE.Group();
  const wrapper = new THREE.Group();
  wrapper.scale.setScalar(0.01);
  wrapper.rotation.y = Math.PI / 2;
  root.add(wrapper);

  // Box is 100 x 200 x 50 in cm under a 0.01 wrapper -> 1.0 x 2.0 x 0.5 m
  // Rotated 90 deg around Y -> X becomes 0.5 m, Y stays 2.0 m, Z becomes 1.0 m
  const piece = new THREE.Group();
  piece.name = 'TallLamp';
  piece.position.set(300, 50, -100);
  piece.userData = { tag: 'custom-node-extra' };

  const origGeo = new THREE.BoxGeometry(100, 200, 50);
  const origMat = new THREE.MeshStandardMaterial({ name: 'Brass', color: '#d4af37' });
  origMat.userData = { partKey: 'Brass', customMat: 42 };
  const mesh = new THREE.Mesh(origGeo, origMat);
  mesh.name = 'Body';
  piece.add(mesh);
  wrapper.add(piece);

  // Also add a sibling so it is a real multi-piece hierarchy
  const sibling = new THREE.Mesh(new THREE.BoxGeometry(40, 40, 40), new THREE.MeshStandardMaterial({ name: 'Oak' }));
  sibling.name = 'Stool';
  wrapper.add(sibling);

  let origGeoDisposed = 0, origMatDisposed = 0;
  origGeo.addEventListener('dispose', () => { origGeoDisposed++; });
  origMat.addEventListener('dispose', () => { origMatDisposed++; });

  const buffer = await piecesMod.exportPiece(piece);
  assert.ok(buffer instanceof ArrayBuffer, 'exportPiece returns an ArrayBuffer');
  assert.equal(new DataView(buffer).getUint32(0, true), 0x46546c67, 'valid binary GLB header');
  assert.equal(origGeoDisposed, 0, 'original geometry not disposed');
  assert.equal(origMatDisposed, 0, 'original material not disposed');

  // Re-load the exported GLB and verify size, origin, triangles, and userData extras
  const loaded = await new GLTFLoader().parseAsync(buffer, '');
  const box = new THREE.Box3().setFromObject(loaded.scene);
  const size = box.getSize(new THREE.Vector3());
  near(size.x, 0.5, 1e-3);
  near(size.y, 2.0, 1e-3);
  near(size.z, 1.0, 1e-3);
  // Bottom-centred at origin
  near((box.min.x + box.max.x) / 2, 0, 1e-3);
  near(box.min.y, 0, 1e-3);
  near((box.min.z + box.max.z) / 2, 0, 1e-3);

  assert.equal(countTriangles(loaded.scene), countTriangles(piece), 'triangle count preserved on reload');

  let foundNodeExtra = false, foundMatExtra = false;
  loaded.scene.traverse(o => {
    if (o.userData?.tag === 'custom-node-extra') foundNodeExtra = true;
    if (o.isMesh && o.material?.userData?.partKey === 'Brass' && o.material?.userData?.customMat === 42) foundMatExtra = true;
  });
  assert.equal(foundNodeExtra, true, 'node userData extras preserved');
  assert.equal(foundMatExtra, true, 'material userData extras preserved');
});

await test('export_piece_skinned_box_under_scaled_wrapper_reloads_with_valid_joints_and_size', async () => {
  const root = new THREE.Group();
  const wrapper = new THREE.Group();
  wrapper.scale.setScalar(0.01);
  root.add(wrapper);

  const piece = new THREE.Group();
  piece.name = 'SkinnedLamp';
  piece.position.set(200, 40, -80);

  const boxGeo = new THREE.BoxGeometry(100, 200, 50);
  const vertCount = boxGeo.attributes.position.count;
  const skinIndices = new Uint16Array(vertCount * 4);
  const skinWeights = new Float32Array(vertCount * 4);
  for (let i = 0; i < vertCount; i++) skinWeights[i * 4] = 1;
  boxGeo.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(skinIndices, 4));
  boxGeo.setAttribute('skinWeight', new THREE.Float32BufferAttribute(skinWeights, 4));

  const mat = new THREE.MeshStandardMaterial({ name: 'SkinMat' });
  const skinned = new THREE.SkinnedMesh(boxGeo, mat);
  skinned.name = 'Body';
  const bone = new THREE.Bone();
  bone.name = 'RootBone';
  piece.add(bone, skinned);
  wrapper.add(piece);

  const sibling = new THREE.Mesh(new THREE.BoxGeometry(30, 30, 30), new THREE.MeshStandardMaterial({ name: 'Other' }));
  sibling.name = 'Other';
  wrapper.add(sibling);

  root.updateMatrixWorld(true);
  skinned.bind(new THREE.Skeleton([bone]));

  let origGeoDisposed = 0, origMatDisposed = 0;
  boxGeo.addEventListener('dispose', () => { origGeoDisposed++; });
  mat.addEventListener('dispose', () => { origMatDisposed++; });

  const buffer = await piecesMod.exportPiece(piece);
  assert.ok(buffer instanceof ArrayBuffer, 'exportPiece returns ArrayBuffer for skinned piece');
  assert.equal(origGeoDisposed, 0, 'original skinned geometry not disposed');
  assert.equal(origMatDisposed, 0, 'original skinned material not disposed');
  assert.equal(skinned.skeleton.bones[0], bone, 'original skeleton still points to original bone');

  const loaded = await new GLTFLoader().parseAsync(buffer, '');
  loaded.scene.updateMatrixWorld(true);
  const sceneNodes = new Set();
  let loadedSkinned = null;
  loaded.scene.traverse(o => {
    sceneNodes.add(o);
    if (o.isSkinnedMesh) loadedSkinned = o;
  });
  assert.ok(loadedSkinned, 'reloaded scene contains a SkinnedMesh');
  assert.ok(loadedSkinned.skeleton && loadedSkinned.skeleton.bones.length === 1, 'reloaded skin has 1 joint');
  assert.ok(loadedSkinned.skeleton.bones[0] && sceneNodes.has(loadedSkinned.skeleton.bones[0]), 'joint resolves inside exported hierarchy');

  const box = new THREE.Box3().setFromObject(loaded.scene, true);
  const size = box.getSize(new THREE.Vector3());
  near(size.x, 1.0, 1e-3);
  near(size.y, 2.0, 1e-3);
  near(size.z, 0.5, 1e-3);
  near((box.min.x + box.max.x) / 2, 0, 1e-3);
  near(box.min.y, 0, 1e-3);
  near((box.min.z + box.max.z) / 2, 0, 1e-3);
  assert.equal(countTriangles(loaded.scene), 12, 'triangle count preserved');
});

await test('export_piece_skinned_with_external_bones_bakes_current_pose_to_static', async () => {
  const root = new THREE.Group();
  const wrapper = new THREE.Group();
  wrapper.scale.setScalar(0.01);
  root.add(wrapper);

  const armature = new THREE.Group();
  armature.name = 'SharedArmature';
  const bone = new THREE.Bone();
  bone.name = 'ExternalBone';
  armature.add(bone);
  wrapper.add(armature);

  const boxGeo = new THREE.BoxGeometry(100, 200, 50);
  const vertCount = boxGeo.attributes.position.count;
  const skinIndices = new Uint16Array(vertCount * 4);
  const skinWeights = new Float32Array(vertCount * 4);
  for (let i = 0; i < vertCount; i++) skinWeights[i * 4] = 1;
  boxGeo.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(skinIndices, 4));
  boxGeo.setAttribute('skinWeight', new THREE.Float32BufferAttribute(skinWeights, 4));

  const skinned = new THREE.SkinnedMesh(boxGeo, new THREE.MeshStandardMaterial({ name: 'ExtMat' }));
  skinned.name = 'ExternalSkinPiece';
  wrapper.add(skinned);

  root.updateMatrixWorld(true);
  skinned.bind(new THREE.Skeleton([bone]));
  // Pose the external bone by rotating 90 deg around Z: 100x200x50 becomes 2.0x1.0x0.5 m.
  bone.rotation.z = Math.PI / 2;
  root.updateMatrixWorld(true);

  const buffer = await piecesMod.exportPiece(skinned);
  const loaded = await new GLTFLoader().parseAsync(buffer, '');
  loaded.scene.updateMatrixWorld(true);

  let foundSkinned = false, foundMesh = null;
  loaded.scene.traverse(o => {
    if (o.isSkinnedMesh) foundSkinned = true;
    if (o.isMesh) foundMesh = o;
  });
  assert.equal(foundSkinned, false, 'external-bone skinned piece baked to static mesh');
  assert.ok(foundMesh, 'static mesh present on reload');
  assert.equal(foundMesh.geometry.attributes.skinIndex, undefined, 'skinIndex stripped from baked static geometry');
  assert.equal(foundMesh.geometry.attributes.skinWeight, undefined, 'skinWeight stripped from baked static geometry');

  const box = new THREE.Box3().setFromObject(loaded.scene, true);
  const size = box.getSize(new THREE.Vector3());
  near(size.x, 2.0, 1e-3);
  near(size.y, 1.0, 1e-3);
  near(size.z, 0.5, 1e-3);
  near((box.min.x + box.max.x) / 2, 0, 1e-3);
  near(box.min.y, 0, 1e-3);
  near((box.min.z + box.max.z) / 2, 0, 1e-3);
  assert.equal(countTriangles(loaded.scene), 12, 'triangle count preserved');
});

await test('piece_grid_select_none_returns_empty_list', async () => {
  const host = document.createElement('div');
  document.body.append(host);
  const root = new THREE.Group();
  const a = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial()); a.name = 'Chair';
  const b = new THREE.Mesh(new THREE.BoxGeometry(0.9, 2.1, 0.08), new THREE.MeshStandardMaterial()); b.name = 'Door';
  root.add(a, b);
  const pieces = piecesMod.findPieces(root);

  const ac = new AbortController();
  const promise = gridMod.pickPieces(host, pieces, { signal: ac.signal });
  await new Promise(r => setTimeout(r, 0));

  const rows = host.querySelectorAll('[data-piece-row]');
  assert.equal(rows.length, 2);
  // All checked at first
  assert.equal(host.querySelector('[data-piece-check="0"]').checked, true);
  assert.equal(host.querySelector('[data-piece-check="1"]').checked, true);
  // Suggested kinds from piece sizes
  assert.equal(host.querySelector('[data-piece-kind="0"]').value, 'furniture');
  assert.equal(host.querySelector('[data-piece-kind="1"]').value, 'door');

  await click(host.querySelector('[data-action="select-none"]'));
  assert.equal(host.querySelector('[data-piece-check="0"]').checked, false);
  assert.equal(host.querySelector('[data-piece-check="1"]').checked, false);

  await click(host.querySelector('[data-action="import-selected"]'));
  const result = await promise;
  assert.deepEqual(result, [], 'Select none then Import selected returns empty list');
  assert.equal(host.querySelector('[data-piece-grid]'), null, 'grid cleaned up after submit');
  host.remove();
});

await test('piece_grid_keep_whole_cancel_abort_and_edits', async () => {
  const host = document.createElement('div');
  document.body.append(host);
  const root = new THREE.Group();
  const a = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial()); a.name = 'LampA';
  const b = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial()); b.name = 'LampB';
  root.add(a, b);
  const pieces = piecesMod.findPieces(root);

  // Keep as one model -> 'whole'
  const p1 = gridMod.pickPieces(host, pieces, { signal: new AbortController().signal });
  await new Promise(r => setTimeout(r, 0));
  await click(host.querySelector('[data-action="keep-whole"]'));
  assert.equal(await p1, 'whole');

  // Cancel -> null
  const p2 = gridMod.pickPieces(host, pieces, { signal: new AbortController().signal });
  await new Promise(r => setTimeout(r, 0));
  await click(host.querySelector('[data-action="cancel"]'));
  assert.equal(await p2, null);

  // Abort signal -> null
  const ac = new AbortController();
  const p3 = gridMod.pickPieces(host, pieces, { signal: ac.signal });
  await new Promise(r => setTimeout(r, 0));
  ac.abort();
  assert.equal(await p3, null);
  assert.equal(host.querySelector('[data-piece-grid]'), null);

  // Edit name, kind, uncheck one -> returns [{piece, name, kind}]
  const p4 = gridMod.pickPieces(host, pieces, { signal: new AbortController().signal });
  await new Promise(r => setTimeout(r, 0));
  host.querySelector('[data-piece-name="0"]').value = 'Desk lamp';
  host.querySelector('[data-piece-kind="0"]').value = 'lamp';
  host.querySelector('[data-piece-check="1"]').checked = false;
  await fire(host.querySelector('[data-piece-check="1"]'), 'change');
  await click(host.querySelector('[data-action="import-selected"]'));
  const kept = await p4;
  assert.equal(kept.length, 1);
  assert.equal(kept[0].piece, pieces[0]);
  assert.equal(kept[0].name, 'Desk lamp');
  assert.equal(kept[0].kind, 'lamp');
  host.remove();
});

await test('piece_grid_caps_at_200_rows_and_reports_hidden_count', async () => {
  const host = document.createElement('div');
  document.body.append(host);
  const root = new THREE.Group();
  const sharedGeo = new THREE.BoxGeometry(0.5, 0.5, 0.5);
  const sharedMat = new THREE.MeshStandardMaterial();
  for (let i = 0; i < 215; i++) {
    const m = new THREE.Mesh(sharedGeo, sharedMat);
    m.name = `Item ${i + 1}`;
    root.add(m);
  }
  const pieces = piecesMod.findPieces(root);
  assert.equal(pieces.length, 215);

  const p = gridMod.pickPieces(host, pieces, { signal: new AbortController().signal });
  await new Promise(r => setTimeout(r, 0));
  assert.equal(host.querySelectorAll('[data-piece-row]').length, 200, 'at most 200 rows rendered');
  const overflow = host.querySelector('[data-piece-grid-overflow]');
  assert.ok(overflow, 'overflow notice shown');
  assert.match(overflow.textContent, /\b15\b/, 'overflow notice states 15 hidden pieces');

  await click(host.querySelector('[data-action="cancel"]'));
  assert.equal(await p, null);
  host.remove();
});

await test('editor_imports_multi_piece_keep_cancel_and_whole', async () => {
  const { GLTFExporter } = await import('three/addons/exporters/GLTFExporter.js');
  const { mountImports } = await import(file('static/twin/editor/imports.js'));
  const { forgetImport } = await import(file('static/twin/twin_library.js'));

  // Build a 3-piece GLB under a 0.01 scaled wrapper
  const root = new THREE.Group();
  const wrapper = new THREE.Group();
  wrapper.scale.setScalar(0.01);
  root.add(wrapper);
  for (const [name, dims] of [['LampOne', [40, 120, 40]], ['LampTwo', [30, 80, 30]], ['ChairThree', [60, 90, 60]]]) {
    const m = new THREE.Mesh(new THREE.BoxGeometry(...dims), new THREE.MeshStandardMaterial({ name: name + 'Mat' }));
    m.name = name;
    wrapper.add(m);
  }
  const packBytes = await new GLTFExporter().parseAsync(root, { binary: true });

  const host = document.createElement('div');
  const scene = document.createElement('div'); scene.id = 'editor-scene';
  const picker = document.createElement('input'); picker.id = 'library-import-files';
  const status = document.createElement('output'); status.id = 'library-status';
  const jobStatus = document.createElement('output'); jobStatus.id = 'library-jobs';
  const canvas = document.createElement('canvas');
  host.append(scene, picker, status, jobStatus);
  document.body.append(host);

  window.chfBase = '/';
  window.twinObjectSchema = { kinds: { furniture: {}, lamp: {}, decor: {}, door: {}, window: {}, other: {} } };
  window.showGlobalAlert = msg => { throw new Error('unexpected alert: ' + msg); };
  const origRender = Renderer.prototype.render;
  Renderer.prototype.render = function(s, c) {
    if (this.domElement && !this.domElement.toDataURL) {
      this.domElement.toDataURL = () => 'data:image/png;base64,iVBORw0KGgo=';
    }
    return origRender.call(this, s, c);
  };

  const uploads = new Map(), entries = new Map(), uploadedBytes = new Map(), deleted = [], added = [], deletedJobs = [], deletedImports = [], changedOptions = [];
  let seq = 0, upSeq = 0, failingFix = false;
  globalThis.fetch = async (input, opts = {}) => {
    const url = typeof input === 'string' ? input : input.url;
    const json = v => new Response(JSON.stringify(v), { status: 200 });
    if (url.includes('/models/online/jobs/') && opts.method === 'DELETE') {
      deletedJobs.push(url); return json({ ok: true });
    }
    if (url.endsWith('/import-settings')) return json({ limit_mb: 50, unpacked_limit_mb: 200 });
    if (url.endsWith('/imports')) return json([]);
    if (url.endsWith('/imports/uploads') && opts.method === 'POST') {
      const id = 'up-' + (++upSeq);
      uploads.set(id, { meta: JSON.parse(opts.body), chunks: [] });
      return json({ upload_id: id, chunk_bytes: 4 * 1024 * 1024 });
    }
    const ch = url.match(/\/imports\/uploads\/([^/]+)\/(\d+)$/);
    if (ch && opts.method === 'PUT') {
      uploads.get(ch[1]).chunks.push(await opts.body.arrayBuffer());
      return json({ ok: true });
    }
    const fin = url.match(/\/imports\/uploads\/([^/]+)\/finish$/);
    if (fin && opts.method === 'POST') {
      const up = uploads.get(fin[1]);
      if (up.meta.asset_id) {
        const rec = entries.get(up.meta.asset_id);
        rec.lods.push({ name: up.meta.lod, percent: up.meta.percent, revision: 1 });
        rec.files[up.meta.lod] = true;
        rec.revision++;
        return json(rec);
      }
      const total = up.chunks.reduce((n, b) => n + b.byteLength, 0);
      const merged = new Uint8Array(total);
      let off = 0;
      for (const b of up.chunks) { merged.set(new Uint8Array(b), off); off += b.byteLength; }
      const id = 'import-' + String(++seq).padStart(32, '0');
      const rec = { id, name: up.meta.name, kind: 'other', model: 'original.glb', files: { 'original.glb': true }, lods: [], revision: 1, lod_percent: [100, 25, 5], parts: [] };
      entries.set(id, rec);
      uploadedBytes.set(id, merged.buffer);
      return json(rec);
    }
    const modelPatch = url.match(/\/models\/(import-[0-9a-f]+)$/);
    if (modelPatch && !opts.method) return json(entries.get(modelPatch[1]));
    if (modelPatch && opts.method === 'PATCH') {
      if (failingFix && JSON.parse(opts.body).fix) return new Response(JSON.stringify({ detail: 'Fix write failed' }), { status: 500 });
      const rec = entries.get(modelPatch[1]);
      Object.assign(rec, JSON.parse(opts.body));
      rec.revision++;
      return json(rec);
    }
    const impFile = url.match(/\/twin\/imports\/(import-[0-9a-f]+)\//);
    if (impFile) {
      return new Response(uploadedBytes.get(impFile[1]), { status: 200 });
    }
    const imp = url.match(/\/imports\/(import-[0-9a-f]+)$/);
    if (imp) {
      const rec = entries.get(imp[1]);
      if (opts.method === 'PATCH') { Object.assign(rec, JSON.parse(opts.body)); rec.revision++; return json(rec); }
      if (opts.method === 'DELETE') { deleted.push(imp[1]); deletedImports.push(url); entries.delete(imp[1]); return json({ ok: true }); }
    }
    throw new Error('unexpected fetch: ' + opts.method + ' ' + url);
  };

  const ac = new AbortController();
  try {
    const imports = mountImports({ canvas, kit: {}, canEdit: () => true, signal: ac.signal, changed: async (e, o) => { if (o?.added) { added.push(e); changedOptions.push(o); } } });
    // 1) Multi-piece import: keep 2 of 3 pieces
    picker.files = [new File([packBytes], 'pack.glb', { type: 'model/gltf-binary' })];
    const run1 = fire(picker, 'change');
    for (let i = 0; i < 60 && !host.querySelector('[data-piece-grid]'); i++) await new Promise(r => setTimeout(r, 10));
    assert.equal(host.querySelectorAll('[data-piece-row]').length, 3);
    host.querySelector('[data-piece-name="0"]').value = 'Desk Lamp 1';
    host.querySelector('[data-piece-kind="0"]').value = 'lamp';
    host.querySelector('[data-piece-kind="1"]').value = 'lamp';
    host.querySelector('[data-piece-check="2"]').checked = false;
    await click(host.querySelector('[data-action="import-selected"]'));
    await run1;
    assert.equal(added.length, 2, 'two pieces added in editor');
    assert.equal(added[0].name, 'Desk Lamp 1');
    assert.equal(added[0].kind, 'lamp');
    near(added[0].size[1], 1.2, 1e-2);
    near(added[1].size[1], 0.8, 1e-2);
    assert.ok(deleted.includes('import-' + '1'.padStart(32, '0')), 'original multi-piece upload deleted');

    // 2) Cancel deletes original upload and adds nothing
    picker.files = [new File([packBytes], 'pack2.glb', { type: 'model/gltf-binary' })];
    const run2 = fire(picker, 'change');
    for (let i = 0; i < 60 && !host.querySelector('[data-piece-grid]'); i++) await new Promise(r => setTimeout(r, 10));
    await click(host.querySelector('[data-action="cancel"]'));
    await run2;
    assert.equal(added.length, 2, 'Cancel adds no models');
    assert.equal(deleted.length, 2, 'Cancel deletes original upload');

    // 3) Keep as one model opens single-model details() dialog
    picker.files = [new File([packBytes], 'pack3.glb', { type: 'model/gltf-binary' })];
    const run3 = fire(picker, 'change');
    for (let i = 0; i < 60 && !host.querySelector('[data-piece-grid]'); i++) await new Promise(r => setTimeout(r, 10));
    await click(host.querySelector('[data-action="keep-whole"]'));
    for (let i = 0; i < 60 && !host.querySelector('.object-import'); i++) await new Promise(r => setTimeout(r, 10));
    const detailsDialog = host.querySelector('.object-import');
    assert.ok(detailsDialog, 'Keep as one model transitions to single-model details dialog');
    await click(detailsDialog.querySelectorAll('button').find(b => b.textContent === 'Cancel'));
    await run3;
    // Online uses the same upload/levels path, opens before download, and keeps
    // this three-piece file whole. The confirming request carries provenance.
    let deliver;
    const online = imports.add(async ({ progress }) => {
      progress('Downloading 12 / 24 bytes');
      return new Promise(resolve => { deliver = resolve; });
    }, { online: true, name: 'Catalogue Door', kind: 'door', kindReason: 'tags' });
    const early = host.querySelector('[data-online-import]');
    assert.ok(early, 'card opens before the download finishes');
    assert.equal(early.querySelector('input').value, 'Catalogue Door');
    assert.equal(early.querySelector('select').value, 'door');
    assert.ok(textOf(early).includes('Downloading 12 / 24 bytes'));
    deliver({ files: [new File([packBytes], 'online.glb')], job: 'server-job' });
    for (let i=0;i<100 && early.querySelector('[type="submit"]').disabled;i++) await new Promise(r=>setTimeout(r,10));
    assert.equal(host.querySelector('[data-piece-grid]'), null, 'online file is kept whole');
    assert.equal(early.querySelector('[type="submit"]').disabled, false);
    await click(early.querySelector('[data-size-fix]'));
    await fire(early,'submit'); await online;
    assert.equal(added.at(-1).name,'Catalogue Door');
    assert.equal(added.at(-1).kind,'door');
    assert.equal(added.at(-1).online_job,'server-job','confirming PATCH forwards online_job');
    near(added.at(-1).fix.height_m,2.032,1e-6);
    assert.equal(changedOptions.at(-1).online,true,'online additions opt into reveal and selection');
    assert.ok(changedOptions.slice(0,2).every(o=>!o.online),'hand pieces keep the original changed behavior');

    const beforeCancel = added.length;
    const cancelling = imports.add(async () => ({ files: [new File([packBytes], 'cancel-online.glb')], job: 'cancel-job' }),
      { online: true, name: 'Cancel after load', kind: 'door' });
    const cancelCard = host.querySelector('[data-online-import]');
    for(let i=0;i<100&&cancelCard.querySelector('[type="submit"]').disabled;i++) await new Promise(r=>setTimeout(r,10));
    assert.equal(cancelCard.querySelector('[type="submit"]').disabled,false,'cancel after geometry loads');
    const cancelledId = 'import-' + String(seq).padStart(32,'0');
    const cancelled = assert.rejects(cancelling,{name:'AbortError'});
    await click(cancelCard.querySelector('[data-action="cancel-online-import"]'));
    await cancelled;
    assert.ok(deletedJobs.includes('/api/house/models/online/jobs/cancel-job'),'DELETE the staged online job');
    assert.ok(deletedImports.includes('/api/house/editor/imports/'+cancelledId),'DELETE editor/imports for the unaccepted upload');
    assert.equal(entries.has(cancelledId),false);
    assert.equal(added.length,beforeCancel);
    assert.equal(host.querySelector('[data-online-import]'),null);

    failingFix = true;
    const failing = imports.add(async () => ({ files: [new File([packBytes], 'fix-failure.glb')], job: 'fix-job' }),
      { online: true, name: 'Kept despite fix failure', kind: 'door' });
    const failedCard = host.querySelector('[data-online-import]');
    for(let i=0;i<100&&failedCard.querySelector('[type="submit"]').disabled;i++) await new Promise(r=>setTimeout(r,10));
    const message = 'Model added, but the size fix could not be saved. Set its height in the Library.';
    const rejected = assert.rejects(failing,error=>error.message===message);
    await click(failedCard.querySelector('[data-size-fix]'));
    await fire(failedCard,'submit');
    await rejected;
    assert.equal(status.textContent,message);
    assert.equal(added.length,beforeCancel+1,'changed still called for the accepted model');
    assert.equal(added.at(-1).name,'Kept despite fix failure');
    assert.equal(changedOptions.at(-1).online,true);
    assert.ok(entries.has(added.at(-1).id),'accepted model remains available');
    assert.ok(!deletedJobs.some(url=>url.endsWith('/fix-job')),'accepted staging is not cancelled');
    assert.equal(host.querySelector('[data-online-import]'),null);
  } finally {
    ac.abort();
    Renderer.prototype.render = origRender;
    for (const id of entries.keys()) forgetImport(id);
    host.remove();
  }
});

await test('editor_imports_multi_piece_partial_failure_builds_accepted_and_reports_status', async () => {
  const { GLTFExporter } = await import('three/addons/exporters/GLTFExporter.js');
  const { mountImports } = await import(file('static/twin/editor/imports.js'));
  const { forgetImport } = await import(file('static/twin/twin_library.js'));

  const root = new THREE.Group();
  for (const [name, dims] of [['LampOne', [0.4, 1.2, 0.4]], ['LampTwo', [0.3, 0.8, 0.3]], ['ChairThree', [0.6, 0.9, 0.6]]]) {
    const m = new THREE.Mesh(new THREE.BoxGeometry(...dims), new THREE.MeshStandardMaterial({ name: name + 'Mat' }));
    m.name = name;
    root.add(m);
  }
  const packBytes = await new GLTFExporter().parseAsync(root, { binary: true });

  const host = document.createElement('div');
  const scene = document.createElement('div'); scene.id = 'editor-scene';
  const picker = document.createElement('input'); picker.id = 'library-import-files';
  const status = document.createElement('output'); status.id = 'library-status';
  const jobStatus = document.createElement('output'); jobStatus.id = 'library-jobs';
  const canvas = document.createElement('canvas');
  host.append(scene, picker, status, jobStatus);
  document.body.append(host);

  window.chfBase = '/';
  window.twinObjectSchema = { kinds: { furniture: {}, lamp: {}, decor: {}, door: {}, window: {}, other: {} } };
  const alerts = [];
  window.showGlobalAlert = msg => { alerts.push(msg); };
  const origRender = Renderer.prototype.render;
  Renderer.prototype.render = function(s, c) {
    if (this.domElement && !this.domElement.toDataURL) {
      this.domElement.toDataURL = () => 'data:image/png;base64,iVBORw0KGgo=';
    }
    return origRender.call(this, s, c);
  };

  const uploads = new Map(), entries = new Map(), uploadedBytes = new Map(), deleted = [], added = [], stamped = [];
  let seq = 0, upSeq = 0, nonDerivedUploads = 0;
  globalThis.fetch = async (input, opts = {}) => {
    const url = typeof input === 'string' ? input : input.url;
    const json = (v, st = 200) => new Response(JSON.stringify(v), { status: st });
    if (url.endsWith('/import-settings')) return json({ limit_mb: 50, unpacked_limit_mb: 200 });
    if (url.endsWith('/imports')) return json([]);
    if (url.endsWith('/imports/uploads') && opts.method === 'POST') {
      const meta = JSON.parse(opts.body);
      if (!meta.asset_id) nonDerivedUploads++;
      const id = 'up-' + (++upSeq);
      uploads.set(id, { meta, chunks: [], failOnFinish: !meta.asset_id && nonDerivedUploads === 3 });
      return json({ upload_id: id, chunk_bytes: 4 * 1024 * 1024 });
    }
    const ch = url.match(/\/imports\/uploads\/([^/]+)\/(\d+)$/);
    if (ch && opts.method === 'PUT') {
      uploads.get(ch[1]).chunks.push(await opts.body.arrayBuffer());
      return json({ ok: true });
    }
    const delUp = url.match(/\/imports\/uploads\/([^/]+)$/);
    if (delUp && opts.method === 'DELETE') {
      uploads.delete(delUp[1]);
      return json({ ok: true });
    }
    const fin = url.match(/\/imports\/uploads\/([^/]+)\/finish$/);
    if (fin && opts.method === 'POST') {
      const up = uploads.get(fin[1]);
      if (up.failOnFinish) return json({ detail: 'Disk full' }, 500);
      if (up.meta.asset_id) {
        const rec = entries.get(up.meta.asset_id);
        rec.lods.push({ name: up.meta.lod, percent: up.meta.percent, revision: 1 });
        rec.files[up.meta.lod] = true;
        rec.revision++;
        return json(rec);
      }
      const total = up.chunks.reduce((n, b) => n + b.byteLength, 0);
      const merged = new Uint8Array(total);
      let off = 0;
      for (const b of up.chunks) { merged.set(new Uint8Array(b), off); off += b.byteLength; }
      const id = 'import-' + String(++seq).padStart(32, '0');
      const rec = { id, name: up.meta.name, kind: 'other', model: 'original.glb', files: { 'original.glb': true }, lods: [], revision: 1, lod_percent: [100, 25, 5], parts: [] };
      entries.set(id, rec);
      uploadedBytes.set(id, merged.buffer);
      return json(rec);
    }
    const modelPatch = url.match(/\/models\/(import-[0-9a-f]+)$/);
    if (modelPatch && opts.method === 'PATCH') {
      const rec = entries.get(modelPatch[1]);
      Object.assign(rec, JSON.parse(opts.body));
      rec.revision++;
      stamped.push(rec.id);
      return json(rec);
    }
    const impFile = url.match(/\/twin\/imports\/(import-[0-9a-f]+)\//);
    if (impFile) {
      return new Response(uploadedBytes.get(impFile[1]), { status: 200 });
    }
    const imp = url.match(/\/imports\/(import-[0-9a-f]+)$/);
    if (imp) {
      const rec = entries.get(imp[1]);
      if (opts.method === 'PATCH') { Object.assign(rec, JSON.parse(opts.body)); rec.revision++; return json(rec); }
      if (opts.method === 'DELETE') { deleted.push(imp[1]); entries.delete(imp[1]); return json({ ok: true }); }
    }
    throw new Error('unexpected fetch: ' + opts.method + ' ' + url);
  };

  const ac = new AbortController();
  try {
    mountImports({ canvas, kit: {}, canEdit: () => true, signal: ac.signal, changed: async (e, o) => { if (o?.added) added.push(e); } });
    picker.files = [new File([packBytes], 'pack.glb', { type: 'model/gltf-binary' })];
    const run = fire(picker, 'change');
    for (let i = 0; i < 60 && !host.querySelector('[data-piece-grid]'); i++) await new Promise(r => setTimeout(r, 10));
    assert.equal(host.querySelectorAll('[data-piece-row]').length, 3);
    await click(host.querySelector('[data-action="import-selected"]'));
    await run;

    assert.equal(added.length, 1, 'piece 1 was added before piece 2 failed');
    const firstId = added[0].id;
    // Pump rAF frames so background drain() runs parts stamp and LOD build for piece 1.
    for (let i = 0; i < 80; i++) {
      tick();
      const rec = entries.get(firstId);
      if (stamped.includes(firstId) && (rec?.lods?.length || 0) >= 2) break;
      await new Promise(r => setTimeout(r, 15));
    }
    assert.ok(stamped.includes(firstId), 'piece 1 still gets its parts/build scheduled after piece 2 fails');
    assert.equal(entries.get(firstId)?.lods?.length, 2, 'piece 1 builds its LODs');
    assert.match(status.textContent, /1 of 3 pieces added/, 'status reports partial success count');
    assert.match(status.textContent, /LampTwo/, 'status names failed piece');
    assert.match(status.textContent, /Disk full/, 'status includes failure reason');
    assert.ok(deleted.includes('import-' + '1'.padStart(32, '0')), 'original multi-piece pack upload deleted');
  } finally {
    ac.abort();
    Renderer.prototype.render = origRender;
    for (const id of entries.keys()) forgetImport(id);
    host.remove();
  }
});

finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
