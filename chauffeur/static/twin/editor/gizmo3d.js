import * as THREE from 'three';
import { intersectDragPlane, isSideView } from './drag_plane.js';
import { buildingGround, groundAt, inPolygon } from '../twin_ground.js';
import { sitePoints, sitePieces } from '../objects.js';
import { yardFireplaceOutline } from '../yard_fireplaces.js';
import { DRAG_THRESHOLD_PX } from './picking.js';
import { snapValue } from './snap.js';
import { createTypedValue } from './typed_value.js';
import { applyLocal } from './local_ops.js';
import { groupTransform, transformOperations, previewTransforms } from './group_transform.js';
import { transformRecord, transformCaps, transformOperation, transformOrigin } from './transform_caps.js';
import { bedPlantRefId } from '../bed_plants.js';
import { GIZMO_LAYER, markGizmoOverlay } from '../view_modes.js';
import { roofPoint } from '../roof_supports.js';
import { roomFloor } from '../twin_floors.js';
import { fixtureRotation, facingNormal } from '../live/fixture_geometry.js';
import { itemDragOperation } from './library.js';
import { sameHostSurface, hostPoint } from '../twin_hosts.js';
import { pieceFrame, pieceVector } from '../piece_frames.js';
import { pieceRenderMeshes, pieceRayHit } from '../piece_host_reseat.js';
import { hostedAt } from './lot_frame.js';

const FT = 0.3048;
const TARGET_PX = 90;
// Drawn in a dedicated post-output screen pass on GIZMO_LAYER so no scene or
// post pass (AO, wet reflections, clouds, light shafts, bloom) can overwrite it.
// Internal renderOrder tiers keep planes/guide/arc < axes/rings < centre.
const GIZMO_RENDER_ORDER_BASE = 2000;
const COLOR_X = 0xe5483b;
const COLOR_Y = 0x5cc23a;
const COLOR_Z = 0x3a7de5;
const COLOR_HOVER = 0xffd23a;
const COLOR_CENTER = 0xf4f5f7;
const RING_RADIUS = 0.95;
const ARC_SEGMENTS = 48;
const ORTHO_AXIS_MIN_PROJ = 0.15;
const ORTHO_PLANE_MIN_AREA = 0.15;
const ORTHO_RING_MIN_DOT = Math.cos(80 * Math.PI / 180);
const clamp = v => Math.max(0.05, Math.min(20, v));

const AXIS_LOCAL = {
  x: new THREE.Vector3(1, 0, 0),
  y: new THREE.Vector3(0, 0, -1),
  z: new THREE.Vector3(0, 1, 0),
};

// Merge position-only geometries into one non-indexed BufferGeometry so each
// handle is a single MeshBasicMaterial draw call with no unused attributes.
function mergePositions(geometries) {
  const parts = geometries.map(g => {
    const nonIndexed = g.index ? g.toNonIndexed() : g;
    const pos = nonIndexed.attributes.position.array;
    const copy = new Float32Array(pos.length);
    copy.set(pos);
    if (nonIndexed !== g) nonIndexed.dispose();
    g.dispose();
    return copy;
  });
  const total = parts.reduce((n, a) => n + a.length, 0);
  const merged = new Float32Array(total);
  let offset = 0;
  for (const a of parts) { merged.set(a, offset); offset += a.length; }
  const out = new THREE.BufferGeometry();
  out.setAttribute('position', new THREE.BufferAttribute(merged, 3));
  out.computeBoundingBox();
  out.computeBoundingSphere();
  return out;
}

function positionOnly(geo) {
  geo.deleteAttribute('normal');
  geo.deleteAttribute('uv');
  return geo;
}

function makeQuadGeo(u, v, u0, u1, v0, v1) {
  const p = (a, b) => [u.x * a + v.x * b, u.y * a + v.y * b, u.z * a + v.z * b];
  const a = p(u0, v0), b = p(u1, v0), c = p(u1, v1), d = p(u0, v1);
  const arr = new Float32Array([...a, ...b, ...c, ...a, ...c, ...d]);
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(arr, 3));
  geo.computeBoundingBox();
  geo.computeBoundingSphere();
  return geo;
}

function makeArrowGeo(axis) {
  const shaft = new THREE.CylinderGeometry(0.024, 0.024, 0.63, 12);
  shaft.translate(0, 0.465, 0);
  const cone = new THREE.ConeGeometry(0.076, 0.24, 16);
  cone.translate(0, 0.88, 0);
  const geo = mergePositions([shaft, cone]);
  if (axis === 'x') geo.rotateZ(-Math.PI / 2);
  else if (axis === 'y') geo.rotateX(-Math.PI / 2);
  geo.computeBoundingBox();
  geo.computeBoundingSphere();
  return geo;
}

function makeArrowPickerGeo(axis) {
  const cyl = new THREE.CylinderGeometry(0.11, 0.11, 0.88, 8);
  cyl.translate(0, 0.62, 0);
  if (axis === 'x') cyl.rotateZ(-Math.PI / 2);
  else if (axis === 'y') cyl.rotateX(-Math.PI / 2);
  cyl.computeBoundingBox();
  cyl.computeBoundingSphere();
  return cyl;
}

function makeScaleGeo(axis) {
  const shaft = new THREE.CylinderGeometry(0.022, 0.022, 0.69, 12);
  shaft.translate(0, 0.495, 0);
  const cube = new THREE.BoxGeometry(0.14, 0.14, 0.14);
  cube.translate(0, 0.91, 0);
  const geo = mergePositions([shaft, cube]);
  if (axis === 'x') geo.rotateZ(-Math.PI / 2);
  else if (axis === 'y') geo.rotateX(-Math.PI / 2);
  geo.computeBoundingBox();
  geo.computeBoundingSphere();
  return geo;
}

function makeRingGeo(axis, tube, radialSegs, tubularSegs) {
  const geo = new THREE.TorusGeometry(RING_RADIUS, tube, radialSegs, tubularSegs);
  if (axis === 'z') geo.rotateX(Math.PI / 2);
  else if (axis === 'x') geo.rotateY(Math.PI / 2);
  geo.computeBoundingBox();
  geo.computeBoundingSphere();
  return geo;
}

function basicMat(color, extra = {}) {
  return new THREE.MeshBasicMaterial({
    color,
    transparent: true,
    side: THREE.DoubleSide,
    forceSinglePass: true,
    depthTest: false,
    depthWrite: false,
    fog: false,
    toneMapped: false,
    ...extra,
  });
}

// Unreal/Maya-style 3D transform gizmo driven solely by transform_caps.js.
export function createGizmo3d({
  getPlan,
  getSelection,
  getMembers = () => [],
  isPickable = () => true,
  getStructuralHandles = () => [],
  getTool,
  view,
  layer,
  op,
  applyBatch = (ops, options) => op({ op: 'batch', ops }, options),
  typed = createTypedValue(layer),
  canEdit = () => true,
  onPreview,
  onSelect,
  getSpace,
  surfaceAt,
}) {
  const canvas = view.renderer3.domElement;
  const raycaster = new THREE.Raycaster();
  raycaster.layers.enable(GIZMO_LAYER);

  let spaceMode = 'world';
  const currentSpace = () => (getSpace ? getSpace() : spaceMode) === 'local' ? 'local' : 'world';

  let root = null;
  let pickerRoot = null;
  let warmGroup = null;
  let items = null; // Map kind -> { visuals: [{ mesh, baseColor, baseOpacity }], picker, localAt }
  let guideMesh = null;
  let arcMesh = null;
  let arcPositions = null;
  let pickerMat = null;

  let mounted = false;
  let activePickers = [];
  let currentHandles = [];
  let hoveredKind = null;
  function dragPieceMeshes(g, building, ref) {
    const key=JSON.stringify([building,ref.kind,ref.id,ref.porch,ref.site,ref.segment]);
    if(g.pieceMeshKey!==key) {
      g.pieceMeshKey=key;g.pieceMeshes=pieceRenderMeshes(view.scene,building,ref,{plan:getPlan()});
    }
    return g.pieceMeshes;
  }
  let gesture = null;
  let preview = null;
  let lastFrameMs = null;
  let groupCache = null;

  function ensureMeshes() {
    if (root) return;
    root = new THREE.Group();
    root.name = 'editor-gizmo3d';
    // Keep hit-testing proxies off view.scene so WebGLRenderer and GTAOPass
    // never visit, occlude against, or compile shaders for invisible pickers.
    pickerRoot = new THREE.Group();
    pickerRoot.name = 'editor-gizmo3d-pickers';
    items = new Map();
    pickerMat = new THREE.MeshBasicMaterial({
      visible: false,
      side: THREE.DoubleSide,
      fog: false,
      depthTest: false,
      depthWrite: false,
      toneMapped: false,
    });

    const addVisual = (kind, geo, color, renderOrder, extra = {}) => {
      const mat = basicMat(color, extra);
      const mesh = new THREE.Mesh(geo, mat);
      mesh.renderOrder = GIZMO_RENDER_ORDER_BASE + renderOrder;
      mesh.frustumCulled = false;
      mesh.userData.gizmoVisual = kind;
      root.add(mesh);
      return { mesh, baseColor: color, baseOpacity: extra.opacity ?? 1 };
    };
    const addPicker = (kind, geo, priority = 1) => {
      const mesh = new THREE.Mesh(geo, pickerMat);
      mesh.frustumCulled = false;
      mesh.userData.gizmoKind = kind;
      mesh.userData.gizmoPriority = priority;
      pickerRoot.add(mesh);
      return mesh;
    };

    // Move arrows (X red, Y green, Z blue).
    const axisColors = { x: COLOR_X, y: COLOR_Y, z: COLOR_Z };
    for (const axis of ['x', 'y', 'z']) {
      const kind = `gizmo_move_${axis}`;
      const visual = addVisual(kind, makeArrowGeo(axis), axisColors[axis], 13);
      const picker = addPicker(kind, makeArrowPickerGeo(axis), 2);
      items.set(kind, { visuals: [visual], picker, localAt: AXIS_LOCAL[axis].clone().multiplyScalar(0.65) });
    }

    // Move plane squares (XY blue, XZ green, YZ red) — 1 draw per plane (7 draws total for Move).
    const planes = [
      ['gizmo_move_xy', AXIS_LOCAL.x, AXIS_LOCAL.y, COLOR_Z],
      ['gizmo_move_xz', AXIS_LOCAL.x, AXIS_LOCAL.z, COLOR_Y],
      ['gizmo_move_yz', AXIS_LOCAL.y, AXIS_LOCAL.z, COLOR_X],
    ];
    for (const [kind, u, v, color] of planes) {
      const fill = addVisual(kind, makeQuadGeo(u, v, 0.24, 0.50, 0.24, 0.50), color, 12, { opacity: 0.48 });
      const picker = addPicker(kind, makeQuadGeo(u, v, 0.21, 0.53, 0.21, 0.53), 1);
      const localAt = u.clone().multiplyScalar(0.37).addScaledVector(v, 0.37);
      items.set(kind, { visuals: [fill], picker, localAt });
    }

    // Centre ball (free move on ground).
    {
      const kind = 'gizmo_move_free';
      const visual = addVisual(kind, positionOnly(new THREE.SphereGeometry(0.11, 14, 10)), COLOR_CENTER, 14);
      const picker = addPicker(kind, new THREE.SphereGeometry(0.16, 10, 8), 3);
      items.set(kind, { visuals: [visual], picker, localAt: new THREE.Vector3(0, 0, 0) });
    }

    // Rotate rings (Z yaw = 'gizmo_turn', X tilt = 'gizmo_turn_x', Y tilt = 'gizmo_turn_y').
    const rings = [
      ['gizmo_turn', 'z', COLOR_Z, AXIS_LOCAL.x.clone().add(AXIS_LOCAL.y).normalize().multiplyScalar(RING_RADIUS)],
      ['gizmo_turn_x', 'x', COLOR_X, AXIS_LOCAL.y.clone().add(AXIS_LOCAL.z).normalize().multiplyScalar(RING_RADIUS)],
      ['gizmo_turn_y', 'y', COLOR_Y, AXIS_LOCAL.z.clone().add(AXIS_LOCAL.x).normalize().multiplyScalar(RING_RADIUS)],
    ];
    for (const [kind, axis, color, localAt] of rings) {
      const visual = addVisual(kind, positionOnly(makeRingGeo(axis, 0.022, 8, 48)), color, 13);
      const picker = addPicker(kind, makeRingGeo(axis, 0.11, 6, 32), 2);
      items.set(kind, { visuals: [visual], picker, localAt });
    }

    // Scale axes (cube-tipped) + centre cube (uniform).
    for (const axis of ['x', 'y', 'z']) {
      const kind = `gizmo_scale_${axis}`;
      const visual = addVisual(kind, makeScaleGeo(axis), axisColors[axis], 13);
      const picker = addPicker(kind, makeArrowPickerGeo(axis), 2);
      items.set(kind, { visuals: [visual], picker, localAt: AXIS_LOCAL[axis].clone().multiplyScalar(0.75) });
    }
    {
      const kind = 'gizmo_scale';
      const visual = addVisual(kind, positionOnly(new THREE.BoxGeometry(0.18, 0.18, 0.18)), COLOR_CENTER, 14);
      const picker = addPicker(kind, new THREE.BoxGeometry(0.26, 0.26, 0.26), 3);
      items.set(kind, { visuals: [visual], picker, localAt: new THREE.Vector3(0, 0, 0) });
    }

    // Thin infinite guide line along the active axis during a drag (shares transparent single-pass program).
    const guideGeo = positionOnly(new THREE.CylinderGeometry(0.008, 0.008, 2000, 4));
    guideMesh = new THREE.Mesh(guideGeo, basicMat(COLOR_HOVER, { opacity: 0.85 }));
    guideMesh.renderOrder = GIZMO_RENDER_ORDER_BASE + 12;
    guideMesh.frustumCulled = false;
    guideMesh.visible = false;
    guideMesh.userData.gizmoGuide = true;
    root.add(guideMesh);

    // Swept arc sector during a rotate drag (pre-allocated buffer, 0 allocations per frame).
    const arcGeo = new THREE.BufferGeometry();
    arcPositions = new Float32Array(ARC_SEGMENTS * 3 * 3);
    arcGeo.setAttribute('position', new THREE.BufferAttribute(arcPositions, 3));
    arcGeo.setDrawRange(0, 0);
    arcMesh = new THREE.Mesh(arcGeo, basicMat(COLOR_HOVER, { opacity: 0.34 }));
    arcMesh.renderOrder = GIZMO_RENDER_ORDER_BASE + 12;
    arcMesh.frustumCulled = false;
    arcMesh.visible = false;
    arcMesh.userData.gizmoArc = true;
    root.add(arcMesh);

    markGizmoOverlay(root);
    markGizmoOverlay(pickerRoot);

    // Detached warm-up stand-ins for every rendered visual material (skipping invisible pickerMat).
    warmGroup = new THREE.Group();
    warmGroup.name = 'editor-gizmo3d-warm';
    const seenWarmMat = new Set();
    for (const entry of items.values()) {
      for (const v of entry.visuals) {
        if (!seenWarmMat.has(v.mesh.material)) {
          seenWarmMat.add(v.mesh.material);
          warmGroup.add(new THREE.Mesh(v.mesh.geometry, v.mesh.material));
        }
      }
    }
    warmGroup.add(new THREE.Mesh(guideMesh.geometry, guideMesh.material));
    warmGroup.add(new THREE.Mesh(arcMesh.geometry, arcMesh.material));
    markGizmoOverlay(warmGroup);
  }

  function warm() {
    ensureMeshes();
    if (!warmGroup || !view?.compileModelMaterials) return null;
    // Compile against the screen target (null) with no scene lights (targetScene: null)
    // and GIZMO_LAYER active on the camera for the compile call only, matching the
    // final GIZMO_LAYER screen pass verbatim (0 programs added on first draw).
    const cam = view.camera;
    const savedMask = cam?.layers?.mask;
    if (cam?.layers) cam.layers.set(GIZMO_LAYER);
    let ready;
    try {
      ready = view.compileModelMaterials(warmGroup, { renderTarget: null, targetScene: null });
    } finally {
      if (cam?.layers && savedMask !== undefined) cam.layers.mask = savedMask;
    }
    if (ready && typeof ready.catch === 'function') ready.catch(() => {});
    return ready;
  }

  function planToWorld(building, pt, plan = getPlan()) {
    const a = (building?.rotation || 0) * Math.PI / 180;
    const p = building?.position || [0, 0];
    const [x, y, z] = pt;
    return new THREE.Vector3(
      (x * Math.cos(a) - y * Math.sin(a) + p[0]) * FT,
      (z + (building?.base || 0) + (building ? buildingGround(plan, building) : 0)) * FT,
      -(x * Math.sin(a) + y * Math.cos(a) + p[1]) * FT
    );
  }

  function worldToPlan(building, vec, plan = getPlan()) {
    const a = -(building?.rotation || 0) * Math.PI / 180;
    const p = building?.position || [0, 0];
    const x = vec.x / FT - p[0];
    const y = -vec.z / FT - p[1];
    return [
      x * Math.cos(a) - y * Math.sin(a),
      x * Math.sin(a) + y * Math.cos(a),
      vec.y / FT - (building?.base || 0) - (building ? buildingGround(plan, building) : 0),
    ];
  }

  function worldDeltaToPlanDelta(building, dWorld) {
    const a = -(building?.rotation || 0) * Math.PI / 180;
    const x = dWorld.x / FT;
    const y = -dWorld.z / FT;
    return [
      x * Math.cos(a) - y * Math.sin(a),
      x * Math.sin(a) + y * Math.cos(a),
      dWorld.y / FT,
    ];
  }

  function worldDirToPlanDir(building, dirWorld) {
    const [x, y, z] = worldDeltaToPlanDelta(building, dirWorld);
    const len = Math.hypot(x, y, z);
    return len > 1e-12 ? [x / len, y / len, z / len] : [0, 0, 1];
  }

  function worldToScreen(worldPt) {
    view.camera.updateMatrixWorld(true);
    const p = worldPt.clone().project(view.camera);
    const rect = canvas.getBoundingClientRect();
    return [rect.left + (p.x + 1) * rect.width / 2, rect.top + (1 - p.y) * rect.height / 2];
  }

  function projectToScreen(building, pt, plan = getPlan()) {
    view.camera.updateMatrixWorld(true);
    const p = planToWorld(building, pt, plan).project(view.camera);
    const rect = canvas.getBoundingClientRect();
    return p.z < -1 || p.z > 1 ? null : [rect.left + (p.x + 1) * rect.width / 2, rect.top + (1 - p.y) * rect.height / 2];
  }

  function worldScaleAt(originWorld) {
    const cam = view.camera;
    const rect = canvas.getBoundingClientRect();
    const h = Math.max(1, rect.height);
    if (cam.isOrthographicCamera) {
      return Math.max(1e-4, TARGET_PX * (cam.top - cam.bottom) / Math.max(1e-6, cam.zoom) / h);
    }
    const depth = Math.max(0.1, -originWorld.clone().applyMatrix4(cam.matrixWorldInverse).z);
    const pixel = 2 * depth * Math.tan(cam.fov * Math.PI / 360) / Math.max(1e-6, cam.zoom) / h;
    return Math.max(1e-4, TARGET_PX * pixel);
  }

  function gizmoAxes(yawRad) {
    const c = Math.cos(yawRad), s = Math.sin(yawRad);
    return {
      x: new THREE.Vector3(c, 0, -s),
      y: new THREE.Vector3(-s, 0, -c),
      z: new THREE.Vector3(0, 1, 0),
    };
  }

  function resolveLevel(plan, rec, selected) {
    if (selected?.level) return selected.level;
    const p = rec.piece;
    if (p?.level) return p.level;
    if (rec.porch?.level) return rec.porch.level;
    if (rec.porchId && rec.building) {
      const rm = rec.building.rooms?.find(q => q.id === rec.porchId);
      if (rm?.level) return rm.level;
    }
    if (rec.building && p?.wall) return rec.building.walls?.find(w => w.id === p.wall)?.level || null;
    if (rec.building && p?.host) {
      if(p.host.piece)return pieceFrame(rec.building,p.host.piece)?.level || null;
      const fp = rec.building.fireplaces?.find(f => f.id === p.host.fireplace);
      return rec.building.walls?.find(w => w.id === (p.host.wall || fp?.host?.wall))?.level
        || rec.building.rooms?.find(rm => rm.id === (p.host.floor || p.host.ceiling))?.level
        || rec.building.roofs?.find(rf => rf.id === p.host.roof)?.level
        || null;
    }
    return null;
  }

  function record(tool = getTool()) {
    if (!canEdit()) return null;
    const plan = getPlan();
    if (!plan) return null;
    const members = getMembers();
    if (members.length > 1) {
      const keys = JSON.stringify(members.map(r => [r.kind, r.buildingId ?? r.building ?? null, r.pieceId ?? r.id, r.entity_id ?? null, !!isPickable(r)]));
      const boundsRevision = view.selectionBoundsRevision;
      if (!groupCache || groupCache.plan !== plan || groupCache.keys !== keys || groupCache.tool !== tool || groupCache.boundsRevision !== boundsRevision) {
        const group = groupTransform(plan, members, tool, { boxes: view.selectionWorldBounds?.() || [], isPickable });
        groupCache = {
          plan, keys, tool, boundsRevision,
          record: group && {
            group,
            kind: '__group__',
            piece: { id: '__selection__' },
            building: null,
            level: null,
            caps: {
              kind: '__group__',
              frame: { origin: group.centre, yaw: 0, building: null },
              move: { x: true, y: true, z: false },
              rotate: { x: false, y: false, z: true },
              scale: { uniform: true, x: false, y: false, z: false },
            },
          },
        };
      }
      return groupCache.record;
    }
    groupCache = null;
    const selected = getSelection();
    if (!selected?.id && !selected?.pieceId) return null;
    if (!isPickable(selected)) return null;
    const ref = {
      ...selected,
      id: selected.id ?? selected.pieceId,
      pieceId: selected.pieceId ?? selected.id,
      building: selected.building ?? selected.buildingId ?? null,
      buildingId: selected.buildingId ?? selected.building ?? null,
    };
    const rec = transformRecord(plan, ref);
    if (!rec) return null;
    let caps;
    try { caps = transformCaps(plan, ref); } catch { return null; }
    if (!caps) return null;
    const building = caps.frame.building ? plan.buildings?.find(b => b.id === caps.frame.building) || null : null;
    const level = resolveLevel(plan, rec, selected);
    const levelBuildingId = building?.id || (rec.fixture && rec.piece.ref === 'floor' ? rec.piece.building : null);
    if (levelBuildingId && level && view.groups?.levels?.[`${levelBuildingId}:${level}`]?.visible === false) return null;
    return { ...rec, ref, caps, building, level };
  }

  function areaFixtureYawRad(piece) {
    const q = fixtureRotation({ ...piece, normal: piece.normal || facingNormal(piece.facing) });
    const x = new THREE.Vector3(1, 0, 0).applyQuaternion(q);
    if (Math.hypot(x.x, x.z) > 1e-6) return Math.atan2(-x.z, x.x);
    return 0;
  }

  function areaFixtureFrame(piece) {
    const q = fixtureRotation({ ...piece, normal: piece.normal || facingNormal(piece.facing) });
    const x = new THREE.Vector3(1, 0, 0).applyQuaternion(q).normalize();
    const y = new THREE.Vector3(0, 1, 0).applyQuaternion(q).normalize();
    const z = new THREE.Vector3(0, 0, 1).applyQuaternion(q).normalize();
    const spinAxis = z.clone().negate();
    // Prefer an upward normal when the light has a vertical component so up/down
    // lights keep a flat ground ring with upward Z; negating both y and z
    // preserves right-handedness (x × y = z) and keeps y on the rendered height edge.
    const flip = z.y < -1e-6 ? -1 : 1;
    const axes = {
      x,
      y: y.clone().multiplyScalar(flip),
      z: z.clone().multiplyScalar(flip),
    };
    const mat = new THREE.Matrix4().makeBasis(axes.x, axes.z, axes.y.clone().negate());
    const quaternion = new THREE.Quaternion().setFromRotationMatrix(mat);
    const rotSignZ = axes.z.dot(spinAxis) >= 0 ? 1 : -1;
    return { axes, quaternion, rotSignZ };
  }

  function yawFrame(yawRad) {
    return {
      axes: gizmoAxes(yawRad),
      quaternion: new THREE.Quaternion().setFromAxisAngle(AXIS_LOCAL.z, yawRad),
      rotSignZ: 1,
    };
  }

  function fullFrame(yawRad, pitchRad, rollRad) {
    const quaternion = new THREE.Quaternion().setFromEuler(
      new THREE.Euler(pitchRad, yawRad, rollRad, 'YXZ')
    );
    return {
      axes: {
        x: AXIS_LOCAL.x.clone().applyQuaternion(quaternion),
        y: AXIS_LOCAL.y.clone().applyQuaternion(quaternion),
        z: AXIS_LOCAL.z.clone().applyQuaternion(quaternion),
      },
      quaternion,
      rotSignZ: 1,
      tilted: true,
    };
  }

  function isAreaLight(r) {
    return !!r && !r.group && r.kind === 'light_fixture' && r.piece?.shape === 'area';
  }

  function frameFor(r, tool = getTool()) {
    if (r.group) return yawFrame(0);
    if(r.piece.host?.piece && ['move','rotate'].includes(tool)) {
      const f=pieceFrame(r.building || getPlan(),r.piece.host.piece);
      const n=pieceVector({yaw_deg:r.building?.rotation || 0},pieceVector(f,r.piece.host.normal));
      const z=new THREE.Vector3(n[0],n[2],-n[1]);
      const seed=Math.abs(z.y)>.99?new THREE.Vector3(0,0,-1):new THREE.Vector3(0,1,0);
      const x=seed.cross(z).normalize(),y=z.clone().cross(x).normalize();
      return {axes:{x,y,z},quaternion:new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(x,z,y.clone().negate())),rotSignZ:1};
    }
    const areaLight = isAreaLight(r);
    if (areaLight && (tool === 'scale' || tool === 'rotate')) {
      return areaFixtureFrame(r.piece);
    }
    const bRot = r.building?.rotation || 0;
    const localYawRad = areaLight
      ? areaFixtureYawRad(r.piece) + bRot * Math.PI / 180
      : ((r.caps.frame.yaw || 0) + bRot) * Math.PI / 180;
    // Scale axes in transform_caps are always piece-local; constrained 1-axis
    // horizontal pieces (wall across normal, opening along wall) also stay local.
    const intrinsicLocal = tool === 'scale' || (!!r.caps.move.x !== !!r.caps.move.y);
    const useLocal = currentSpace() === 'local' || intrinsicLocal;
    const pitchDeg = r.caps.frame.pitch || 0;
    const rollDeg = r.caps.frame.roll || 0;
    if (useLocal && (pitchDeg || rollDeg)) {
      return fullFrame(localYawRad, pitchDeg * Math.PI / 180, rollDeg * Math.PI / 180);
    }
    return yawFrame(useLocal ? localYawRad : 0);
  }

  function orthoOutAxis(axes) {
    const cam = view.camera;
    if (!cam?.isOrthographicCamera) return null;
    const dir = new THREE.Vector3();
    cam.getWorldDirection(dir);
    let best = 'z', bestDot = -1;
    for (const a of ['x', 'y', 'z']) {
      const d = Math.abs(axes[a].dot(dir));
      if (d > bestDot) { bestDot = d; best = a; }
    }
    return best;
  }

  function orthoViewDir() {
    const cam = view.camera;
    if (!cam?.isOrthographicCamera) return null;
    const dir = new THREE.Vector3();
    cam.getWorldDirection(dir);
    return dir.normalize();
  }

  function axisVisibleInOrtho(axisVec, camDir) {
    if (!camDir) return true;
    const d = axisVec.dot(camDir);
    return Math.sqrt(Math.max(0, 1 - d * d)) >= ORTHO_AXIS_MIN_PROJ;
  }

  function planeVisibleInOrtho(normalVec, camDir) {
    if (!camDir) return true;
    return Math.abs(normalVec.dot(camDir)) >= ORTHO_PLANE_MIN_AREA;
  }

  function applyHighlight() {
    if (!items) return;
    const highlight = gesture?.handle?.kind || hoveredKind;
    for (const [kind, entry] of items) {
      const hot = kind === highlight;
      for (const v of entry.visuals) {
        v.mesh.material.color.setHex(hot ? COLOR_HOVER : v.baseColor);
        if (v.mesh.material.transparent) {
          v.mesh.material.opacity = hot ? Math.min(1, v.baseOpacity + 0.25) : v.baseOpacity;
        }
      }
    }
  }

  function updateGuide(axis, color) {
    if (!guideMesh) return;
    if (!axis) { guideMesh.visible = false; return; }
    guideMesh.rotation.set(0, 0, 0);
    if (axis === 'x') guideMesh.rotation.z = -Math.PI / 2;
    else if (axis === 'y') guideMesh.rotation.x = -Math.PI / 2;
    guideMesh.material.color.setHex(color);
    guideMesh.visible = true;
  }

  function updateArc(axis, startAngle, sweepDeg) {
    if (!arcMesh || !arcPositions) return;
    const sweepRad = sweepDeg * Math.PI / 180;
    if (!axis || Math.abs(sweepRad) < 1e-4) {
      arcMesh.visible = false;
      arcMesh.geometry.setDrawRange(0, 0);
      return;
    }
    const basis = axis === 'z' ? [AXIS_LOCAL.x, AXIS_LOCAL.y]
      : axis === 'x' ? [AXIS_LOCAL.y, AXIS_LOCAL.z]
      : [AXIS_LOCAL.z, AXIS_LOCAL.x];
    const [u, v] = basis;
    const clamped = Math.max(-2 * Math.PI, Math.min(2 * Math.PI, sweepRad));
    const steps = Math.max(2, Math.min(ARC_SEGMENTS, Math.ceil(Math.abs(clamped) / (Math.PI / 24))));
    const radius = RING_RADIUS - 0.02;
    let idx = 0;
    for (let i = 0; i < steps; i++) {
      const a0 = startAngle + clamped * (i / steps);
      const a1 = startAngle + clamped * ((i + 1) / steps);
      const c0 = Math.cos(a0) * radius, s0 = Math.sin(a0) * radius;
      const c1 = Math.cos(a1) * radius, s1 = Math.sin(a1) * radius;
      arcPositions[idx++] = 0; arcPositions[idx++] = 0; arcPositions[idx++] = 0;
      arcPositions[idx++] = u.x * c0 + v.x * s0;
      arcPositions[idx++] = u.y * c0 + v.y * s0;
      arcPositions[idx++] = u.z * c0 + v.z * s0;
      arcPositions[idx++] = u.x * c1 + v.x * s1;
      arcPositions[idx++] = u.y * c1 + v.y * s1;
      arcPositions[idx++] = u.z * c1 + v.z * s1;
    }
    arcMesh.geometry.attributes.position.needsUpdate = true;
    arcMesh.geometry.setDrawRange(0, steps * 3);
    arcMesh.visible = true;
  }

  function clear() {
    mounted = false;
    activePickers = [];
    currentHandles = [];
    hoveredKind = null;
    if (guideMesh) guideMesh.visible = false;
    if (arcMesh) { arcMesh.visible = false; arcMesh.geometry.setDrawRange(0, 0); }
    if (root?.parent) root.removeFromParent();
  }

  function draw() {
    const tool = gesture?.tool || getTool();
    if (!['move', 'rotate', 'scale'].includes(tool)) { clear(); return; }
    const r = gesture?.record || record(tool);
    if (!r) { clear(); return; }
    const caps = r.caps;
    const planNow = preview || getPlan();
    let originPlan;
    try {
      if (r.group) originPlan = gesture?.previewCentre || r.group.centre;
      else if (preview) {
        const nextRec = transformRecord(preview, r.ref);
        originPlan = nextRec ? transformOrigin(preview, nextRec) : caps.frame.origin;
      } else originPlan = caps.frame.origin;
    } catch { clear(); return; }

    view.camera.updateMatrixWorld(true);
    const originWorld = planToWorld(r.building, originPlan, planNow);
    const frame = gesture ? gesture.frame : frameFor(r, tool);
    const axes = frame.axes;
    const areaLight = isAreaLight(r);

    const enabled = [];
    if (areaLight) {
      const camDir = orthoViewDir();
      if (tool === 'move') {
        const mx = !!caps.move.x && axisVisibleInOrtho(axes.x, camDir);
        const my = !!caps.move.y && axisVisibleInOrtho(axes.y, camDir);
        const mz = !!caps.move.z && axisVisibleInOrtho(axes.z, camDir);
        const pxy = mx && my && planeVisibleInOrtho(axes.z, camDir);
        if (mx) enabled.push(['gizmo_move_x', 'x']);
        if (my) enabled.push(['gizmo_move_y', 'y']);
        if (mz) enabled.push(['gizmo_move_z', 'z']);
        if (pxy) enabled.push(['gizmo_move_xy', 'xy']);
        if (mx && mz && planeVisibleInOrtho(axes.y, camDir)) enabled.push(['gizmo_move_xz', 'xz']);
        if (my && mz && planeVisibleInOrtho(axes.x, camDir)) enabled.push(['gizmo_move_yz', 'yz']);
        if (pxy) enabled.push(['gizmo_move_free', 'free']);
      } else if (tool === 'rotate') {
        const candidates = [
          ['gizmo_turn', 'z', !!caps.rotate.z],
          ['gizmo_turn_x', 'x', !!caps.rotate.x],
          ['gizmo_turn_y', 'y', !!caps.rotate.y],
        ].filter(([, , ok]) => ok);
        if (!camDir) {
          for (const [kind, axis] of candidates) enabled.push([kind, axis]);
        } else {
          const facing = candidates.filter(([, axis]) => Math.abs(axes[axis].dot(camDir)) >= ORTHO_RING_MIN_DOT);
          const shown = facing.length ? facing : candidates;
          for (const [kind, axis] of shown) enabled.push([kind, axis]);
        }
      } else if (tool === 'scale') {
        const sx = !!caps.scale.x && axisVisibleInOrtho(axes.x, camDir);
        const sy = !!caps.scale.y && axisVisibleInOrtho(axes.y, camDir);
        const sz = !!caps.scale.z && axisVisibleInOrtho(axes.z, camDir);
        if (caps.scale.uniform) enabled.push(['gizmo_scale', 'uniform']);
        if (sx) enabled.push(['gizmo_scale_x', 'x']);
        if (sy) enabled.push(['gizmo_scale_y', 'y']);
        if (sz) enabled.push(['gizmo_scale_z', 'z']);
      }
    } else {
      const outAxis = orthoOutAxis(axes);
      if (tool === 'move') {
        const mx = !!caps.move.x && outAxis !== 'x';
        const my = !!caps.move.y && outAxis !== 'y';
        const mz = !!caps.move.z && outAxis !== 'z';
        if (mx) enabled.push(['gizmo_move_x', 'x']);
        if (my) enabled.push(['gizmo_move_y', 'y']);
        if (mz) enabled.push(['gizmo_move_z', 'z']);
        if (mx && my) enabled.push(['gizmo_move_xy', 'xy']);
        if (mx && mz) enabled.push(['gizmo_move_xz', 'xz']);
        if (my && mz) enabled.push(['gizmo_move_yz', 'yz']);
        if (mx && my && outAxis !== 'x' && outAxis !== 'y') enabled.push(['gizmo_move_free', 'free']);
      } else if (tool === 'rotate') {
        const rz = !!caps.rotate.z && (!outAxis || outAxis === 'z');
        const rx = !!caps.rotate.x && (!outAxis || outAxis === 'x');
        const ry = !!caps.rotate.y && (!outAxis || outAxis === 'y');
        if (rz) enabled.push(['gizmo_turn', 'z']);
        if (rx) enabled.push(['gizmo_turn_x', 'x']);
        if (ry) enabled.push(['gizmo_turn_y', 'y']);
      } else if (tool === 'scale') {
        const sx = !!caps.scale.x && outAxis !== 'x';
        const sy = !!caps.scale.y && outAxis !== 'y';
        const sz = !!caps.scale.z && outAxis !== 'z';
        if (caps.scale.uniform) enabled.push(['gizmo_scale', 'uniform']);
        if (sx) enabled.push(['gizmo_scale_x', 'x']);
        if (sy) enabled.push(['gizmo_scale_y', 'y']);
        if (sz) enabled.push(['gizmo_scale_z', 'z']);
      }
    }

    if (!enabled.length) { clear(); return; }

    ensureMeshes();
    if (view.scene && root.parent !== view.scene) view.scene.add(root);
    mounted = true;

    const scale = worldScaleAt(originWorld);
    root.position.copy(originWorld);
    root.quaternion.copy(frame.quaternion);
    root.scale.setScalar(scale);
    pickerRoot.position.copy(originWorld);
    pickerRoot.quaternion.copy(frame.quaternion);
    pickerRoot.scale.setScalar(scale);

    const enabledSet = new Set(enabled.map(([k]) => k));
    activePickers = [];
    for (const [kind, entry] of items) {
      const on = enabledSet.has(kind);
      for (const v of entry.visuals) v.mesh.visible = on;
      entry.picker.visible = on;
      if (on) activePickers.push(entry.picker);
    }

    if (!gesture) {
      updateGuide(null);
      updateArc(null, 0, 0);
    }
    if (hoveredKind && !enabledSet.has(hoveredKind)) hoveredKind = null;
    applyHighlight();
    root.updateMatrixWorld(true);
    pickerRoot.updateMatrixWorld(true);

    currentHandles = enabled.map(([kind, axis]) => {
      const entry = items.get(kind);
      const worldPt = entry.localAt.clone().applyMatrix4(root.matrixWorld);
      return {
        kind,
        axis,
        id: r.piece.id,
        building: r.building?.id || null,
        level: r.level || null,
        at: worldToPlan(r.building, worldPt, planNow),
        centre: [...originPlan],
      };
    });
  }

  function setRay(event) {
    const rect = canvas.getBoundingClientRect();
    view.camera.updateMatrixWorld(true);
    const nx = (event.clientX - rect.left) / Math.max(1, rect.width) * 2 - 1;
    const ny = 1 - (event.clientY - rect.top) / Math.max(1, rect.height) * 2;
    raycaster.setFromCamera(new THREE.Vector2(nx, ny), view.camera);
    return raycaster.ray;
  }

  function raycastPickers(event) {
    if (!mounted || !activePickers.length || !root || !pickerRoot) return null;
    pickerRoot.updateMatrixWorld(true);
    setRay(event);
    const hits = raycaster.intersectObjects(activePickers, false);
    if (!hits.length) return null;
    // Prefer higher-priority handles (centre > arrows/rings > planes) when nearly co-distant.
    const nearest = hits[0].distance;
    const tol = root.scale.x * 0.25;
    let best = hits[0];
    for (const h of hits) {
      if (h.distance > nearest + tol) break;
      if ((h.object.userData.gizmoPriority || 0) > (best.object.userData.gizmoPriority || 0)) best = h;
    }
    const kind = best.object.userData.gizmoKind;
    return currentHandles.find(h => h.kind === kind) || null;
  }

  function hit(event) {
    if (view.gameView?.()) return null;
    draw();
    return raycastPickers(event);
  }

  function hover(event) {
    if (!event || view.gameView?.() || gesture || !mounted || !activePickers.length) {
      if (hoveredKind !== null) { hoveredKind = null; applyHighlight(); }
      return null;
    }
    const found = raycastPickers(event);
    const next = found?.kind || null;
    if (next !== hoveredKind) {
      hoveredKind = next;
      applyHighlight();
    }
    return found;
  }

  function axisParam(event, originWorld, axisVec) {
    const ray = setRay(event);
    const camDir = new THREE.Vector3();
    view.camera.getWorldDirection(camDir);
    let side = new THREE.Vector3().crossVectors(axisVec, camDir);
    if (side.lengthSq() < 1e-6) {
      const up = new THREE.Vector3(0, 1, 0).applyQuaternion(view.camera.quaternion);
      side = new THREE.Vector3().crossVectors(axisVec, up);
    }
    if (side.lengthSq() < 1e-6) return null;
    const planeNormal = new THREE.Vector3().crossVectors(side, axisVec).normalize();
    const pt = intersectDragPlane(ray, originWorld, planeNormal, true);
    return pt ? pt.sub(originWorld).dot(axisVec) / FT : null;
  }

  function planePoint(event, originWorld, normalVec) {
    const ray = setRay(event);
    return intersectDragPlane(ray, originWorld, normalVec, isSideView(view) || Math.abs(ray.direction.dot(normalVec)) < 0.08);
  }

  function rotateAngle(event, g) {
    const ray = setRay(event);
    const dot = Math.abs(ray.direction.dot(g.rotNormal));
    const pt = intersectDragPlane(ray, g.originWorld, g.rotNormal, isSideView(view) || dot < 0.08);
    if (!pt) return null;
    const rel = pt.sub(g.originWorld);
    return Math.atan2(rel.dot(g.rotV), rel.dot(g.rotU));
  }

  function edgeOnRotateSetup(event, g, camDir) {
    const ringRadiusWorld = worldScaleAt(g.originWorld) * RING_RADIUS;
    const sideWorld = new THREE.Vector3().crossVectors(camDir, g.rotNormal);
    if (sideWorld.lengthSq() < 1e-8) return false;
    sideWorld.normalize();
    const frontWorld = new THREE.Vector3().crossVectors(sideWorld, g.rotNormal).normalize();

    const pO = worldToScreen(g.originWorld);
    const pS = worldToScreen(g.originWorld.clone().addScaledVector(sideWorld, ringRadiusWorld));
    const sx = pS[0] - pO[0], sy = pS[1] - pO[1];
    const ringRadiusPx = Math.hypot(sx, sy);
    if (ringRadiusPx < 1e-4) return false;
    const tangentScreen = [sx / ringRadiusPx, sy / ringRadiusPx];

    // Project the grab onto the camera-facing half of the ring so the swept arc
    // starts at the clicked spot and moves in the pointer's direction regardless
    // of torus seam geometry or silhouette tips.
    const u = Math.max(-1, Math.min(1, ((event.clientX - pO[0]) * tangentScreen[0] + (event.clientY - pO[1]) * tangentScreen[1]) / ringRadiusPx));
    const rPlane = sideWorld.clone().multiplyScalar(u)
      .addScaledVector(frontWorld, Math.sqrt(Math.max(0, 1 - u * u)))
      .normalize();

    g.edgeOn = true;
    g.ringRadiusPx = ringRadiusPx;
    g.tangentScreen = tangentScreen;
    g.startAngle = Math.atan2(rPlane.dot(g.rotV), rPlane.dot(g.rotU));
    g.lastAngle = g.startAngle;
    g.accumAngle = 0;
    return true;
  }

  function begin(event, handle = hit(event)) {
    if (view.gameView?.()) return false;
    if (gesture || !handle || !canEdit()) return false;
    const tool = getTool();
    const r = record(tool);
    if (!r) return false;
    const originPlan = r.group ? r.group.centre : r.caps.frame.origin;
    const originWorld = planToWorld(r.building, originPlan, getPlan());
    const frame = frameFor(r, tool);
    const axes = frame.axes;
    const scaleFt = worldScaleAt(originWorld) / FT;

    const kind = handle.kind;
    const g = {
      record: r,
      handle,
      centre: [...originPlan],
      originWorld,
      frame,
      axes,
      scaleFt,
      source: getPlan(),
      tool,
      operation: null,
      changed: false,
      event,
      press: { clientX: event.clientX, clientY: event.clientY },
      moved: false,
    };

    if (kind === 'gizmo_move_x' || kind === 'gizmo_move_y' || kind === 'gizmo_move_z') {
      g.mode = 'axis_move';
      g.axis = kind.slice(-1);
      g.axisVec = axes[g.axis];
      g.startT = axisParam(event, originWorld, g.axisVec);
      if (g.startT === null) return false;
    } else if (kind === 'gizmo_move_xy' || kind === 'gizmo_move_xz' || kind === 'gizmo_move_yz' || kind === 'gizmo_move_free') {
      g.mode = 'plane_move';
      if (kind === 'gizmo_move_xz') { g.uVec = axes.x; g.vVec = axes.z; g.planeNormal = axes.y; }
      else if (kind === 'gizmo_move_yz') { g.uVec = axes.y; g.vVec = axes.z; g.planeNormal = axes.x; }
      else { g.uVec = axes.x; g.vVec = axes.y; g.planeNormal = axes.z; }
      g.startPt = planePoint(event, originWorld, g.planeNormal);
      if (!g.startPt) return false;
    } else if (kind === 'gizmo_turn' || kind === 'gizmo_turn_x' || kind === 'gizmo_turn_y') {
      g.mode = 'rotate';
      g.axis = kind === 'gizmo_turn' ? 'z' : kind.slice(-1);
      if (g.axis === 'z') { g.rotU = axes.x; g.rotV = axes.y; g.rotNormal = axes.z; }
      else if (g.axis === 'x') { g.rotU = axes.y; g.rotV = axes.z; g.rotNormal = axes.x; }
      else { g.rotU = axes.z; g.rotV = axes.x; g.rotNormal = axes.y; }
      const camDir = isAreaLight(r) ? orthoViewDir() : null;
      if (camDir && Math.abs(g.rotNormal.dot(camDir)) < ORTHO_RING_MIN_DOT) {
        if (!edgeOnRotateSetup(event, g, camDir)) return false;
      } else {
        g.startAngle = rotateAngle(event, g);
        if (g.startAngle === null) return false;
        g.lastAngle = g.startAngle;
        g.accumAngle = 0;
      }
    } else if (kind === 'gizmo_scale_x' || kind === 'gizmo_scale_y' || kind === 'gizmo_scale_z') {
      g.mode = 'axis_scale';
      g.axis = kind.slice(-1);
      g.axisVec = axes[g.axis];
      g.startT = axisParam(event, originWorld, g.axisVec);
      if (g.startT === null) return false;
    } else if (kind === 'gizmo_scale') {
      g.mode = 'uniform_scale';
      g.axis = 'uniform';
    } else {
      return false;
    }

    if(r.kind==='run')view.beginRunDrag(r.building.id,r.piece.id);
    gesture = g;
    lastFrameMs = null;
    if (g.mode === 'axis_move' || g.mode === 'axis_scale') {
      const col = g.axis === 'x' ? COLOR_X : g.axis === 'y' ? COLOR_Y : COLOR_Z;
      updateGuide(g.axis, col);
    }
    applyHighlight();
    typed.show(g.tool === 'rotate' ? 'angle' : g.tool === 'scale' ? 'factor' : 'length', g.tool === 'scale' ? 1 : 0, [event.clientX, event.clientY]);
    return true;
  }

  function setOutlinePoints(points) {
    const el = document.getElementById('editor-drag-outline');
    if (el) el.setAttribute('points', points.map(p => p.join(',')).join(' '));
  }

  function previewPiece(g, nextPlan) {
    const r = g.record;
    const nextRef = r.kind === 'bed_plant' && !r.plant.pinned
      ? { kind: 'bed_plant', bedId: r.bedId, key: `pin:${(r.bed.plants?.pins || []).length}`, pieceId: bedPlantRefId(r.bedId, `pin:${(r.bed.plants?.pins || []).length}`) }
      : r.ref;
    const nextRec = nextPlan ? transformRecord(nextPlan, nextRef) : null;
    const next = nextRec?.piece || r.piece;

    if (r.kind === 'porch_post' && r.building && r.level) {
      view.rebuildLevel?.(r.building.id, r.level, nextPlan, { columns: [r.piece.id] }, { postPreview: true });
      const half = (next.size ?? 0.5) / 2;
      const box = [
        [next.at[0] - half, next.at[1] - half], [next.at[0] + half, next.at[1] - half],
        [next.at[0] + half, next.at[1] + half], [next.at[0] - half, next.at[1] + half],
        [next.at[0] - half, next.at[1] - half],
      ];
      setOutlinePoints(box.map(p => projectToScreen(r.building, [...p, g.centre[2]], nextPlan)).filter(Boolean));
      return;
    }
    if(r.kind==='run'&&r.building&&r.level){view.dragRun(nextPlan).catch(error=>console.error('Kitchen preview failed',error));return;}
    if(r.kind==='room_fireplace'&&r.building&&r.level){view.previewRoomFireplace(nextPlan).catch(error=>console.error('Fireplace preview failed',error));return;}
    if (['porch_stair','porch_door','porch_fireplace'].includes(r.kind) && r.building && r.level) {
      view.rebuildLevel?.(r.building.id, r.level, nextPlan, r.kind==='porch_fireplace'?{porch_fireplaces:[r.piece.id]}:r.kind==='porch_door'?{porch_doors:[r.piece.id]}:{ porch_stairs: [r.piece.id] });
      return;
    }
    if (r.kind === 'opening' && r.building && r.level) {
      if (next.width > 0 && next.head > next.sill) {
        view.rebuildLevel?.(r.building.id, r.level, nextPlan, { openings: [r.piece.id] }, { keep: true });
      }
      return;
    }
    if (['item', 'anchor'].includes(r.kind) && r.building && r.list && r.level) {
      view.rebuildLevel?.(r.building.id, r.level, nextPlan, { [r.list]: [r.piece.id] });
      return;
    }
    // Roof drags MUST draw outline only and NEVER call view.rebuildLevel
    // (twin_generator.js registerRecords throws on gable roof preview).
    if (r.kind === 'roof') {
      const z = next.plate ?? g.centre[2];
      const outline = (next.area || []).map(p => projectToScreen(r.building, [...roofPoint(next, p), z], nextPlan)).filter(Boolean);
      if (outline.length) outline.push(outline[0]);
      setOutlinePoints(outline);
      return;
    }
    if (r.kind === 'building') {
      const lv = [...(next.levels || [])].sort((a, b) => a.elevation - b.elevation)[0];
      const poly = lv?.outline?.length ? lv.outline : (next.walls || []).flatMap(w => [w.from, w.to]);
      const outline = poly.map(p => projectToScreen(next, [p[0], p[1], lv?.elevation || 0], nextPlan)).filter(Boolean);
      if (outline.length > 2) outline.push(outline[0]);
      setOutlinePoints(outline);
      return;
    }
    if (r.kind === 'room') {
      const lv = r.building?.levels?.find(l => l.id === next.level);
      const z = roomFloor(lv, next);
      const outline = (next.polygon || []).map(p => projectToScreen(r.building, [p[0], p[1], z], nextPlan)).filter(Boolean);
      if (outline.length) outline.push(outline[0]);
      setOutlinePoints(outline);
      return;
    }
    if (r.kind === 'wall') {
      const z = r.building?.levels?.find(l => l.id === next.level)?.elevation || 0;
      const outline = [next.from, next.to].map(p => projectToScreen(r.building, [p[0], p[1], z], nextPlan)).filter(Boolean);
      setOutlinePoints(outline);
      return;
    }
    if (r.kind === 'stair') {
      const z0 = r.building?.levels?.find(l => l.id === next.level)?.elevation || 0;
      const outline = [
        projectToScreen(r.building, [...next.from, z0], nextPlan),
        projectToScreen(r.building, [...next.to, next.rise_to], nextPlan),
      ].filter(Boolean);
      setOutlinePoints(outline);
      return;
    }
    // Placed site pieces, shapes, fixtures, devices.
    const nextOrigin = nextRec ? transformOrigin(nextPlan, nextRec) : g.centre;
    const fireplaceOutline = r.kind==='fireplaces' ? yardFireplaceOutline(next) : null;
    const pts = fireplaceOutline ? [...fireplaceOutline,fireplaceOutline[0]].map(p=>[...p,nextOrigin[2]]) : r.shape ? sitePoints(next).map(p => [...p, nextOrigin[2]]) : [g.centre, nextOrigin];
    setOutlinePoints(pts.map(p => projectToScreen(r.building, p, nextPlan)).filter(Boolean));
  }

  function update(event, { free = !!event.shiftKey, typed: exact } = {}) {
    const g = gesture;
    if (!g) return;
    if (!Number.isFinite(exact) && !g.moved && Math.hypot(event.clientX - g.press.clientX, event.clientY - g.press.clientY) < DRAG_THRESHOLD_PX) return;
    g.moved = true;
    const started = performance.now();
    g.event = event;
    const r = g.record;

    let live, valueKind, delta, groupTransformArg;

    if (g.mode === 'axis_move') {
      const t = axisParam(event, g.originWorld, g.axisVec);
      if (t === null && !Number.isFinite(exact)) return;
      const raw = t !== null ? t - g.startT : 0;
      const dist = Number.isFinite(exact) ? exact : snapValue('move', raw, free);
      const dWorld = g.axisVec.clone().multiplyScalar(dist * FT);
      const by = worldDeltaToPlanDelta(r.building, dWorld);
      live = dist;
      valueKind = 'length';
      delta = { move: by };
      groupTransformArg = { by: by.slice(0, 2) };
    } else if (g.mode === 'plane_move') {
      const pt = planePoint(event, g.originWorld, g.planeNormal);
      if (!pt && !Number.isFinite(exact)) return;
      const diff = pt ? pt.clone().sub(g.startPt) : new THREE.Vector3();
      let du = diff.dot(g.uVec) / FT;
      let dv = diff.dot(g.vVec) / FT;
      if (Number.isFinite(exact)) {
        const len = Math.hypot(du, dv);
        du = exact * (len ? du / len : 1);
        dv = exact * (len ? dv / len : 0);
      } else {
        du = snapValue('move', du, free);
        dv = snapValue('move', dv, free);
      }
      const dWorld = g.uVec.clone().multiplyScalar(du * FT).addScaledVector(g.vVec, dv * FT);
      const by = worldDeltaToPlanDelta(r.building, dWorld);
      live = Math.hypot(du, dv);
      valueKind = 'length';
      delta = { move: by };
      groupTransformArg = { by: by.slice(0, 2) };
    } else if (g.mode === 'rotate') {
      if (g.edgeOn) {
        const dx = event.clientX - g.press.clientX;
        const dy = event.clientY - g.press.clientY;
        const along = dx * g.tangentScreen[0] + dy * g.tangentScreen[1];
        g.accumAngle = along / g.ringRadiusPx;
      } else {
        const theta = rotateAngle(event, g);
        if (theta !== null) {
          const step = ((theta - g.lastAngle + 3 * Math.PI) % (2 * Math.PI)) - Math.PI;
          g.lastAngle = theta;
          g.accumAngle += step;
        } else if (!Number.isFinite(exact)) return;
      }
      const rawDeg = g.accumAngle * 180 / Math.PI;
      const deg = Number.isFinite(exact) ? exact : snapValue('angle', rawDeg, free);
      const rotDeg = g.axis === 'z' && deg ? deg * g.frame.rotSignZ : deg;
      live = deg;
      valueKind = 'angle';
      delta = g.axis === 'z'
        ? { rotate: { axis: 'z', deg: rotDeg, ...(g.frame.tilted ? { about: worldDirToPlanDir(r.building, g.rotNormal) } : {}) } }
        : { rotate: { axis: g.axis, deg, about: worldDirToPlanDir(r.building, g.rotNormal) } };
      groupTransformArg = { angle: deg };
      updateArc(g.axis, g.startAngle, deg);
    } else if (g.mode === 'axis_scale') {
      const t = axisParam(event, g.originWorld, g.axisVec);
      if (t === null && !Number.isFinite(exact)) return;
      const raw = Number.isFinite(exact) ? exact
        : Math.abs(g.startT) > 0.01 ? t / g.startT : 1 + (t - g.startT) / Math.max(0.1, g.scaleFt);
      const factor = clamp(Number.isFinite(exact) ? exact : snapValue('scale', raw, free));
      live = factor;
      valueKind = 'factor';
      delta = { scale: { axis: g.axis, factor } };
      groupTransformArg = { factor };
    } else {
      // Uniform scale depends only on CSS pixels from the press, for every mount orientation.
      const dx = event.clientX - g.press.clientX;
      const dy = event.clientY - g.press.clientY;
      const raw = 2 ** ((dx - dy) / 150);
      const factor = clamp(Number.isFinite(exact) ? exact : snapValue('scale', raw, free));
      live = factor;
      valueKind = 'factor';
      delta = { scale: { axis: 'uniform', factor } };
      groupTransformArg = { factor };
    }

    if (r.group) {
      try {
        g.operation = { op: 'batch', ops: transformOperations(r.group, groupTransformArg) };
        preview = applyLocal(g.source, g.operation)?.plan;
      } catch (error) {
        g.changed = false;
        g.operation = null;
        const status = document.getElementById('editor-status');
        if (status) status.textContent = error.message;
        lastFrameMs = Math.max(0.001, performance.now() - started);
        return;
      }
      g.changed = Math.abs(live - (g.tool === 'scale' ? 1 : 0)) > 1e-8;
      g.previewCentre = g.tool === 'move' ? g.centre.map((v, i) => v + (groupTransformArg.by[i] || 0)) : g.centre;
      typed.show(valueKind, live, [event.clientX, event.clientY]);
      if (preview) view.previewSelectionGroup?.(previewTransforms(r.group, groupTransformArg, preview));
      draw();
      lastFrameMs = Math.max(0.001, performance.now() - started);
      return;
    }

    let operation;
    try {
      // Pointer moves can cross from the backing wall onto a fireplace face.
      // Typed distances retain their original host and axis constraints.
      operation = null;
      let surface = !Number.isFinite(exact) && g.handle.kind === 'gizmo_move_free'
        && delta.move && r.kind === 'item' && r.building
        && (r.piece.host?.wall || r.piece.host?.fireplace || r.piece.host?.piece)
        ? surfaceAt?.(event, {modelParts:false, pieceSurfaces:true, skip:['item','anchor','device',...(!r.piece.host?.piece?['room']:[])]}) : null;
      if(!surface && surfaceAt && !Number.isFinite(exact) && g.handle.kind==='gizmo_move_free' && r.kind==='item' && r.building && r.piece.host?.piece) {
        setRay(event);
        const p=raycaster.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),0),new THREE.Vector3());
        if(p) {
          for(let i=0;i<3;i++)raycaster.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),-groundAt(g.source,p.x/FT,-p.z/FT)*FT),p);
          if(inPolygon(g.source.site?.lot || [],p.x/FT,-p.z/FT))surface={kind:'ground',building:r.building,point:worldToPlan(r.building,p,g.source)};
        }
      }
      if(['room','ground'].includes(surface?.kind) && !r.piece.host?.piece)surface=null;
      const host = surface?.kind === 'wall' ? {wall:surface.piece.id, side:surface.side}
        : surface?.kind === 'fireplace' ? {fireplace:surface.piece.id} : surface?.kind==='piece'?{piece:surface.ref}
        : surface?.kind==='room'?{[surface.surface || 'floor']:surface.piece.id}:surface?.kind==='ground'?{ground:true}:null;
      const changedFace=host?.piece && r.piece.host?.piece && surface.local.normal.reduce((n,v,i)=>n+v*r.piece.host.normal[i],0)<.999;
      if (host && surface.building.id === r.building.id && (!sameHostSurface(r.piece.host, host) || changedFace)) {
        const grab = worldDeltaToPlanDelta(r.building, g.startPt.clone().sub(g.originWorld));
        const point = surface.point.map((v, i) => v - grab[i]);
        operation = itemDragOperation({...surface, point}, r.building, r.piece);
      }
      operation ||= transformOperation(g.source, r.ref, delta);
      if((r.piece.host?.piece?.site===true || r.kind==='furniture'&&!r.building)&&delta.move){
        if(!Number.isFinite(exact)&&g.handle.kind==='gizmo_move_free'){
          const hit=surfaceAt?.(event,{modelParts:false,pieceSurfaces:true,skip:['item','furniture','device']});
          if(hit?.ref?.site){
            operation=itemDragOperation(hit,null,r.piece);
            if(r.kind==='device')operation={op:'place_device',device:r.piece.device,host:operation.host,offset:r.piece.offset || 0};
          } else if(r.kind==='furniture'&&r.piece.host?.piece?.site===true&&(!hit||['ground','lawn'].includes(hit.kind))){
            // Free move on lawn restores the original free-furniture hand path.
            setRay(event);
            const p=raycaster.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),0),new THREE.Vector3());
            if(p){
              for(let i=0;i<3;i++)raycaster.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),-groundAt(g.source,p.x/FT,-p.z/FT)*FT),p);
              operation=itemDragOperation({kind:'ground',point:worldToPlan(null,p,g.source)},null,r.piece);
            }
          }
        }
        if(operation?.host?.piece){
          const h=operation.host,f=pieceFrame(g.source,h.piece),n=pieceVector(f,h.normal),at=hostPoint(g.source,h);
          const origin=planToWorld(null,at,g.source),direction=new THREE.Vector3(n[0],n[2],-n[1]);
          const ray=new THREE.Ray(origin.clone().addScaledVector(direction,.5*FT),direction.clone().negate());
          const hit=pieceRayHit(ray,dragPieceMeshes(g,null,h.piece),null,h.piece,g.source);
          if(hit&&hit.distance<=FT)operation.host=hostedAt(g.source,h,worldToPlan(null,hit.point,g.source));
        }
      }
      if(operation?.op==='move_hosted' && operation.host?.piece && r.building) {
        const h=operation.host,f=pieceFrame(r.building,h.piece),n=pieceVector(f,h.normal);
        function hostPointFor(host) {const v=pieceVector(f,host.at);return f.origin.map((x,i)=>x+v[i]);}
        const at=hostPointFor(h),origin=planToWorld(r.building,at,g.source);
        const normal=pieceVector({yaw_deg:r.building.rotation || 0},n),direction=new THREE.Vector3(normal[0],normal[2],-normal[1]);
        const ray=new THREE.Ray(origin.clone().addScaledVector(direction,.5*FT),direction.clone().negate());
        const hit=pieceRayHit(ray,dragPieceMeshes(g,r.building.id,h.piece),r.building.id,h.piece);
        if(hit && hit.distance<=FT)operation.host=hostedAt(r.building,h,worldToPlan(r.building,hit.point,g.source),0);
      }
    } catch (error) {
      g.changed = false;
      g.operation = null;
      const status = document.getElementById('editor-status');
      if (status) status.textContent = error.message;
      typed.show(valueKind, live, [event.clientX, event.clientY]);
      lastFrameMs = Math.max(0.001, performance.now() - started);
      return;
    }

    g.operation = operation;
    g.changed = !!operation;
    typed.show(valueKind, live, [event.clientX, event.clientY]);
    preview = operation ? (applyLocal(g.source, operation)?.plan || g.source) : g.source;
    previewPiece(g, preview);
    onPreview?.(preview);
    draw();
    lastFrameMs = Math.max(0.001, performance.now() - started);
  }

  async function finish(cancel = false, exact) {
    const g = gesture;
    if (!g) return;
    if (!cancel && Number.isFinite(exact)) update(g.event, { free: true, typed: exact });
    gesture = null;
    preview = null;
    typed.hide();
    updateGuide(null);
    updateArc(null, 0, 0);
    view.previewSelectionBox?.(null);
    setOutlinePoints([]);

    let committed = false;
    try {
      if (!cancel && canEdit() && g.changed && g.operation) {
        if (g.operation.op === 'batch') {
          await applyBatch(g.operation.ops, { drag: true, local: applyLocal(getPlan(), g.operation)?.plan });
        } else {
          const useLocal = ['update_run', 'update_fireplace', 'move_site_item', 'set_bed_plants', 'update_porch_stair', 'update_porch_door', 'update_porch_fireplace', 'move_hosted', 'resize_opening'].includes(g.operation.op);
          const local = useLocal ? applyLocal(getPlan(), g.operation)?.plan : undefined;
          const save=()=>op(g.operation, { drag: true, ...(local ? { local } : {}) });
          if(g.record.kind==='run')await view.endRunDrag({commit:true,plan:local,save});
          else{if(g.record.kind==='room_fireplace')await view.previewRoomFireplace();await save();}
          if (g.record.kind === 'bed_plant' && !g.record.plant.pinned) {
            const newKey = `pin:${(g.record.bed.plants?.pins || []).length}`;
            onSelect?.({ kind: 'bed_plant', bedId: g.record.bedId, key: newKey, pieceId: bedPlantRefId(g.record.bedId, newKey) });
          }
        }
        committed = true;
      }
    } finally {
      const r = g.record;
      if (r.kind === 'opening' && r.building && r.level) {
        if (!cancel && committed) {
          view.finishOpeningPreview?.(r.building.id)?.catch?.(() => {});
        } else {
          view.rebuildLevel?.(r.building.id, r.level, getPlan(), { openings: [r.piece.id] });
        }
      } else if(['room_fireplace','run'].includes(r.kind)&&r.building&&r.level){
        if(r.kind==='run'){if(!committed)await view.endRunDrag({commit:false,restore:getPlan()});}else await view.previewRoomFireplace(getPlan());
      } else if (['porch_stair','porch_door','porch_fireplace'].includes(r.kind) && r.building && r.level) {
        if (cancel || !committed) view.rebuildLevel?.(r.building.id, r.level, getPlan(), r.kind==='porch_fireplace'?{porch_fireplaces:[r.piece.id]}:r.kind==='porch_door'?{porch_doors:[r.piece.id]}:{ porch_stairs: [r.piece.id] });
      } else if (r.kind === 'porch_post' && r.building && r.level) {
        if (cancel || !committed) view.rebuildLevel?.(r.building.id, r.level, getPlan(), { columns: [r.piece.id] });
      } else if (['item', 'anchor'].includes(r.kind) && r.building && r.list && r.level) {
        view.rebuildLevel?.(r.building.id, r.level, getPlan(), { [r.list]: [r.piece.id] });
      }
      onPreview?.(getPlan());
      draw();
    }
  }

  function dispose() {
    finish(true);
    clear();
    if (root) {
      const seenGeo = new Set(), seenMat = new Set();
      for (const group of [root, pickerRoot]) {
        group?.traverse(o => {
          if (o.geometry && !seenGeo.has(o.geometry)) { seenGeo.add(o.geometry); o.geometry.dispose(); }
          if (o.material && !seenMat.has(o.material)) { seenMat.add(o.material); o.material.dispose(); }
        });
      }
      root = null;
      pickerRoot = null;
      warmGroup = null;
      items = null;
      guideMesh = null;
      arcMesh = null;
      arcPositions = null;
      pickerMat = null;
    }
  }

  function attachedTo(id, building = null) {
    if (!id) return false;
    draw();
    return mounted && currentHandles.length > 0
      && currentHandles[0].id === id
      && (currentHandles[0].building ?? null) === (building ?? null);
  }

  // Create and warm all gizmo materials once at editor start; keep root detached until selection.
  ensureMeshes();
  warm();

  return {
    hit,
    hover,
    begin,
    update,
    finish,
    draw,
    warm,
    clear,
    dispose,
    attachedTo,
    key: typed.key,
    typedValue: typed.value,
    commit: exact => finish(false, exact),
    pointerMove: update,
    pointerUp: (event, cancel) => finish(cancel),
    handles: () => { draw(); return currentHandles.map(h => ({ ...h, at: [...h.at], centre: [...h.centre] })); },
    active: () => !!gesture,
    clearDragFrame: () => { lastFrameMs = null; },
    get lastDragFrameMs() { return lastFrameMs; },
    space: () => currentSpace(),
    setSpace(next) {
      spaceMode = next === 'local' ? 'local' : 'world';
      draw();
      return spaceMode;
    },
    get root() { return mounted ? root : null; },
  };
}
