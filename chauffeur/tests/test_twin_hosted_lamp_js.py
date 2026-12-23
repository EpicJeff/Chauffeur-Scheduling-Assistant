"""Task 10: wall and ceiling lamp object mounting in generator, bake, lights and editor."""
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
const { FT } = await import(file('static/twin/twin_light_math.js'));
const { hostPoint } = await import(file('static/twin/twin_hosts.js'));
const { buildTwin } = await import(file('static/twin/twin_generator.js'));
const { mountTwin } = await import(file('static/twin/twin_view.js'));
const { rememberImport, forgetImport, disposeObject } = await import(file('static/twin/twin_library.js'));
const { placedCopies } = await import(file('static/twin/bake/model_occluders.js'));
const { objectLightsOf } = await import(file('static/twin/bake/runtime.js'));
const { hostedLampTransform, buildingTransformToWorld, copyPoint } = await import(file('static/twin/model_anchors.js'));
const { createGizmo } = await import(file('static/twin/editor/gizmo.js'));
const { createGizmo3d } = await import(file('static/twin/editor/gizmo3d.js'));
const { createHandles } = await import(file('static/twin/editor/handles.js'));
const { selectionFields } = await import(file('static/twin/editor/selection_fields.js'));

window.twinObjectSchema = JSON.parse(readFileSync(root + '/static/twin/object_schema.json'));
window.location = { href: 'http://house.test/house/editor' };
window.chfBase = '../';
globalThis.ProgressEvent = class { constructor(type, values) { this.type = type; Object.assign(this, values); } };

const near = (a, b, eps = 1e-5, msg = '') => assert.ok(Math.abs(a - b) <= eps, `${msg ? msg + ': ' : ''}${a} != ${b}`);
const nearV = (a, b, eps = 1e-5, msg = '') => b.forEach((v, i) => near(a[i], v, eps, `${msg}[${i}]`));

// Asymmetric two-part glTF lamp with distinct marker vertices so every axis and orientation is unambiguous:
// - Brass base triangle: back at z=-0.1 (mount at [0, 0.2, -0.1]), front at z=+0.05, up to y=0.4
// - Shade triangle: centred around [0, 0.3, 0.15], height up to y=0.8
function makeLampGltf(brassVerts, shadeVerts) {
  const bArr = new Float32Array(brassVerts), sArr = new Float32Array(shadeVerts);
  const uvs = new Float32Array([0, 0, 1, 0, 0.5, 1, 0, 0, 1, 0, 0.5, 1]);
  const buf = Buffer.concat([Buffer.from(bArr.buffer), Buffer.from(sArr.buffer), Buffer.from(uvs.buffer)]);
  const bounds = arr => {
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < arr.length; i += 3) for (let k = 0; k < 3; k++) {
      lo[k] = Math.min(lo[k], arr[i + k]); hi[k] = Math.max(hi[k], arr[i + k]);
    }
    return [lo, hi];
  };
  const [bMin, bMax] = bounds(brassVerts), [sMin, sMax] = bounds(shadeVerts);
  return {
    asset: { version: '2.0' }, scene: 0, scenes: [{ nodes: [0, 1] }],
    nodes: [{ name: 'Brass', mesh: 0 }, { name: 'Shade', mesh: 1 }],
    meshes: [
      { primitives: [{ attributes: { POSITION: 0, TEXCOORD_0: 2 }, material: 0 }] },
      { primitives: [{ attributes: { POSITION: 1, TEXCOORD_0: 3 }, material: 1 }] },
    ],
    materials: [
      { name: 'Brass', pbrMetallicRoughness: { baseColorFactor: [0.6, 0.45, 0.2, 1] } },
      { name: 'Shade', pbrMetallicRoughness: { baseColorFactor: [0.95, 0.9, 0.8, 1] } },
    ],
    buffers: [{ uri: 'data:application/octet-stream;base64,' + buf.toString('base64'), byteLength: buf.byteLength }],
    bufferViews: [
      { buffer: 0, byteOffset: 0, byteLength: bArr.byteLength },
      { buffer: 0, byteOffset: bArr.byteLength, byteLength: sArr.byteLength },
      { buffer: 0, byteOffset: bArr.byteLength + sArr.byteLength, byteLength: 24 },
      { buffer: 0, byteOffset: bArr.byteLength + sArr.byteLength + 24, byteLength: 24 },
    ],
    accessors: [
      { bufferView: 0, componentType: 5126, count: 3, type: 'VEC3', min: bMin, max: bMax },
      { bufferView: 1, componentType: 5126, count: 3, type: 'VEC3', min: sMin, max: sMax },
      { bufferView: 2, componentType: 5126, count: 3, type: 'VEC2' },
      { bufferView: 3, componentType: 5126, count: 3, type: 'VEC2' },
    ],
  };
}

// Sconce: bounds x in [-0.1, 0.1], y in [0, 0.4], z in [-0.1, 0.2] -> bottom centre is [0, 0, 0.05],
// wait: make bounds symmetric in x and z so normaliseModel leaves coordinates exact!
// x in [-0.1, 0.1], y in [0, 0.4], z in [-0.1, 0.1] -> bottom centre is [0, 0, 0] exactly!
const sconceVertsBrass = [0, 0.2, -0.1,  -0.1, 0.0, 0.0,  0.1, 0.0, 0.0];
const sconceVertsShade = [0, 0.3, 0.1,   -0.05, 0.4, 0.05, 0.05, 0.4, 0.05];
const sconceDoc = makeLampGltf(sconceVertsBrass, sconceVertsShade);

// Pendant: bounds x in [-0.2, 0.2], y in [0, 0.8], z in [-0.2, 0.2] -> bottom centre [0, 0, 0] exactly!
// Top mount at [0, 0.8, 0], dir [0, 1, 0]; light bulb inside shade at [0, 0.2, 0].
const pendantVertsBrass = [0, 0.8, 0,   -0.05, 0.4, -0.05,  0.05, 0.4, 0.05];
const pendantVertsShade = [-0.2, 0.0, -0.2,  0.2, 0.0, 0.2,  0.0, 0.3, 0.0];
const pendantDoc = makeLampGltf(pendantVertsBrass, pendantVertsShade);

const ids = {
  sconce: 'import-' + 'a'.repeat(32),
  sconceBare: 'import-' + 'b'.repeat(32),
  sconceBareFixed: 'import-' + '1'.repeat(32),
  sconcePlain: 'import-' + '2'.repeat(32),
  pendant: 'import-' + 'c'.repeat(32),
  pendantBare: 'import-' + 'd'.repeat(32),
  pendantNoLight: 'import-' + 'e'.repeat(32),
  sconceLod: 'import-' + 'f'.repeat(32),
};

const parts = [{ key: 'Brass', has_uv: true }, { key: 'Shade', has_uv: true }];
const records = {
  [ids.sconce]: {
    id: ids.sconce, kind: 'lamp', model: 'sconce.gltf', files: { 'sconce.gltf': true },
    parts, parts_version: 1, glow: ['Shade'], size: [0.2, 0.4, 0.2],
    anchors: [
      { id: 'mount', kind: 'mount', at: [0, 0.2, -0.1], dir: [0, 0, -1] },
      { id: 'bulb', kind: 'light', at: [0, 0.3, 0.08], dir: [0, 1, 0] },
    ],
  },
  [ids.sconceBare]: {
    id: ids.sconceBare, kind: 'lamp', model: 'sconce.gltf', files: { 'sconce.gltf': true },
    parts, parts_version: 1, glow: ['Shade'], size: [0.2, 0.4, 0.2],
    anchors: [{ id: 'bulb', kind: 'light', at: [0, 0.3, 0.08], dir: [0, 1, 0] }],
  },
  [ids.sconceBareFixed]: {
    id: ids.sconceBareFixed, kind: 'lamp', model: 'sconce.gltf', files: { 'sconce.gltf': true },
    parts, parts_version: 1, glow: ['Shade'], size: [0.2, 0.4, 0.2],
    fix: { height_m: 0.8, turn: 90 },
    anchors: [{ id: 'bulb', kind: 'light', at: [0, 0.3, 0.08], dir: [0, 1, 0] }],
  },
  [ids.sconcePlain]: {
    id: ids.sconcePlain, kind: 'lamp', model: 'sconce.gltf', files: { 'sconce.gltf': true },
    parts, parts_version: 1, size: [0.2, 0.4, 0.2],
  },
  [ids.pendant]: {
    id: ids.pendant, kind: 'lamp', model: 'pendant.gltf', files: { 'pendant.gltf': true },
    parts, parts_version: 1, glow: ['Shade'], size: [0.4, 0.8, 0.4],
    anchors: [
      { id: 'mount', kind: 'mount', at: [0, 0.8, 0], dir: [0, 1, 0] },
      { id: 'bulb', kind: 'light', at: [0, 0.2, 0], dir: [0, -1, 0] },
    ],
  },
  [ids.pendantBare]: {
    id: ids.pendantBare, kind: 'lamp', model: 'pendant.gltf', files: { 'pendant.gltf': true },
    parts, parts_version: 1, glow: ['Shade'], size: [0.4, 0.8, 0.4],
    anchors: [{ id: 'bulb', kind: 'light', at: [0, 0.6, 0], dir: [0, 1, 0] }],
  },
  [ids.pendantNoLight]: {
    id: ids.pendantNoLight, kind: 'lamp', model: 'pendant.gltf', files: { 'pendant.gltf': true },
    parts, parts_version: 1, glow: ['Shade'], size: [0.4, 0.8, 0.4],
    anchors: [{ id: 'mount', kind: 'mount', at: [0, 0.8, 0], dir: [0, 1, 0] }],
  },
  [ids.sconceLod]: {
    id: ids.sconceLod, kind: 'lamp', model: 'sconce.gltf',
    files: { 'sconce.gltf': true, 'lod1.glb': true },
    lods: [{ name: 'lod1.glb', percent: 25, revision: 1 }],
    parts, parts_version: 1, glow: ['Shade'], size: [0.2, 0.4, 0.2],
    anchors: [
      { id: 'mount', kind: 'mount', at: [0, 0.2, -0.1], dir: [0, 0, -1] },
      { id: 'bulb', kind: 'light', at: [0, 0.3, 0.08], dir: [0, 1, 0] },
    ],
  },
};
for (const r of Object.values(records)) rememberImport(r);

const prevFetch = globalThis.fetch;
globalThis.fetch = async input => {
  const url = typeof input === 'string' ? input : input.url;
  if (url.startsWith('data:')) return new Response(Buffer.from(url.split(',')[1], 'base64'));
  const doc = url.includes('pendant') ? pendantDoc : sconceDoc;
  return new Response(JSON.stringify(doc), { status: 200, headers: { 'content-type': 'model/gltf+json' } });
};

function makePlan(items, { position = [10, 20], rotation = 35, base = 2 } = {}) {
  const rect = [[0, 0], [12, 0], [12, 10], [0, 10]];
  return {
    units: 'ft', materials: {}, site: {},
    buildings: [{
      id: 'b1', position, rotation, base,
      levels: [{ id: 'L1', elevation: 0, ceiling: 9, outline: rect }],
      walls: [
        { id: 'w-south', level: 'L1', from: [0, 0], to: [12, 0], joints: ['j0', 'j1'], thickness: 0.5, height: 9, state: 'settled' },
        { id: 'w-east', level: 'L1', from: [12, 0], to: [12, 10], joints: ['j1', 'j2'], thickness: 0.5, height: 9, state: 'settled' },
      ],
      rooms: [{ id: 'r1', level: 'L1', polygon: rect, state: 'settled' }],
      openings: [], roof: { sections: [] }, items, anchors: [],
    }],
  };
}

function worldVertsOf(twin, buildingId, pieceId) {
  twin.root.updateMatrixWorld(true);
  const out = [];
  for (const obj of twin.pieces.get(`${buildingId}:${pieceId}`) || []) {
    obj.traverse(m => {
      if (!m.isMesh || !m.geometry?.attributes?.position) return;
      const pos = m.geometry.attributes.position, ranges = m.userData.snapRanges || m.geometry.userData.snapRanges;
      const slice = ranges ? ranges.filter(r => r.pieceId === pieceId && r.buildingId === buildingId)
        : [{ start: 0, count: pos.count }];
      for (const r of slice) {
        const v = new THREE.Vector3();
        for (let i = r.start; i < r.start + r.count; i++) {
          v.fromBufferAttribute(pos, i).applyMatrix4(m.matrixWorld);
          out.push(v.toArray());
        }
      }
    });
  }
  return out;
}

function buildingWorldPoint(b, ptFt) {
  const a = (b.rotation || 0) * Math.PI / 180, p = b.position || [0, 0];
  return [
    (p[0] + Math.cos(a) * ptFt[0] - Math.sin(a) * ptFt[1]) * FT,
    (ptFt[2] + (b.base || 0)) * FT,
    -(p[1] + Math.sin(a) * ptFt[0] + Math.cos(a) * ptFt[1]) * FT,
  ];
}

function copyMatrix(copy) {
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(...copy.rot.map(v => v * Math.PI / 180)));
  return m.compose(new THREE.Vector3(...copy.at), q, new THREE.Vector3(...copy.scale));
}

try {
  // Free building models use the same YXZ tilt as the viewport operation and
  // bake fingerprint, including upper-level placement without a host.
  {
    const item={id:'free-tilt',asset:ids.sconcePlain,position:[4,5],level:'L2',pitch:27,rotation:43,roll:-19};
    const plan=makePlan([item]), b=plan.buildings[0];
    b.levels.push({id:'L2',elevation:10,ceiling:9,outline:b.levels[0].outline});
    const twin=buildTwin(plan,kit,'high',{viewing:false});await twin.ready;
    const copy=placedCopies(plan,records).find(c=>c.id==='item:b1:free-tilt');
    assert.ok(copy,'free model in bake copies');
    nearV(copy.at,buildingWorldPoint(b,[4,5,10]),1e-6,'free model uses upper-level elevation');
    const q=new THREE.Quaternion().setFromEuler(new THREE.Euler(27*Math.PI/180,(43+b.rotation)*Math.PI/180,-19*Math.PI/180,'YXZ'));
    const matrix=new THREE.Matrix4().compose(new THREE.Vector3(...copy.at),q,new THREE.Vector3(...copy.scale));
    const verts=worldVertsOf(twin,'b1',item.id);assert.ok(verts.length>=6,'free tilted model rendered');
    for(const local of [sconceVertsBrass.slice(0,3),sconceVertsShade.slice(0,3)]) {
      const want=new THREE.Vector3(...local).applyMatrix4(matrix);
      assert.ok(verts.some(v=>new THREE.Vector3(...v).distanceTo(want)<1e-4),'rendered tilt matches bake transform');
    }
    disposeObject(twin.root);console.log('ok free building tilt renders and matches bake placement');
  }
  // Every anchor render path belongs to its authored free-object level.
  {
    const plan=makePlan([]), b=plan.buildings[0];
    b.levels.push({id:'L2',elevation:10,ceiling:9,outline:b.levels[0].outline});
    b.anchors=['switch','parking','meter','electric_panel','charger'].map(kind=>
      ({id:`upper-${kind}`,kind,level:'L2',position:[4,5],rotation:20}));
    // The headless DOM only supplies a WebGL context; parking draws a 2D glyph.
    const createElement=document.createElement;
    document.createElement=tag=>{
      const node=createElement(tag);
      if(tag==='canvas')node.getContext=()=>({scale(){},beginPath(){},arc(){},stroke(){}});
      return node;
    };
    let twin;
    try {twin=buildTwin(plan,kit,'high',{viewing:false,showAnchors:true});await twin.ready;}
    finally {document.createElement=createElement;}
    for(const anchor of b.anchors) {
      const bounds=twin.pieceBounds.get(`b1:${anchor.id}`);
      assert.ok(bounds,'free anchor has geometry: '+anchor.kind);
      let group=bounds.group;
      while(group && group!==twin.groups.levels['b1:L2'])group=group.parent;
      assert.ok(group===twin.groups.levels['b1:L2'],'upper anchor belongs to L2: '+anchor.kind);
    }
    disposeObject(twin.root);console.log('ok free upper-level anchors use L2 group');
  }
  // 1. Wall lamp with mount anchor (both left & right sides, rotated building, non-zero base)
  {
    const plan = makePlan([
      { id: 'w-left', asset: ids.sconce, object_kind: 'lamp', emissive: true, rotation: 0, scale: 1.2, state: 'settled',
        host: { wall: 'w-south', side: 'left', at: 6, z: 5.5 } },
      { id: 'w-right', asset: ids.sconce, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { wall: 'w-south', side: 'right', at: 6, z: 5.5 } },
      { id: 'w-rot', asset: ids.sconce, object_kind: 'lamp', emissive: true, rotation: 90, state: 'settled',
        host: { wall: 'w-south', side: 'left', at: 3, z: 5.5 } },
      { id: 'w-bare', asset: ids.sconceBare, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { wall: 'w-south', side: 'left', at: 9, z: 5.5 } },
      { id: 'w-lod', asset: ids.sconceLod, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { wall: 'w-south', side: 'left', at: 6, z: 5.5 } },
    ]);
    const b = plan.buildings[0];
    const twin = buildTwin(plan, kit, 'high', { viewing: false });
    await twin.ready;
    const copies = placedCopies(plan, records);
    const lights = objectLightsOf(twin.root, {}).lights;

    for (const item of b.items) {
      const rec = records[item.asset];
      const pt = hostPoint(b, item.host, item.offset || 0);
      const localT = hostedLampTransform(b, item, pt, rec);
      assert.ok(localT, `hostedLampTransform exists for ${item.id}`);
      const worldT = buildingTransformToWorld(b, b.base, localT);
      const expectedMatrix = new THREE.Matrix4().compose(worldT.position, worldT.quaternion, new THREE.Vector3(...worldT.scale));

      // Verify Bake placedCopies matrix matches Generator world matrix!
      const copy = copies.find(c => c.id === `item:b1:${item.id}`);
      assert.ok(copy, `placedCopies has ${item.id}`);
      const bakeMatrix = copyMatrix(copy);
      nearV(bakeMatrix.elements, expectedMatrix.elements, 1e-4, `bake vs generator matrix for ${item.id}`);

      // Verify Generator vertex 0 of Brass (which is [0, 0.2, -0.1], the mount point on sconce!)
      const verts = worldVertsOf(twin, 'b1', item.id);
      assert.ok(verts.length >= 6, `vertices rendered for ${item.id}`);
      const expectedV0 = new THREE.Vector3(...sconceVertsBrass.slice(0, 3)).applyMatrix4(expectedMatrix);
      assert.ok(verts.some(v => Math.hypot(v[0] - expectedV0.x, v[1] - expectedV0.y, v[2] - expectedV0.z) < 1e-4),
        `${item.id}: generator vertex matches shared transform`);

      // Mount point (explicit or default back centre [0, 0.2, -0.1]) lands ON the wall surface!
      const surfWorld = buildingWorldPoint(b, pt);
      nearV(expectedV0.toArray(), surfWorld, 1e-4, `${item.id}: mount point on wall face`);

      // Verify object light sits IN FRONT of the wall (into the room on the drop side)!
      const light = lights.find(l => l.device === `object:b1:${item.id}`);
      assert.ok(light, `object light found for ${item.id}`);
      const expectedLightM = copyPoint(rec, rec.anchors.find(a => a.kind === 'light').at).applyMatrix4(expectedMatrix);
      nearV([light.at[0] * FT, light.at[2] * FT, -light.at[1] * FT], expectedLightM.toArray(), 1e-4, `${item.id}: objectLight matches oriented bulb`);
    }

    // Check left vs right sides: bulbs are on opposite sides of the wall!
    const lLeft = lights.find(l => l.device === 'object:b1:w-left');
    const lRight = lights.find(l => l.device === 'object:b1:w-right');
    const wallCenterWorld = buildingWorldPoint(b, [6, 0, 5.5]);
    const wallLeftNormal = new THREE.Vector3(0, 0, -1).applyAxisAngle(new THREE.Vector3(0, 1, 0), 35 * Math.PI / 180);
    const leftOffset = new THREE.Vector3(lLeft.at[0] * FT, lLeft.at[2] * FT, -lLeft.at[1] * FT).sub(new THREE.Vector3(...wallCenterWorld)).dot(wallLeftNormal);
    const rightOffset = new THREE.Vector3(lRight.at[0] * FT, lRight.at[2] * FT, -lRight.at[1] * FT).sub(new THREE.Vector3(...wallCenterWorld)).dot(wallLeftNormal);
    assert.ok(leftOffset > 0.2, `left wall lamp bulb is on +left side (${leftOffset})`);
    assert.ok(rightOffset < -0.2, `right wall lamp bulb is on -left (right) side (${rightOffset})`);

    // Check rotation=90 turns about the wall normal (mount stays pinned, bulb shifts horizontally/vertically around normal)
    const lRot = lights.find(l => l.device === 'object:b1:w-rot');
    const rotWallWorld = buildingWorldPoint(b, hostPoint(b, b.items.find(i => i.id === 'w-rot').host));
    // Unrotated bulb is +0.1m above mount (y=+0.1). Turned 90 deg about wall normal, dy becomes 0!
    near(lRot.at[2] * FT, rotWallWorld[1], 1e-4, 'w-rot: 90 deg spin about wall normal rotates +y horizontal');

    // Check LOD light position matches non-LOD light position (at scale 1):
    const lLod = lights.find(l => l.device === 'object:b1:w-lod');
    assert.ok(lLod, 'LOD wall lamp has object light');
    disposeObject(twin.root);

    // 1b. Review check: 0.2 x 0.4 x 0.2 m bare sconce (no mount anchor) on wall at [6, 0.25, 5] ft
    //     has its back face flush with the wall and centred at host height (with and without fix).
    const barePlan = makePlan([
      { id: 'w-bare-exact', asset: ids.sconceBare, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { wall: 'w-south', side: 'left', at: 6, z: 5 } },
      { id: 'w-bare-fixed', asset: ids.sconceBareFixed, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { wall: 'w-south', side: 'left', at: 6, z: 5 } },
    ], { position: [0, 0], rotation: 0, base: 0 });
    const bareTwin = buildTwin(barePlan, kit, 'high', { viewing: false });
    await bareTwin.ready;
    {
      const verts = worldVertsOf(bareTwin, 'b1', 'w-bare-exact');
      const planYs = verts.map(v => -v[2] / FT), planZs = verts.map(v => v[1] / FT);
      near(Math.min(...planYs), 0.25, 1e-4, 'bare sconce back face flush with wall at y=0.25 ft');
      near(Math.max(...planYs), 0.25 + 0.2 / FT, 1e-4, 'bare sconce protrudes into room');
      near(Math.min(...planZs), 5 - 0.2 / FT, 1e-4, 'bare sconce bottom symmetric below host height');
      near(Math.max(...planZs), 5 + 0.2 / FT, 1e-4, 'bare sconce top symmetric above host height');
      assert.ok(verts.some(v => Math.hypot(v[0] / FT - 6, -v[2] / FT - 0.25, v[1] / FT - 5) < 1e-4),
        'bare sconce back centre [0, 0.2, -0.1] lands at [6, 0.25, 5] ft');
    }
    {
      const verts = worldVertsOf(bareTwin, 'b1', 'w-bare-fixed');
      const planYs = verts.map(v => -v[2] / FT), planZs = verts.map(v => v[1] / FT);
      near(Math.min(...planYs), 0.25, 1e-4, 'fixed bare sconce back face flush with wall');
      near(Math.min(...planZs), 5 - 0.4 / FT, 1e-4, 'fixed bare sconce scaled height symmetric around host z');
      near(Math.max(...planZs), 5 + 0.4 / FT, 1e-4, 'fixed bare sconce scaled top symmetric around host z');
      assert.ok(verts.some(v => Math.hypot(v[0] / FT - 6, -v[2] / FT - 0.25, v[1] / FT - 5) < 1e-4),
        'fixed bare sconce original back centre lands at [6, 0.25, 5] ft');
    }
    disposeObject(bareTwin.root);
    console.log('ok wall lamp generator, bake matrix, defaults, rotation, LOD and object light');
  }

  // 2. Ceiling lamps (with mount, without mount default, without light anchors, rotated)
  {
    const plan = makePlan([
      { id: 'c-mount', asset: ids.pendant, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { ceiling: 'r1', u: 0.5, v: 0.5 } },
      { id: 'c-rot', asset: ids.pendant, object_kind: 'lamp', emissive: true, rotation: 90, state: 'settled',
        host: { ceiling: 'r1', u: 0.3, v: 0.5 } },
      { id: 'c-bare', asset: ids.pendantBare, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { ceiling: 'r1', u: 0.7, v: 0.5 } },
      { id: 'c-nolight', asset: ids.pendantNoLight, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { ceiling: 'r1', u: 0.5, v: 0.25 } },
    ]);
    const b = plan.buildings[0];
    const ceilingY = (b.base + 9) * FT;
    const twin = buildTwin(plan, kit, 'high', { viewing: false });
    await twin.ready;
    const copies = placedCopies(plan, records);
    const lights = objectLightsOf(twin.root, {}).lights;

    for (const item of b.items) {
      const rec = records[item.asset];
      const pt = hostPoint(b, item.host, item.offset || 0);
      const localT = hostedLampTransform(b, item, pt, rec);
      const worldT = buildingTransformToWorld(b, b.base, localT);
      const expectedMatrix = new THREE.Matrix4().compose(worldT.position, worldT.quaternion, new THREE.Vector3(...worldT.scale));
      const copy = copies.find(c => c.id === `item:b1:${item.id}`);
      nearV(copyMatrix(copy).elements, expectedMatrix.elements, 1e-4, `ceiling bake vs generator matrix for ${item.id}`);

      // Every vertex hangs AT OR BELOW the ceiling!
      const verts = worldVertsOf(twin, 'b1', item.id);
      const maxY = Math.max(...verts.map(v => v[1]));
      const minY = Math.min(...verts.map(v => v[1]));
      assert.ok(maxY <= ceilingY + 1e-4, `${item.id}: maxY ${maxY} <= ceiling ${ceilingY}`);
      assert.ok(minY < ceilingY - 0.5, `${item.id}: minY ${minY} hangs well below ceiling ${ceilingY}`);

      // Light sits UNDER the ceiling, NEVER above!
      const light = lights.find(l => l.device === `object:b1:${item.id}`);
      assert.ok(light, `ceiling light exists for ${item.id}`);
      const lightY = light.at[2] * FT;
      assert.ok(lightY < ceilingY - 0.1, `${item.id}: lightY ${lightY} is under ceiling ${ceilingY}`);
    }
    // Check c-mount light sits specifically at ceilingY - 0.6m (mount at 0.8, bulb at 0.2)
    near(lights.find(l => l.device === 'object:b1:c-mount').at[2] * FT, ceilingY - 0.6, 1e-4, 'c-mount bulb 0.6m below ceiling');
    // Check c-bare (DEFAULT_MOUNT flipped upside down): bulb at [0, 0.6, 0] sits 0.6m below ceiling!
    near(lights.find(l => l.device === 'object:b1:c-bare').at[2] * FT, ceilingY - 0.6, 1e-4, 'c-bare flipped bulb 0.6m below ceiling');
    // Check c-nolight (no light anchors): fallback sits below the shade, NOT above the ceiling!
    near(lights.find(l => l.device === 'object:b1:c-nolight').at[2] * FT, ceilingY - 0.8 - 0.05, 1e-4, 'c-nolight fallback under shade');

    disposeObject(twin.root);
    console.log('ok ceiling lamp hangs below ceiling, defaults flip below, light under shade, bake matrix matches');
  }

  // 3. Floor lamp item & non-lamp wall furniture are byte-identical to legacy behavior!
  {
    const plan = makePlan([
      { id: 'floor-lamp', asset: ids.pendant, object_kind: 'lamp', emissive: true, rotation: 30, scale: 1.5, state: 'settled',
        host: { floor: 'r1', u: 0.5, v: 0.5 } },
      { id: 'wall-furn', asset: ids.sconce, object_kind: 'furniture', rotation: 15, state: 'settled',
        host: { wall: 'w-south', side: 'left', at: 5, z: 4 } },
    ], { position: [0, 0], rotation: 0, base: 0 });
    const b = plan.buildings[0];
    const twin = buildTwin(plan, kit, 'high', { viewing: false });
    await twin.ready;
    const copies = placedCopies(plan, records);
    const fl = b.items[0];
    const flCopy = copies.find(c => c.id === 'item:b1:floor-lamp');
    assert.deepEqual(flCopy.rot, [0, 30, 0]);
    assert.deepEqual(flCopy.scale, [1.5, 1.5, 1.5]);
    nearV(flCopy.at, [6 * FT, 0, -5 * FT], 1e-6, 'floor lamp copy position unchanged');
    const wfCopy = copies.find(c => c.id === 'item:b1:wall-furn');
    assert.deepEqual(wfCopy.rot, [0, 15, 0], 'non-lamp wall furniture keeps legacy yaw');

    // Verify floor lamp vertices match legacy rotation/position (standing upright on floor: y in [0, 0.8*1.5])
    const verts = worldVertsOf(twin, 'b1', 'floor-lamp');
    near(Math.min(...verts.map(v => v[1])), 0, 1e-5, 'floor lamp bottom on floor');
    near(Math.max(...verts.map(v => v[1])), 0.8 * 1.5, 1e-5, 'floor lamp stands upright');
    disposeObject(twin.root);
    console.log('ok floor lamp and non-lamp wall furniture stay byte-identical');
  }

  // 4. Editing: wall lamp Move lets handles slide along wall AND up/down; ceiling lamp slides across ceiling; card shows host fields.
  {
    const plan = makePlan([
      { id: 'w-lamp', asset: ids.sconce, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { wall: 'w-south', side: 'left', at: 6, z: 5 } },
      { id: 'c-lamp', asset: ids.pendant, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { ceiling: 'r1', u: 0.5, v: 0.5 } },
    ], { position: [0, 0], rotation: 0, base: 0 });
    const b = plan.buildings[0];
    const wFields = selectionFields(plan, [{ kind: 'item', buildingId: 'b1', pieceId: 'w-lamp' }]);
    assert.ok(wFields.some(f => f.key === 'position.at' && f.label === 'Along surface (ft)'), 'wall lamp card has Along surface');
    assert.ok(wFields.some(f => f.key === 'position.z' && f.label === 'Height on surface (ft)'), 'wall lamp card has Height on surface');
    assert.ok(wFields.some(f => f.key === 'emissive'), 'wall lamp card has Emissive');
    const cFields = selectionFields(plan, [{ kind: 'item', buildingId: 'b1', pieceId: 'c-lamp' }]);
    assert.ok(cFields.some(f => f.key === 'position.u' && f.label === 'Across room (%)'), 'ceiling lamp card has Across room');
    assert.ok(cFields.some(f => f.key === 'position.v' && f.label === 'Along room (%)'), 'ceiling lamp card has Along room');

    // Move gizmo stays available for wall-hosted items (slides horizontally along the wall without breaking),
    // Rotate still offers gizmo_turn, and handles.js (Select tool) drags along the wall AND up/down.
    const canvas = new Element();
    canvas.getBoundingClientRect = () => ({ left: 0, top: 0, right: 1000, bottom: 1000, width: 1000, height: 1000 });
    const container = new Element(); container.append(canvas);
    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 500);
    camera.position.set(6 * FT, 14 * FT, -12 * FT); camera.lookAt(6 * FT, 5 * FT, 0); camera.updateMatrixWorld(true);
    const view = { camera, renderer3: { domElement: canvas }, controls: new THREE.EventDispatcher(), rebuildLevel() {}, groups: { levels: {} } };
    let selected = { kind: 'item', building: 'b1', id: 'w-lamp', level: 'L1' }, tool = 'move';
    const ops = [], abort = new AbortController();
    const gizmo = createGizmo({ view, layer: container, getPlan: () => plan, getSelection: () => selected, getTool: () => tool, canEdit: () => true, op: o => ops.push(o) });
    const project = pt => {
      const v = new THREE.Vector3(pt[0] * FT, pt[2] * FT, -pt[1] * FT).project(camera);
      return { clientX: (v.x + 1) * 500, clientY: (1 - v.y) * 500, button: 0 };
    };
    gizmo.draw();
    const moveFree = gizmo.handles().find(h => h.kind === 'gizmo_move_free');
    assert.ok(moveFree, 'gizmo keeps Move handle on wall-hosted item');
    assert.ok(gizmo.begin(project(moveFree.at), moveFree), 'gizmo Move starts on wall lamp');
    gizmo.update(project([moveFree.at[0] + 2, moveFree.at[1], moveFree.at[2]]), { free: true });
    await gizmo.finish();
    assert.equal(ops.length, 1);
    assert.equal(ops[0].op, 'move_hosted');
    assert.equal(ops[0].host.wall, 'w-south');
    near(ops[0].host.at, 8, 1e-2, 'gizmo Move slides wall lamp along wall');
    near(ops[0].host.z, 5, 1e-4, 'gizmo Move preserves wall lamp height');
    ops.length = 0;
    tool = 'rotate'; gizmo.draw();
    assert.ok(gizmo.handles().some(h => h.kind === 'gizmo_turn'), 'gizmo still offers Rotate on wall-hosted item');

    camera.position.set(6 * FT, 5 * FT, -12 * FT); camera.lookAt(6 * FT, 5 * FT, 0); camera.updateMatrixWorld(true);
    const gizmo3d = createGizmo3d({ view: { ...view, scene: new THREE.Scene() }, layer: container, getPlan: () => plan,
      getSelection: () => selected, getTool: () => tool, canEdit: () => true, op: o => ops.push(o) });
    tool = 'select'; gizmo3d.draw();
    const handles = createHandles({ view, getPlan: () => plan, getSelection: () => selected, getTool: () => tool,
      hasGizmo: (id, bid) => gizmo3d.attachedTo(id, bid), canEdit: () => true, drag: {}, onCommit: o => ops.push(o), signal: abort.signal });
    const startPt = hostPoint(b, b.items[0].host);
    assert.ok(handles.handles().some(h => h.kind === 'hosted'), 'Select tool keeps hosted origin handle');
    assert.ok(handles.begin(project(startPt)), 'handles starts drag on wall lamp');
    handles.update(project([8, startPt[1], 6.5]), { free: true });
    await handles.finish();
    assert.equal(ops.length, 1);
    assert.equal(ops[0].op, 'move_hosted');
    assert.equal(ops[0].host.wall, 'w-south');
    near(ops[0].host.at, 8, 1e-2, 'wall lamp slid along wall');
    near(ops[0].host.z, 6.5, 1e-2, 'wall lamp moved up on wall');

    // Hosted DOM origin dot hides when Move/Rotate/Scale attaches the 3D gizmo to the same piece, and returns on Select.
    const hostedDots = () => container.children
      .filter(n => n.className === 'editor-handles')
      .flatMap(n => n.children)
      .filter(n => n.className.includes('editor-handle-hosted'));
    for (const active of ['move', 'rotate', 'scale']) {
      tool = active; gizmo3d.draw(); handles.refresh();
      assert.equal(gizmo3d.attachedTo('w-lamp', 'b1'), true, `3D gizmo attached to wall lamp on ${active}`);
      assert.equal(handles.handles().some(h => h.kind === 'hosted'), false, `hosted handle hidden while gizmo owns wall lamp on ${active}`);
      assert.equal(hostedDots().length, 0, `hosted origin dot hidden in DOM on ${active}`);
    }
    tool = 'select'; gizmo3d.draw(); handles.refresh();
    assert.equal(gizmo3d.attachedTo('w-lamp', 'b1'), false, 'gizmo detached on Select');
    assert.equal(handles.handles().some(h => h.kind === 'hosted'), true, 'hosted handle restored on Select');
    assert.equal(hostedDots().length, 1, 'hosted origin dot restored in DOM on Select');
    gizmo3d.dispose();

    // Ceiling lamp slides across ceiling in Select tool
    selected = { kind: 'item', building: 'b1', id: 'c-lamp', level: 'L1' };
    camera.position.set(6 * FT, 25 * FT, -5 * FT); camera.lookAt(6 * FT, 9 * FT, -5 * FT); camera.updateMatrixWorld(true);
    const ceilStart = hostPoint(b, b.items[1].host);
    ops.length = 0;
    assert.ok(handles.begin(project(ceilStart)), 'handles starts drag on ceiling lamp');
    handles.update(project([9, 7, 9]), { free: true });
    await handles.finish();
    assert.equal(ops.length, 1);
    assert.equal(ops[0].op, 'move_hosted');
    assert.equal(ops[0].host.ceiling, 'r1');
    near(ops[0].host.u, 9 / 12, 1e-2, 'ceiling lamp slid across room u');
    near(ops[0].host.v, 7 / 10, 1e-2, 'ceiling lamp slid across room v');
    abort.abort();
    console.log('ok wall/ceiling lamp card fields and Move drag (along wall + up/down)');
  }

  // 5. Entry-point settle deform: raising/moving a hosted wall lamp moves objectLight.lightAt with geometry.
  {
    const startPlan = makePlan([
      { id: 'w-lamp', asset: ids.sconce, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { wall: 'w-south', side: 'left', at: 6, z: 5 } },
    ], { position: [0, 0], rotation: 0, base: 0 });
    const raisedPlan = makePlan([
      { id: 'w-lamp', asset: ids.sconce, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { wall: 'w-south', side: 'left', at: 6, z: 7 } },
    ], { position: [0, 0], rotation: 0, base: 0 });
    const turnedPlan = makePlan([
      { id: 'w-lamp', asset: ids.sconce, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { wall: 'w-east', side: 'left', at: 4, z: 6 } },
    ], { position: [0, 0], rotation: 0, base: 0 });
    const flippedPlan = makePlan([
      { id: 'w-lamp', asset: ids.sconce, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { wall: 'w-east', side: 'right', at: 4, z: 6 } },
    ], { position: [0, 0], rotation: 0, base: 0 });

    globalThis.Renderer.prototype.getSize ||= function(v) { return v.set(1440, 900); };
    globalThis.Renderer.prototype.outputColorSpace ||= THREE.SRGBColorSpace;
    location.search = '?test=1&tier=high';
    const host = new Element(), shell = new Element();
    shell.className = 'editor-shell'; shell.append(host);
    const view = await mountTwin(host, { plan: structuredClone(startPlan), kit, tier: 'high', bake: false });
    try {
      view.materialWatcher?.stop?.();
      const initialLight = objectLightsOf(view.scene, {}).lights.find(l => l.device === 'object:b1:w-lamp');
      assert.ok(initialLight, 'mounted wall lamp has initial object light');
      near(initialLight.at[2], 5 + 0.1 / FT, 1e-4, 'initial wall lamp light at 5.328 ft');

      // Select the lamp before raising so selection material variants stay in step too.
      const selectLamp = { selected: 'b1:w-lamp', members: [{ kind: 'item', building: 'b1', pieceId: 'w-lamp' }], room: null };
      const clearSelect = { selected: null, members: [], room: null };
      view.setSelection(selectLamp);
      await view.selectionReady;

      for (const [label, targetPlan] of [['raise 5->7 ft', raisedPlan], ['move to w-east', turnedPlan], ['flip side', flippedPlan]]) {
        const res = await view.settle(structuredClone(targetPlan));
        assert.equal(res.path, 'deform', `${label}: takes deform path`);
        const fresh = buildTwin(targetPlan, kit, 'high', { viewing: false });
        await fresh.ready;
        const freshLight = objectLightsOf(fresh.root, {}).lights.find(l => l.device === 'object:b1:w-lamp');
        const settledSelected = objectLightsOf(view.scene, {}).lights.find(l => l.device === 'object:b1:w-lamp');
        nearV(settledSelected.at, freshLight.at, 1e-4, `${label} (selected): objectLight matches fresh build`);
        view.setSelection(clearSelect);
        await view.selectionReady;
        const settledDeselected = objectLightsOf(view.scene, {}).lights.find(l => l.device === 'object:b1:w-lamp');
        nearV(settledDeselected.at, freshLight.at, 1e-4, `${label} (deselected): base material objectLight matches fresh build`);
        view.setSelection(selectLamp);
        await view.selectionReady;
        disposeObject(fresh.root);
      }
    } finally {
      view.dispose();
    }
    console.log('ok mountTwin settle deform keeps anchored objectLight aligned with geometry');
  }

  // 6. Material reuse: floor -> ceiling and ceiling -> floor refresh ceiling flag on cached materials.
  {
    const floorPlan = makePlan([
      { id: 'plain-lamp', asset: ids.sconcePlain, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { floor: 'r1', u: 0.5, v: 0.5 } },
    ], { position: [0, 0], rotation: 0, base: 0 });
    const ceilPlan = makePlan([
      { id: 'plain-lamp', asset: ids.sconcePlain, object_kind: 'lamp', emissive: true, rotation: 0, state: 'settled',
        host: { ceiling: 'r1', u: 0.5, v: 0.5 } },
    ], { position: [0, 0], rotation: 0, base: 0 });

    const lampMaterialsOf = root => {
      const mats = new Set();
      root.traverse(o => {
        for (const m of o.material ? [].concat(o.material) : [])
          if (m?.userData?.objectLight?.id === 'b1:plain-lamp') mats.add(m);
      });
      return [...mats];
    };

    const tFloor = buildTwin(floorPlan, kit, 'high', { viewing: false });
    await tFloor.ready;
    const floorMats = lampMaterialsOf(tFloor.root);
    assert.ok(floorMats.length > 0, 'floor plain lamp has objectLight material');

    const tCeilReuse = buildTwin(ceilPlan, kit, 'high', { viewing: false, previous: tFloor });
    await tCeilReuse.ready;
    const tCeilFresh = buildTwin(ceilPlan, kit, 'high', { viewing: false });
    await tCeilFresh.ready;

    const ceilReuseMats = lampMaterialsOf(tCeilReuse.root);
    assert.equal(ceilReuseMats[0], floorMats[0], 'floor -> ceiling reuses cached lamp material');
    const ceilReuseLight = objectLightsOf(tCeilReuse.root, {}).lights.find(l => l.device === 'object:b1:plain-lamp');
    const ceilFreshLight = objectLightsOf(tCeilFresh.root, {}).lights.find(l => l.device === 'object:b1:plain-lamp');
    nearV(ceilReuseLight.at, ceilFreshLight.at, 1e-4, 'floor -> ceiling reused light matches fresh build');
    assert.ok(ceilReuseLight.at[2] < 8, `floor -> ceiling light hangs below 9 ft ceiling (${ceilReuseLight.at[2]})`);

    const tFloorReuse = buildTwin(floorPlan, kit, 'high', { viewing: false, previous: tCeilReuse });
    await tFloorReuse.ready;
    const tFloorFresh = buildTwin(floorPlan, kit, 'high', { viewing: false });
    await tFloorFresh.ready;

    const floorReuseMats = lampMaterialsOf(tFloorReuse.root);
    assert.equal(floorReuseMats[0], floorMats[0], 'ceiling -> floor reuses cached lamp material');
    const floorReuseLight = objectLightsOf(tFloorReuse.root, {}).lights.find(l => l.device === 'object:b1:plain-lamp');
    const floorFreshLight = objectLightsOf(tFloorFresh.root, {}).lights.find(l => l.device === 'object:b1:plain-lamp');
    nearV(floorReuseLight.at, floorFreshLight.at, 1e-4, 'ceiling -> floor reused light matches fresh build');
    assert.ok(floorReuseLight.at[2] > 1.2, `ceiling -> floor light sits above floor lamp (${floorReuseLight.at[2]})`);

    disposeObject(tFloor.root);
    disposeObject(tCeilReuse.root);
    disposeObject(tCeilFresh.root);
    disposeObject(tFloorReuse.root);
    disposeObject(tFloorFresh.root);
    console.log('ok material reuse refreshes ceiling flag for floor <-> ceiling');
  }
} finally {
  globalThis.fetch = prevFetch;
  for (const id of Object.values(ids)) forgetImport(id);
}
console.log('ALL PASSED');
"""


def run(timeout=90):
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text())
    sys.path.insert(0, str(ROOT))
    from services.twin_model_bridge import assemble, flatten
    flat = flatten(assemble(fixture)[0])
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text())
    kit['manifest'] = {}
    with tempfile.TemporaryDirectory(prefix='twin_hosted_lamp_') as temp:
        driver, config = Path(temp) / 'driver.mjs', Path(temp) / 'config.json'
        driver.write_text(DRIVER, encoding='utf-8')
        config.write_text(json.dumps({'root': ROOT.as_posix(), 'flat': flat, 'kit': kit}), encoding='utf-8')
        result = subprocess.run([shutil.which('node'), str(driver), str(config)], capture_output=True, text=True, timeout=timeout)
        print(result.stdout, end='')
        if result.returncode:
            raise AssertionError(result.stderr)


if __name__ == '__main__':
    run()
