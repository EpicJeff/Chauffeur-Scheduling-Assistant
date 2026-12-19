"""3D transform gizmo tests through real CPU camera rays and three.js scene graph; no browser."""
import json
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
const THREE = await import('three');
const { createGizmo3d } = await import(file('static/twin/editor/gizmo3d.js'));
const { createTypedValue } = await import(file('static/twin/editor/typed_value.js'));
const { EDITOR_LAYER, GIZMO_LAYER } = await import(file('static/twin/view_modes.js'));
const { applyLocal } = await import(file('static/twin/editor/local_ops.js'));
const { createEditQueue } = await import(file('static/twin/editor/edit_queue.js'));
const { areaOutline } = await import(file('static/twin/editor/line_fixture_tool.js'));
const { markerSprite } = await import(file('static/twin/live/markers.js'));

const FT = 0.3048;
const near = (a, b, msg = '') => assert.ok(Math.abs(a - b) < 1e-5, `${msg}: ${a} near ${b}`);

const host = document.createElement('div');
const canvas = document.createElement('canvas');
const layer = document.createElement('div');
document.body.append(host);
host.append(canvas, layer);
canvas.getBoundingClientRect = () => ({ left: 0, top: 0, right: 1000, bottom: 1000, width: 1000, height: 1000 });

const scene = new THREE.Scene();
const persp = new THREE.PerspectiveCamera(50, 1, 0.1, 500);
persp.layers.enable(EDITOR_LAYER);
const ortho = new THREE.OrthographicCamera(-20, 20, 20, -20, 0.01, 1000);
ortho.layers.enable(EDITOR_LAYER);
assert.ok(typeof GIZMO_LAYER === 'number' && ![0, EDITOR_LAYER, 30, 31].includes(GIZMO_LAYER), 'GIZMO_LAYER is a dedicated free layer');
assert.equal(persp.layers.isEnabled(GIZMO_LAYER), false, 'perspective camera excludes GIZMO_LAYER');
assert.equal(ortho.layers.isEnabled(GIZMO_LAYER), false, 'orthographic camera excludes GIZMO_LAYER');

let activeCamera = persp;
let cameraState = 'orbit';
let gameViewOn = false;
const previews = [];
const warmedGroups = [];
const view = {
  scene,
  get camera() { return activeCamera; },
  renderer3: { domElement: canvas },
  controls: new THREE.EventDispatcher(),
  state: { get camera() { return cameraState; }, view: 'ext' },
  orthoName: () => activeCamera.isOrthographicCamera && cameraState.startsWith('ortho-') ? cameraState.slice(6) : null,
  gameView: () => gameViewOn,
  rebuildLevel: (b, l, p, touched, opts) => previews.push({ b, l, p, touched, opts }),
  compileModelMaterials: (group, options) => {
    warmedGroups.push({
      group,
      options,
      cameraLayerMask: activeCamera.layers.mask,
      cameraIncludesGizmoLayer: activeCamera.layers.isEnabled(GIZMO_LAYER),
    });
    return Promise.resolve(group);
  },
  groups: { levels: {} },
};

function setPerspective(pos = [15, -20, 18], target = [5, 5, 3]) {
  activeCamera = persp;
  cameraState = 'orbit';
  persp.position.set(pos[0] * FT, pos[2] * FT, -pos[1] * FT);
  persp.up.set(0, 1, 0);
  persp.lookAt(target[0] * FT, target[2] * FT, -target[1] * FT);
  persp.updateProjectionMatrix();
  persp.updateMatrixWorld(true);
}

function setOrtho(name, target = [0, 0, 0]) {
  activeCamera = ortho;
  cameraState = 'ortho-' + name;
  const axes = { top: [0, 1, 0], front: [0, 0, 1], back: [0, 0, -1], left: [-1, 0, 0], right: [1, 0, 0] };
  const t = new THREE.Vector3(target[0] * FT, target[2] * FT, -target[1] * FT);
  const d = new THREE.Vector3(...axes[name]);
  ortho.up.set(...(name === 'top' ? [0, 0, -1] : [0, 1, 0]));
  ortho.position.copy(t).addScaledVector(d, 100);
  ortho.lookAt(t);
  ortho.zoom = 1;
  ortho.updateProjectionMatrix();
  ortho.updateMatrixWorld(true);
}

const F = n => `fixture:00000000-0000-4000-8000-00000000000${n}`;
const makePlan = () => ({
  schema: 3,
  units: 'ft',
  buildings: [{
    id: 'b', position: [0, 0], rotation: 0, base: 0,
    levels: [{ id: 'L', elevation: 0, ceiling: 9, outline: [[0, 0], [20, 0], [20, 20], [0, 20]] }],
    joints: [[0, 0], [20, 0], [20, 20], [0, 20]].map((at, i) => ({ id: 'j' + i, level: 'L', at })),
    walls: [
      { id: 'w0', level: 'L', joints: ['j0', 'j1'], from: [0, 0], to: [20, 0], thickness: 0.5, height: 9 },
      { id: 'w1', level: 'L', joints: ['j1', 'j2'], from: [20, 0], to: [20, 20], thickness: 0.5, height: 9 },
      { id: 'w2', level: 'L', joints: ['j2', 'j3'], from: [20, 20], to: [0, 20], thickness: 0.5, height: 9 },
      { id: 'w3', level: 'L', joints: ['j3', 'j0'], from: [0, 20], to: [0, 0], thickness: 0.5, height: 9 },
    ],
    rooms: [{ id: 'r', level: 'L', polygon: [[0, 0], [20, 0], [20, 20], [0, 20]], joints: ['j0', 'j1', 'j2', 'j3'] }],
    openings: [{ id: 'door', kind: 'door', wall: 'w0', at: 5, width: 3, sill: 0, head: 7 }],
    roofs: [{
      id: 'roof1', kind: 'gable', level: 'L', area: [[0, 0], [20, 0], [20, 20], [0, 20]],
      plate: 9, overhang: 1, pitch: 4, ridge: 'x', low_side: 'y0',
      edges: ['y0', 'x1', 'y1', 'x0'].map(s => ({ setting: s[0] === 'x' ? 'gable' : 'sloped', pitch: 4 })),
    }],
    stairs: [{ id: 'st1', level: 'L', from: [4, 10], to: [16, 10], width: 3, rise_to: 9, risers: 15 }],
    items: [{ id: 'chair', host: { ground: true, at: [5, 5] }, rotation: 10, elevation: 0 }],
    anchors: [],
    devices: [{ id: 'dev1', device: 'sensor.motion', host: { wall: 'w0', at: 6 }, offset: 5 }],
  }],
  site: {
    planting: [{ id: 'tree', at: [0, 0], rotation: 0 }],
    beds: [{ id: 'bed', polygon: [[-2, -2], [2, -2], [2, 2], [-2, 2]] }],
  },
  light_fixtures: {
    'light.a': [
      { id: F(1), shape: 'point', ref: 'absolute', at: [2, 3, 6] },
      { id: F(2), shape: 'spot', ref: 'absolute', at: [0, 0, 3], aim: [10, 0, 0] },
      { id: F(3), shape: 'model', model: 'lamp_a', ref: 'absolute', at: [4, 4, 6], mount_normal: [0, 0, 1], rotation_deg: 0 },
      { id: F(4), shape: 'area', ref: 'absolute', at: [6, 6, 8], size_ft: [2, 4], facing: 'down', rotation_deg: 0 },
    ],
  },
  effect_fixtures: [{ id: F(5), type: 'fire', shape: 'point', at: [10, 10, 0] }],
});

let plan = makePlan();
let selected = null;
let members = [];
let tool = 'select';
const ops = [];
const typed = createTypedValue(layer);
let pointerSurface = null;
const gizmo = createGizmo3d({
  view, layer, typed,
  surfaceAt: () => pointerSurface,
  getPlan: () => plan,
  getSelection: () => selected,
  getMembers: () => members,
  getTool: () => tool,
  op: (operation, options) => { ops.push({ operation, options }); },
});

// 0. Materials are created and warmed at startup against screen output while root stays detached from scene.
assert.equal(warmedGroups.length, 1, 'gizmo warms materials at startup before first draw');
assert.equal(warmedGroups[0].options?.renderTarget, null, 'gizmo warm-up compiles against screen output (renderTarget: null)');
assert.equal(warmedGroups[0].options?.targetScene, null, 'gizmo warm-up compiles without scene lights (targetScene: null)');
assert.equal(warmedGroups[0].cameraIncludesGizmoLayer, true, 'gizmo warm-up enables GIZMO_LAYER on camera during compile');
assert.equal(warmedGroups[0].cameraLayerMask, 1 << GIZMO_LAYER, 'gizmo warm-up compiles with camera set to GIZMO_LAYER only');
assert.equal(persp.layers.isEnabled(GIZMO_LAYER), false, 'gizmo warm-up restores camera layer mask immediately after compile');
assert.equal(persp.layers.isEnabled(EDITOR_LAYER), true, 'gizmo warm-up preserves EDITOR_LAYER on camera after restore');
assert.equal(scene.children.length, 0, 'warm-up keeps gizmo root detached from scene');
assert.equal(gizmo.root, null, 'gizmo.root stays null while nothing is selected');
const warmedMaterialIds = new Set();
let warmedSolid = 0, warmedTranslucent = 0;
warmedGroups[0].group.traverse(o => {
  assert.equal(o.layers.mask, 1 << GIZMO_LAYER, 'warmed gizmo stand-in is on GIZMO_LAYER only');
  if (!o.isMesh || !o.material) return;
  assert.notEqual(o.material.visible, false, 'warm-up skips invisible picker material');
  warmedMaterialIds.add(o.material.uuid);
  assert.equal(o.material.transparent, true, 'every gizmo visual draws in transparent list above opaque overlays');
  assert.equal(o.material.forceSinglePass, true, 'transparent gizmo material uses forceSinglePass');
  assert.equal(o.material.depthTest, false, 'warmed gizmo material disables depthTest');
  assert.equal(o.material.depthWrite, false, 'warmed gizmo material disables depthWrite');
  if (o.material.opacity >= 1) warmedSolid++;
  else warmedTranslucent++;
  assert.equal(o.geometry.attributes.normal, undefined, 'warmed gizmo geometry strips unused normals');
  assert.equal(o.geometry.attributes.uv, undefined, 'warmed gizmo geometry strips unused UVs');
});
assert.ok(warmedSolid > 0 && warmedTranslucent > 0, 'warm-up covers both solid-opacity and translucent gizmo variants');

function planToWorld(pt, building = null) {
  const a = (building?.rotation || 0) * Math.PI / 180;
  const p = building?.position || [0, 0];
  return new THREE.Vector3(
    (pt[0] * Math.cos(a) - pt[1] * Math.sin(a) + p[0]) * FT,
    (pt[2] + (building?.base || 0)) * FT,
    -(pt[0] * Math.sin(a) + pt[1] * Math.cos(a) + p[1]) * FT
  );
}
function projectEvent(pt, building = null) {
  activeCamera.updateMatrixWorld(true);
  const v = planToWorld(pt, building).project(activeCamera);
  return { clientX: (v.x + 1) * 500, clientY: (1 - v.y) * 500, button: 0 };
}
function visibleDrawCount(root) {
  if (!root || !root.parent) return 0;
  let draws = 0;
  root.traverse(o => {
    if (!o.visible) return;
    let cur = o;
    while (cur) { if (!cur.visible) return; cur = cur.parent; }
    if ((o.isMesh || o.isLine || o.isLineSegments) && o.material?.visible !== false) draws++;
  });
  return draws;
}
function allOnGizmoLayer(root) {
  let ok = true;
  root.traverse(o => {
    if (o.layers.mask !== (1 << GIZMO_LAYER)) ok = false;
  });
  return ok;
}
function noTextures(root) {
  let ok = true;
  root.traverse(o => {
    if (!o.material) return;
    if (o.material.map || o.material.alphaMap || o.material.envMap) ok = false;
  });
  return ok;
}

// 1. Nothing selected -> no objects in scene, 0 draws.
setPerspective();
gizmo.draw();
assert.equal(scene.children.length, 0, 'nothing selected leaves scene empty');
assert.equal(gizmo.handles().length, 0);

// 2. Handles built strictly from caps across piece kinds (perspective view).
const kindsOf = (sel, t) => { selected = sel; tool = t; gizmo.draw(); return gizmo.handles().map(h => h.kind).sort(); };

// Point light: move xyz + planes + free, rotate z only, scale none.
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(1), entity_id: 'light.a' }, 'move'),
  ['gizmo_move_free', 'gizmo_move_x', 'gizmo_move_xy', 'gizmo_move_xz', 'gizmo_move_y', 'gizmo_move_yz', 'gizmo_move_z']);
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(1), entity_id: 'light.a' }, 'rotate'), ['gizmo_turn']);
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(1), entity_id: 'light.a' }, 'scale'), []);

// Model lamp: move xyz, rotate xyz (yaw + tilt), scale uniform only.
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(3), entity_id: 'light.a' }, 'rotate'),
  ['gizmo_turn', 'gizmo_turn_x', 'gizmo_turn_y']);
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(3), entity_id: 'light.a' }, 'scale'), ['gizmo_scale']);

// Area light: move xyz, rotate z, scale x & y (no z, no uniform).
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(4), entity_id: 'light.a' }, 'scale'),
  ['gizmo_scale_x', 'gizmo_scale_y']);

// Item: move xyz, rotate z, scale uniform + x + y + z.
assert.deepEqual(kindsOf({ kind: 'item', id: 'chair', building: 'b', level: 'L' }, 'scale'),
  ['gizmo_scale', 'gizmo_scale_x', 'gizmo_scale_y', 'gizmo_scale_z']);

// Wall: move y ONLY (no x, no z, no planes, no free), rotate none, scale none.
assert.deepEqual(kindsOf({ kind: 'wall', id: 'w0', building: 'b', level: 'L' }, 'move'), ['gizmo_move_y']);
assert.deepEqual(kindsOf({ kind: 'wall', id: 'w0', building: 'b', level: 'L' }, 'rotate'), []);
assert.deepEqual(kindsOf({ kind: 'wall', id: 'w0', building: 'b', level: 'L' }, 'scale'), []);

// Building: move xyz, rotate z, scale none.
assert.deepEqual(kindsOf({ kind: 'building', id: 'b' }, 'move'),
  ['gizmo_move_free', 'gizmo_move_x', 'gizmo_move_xy', 'gizmo_move_xz', 'gizmo_move_y', 'gizmo_move_yz', 'gizmo_move_z']);
assert.deepEqual(kindsOf({ kind: 'building', id: 'b' }, 'rotate'), ['gizmo_turn']);
assert.deepEqual(kindsOf({ kind: 'building', id: 'b' }, 'scale'), []);

// 3. Dedicated gizmo layer (excluded from main/overlay cameras), draw count <= 16, no textures, MeshBasicMaterial only, transparent list above every overlay.
const overlayFiles = [
  'static/twin/twin_view.js',
  'static/twin/levels.js',
  'static/twin/editor/fixtures.js',
  'static/twin/editor/flags.js',
  'static/twin/editor/lot_tools.js',
  'static/twin/editor/terrain_tools.js',
  'static/twin/editor/aim_tool.js',
  'static/twin/editor/line_fixture_tool.js',
  'static/twin/live/markers.js',
  'static/twin/live/security.js',
  'static/twin/live/energy.js',
];
let maxOtherOverlayOrder = markerSprite(null).renderOrder;
for (const rel of overlayFiles) {
  const src = readFileSync(`${input.root}/${rel}`, 'utf8');
  for (const m of src.matchAll(/\.renderOrder\s*=\s*(?:[^;\n]*?\?\s*(\d+)\s*:\s*(\d+)|(-?\d+))/g)) {
    for (const v of [m[1], m[2], m[3]]) {
      if (v !== undefined) maxOtherOverlayOrder = Math.max(maxOtherOverlayOrder, Number(v));
    }
  }
}
assert.ok(maxOtherOverlayOrder >= 21, `scanned overlay renderOrders include fixture markers (>= 21, got ${maxOtherOverlayOrder})`);

const expectedDraws = new Map([
  ['light_fixture:move:persp', 7],
  ['light_fixture:rotate:persp', 3],
  ['area:rotate:persp', 1],
  ['item:scale:persp', 4],
  ['building:move:persp', 7],
  ['building:move:top', 4],
]);
for (const [sel, t, camKey] of [
  [{ kind: 'light_fixture', id: F(1), entity_id: 'light.a' }, 'move', 'light_fixture:move:persp'],
  [{ kind: 'light_fixture', id: F(3), entity_id: 'light.a' }, 'rotate', 'light_fixture:rotate:persp'],
  [{ kind: 'light_fixture', id: F(4), entity_id: 'light.a' }, 'rotate', 'area:rotate:persp'],
  [{ kind: 'item', id: 'chair', building: 'b', level: 'L' }, 'scale', 'item:scale:persp'],
  [{ kind: 'building', id: 'b' }, 'move', 'building:move:persp'],
  [{ kind: 'building', id: 'b' }, 'move', 'building:move:top'],
]) {
  if (camKey.endsWith(':top')) setOrtho('top', [10, 10, 0]);
  else setPerspective();
  selected = sel; tool = t; gizmo.draw();
  assert.ok(gizmo.root && gizmo.root.parent === scene, 'gizmo attached to scene');
  assert.ok(allOnGizmoLayer(gizmo.root), `all objects on GIZMO_LAYER only for ${camKey}`);
  assert.equal(gizmo.root.layers.test(persp.layers), false, `perspective camera mask excludes gizmo for ${camKey}`);
  assert.equal(gizmo.root.layers.test(ortho.layers), false, `orthographic camera mask excludes gizmo for ${camKey}`);
  assert.ok(noTextures(gizmo.root), `no textures for ${camKey}`);
  const draws = visibleDrawCount(gizmo.root);
  assert.equal(draws, expectedDraws.get(camKey), `draw count ${draws} matches budget for ${camKey}`);
  const ordersByRole = { planeOrAux: [], axisOrRing: [], center: [] };
  gizmo.root.traverse(o => {
    if (o.isMesh) {
      assert.notEqual(o.material?.visible, false, 'invisible picker proxies must stay detached from view.scene');
      assert.equal(o.material.type, 'MeshBasicMaterial', 'MeshBasicMaterial only');
      assert.equal(o.material.transparent, true, `gizmo visual ${o.userData.gizmoVisual || 'aux'} renders in transparent list`);
      assert.equal(o.material.forceSinglePass, true, `gizmo visual ${o.userData.gizmoVisual || 'aux'} uses forceSinglePass`);
      assert.equal(o.material.fog, false, 'gizmo visual material disables fog');
      assert.equal(o.material.depthTest, false, 'depthTest false');
      assert.equal(o.material.depthWrite, false, 'depthWrite false');
      assert.ok(o.renderOrder > maxOtherOverlayOrder,
        `gizmo renderOrder ${o.renderOrder} sorts above every other overlay (max ${maxOtherOverlayOrder})`);
      const kind = o.userData.gizmoVisual;
      if (o.userData.gizmoGuide || o.userData.gizmoArc || ['gizmo_move_xy', 'gizmo_move_xz', 'gizmo_move_yz'].includes(kind)) {
        ordersByRole.planeOrAux.push(o.renderOrder);
      } else if (kind === 'gizmo_move_free' || kind === 'gizmo_scale') {
        ordersByRole.center.push(o.renderOrder);
      } else if (kind) {
        ordersByRole.axisOrRing.push(o.renderOrder);
      }
    }
  });
  assert.ok(ordersByRole.planeOrAux.length && ordersByRole.axisOrRing.length && ordersByRole.center.length,
    'all gizmo visual tiers present');
  assert.ok(Math.max(...ordersByRole.planeOrAux) < Math.min(...ordersByRole.axisOrRing),
    'gizmo planes/guide/arc draw under arrows/rings/scale axes');
  assert.ok(Math.max(...ordersByRole.axisOrRing) < Math.min(...ordersByRole.center),
    'gizmo arrows/rings/scale axes draw under centre handle');
  assert.equal(gizmo.attachedTo(sel.id, sel.building ?? null), true, `attachedTo matches ${camKey}`);
  assert.equal(gizmo.attachedTo('other-id', sel.building ?? null), false, `attachedTo rejects other piece for ${camKey}`);
}
setPerspective();

// 4. Hover turns handle yellow (#ffd23a) and restores on leave.
selected = { kind: 'light_fixture', id: F(1), entity_id: 'light.a' };
tool = 'move';
setPerspective([12, -12, 14], [2, 3, 6]);
gizmo.draw();
const mx = gizmo.handles().find(h => h.kind === 'gizmo_move_x');
assert.ok(mx, 'move X handle exists');
const hovered = gizmo.hover(projectEvent(mx.at));
assert.equal(hovered?.kind, 'gizmo_move_x', 'hover hits move X');
let xMesh = null;
gizmo.root.traverse(o => { if (o.userData?.gizmoVisual === 'gizmo_move_x') xMesh = o; });
assert.ok(xMesh, 'visual mesh for move X exists');
assert.equal(xMesh.material.color.getHex(), 0xffd23a, 'hover turns handle yellow');
gizmo.hover(null);
assert.equal(xMesh.material.color.getHex(), 0xe5483b, 'hover leave restores red');

// 5. Game view returns no hit and refuses begin.
gameViewOn = true;
assert.equal(gizmo.hit(projectEvent(mx.at)), null, 'Game view hit returns null');
assert.equal(gizmo.begin(projectEvent(mx.at), mx), false, 'Game view begin returns false');
gameViewOn = false;
assert.equal(gizmo.hit(projectEvent(mx.at))?.kind, 'gizmo_move_x', 'hit restored outside Game view');

// 6. Orthographic views show only the two in-plane axes, their plane square, and the facing ring.
selected = { kind: 'light_fixture', id: F(3), entity_id: 'light.a' };
setOrtho('top', [4, 4, 6]);
tool = 'move'; gizmo.draw();
assert.deepEqual(gizmo.handles().map(h => h.kind).sort(),
  ['gizmo_move_free', 'gizmo_move_x', 'gizmo_move_xy', 'gizmo_move_y'], 'Top ortho move shows X, Y, XY, free');
tool = 'rotate'; gizmo.draw();
assert.deepEqual(gizmo.handles().map(h => h.kind).sort(), ['gizmo_turn'], 'Top ortho rotate shows Z ring only');

setOrtho('front', [4, 4, 6]);
tool = 'move'; gizmo.draw();
assert.deepEqual(gizmo.handles().map(h => h.kind).sort(),
  ['gizmo_move_x', 'gizmo_move_xz', 'gizmo_move_z'], 'Front ortho move shows X, Z, XZ');
tool = 'rotate'; gizmo.draw();
assert.deepEqual(gizmo.handles().map(h => h.kind).sort(), ['gizmo_turn_y'], 'Front ortho rotate shows Y ring facing camera');

setOrtho('right', [4, 4, 6]);
tool = 'move'; gizmo.draw();
assert.deepEqual(gizmo.handles().map(h => h.kind).sort(),
  ['gizmo_move_y', 'gizmo_move_yz', 'gizmo_move_z'], 'Right ortho move shows Y, Z, YZ');
tool = 'rotate'; gizmo.draw();
assert.deepEqual(gizmo.handles().map(h => h.kind).sort(), ['gizmo_turn_x'], 'Right ortho rotate shows X ring facing camera');

// 7. World vs Local axes (Local = transformYaw + building.rotation).
// Move/rotate follow World/Local; Scale ALWAYS uses Local axes even in World mode.
plan.buildings[0].rotation = 30;
plan.buildings[0].items[0].rotation = 60; // total local yaw = 90 deg in world!
selected = { kind: 'item', id: 'chair', building: 'b', level: 'L' };
tool = 'move';
setOrtho('top', [5, 5, 0]);
gizmo.setSpace('world');
gizmo.draw();
near(gizmo.root.rotation.y, 0, 'World mode move yaw is 0');
tool = 'scale';
gizmo.draw();
near(gizmo.root.rotation.y, Math.PI / 2, 'World mode scale still uses local yaw (90 deg)');
tool = 'move';
gizmo.setSpace('local');
gizmo.draw();
near(gizmo.root.rotation.y, Math.PI / 2, 'Local mode move yaw is building.rotation + transformYaw (90 deg)');
gizmo.setSpace('world');
plan.buildings[0].rotation = 0;
plan.buildings[0].items[0].rotation = 10;

// 8. Full drag through begin/update/pointerUp emits transformOperation op (plus ported gizmo.js checks).
setOrtho('top', [0, 0, 0]);
const handle = kind => { gizmo.draw(); const h = gizmo.handles().find(h => h.kind === kind); assert.ok(h, kind); return h; };
async function drag(kind, target, free = false, exact, building = null, startOffset = [0,0,0]) {
  const h = handle(kind);
  assert.ok(gizmo.begin(projectEvent(h.at.map((v,i)=>v+startOffset[i]), building), h), `begin ${kind}`);
  gizmo.update(projectEvent(target(h), building), { free });
  if (exact !== undefined) await gizmo.commit(exact);
  else await gizmo.pointerUp(projectEvent(target(h), building), false);
  return ops.at(-1).operation;
}

// Planting move X snapped and free.
selected = { kind: 'planting', id: 'tree' }; tool = 'move';
let op = await drag('gizmo_move_x', h => [h.at[0] + 3.2, h.at[1] + 2, h.at[2]]);
assert.deepEqual(op, { op: 'move_site_item', list: 'planting', id: 'tree', index: 0, at: [3, 0] });
op = await drag('gizmo_move_x', h => [h.at[0] + 3.2, h.at[1] + 2, h.at[2]], true);
near(op.at[0], 3.2, 'free move X'); assert.equal(op.at[1], 0);

// Point light Z lift from Front ortho view!
selected = { kind: 'light_fixture', id: F(1), entity_id: 'light.a' }; tool = 'move';
setOrtho('front', [2, 3, 6]);
op = await drag('gizmo_move_z', h => [h.at[0], h.at[1], h.at[2] + 2.1], false);
assert.equal(op.op, 'update_light_fixture');
near(op.change.at[2], 8, 'point light lifted by 2 ft snapped');

// Roof drag draws outline only and NEVER calls view.rebuildLevel!
selected = { kind: 'roof', id: 'roof1', building: 'b', level: 'L' }; tool = 'move';
setOrtho('top', [10, 10, 9]);
const rebuildsBeforeRoof = previews.length;
op = await drag('gizmo_move_x', h => [h.at[0] + 2, h.at[1], h.at[2]], true);
assert.equal(op.op, 'move_roof');
near(op.by[0], 2, 'roof moved 2 ft');
assert.equal(previews.length, rebuildsBeforeRoof, 'roof drag never calls view.rebuildLevel');

// Building move & rotate emit move_building and rotate_building.
selected = { kind: 'building', id: 'b' }; tool = 'move';
setOrtho('top', [10, 10, 0]);
op = await drag('gizmo_move_x', h => [h.at[0] + 4, h.at[1], h.at[2]], false);
assert.equal(op.op, 'move_building');
assert.deepEqual(op.to, [4, 0]);

// A real pointer gesture crosses wall -> fireplace -> wall, while floor items
// ignore a face under the pointer and retain their original movement rules.
{
 const saved=structuredClone(plan),b=plan.buildings[0],chair=b.items.find(i=>i.id==='chair'),wall=b.walls[0];
 const fp={id:'fire:0',host:{wall:wall.id,side:'left'},at:5,width_ft:6,depth_ft:2};b.fireplaces=[fp];
 chair.host={wall:wall.id,side:'left',at:5,z:6};
 selected={kind:'item',id:chair.id,building:b.id};tool='move';setPerspective();
 const sameWall={kind:'wall',building:b,piece:wall,side:'left',point:[15,.25,8]};
 for(const kind of ['gizmo_move_x','gizmo_move_z','gizmo_move_free','gizmo_move_xy']) {
  const target=h=>kind==='gizmo_move_z'?[h.at[0],h.at[1],h.at[2]+1.2]:[h.at[0]+2.2,h.at[1],h.at[2]];
  pointerSurface=null;const expected=await drag(kind,target,false);
  pointerSurface=sameWall;const actual=await drag(kind,target,false);
  assert.deepEqual(actual,expected,kind+' preserves transform and snapping on same wall');
  if(kind==='gizmo_move_x'){near(actual.host.z,6);near(actual.host.at,7);}
  if(kind==='gizmo_move_z'){const moved=applyLocal(plan,actual).plan.buildings[0].items.find(i=>i.id===chair.id);near(moved.host.at,5);near(moved.host.z,6);near(moved.elevation,1);}
 }
 const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
 const startOffset=[.25,.1,0],start=handle('gizmo_move_free').at.map((v,i)=>v+startOffset[i]),origin=hostPoint(b,chair.host,chair.offset||0);
 const grab=start.map((v,i)=>v-origin[i]);
 assert.ok(Math.hypot(...grab)>0,'free handle has a nonzero grab offset');
 pointerSurface={kind:'fireplace',building:b,piece:fp,point:[6,2.25,6]};
 let result=await drag('gizmo_move_free',h=>[h.at[0]+1,h.at[1],h.at[2]],true,undefined,null,startOffset);
 assert.equal(result.op,'move_hosted');near(result.host.at,1-grab[0]);near(result.host.z,6-grab[2]);assert.equal(result.host.fireplace,fp.id);
 chair.host=result.host;
 const backStart=handle('gizmo_move_free').at,backOrigin=hostPoint(b,chair.host,chair.offset||0),backGrab=backStart.map((v,i)=>v-backOrigin[i]);
 pointerSurface={kind:'wall',building:b,piece:wall,side:'left',point:[9,.25,5]};
 result=await drag('gizmo_move_free',h=>[h.at[0]+1,h.at[1],h.at[2]],true);
 assert.equal(result.host.wall,wall.id);assert.equal(result.host.side,'left');near(result.host.at,9-backGrab[0]);near(result.host.z,5-backGrab[2]);
 chair.host=result.host;
 const otherWall=b.walls[1];
 pointerSurface={kind:'wall',building:b,piece:otherWall,side:'left',point:[19.75,8,6]};
 result=await drag('gizmo_move_free',h=>[h.at[0]+30,h.at[1],h.at[2]],true);
 assert.equal(result.host.wall,otherWall.id);near(result.host.at,8);
 chair.host={floor:b.rooms[0].id,u:.5,v:.5};
 pointerSurface={kind:'fireplace',building:b,piece:fp,point:[6,2.25,6]};
 result=await drag('gizmo_move_free',h=>[h.at[0]+1,h.at[1],h.at[2]],true);
 assert.ok(result.host.floor,'floor item stays on its floor');
 pointerSurface=null;plan=saved;
}

// Item rotate + typed angle + scale uniform/per-axis/clamping (ported from test_twin_gizmo_js.py).
selected = { kind: 'item', id: 'chair', building: 'b', level: 'L' }; tool = 'rotate';
setOrtho('top', [5, 5, 0]);
const rotatePt = (h, angle) => {
  const a = angle * Math.PI / 180, d = h.at.map((v, i) => v - h.centre[i]);
  return [h.centre[0] + d[0] * Math.cos(a) - d[1] * Math.sin(a), h.centre[1] + d[0] * Math.sin(a) + d[1] * Math.cos(a), h.at[2]];
};
op = await drag('gizmo_turn', h => rotatePt(h, 50), false, undefined, plan.buildings[0]);
near(op.properties.rotation, 55, 'snapped rotate 10 + 45 = 55');

// Typed angle entry + commit.
let h = handle('gizmo_turn');
gizmo.begin(projectEvent(h.at, plan.buildings[0]), h);
gizmo.update(projectEvent(rotatePt(h, 50), plan.buildings[0]), { free: false });
for (const key of ['3', '3']) assert.equal(gizmo.key({ key }), 'typing');
assert.equal(gizmo.key({ key: 'Enter' }), 'commit');
await gizmo.commit(gizmo.typedValue());
near(ops.at(-1).operation.properties.rotation, 43, 'typed 33 -> 10 + 33 = 43');

// Scale uniform, X, Y, Z and clamping.
tool = 'scale';
async function screenScaleCases(building, scaleOf) {
  for (const offset of [[0, 0], [5, -4], [-5, 4]]) {
    for (const [dx, dy, want] of [[150, 0, 2], [0, -150, 2], [-150, 0, .5]]) {
      const h = handle('gizmo_scale'), at = projectEvent(h.at, building);
      const press = { ...at, clientX: at.clientX + offset[0], clientY: at.clientY + offset[1] };
      assert.ok(gizmo.begin(press, h));
      gizmo.update({ ...press, clientX: press.clientX + dx, clientY: press.clientY + dy }, { free: false });
      await gizmo.commit();
      near(scaleOf(ops.at(-1).operation), want, 'uniform scale uses CSS pixels from the press');
    }
    const h = handle('gizmo_scale'), at = projectEvent(h.at, building), before = ops.length;
    const press = { ...at, clientX: at.clientX + offset[0], clientY: at.clientY + offset[1] };
    assert.ok(gizmo.begin(press, h));
    gizmo.update({ ...press, clientX: press.clientX + 150 });
    gizmo.update(press);
    await gizmo.commit();
    assert.equal(ops.length, before, 'dragging back to press returns factor 1 without saving');
  }
}
await screenScaleCases(plan.buildings[0], o => o.properties.scale);
op = await drag('gizmo_scale_x', h => h.at.map((v, i) => h.centre[i] + 2 * (v - h.centre[i])), false, undefined, plan.buildings[0]);
assert.deepEqual(op.properties.scale_axes, [2, 1, 1]);
op = await drag('gizmo_scale_y', h => h.at, false, 3, plan.buildings[0]);
assert.deepEqual(op.properties.scale_axes, [1, 1, 3]);
for (const [value, want] of [[100, 20], [-2, 0.05]]) {
  op = await drag('gizmo_scale', h => h.at, false, value, plan.buildings[0]);
  near(op.properties.scale, want, `scale clamp ${value}`);
}
assert.ok(previews.length > rebuildsBeforeRoof, 'item preview called rebuildLevel');

// Spot light move (aim follows) and rotate (aim turns).
selected = { kind: 'light_fixture', id: F(2), entity_id: 'light.a' };
setOrtho('top', [0, 0, 3]);
tool = 'move';
op = await drag('gizmo_move_y', h => [h.at[0] + 4, h.at[1] + 3.2, h.at[2]]);
assert.deepEqual(op.change.at, [0, 3, 3]);
assert.deepEqual(op.change.aim, [10, 3, 0]);
tool = 'rotate';
op = await drag('gizmo_turn', h => rotatePt(h, 50));
near(op.change.rotation_deg, 45);
near(op.change.aim[0], 10 / Math.SQRT2);
near(op.change.aim[1], 10 / Math.SQRT2);

// Escape / cancel restores and emits no op.
selected = { kind: 'planting', id: 'tree' }; tool = 'move';
setOrtho('top', [0, 0, 0]);
const beforeCancel = ops.length;
h = handle('gizmo_move_free');
assert.ok(gizmo.begin(projectEvent(h.at), h));
gizmo.update(projectEvent([3, 4, 0]));
assert.equal(gizmo.key({ key: 'Escape' }), 'cancel');
await gizmo.finish(true);
assert.equal(ops.length, beforeCancel, 'cancel emits no op');
assert.equal(typed.editing(), false);
assert.equal(gizmo.active(), false);

// Free model tilt rings use the existing release queue once, with all three
// orientation values in one set_object. Hosted items retain only yaw.
plan.site.furniture=[{id:'tilt-chair',asset:'chair',at:[4,4],rotation:30}];
plan.buildings[0].items.push({id:'tilt-item',asset:'chair',position:[4,4,0],rotation:30});
for(const selection of [{kind:'furniture',id:'tilt-chair'},{kind:'item',id:'tilt-item',building:'b'}]) {
 selected=selection;members=[];tool='rotate';setPerspective([14,-14,14],[4,4,0]);gizmo.setSpace('world');gizmo.draw();
 assert.deepEqual(gizmo.handles().map(h=>h.kind).sort(),['gizmo_turn','gizmo_turn_x','gizmo_turn_y']);
 const ring=handle('gizmo_turn_x'), count=ops.length;
 assert.ok(gizmo.begin(projectEvent(ring.at),ring));
 gizmo.update(projectEvent([4,6,3]),{free:true});
 assert.equal(ops.length,count,'preview does not save');
 await gizmo.commit(20);
 assert.equal(ops.length,count+1,'one release, one operation');
 const operation=ops.at(-1).operation;
 assert.equal(operation.op,'set_object');assert.deepEqual(Object.keys(operation.properties).sort(),['pitch','roll','rotation']);
 assert.ok(previews.at(-1)?.p,'tilt has a local preview');
}
selected={kind:'item',id:'chair',building:'b'};tool='rotate';gizmo.draw();
assert.deepEqual(gizmo.handles().map(h=>h.kind),['gizmo_turn'],'hosted item keeps yaw only');
plan.site.furniture=[];plan.buildings[0].items.pop();

// Full local frame for tilted pieces (pitch 20, rotation 25, roll -12):
// Scale (World & Local) and Local Move/Rotate align with Ry(yaw + buildingRot)*Rx(pitch)*Rz(roll);
// World Move/Rotate stay world-aligned; Local Z turns about local up; Local X move updates x/y/elevation.
{
  const deg2rad = Math.PI / 180;
  const quatClose = (a, b, label) => {
    const dot = Math.abs(a.dot(b));
    assert.ok(dot > 1 - 1e-6, `${label}: |dot|=${dot}`);
  };
  const bench = { id: 'tilted-bench', asset: 'bench', at: [10, 10], rotation: 25, pitch: 20, roll: -12, elevation: 0 };
  const flatBench = { id: 'flat-bench', asset: 'bench', at: [12, 10], rotation: 25, elevation: 0 };
  const freeTilted = { id: 'free-tilted', asset: 'chair', position: [6, 6, 0], rotation: 25, pitch: 20, roll: -12 };
  plan.site.furniture.push(bench, flatBench);
  plan.buildings[0].items.push(freeTilted);
  const qBenchWorld = new THREE.Quaternion().setFromEuler(new THREE.Euler(20 * deg2rad, 25 * deg2rad, -12 * deg2rad, 'YXZ'));
  const qIdentity = new THREE.Quaternion();

  selected = { kind: 'furniture', id: 'tilted-bench' };
  setPerspective([18, -4, 10], [10, 10, 0]);
  for (const [space, t, wantQ, label] of [
    ['local', 'rotate', qBenchWorld, 'tilted bench Local rotate matches model world quaternion'],
    ['local', 'move', qBenchWorld, 'tilted bench Local move matches model world quaternion'],
    ['local', 'scale', qBenchWorld, 'tilted bench Local scale matches model world quaternion'],
    ['world', 'scale', qBenchWorld, 'tilted bench World scale matches model world quaternion'],
    ['world', 'rotate', qIdentity, 'tilted bench World rotate stays yaw 0 / identity'],
    ['world', 'move', qIdentity, 'tilted bench World move stays yaw 0 / identity'],
  ]) {
    gizmo.setSpace(space); tool = t; gizmo.draw();
    quatClose(gizmo.root.quaternion, wantQ, label);
  }

  // Tilted free item inside a 30 deg rotated building: Ry(25 + 30)*Rx(20)*Rz(-12).
  plan.buildings[0].rotation = 30;
  const qFreeWorld = new THREE.Quaternion().setFromEuler(new THREE.Euler(20 * deg2rad, 55 * deg2rad, -12 * deg2rad, 'YXZ'));
  selected = { kind: 'item', id: 'free-tilted', building: 'b' };
  gizmo.setSpace('local'); tool = 'rotate'; gizmo.draw();
  quatClose(gizmo.root.quaternion, qFreeWorld, 'tilted free item in rotated building Local rotate');
  gizmo.setSpace('world'); tool = 'scale'; gizmo.draw();
  quatClose(gizmo.root.quaternion, qFreeWorld, 'tilted free item in rotated building World scale');
  gizmo.setSpace('world'); tool = 'rotate'; gizmo.draw();
  quatClose(gizmo.root.quaternion, qIdentity, 'tilted free item in rotated building World rotate stays identity');

  // Task 8 fix 2 regression: Local Z move (and World X move) on a tilted hostless building item or anchor
  // in a 30 deg rotated building refuses sideways motion with a plain sentence (never TypeError);
  // World Z lift still commits elevation, and a hosted item move still produces move_hosted.
  {
    const statusEl = document.createElement('div');
    statusEl.id = 'editor-status';
    document.body.append(statusEl);
    const freeAnchor = { id: 'free-tilted-anchor', kind: 'switch', position: [6, 6, 0], rotation: 25, pitch: 20, roll: -12 };
    plan.buildings[0].anchors.push(freeAnchor);
    try {
      setPerspective([14, -8, 12], [2, 8, 0]);
      for (const ref of [{ kind: 'item', id: 'free-tilted', building: 'b' }, { kind: 'anchor', id: 'free-tilted-anchor', building: 'b' }]) {
        selected = ref;
        tool = 'move';
        // Local Z (2 ft) has a horizontal component because the piece is tilted.
        gizmo.setSpace('local'); gizmo.draw();
        statusEl.textContent = '';
        const beforeLocalZ = ops.length;
        const hLocalZ = handle('gizmo_move_z');
        assert.ok(gizmo.begin(projectEvent(hLocalZ.at, plan.buildings[0]), hLocalZ), `begin Local Z move on ${ref.kind}`);
        await gizmo.commit(2);
        assert.equal(ops.length, beforeLocalZ, `tilted Local Z on hostless ${ref.kind} does not commit`);
        assert.equal(statusEl.textContent, 'Choose a host surface before moving this piece sideways.',
          `tilted Local Z on hostless ${ref.kind} reports plain sentence instead of TypeError`);

        // World X (2 ft) on the same hostless piece also refuses with the plain sentence (never TypeError).
        gizmo.setSpace('world'); gizmo.draw();
        statusEl.textContent = '';
        const beforeWorldX = ops.length;
        const hWorldX = handle('gizmo_move_x');
        assert.ok(gizmo.begin(projectEvent(hWorldX.at, plan.buildings[0]), hWorldX), `begin World X move on ${ref.kind}`);
        await gizmo.commit(2);
        assert.equal(ops.length, beforeWorldX, `World X on hostless ${ref.kind} does not commit`);
        assert.equal(statusEl.textContent, 'Choose a host surface before moving this piece sideways.',
          `World X on hostless ${ref.kind} reports plain sentence instead of TypeError`);

        // World Z (2 ft) is purely vertical and still commits elevation.
        statusEl.textContent = '';
        const beforeWorldZ = ops.length;
        const hWorldZ = handle('gizmo_move_z');
        assert.ok(gizmo.begin(projectEvent(hWorldZ.at, plan.buildings[0]), hWorldZ), `begin World Z move on ${ref.kind}`);
        await gizmo.commit(2);
        assert.equal(ops.length, beforeWorldZ + 1, `World Z on hostless ${ref.kind} still commits`);
        assert.deepEqual(ops.at(-1).operation, { op: 'set_object', building: 'b', id: ref.id, properties: { elevation: 2 } },
          `World Z on hostless ${ref.kind} commits elevation`);
      }

      // Hosted item World X move in the same 30 deg rotated building still emits move_hosted.
      selected = { kind: 'item', id: 'chair', building: 'b', level: 'L' };
      gizmo.setSpace('world'); tool = 'move'; gizmo.draw();
      const beforeHosted = ops.length;
      const hChairX = handle('gizmo_move_x');
      assert.ok(gizmo.begin(projectEvent(hChairX.at, plan.buildings[0]), hChairX), 'begin World X move on hosted item');
      await gizmo.commit(2);
      assert.equal(ops.length, beforeHosted + 1, 'hosted item World X move commits');
      assert.equal(ops.at(-1).operation.op, 'move_hosted', 'hosted item move still produces move_hosted');
    } finally {
      plan.buildings[0].anchors.pop();
      statusEl.remove();
    }
  }
  plan.buildings[0].rotation = 0;

  // Local Z drag on tilted bench turns it about its local up (pitch/roll change, model up unchanged, arc matches sign).
  selected = { kind: 'furniture', id: 'tilted-bench' };
  setPerspective([18, -4, 14], [10, 10, 0]);
  gizmo.setSpace('local'); tool = 'rotate'; gizmo.draw();
  const hZ = handle('gizmo_turn');
  const localUp = new THREE.Vector3(0, 1, 0).applyQuaternion(qBenchWorld).normalize();
  const localXBefore = new THREE.Vector3(1, 0, 0).applyQuaternion(qBenchWorld).normalize();
  const cW = planToWorld(hZ.centre), sW = planToWorld(hZ.at);
  const tW = cW.clone().add(sW.clone().sub(cW).applyAxisAngle(localUp, 35 * deg2rad));
  const targetPlan = [tW.x / FT, -tW.z / FT, tW.y / FT];
  assert.ok(gizmo.begin(projectEvent(hZ.at), hZ), 'begin tilted bench Local Z rotate');
  gizmo.update(projectEvent(targetPlan), { free: true });
  // Verify swept arc sign matches +35 deg about localUp.
  {
    gizmo.root.updateMatrixWorld(true);
    let arcM = null;
    gizmo.root.traverse(o => { if (o.userData?.gizmoArc) arcM = o; });
    assert.ok(arcM && arcM.visible && arcM.geometry.drawRange.count > 0, 'tilted Local Z swept arc visible');
    const pos = arcM.geometry.attributes.position, cnt = arcM.geometry.drawRange.count, m = arcM.matrixWorld;
    const v0 = new THREE.Vector3(), v1 = new THREE.Vector3(), v2 = new THREE.Vector3();
    let rad = 0;
    for (let i = 0; i < cnt; i += 3) {
      v0.fromBufferAttribute(pos, i).applyMatrix4(m);
      v1.fromBufferAttribute(pos, i + 1).applyMatrix4(m).sub(v0);
      v2.fromBufferAttribute(pos, i + 2).applyMatrix4(m).sub(v0);
      rad += Math.atan2(v1.clone().cross(v2).dot(localUp), v1.dot(v2));
    }
    assert.ok(Math.abs(rad / deg2rad - 35) < 1e-2, `tilted Local Z arc sweep ${rad / deg2rad} near 35`);
  }
  await gizmo.pointerUp(projectEvent(targetPlan), false);
  const localZOp = ops.at(-1).operation;
  assert.equal(localZOp.op, 'set_object');
  assert.deepEqual(Object.keys(localZOp.properties).sort(), ['pitch', 'roll', 'rotation']);
  assert.ok(Math.abs(localZOp.properties.pitch - bench.pitch) > 1, 'Local Z drag changes stored pitch');
  assert.ok(Math.abs(localZOp.properties.roll - bench.roll) > 1, 'Local Z drag changes stored roll');
  const qAfterLocalZ = new THREE.Quaternion().setFromEuler(new THREE.Euler(
    localZOp.properties.pitch * deg2rad, localZOp.properties.rotation * deg2rad, localZOp.properties.roll * deg2rad, 'YXZ'));
  const upAfter = new THREE.Vector3(0, 1, 0).applyQuaternion(qAfterLocalZ).normalize();
  assert.ok(upAfter.distanceTo(localUp) < 1e-5, 'Local Z drag keeps model up axis unchanged');
  const localXAfter = new THREE.Vector3(1, 0, 0).applyQuaternion(qAfterLocalZ).normalize();
  const turnedDeg = Math.atan2(localXBefore.clone().cross(localXAfter).dot(localUp), localXBefore.dot(localXAfter)) / deg2rad;
  assert.ok(Math.abs(turnedDeg - 35) < 1e-2, `Local Z drag turns model +35 deg about local up (got ${turnedDeg})`);

  // World Z drag on the same tilted bench stays about world up.
  gizmo.setSpace('world'); tool = 'rotate'; gizmo.draw();
  const hZW = handle('gizmo_turn');
  assert.ok(gizmo.begin(projectEvent(hZW.at), hZW), 'begin tilted bench World Z rotate');
  await gizmo.commit(35);
  const worldZOp = ops.at(-1).operation;
  near(worldZOp.properties.pitch, 20, 'World Z keeps pitch');
  near(worldZOp.properties.roll, -12, 'World Z keeps roll');
  near(worldZOp.properties.rotation, 60, 'World Z adds 35 to yaw');

  // Local Move X on tilted bench changes plan x/y and elevation consistently along local X.
  gizmo.setSpace('local'); tool = 'move'; gizmo.draw();
  const moveOp = await drag('gizmo_move_x', h => h.at, true, 2);
  assert.equal(moveOp.op, 'batch', 'tilted Local Move X emits batch of move_site_item + elevation set_object');
  const moveSite = moveOp.ops.find(o => o.op === 'move_site_item');
  const moveElev = moveOp.ops.find(o => o.op === 'set_object');
  assert.ok(moveSite && moveElev, 'tilted Local Move X changes both plan xy and elevation');
  const expectDx = localXBefore.x * 2, expectDy = -localXBefore.z * 2, expectDz = localXBefore.y * 2;
  near(moveSite.at[0] - bench.at[0], expectDx, 'tilted Local Move X plan dx');
  near(moveSite.at[1] - bench.at[1], expectDy, 'tilted Local Move X plan dy');
  near(moveElev.properties.elevation, expectDz, 'tilted Local Move X elevation dz');
  assert.ok(Math.abs(expectDz) > 0.1, 'tilted bench local X has non-trivial elevation component');

  // Untilted bench and hosted item (even with legacy pitch/roll) remain unchanged.
  selected = { kind: 'furniture', id: 'flat-bench' };
  gizmo.setSpace('local'); tool = 'rotate'; gizmo.draw();
  quatClose(gizmo.root.quaternion, new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), 25 * deg2rad), 'untilted bench Local rotate yaw-only');
  const flatZOp = await drag('gizmo_turn', h => h.at, true, 15);
  assert.deepEqual(flatZOp.properties, { rotation: 40 }, 'untilted bench Local Z emits rotation only');

  const chair = plan.buildings[0].items.find(q => q.id === 'chair');
  chair.pitch = 15; chair.roll = -10;
  selected = { kind: 'item', id: 'chair', building: 'b', level: 'L' };
  const qChairYaw = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), 10 * deg2rad);
  gizmo.setSpace('local'); tool = 'rotate'; gizmo.draw();
  quatClose(gizmo.root.quaternion, qChairYaw, 'hosted item ignores legacy pitch/roll in Local rotate');
  tool = 'scale'; gizmo.draw();
  quatClose(gizmo.root.quaternion, qChairYaw, 'hosted item ignores legacy pitch/roll in Scale');
  delete chair.pitch; delete chair.roll;

  gizmo.setSpace('world');
  plan.site.furniture = [];
  plan.buildings[0].items.pop();
}

// Model lamp tilt drag (X and Y rings), swept arc visibility, and uniform scale.
selected = { kind: 'light_fixture', id: F(3), entity_id: 'light.a' };
setPerspective([14, -14, 14], [4, 4, 6]);
tool = 'rotate'; gizmo.draw();
let rx = handle('gizmo_turn_x');
assert.ok(gizmo.begin(projectEvent(rx.at), rx));
gizmo.update(projectEvent([4, 4 + 2, 6 + 3]), { free: false });
let arcMesh = null;
gizmo.root.traverse(o => { if (o.userData?.gizmoArc) arcMesh = o; });
assert.ok(arcMesh && arcMesh.visible && arcMesh.geometry.drawRange.count > 0, 'swept arc visible during rotate drag');
await gizmo.commit(30);
assert.equal(arcMesh.visible, false, 'swept arc hidden after finish');
near(ops.at(-1).operation.change.mount_normal[1], -0.5, 'model lamp X tilt mount_normal y');
near(ops.at(-1).operation.change.mount_normal[2], Math.sqrt(3) / 2, 'model lamp X tilt mount_normal z');

// Finding 1 regression: rotated model lamp tilt follows the displayed ring axis (90 deg and 30 deg).
const lampFixture = plan.light_fixtures['light.a'].find(f => f.id === F(3));
lampFixture.rotation_deg = 90;
lampFixture.mount_normal = [0, 0, 1];
selected = { kind: 'light_fixture', id: F(3), entity_id: 'light.a' };
setPerspective([14, -14, 14], [4, 4, 6]);
gizmo.setSpace('local');
tool = 'rotate'; gizmo.draw();
rx = handle('gizmo_turn_x');
assert.ok(gizmo.begin(projectEvent(rx.at), rx));
await gizmo.commit(30);
near(ops.at(-1).operation.change.mount_normal[0], 0.5, 'lamp 90 deg Local X tilt turns about site +Y (x)');
near(ops.at(-1).operation.change.mount_normal[1], 0, 'lamp 90 deg Local X tilt turns about site +Y (y)');
near(ops.at(-1).operation.change.mount_normal[2], Math.sqrt(3) / 2, 'lamp 90 deg Local X tilt turns about site +Y (z)');

// Same model lamp tilt at a 30 deg heading (X and Y rings).
lampFixture.rotation_deg = 30;
gizmo.draw();
rx = handle('gizmo_turn_x');
assert.ok(gizmo.begin(projectEvent(rx.at), rx));
await gizmo.commit(30);
near(ops.at(-1).operation.change.mount_normal[0], 0.25, 'lamp 30 deg Local X tilt x');
near(ops.at(-1).operation.change.mount_normal[1], -Math.sqrt(3) / 4, 'lamp 30 deg Local X tilt y');
near(ops.at(-1).operation.change.mount_normal[2], Math.sqrt(3) / 2, 'lamp 30 deg Local X tilt z');
let ry = handle('gizmo_turn_y');
assert.ok(gizmo.begin(projectEvent(ry.at), ry));
await gizmo.commit(30);
near(ops.at(-1).operation.change.mount_normal[0], Math.sqrt(3) / 4, 'lamp 30 deg Local Y tilt x');
near(ops.at(-1).operation.change.mount_normal[1], 0.25, 'lamp 30 deg Local Y tilt y');
near(ops.at(-1).operation.change.mount_normal[2], Math.sqrt(3) / 2, 'lamp 30 deg Local Y tilt z');
lampFixture.rotation_deg = 0;
gizmo.setSpace('world');
tool = 'scale';
for (const normal of [[0, 0, 1], [1, 0, 0], [0, -1, 0]]) {
  lampFixture.mount_normal = normal;
  await screenScaleCases(undefined, o => o.change.scale);
}
lampFixture.mount_normal = [0, 0, 1];

// Finding 1 regression: area light scale uses Local axes even in World mode (90 deg and 30 deg).
const areaFixture = plan.light_fixtures['light.a'].find(f => f.id === F(4));
const extentAlong = (pts, dir) => {
  const projs = pts.map(p => p[0] * dir[0] + p[1] * dir[1]);
  return Math.max(...projs) - Math.min(...projs);
};
areaFixture.rotation_deg = 90;
areaFixture.size_ft = [2, 4];
areaFixture.facing = 'down';
selected = { kind: 'light_fixture', id: F(4), entity_id: 'light.a' };
setOrtho('top', [6, 6, 8]);
gizmo.setSpace('world');
tool = 'move'; gizmo.draw();
near(gizmo.root.rotation.y, 0, 'World mode move arrows stay on world axes for 90 deg area light');
tool = 'scale'; gizmo.draw();
near(gizmo.root.rotation.y, -Math.PI / 2, 'World mode scale handles align with 90 deg downward area light rendered basis');
let sx90 = handle('gizmo_scale_x');
const dir90 = [sx90.at[0] - sx90.centre[0], sx90.at[1] - sx90.centre[1]];
const len90 = Math.hypot(...dir90);
const unit90 = [dir90[0] / len90, dir90[1] / len90];
near(Math.abs(unit90[0]), 0, '90 deg area scale X handle lies along world Y (dx=0)');
near(Math.abs(unit90[1]), 1, '90 deg area scale X handle lies along world Y (|dy|=1)');
const before90 = areaOutline(areaFixture);
op = await drag('gizmo_scale_x', h => h.at, false, 2);
assert.deepEqual(op.change.size_ft, [4, 4], '90 deg area X scale x2 changes size_ft[0]');
const after90 = areaOutline({ ...areaFixture, ...op.change });
near(extentAlong(before90, unit90), 2, '90 deg area extent along drawn handle before');
near(extentAlong(after90, unit90), 4, '90 deg area extent along drawn handle doubles');
near(extentAlong(after90, [-unit90[1], unit90[0]]), 4, '90 deg area perpendicular extent unchanged');

// Downward ceiling area light at 30 deg: scale X & Y (and Local move) follow fixtureRotation's rendered basis (-30 deg).
areaFixture.rotation_deg = 30;
areaFixture.size_ft = [2, 4];
areaFixture.facing = 'down';
gizmo.setSpace('world');
tool = 'move'; gizmo.draw();
near(gizmo.root.rotation.y, 0, 'World mode move arrows stay on world axes for 30 deg downward area light');
gizmo.setSpace('local');
gizmo.draw();
near(gizmo.root.rotation.y, -Math.PI / 6, 'Local mode move arrows follow rendered basis for 30 deg downward area light');
op = await drag('gizmo_move_x', h => h.at, true, 2);
near(op.change.at[0] - areaFixture.at[0], 2 * Math.cos(Math.PI / 6), 'Local move X on 30 deg downward area light follows width edge x');
near(op.change.at[1] - areaFixture.at[1], -2 * Math.sin(Math.PI / 6), 'Local move X on 30 deg downward area light follows width edge y');
gizmo.setSpace('world');
tool = 'scale'; gizmo.draw();
near(gizmo.root.rotation.y, -Math.PI / 6, 'World mode scale handles align with 30 deg downward area light rendered basis');
let sx30Down = handle('gizmo_scale_x');
const dir30DownX = [sx30Down.at[0] - sx30Down.centre[0], sx30Down.at[1] - sx30Down.centre[1]];
const len30DownX = Math.hypot(...dir30DownX);
const unit30DownX = [dir30DownX[0] / len30DownX, dir30DownX[1] / len30DownX];
near(unit30DownX[0], Math.cos(Math.PI / 6), '30 deg downward area scale X handle cos(-30)');
near(unit30DownX[1], -Math.sin(Math.PI / 6), '30 deg downward area scale X handle sin(-30)');
const before30Down = areaOutline(areaFixture);
near(extentAlong(before30Down, unit30DownX), 2, '30 deg downward area extent along X handle before');
near(extentAlong(before30Down, [-unit30DownX[1], unit30DownX[0]]), 4, '30 deg downward area extent perpendicular to X handle before');
op = await drag('gizmo_scale_x', h => h.at, false, 2);
assert.deepEqual(op.change.size_ft, [4, 4], '30 deg downward area X scale x2 changes size_ft[0]');
const after30DownX = areaOutline({ ...areaFixture, ...op.change });
near(extentAlong(after30DownX, unit30DownX), 4, '30 deg downward area X scale doubles extent along displayed X handle');
near(extentAlong(after30DownX, [-unit30DownX[1], unit30DownX[0]]), 4, '30 deg downward area X scale leaves perpendicular extent unchanged');

let sy30Down = handle('gizmo_scale_y');
const dir30DownY = [sy30Down.at[0] - sy30Down.centre[0], sy30Down.at[1] - sy30Down.centre[1]];
const len30DownY = Math.hypot(...dir30DownY);
const unit30DownY = [dir30DownY[0] / len30DownY, dir30DownY[1] / len30DownY];
near(unit30DownY[0], Math.sin(Math.PI / 6), '30 deg downward area scale Y handle sin(30)');
near(unit30DownY[1], Math.cos(Math.PI / 6), '30 deg downward area scale Y handle cos(30)');
near(extentAlong(before30Down, unit30DownY), 4, '30 deg downward area extent along Y handle before');
op = await drag('gizmo_scale_y', h => h.at, false, 2);
assert.deepEqual(op.change.size_ft, [2, 8], '30 deg downward area Y scale x2 changes size_ft[1]');
const after30DownY = areaOutline({ ...areaFixture, ...op.change });
near(extentAlong(after30DownY, unit30DownY), 8, '30 deg downward area Y scale doubles extent along displayed Y handle');
near(extentAlong(after30DownY, [-unit30DownY[1], unit30DownY[0]]), 2, '30 deg downward area Y scale leaves perpendicular extent unchanged');

gizmo.setSpace('local');
gizmo.draw();
near(gizmo.root.rotation.y, -Math.PI / 6, 'Local mode scale handles also align with 30 deg downward area light rendered basis');
gizmo.setSpace('world');

// Area light scale at 30 deg heading in World mode (facing up so fixtureRotation matches +rotation_deg CCW).
areaFixture.rotation_deg = 30;
areaFixture.size_ft = [2, 4];
areaFixture.facing = 'up';
tool = 'move'; gizmo.draw();
near(gizmo.root.rotation.y, 0, 'World mode move arrows stay on world axes at 30 deg');
tool = 'scale'; gizmo.draw();
near(gizmo.root.rotation.y, Math.PI / 6, 'World mode scale handles align with 30 deg local axes');
let sx30 = handle('gizmo_scale_x');
const dir30 = [sx30.at[0] - sx30.centre[0], sx30.at[1] - sx30.centre[1]];
const len30 = Math.hypot(...dir30);
const unit30 = [dir30[0] / len30, dir30[1] / len30];
near(unit30[0], Math.cos(Math.PI / 6), '30 deg area scale X handle cos 30');
near(unit30[1], Math.sin(Math.PI / 6), '30 deg area scale X handle sin 30');
const before30 = areaOutline(areaFixture);
op = await drag('gizmo_scale_x', h => h.at, false, 2);
assert.deepEqual(op.change.size_ft, [4, 4], '30 deg area X scale x2 changes size_ft[0]');
const after30 = areaOutline({ ...areaFixture, ...op.change });
near(extentAlong(before30, unit30), 2, '30 deg area extent along drawn handle before');
near(extentAlong(after30, unit30), 4, '30 deg area extent along drawn handle doubles');
near(extentAlong(after30, [-unit30[1], unit30[0]]), 4, '30 deg area perpendicular extent unchanged');
let sy30 = handle('gizmo_scale_y');
const dir30Y = [sy30.at[0] - sy30.centre[0], sy30.at[1] - sy30.centre[1]];
const len30Y = Math.hypot(...dir30Y);
const unit30Y = [dir30Y[0] / len30Y, dir30Y[1] / len30Y];
op = await drag('gizmo_scale_y', h => h.at, false, 2);
assert.deepEqual(op.change.size_ft, [2, 8], '30 deg upward area Y scale x2 changes size_ft[1]');
const after30Y = areaOutline({ ...areaFixture, ...op.change });
near(extentAlong(after30Y, unit30Y), 8, '30 deg upward area Y scale doubles extent along displayed Y handle');
near(extentAlong(after30Y, [-unit30Y[1], unit30Y[0]]), 2, '30 deg upward area Y scale leaves perpendicular extent unchanged');

// Full 3D area-light basis regressions: rotate sign/arc parity (downward, upward, sideways, tilted)
// and 3D sideways/tilted scale & Local move, measured via real camera rays, arcMesh vertices, and 3D areaOutline.
const extentAlong3d = (pts, dir) => {
  const projs = pts.map(p => p[0] * dir[0] + p[1] * dir[1] + p[2] * dir[2]);
  return Math.max(...projs) - Math.min(...projs);
};
const unit3d = (a, b) => {
  const d = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
  const len = Math.hypot(...d);
  assert.ok(len > 1e-6, 'non-zero 3D direction');
  return [d[0] / len, d[1] / len, d[2] / len];
};
const cross3d = (a, b) => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
const planDirToWorld = d => new THREE.Vector3(d[0], d[2], -d[1]).normalize();
const worldToPlanPt = v => [v.x / FT, -v.z / FT, v.y / FT];
const signedAngleDeg = (v0, v1, axis) => Math.atan2(v0.clone().cross(v1).dot(axis), v0.dot(v1)) * 180 / Math.PI;
const measureArcSweepDeg = axisWorld => {
  gizmo.root.updateMatrixWorld(true);
  let mesh = null;
  gizmo.root.traverse(o => { if (o.userData?.gizmoArc) mesh = o; });
  assert.ok(mesh && mesh.visible && mesh.geometry.drawRange.count > 0, 'swept arc visible');
  const pos = mesh.geometry.attributes.position;
  const count = mesh.geometry.drawRange.count;
  const m = mesh.matrixWorld;
  const v0 = new THREE.Vector3(), v1 = new THREE.Vector3(), v2 = new THREE.Vector3();
  let totalRad = 0;
  for (let i = 0; i < count; i += 3) {
    v0.fromBufferAttribute(pos, i).applyMatrix4(m);
    v1.fromBufferAttribute(pos, i + 1).applyMatrix4(m).sub(v0);
    v2.fromBufferAttribute(pos, i + 2).applyMatrix4(m).sub(v0);
    totalRad += Math.atan2(v1.clone().cross(v2).dot(axisWorld), v1.dot(v2));
  }
  return totalRad * 180 / Math.PI;
};
const verifyAreaRotate = async ({ label, facing, rotation_deg, space, camSetup, sweepDeg = 30, typedDeg = null }) => {
  areaFixture.facing = facing;
  areaFixture.rotation_deg = rotation_deg;
  areaFixture.size_ft = [2, 4];
  selected = { kind: 'light_fixture', id: F(4), entity_id: 'light.a' };
  camSetup();
  gizmo.setSpace(space);
  tool = 'rotate';
  gizmo.draw();
  const h = handle('gizmo_turn');
  const ringNormalWorld = new THREE.Vector3(0, 1, 0).applyQuaternion(gizmo.root.quaternion).normalize();
  const expectedNormal = planDirToWorld(Array.isArray(facing) ? facing : facing === 'up' ? [0, 0, 1] : [0, 0, -1]);
  assert.ok(Math.abs(Math.abs(ringNormalWorld.dot(expectedNormal)) - 1) < 1e-5, `${label}: ring normal aligns with fixture normal`);
  const cW = planToWorld(h.centre);
  const sW = planToWorld(h.at);
  const tW = cW.clone().add(sW.clone().sub(cW).applyAxisAngle(ringNormalWorld, sweepDeg * Math.PI / 180));
  const targetPlan = worldToPlanPt(tW);
  const before = areaOutline(areaFixture);
  assert.ok(gizmo.begin(projectEvent(h.at), h), `${label}: begin rotate`);
  gizmo.update(projectEvent(targetPlan), { free: true });
  const arcDeg = measureArcSweepDeg(ringNormalWorld);
  if (typedDeg !== null) {
    await gizmo.commit(typedDeg);
  } else {
    await gizmo.pointerUp(projectEvent(targetPlan), false);
  }
  const expectedDeg = typedDeg !== null ? typedDeg : sweepDeg;
  const rotOp = ops.at(-1).operation;
  assert.equal(rotOp.op, 'update_light_fixture', `${label}: emits update_light_fixture`);
  const after = areaOutline({ ...areaFixture, ...rotOp.change });
  const wBefore = planDirToWorld([before[1][0] - before[0][0], before[1][1] - before[0][1], before[1][2] - before[0][2]]);
  const wAfter = planDirToWorld([after[1][0] - after[0][0], after[1][1] - after[0][1], after[1][2] - after[0][2]]);
  const hBefore = planDirToWorld([before[2][0] - before[1][0], before[2][1] - before[1][1], before[2][2] - before[1][2]]);
  const hAfter = planDirToWorld([after[2][0] - after[1][0], after[2][1] - after[1][1], after[2][2] - after[1][2]]);
  const nBefore = wBefore.clone().cross(hBefore).normalize();
  const nAfter = wAfter.clone().cross(hAfter).normalize();
  const renderedWidthDeg = signedAngleDeg(wBefore, wAfter, ringNormalWorld);
  const renderedHeightDeg = signedAngleDeg(hBefore, hAfter, ringNormalWorld);
  const full3dWidthDeg = Math.acos(Math.max(-1, Math.min(1, wBefore.dot(wAfter)))) * 180 / Math.PI;
  assert.ok(nBefore.dot(nAfter) > 1 - 1e-6, `${label}: rendered plane normal preserved (${nBefore.dot(nAfter)})`);
  assert.ok(Math.abs(wAfter.dot(ringNormalWorld)) < 1e-6, `${label}: turned width stays in ring plane`);
  assert.ok(Math.abs(arcDeg - sweepDeg) < 1e-3, `${label}: arc sweep ${arcDeg} near ${sweepDeg}`);
  assert.ok(Math.abs(renderedWidthDeg - expectedDeg) < 1e-3, `${label}: rendered width turn ${renderedWidthDeg} near ${expectedDeg} (arc ${arcDeg})`);
  assert.ok(Math.abs(renderedHeightDeg - expectedDeg) < 1e-3, `${label}: rendered height turn ${renderedHeightDeg} near ${expectedDeg}`);
  assert.ok(Math.abs(full3dWidthDeg - Math.abs(expectedDeg)) < 1e-3, `${label}: 3D width angle ${full3dWidthDeg} near ${Math.abs(expectedDeg)}`);
};

// Downward 30 deg: Local and World rotate +30 (pointer drag and typed angle).
for (const space of ['local', 'world']) {
  await verifyAreaRotate({
    label: `downward 30 deg ${space} rotate +30`,
    facing: 'down', rotation_deg: 30, space,
    camSetup: () => setOrtho('top', [6, 6, 8]),
  });
}
await verifyAreaRotate({
  label: 'downward 30 deg local typed +30',
  facing: 'down', rotation_deg: 30, space: 'local',
  camSetup: () => setOrtho('top', [6, 6, 8]),
  sweepDeg: 15, typedDeg: 30,
});

// Upward 30 deg control case: Local and World rotate +30.
for (const space of ['local', 'world']) {
  await verifyAreaRotate({
    label: `upward 30 deg ${space} rotate +30`,
    facing: 'up', rotation_deg: 30, space,
    camSetup: () => setOrtho('top', [6, 6, 8]),
  });
}

// Sideways area light (facing: [0,1,0], rotation_deg: 30, size_ft: [2,4]):
// X and Y scale x2 grow only extent along their drawn 3D handle (2->4, 4->8), World & Local.
for (const space of ['world', 'local']) {
  areaFixture.facing = [0, 1, 0];
  areaFixture.rotation_deg = 30;
  areaFixture.size_ft = [2, 4];
  selected = { kind: 'light_fixture', id: F(4), entity_id: 'light.a' };
  setPerspective([6, -12, 8], [6, 6, 8]);
  gizmo.setSpace(space);
  tool = 'scale';
  gizmo.draw();
  const hx = handle('gizmo_scale_x');
  const hy = handle('gizmo_scale_y');
  const uX = unit3d(hx.centre, hx.at);
  const uY = unit3d(hy.centre, hy.at);
  const uN = cross3d(uX, uY);
  const beforeSide = areaOutline(areaFixture);
  near(extentAlong3d(beforeSide, uX), 2, `sideways ${space} extent along X handle before`);
  near(extentAlong3d(beforeSide, uY), 4, `sideways ${space} extent along Y handle before`);
  near(extentAlong3d(beforeSide, uN), 0, `sideways ${space} extent along normal before`);

  const opX = await drag('gizmo_scale_x', h => h.at.map((v, i) => h.centre[i] + 2 * (v - h.centre[i])), true);
  assert.equal(opX.op, 'update_light_fixture', `sideways ${space} scale X emits update_light_fixture`);
  near(opX.change.size_ft[0], 4, `sideways ${space} scale X size_ft[0]`);
  near(opX.change.size_ft[1], 4, `sideways ${space} scale X size_ft[1]`);
  const afterSideX = areaOutline({ ...areaFixture, ...opX.change });
  near(extentAlong3d(afterSideX, uX), 4, `sideways ${space} scale X doubles extent along X handle`);
  near(extentAlong3d(afterSideX, uY), 4, `sideways ${space} scale X leaves Y extent unchanged`);
  near(extentAlong3d(afterSideX, uN), 0, `sideways ${space} scale X stays coplanar`);

  const opY = await drag('gizmo_scale_y', h => h.at.map((v, i) => h.centre[i] + 2 * (v - h.centre[i])), true);
  assert.equal(opY.op, 'update_light_fixture', `sideways ${space} scale Y emits update_light_fixture`);
  near(opY.change.size_ft[0], 2, `sideways ${space} scale Y size_ft[0]`);
  near(opY.change.size_ft[1], 8, `sideways ${space} scale Y size_ft[1]`);
  const afterSideY = areaOutline({ ...areaFixture, ...opY.change });
  near(extentAlong3d(afterSideY, uY), 8, `sideways ${space} scale Y doubles extent along Y handle`);
  near(extentAlong3d(afterSideY, uX), 2, `sideways ${space} scale Y leaves X extent unchanged`);
  near(extentAlong3d(afterSideY, uN), 0, `sideways ${space} scale Y stays coplanar`);

  // Rotate ring about sideways normal: arc and rendered turn agree in sign and size (+30 and -30).
  await verifyAreaRotate({
    label: `sideways [0,1,0] 30 deg ${space} rotate +30`,
    facing: [0, 1, 0], rotation_deg: 30, space,
    camSetup: () => setPerspective([6, -12, 8], [6, 6, 8]),
  });
  await verifyAreaRotate({
    label: `sideways [0,1,0] 30 deg ${space} rotate -30`,
    facing: [0, 1, 0], rotation_deg: 30, space,
    camSetup: () => setPerspective([6, -12, 8], [6, 6, 8]),
    sweepDeg: -30,
  });
}

// Tilted normal control cases (facing: [0, 1, -1] downward-tilted and [0, 1, 1] upward-tilted).
areaFixture.facing = [0, 1, -1];
areaFixture.rotation_deg = 30;
areaFixture.size_ft = [2, 4];
selected = { kind: 'light_fixture', id: F(4), entity_id: 'light.a' };
setPerspective([6, -12, 14], [6, 6, 8]);
gizmo.setSpace('world');
tool = 'scale'; gizmo.draw();
{
  const hx = handle('gizmo_scale_x'), hy = handle('gizmo_scale_y');
  const uX = unit3d(hx.centre, hx.at), uY = unit3d(hy.centre, hy.at);
  const opX = await drag('gizmo_scale_x', h => h.at.map((v, i) => h.centre[i] + 2 * (v - h.centre[i])), true);
  const afterX = areaOutline({ ...areaFixture, ...opX.change });
  near(extentAlong3d(afterX, uX), 4, 'tilted scale X doubles extent along X handle');
  near(extentAlong3d(afterX, uY), 4, 'tilted scale X leaves Y extent unchanged');
  const opY = await drag('gizmo_scale_y', h => h.at.map((v, i) => h.centre[i] + 2 * (v - h.centre[i])), true);
  const afterY = areaOutline({ ...areaFixture, ...opY.change });
  near(extentAlong3d(afterY, uY), 8, 'tilted scale Y doubles extent along Y handle');
  near(extentAlong3d(afterY, uX), 2, 'tilted scale Y leaves X extent unchanged');
}
await verifyAreaRotate({
  label: 'tilted [0,1,-1] 30 deg world rotate +30',
  facing: [0, 1, -1], rotation_deg: 30, space: 'world',
  camSetup: () => setPerspective([6, -12, 14], [6, 6, 8]),
});
await verifyAreaRotate({
  label: 'tilted [0,1,1] 30 deg local rotate +30',
  facing: [0, 1, 1], rotation_deg: 30, space: 'local',
  camSetup: () => setPerspective([6, -12, 14], [6, 6, 8]),
});

// Sideways Local move uses horizontal width direction, or world axes when degenerate.
areaFixture.facing = [1, 0, 0];
areaFixture.rotation_deg = 0; // rendered width is vertical (0, 1, 0) -> horizontal projection degenerate
setOrtho('top', [6, 6, 8]);
gizmo.setSpace('local');
tool = 'move'; gizmo.draw();
near(gizmo.root.rotation.y, 0, 'Local move falls back to world axes when sideways width is vertical');
areaFixture.facing = [0, 1, 0];
areaFixture.rotation_deg = 90; // rendered width is vertical (0, -1, 0) -> horizontal projection degenerate
gizmo.draw();
near(gizmo.root.rotation.y, 0, 'Local move falls back to world axes when sideways 90 deg width is vertical');
gizmo.setSpace('world');

// Orthographic area-light gizmo regressions (projection visibility + edge-on screen-tangent ring drag).
const projectWorldEvent = v => {
  activeCamera.updateMatrixWorld(true);
  const p = v.clone().project(activeCamera);
  return { clientX: (p.x + 1) * 500, clientY: (1 - p.y) * 500, button: 0 };
};
const verifyAreaRotateEdgeOn = async ({ label, facing, rotation_deg, space, camSetup, sweepDeg = 30, typedDeg = null }) => {
  areaFixture.facing = facing;
  areaFixture.rotation_deg = rotation_deg;
  areaFixture.size_ft = [2, 4];
  selected = { kind: 'light_fixture', id: F(4), entity_id: 'light.a' };
  camSetup();
  gizmo.setSpace(space);
  tool = 'rotate';
  gizmo.draw();
  assert.deepEqual(gizmo.handles().map(x => x.kind).sort(), ['gizmo_turn'], `${label}: rotate ring present`);
  const h = handle('gizmo_turn');
  const startEv = projectEvent(h.at);
  const picked = gizmo.hit(startEv);
  assert.equal(picked?.kind, 'gizmo_turn', `${label}: rotate ring pickable`);
  const ringNormalWorld = new THREE.Vector3(0, 1, 0).applyQuaternion(gizmo.root.quaternion).normalize();
  const expectedNormal = planDirToWorld(Array.isArray(facing) ? facing : facing === 'up' ? [0, 0, 1] : [0, 0, -1]);
  assert.ok(Math.abs(Math.abs(ringNormalWorld.dot(expectedNormal)) - 1) < 1e-5, `${label}: ring normal aligns with fixture normal`);
  const camDir = new THREE.Vector3();
  activeCamera.getWorldDirection(camDir);
  const sideWorld = new THREE.Vector3().crossVectors(camDir, ringNormalWorld).normalize();
  const cW = planToWorld(h.centre);
  const rWorld = gizmo.root.scale.x * 0.95;
  const pO = projectWorldEvent(cW);
  const pS = projectWorldEvent(cW.clone().addScaledVector(sideWorld, rWorld));
  const rPx = Math.hypot(pS.clientX - pO.clientX, pS.clientY - pO.clientY);
  assert.ok(rPx > 20, `${label}: ring on-screen radius ${rPx}`);
  const tScreen = [(pS.clientX - pO.clientX) / rPx, (pS.clientY - pO.clientY) / rPx];
  const dispPx = rPx * (sweepDeg * Math.PI / 180);
  const dragEv = { clientX: startEv.clientX + tScreen[0] * dispPx, clientY: startEv.clientY + tScreen[1] * dispPx, button: 0 };
  const before = areaOutline(areaFixture);
  assert.ok(gizmo.begin(startEv, picked), `${label}: begin rotate`);
  gizmo.update(dragEv, { free: true });
  let arcDeg = measureArcSweepDeg(ringNormalWorld);
  if (typedDeg !== null) {
    assert.ok(Math.abs(arcDeg - sweepDeg) < 1e-2, `${label}: pre-typed arc sweep ${arcDeg} near ${sweepDeg}`);
    gizmo.update(dragEv, { free: true, typed: typedDeg });
    arcDeg = measureArcSweepDeg(ringNormalWorld);
    await gizmo.commit(typedDeg);
  } else {
    await gizmo.pointerUp(dragEv, false);
  }
  const expectedDeg = typedDeg !== null ? typedDeg : sweepDeg;
  const rotOp = ops.at(-1).operation;
  assert.equal(rotOp.op, 'update_light_fixture', `${label}: emits update_light_fixture`);
  const after = areaOutline({ ...areaFixture, ...rotOp.change });
  const wBefore = planDirToWorld([before[1][0] - before[0][0], before[1][1] - before[0][1], before[1][2] - before[0][2]]);
  const wAfter = planDirToWorld([after[1][0] - after[0][0], after[1][1] - after[0][1], after[1][2] - after[0][2]]);
  const hBefore = planDirToWorld([before[2][0] - before[1][0], before[2][1] - before[1][1], before[2][2] - before[1][2]]);
  const hAfter = planDirToWorld([after[2][0] - after[1][0], after[2][1] - after[1][1], after[2][2] - after[1][2]]);
  const nBefore = wBefore.clone().cross(hBefore).normalize();
  const nAfter = wAfter.clone().cross(hAfter).normalize();
  const renderedWidthDeg = signedAngleDeg(wBefore, wAfter, ringNormalWorld);
  const renderedHeightDeg = signedAngleDeg(hBefore, hAfter, ringNormalWorld);
  assert.ok(nBefore.dot(nAfter) > 1 - 1e-6, `${label}: plane normal preserved`);
  assert.ok(Math.abs(wAfter.dot(ringNormalWorld)) < 1e-6, `${label}: turned width stays in ring plane`);
  assert.ok(Math.abs(arcDeg - expectedDeg) < 1e-2, `${label}: arc sweep ${arcDeg} near ${expectedDeg}`);
  assert.ok(Math.abs(renderedWidthDeg - expectedDeg) < 1e-2, `${label}: rendered width turn ${renderedWidthDeg} near ${expectedDeg} (arc ${arcDeg})`);
  assert.ok(Math.abs(renderedHeightDeg - expectedDeg) < 1e-2, `${label}: rendered height turn ${renderedHeightDeg} near ${expectedDeg}`);
};

// Top ortho, facing [0,1,0], rotation_deg 30, size_ft [2,4], World & Local:
// Both X and Y scale handles present, each picks itself, x2 grows only its own edge;
// Rotate ring present, pickable; drag (+30/-30) and typed 30 deg match arc and areaOutline.
for (const space of ['world', 'local']) {
  areaFixture.facing = [0, 1, 0];
  areaFixture.rotation_deg = 30;
  areaFixture.size_ft = [2, 4];
  selected = { kind: 'light_fixture', id: F(4), entity_id: 'light.a' };
  setOrtho('top', [6, 6, 8]);
  gizmo.setSpace(space);
  tool = 'scale';
  gizmo.draw();
  assert.deepEqual(gizmo.handles().map(h => h.kind).sort(), ['gizmo_scale_x', 'gizmo_scale_y'],
    `Top ortho sideways 30 deg ${space} shows both X and Y scale handles`);
  const hx = handle('gizmo_scale_x');
  const hy = handle('gizmo_scale_y');
  assert.equal(gizmo.hit(projectEvent(hx.at))?.kind, 'gizmo_scale_x', `Top ortho sideways 30 deg ${space} scale X picks itself`);
  assert.equal(gizmo.hit(projectEvent(hy.at))?.kind, 'gizmo_scale_y', `Top ortho sideways 30 deg ${space} scale Y picks itself`);
  const uX = unit3d(hx.centre, hx.at);
  const uY = unit3d(hy.centre, hy.at);
  const uN = cross3d(uX, uY);
  const beforeTopSide = areaOutline(areaFixture);
  near(extentAlong3d(beforeTopSide, uX), 2, `Top ortho sideways ${space} extent along X before`);
  near(extentAlong3d(beforeTopSide, uY), 4, `Top ortho sideways ${space} extent along Y before`);

  const opX = await drag('gizmo_scale_x', h => h.at.map((v, i) => h.centre[i] + 2 * (v - h.centre[i])), true);
  assert.equal(opX.op, 'update_light_fixture', `Top ortho sideways ${space} scale X emits update_light_fixture`);
  near(opX.change.size_ft[0], 4, `Top ortho sideways ${space} scale X size_ft[0]`);
  near(opX.change.size_ft[1], 4, `Top ortho sideways ${space} scale X size_ft[1]`);
  const afterTopX = areaOutline({ ...areaFixture, ...opX.change });
  near(extentAlong3d(afterTopX, uX), 4, `Top ortho sideways ${space} scale X grows X edge 2->4`);
  near(extentAlong3d(afterTopX, uY), 4, `Top ortho sideways ${space} scale X leaves Y edge at 4`);
  near(extentAlong3d(afterTopX, uN), 0, `Top ortho sideways ${space} scale X stays coplanar`);

  const opY = await drag('gizmo_scale_y', h => h.at.map((v, i) => h.centre[i] + 2 * (v - h.centre[i])), true);
  assert.equal(opY.op, 'update_light_fixture', `Top ortho sideways ${space} scale Y emits update_light_fixture`);
  near(opY.change.size_ft[0], 2, `Top ortho sideways ${space} scale Y size_ft[0]`);
  near(opY.change.size_ft[1], 8, `Top ortho sideways ${space} scale Y size_ft[1]`);
  const afterTopY = areaOutline({ ...areaFixture, ...opY.change });
  near(extentAlong3d(afterTopY, uY), 8, `Top ortho sideways ${space} scale Y grows Y edge 4->8`);
  near(extentAlong3d(afterTopY, uX), 2, `Top ortho sideways ${space} scale Y leaves X edge at 2`);
  near(extentAlong3d(afterTopY, uN), 0, `Top ortho sideways ${space} scale Y stays coplanar`);

  await verifyAreaRotateEdgeOn({
    label: `Top ortho sideways [0,1,0] 30 deg ${space} drag +30`,
    facing: [0, 1, 0], rotation_deg: 30, space,
    camSetup: () => setOrtho('top', [6, 6, 8]),
    sweepDeg: 30,
  });
  await verifyAreaRotateEdgeOn({
    label: `Top ortho sideways [0,1,0] 30 deg ${space} drag -30`,
    facing: [0, 1, 0], rotation_deg: 30, space,
    camSetup: () => setOrtho('top', [6, 6, 8]),
    sweepDeg: -30,
  });
  await verifyAreaRotateEdgeOn({
    label: `Top ortho sideways [0,1,0] 30 deg ${space} typed +30`,
    facing: [0, 1, 0], rotation_deg: 30, space,
    camSetup: () => setOrtho('top', [6, 6, 8]),
    sweepDeg: 15, typedDeg: 30,
  });
}

// Top ortho, shallow tilt facing [0,2,1] (~63.4 deg from Top view -> plane intersection):
// Rotate ring present, pickable, drag agrees with outline in World & Local.
for (const space of ['world', 'local']) {
  await verifyAreaRotate({
    label: `Top ortho shallow tilt [0,2,1] 30 deg ${space} drag +30`,
    facing: [0, 2, 1], rotation_deg: 30, space,
    camSetup: () => setOrtho('top', [6, 6, 8]),
    sweepDeg: 30,
  });
  assert.equal(gizmo.hit(projectEvent(handle('gizmo_turn').at))?.kind, 'gizmo_turn',
    `Top ortho shallow tilt [0,2,1] ${space} rotate ring pickable`);
}
// Very steep tilt facing [0,10,1] (~84.3 deg from Top view -> edge-on screen-tangent fallback):
await verifyAreaRotateEdgeOn({
  label: 'Top ortho steep tilt [0,10,1] 30 deg world drag +30',
  facing: [0, 10, 1], rotation_deg: 30, space: 'world',
  camSetup: () => setOrtho('top', [6, 6, 8]),
  sweepDeg: 30,
});

// Sideways normals at 0, 30, 90 deg (plus 45 deg silhouette tip) in Top ortho: rotate ring present, pickable & drags accurately.
for (const facing of [[0, 1, 0], [1, 0, 0], [0, -1, 0]]) {
  for (const rot of [0, 30, 45, 90]) {
    await verifyAreaRotateEdgeOn({
      label: `Top ortho sideways [${facing.join(',')}] rot ${rot} deg drag +30`,
      facing, rotation_deg: rot, space: 'world',
      camSetup: () => setOrtho('top', [6, 6, 8]),
      sweepDeg: 30,
    });
  }
}

// Area light normal-spin ring stays pickable and accurate in Front and Right ortho too (both facing and edge-on).
await verifyAreaRotate({
  label: 'Front ortho sideways [0,1,0] 30 deg world facing drag +30',
  facing: [0, 1, 0], rotation_deg: 30, space: 'world',
  camSetup: () => setOrtho('front', [6, 6, 8]),
  sweepDeg: 30,
});
await verifyAreaRotateEdgeOn({
  label: 'Right ortho sideways [0,1,0] 30 deg world edge-on drag +30',
  facing: [0, 1, 0], rotation_deg: 30, space: 'world',
  camSetup: () => setOrtho('right', [6, 6, 8]),
  sweepDeg: 30,
});
await verifyAreaRotateEdgeOn({
  label: 'Front ortho downward 30 deg world edge-on drag +30',
  facing: 'down', rotation_deg: 30, space: 'world',
  camSetup: () => setOrtho('front', [6, 6, 8]),
  sweepDeg: 30,
});

// Keyboard typed angle (3, 0, Enter) on an edge-on ortho ring works identically to plane-intersection rotate.
{
  areaFixture.facing = [0, 1, 0];
  areaFixture.rotation_deg = 30;
  areaFixture.size_ft = [2, 4];
  selected = { kind: 'light_fixture', id: F(4), entity_id: 'light.a' };
  setOrtho('top', [6, 6, 8]);
  gizmo.setSpace('world');
  tool = 'rotate';
  gizmo.draw();
  const hKey = handle('gizmo_turn');
  const evKey = projectEvent(hKey.at);
  const ringNormalWorld = new THREE.Vector3(0, 1, 0).applyQuaternion(gizmo.root.quaternion).normalize();
  const beforeKey = areaOutline(areaFixture);
  assert.ok(gizmo.begin(evKey, gizmo.hit(evKey)), 'edge-on keyboard typed begin');
  for (const key of ['3', '0']) assert.equal(gizmo.key({ key }), 'typing');
  assert.equal(gizmo.key({ key: 'Enter' }), 'commit');
  await gizmo.commit(gizmo.typedValue());
  const rotOpKey = ops.at(-1).operation;
  const afterKey = areaOutline({ ...areaFixture, ...rotOpKey.change });
  const wB = planDirToWorld([beforeKey[1][0] - beforeKey[0][0], beforeKey[1][1] - beforeKey[0][1], beforeKey[1][2] - beforeKey[0][2]]);
  const wA = planDirToWorld([afterKey[1][0] - afterKey[0][0], afterKey[1][1] - afterKey[0][1], afterKey[1][2] - afterKey[0][2]]);
  assert.ok(Math.abs(signedAngleDeg(wB, wA, ringNormalWorld) - 30) < 1e-3, 'edge-on keyboard typed 30 turns outline +30 deg');
}

// Existing Top/Front ortho expectations for buildings, lamps, and items remain unchanged.
gizmo.setSpace('world');
setOrtho('top', [10, 10, 0]);
assert.deepEqual(kindsOf({ kind: 'building', id: 'b' }, 'move'),
  ['gizmo_move_free', 'gizmo_move_x', 'gizmo_move_xy', 'gizmo_move_y'], 'Top ortho building move unchanged');
assert.deepEqual(kindsOf({ kind: 'building', id: 'b' }, 'rotate'), ['gizmo_turn'], 'Top ortho building rotate unchanged');
assert.deepEqual(kindsOf({ kind: 'item', id: 'chair', building: 'b', level: 'L' }, 'move'),
  ['gizmo_move_free', 'gizmo_move_x', 'gizmo_move_xy', 'gizmo_move_y'], 'Top ortho item move unchanged');
assert.deepEqual(kindsOf({ kind: 'item', id: 'chair', building: 'b', level: 'L' }, 'rotate'), ['gizmo_turn'], 'Top ortho item rotate unchanged');
assert.deepEqual(kindsOf({ kind: 'item', id: 'chair', building: 'b', level: 'L' }, 'scale'),
  ['gizmo_scale', 'gizmo_scale_x', 'gizmo_scale_y'], 'Top ortho item scale unchanged');
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(3), entity_id: 'light.a' }, 'move'),
  ['gizmo_move_free', 'gizmo_move_x', 'gizmo_move_xy', 'gizmo_move_y'], 'Top ortho lamp move unchanged');
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(3), entity_id: 'light.a' }, 'rotate'), ['gizmo_turn'], 'Top ortho lamp rotate unchanged');
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(3), entity_id: 'light.a' }, 'scale'), ['gizmo_scale'], 'Top ortho lamp scale unchanged');

setOrtho('front', [10, 10, 0]);
assert.deepEqual(kindsOf({ kind: 'building', id: 'b' }, 'move'),
  ['gizmo_move_x', 'gizmo_move_xz', 'gizmo_move_z'], 'Front ortho building move unchanged');
assert.deepEqual(kindsOf({ kind: 'item', id: 'chair', building: 'b', level: 'L' }, 'move'),
  ['gizmo_move_x', 'gizmo_move_xz', 'gizmo_move_z'], 'Front ortho item move unchanged');
const savedChairRot = plan.buildings[0].items[0].rotation;
plan.buildings[0].items[0].rotation = 0;
assert.deepEqual(kindsOf({ kind: 'item', id: 'chair', building: 'b', level: 'L' }, 'scale'),
  ['gizmo_scale', 'gizmo_scale_x', 'gizmo_scale_z'], 'Front ortho aligned item scale unchanged');
plan.buildings[0].items[0].rotation = savedChairRot;
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(3), entity_id: 'light.a' }, 'move'),
  ['gizmo_move_x', 'gizmo_move_xz', 'gizmo_move_z'], 'Front ortho lamp move unchanged');
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(3), entity_id: 'light.a' }, 'rotate'), ['gizmo_turn_y'], 'Front ortho lamp rotate unchanged');
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(3), entity_id: 'light.a' }, 'scale'), ['gizmo_scale'], 'Front ortho lamp scale unchanged');

// Non-area ortho preservation (4c1ad448 rules: orthoOutAxis culling & largest-dot ring selection).
// 1. Front and Right, Rotate: building, item, and groups show no yaw ring and hit() returns null.
for (const orthoView of ['front', 'right']) {
  setOrtho(orthoView, [10, 10, 0]);
  gizmo.setSpace('world');
  assert.deepEqual(kindsOf({ kind: 'building', id: 'b' }, 'rotate'), [], `${orthoView} ortho building rotate hides yaw ring`);
  assert.equal(gizmo.root, null, `${orthoView} ortho building rotate clears root`);
  assert.equal(gizmo.hit(projectEvent([10, 10, 0])), null, `${orthoView} ortho building rotate hit is null`);

  setOrtho(orthoView, [5, 5, 0]);
  assert.deepEqual(kindsOf({ kind: 'item', id: 'chair', building: 'b', level: 'L' }, 'rotate'), [], `${orthoView} ortho item rotate hides yaw ring`);
  assert.equal(gizmo.root, null, `${orthoView} ortho item rotate clears root`);
  assert.equal(gizmo.hit(projectEvent([5, 5, 0], plan.buildings[0])), null, `${orthoView} ortho item rotate hit is null`);

  // Group selection (including one containing an area light) also keeps non-area ortho rules.
  members = [
    { kind: 'item', id: 'chair', pieceId: 'chair', building: 'b', buildingId: 'b', level: 'L' },
    { kind: 'light_fixture', id: F(4), pieceId: F(4), entity_id: 'light.a' },
  ];
  selected = members[0];
  tool = 'rotate'; gizmo.draw();
  assert.deepEqual(gizmo.handles().map(h => h.kind), [], `${orthoView} ortho group rotate hides yaw ring`);
  assert.equal(gizmo.root, null, `${orthoView} ortho group rotate clears root`);
  assert.equal(gizmo.hit(projectEvent([5.5, 5.5, 4])), null, `${orthoView} ortho group rotate hit is null`);
  tool = 'move'; gizmo.draw();
  assert.deepEqual(gizmo.handles().map(h => h.kind), [orthoView === 'front' ? 'gizmo_move_x' : 'gizmo_move_y'],
    `${orthoView} ortho group move uses out-axis culling`);
  members = [];
}

// 2. Front, Local, upright model lamp at rotation_deg: 30 shows only the single ring chosen by orthoOutAxis (Y).
lampFixture.rotation_deg = 30;
lampFixture.mount_normal = [0, 0, 1];
setOrtho('front', [4, 4, 6]);
gizmo.setSpace('local');
assert.deepEqual(kindsOf({ kind: 'light_fixture', id: F(3), entity_id: 'light.a' }, 'rotate'),
  ['gizmo_turn_y'], 'Front Local 30 deg upright model lamp shows only Y ring');
assert.equal(gizmo.hit(projectEvent(handle('gizmo_turn_y').at))?.kind, 'gizmo_turn_y',
  'Front Local 30 deg upright model lamp Y ring is pickable');
lampFixture.rotation_deg = 0;
gizmo.setSpace('world');

// 3. Front, item at 10 deg yaw, Scale: uniform, X and Z only. Local building at 30 deg yaw, Move, Front: X, Z and XZ only.
setOrtho('front', [5, 5, 0]);
for (const space of ['world', 'local']) {
  gizmo.setSpace(space);
  assert.deepEqual(kindsOf({ kind: 'item', id: 'chair', building: 'b', level: 'L' }, 'scale'),
    ['gizmo_scale', 'gizmo_scale_x', 'gizmo_scale_z'], `Front ortho 10 deg item scale (${space}) shows uniform, X, Z only`);
  assert.equal(gizmo.hit(projectEvent(handle('gizmo_scale_x').at, plan.buildings[0]))?.kind, 'gizmo_scale_x',
    `Front ortho 10 deg item scale X (${space}) pickable`);
  assert.equal(gizmo.hit(projectEvent(handle('gizmo_scale_z').at, plan.buildings[0]))?.kind, 'gizmo_scale_z',
    `Front ortho 10 deg item scale Z (${space}) pickable`);
}

plan.buildings[0].rotation = 30;
setOrtho('front', [10, 10, 0]);
gizmo.setSpace('local');
assert.deepEqual(kindsOf({ kind: 'building', id: 'b' }, 'move'),
  ['gizmo_move_x', 'gizmo_move_xz', 'gizmo_move_z'], 'Front Local 30 deg building move shows X, Z and XZ only');
assert.equal(gizmo.hit(projectEvent(handle('gizmo_move_x').at))?.kind, 'gizmo_move_x',
  'Front Local 30 deg building move X pickable');
assert.equal(gizmo.hit(projectEvent(handle('gizmo_move_z').at))?.kind, 'gizmo_move_z',
  'Front Local 30 deg building move Z pickable');

// 4. Front/Side for a wall and an opening at nonzero yaw (building rotation 30 deg): same as 4c1ad448.
gizmo.setSpace('world');
setOrtho('front', [10, 0, 0]);
assert.deepEqual(kindsOf({ kind: 'wall', id: 'w0', building: 'b', level: 'L' }, 'move'),
  [], 'Front ortho 30 deg yaw wall hides normal (Y) move axis');
assert.equal(gizmo.hit(projectEvent([10, 0, 0], plan.buildings[0])), null, 'Front ortho 30 deg yaw wall hit is null');
assert.deepEqual(kindsOf({ kind: 'opening', id: 'door', building: 'b', level: 'L' }, 'move'),
  ['gizmo_move_x', 'gizmo_move_xz', 'gizmo_move_z'], 'Front ortho 30 deg yaw opening move shows X, Z and XZ');
assert.equal(gizmo.hit(projectEvent(handle('gizmo_move_x').at, plan.buildings[0]))?.kind, 'gizmo_move_x',
  'Front ortho 30 deg yaw opening move X pickable');
assert.deepEqual(kindsOf({ kind: 'opening', id: 'door', building: 'b', level: 'L' }, 'scale'),
  ['gizmo_scale_x'], 'Front ortho 30 deg yaw opening scale shows X');
assert.equal(gizmo.hit(projectEvent(handle('gizmo_scale_x').at, plan.buildings[0]))?.kind, 'gizmo_scale_x',
  'Front ortho 30 deg yaw opening scale X pickable');

for (const sideView of ['right', 'left']) {
  setOrtho(sideView, [10, 0, 0]);
  assert.deepEqual(kindsOf({ kind: 'wall', id: 'w0', building: 'b', level: 'L' }, 'move'),
    ['gizmo_move_y'], `${sideView} ortho 30 deg yaw wall shows normal (Y) move axis`);
  assert.equal(gizmo.hit(projectEvent(handle('gizmo_move_y').at, plan.buildings[0]))?.kind, 'gizmo_move_y',
    `${sideView} ortho 30 deg yaw wall move Y pickable`);
  assert.deepEqual(kindsOf({ kind: 'opening', id: 'door', building: 'b', level: 'L' }, 'move'),
    ['gizmo_move_z'], `${sideView} ortho 30 deg yaw opening move shows Z only`);
  assert.equal(gizmo.hit(projectEvent(handle('gizmo_move_z').at, plan.buildings[0]))?.kind, 'gizmo_move_z',
    `${sideView} ortho 30 deg yaw opening move Z pickable`);
  assert.deepEqual(kindsOf({ kind: 'opening', id: 'door', building: 'b', level: 'L' }, 'scale'),
    [], `${sideView} ortho 30 deg yaw opening scale hides X`);
  assert.equal(gizmo.hit(projectEvent([5, 0, 3.5], plan.buildings[0])), null,
    `${sideView} ortho 30 deg yaw opening scale hit is null`);
}
plan.buildings[0].rotation = 0;
gizmo.setSpace('world');

areaFixture.rotation_deg = 0;
areaFixture.facing = 'down';
areaFixture.size_ft = [2, 4];
selected = { kind: 'light_fixture', id: F(3), entity_id: 'light.a' };
setPerspective([14, -14, 14], [4, 4, 6]);

// Finding 2 regression: no new materials created on first draw or drag across Move, Rotate, Scale.
for (const t of ['move', 'rotate', 'scale']) {
  tool = t; gizmo.draw();
  gizmo.root.traverse(o => {
    if (o.isMesh && o.material?.visible !== false) {
      assert.ok(warmedMaterialIds.has(o.material.uuid), `${t} mesh reuses startup-warmed material`);
    }
  });
}

// Infinite guide line visible during axis move drag and hidden on finish.
tool = 'move'; gizmo.draw();
let mz = handle('gizmo_move_z');
assert.ok(gizmo.begin(projectEvent(mz.at), mz));
let guideMesh = null;
gizmo.root.traverse(o => { if (o.userData?.gizmoGuide) guideMesh = o; });
assert.ok(guideMesh && guideMesh.visible, 'guide line visible during axis drag');
await gizmo.finish(true);
assert.equal(guideMesh.visible, false, 'guide line hidden after finish');

// Plane move XY emits both X and Y in one op.
setOrtho('top', [4, 4, 6]);
tool = 'move'; gizmo.draw();
op = await drag('gizmo_move_xy', h => [h.at[0] + 2, h.at[1] + 3, h.at[2]], true);
near(op.change.at[0], 6, 'plane XY move x');
near(op.change.at[1], 7, 'plane XY move y');
near(op.change.at[2], 6, 'plane XY preserves z');

// Wall single-axis move emits move_wall across its normal.
selected = { kind: 'wall', id: 'w0', building: 'b', level: 'L' };
setOrtho('top', [10, 0, 0]);
tool = 'move'; gizmo.draw();
op = await drag('gizmo_move_y', h => [h.at[0] + 5, h.at[1] + 2, h.at[2]], true, undefined, plan.buildings[0]);
assert.equal(op.op, 'move_wall');
near(op.by[0], 0, 'wall move ignores along-wall component');
near(op.by[1], 2, 'wall moves across its normal');

// Constant screen size (~90 px) across perspective distances and ortho zooms.
selected = { kind: 'light_fixture', id: F(1), entity_id: 'light.a' };
tool = 'move';
const projectedAxisPx = () => {
  gizmo.draw();
  const h = gizmo.handles().find(x => x.kind === 'gizmo_move_z') || gizmo.handles().find(x => x.kind === 'gizmo_move_x');
  const p0 = projectEvent(h.centre), p1 = projectEvent(h.at);
  // h.at is at 0.65 of unit axis length -> full axis length is hypot / 0.65.
  return Math.hypot(p1.clientX - p0.clientX, p1.clientY - p0.clientY) / 0.65;
};
setPerspective([2, -18, 6], [2, 3, 6]);
const pxNear = projectedAxisPx();
setPerspective([2, -58, 6], [2, 3, 6]);
const pxFar = projectedAxisPx();
assert.ok(Math.abs(pxNear - 90) < 10, `persp near ~90px (got ${pxNear.toFixed(1)})`);
assert.ok(Math.abs(pxFar - 90) < 10, `persp far ~90px (got ${pxFar.toFixed(1)})`);

setOrtho('top', [2, 3, 6]);
ortho.zoom = 1; ortho.updateProjectionMatrix();
const pxZoom1 = projectedAxisPx();
ortho.zoom = 3; ortho.updateProjectionMatrix();
const pxZoom3 = projectedAxisPx();
assert.ok(Math.abs(pxZoom1 - 90) < 5, `ortho zoom 1 ~90px (got ${pxZoom1.toFixed(1)})`);
assert.ok(Math.abs(pxZoom3 - 90) < 5, `ortho zoom 3 ~90px (got ${pxZoom3.toFixed(1)})`);
ortho.zoom = 1; ortho.updateProjectionMatrix();

// Hover performs at most 1 raycast per pointer move (and 0 when unselected).
let raycasts = 0;
const origIntersect = THREE.Raycaster.prototype.intersectObjects;
THREE.Raycaster.prototype.intersectObjects = function(objs, recursive) {
  raycasts++;
  assert.equal(recursive, false, 'hover raycasts pickers flatly without traversing scene');
  assert.ok(objs.length <= 10, `picker count ${objs.length} <= 10`);
  return origIntersect.call(this, objs, recursive);
};
try {
  gizmo.draw();
  raycasts = 0;
  gizmo.hover(projectEvent(gizmo.handles()[0].at));
  assert.equal(raycasts, 1, 'at most 1 raycast per hover move');
  tool = 'select'; gizmo.draw();
  raycasts = 0;
  gizmo.hover({ clientX: 500, clientY: 500 });
  assert.equal(raycasts, 0, '0 raycasts when nothing is shown');
} finally {
  THREE.Raycaster.prototype.intersectObjects = origIntersect;
}

// Select tool clears gizmo from scene completely.
tool = 'select'; gizmo.draw();
assert.equal(scene.children.length, 0, 'select tool removes gizmo from scene');
assert.equal(gizmo.handles().length, 0);

// World/Local toggle on scene_tools persists per device like Game view.
const { createSceneTools } = await import(file('static/twin/editor/scene_tools.js'));
const store = new Map();
const prevStorage = globalThis.localStorage;
globalThis.localStorage = { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)) };
const spaceBtn = document.createElement('button');
spaceBtn.id = 'rail-space';
spaceBtn.append(document.createElement('span'));
document.body.append(spaceBtn);
for (const id of ['select', 'move', 'rotate', 'scale', 'sheet']) {
  const b = document.createElement('button'); b.id = 'rail-' + id; document.body.append(b);
}
const abort = new AbortController();
try {
  const tools = createSceneTools({
    view: { ...view, pickAll: () => [], setSelection: () => 0, setSheet: () => {}, setView: () => {}, showLevels: () => {}, setCamera: () => {}, setOrtho: () => {}, setPerspective: () => {} },
    getPlan: () => plan, getModel: () => plan, getKit: () => ({}), getSheets: () => ({}),
    edit: () => {}, op: () => {}, panel: { clearSelection() {}, focusSelection() {}, message() {} },
    canEdit: () => true, signal: abort.signal,
  });
  assert.equal(tools.space(), 'world', 'defaults to World');
  assert.equal(spaceBtn.getAttribute('aria-pressed'), 'false');
  await click(spaceBtn);
  assert.equal(tools.space(), 'local', 'click toggles to Local');
  assert.equal(spaceBtn.getAttribute('aria-pressed'), 'true');
  assert.equal(store.get('chf.editor.transformSpace'), 'local', 'remembered in localStorage');
} finally {
  abort.abort();
  globalThis.localStorage = prevStorage;
}

// Queued replay check (ported from test_twin_gizmo_js.py).
const queue = createEditQueue({ send: () => new Promise(() => {}), onChange() {}, onStatus() {}, onRefused() {}, onSignedOut() {} });
queue.base({ plan });
for (const qop of [
  { op: 'set_object', building: 'b', id: 'chair', properties: { rotation: 33, scale: 2, scale_axes: [3, 1, 1] } },
  { op: 'update_site_shape', list: 'beds', index: 0, polygon: [[0, 0], [4, 0], [4, 4]], rotation: 15 },
]) {
  assert.ok(applyLocal(plan, qop));
  queue.push({ op: qop });
}
queue.base({ plan: structuredClone(plan) });
assert.equal(queue.shown().buildings[0].items[0].rotation, 33);
assert.equal(queue.shown().buildings[0].items[0].scale, 2);

gizmo.dispose();
console.log('PASS gizmo3d caps, GIZMO_LAYER, draw budget, hover, Game view, ortho, World/Local, drags, cancel, roof outline');
"""

if __name__ == '__main__':
    code, output = run_node(PRELUDE + DRIVER, {'root': ROOT.as_posix()})
    print(output)
    assert code == 0, output
