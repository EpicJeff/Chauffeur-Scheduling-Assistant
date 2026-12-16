import { markEditorOverlay } from '../view_modes.js';
import * as THREE from 'three';
import { groundAt, poolDatum, buildingGround } from '../twin_ground.js';
import { wallTopAt, wallTopSegments } from '../twin_retaining_wall.js';
import { pathOutline } from '../path_shapes.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { fixturePoint, fixtureRotation, facingNormal } from '../live/fixture_glow.js';
import { createSiteDrawing } from './site_drawing.js';
import { createPointSnap } from './point_snap.js';

const pieces = value => Array.isArray(value) ? value : value ? [value] : [];
const lerp = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
const water = kind => kind === 'pool' || kind === 'spa';
export const facingOptions = (kind, current) => kind === 'step' ? [...(current && current !== 'out' ? [[current, `${current[0].toUpperCase() + current.slice(1)} (stored)`]] : []), ['out', 'Downhill']]
  : [['down', 'Down'], ['out', kind === 'fence' ? 'Right of drawn direction' : kind === 'wall' ? 'Out (outside face)' : water(kind) ? 'Out (away from its water)' : 'Out'], ['up', 'Up'], ['in', kind === 'wall' ? 'In (inside face)' : water(kind) ? 'In (over its water)' : 'In']];

export function screenRay(ray, view, event) {
  const rect = view.renderer3.domElement.getBoundingClientRect();
  ray.setFromCamera(new THREE.Vector2((event.clientX - rect.left) / rect.width * 2 - 1, 1 - (event.clientY - rect.top) / rect.height * 2), view.camera);
  return rect;
}
export const FIXTURE_COLOR = '#9abfe5';
export function fixtureStroke(points, color = FIXTURE_COLOR) {
  const parts = [], ps = points.map(fixturePoint), radius = .06;
  for (let i = 1; i < ps.length; i++) {
    if (!ps[i].equals(ps[i-1])) parts.push(new THREE.TubeGeometry(new THREE.LineCurve3(ps[i-1], ps[i]), 1, radius, 8, false));
    if (i < ps.length - 1) parts.push(new THREE.SphereGeometry(radius, 8, 4).translate(...ps[i].toArray()));
  }
  const geometry = parts.length ? mergeGeometries(parts) : new THREE.BufferGeometry();
  for (const part of parts) part.dispose();
  return new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({fog:false, color, toneMapped:false}));
}

// Same un-offset host edges as twin_fixtures._host_edges; the resolver owns mounting offsets.
export function snapEdges(plan) {
  const edges = [], site = plan.site || {};
  const add = (kind, id, a, b, context = {}) => { if (a && b && Math.hypot(...a.map((v, i) => v - b[i])) > 1e-8) edges.push({ host: { kind, id }, a, b, ...context }); };
  for (const kind of ['retaining_wall', 'hardscape', 'fence']) {
    const list = pieces(site[{retaining_wall:'terraces', hardscape:'hardscape', fence:'fence'}[kind]]);
    for (const p of list) {
      if (list.filter(q => q.id === p.id).length !== 1) continue;
      const path = kind === 'hardscape' && p.kind === 'path';
      const ps = path ? pathOutline(p) : p.polygon || p.polyline || p.points || [], closed = path || !!p.polygon;
      for (let i = 0; i < ps.length - (closed ? 0 : 1); i++) {
        const a = ps[i], b = ps[(i + 1) % ps.length], edge = p.edges?.[i];
        if (kind === 'retaining_wall' && (edge?.edge !== 'sharp' || !edge.wall)) continue;
        const segments = kind === 'retaining_wall' && wallTopSegments(plan, p, i);
        if (segments) {
          const cap = edge.wall.cap ? (edge.wall.cap.thickness_in ?? 2) / 12 : 0;
          const profile = segments.map(pair => pair.map(q => [q[0], q[1], q[2] + cap]));
          const parent = { host: { kind, id: p.id }, a: profile[0][0], b: profile.at(-1)[1], profile };
          for (const [a, b] of profile) add(kind, p.id, a, b, { parent });
          continue;
        }
        const steppedTop = kind === 'retaining_wall' && edge.wall.top === 'stepped' ? wallTopAt(plan, p, i) : null;
        const z = (q, t) => kind === 'retaining_wall' ? (steppedTop ?? wallTopAt(plan, p, i, t)) + (edge.wall.cap ? (edge.wall.cap.thickness_in ?? 2) / 12 : 0)
          : (p.elevation ?? groundAt(plan, ...q)) + (kind === 'fence' ? p.height ?? 6 : 0);
        add(kind, p.id, [...a, z(a, 0)], [...b, z(b, 1)]);
      }
    }
  }
  const pool = site.pool;
  if (pool?.polygon?.length >= 3) {
    // Coping tops, at the heights twin_yard and pool_features build them.
    const base = poolDatum(plan, pool);
    const ring = (kind, id, ps, z) => ps.forEach((a, i) => add(kind, id, [...a, z], [...ps[(i + 1) % ps.length], z]));
    ring('pool', pool.id || 'pool:0', pool.polygon, base + ((pool.coping ?? 1) > 0 ? .45 : .3));
    const spas = (pool.features || []).filter(f => f.kind === 'spa' && f.id && f.polygon?.length >= 3);
    for (const f of spas) if (spas.filter(q => q.id === f.id).length === 1)
      ring('spa', f.id, f.polygon, base + .45 + ((f.mode ?? 'raised') === 'raised' ? (f.raise_in ?? 12) / 12 : 0));
  }
  const counts = Object.fromEntries(['wall','step'].map(kind => {
    const ids = new Map(); for (const b of plan.buildings || []) for (const p of b[kind === 'wall' ? 'walls' : 'stairs'] || []) if (!['ghost','proposal'].includes(p.state)) ids.set(p.id, (ids.get(p.id) || 0) + 1);
    return [kind, ids];
  }));
  for (const b of plan.buildings || []) {
    const lift = buildingGround(plan, b);
    const angle = (b.rotation || 0) * Math.PI / 180, pos = b.position || [0, 0];
    const world = p => [pos[0] + p[0] * Math.cos(angle) - p[1] * Math.sin(angle), pos[1] + p[0] * Math.sin(angle) + p[1] * Math.cos(angle)];
    for (const kind of ['wall', 'step']) for (const p of b[kind === 'wall' ? 'walls' : 'stairs'] || []) {
      if (['ghost', 'proposal'].includes(p.state)) continue;
      if (counts[kind].get(p.id) !== 1) continue;
      const level = b.levels?.find(l => l.id === p.level); if (!level) continue;
      const base = (b.base || 0) + level.elevation, context = { building: b.id, level: level.id, lift };
      if (kind === 'wall') {
        const ends = p.joints?.map(id => b.joints?.find(j => j.id === id)?.at) || [];
        if (ends.length === 2 && ends.every(Boolean)) add(kind, p.id, [...world(ends[0]), base + (p.height ?? level.ceiling ?? 9)], [...world(ends[1]), base + (p.height ?? level.ceiling ?? 9)], context);
      } else if (p.from && p.to && p.width > 0 && p.risers >= 1 && p.risers <= 1000 && Number.isFinite(p.rise_to)) {
        const dx = p.to[0] - p.from[0], dy = p.to[1] - p.from[1], length = Math.hypot(dx, dy); if (!length) continue;
        for (let i = 0; i < Math.floor(p.risers); i++) {
          const c = lerp(p.from, p.to, i / p.risers), z = base + (p.rise_to - level.elevation) * (i + 1) / p.risers;
          const end = sign => [...world([c[0] - sign * dy / length * p.width / 2, c[1] + sign * dx / length * p.width / 2]), z];
          add(kind, p.id, end(-1), end(1), context);
        }
      }
    }
  }
  return edges;
}

// A marked wall is picked by its rendered spans, but remains one drawable
// boundary. Preserve full-edge click/drag and include the bends in its path.
function edgePath(edge, t0 = 0, t1 = 1) {
  if (!edge.profile) return [lerp(edge.a, edge.b, t0), lerp(edge.a, edge.b, t1)];
  const axis = Math.abs(edge.b[0]-edge.a[0]) >= Math.abs(edge.b[1]-edge.a[1]) ? 0 : 1;
  const parameter = q => (q[axis]-edge.a[axis])/(edge.b[axis]-edge.a[axis]);
  const path = [], low = Math.min(t0,t1), high = Math.max(t0,t1);
  const append = point => {
    while (path.length && Math.hypot(...point.map((v,i) => v-path.at(-1)[i])) <= 1e-8) path.pop();
    path.push(point);
  };
  // Clip each one-sided rendered span, retaining both heights at a step.
  for (const [p,q] of t1 < t0 ? [...edge.profile].reverse() : edge.profile) {
    const start = parameter(p), end = parameter(q);
    const lo = Math.max(low,start), hi = Math.min(high,end);
    if (hi <= lo) continue;
    for (const t of t1 < t0 ? [hi,lo] : [lo,hi]) append(lerp(p,q,(t-start)/(end-start)));
  }
  return path;
}

export function areaOutline(f) {
  const rotation = fixtureRotation({ ...f, normal: facingNormal(f.facing) });
  return [[-1,-1],[1,-1],[1,1],[-1,1],[-1,-1]].map(([x, y]) => {
    const v = new THREE.Vector3(x * f.size_ft[0] / 2, y * f.size_ft[1] / 2, 0).applyQuaternion(rotation);
    return [f.at[0] + v.x, f.at[1] - v.z, f.at[2] + v.y];
  });
}

export function createLineFixtureTool({ view, getPlan, surface, commit, canEdit, report, host, onDone, encode = f => f, finishHost = null }) {
  const preview = markEditorOverlay(new THREE.Group()), ray = new THREE.Raycaster(), canvas = view.renderer3.domElement;
  const pointSnap = createPointSnap(view, getPlan);
  preview.userData.preview = true;
  let moveFrame = null, pendingMove = null;
  function cancelMove() { if (moveFrame !== null) cancelAnimationFrame(moveFrame); moveFrame = pendingMove = null; }
  let snapPoints = true, snapLabel = null, pointLock = null, pointAnchors = [], lockedPoints = [];
  let active = null, gesture = null, rectangle = null, selected = null, anchor = null, facing = 'down', facingChosen = false, busy = false, controls = null, facingSelect = null, finishButton = null, edgeKey = null, cachedEdges = [];
  const drawing = () => createSiteDrawing({ getPlan, commit: o => save(encode({ shape: 'line', ref: 'absolute', path: o.polyline, snap: null, anchors: pointAnchors, facing, width_in: active.fixture?.width_in ?? .5 }, {...anchor,snapped:lockedPoints.some(Boolean)})) });
  let draft = drawing();
  const node = (tag, text) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; return n; };
  const button = (text, fn) => { const n = node('button', text); n.type = 'button'; n.addEventListener('click', () => { if (canEdit() && !busy) Promise.resolve().then(fn).catch(report); }); controls.append(n); return n; };
  function clear() { for (const child of [...preview.children]) { child.geometry.dispose(); child.material.dispose(); child.removeFromParent(); } }
  function line(points, color = FIXTURE_COLOR) {
    if (points.length < 2) return;
    preview.add(markEditorOverlay(fixtureStroke(points, color)));
  }
  function graphics(hover) {
    clear();
    if (!active) return;
    if (active.kind === 'draw') {
      const points = draft.preview();
      if (pointLock && points.length > draft.current().points.length) points[points.length-1] = pointLock.at;
      line(points);
      if (pointLock) {
        const marker = new THREE.Mesh(pointLock.vertex ? new THREE.SphereGeometry(.09, 10, 6) : new THREE.BoxGeometry(.14,.14,.14), new THREE.MeshBasicMaterial({fog:false,color:pointLock.vertex ? '#ffffff' : FIXTURE_COLOR,depthTest:false,toneMapped:false}));
        marker.position.copy(fixturePoint(pointLock.at)); marker.renderOrder = 10; preview.add(markEditorOverlay(marker));
      }
    }
    else if (active.kind === 'area' && rectangle) line(areaOutline(rectangle));
    else if (active.kind === 'snap') {
      const edge = gesture?.edge || hover || selected;
      if (edge) {
        const lift = p => [p[0], p[1], p[2] + (edge.lift || 0)];
        line(edgePath(edge).map(lift), '#ffffff');
        if (gesture?.edge) line(edgePath(edge, gesture.t0, gesture.t1).map(lift));
      }
    }
  }
  function selectFacing(kind, value) {
    facingSelect.replaceChildren();
    const options = kind === 'area' ? [['down','Down'],['out','Out'],['up','Up'],['surface','Clicked face']] : facingOptions(kind);
    for (const [v, text] of options) { const option = node('option', text); option.value = v; facingSelect.append(option); }
    facing = options.some(([v]) => v === value) ? value : options[0][0]; facingSelect.value = facing;
  }
  function choose(kind) {
    cancelMove();
    draft.cancel(); gesture = rectangle = selected = anchor = pointLock = null; pointAnchors = []; lockedPoints = []; active.kind = kind; facingChosen = !!active.fixture; edgeKey = null; cachedEdges = [];
    snapLabel.hidden = kind !== 'draw';
    finishButton.hidden = kind === 'snap'; if (kind === 'snap') edges();
    if (kind === 'draw') draft.start('fence');
    selectFacing(kind === 'area' ? 'area' : null, typeof active.fixture?.facing === 'string' ? active.fixture.facing : 'down'); graphics();
  }
  function start(value) {
    stop(); draft = drawing(); active = value; controls = node('div'); controls.className = 'editor-actions'; host.append(controls);
    if (value.kind !== 'area') { button('Draw line', () => choose('draw')); button('Snap to edge', () => choose('snap')); }
    snapLabel = node('label', 'Snap points'); snapLabel.className = 'editor-material-line'; const snapInput = node('input'); snapInput.type = 'checkbox'; snapInput.checked = snapPoints; snapInput.setAttribute('aria-label', 'Snap points'); snapInput.title = 'Alt temporarily inverts snapping'; snapLabel.append(snapInput); controls.append(snapLabel);
    snapInput.addEventListener('change', () => { snapPoints = snapInput.checked; pointLock = null; graphics(); });
    finishButton = button('Finish', finish);
    finishHost?.append(finishButton);
    const label = node('label', 'Facing'); facingSelect = node('select'); facingSelect.setAttribute('aria-label', 'Facing'); label.append(facingSelect); controls.append(label);
    facingSelect.addEventListener('change', () => { if (!canEdit() || busy) return; facing = facingSelect.value; facingChosen = true; if (rectangle) { rectangle.facing = facing === 'surface' ? rectangle.surfaceNormal : facing; graphics(); } });
    choose(value.kind);
  }
  function stop() { cancelMove(); draft.cancel(); clear(); finishButton?.remove(); controls?.remove(); controls = facingSelect = finishButton = snapLabel = null; edgeKey = null; cachedEdges = []; active = gesture = rectangle = selected = anchor = pointLock = null; pointAnchors = []; lockedPoints = []; }
  async function save(fixture) {
    if (!active || !canEdit() || busy) return false;
    const current = active; busy = true;
    try { return await commit(current, {...(current.fixture?.offset_ft !== undefined ? {offset_ft:current.fixture.offset_ft} : {}),...fixture}); } finally { busy = false; }
  }
  function edges() {
    const plan = getPlan(), key = JSON.stringify([plan.buildings, plan.site?.terraces, ...(plan.site?.grade_marks?.length ? [plan.site.grade_marks] : []), plan.site?.hardscape, plan.site?.fence, plan.site?.pool]);
    if (key !== edgeKey) { cachedEdges = snapEdges(plan); edgeKey = key; }
    return cachedEdges;
  }
  function pick(event) {
    const rect = screenRay(ray, view, event);
    const near = [];
    for (const edge of edges()) {
      if (edge.building && view.groups?.levels[`${edge.building}:${edge.level}`]?.visible === false) continue;
      const a = fixturePoint(edge.a), b = fixturePoint(edge.b); a.y += (edge.lift || 0) * .3048; b.y += (edge.lift || 0) * .3048;
      const onRay = new THREE.Vector3(), onEdge = new THREE.Vector3(); ray.ray.distanceSqToSegment(a, b, onRay, onEdge);
      const screen = onEdge.clone().project(view.camera); if (screen.z < -1 || screen.z > 1) continue;
      const pixels = Math.hypot((screen.x + 1) * rect.width / 2 + rect.left - event.clientX, (1 - screen.y) * rect.height / 2 + rect.top - event.clientY);
      const depth = ray.ray.origin.distanceTo(onRay);
      if (pixels <= 12) near.push({ edge, onEdge, screen, pixels, depth });
    }
    // Nearest on screen first, so the occlusion pick runs only until one visible edge is found.
    near.sort((p, q) => Math.abs(p.pixels - q.pixels) <= .25 ? p.depth - q.depth : p.pixels - q.pixels);
    for (const { edge, onEdge, screen } of near) {
      const x = (screen.x + 1) * rect.width / 2 + rect.left, y = (1 - screen.y) * rect.height / 2 + rect.top;
      const hit = view.pick(x, y), ownHost = hit?.kind === (edge.host.kind === 'step' ? 'stair' : edge.host.kind) && (hit.id || hit.pieceId) === edge.host.id && (!edge.building || (hit.building || hit.buildingId) === edge.building);
      if (!ownHost && hit?.point && ray.ray.origin.distanceTo(new THREE.Vector3(...hit.point)) < ray.ray.origin.distanceTo(onEdge) - .15) continue;
      return edge.parent || edge;
    }
    return null;
  }
  function parameter(event, edge) {
    screenRay(ray, view, event);
    if (edge.profile) {
      let best = Infinity, at = 0;
      const axis = Math.abs(edge.b[0]-edge.a[0]) >= Math.abs(edge.b[1]-edge.a[1]) ? 0 : 1;
      for (const [p,q] of edge.profile) {
        const point = new THREE.Vector3(), distance = ray.ray.distanceSqToSegment(fixturePoint(p), fixturePoint(q), new THREE.Vector3(), point);
        if (distance < best) {
          best = distance;
          const value = axis === 0 ? point.x/.3048 : -point.z/.3048;
          at = (value-edge.a[axis])/(edge.b[axis]-edge.a[axis]);
        }
      }
      return Math.max(0, Math.min(1, at));
    }
    const a = fixturePoint(edge.a), b = fixturePoint(edge.b); a.y += (edge.lift || 0) * .3048; b.y += (edge.lift || 0) * .3048;
    const p = new THREE.Vector3(); ray.ray.distanceSqToSegment(a, b, new THREE.Vector3(), p);
    return Math.max(0, Math.min(1, p.sub(a).dot(b.clone().sub(a)) / a.distanceToSquared(b)));
  }
  function drawPoint(event) {
    pointLock = snapPoints !== !!event.altKey ? pointSnap.pick(event) : null;
    const hit = surface(event, true);
    return pointLock ? {...hit,at:pointLock.at,normal:pointLock.normal,snapped:true,pointAnchor:pointLock.anchor} : hit;
  }
  function down(event) {
    if (!active || busy) return false;
    if (active.kind === 'snap') {
      const edge = pick(event); if (!edge) return true;
      selected = edge; selectFacing(edge.host.kind, facingChosen ? facing : active.fixture?.facing ?? (['hardscape', 'step', 'spa'].includes(edge.host.kind) ? 'out' : edge.host.kind === 'pool' ? 'in' : facing));
      gesture = { edge, t0: parameter(event, edge), t1: parameter(event, edge), x: event.clientX, y: event.clientY };
    } else {
      const hit = active.kind === 'draw' ? drawPoint(event) : surface(event, true); if (!hit) return true;
      gesture = { hit, x: event.clientX, y: event.clientY };
      if (active.kind === 'area') {
        rectangle = null; anchor = hit;
        if (!facingChosen) { facing = hit.model || Math.abs(hit.normal?.[2] ?? 1) < .9 ? 'surface' : hit.ceiling ? 'down' : 'up'; facingSelect.value = facing; }
      }
    }
    graphics(); return true;
  }
  function move(event) {
    if (!active || busy) return false;
    if (active.kind !== 'draw') return resolveMove(event);
    pendingMove = event;
    if (moveFrame === null) moveFrame = requestAnimationFrame(() => {
      const latest = pendingMove; moveFrame = pendingMove = null;
      try { resolveMove(latest); } catch (error) { report(error); }
    });
    return true;
  }
  function resolveMove(event, committing = false) {
    if (!active || busy) return false;
    if (active.kind === 'snap') {
      if (gesture?.edge) gesture.t1 = parameter(event, gesture.edge);
      graphics(pick(event)); return true;
    }
    const hit = active.kind === 'draw' ? drawPoint(event) : surface(event, true);
    if (committing && active.kind === 'draw' && gesture) gesture.hit = hit;
    if (!hit) { if (active.kind === 'draw') graphics(); return true; }
    if (active.kind === 'draw') { draft.move(hit.at, true); graphics(); return true; }
    if (!gesture) return true;
    const normal = gesture.hit.normal || [0,0,1], face = facing === 'surface' ? normal : facing;
    const q = fixtureRotation({ facing: face, normal: facingNormal(face) });
    const start = new THREE.Vector3(gesture.hit.at[0], gesture.hit.at[2], -gesture.hit.at[1]);
    const delta = new THREE.Vector3(hit.at[0], hit.at[2], -hit.at[1]).sub(start).applyQuaternion(q.clone().invert());
    const centre = new THREE.Vector3(delta.x / 2, delta.y / 2, 0).applyQuaternion(q).add(start);
    rectangle = { shape: 'area', ref: 'absolute', at: [centre.x, -centre.z, centre.y], size_ft: [Math.abs(delta.x), Math.abs(delta.y)], facing: face, rotation_deg: 0, surfaceNormal: normal };
    graphics(); return true;
  }
  async function up(event, cancelled) {
    if (!active || busy) return;
    if (!canEdit()) { cancelGesture(); return; }
    if (cancelled) { cancelMove(); if (active.kind === 'draw') { gesture = null; graphics(); } else cancelGesture(); return; }
    const g = gesture; if (!g) return;
    cancelMove(); resolveMove(event, true);
    gesture = null;
    if (active.kind === 'draw') {
      if (g.hit && Math.hypot(event.clientX - g.x, event.clientY - g.y) < 3) {
        if (draft.current().points.length >= 64) throw new Error('A line can have at most 64 points.');
        if (!draft.current().points.length) anchor = g.hit;
        const count = draft.current().points.length;
        draft.add(g.hit.at, true);
        if (draft.current().points.length > count) {
          if (g.hit.snapped) draft.current().points[count] = [...g.hit.at];
          pointAnchors.push(g.hit.pointAnchor || null);
          lockedPoints.push(!!g.hit.snapped);
        }
        if (!facingChosen) {
          const ps = draft.current().points, normal = anchor.normal || [0,0,1];
          if (Math.abs(normal[2]) >= .9) facing = anchor.ceiling ? 'down' : 'up';
          else if (ps.length >= 2) { const a = ps[0], b = ps.at(-1); facing = (b[1]-a[1])*normal[0] - (b[0]-a[0])*normal[1] >= 0 ? 'out' : 'in'; }
          facingSelect.value = facing;
        }
      }
    } else if (active.kind === 'snap') {
      const current = active;
      const dragged = Math.hypot(event.clientX - g.x, event.clientY - g.y) >= 3;
      const t0 = dragged ? g.t0 : 0, t1 = dragged ? g.t1 : 1;
      if (Math.abs(t1 - t0) <= 1e-8) { graphics(); return; }
      const edge = g.edge, snap = { host: edge.host, edge: {from: edge.a.slice(0,2), to: edge.b.slice(0,2)}, t0, t1 };
      if (await save({ shape:'line', ref:'absolute', path:edgePath(edge,t0,t1), snap, facing, width_in:active.fixture?.width_in ?? .5 }) !== false && active === current) onDone();
    }
    graphics();
  }
  async function finish() {
    if (!active || busy || !canEdit()) return;
    const current = active, d = draft;
    if (active.kind === 'draw') { if (await d.finish() && active === current) onDone(); }
    else if (active.kind === 'area') {
      if (!rectangle || Math.min(...rectangle.size_ft) <= .001) throw new Error('Drag a rectangle with a positive width and height.');
      const { surfaceNormal, ...fixture } = rectangle; if (await save(encode(fixture, anchor)) !== false && active === current) onDone();
    }
  }
  async function done() {
    if (!active || busy || !canEdit()) return;
    if (active.kind === 'draw' && draft.current()?.points.length >= 2 || active.kind === 'area' && rectangle && Math.min(...rectangle.size_ft) > .001) await finish();
    else onDone();
  }
  function cancelGesture() {
    cancelMove();
    const drawing = active?.kind === 'draw', had = !!gesture || !!rectangle || !!draft.current()?.points.length;
    gesture = rectangle = selected = anchor = pointLock = null; pointAnchors = []; lockedPoints = []; draft.cancel(); if (drawing) draft.start('fence'); graphics(); return had;
  }
  function key(event) {
    if (!active) return false;
    if (event.key === 'Escape') return cancelGesture();
    if (event.key === 'Backspace' && active.kind === 'draw') { draft.back(); pointAnchors.pop(); lockedPoints.pop(); pointLock = null; graphics(); return true; }
    if (event.key === 'Enter') { finish().catch(report); return true; }
    return false;
  }
  return { start, stop, down, move, up, key, preview, cancelGesture, done };
}
