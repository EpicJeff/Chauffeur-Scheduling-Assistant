import * as THREE from 'three';
import { groundAt } from '../twin_ground.js';
import { hostPoint, freeObjectPoint } from '../twin_hosts.js';
import { worldToLot } from '../model_anchors.js';
import { sendOp } from '../editor/api.js';
// The controls registry loads first: its controls share helpers through a cycle.
import './kinds.js';
import { lawnMowerControls } from './controls/lawn_mower.js';
import { gpsToPlan, createTrack, bearingFix } from './mower_track.js';
import { mowerRecord, dockPark } from './mower_models.js';
import { cachedModelRecord } from '../twin_library.js';

const FT = .3048, RAD = Math.PI / 180, AUTO_PIN_SETTLE_MS = 120000;
const numeric = value => value != null && String(value).trim() !== '' && Number.isFinite(Number(value));
const level = row => numeric(row?.state) ? `${Number(row.state)}%` : '—';
const reading = state => {
  const a = state?.attributes;
  return a && numeric(a.latitude) && numeric(a.longitude) && Math.abs(Number(a.latitude)) <= 90 && Math.abs(Number(a.longitude)) <= 180
    ? {lat: Number(a.latitude), lon: Number(a.longitude)} : null;
};

// The keeper mounts this only in the viewer. All coordinates saved in the plan
// remain authored coordinates; no models, geometry or GPU resources are added.
export function mountMowers({view, live = () => view.live, now = Date.now, edit = sendOp}) {
  const rows = new Map(), moving = new Set(), events = new AbortController();
  const soundRows = [], soundPosition = new THREE.Vector3();
  const canvas = view.renderer3.domElement, host = canvas.parentElement;
  const point = new THREE.Vector3(), screen = new THREE.Vector3(), quaternion = new THREE.Quaternion();
  const cameraMatrix = new THREE.Matrix4(), projection = new THREE.Matrix4();
  const bounds = {left: 0, top: 0, width: 1, height: 1};
  const raycaster = new THREE.Raycaster(), pointer = new THREE.Vector2();
  let labels = null, sheet = null, panel = null, selected = null, fixing = null, nodesDirty = true, statesDirty = true;
  let objects = new Map(), lastStale = false;
  let stopped = false, current = null, layout = null, lastPlan = null, unsubscribe = null, down = null, cardKey = '', busy = false;
  const jobProgress = new Map(), attemptedPins = new Set();
  let settleTimer = null, settleDue = 0;
  view.mowerPlanPoint = (id, gps) => {
    if(!stopped && (nodesDirty || lastPlan!==view.plan))draw();
    const row=rows.get(id);
    if(!row?.object.gps_anchor || !gps || !numeric(gps.lat) || !numeric(gps.lon))return null;
    return gpsToPlan(gps,row.object.gps_anchor,row.park?.at || row.at,view.site?.front_bearing_deg ?? 180,row.object.bearing_fix_deg || 0);
  };
  view.setMowerJobProgress = (id, percent) => {
    if(percent == null)jobProgress.delete(id);else jobProgress.set(id,percent);
    const row=rows.get(id);if(row)label(row);
    if(selected===id)card();
  };
  function surfaces() {
    if (labels) return;
    labels = document.createElement('div'); labels.className = 'twin-car-labels twin-mower-labels'; document.body.append(labels);
    sheet = document.createElement('aside'); sheet.className = 'twin-car-sheet'; sheet.hidden = true;
    sheet.setAttribute('role', 'dialog'); document.body.append(sheet);
  }
  function close() { selected = fixing = null; cardKey = ''; panel?.stop(); panel = null; if (sheet) {sheet.hidden = true; sheet.replaceChildren();} }
  function restore(row) {
    if (row.node) {row.node.position.copy(row.authored); row.node.rotation.y = row.authoredYaw; row.node.updateMatrix();}
  }
  function nodeFor(row) {
    // Called only for rebuilds, authored edits or a detached node.
    let node = null;
    view.scene.traverse(o => {
      if (o.userData.pieceId === row.object.id && (!row.building || !o.userData.buildingId || o.userData.buildingId === row.building)
        && o.parent?.userData.pieceId !== row.object.id && !o.userData.pickProxy) node ||= o;
    });
    const replaced = node !== row.node;
    if (replaced) {restore(row); row.node = node;}
    if (!node) return;
    if (replaced) {row.authored = node.position.clone(); row.authoredYaw = node.rotation.y;}
    node.parent.updateWorldMatrix(true, false);
    if (!replaced && row.parentMatrix?.equals(node.parent.matrixWorld)) return;
    row.parentMatrix = node.parent.matrixWorld.clone();
    row.inverse = node.parent.matrixWorld.clone().invert();
    node.parent.getWorldQuaternion(quaternion);
    row.parentYaw = new THREE.Euler().setFromQuaternion(quaternion, 'YXZ').y;
    row.authoredWorldY = row.authored.clone().applyMatrix4(row.parentMatrix).y;
  }
  function parkFor(dock) {
    if (!dock) return null;
    const o = dock.object, park = dockPark(mowerRecord(o.asset) || cachedModelRecord(o.asset));
    const scale = o.scale ?? 1, axes = o.scale_axes || [1, 1, 1];
    const x = park.at[0] * scale * axes[0] * (o.mirror_x ? -1 : 1) / FT;
    const y = -park.at[2] * scale * axes[2] * (o.mirror_y ? -1 : 1) / FT;
    const a = dock.yaw * RAD;
    let turn = park.turn_deg;
    if (o.mirror_x) turn = -turn;
    if (o.mirror_y) turn = 180 - turn;
    return {at: [dock.at[0] + x * Math.cos(a) - y * Math.sin(a),
      dock.at[1] + x * Math.sin(a) + y * Math.cos(a)],
      lift: park.at[1] * scale * axes[1], yaw: dock.yaw + turn};
  }
  function place(row, x, y, heading, dock = false) {
    row.x = x; row.y = y; row.heading = heading;
    if (!row.node) return;
    const ground = groundAt(view.plan, x, y);
    // A hosted node already includes its floor/slab and authored elevation.
    const base = dock && row.dock?.building && row.dock.authoredWorldY != null ? row.dock.authoredWorldY
      : dock && !row.dock && row.building ? row.authoredWorldY
      : (ground + (dock ? row.dock?.object.elevation || 0 : row.object.elevation || 0)) * FT;
    point.set(x * FT, base + (dock ? row.park.lift : 0), -y * FT);
    row.node.position.copy(point.applyMatrix4(row.inverse));
    row.node.rotation.y = heading * RAD - row.parentYaw;
    row.node.updateMatrix(); row.node.updateWorldMatrix(false, true);
  }
  function label(row) {
    row.label.textContent = `${row.object.name || 'Robot mower'} · ${row.state?.state || 'unavailable'}${row.stale ? ' · Position stale' : ''}`;
    if(jobProgress.has(row.object.id))row.label.textContent += ` · ${jobProgress.get(row.object.id)}%`;
    row.label.style.opacity = row.stale ? '.55' : '1';
  }
  async function save(operation) {
    busy = true; cardKey = ''; card();
    try {
      const result = await edit(operation);
      if (stopped) return;
      if (result?.plan) await view.rebuild(result.plan);
      document.dispatchEvent(new CustomEvent('chf-house-layout-changed'));
      nodesDirty = statesDirty = true;
    } catch (error) { if (!stopped) window.showGlobalAlert?.(error.message || 'Could not save the mower position. Try again.'); }
    // statesDirty: a settle wake skipped while this save ran gets its check now.
    finally {busy = false; cardKey = ''; statesDirty = true; if (!stopped) {draw(); view.render();}}
  }
  function card() {
    const row = rows.get(selected);
    if (!row) {if (selected) close(); return;}
    const next = JSON.stringify([selected, jobProgress.get(selected), row.object.name, row.state, row.battery, row.progress, row.stale,
      row.parent, row.connected, row.offered, row.dock?.object.id, attemptedPins.has(`${selected}|${row.dock?.object.id}`), row.object.gps_anchor, row.object.bearing_fix_deg, row.gps, fixing, busy]);
    if (next === cardKey) return;
    cardKey = next; panel?.stop(); sheet.replaceChildren(); sheet.hidden = false;
    sheet.dataset.mowerCard = selected; sheet.setAttribute('aria-label', row.object.name || 'Robot mower');
    const text = (tag, value) => {const n = document.createElement(tag); n.textContent = value; sheet.append(n); return n;};
    text('h2', row.object.name || 'Robot mower');
    text('p', `Battery: ${level(row.battery)}`);
    if (row.source.progress && !jobProgress.has(selected)) text('p', `Progress: ${level(row.progress)}`);
    if (jobProgress.has(selected)) text('p', `This job: ${jobProgress.get(selected)}% cut`);
    if (!row.connected) text('p', 'Home Assistant is not connected');
    if (row.stale) text('p', 'Position stale');
    if (row.object.mower_entity && !row.object.gps_anchor) text('p', row.parent && row.dock && !attemptedPins.has(`${selected}|${row.dock.object.id}`)
      ? 'Pins itself the next time it reports docked.' : 'Pin to dock while it is docked to show it moving.');
    if (!row.connected || !row.offered) text('p', row.state?.state || 'unavailable');
    panel = lawnMowerControls({row: {entity_id: row.object.mower_entity, name: row.object.name, kind: 'lawn_mower', offered: row.connected && row.offered},
      state: row.state, control: (...args) => current?.control?.(...args)});
    sheet.append(panel);
    const actions = document.createElement('div'); actions.className = 'twin-device-actions'; sheet.append(actions);
    const button = (name, action, enabled = true) => {
      const n = document.createElement('button'); n.textContent = name; actions.append(n); n.type = 'button'; n.disabled = !enabled || busy;
      n.addEventListener('click', action); return n;
    };
    if (row.parent) {
      button('Pin to dock', () => {
        if (row.connected && row.state?.state === 'docked' && row.gps && row.dock) void save({op: 'pin_mower_gps', id: selected, ...row.gps});
      }, row.connected && row.state?.state === 'docked' && !!row.gps && !!row.dock);
      button(fixing ? 'Cancel rotation' : 'Fix rotation', () => {
        fixing = fixing ? null : selected; cardKey = ''; card();
      }, row.connected && !!row.object.gps_anchor && !!row.gps && !!row.dock && row.state?.state !== 'docked');
      if (fixing) text('p', 'Tap the mower’s actual position on the ground. Escape cancels.');
    }
    button('Close', close);
  }
  function update() {
    const states = current?.peek?.() || {};
    if (nodesDirty) {
      layout = current?.layout?.();
      objects = new Map();
      for (const list of ['furniture', 'planting']) for (const object of view.plan.site?.[list] || []) objects.set(object.id, {object, list, at: object.at, yaw: object.rotation || 0});
      for (const b of view.plan.buildings || []) for (const object of b.items || []) {
        let at;
        try {at = object.host ? hostPoint(b, object.host, object.offset || 0) : freeObjectPoint(b, object);}
        catch {continue;} // A removed host must not hide the remaining mowers.
        const a = (b.rotation || 0) * RAD;
        objects.set(object.id, {object, building: b.id,
          at: [(b.position?.[0] || 0) + at[0] * Math.cos(a) - at[1] * Math.sin(a),
            (b.position?.[1] || 0) + at[0] * Math.sin(a) + at[1] * Math.cos(a)], yaw: (object.rotation || 0) + (b.rotation || 0)});
      }
    }
    const present = new Set(); moving.clear();
    for (const [id, entry] of objects) {
      if (entry.object.object_kind !== 'mower') continue;
      present.add(id); surfaces();
      let row = rows.get(id);
      if (!row) {
        const button = document.createElement('button'); button.type = 'button'; button.dataset.mowerLabel = id;
        Object.assign(button.style, {position: 'fixed', pointerEvents: 'auto', transform: 'translate(-50%, -50%)', minHeight: '44px'});
        labels.append(button); row = {label: button, track: createTrack(),
          sound: {id: `mower:${id}`, type: 'mower', at: [0, 0, 0], indoor: false, size_ft: 1, t: 0}}; rows.set(id, row);
        button.addEventListener('click', e => {e.stopPropagation(); selected = id; card();}, {signal: events.signal});
      }
      Object.assign(row, entry); row.dock = objects.get(entry.object.dock);
      row.source = layout?.mower_sources?.[id] || {};
      row.state = states[entry.object.mower_entity]; row.gps = reading(states[row.source.position]);
      row.battery = states[row.source.battery]; row.progress = states[row.source.progress];
      row.seen = [row.state, states[row.source.position], row.battery, row.progress];
      row.parent = !!layout?.can_edit_house;
      const device = layout?.devices?.find(d => d.entity_id === entry.object.mower_entity || d.entities?.includes(entry.object.mower_entity));
      row.offered = device?.entity_id === entry.object.mower_entity ? !!device?.offered
        : !!device?.accessories?.find(d => d.entity_id === entry.object.mower_entity)?.offered;
      row.connected = !!entry.object.mower_entity && !!current && layout?.available !== false && !current.stale?.();
      row.reached ||= row.connected;
      const gpsTime = Date.parse(states[row.source.position]?.last_updated), dockTime = Date.parse(row.state?.last_changed);
      if (row.parent && row.connected && row.state?.state === 'docked' && row.gps && row.dock && !entry.object.gps_anchor && !busy
        // A tracker that stops reporting once docked never sends a post-dock fix: after
        // two minutes docked, its last fix is the one at the dock.
        && Number.isFinite(gpsTime) && Number.isFinite(dockTime) && !attemptedPins.has(`${id}|${row.dock.object.id}`)) {
        const pinKey = `${id}|${row.dock.object.id}`, wait = dockTime + AUTO_PIN_SETTLE_MS - now();
        // A docked, charged mower may push nothing more: wake once when the settle ends.
        if (gpsTime < dockTime && wait > 0) {
          // Clamped: a browser clock far behind HA must not overflow setTimeout into a 1 ms spin.
          // One timer at the earliest deadline over all mowers.
          const due = now() + Math.min(wait, AUTO_PIN_SETTLE_MS);
          if (!settleTimer || due < settleDue) {
            clearTimeout(settleTimer); settleDue = due;
            settleTimer = setTimeout(() => {settleTimer = null; if (!stopped) {statesDirty = true; draw();}}, due - now());
          }
        } else {
          // Keep failed attempts too: only a remount or a different dock retries automatically.
          attemptedPins.add(pinKey);
          void save({op: 'pin_mower_gps', id, auto: true, ...row.gps});
        }
      }
      if (nodesDirty) {nodeFor(row); if (row.dock) nodeFor(row.dock); row.park = parkFor(row.dock);}
      const key = JSON.stringify([entry.object.gps_anchor, entry.object.bearing_fix_deg, row.park, view.site?.front_bearing_deg]);
      const wasTracking = row.tracking;
      row.tracking = row.connected && !!row.source.position && !!row.gps && !!entry.object.gps_anchor && row.state?.state !== 'docked';
      if (row.tracking && (!wasTracking || key !== row.key)) {row.track = createTrack({ageInitialFix: !row.hasFix}); row.fixKey = null; row.acceptedTime = -Infinity;}
      row.key = key;
      row.stale = false; row.staleAt = Infinity;
      if (row.tracking) {
        const origin = row.park?.at || entry.at, position = gpsToPlan(row.gps, entry.object.gps_anchor, origin, view.site?.front_bearing_deg ?? 180, entry.object.bearing_fix_deg || 0);
        const state = states[row.source.position], stamp = Date.parse(state?.last_updated || state?.last_changed);
        const fixKey = JSON.stringify([position, state?.last_updated, state?.last_changed]);
        if (fixKey !== row.fixKey) {
          const received = now(), t = Number.isFinite(stamp) ? stamp : received;
          row.fixKey = fixKey;
          if(t>=row.acceptedTime){
            row.acceptedTime=t;row.fixTime = !row.hasFix ? received - Math.max(0, received - t) : received;
            row.track.push({...position, t}, received);
            host?.dispatchEvent(new CustomEvent('twinmowerfix',{detail:{id,...position,t,state:row.state?.state}}));
          }
        }
        row.observed = position; row.staleAt = row.fixTime + 120000;
        const pose = row.track.pose(now()); row.stale = pose.stale && row.state?.state === 'mowing'; place(row, pose.x, pose.y, pose.heading);
        if (pose.moving) moving.add(row);
      } else if (!row.connected && row.reached && entry.object.mower_entity && row.x != null) {
        row.stale = !row.heldDock && !!current?.stale?.();
        // Reapply the held world pose if the scene was rebuilt during the blip.
        place(row, row.x, row.y, row.heading || 0, row.heldDock);
      } else {
        row.heldDock = !!row.park;
        if (row.park) place(row, ...row.park.at, row.park.yaw, true);
        else {restore(row); row.x = entry.at?.[0]; row.y = entry.at?.[1];}
      }
      if (row.tracking) row.heldDock = false;
      // A docked snapshot also consumes the session's first GPS observation.
      // Later tracking resets must not reapply that fix's pre-open HA age.
      if (row.connected && row.gps) row.hasFix = true;
      label(row);
    }
    for (const [id, row] of rows) if (!present.has(id)) {restore(row); row.label.remove(); rows.delete(id);}
    nodesDirty = false;
  }
  function project(row, rect) {
    let visible = true; for (let o = row.node; o; o = o.parent) if (!o.visible) visible = false;
    if (row.node) row.node.getWorldPosition(screen);
    else screen.set((row.x || 0) * FT, groundAt(view.plan, row.x || 0, row.y || 0) * FT, -(row.y || 0) * FT);
    screen.y += .7; screen.project(view.camera);
    row.label.hidden = !visible || screen.z < -1 || screen.z > 1;
    row.label.style.left = `${rect.left + (screen.x + 1) * rect.width / 2}px`;
    row.label.style.top = `${rect.top + (1 - screen.y) * rect.height / 2}px`;
  }
  function draw() {
    if (stopped) return;
    const next = typeof live === 'function' ? live() : live;
    if (next !== current) {
      unsubscribe?.(); current = next; layout = current?.layout?.();
      unsubscribe = current?.subscribe?.(() => {
        // layout() returns a defensive clone. Layout changes replace the live
        // controller; reading it on every state push defeats reference filtering.
        // poll() replaces the whole states object, so polls always re-run update
        // by design. Do not convert polling to in-place mutation.
        const states = current.peek?.() || {};
        for (const row of rows.values()) {
          const ids = [row.object.mower_entity, row.source.position, row.source.battery, row.source.progress];
          if (ids.some((id, i) => states[id] !== row.seen[i])) {statesDirty = true; break;}
        }
      }); statesDirty = true;
    }
    const stale = !!current?.stale?.();
    if (stale !== lastStale) {lastStale = stale; statesDirty = true;}
    if (lastPlan !== view.plan) {lastPlan = view.plan; nodesDirty = true;}
    for (const row of rows.values()) if (row.node && !row.node.parent || row.dock?.node && !row.dock.node.parent) nodesDirty = true;
    const changed = nodesDirty || statesDirty;
    if (changed) {statesDirty = false; update();}
    if (!rows.size) return;
    const time = now(); view.camera.updateMatrixWorld(true);
    const cameraChanged = !cameraMatrix.equals(view.camera.matrixWorld) || !projection.equals(view.camera.projectionMatrix);
    cameraMatrix.copy(view.camera.matrixWorld); projection.copy(view.camera.projectionMatrix);
    // No rect, pose, projection or DOM writes for a parked mower at rest.
    if (changed) {
      const rect = canvas.getBoundingClientRect();
      bounds.left = rect.left; bounds.top = rect.top; bounds.width = rect.width; bounds.height = rect.height;
    }
    let statusChanged = false;
    for (const row of rows.values()) {
      if (row.tracking && row.state?.state === 'mowing' && !row.stale && time > row.staleAt) {row.stale = true; label(row); statusChanged = true;}
      const animate = moving.has(row);
      if (animate) {const pose = row.track.pose(time); place(row, pose.x, pose.y, pose.heading); if (!pose.moving) moving.delete(row);}
      if (changed || cameraChanged || animate) project(row, bounds);
    }
    if (selected && (changed || statusChanged)) card();
  }
  const rebuild = () => {nodesDirty = true;};
  host?.addEventListener('twinrebuilt', rebuild, {signal: events.signal});
  host?.addEventListener('twinyardrebuilt', rebuild, {signal: events.signal});
  host?.addEventListener('twinlevelrebuilt', rebuild, {signal: events.signal});
  document.addEventListener('keydown', e => {if (e.key === 'Escape') {if (fixing) {fixing = null; cardKey = ''; card();} else close();}}, {signal: events.signal});
  window.addEventListener?.('resize', rebuild, {signal: events.signal});
  canvas.addEventListener('pointerdown', e => {down = [e.clientX, e.clientY];}, {signal: events.signal});
  canvas.addEventListener('pointerup', e => {
    const tap = down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) <= 6; down = null;
    if (e.defaultPrevented) return;
    if (!tap || !rows.size) return;
    if (fixing) {
      e.preventDefault(); const row = rows.get(fixing), hit = view.pick(e.clientX, e.clientY);
      if (!row?.parent || !row.tracking || !row.dock) return;
      let actualPoint = hit?.point && ['terrain', 'pad', 'hardscape', 'bed', 'edge', 'ground'].includes(hit.kind) ? hit.point : null;
      if (!actualPoint) {
        // view.pick is the building-piece picker; lawn has no building proxy.
        // Use its actual drawn terrain rather than a flat plane above a slope.
        const rect = canvas.getBoundingClientRect(); view.camera.updateMatrixWorld(true); view.scene.updateMatrixWorld(true);
        pointer.set((e.clientX - rect.left) / rect.width * 2 - 1, 1 - (e.clientY - rect.top) / rect.height * 2);
        raycaster.setFromCamera(pointer, view.camera);
        const hits = raycaster.intersectObjects(view.scene.children, true);
        for (const h of hits) {
          let shown = true; for (let o = h.object; o; o = o.parent) if (!o.visible) shown = false;
          if (!shown || h.object.isSprite || h.object.userData.pickProxy) continue;
          if (h.object.userData.terrain || ['hardscape', 'pad'].includes(h.object.userData.kind)) actualPoint = h.point.toArray();
          break; // A wall or other visible model blocks a ground tap.
        }
      }
      if (!actualPoint) return;
      const actual = {x: actualPoint[0] / FT, y: -actualPoint[2] / FT};
      const fix = bearingFix(row.observed, actual, row.park.at), id = fixing; fixing = null;
      const sum = (row.object.bearing_fix_deg || 0) + fix, wrapped = ((sum % 360) + 360) % 360;
      void save({op: 'set_object', id, ...(row.list ? {list: row.list} : {building: row.building}),
        properties: {bearing_fix_deg: wrapped > 180 ? wrapped - 360 : wrapped}}); return;
    }
    const rect = canvas.getBoundingClientRect(); view.camera.updateMatrixWorld(true);
    pointer.set((e.clientX - rect.left) / rect.width * 2 - 1, 1 - (e.clientY - rect.top) / rect.height * 2);
    raycaster.setFromCamera(pointer, view.camera);
    for (const row of rows.values()) if (row.node && !row.label.hidden) {
      row.node.updateWorldMatrix(true, true);
      if (raycaster.intersectObject(row.node, true).length) {e.preventDefault(); selected = row.object.id; card(); return;}
    }
  }, {signal: events.signal, capture: true});
  return {draw, soundPoints() {
    soundRows.length = 0;
    if (stopped) return soundRows;
    for (const row of rows.values()) {
      const sound = row.sound;
      sound.t = !row.node?.parent || row.stale || !row.connected || current?.stale?.() ? 0
        : row.state?.state === 'mowing' ? 1 : row.state?.state === 'returning' ? .7 : 0;
      if (row.node?.parent) worldToLot(row.node.getWorldPosition(soundPosition), sound.at);
      soundRows.push(sound);
    }
    return soundRows;
  }, update() {nodesDirty = statesDirty = true; draw();}, stop() {
    if (stopped) return; stopped = true; clearTimeout(settleTimer); unsubscribe?.(); events.abort(); close();
    delete view.mowerPlanPoint; delete view.setMowerJobProgress; jobProgress.clear();
    for (const row of rows.values()) restore(row); rows.clear(); moving.clear(); soundRows.length = 0; labels?.remove(); sheet?.remove();
  }};
}
