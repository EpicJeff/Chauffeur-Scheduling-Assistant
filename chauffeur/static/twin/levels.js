import { createArrowOcclusion } from './arrow_occlusion.js';
import * as THREE from 'three';
import { floorOutline } from './viewing.js';
import { roomFloor } from './twin_floors.js';
import { eyePoint, roomLinks, yardLinks } from './room_links.js';
import { groundAt, buildingGround } from './twin_ground.js';
import { twinGlassStrong, twinText, twinBorder } from './palette.js';

// Viewer navigation's tuning surface. Distances and heights are in lot feet;
// zoom ratios are relative to the level's fitted camera distance.
export const LEVEL_TUNING = Object.freeze({
  easeMs: 400, orbitPolarMin: Math.PI * .22, orbitPolarCeiling: Math.PI * .95,
  orbitPolarDefault: Math.PI * .36, orbitYawDefault: -Math.PI * .28,
  eyeFeet: 5.33, tiltMaxDeg: 70,
  zoom: Object.freeze({house: [.85, 1.15], building: [.85, 1.15], floor: [.9, 1.1], room: [.8, 1.2]}),
  zoomCommit: .18, zoomHardMin: .45, zoomHardMax: 1.8, wheelEndMs: 160,
  tapSlopPx: 6,
  fpFovDefault: 60, fpFovMin: 30, fpFovMax: 75, fpPitchMaxDeg: 85, fpNear: .05, fpEnterMs: 600,
  glideMinMs: 600, glideMaxMs: 900, glideFullFeet: 30, arrowFeet: 3, arrowDropDeg: 15, arrowPx: 52,
  framePadding: 1.35, yardFramePadding: 1.1, minSpanFeet: 3, iconPx: 52, iconGapPx: 72, iconOffsetFeet: 7,
  topOffsetFeet: .001,
  topPolarMax: .0001,
});
const FT = .3048;
// All inputs share a unit (the viewer supplies metres).
export function orbitGroundPolar(targetY, distance, groundY, eyeY) {
  const height = groundY + eyeY - targetY;
  const cosine = distance > 0 ? height / distance : height >= 0 ? 1 : -1;
  return Math.min(LEVEL_TUNING.orbitPolarCeiling, Math.acos(Math.max(-1, Math.min(1, cosine))));
}
const transform = (b, [x, y]) => {
  const a = (b.rotation || 0) * Math.PI / 180;
  return [Math.cos(a) * x - Math.sin(a) * y + (b.position?.[0] || 0),
    Math.sin(a) * x + Math.cos(a) * y + (b.position?.[1] || 0)];
};
export function centroid(poly) {
  let area = 0, x = 0, y = 0;
  for (let i = 0; i < poly.length; i++) {
    const p = poly[i], q = poly[(i + 1) % poly.length], cross = p[0] * q[1] - q[0] * p[1];
    area += cross; x += (p[0] + q[0]) * cross; y += (p[1] + q[1]) * cross;
  }
  return Math.abs(area) > 1e-8 ? [x / (3 * area), y / (3 * area)]
    : [0, 1].map(i => poly.reduce((sum, p) => sum + p[i], 0) / Math.max(1, poly.length));
}
export function deviceAtLevel(state, row) {
  // Outside rooms behave like inside ones: their devices show once that room is focused (user,
  // 2026-11-14: "hiding until you focus that area"); the room's own icon stands for them before.
  if (row.yard) return row.look === 'attention' && state.level === 'house' || state.level === 'room' && state.building == null && row.room === state.room;
  if (row.fire_pit) return state.level === 'house';
  return row.look === 'attention' || state.level === 'room' && row.building === state.building && row.room === state.room;
}

// The 2b ease, shared by level transitions and marker clumps. OrbitControls is
// still the sole interaction controller. It resumes after the blended pose lands.
export function animateCamera(view, target, distance, zoom = undefined, done = () => {}, direction = null) {
  const replacedZoom = view.cancelCameraMotion?.(true);
  const camera = view.camera, controls = view.controls, from = camera.position.clone(), start = controls.target.clone();
  // A replacement keeps the current pose, but inherits the pending zoom's
  // destination (not an fp exit's temporary projection compensation).
  zoom ??= replacedZoom ?? camera.zoom;
  const startZoom = camera.zoom, axis = direction || from.clone().sub(start).normalize();
  const to = target.clone().addScaledVector(axis, distance), started = performance.now();
  let active = true;
  const cancel = (replaced = false) => {
    if (!active) return;
    active = false; view.cameraTransition = false;
    if (view.cancelCameraMotion === cancel) view.cancelCameraMotion = null;
    if (!replaced && startZoom !== zoom) { camera.zoom = zoom; camera.updateProjectionMatrix(); }
    return zoom;
  };
  view.cancelCameraMotion = cancel; view.cameraTransition = true;
  const step = () => {
    if (!active) return;
    const t = Math.min(1, (performance.now() - started) / LEVEL_TUNING.easeMs), ease = t * t * (3 - 2 * t);
    camera.position.lerpVectors(from, to, ease); controls.target.lerpVectors(start, target, ease);
    camera.zoom = startZoom + (zoom - startZoom) * ease; camera.updateProjectionMatrix(); camera.lookAt(controls.target);
    // The twin's animation loop draws this pose; rendering here too drew every
    // transition frame twice (owner trace 2026-11-20). Render only without a loop.
    if (!view.looping) view.render();
    if (t < 1) requestAnimationFrame(step);
    else {
      active = false; view.cameraTransition = false;
      if (view.cancelCameraMotion === cancel) view.cancelCameraMotion = null;
      controls.update?.(); done();
    }
  };
  requestAnimationFrame(step);
  return cancel;
}

export function createLevels(view, {visibility, host = view.renderer3.domElement.parentElement} = {}) {
  const canvas = view.renderer3.domElement, controls = view.controls, events = new AbortController();
  const root = new THREE.Group(), targets = document.createElement('div'), chip = document.createElement('nav');
  root.name = 'level-targets'; targets.className = 'twin-level-targets'; chip.id = 'twin-path'; chip.setAttribute('aria-label', 'House path');
  host.append(targets, chip); view.scene.add(root);
  const textures = new Map(), icons = [], pointers = new Map();
  let state = {level: 'house', building: null, floor: null, room: null}, distance = 1, wheelTimer = null, pinch = false, gestureState = null, center = null;
  let tilt = 0, yaw = 0, pitch = 0, fpMotion = false, pinchStart = null, fpZoomPast = false;
  const orbitProjection = {fov: view.camera.fov, near: view.camera.near};
  const arrows = [], forward = new THREE.Vector3(), lookEuler = new THREE.Euler(0, 0, 0, 'YXZ');
  const projected = new THREE.Vector3(), projectedDir = new THREE.Vector3(), rayDirection = new THREE.Vector3();
  const arrowRay = new THREE.Raycaster(), lastArrowPosition = new THREE.Vector3();
  let arrowPoseDirty = true, arrowWorkPending = false;
  const isOccluded = createArrowOcclusion();
  const dirtyArrows = () => { arrowPoseDirty = true; };
  for (const name of ['twinrebuilt', 'twinyardrebuilt', 'twinlevelrebuilt', 'twinviewchange'])
    host.addEventListener(name, dirtyArrows, {signal:events.signal});
  view.scene.addEventListener('twinfixturemodelsrebuilt', dirtyArrows);
  view.scene.addEventListener('twinocclusionchange', dirtyArrows);
  const watched = new Set();
  const watchScene = object => object.traverse(node => {
    if (watched.has(node)) return;
    watched.add(node); node.addEventListener('childadded', sceneAdded); node.addEventListener('childremoved', sceneRemoved);
  });
  function sceneAdded(event) { dirtyArrows(); watchScene(event.child); }
  function sceneRemoved(event) {
    dirtyArrows(); event.child.traverse(node => {
      node.removeEventListener('childadded', sceneAdded); node.removeEventListener('childremoved', sceneRemoved); watched.delete(node);
    });
  }
  watchScene(view.scene);
  const offset = new THREE.Vector3(), spherical = new THREE.Spherical();
  let orbit = new THREE.Vector3(Math.sin(LEVEL_TUNING.orbitYawDefault) * Math.sin(LEVEL_TUNING.orbitPolarDefault),
    Math.cos(LEVEL_TUNING.orbitPolarDefault), Math.cos(LEVEL_TUNING.orbitYawDefault) * Math.sin(LEVEL_TUNING.orbitPolarDefault));
  const buildings = () => view.plan.buildings || [];
  const yardRooms = () => view.plan.site?.yard_rooms || [];
  const yardRoom = () => state.building == null && state.room != null ? yardRooms().find(r => r.id === state.room) : null;
  const building = () => buildings().find(b => b.id === state.building);
  const floors = b => [...(b?.levels || [])].sort((a, b) => a.elevation - b.elevation);
  function normalize(next, idle = false) {
    const yard = next.building == null && next.room != null ? yardRooms().find(r => r.id === next.room) : null;
    if (yard) return {level: 'room', building: null, floor: null, room: yard.id};
    let b = buildings().find(b => b.id === next.building), f = b?.levels.find(l => l.id === next.floor);
    if (next.building != null && !b) return null;
    const r = next.room != null ? b?.rooms?.find(r => r.id === next.room) : null;
    if (r) f = b.levels.find(l => l.id === r.level);
    if (next.room != null && !r || next.floor != null && !f) return null;
    let level = next.level || (r ? 'room' : f ? 'floor' : b ? 'building' : 'house');
    if (!['house', 'building', 'floor', 'room'].includes(level)) return null;
    if (!idle && level === 'house' && buildings().length === 1 && !yardRooms().length) { b = buildings()[0]; level = 'building'; }
    if (!idle && level === 'building' && b?.levels.length === 1) { level = 'floor'; f = b.levels[0]; }
    if (level !== 'house' && !b || ['floor', 'room'].includes(level) && !f || level === 'room' && !r) return null;
    return {level, building: level === 'house' ? null : b.id, floor: ['floor', 'room'].includes(level) ? f.id : null, room: level === 'room' ? r.id : null};
  }
  const base = b => groundAt(view.plan, ...(b.position || [0, 0])) + (b.base || 0);
  function heights(b) {
    const box = new THREE.Box3();
    for (const group of [...Object.values(view.groups?.levels || {}), ...(view.groups?.roof?.children || [])])
      if (group.userData.buildingId === b.id) box.union(new THREE.Box3().setFromObject(group));
    return box.isEmpty() ? [base(b), base(b) + Math.max(0, ...b.levels.map(l => l.elevation + (l.ceiling || 8)))] : [box.min.y / FT, box.max.y / FT];
  }
  function framing() {
    const b = building(), f = b?.levels.find(l => l.id === state.floor), yard = yardRoom(), r = yard || b?.rooms?.find(r => r.id === state.room);
    const list = b ? [b] : buildings();
    const points = r ? yard ? r.polygon : r.polygon.map(p => transform(b, p))
      : [...list.flatMap(b => (f ? [f] : b.levels).flatMap(l => floorOutline(b, l))), ...(state.level === 'house' ? yardRooms().flatMap(r => r.polygon) : [])];
    const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
    const x0 = Math.min(...xs, ...(points.length ? [] : [0])), x1 = Math.max(...xs, ...(points.length ? [] : [20]));
    const y0 = Math.min(...ys, ...(points.length ? [] : [0])), y1 = Math.max(...ys, ...(points.length ? [] : [20]));
    // An outside room orbits (nothing to cut through outdoors); inside rooms and floors look down.
    const top = ['floor', 'room'].includes(state.level) && !yard;
    const ranges = top || yard ? [] : list.map(heights), low = ranges.length ? Math.min(...ranges.map(r => r[0])) : 0,
      high = ranges.length ? Math.max(...ranges.map(r => r[1])) : 0;
    const height = yard ? groundAt(view.plan, ...centroid(yard.polygon)) : top ? base(b) + f.elevation : (low + high) / 2;
    // At House, orbit the centroid of building centroids, rather than a lot or an outlier's bbox centre.
    const centres = list.map(b => centroid(floorOutline(b, floors(b)[0] || {})));
    const at = yard ? centroid(yard.polygon) : state.level === 'house' && centres.length ? [0, 1].map(i => centres.reduce((sum, p) => sum + p[i], 0) / centres.length) : [(x0 + x1) / 2, (y0 + y1) / 2];
    const span = Math.max(LEVEL_TUNING.minSpanFeet, 2 * Math.max(at[0] - x0, x1 - at[0]) / (view.camera.aspect || 1),
      2 * Math.max(at[1] - y0, y1 - at[1]), top ? 0 : high - low);
    const target = new THREE.Vector3(at[0] * FT, height * FT, -at[1] * FT);
    if (yard && !top && view.camera.isPerspectiveCamera) {
      // Orbit framing for an outside room: fit its corners in camera space along the orbit
      // direction, so the foreshortened ground still fills the screen.
      const inverse = new THREE.Quaternion().setFromRotationMatrix(
        new THREE.Matrix4().lookAt(orbit, new THREE.Vector3(), view.camera.up)).invert();
      const tan = Math.tan(view.camera.fov * Math.PI / 360) / (view.camera.zoom || 1), aspect = view.camera.aspect || 1;
      const padding = LEVEL_TUNING.yardFramePadding;
      const distance = Math.max(...yard.polygon.map(p => {
        const q = new THREE.Vector3(p[0] * FT, height * FT, -p[1] * FT).sub(target).applyQuaternion(inverse);
        return q.z + Math.max(view.camera.near * 2, Math.abs(q.x) * padding / (tan * aspect), Math.abs(q.y) * padding / tan);
      }));
      return {target, distance, top};
    }
    return {target,
      distance: span * FT * LEVEL_TUNING.framePadding / (2 * Math.tan(view.camera.fov * Math.PI / 360)), top};
  }
  const firstPerson = () => state.level === 'room' && state.building != null;
  const orbitMode = () => !['floor', 'room'].includes(state.level) || !!yardRoom();
  function groundLimit() {
    if (!orbitMode()) return;
    const camera = view.camera, position = camera.position;
    const eye = (groundAt(view.plan, position.x / FT, -position.z / FT) + LEVEL_TUNING.eyeFeet) * FT;
    // A zoom or a move onto higher terrain can invalidate the previous polar
    // limit. Lift at the same x/z, so the ground probe remains exact on slopes.
    const ceilingY = controls.target.y + Math.hypot(position.x - controls.target.x, position.z - controls.target.z)
      / Math.tan(LEVEL_TUNING.orbitPolarCeiling);
    const minY = Math.max(eye, ceilingY);
    if (position.y < minY) { position.y = minY; camera.lookAt(controls.target); }
    controls.maxPolarAngle = orbitGroundPolar(controls.target.y, position.distanceTo(controls.target),
      eye - LEVEL_TUNING.eyeFeet * FT, LEVEL_TUNING.eyeFeet * FT);
  }
  function setTilt(rad) {
    tilt = orbitMode() ? Math.max(0, Math.min(LEVEL_TUNING.tiltMaxDeg * Math.PI / 180, rad)) : 0;
    draw();
  }
  function configure() {
    const fp = firstPerson(), top = !orbitMode();
    if (fp) {
      controls.enablePan = controls.enableRotate = controls.enableZoom = false;
      controls.minDistance = 0; controls.maxDistance = Infinity;
      controls.minPolarAngle = 0; controls.maxPolarAngle = Math.PI;
      return;
    }
    controls.enablePan = false; controls.enableRotate = !top; controls.enableZoom = true;
    controls.minPolarAngle = top ? 0 : LEVEL_TUNING.orbitPolarMin;
    if (top) controls.maxPolarAngle = LEVEL_TUNING.topPolarMax;
    else groundLimit();
    controls.minDistance = distance * LEVEL_TUNING.zoomHardMin; controls.maxDistance = distance * LEVEL_TUNING.zoomHardMax;
  }
  function path() {
    const b = building(), f = b?.levels.find(l => l.id === state.floor), r = yardRoom() || b?.rooms?.find(r => r.id === state.room);
    return [ ...(buildings().length !== 1 || yardRooms().length ? [{text: 'House', state: {level: 'house'}}] : []),
      ...(b ? [{text: b.name || b.id, state: {building: b.id}}] : []),
      ...(f ? [{text: f.name || f.id, state: {building: b.id, floor: f.id}}] : []),
      ...(r ? [{text: r.name || r.id, state: {building: b?.id || null, room: r.id}}] : [])];
  }
  function syncPath() {
    chip.replaceChildren();
    const parts = path();
    parts.forEach((part, i) => {
      if (i) { const sep = document.createElement('span'); sep.textContent = ' › '; sep.setAttribute('aria-hidden', 'true'); chip.append(sep); }
      const button = document.createElement('button'); button.type = 'button'; button.textContent = part.text;
      button.dataset.pathLevel = part.state.room ? 'room' : part.state.floor ? 'floor' : part.state.building ? 'building' : 'house';
      if (i === parts.length - 1) button.setAttribute('aria-current', 'location');
      button.addEventListener('click', () => go(part.state)); chip.append(button);
    });
  }
  function syncLook() {
    lookEuler.set(pitch, yaw, 0, 'YXZ'); view.camera.quaternion.setFromEuler(lookEuler);
    syncTarget();
  }
  function syncTarget() {
    forward.set(0, 0, -1).applyQuaternion(view.camera.quaternion);
    controls.target.copy(view.camera.position).add(forward);
  }
  function readLook(clamp = false) {
    lookEuler.setFromQuaternion(view.camera.quaternion, 'YXZ'); yaw = lookEuler.y;
    const max = LEVEL_TUNING.fpPitchMaxDeg * Math.PI / 180;
    pitch = clamp ? Math.max(-max, Math.min(max, lookEuler.x)) : lookEuler.x;
  }
  const roomHeight = (b, r) => (b.base || 0) + buildingGround(view.plan, b)
    + roomFloor(b.levels.find(l => l.id === r.level), r);
  function eyePose(face) {
    const b = building(), r = b.rooms.find(r => r.id === state.room), eye = transform(b, eyePoint(r.polygon));
    const far = r.polygon.map(p => transform(b, p)).sort((a, b) =>
      Math.hypot(b[0] - eye[0], b[1] - eye[1]) - Math.hypot(a[0] - eye[0], a[1] - eye[1]))[0];
    const dir = face || [far[0] - eye[0], far[1] - eye[1]];
    return {position: new THREE.Vector3(eye[0] * FT, (roomHeight(b, r) + LEVEL_TUNING.eyeFeet) * FT, -eye[1] * FT),
      yaw: Math.atan2(-dir[0], dir[1])};
  }
  // Both first-person motions own the same cancellation slot as animateCamera.
  // Clear it before finishing. A replacing go() skips an arrow's destination
  // commit and an entry's landing; ordinary input cancellation still lands.
  function motion(ms, step, finish) {
    const start = performance.now(); let active = true;
    fpMotion = true; view.cameraTransition = true;
    const end = (cancelled, replaced = false) => {
      if (!active) return;
      active = false; fpMotion = false; view.cameraTransition = false;
      if (view.cancelCameraMotion === cancel) view.cancelCameraMotion = null;
      return finish(cancelled, replaced);
    };
    const cancel = (replaced = false) => end(true, replaced); view.cancelCameraMotion = cancel;
    const frame = () => {
      if (!active) return;
      const t = Math.min(1, (performance.now() - start) / ms);
      step(t * t * (3 - 2 * t));
      const rendered = t === 1 && end(false);
      if (t < 1) requestAnimationFrame(frame);
      if (!view.looping && !rendered) view.render();
    };
    requestAnimationFrame(frame);
  }
  function enterFP(face, immediate, targetFov = LEVEL_TUNING.fpFovDefault) {
    const camera = view.camera, pose = eyePose(face);
    if (camera.zoom !== 1) camera.fov = 2 * Math.atan(Math.tan(camera.fov * Math.PI / 360) / camera.zoom) * 180 / Math.PI;
    camera.zoom = 1; camera.updateProjectionMatrix();
    const land = () => {
      camera.position.copy(pose.position); camera.fov = targetFov; camera.near = LEVEL_TUNING.fpNear;
      camera.updateProjectionMatrix(); syncLook();
    };
    if (immediate) { view.cameraTransition = false; yaw = pose.yaw; pitch = 0; land(); return; }
    const from = camera.position.clone(), q = camera.quaternion.clone(), fov = camera.fov;
    const to = new THREE.Quaternion().setFromEuler(new THREE.Euler(0, pose.yaw, 0, 'YXZ'));
    motion(LEVEL_TUNING.fpEnterMs, t => {
      camera.position.lerpVectors(from, pose.position, t); camera.quaternion.slerpQuaternions(q, to, t);
      camera.fov = fov + (targetFov - fov) * t; camera.updateProjectionMatrix();
      // Slerp can introduce roll between two lookAt poses. Keep the viewer level.
      readLook(); syncLook();
    }, (cancelled, replaced) => {
      if (replaced) return;
      if (cancelled) readLook(true); else { yaw = pose.yaw; pitch = 0; }
      land();
    });
  }
  function go(next, {immediate = false, idle = false, face = null, fov = LEVEL_TUNING.fpFovDefault, keepCard = false} = {}) {
    const resolved = normalize(next, idle); if (!resolved) return false;
    tilt = 0;
    clearTimeout(wheelTimer); view.cancelCameraMotion?.(true); fpZoomPast = false;
    const fromFov = view.camera.fov, fromFP = firstPerson();
    const offOrbit = fromFP || view.camera.fov !== orbitProjection.fov || view.camera.near !== orbitProjection.near;
    // Framing must see the original orbit projection, including room -> yard.
    if (offOrbit) {
      view.camera.fov = orbitProjection.fov; view.camera.near = orbitProjection.near; view.camera.updateProjectionMatrix();
    }
    if ((state.level === 'house' || state.level === 'building') && view.camera.position.distanceTo(controls.target) > .01)
      orbit.copy(view.camera.position).sub(controls.target).normalize();
    state = resolved; if (!keepCard) view.live?.closeRoom();
    if (firstPerson()) {
      configure(); visibility('ext'); view.state.camera = 'orbit'; syncPath();
      view.camera.fov = fromFov; enterFP(face, immediate, fov);
    } else {
      const frame = framing(); distance = frame.distance;
      if (offOrbit && !immediate) {
        view.camera.zoom = Math.tan(orbitProjection.fov * Math.PI / 360) / Math.tan(fromFov * Math.PI / 360);
        view.camera.updateProjectionMatrix();
      }
      configure(); visibility(frame.top && state.building != null ? `${state.building}:${state.floor}` : 'ext');
      view.state.camera = frame.top ? 'top' : 'orbit'; syncPath();
      const axis = frame.top ? new THREE.Vector3(0, 1, LEVEL_TUNING.topOffsetFeet / (distance / FT)).normalize() : orbit;
      if (immediate) {
        controls.target.copy(frame.target); view.camera.position.copy(frame.target).addScaledVector(axis, distance); view.camera.zoom = 1;
        groundLimit(); view.camera.updateProjectionMatrix(); controls.update();
      } else animateCamera(view, frame.target, distance, 1, () => { configure(); view.render(); }, axis);
    }
    rebuildArrows();
    host.dispatchEvent(new CustomEvent('twinlevelchange', {detail: snapshot()}));
    if (yardRoom() && !keepCard) view.live?.openRoom(null, state.room);
    if (immediate) view.render();
    return true;
  }
  function down(point = center) {
    if (state.level === 'house') {
      const rect = canvas.getBoundingClientRect(), at = point || [rect.left + rect.width / 2, rect.top + rect.height / 2];
      const nearest = icons.filter(i => !i.f).map(icon => { const p = icon.sprite.position.clone().project(view.camera);
        return {icon, d: Math.hypot(rect.left + (p.x + 1) * rect.width / 2 - at[0], rect.top + (1 - p.y) * rect.height / 2 - at[1])};
      }).sort((a, b) => a.d - b.d)[0];
      return nearest ? go(nearest.icon.r ? {room: nearest.icon.r} : {building: nearest.icon.b}) : false;
    }
    if (state.level === 'building') return go({building: state.building, floor: floors(building())[0]?.id});
    if (state.level === 'floor') {
      const rect = canvas.getBoundingClientRect(), at = point || [rect.left + rect.width / 2, rect.top + rect.height / 2];
      const pick = view.pick(...at, {skip: ['planting']});
      if (pick?.kind === 'room' && pick.building === state.building) return go({building: state.building, room: pick.id});
      const local = view.floorAt(...at, `${state.building}:${state.floor}`);
      const room = building()?.rooms?.find(r => r.level === state.floor && local && inside(r.polygon, local));
      return room ? go({building: state.building, room: room.id}) : false;
    }
    return false;
  }
  function up() {
    if (yardRoom()) return go({level: 'house'});
    if (!yardRooms().length && buildings().length === 1 && (state.level === 'building' || state.level === 'floor' && building()?.levels.length === 1)) return false;
    if (state.level === 'room') return go({building: state.building, floor: state.floor});
    if (state.level === 'floor') return building()?.levels.length === 1 ? go({level: 'house'}) : go({building: state.building});
    if (state.level === 'building') return go({level: 'house'});
    return false;
  }
  function zoomEnd(ratio = view.camera.position.distanceTo(controls.target) / distance, point = center) {
    if (firstPerson()) {
      const past = fpZoomPast || view.camera.fov > LEVEL_TUNING.fpFovMax * (1 + LEVEL_TUNING.zoomCommit); fpZoomPast = false;
      if (past && up()) return 'up';
      view.camera.fov = Math.max(LEVEL_TUNING.fpFovMin, Math.min(LEVEL_TUNING.fpFovMax, view.camera.fov));
      view.camera.updateProjectionMatrix(); view.render(); return 'stay';
    }
    groundLimit();
    const [min, max] = LEVEL_TUNING.zoom[state.level];
    if (ratio < min * (1 - LEVEL_TUNING.zoomCommit) && down(point)) return 'down';
    if (ratio > max * (1 + LEVEL_TUNING.zoomCommit) && up()) return 'up';
    if (ratio < min || ratio > max) {
      const axis = view.camera.position.clone().sub(controls.target).normalize();
      animateCamera(view, controls.target.clone(), distance * Math.max(min, Math.min(max, ratio)), view.camera.zoom, () => {}, axis);
      return 'spring';
    }
    return 'stay';
  }
  function framingBuilding(b) {
    const at = centroid(floorOutline(b, floors(b)[0] || {}));
    return new THREE.Vector3(at[0] * FT, base(b) * FT, -at[1] * FT);
  }
  function texture(kind) {
    if (textures.has(kind)) return textures.get(kind);
    const c = document.createElement('canvas'); c.width = c.height = 96;
    const ctx = c.getContext('2d'); ctx.fillStyle = twinGlassStrong; ctx.strokeStyle = twinBorder; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(48, 48, 44, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    ctx.strokeStyle = twinText; ctx.lineWidth = 4; ctx.beginPath();
    const points = kind === 'arrow' ? [[27,58],[48,37],[69,58]] : kind === 'building' ? [[22,44],[48,23],[74,44],[74,73],[22,73],[22,44]] : [[22,46],[48,30],[74,46],[48,62],[22,46]];
    points.forEach(([x,y], i) => i ? ctx.lineTo(x,y) : ctx.moveTo(x,y)); ctx.stroke();
    if (kind === 'floor') {ctx.beginPath();ctx.moveTo(22,57);ctx.lineTo(48,73);ctx.lineTo(74,57);ctx.stroke();}
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; textures.set(kind, t); return t;
  }
  for (const b of buildings()) for (const f of [null, ...floors(b)]) {
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({fog: false, map: texture(f ? 'floor' : 'building'), depthTest: false, depthWrite: false, toneMapped: false}));
    sprite.renderOrder = 21; root.add(sprite);
    const button = document.createElement('button'); button.type = 'button'; button.textContent = f?.name || f?.id || b.name || b.id;
    button.dataset.levelBuilding = b.id; if (f) button.dataset.levelFloor = f.id;
    button.setAttribute('aria-label', `Open ${button.textContent}`); button.addEventListener('click', () => go({building: b.id, ...(f ? {floor: f.id} : {})})); targets.append(button);
    const position = framingBuilding(b);
    if (f) {
      const outline = floorOutline(b, f); position.x = (Math.max(...outline.map(p => p[0]), position.x / FT) + LEVEL_TUNING.iconOffsetFeet) * FT;
      position.y = (base(b) + f.elevation + (f.ceiling || 8) / 2) * FT;
    }
    sprite.position.copy(position); icons.push({b: b.id, f: f?.id, sprite, button});
  }
  for (const room of yardRooms()) {
    const at = centroid(room.polygon), sprite = new THREE.Sprite(new THREE.SpriteMaterial({fog: false, map: texture('floor'), depthTest: false, depthWrite: false, toneMapped: false}));
    sprite.renderOrder = 21; sprite.position.set(at[0] * FT, groundAt(view.plan, ...at) * FT, -at[1] * FT); root.add(sprite);
    const button = document.createElement('button'); button.type = 'button'; button.textContent = room.name || room.id;
    button.dataset.levelRoom = room.id; button.setAttribute('aria-label', `Open ${button.textContent}`);
    button.addEventListener('click', () => go({room: room.id})); targets.append(button);
    // An open yard room draws no outline: the line floated over water and
    // paving (user, 2026-11-17). The path chip and the framing name the room.
    icons.push({r: room.id, sprite, button});
  }
  let arrowWarmup = null;
  function clearArrows() {
    arrowWarmup?.abort();
    for (const arrow of arrows) { arrow.sprite.removeFromParent(); arrow.sprite.material.dispose(); arrow.button.remove(); }
    arrows.length = 0;
  }
  function pathPoint(point, b, height, preferredRoom = null) {
    const [x, y, z] = point;
    let floor = groundAt(view.plan, x, y);
    if (z != null && b) {
      const angle = -(b.rotation || 0) * Math.PI / 180, dx = x - (b.position?.[0] || 0), dy = y - (b.position?.[1] || 0);
      const local = [dx * Math.cos(angle) - dy * Math.sin(angle), dx * Math.sin(angle) + dy * Math.cos(angle)];
      const sameFloor = r => { const l = b.levels.find(l => l.id === r.level); return l && (l.elevation ?? 0) === z; };
      const room = preferredRoom && sameFloor(preferredRoom) ? preferredRoom : b.rooms?.find(r => sameFloor(r) && inside(r.polygon, local));
      floor = (b.base || 0) + buildingGround(view.plan, b) + z + (room?.floor_offset_ft || 0);
    }
    return new THREE.Vector3(x * FT, (floor + height) * FT, -y * FT);
  }
  function followLink(link) {
    view.cancelCameraMotion?.();
    if (!arrows.some(a => a.link === link)) return false;
    if (link.kind === 'outside' && link.to.building == null) return go({room: link.to.room});
    const b = building() || buildings().find(b => b.id === link.to.building);
    const source = building()?.rooms.find(r => r.id === state.room);
    const points = link.path.map((p, i) => pathPoint(p, b, LEVEL_TUNING.eyeFeet,
      i === 1 && ['door', 'separator'].includes(link.kind) ? source : null));
    points[0] = view.camera.position.clone();
    const lengths = [], directions = []; let length = 0;
    for (let i = 1; i < points.length; i++) {
      const d = points[i].clone().sub(points[i - 1]);
      length += d.length(); lengths.push(length); directions.push(Math.atan2(-d.x, -d.z));
    }
    const last = points.length - 1, camera = view.camera, fromFP = firstPerson(), startFov = camera.fov,
      fov = fromFP ? startFov : LEVEL_TUNING.fpFovDefault;
    const lastDir = points[last].clone().sub(points[last - 1]);
    const face = [lastDir.x, -lastDir.z];
    // A yard starts in orbit; the path itself uses the same stable look target.
    readLook(); const startYaw = yaw, startPitch = pitch;
    const unwrapped = []; let previous = startYaw;
    for (const angle of directions) {
      previous += Math.atan2(Math.sin(angle - previous), Math.cos(angle - previous)); unwrapped.push(previous);
    }
    const ms = LEVEL_TUNING.glideMinMs + (LEVEL_TUNING.glideMaxMs - LEVEL_TUNING.glideMinMs)
      * Math.min(1, length / FT / LEVEL_TUNING.glideFullFeet);
    motion(ms, t => {
      const travelled = t * length; let segment = 0;
      while (segment < lengths.length - 1 && travelled > lengths[segment]) segment++;
      const start = segment ? lengths[segment - 1] : 0, span = lengths[segment] - start;
      const part = span ? (travelled - start) / span : 1;
      camera.position.lerpVectors(points[segment], points[segment + 1], part);
      if (!fromFP) { camera.fov = startFov + (fov - startFov) * t; camera.updateProjectionMatrix(); }
      yaw = (segment ? unwrapped[segment - 1] : startYaw) * (1 - part) + unwrapped[segment] * part;
      pitch = startPitch * (1 - t); syncLook();
    }, (_cancelled, replaced) => {
      if (replaced) return;
      return go(link.to, {immediate: true, face, fov});
    });
    return true;
  }
  function rebuildArrows() {
    clearArrows(); arrowPoseDirty = true;
    const links = firstPerson() ? roomLinks(view.plan, state.building, state.room) : yardRoom() ? yardLinks(view.plan, state.room) : [];
    const b = building(), room = b?.rooms.find(r => r.id === state.room), eye = room && transform(b, eyePoint(room.polygon));
    const drop = LEVEL_TUNING.eyeFeet - LEVEL_TUNING.arrowFeet, slope = Math.tan(LEVEL_TUNING.arrowDropDeg * Math.PI / 180);
    for (const link of links) {
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({map: texture('arrow'), depthTest: true, depthWrite: false, fog: false, toneMapped: false}));
      sprite.renderOrder = 21;
      // The source room owns the arrow height, even if the opening straddles two floor offsets.
      // Indoors an arrow sits at most arrowDropDeg below the eye, so one near the eye point
      // stays inside the default view instead of falling under the frame.
      const feet = eye ? LEVEL_TUNING.eyeFeet - Math.min(drop, Math.hypot(link.at[0] - eye[0], link.at[1] - eye[1]) * slope)
        : LEVEL_TUNING.arrowFeet;
      const height = b ? roomHeight(b, room) : groundAt(view.plan, ...link.at);
      sprite.position.set(link.at[0] * FT, (height + feet) * FT, -link.at[1] * FT);
      if (link.kind === 'stair-down') sprite.material.rotation = Math.PI;
      root.add(sprite);
      const button = document.createElement('button'); button.type = 'button'; button.textContent = link.label;
      button.dataset.levelLink = link.to.room;
      const verb = link.kind === 'stair-up' ? 'Up to' : link.kind === 'stair-down' ? 'Down to' : link.kind === 'outside' ? 'Out to' : 'Go to';
      button.setAttribute('aria-label', `${verb} ${link.label}`); button.hidden = true;
      button.addEventListener('click', () => followLink(link)); targets.append(button);
      arrows.push({link, sprite, button, occluded: false});
    }
    if (view.warmViewerObjects && arrows.length) {
      arrowWarmup = new AbortController();
      const batch = arrows.slice();
      view.warmViewerObjects(batch.map(arrow => arrow.sprite), {
        signal:AbortSignal.any([events.signal, arrowWarmup.signal]),
      }).then(ready => {
        if (ready) { batch.forEach(arrow => { arrow.ready = true; }); view.render(); }
      }).catch(() => {});
    }
  }
  const occluders = [], collectOccluder = o => { if (o.isMesh) occluders.push(o); };
  function drawArrows(rect) {
    const camera = view.camera;
    const eyeMoved = !lastArrowPosition.equals(camera.position);
    const moved = arrowPoseDirty || eyeMoved;
    const moving = fpMotion || view.cameraTransition || !lastArrowPosition.equals(camera.position);
    if (moved) {
      for (const arrow of arrows) {
        arrow.needsTest = true;
        if (eyeMoved) arrow.tested = false;
      }
      arrowPoseDirty = false;
    }
    lastArrowPosition.copy(camera.position);
    // One pass a frame, never an extra draw: a second draw of the same frame sees
    // a still eye while a person walks. The animation loop queues its next frame
    // after this callback, so the flag is clear before that frame is drawn.
    const open = !arrowWorkPending;
    if (open && (moving || arrows.some(a => a.needsTest || !a.tested))) {
      arrowWorkPending = true; requestAnimationFrame(() => { arrowWorkPending = false; });
    }
    if (open && !moving && arrows.some(a => a.needsTest || !a.tested)) {
      const started = performance.now();
      occluders.length = 0;
      for (const group of Object.values(view.groups?.levels || {})) group.traverseVisible(collectOccluder);
      view.groups?.roof?.traverseVisible(collectOccluder);
      const pending = arrows.filter(a => a.needsTest || !a.tested).sort((a,b) =>
        a.sprite.position.distanceToSquared(camera.position) - b.sprite.position.distanceToSquared(camera.position));
      for (const arrow of pending) {
        rayDirection.copy(arrow.sprite.position).sub(camera.position);
        const distance = rayDirection.length(); arrowRay.set(camera.position, rayDirection.normalize());
        arrowRay.far = Math.max(0, distance - .5 * FT);
        arrow.occluded = isOccluded(arrowRay, occluders); arrow.tested = true; arrow.needsTest = false;
        if (performance.now() - started >= 2) break;
      }
    }
    for (const arrow of arrows) {
      const {sprite, button, link, ready} = arrow;
      projected.copy(sprite.position).project(camera);
      const visible = (!view.warmViewerObjects || ready) && !view.idle?.active() &&
        Math.abs(projected.z) <= 1 && Math.abs(projected.x) <= 1 && Math.abs(projected.y) <= 1;
      sprite.visible = visible; button.hidden = moving || !arrow.tested || !visible || arrow.occluded;
      if (!visible) continue;
      const depth = -projectedDir.copy(sprite.position).applyMatrix4(camera.matrixWorldInverse).z;
      sprite.scale.setScalar(2 * depth * Math.tan(camera.fov * Math.PI / 360) / camera.zoom / rect.height * LEVEL_TUNING.arrowPx);
      if (!link.kind.startsWith('stair-')) {
        projectedDir.copy(sprite.position); projectedDir.x += link.dir[0] * FT; projectedDir.z -= link.dir[1] * FT; projectedDir.project(camera);
        sprite.material.rotation = Math.atan2(-(projectedDir.x - projected.x) * rect.width, (projectedDir.y - projected.y) * rect.height);
      }
      button.style.left = `${rect.left + (projected.x + 1) * rect.width / 2}px`;
      button.style.top = `${rect.top + (1 - projected.y) * rect.height / 2 - LEVEL_TUNING.arrowPx / 2}px`;
    }
  }
  // Include both target kinds in initial warm-up, including a house which skips
  // straight to its sole floor. A later idle House pose introduces no program.
  let iconsReady = !view.warmViewerObjects;
  if (view.warmViewerObjects) {
    view.warmViewerObjects(icons.map(icon => icon.sprite), {signal:events.signal}).then(ready => {
      if (ready) { iconsReady = true; view.render(); }
    }).catch(() => {});
  } else view.renderer3.compileAsync?.(view.scene, view.camera).catch(() => {});
  function draw() {
    groundLimit();
    if (firstPerson() && !fpMotion) syncLook();
    if (orbitMode() && !fpMotion) {
      if (view.idle?.active()) tilt = 0;
      // OrbitControls.update() always restores lookAt, even without a change
      // event. Rebuild from that base every frame, never accumulate rotations.
      view.camera.lookAt(controls.target);
      view.camera.rotateX(tilt);
    }
    const rect = canvas.getBoundingClientRect(); view.camera.updateMatrixWorld(true);
    drawArrows(rect);
    let lastY = -Infinity;
    for (const icon of [...icons].reverse()) {
      const visible = iconsReady && !view.idle?.active() &&
        (state.level === 'house' ? !icon.f : state.level === 'building' && icon.b === state.building && !!icon.f);
      icon.sprite.visible = visible; icon.button.hidden = !visible; if (!visible) continue;
      const p = icon.sprite.position.clone().project(view.camera);
      if (Math.abs(p.z) > 1) { icon.sprite.visible = false; icon.button.hidden = true; continue; }
      const x = rect.left + (p.x + 1) * rect.width / 2, originalY = rect.top + (1 - p.y) * rect.height / 2;
      const y = icon.f ? Math.max(originalY, lastY + LEVEL_TUNING.iconGapPx) : originalY; if (icon.f) lastY = y;
      const size = 2 * icon.sprite.position.distanceTo(view.camera.position) * Math.tan(view.camera.fov * Math.PI / 360) / rect.height * LEVEL_TUNING.iconPx;
      icon.sprite.scale.setScalar(size); icon.sprite.center.set(.5, .5 + (y - originalY) / LEVEL_TUNING.iconPx);
      icon.button.style.left = `${x}px`; icon.button.style.top = `${y - LEVEL_TUNING.iconPx / 2}px`;
    }
  }
  function tap(event) {
    const rect = canvas.getBoundingClientRect(), ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2((event.clientX - rect.left) / rect.width * 2 - 1, 1 - (event.clientY - rect.top) / rect.height * 2), view.camera);
    const arrow = ray.intersectObjects(arrows.filter(a => a.sprite.visible && !a.button.hidden).map(a => a.sprite), false)[0]?.object;
    const link = arrows.find(a => a.sprite === arrow); if (link) return followLink(link.link);
    const icon = ray.intersectObjects(icons.filter(i => i.sprite.visible).map(i => i.sprite), false)[0]?.object;
    const target = icons.find(i => i.sprite === icon);
    if (target) return go(target.r ? {room: target.r} : {building: target.b, ...(target.f ? {floor: target.f} : {})});
    const pick = view.pick(event.clientX, event.clientY, {skip: ['planting']});
    if (state.level === 'house' && pick?.building) return go({building: pick.building});
    if (state.level === 'floor' && pick?.kind === 'room' && pick.building === state.building) return go({building: pick.building, room: pick.id});
    return false;
  }
  const snapshot = () => ({...state});
  canvas.addEventListener('wheel', event => {
    if (!controls.enabled) return;
    view.cancelCameraMotion?.(); center = [event.clientX, event.clientY];
    if (firstPerson()) {
      event.preventDefault(); event.stopPropagation();
      setFov(view.camera.fov * Math.exp(event.deltaY * .001));
    }
    clearTimeout(wheelTimer); wheelTimer = setTimeout(() => zoomEnd(), LEVEL_TUNING.wheelEndMs);
  }, {capture: true, passive: false, signal: events.signal});
  canvas.addEventListener('pointerdown', event => {
    if (firstPerson()) view.cancelCameraMotion?.();
    if (!controls.enabled || event.button > 0) return;
    gestureState = snapshot();
    pointers.set(event.pointerId, {x: event.clientX, y: event.clientY, startX: event.clientX, startY: event.clientY,
      rotate: event.pointerType === 'touch' || !(event.ctrlKey || event.metaKey || event.shiftKey)});
    if (pointers.size > 1) {
      pinch = true;
      const all = [...pointers.values()];
      pinchStart = {distance: Math.hypot(all[0].x - all[1].x, all[0].y - all[1].y), fov: view.camera.fov};
    }
    // Disabled rotate/zoom/pan leave OrbitControls tracking pointers without
    // moving the fp camera; marker press/hold listeners still receive down/up.
  }, {capture: true, signal: events.signal});
  function setFov(fov) {
    const max = LEVEL_TUNING.fpFovMax * (1 + LEVEL_TUNING.zoomCommit);
    fpZoomPast = fov > max;
    view.camera.fov = Math.max(LEVEL_TUNING.fpFovMin, Math.min(max, fov));
    view.camera.updateProjectionMatrix(); view.render();
  }
  const move = event => { const p = pointers.get(event.pointerId);
    if (p && firstPerson() && event.type === 'pointermove' && controls.enabled) {
      event.stopPropagation();
      if (event.pointerType === 'touch') controls._trackPointer?.(event);
      if (pointers.size === 1 && p.rotate && !pinch) {
        const rate = 2 * Math.PI / canvas.clientHeight * controls.rotateSpeed;
        yaw += (event.clientX - p.x) * rate;
        pitch = Math.max(-LEVEL_TUNING.fpPitchMaxDeg * Math.PI / 180,
          Math.min(LEVEL_TUNING.fpPitchMaxDeg * Math.PI / 180, pitch + (event.clientY - p.y) * rate));
        syncLook(); view.render();
      }
      p.x = event.clientX; p.y = event.clientY;
      if (pointers.size > 1 && pinchStart) {
        const all = [...pointers.values()], d = Math.hypot(all[0].x - all[1].x, all[0].y - all[1].y);
        setFov(pinchStart.fov * pinchStart.distance / Math.max(1, d));
      }
    }
    if (p && event.type === 'pointermove' && pointers.size === 1 && p.rotate && controls.enabled && controls.enableRotate && orbitMode()) {
      // Route single-pointer rotation before OrbitControls' document listener.
      // Keep canvas listeners (notably marker hold cancellation) running, but
      // stop bubbling so the built-in drag cannot apply the same delta again.
      event.stopPropagation(); // Document/window bubble pointermove listeners do not see orbit drags.
      // Vendored r187 normally records these in its document move listener.
      // Keep that bookkeeping current so adding a second finger starts the
      // pinch at the actual positions, without replaying this rotation.
      // Private r187 method: recheck on a three.js upgrade.
      if (event.pointerType === 'touch') controls._trackPointer?.(event);
      const rate = 2 * Math.PI / canvas.clientHeight * controls.rotateSpeed;
      const dx = (event.clientX - p.x) * rate;
      let lower = -(event.clientY - p.y) * rate;
      if (lower < 0 && tilt > 0) {
        const unwind = Math.min(tilt, -lower); tilt -= unwind; lower += unwind;
      }
      if (dx) controls.rotateLeft(dx);
      controls.update();
      groundLimit();
      spherical.setFromVector3(offset.copy(view.camera.position).sub(controls.target));
      if (lower > 0) {
        const room = Math.max(0, controls.maxPolarAngle - spherical.phi);
        const orbitPart = room <= 1e-3 ? 0 : Math.min(lower, room);
        tilt = Math.min(LEVEL_TUNING.tiltMaxDeg * Math.PI / 180, tilt + lower - orbitPart);
        lower = orbitPart;
      }
      if (lower) controls.rotateUp(-lower);
      controls.update();
    }
    if (p) {p.x = event.clientX; p.y = event.clientY;}
    if (pointers.size > 1) { const all = [...pointers.values()]; center = [all.reduce((s,p)=>s+p.x/all.length,0), all.reduce((s,p)=>s+p.y/all.length,0)]; }
  };
  const end = event => {
    const p = pointers.get(event.pointerId); if (!p) return;
    move(event); pointers.delete(event.pointerId);
    if (event.type === 'pointercancel') { if (!pointers.size) {pinch = false; zoomEnd();} return; }
    if (pointers.size) return;
    if (pinch) { pinch = false; zoomEnd(); }
    else if (gestureState?.level === state.level) {
      const dx = p.x - p.startX, dy = p.y - p.startY;
      if (!view.live && Math.hypot(dx, dy) <= LEVEL_TUNING.tapSlopPx) tap(event);
    }
  };
  canvas.addEventListener('pointermove', move, {signal: events.signal});
  for (const name of ['pointerup', 'pointercancel']) canvas.addEventListener(name, end, {capture: true, signal: events.signal});
  controls.addEventListener('start', cancelMotion);
  // Do not apply tilt in change: OrbitControls records its last quaternion
  // after dispatch, and a tilted quaternion there causes spurious changes on
  // every settled frame. draw() applies it before projection and rendering.
  controls.addEventListener('change', groundLimit);
  function cancelMotion() {view.cancelCameraMotion?.();}
  return {go, up, down, zoomEnd, tap, draw, snapshot, path, configure,
    tilt: () => tilt, setTilt,
    distance: () => distance,
    restore(saved, {keepCard = false} = {}) {
      const fov = Math.max(LEVEL_TUNING.fpFovMin, Math.min(LEVEL_TUNING.fpFovMax, saved.fov ?? LEVEL_TUNING.fpFovDefault));
      const restored = go(saved.state, {immediate: true, idle: saved.state.level === 'house', fov, keepCard});
      if (!restored) return restored;
      if (firstPerson()) { yaw = saved.yaw ?? yaw; pitch = saved.pitch ?? pitch; syncLook(); }
      distance = saved.distance; configure();
      return restored;
    },
    save: () => ({state: snapshot(), distance, ...(firstPerson() ? {yaw, pitch, fov: view.camera.fov} : {})}),
    stop() {view.cancelCameraMotion?.(true); clearTimeout(wheelTimer); events.abort(); controls.removeEventListener('start', cancelMotion);
      controls.removeEventListener('change', groundLimit);
      clearArrows();
      view.scene.removeEventListener('twinfixturemodelsrebuilt', dirtyArrows);
      view.scene.removeEventListener('twinocclusionchange', dirtyArrows);
      for (const node of watched) { node.removeEventListener('childadded', sceneAdded); node.removeEventListener('childremoved', sceneRemoved); }
      watched.clear();
      view.camera.fov = orbitProjection.fov; view.camera.near = orbitProjection.near; view.camera.zoom = 1; view.camera.updateProjectionMatrix();
      root.removeFromParent(); icons.forEach(i => i.sprite.material.dispose()); textures.forEach(t => t.dispose()); targets.remove(); chip.remove();},
  };
}
function inside(poly, [x, y]) {
  let yes = false;
  for (let i=0,j=poly.length-1;i<poly.length;j=i++) {
    const a=poly[i],b=poly[j]; if ((a[1]>y)!==(b[1]>y) && x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]) yes=!yes;
  }
  return yes;
}
