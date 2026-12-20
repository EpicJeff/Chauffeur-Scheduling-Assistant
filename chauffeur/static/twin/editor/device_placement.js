import { isSceneSearchTarget } from './scene_search_target.js';
import * as THREE from 'three';
import { hostPoint } from '../twin_hosts.js';
import { groundAt, buildingGround, inPolygon } from '../twin_ground.js';
import { markerTexture, markerSprite } from '../live/markers.js';
import { itemOperation, wallFace } from './library.js';
import { report } from './api.js';
import { createFixtureEditor } from './fixtures.js';
import { cameraDirection } from '../live/security.js';
import { buildingCentre } from '../live/energy_geometry.js';
import { markerLotPoint } from '../live/marker_position.js';

const FT = .3048, badHost = 'Pick a wall, floor, ceiling, door, built-in or porch part for it.';

// Device placement uses the library's surface ray and host coordinates. It
// never controls a device: Blink belongs to the guarded identify route.
export function createDevicePlacement({ view, tools, library, getPlan, op, canEdit, signal, prepare, dock }) {
  const canvas = view.renderer3.domElement, link = tools.haLink;
  const el = id => document.getElementById(id);
  const listen = (node, type, action, options = {}) => node.addEventListener(type, action, { ...options, signal });
  const root = new THREE.Group(), textures = new Map(), sprites = new Map();
  root.name = 'editor-device-markers';
  view.scene.add(root);
  let armed = null, press = null, drag = null, stopped = false;
  const fixtures = createFixtureEditor({ dock, view, tools, library, getPlan, op, canEdit, signal, bindCancel: false,
    prepare() { cancel(); prepare(); }, getCameraMarker(device) {
      const at = spot(device); if (!at) return null;
      const b = at.building, a = (b?.rotation || 0) * Math.PI / 180, p = b?.position || [0, 0], [x, y, z] = at.point;
      const marker = { entity_id: device.entity_id, room: at.room, at: b
        ? [p[0] + x * Math.cos(a) - y * Math.sin(a), p[1] + x * Math.sin(a) + y * Math.cos(a), z + (b.base || 0) + buildingGround(getPlan(), b)]
        : [x, y, z + groundAt(getPlan(), x, y)] };
      const placed = b && (b.anchors?.find(d => d.device === device.device_id) || b.devices?.find(d => d.device === device.device_id));
      const facing = placed?.facing_deg ?? placed?.orientation ?? placed?.rotation;
      if (Number.isFinite(facing)) marker.facing_deg = facing + (b?.rotation || 0);
      else {
        const room = b?.rooms?.find(r => r.id === at.room), points = room?.polygon;
        const local = points?.length ? points.reduce((s, q) => s.map((v, i) => v + q[i] / points.length), [0, 0]) : null;
        const centre = local && [p[0] + local[0] * Math.cos(a) - local[1] * Math.sin(a), p[1] + local[0] * Math.sin(a) + local[1] * Math.cos(a)];
        const direction = cameraDirection(marker, centre, b ? buildingCentre(b, getPlan()) : [0, 0]); marker.facing_deg = Math.atan2(direction[1], direction[0]) * 180 / Math.PI;
      }
      return marker;
    } });

  function anchors(room) {
    const building = getPlan()?.buildings.find(b => b.id === room.building);
    return (building?.anchors || []).filter(a => {
      if (a.state === 'ghost') return false;
      const host = a.host || {};
      if (host.floor === room.id || host.ceiling === room.id) return true;
      const wall = building.walls.find(w => w.id === host.wall && w.state !== 'ghost');
      return wall && wallFace(building, wall, host.side).room?.id === room.id;
    });
  }

  function openingHost(building, opening, side) {
    const wall = building.walls.find(w => w.id === (opening.wall || opening.host?.wall));
    if (!wall) return null;
    const inside = wallFace(building, wall, 'left').room ? 'left' : 'right';
    return { opening: opening.id, side: side === inside ? 'in' : 'out' };
  }

  // The room's doors (any opening but a window), each with the host that puts a device on
  // this room's face of it: a lock or a contact sensor belongs on its door.
  function doors(room) {
    const building = getPlan()?.buildings.find(b => b.id === room.building);
    const out = [];
    for (const opening of building?.openings || []) {
      if (opening.kind === 'window' || opening.state === 'ghost') continue;
      const wall = building.walls.find(w => w.id === (opening.wall || opening.host?.wall) && w.state !== 'ghost');
      if (!wall) continue;
      const left = wallFace(building, wall, 'left').room, right = wallFace(building, wall, 'right').room;
      const side = left?.id === room.id ? 'left' : right?.id === room.id ? 'right' : null;
      const host = side && openingHost(building, opening, side);
      if (!host) continue;
      const other = side === 'left' ? right : left, noun = opening.kind === 'garage' ? 'garage door' : 'door';
      const label = opening.name || (other ? `${noun[0].toUpperCase()}${noun.slice(1)} to ${other.name || 'the next room'}` : `Outside ${noun}`);
      out.push({ id: opening.id, building: building.id, host, label });
    }
    // Doors that read the same are told apart by number.
    const seen = new Map();
    for (const door of out) seen.set(door.label, (seen.get(door.label) || 0) + 1);
    const count = new Map();
    for (const door of out) if (seen.get(door.label) > 1) {
      count.set(door.label, (count.get(door.label) || 0) + 1);
      door.label = `${door.label} ${count.get(door.label)}`;
    }
    return out;
  }

  // Yard hosts use the same normalized floor coordinates, in the lot's frame.
  function yardOperation(device, event, roomId = null) {
    const at = library.ground(event);
    const room = at && getPlan()?.site?.yard_rooms?.find(r => (!roomId || r.id === roomId) && inPolygon(r.polygon, ...at));
    if (!room) return null;
    const low = [0, 1].map(i => Math.min(...room.polygon.map(p => p[i])));
    const high = [0, 1].map(i => Math.max(...room.polygon.map(p => p[i])));
    return { op: 'place_device', device: device.device_id,
      host: { yard_room: room.id, u: (at[0] - low[0]) / (high[0] - low[0]), v: (at[1] - low[1]) / (high[1] - low[1]) }, offset: 0 };
  }

  function operation(device, event, surfaceKind = null, roomId = null) {
    if (surfaceKind === 'yard_room') {
      const yard = yardOperation(device, event, roomId);
      if (!yard) throw new Error('Pick a spot inside this yard room.');
      return yard;
    }
    const picked = view.pick(event.clientX, event.clientY);
    const building = getPlan()?.buildings.find(b => b.id === (picked?.building ?? picked?.buildingId));
    if (!surfaceKind && building) {
      const id = picked.id ?? picked.pieceId;
      const anchor = building.anchors?.find(a => a.id === id);
      if (anchor) return { op: 'place_device', device: device.device_id, anchor: anchor.id };
      const opening = building.openings?.find(o => o.id === id && o.kind !== 'window' && o.state !== 'ghost');
      if (opening) {
        const surface = library.surfaceAt(event,{pieceSurfaces:true});
        const host = surface && openingHost(building, opening, surface.side);
        if (host) return { op: 'place_device', device: device.device_id, building: building.id, host };
      }
    }
    const surface = surfaceKind === 'ceiling' ? library.ceilingAt(event)
      : library.surfaceAt(event,{pieceSurfaces:true}) || (!surfaceKind && library.ceilingAt(event, true));
    if (surface?.kind === 'fireplace') throw new Error('Only Library items hang on a fireplace. Pick a wall, floor, ceiling or door for this device.');
    if (!surfaceKind && !['wall', 'room', 'piece'].includes(surface?.kind)) {
      const yard = yardOperation(device, event);
      if (yard) return yard;
    }
    if (!surface || !['wall', 'room', 'piece'].includes(surface.kind)
      || surfaceKind === 'wall' && surface.kind !== 'wall'
      || surfaceKind === 'ceiling' && (surface.kind !== 'room' || surface.surface !== 'ceiling')) throw new Error(badHost);
    const { host } = itemOperation(surface, { kind: 'furniture' });
    return { op: 'place_device', device: device.device_id, ...(surface.building?{building:surface.building.id}:{}), host };
  }

  function releasePress() {
    if (!press) return;
    const previous = press; press = null;
    view.controls.enabled = previous.enabled;
    if (canvas.hasPointerCapture(previous.pointer)) canvas.releasePointerCapture(previous.pointer);
  }
  function cancel() {
    fixtures.cancel();
    releasePress();
    if (drag) {
      const previous = drag; drag = null;
      if (previous.row.hasPointerCapture(previous.pointer)) previous.row.releasePointerCapture(previous.pointer);
    }
    armed = null; el('device-tools').hidden = true; el('device-tools').classList.remove('editor-device-dragging');
    canvas.style.cursor = ''; document.body.style.cursor = '';
  }
  function arm(device, kind, roomId = null) {
    cancel(); prepare(); tools.setTool('select');
    armed = { device, kind, roomId };
    el('device-note').textContent = `Click ${kind === 'yard_room' ? 'inside the yard room' : kind === 'wall' ? 'a wall' : 'the ceiling'} for ${device.name}. Escape cancels.`;
    el('device-tools').hidden = false; canvas.style.cursor = 'crosshair';
    showOptions(device.name);
  }
  function showOptions(name) {
    if (!dock) return;
    el('device-options-note').textContent = el('device-note').textContent;
    dock.properties.render(el('device-options'), { crumbs: [name, 'Place device'], tool: true, back: cancel });
  }
  function startDrag(event, device) {
    if (event.button !== 0 || !canEdit() || event.target.closest('button, input, select, [data-fixture-entity]')) return;
    cancel(); prepare(); tools.setTool('select');
    event.preventDefault();
    const row = event.currentTarget; row.setPointerCapture(event.pointerId);
    drag = { row, device, pointer: event.pointerId, x: event.clientX, y: event.clientY, moved: false };
  }
  // A carried row says what a drop does; the note lets pointer presses through
  // (editor-device-dragging), so a drop under it still reaches the scene.
  listen(document, 'pointermove', event => {
    if (!drag || drag.pointer !== event.pointerId || drag.moved
      || Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < 3) return;
    drag.moved = true;
    el('device-note').textContent = `Drop ${drag.device.name} on a wall, floor, ceiling, built-in, porch part or inside a yard room. Escape cancels.`;
    el('device-tools').classList.add('editor-device-dragging');
    el('device-tools').hidden = false; document.body.style.cursor = 'grabbing';
    showOptions(drag.device.name);
  }, { capture: true });
  function pointerDown(event) {
    if (!armed && fixtures.active() && fixtures.pointerDown(event)) return true;
    if (!armed || !canEdit() || event.button !== 0) return false;
    press = { pointer: event.pointerId, x: event.clientX, y: event.clientY, enabled: view.controls.enabled };
    view.controls.enabled = false; canvas.setPointerCapture(event.pointerId);
    return true;
  }
  function pointerUp(event, cancelled) {
    const fixture = fixtures.pointerUp(event, cancelled); if (fixture) return fixture;
    if (!press || press.pointer !== event.pointerId) return false;
    const previous = press; releasePress();
    if (!cancelled && armed && canEdit() && Math.hypot(event.clientX - previous.x, event.clientY - previous.y) < 3) {
      try { const next = operation(armed.device, event, armed.kind, armed.roomId); cancel(); op(next).catch(report); }
      catch (error) { report(error); }
    }
    return true;
  }
  listen(document, 'pointerup', event => {
    if (!drag || drag.pointer !== event.pointerId) return;
    const previous = drag; cancel();
    if (!canEdit() || Math.hypot(event.clientX - previous.x, event.clientY - previous.y) < 3
      || !canvas.contains(document.elementFromPoint(event.clientX, event.clientY))) return;
    try { op(operation(previous.device, event)).catch(report); } catch (error) { report(error); }
  }, { capture: true });
  listen(document, 'pointercancel', cancel, { capture: true });
  listen(document, 'keydown', event => {
    if (isSceneSearchTarget(event.target) || event.key !== 'Escape' || !armed && !drag) return;
    cancel(); event.preventDefault(); event.stopImmediatePropagation();
  }, { capture: true });
  // The parent owns the shared button. A line fixture's Done must finish its
  // path before any device cancellation can discard the draft.
  listen(el('device-cancel'), 'click', () => fixtures.active() ? fixtures.finishPlacement() : cancel());

  // Positions come from the link's auto spots and the current saved plan, so
  // a slow HA read never delays a rebuild or a person's saved placement.
  function spot(device) {
    const plan = getPlan();
    for (const building of plan?.buildings || []) {
      const piece = building.anchors?.find(a => a.device === device.device_id)
        || building.devices?.find(d => d.device === device.device_id);
      if (!piece) continue;
      const host = piece.host || {};
      let resolved = host;
      if (host.opening) {
        const opening = building.openings?.find(o => o.id === host.opening);
        if (!opening) return null;
        const wall = building.walls.find(w => w.id === (opening.wall || opening.host?.wall));
        if (!wall) return null;
        const inside = wallFace(building, wall, 'left').room ? 'left' : 'right';
        const side = host.side === 'in' ? inside : inside === 'left' ? 'right' : 'left';
        resolved = { wall: wall.id, side, at: opening.at ?? opening.host?.at,
          z: opening.kind === 'window' ? (opening.sill || 0) + 1 : 3.5 };
      }
      try {
        const point = hostPoint(building, resolved, piece.offset || 0);
        const surface = building.walls.find(w => w.id === resolved.wall)
          || building.rooms.find(r => r.id === (resolved.floor || resolved.ceiling));
        const room = resolved.floor || resolved.ceiling
          || (resolved.wall && wallFace(building, surface, resolved.side).room?.id);
        return { building, point, level: surface?.level, room, pieceId:piece.id };
      } catch { return null; }
    }
    const piece = plan?.site?.devices?.find(d => d.device === device.device_id);
    if (piece) {
      if(piece.host?.piece?.site===true){try{const p=markerLotPoint(plan,{yard:true,device_id:piece.device,at:[...piece.at || [0,0],0]});return {building:null,pieceId:piece.id,point:[p[0],p[1],p[2]-groundAt(plan,...p)],level:null,room:null};}catch{return null;}}
      const room = plan.site.yard_rooms?.find(r => r.id === piece.host?.yard_room);
      if (!room?.polygon?.length) return null;
      const low = [0, 1].map(i => Math.min(...room.polygon.map(p => p[i])));
      const high = [0, 1].map(i => Math.max(...room.polygon.map(p => p[i])));
      return { building: null, pieceId:piece.id, point: [low[0] + (high[0] - low[0]) * piece.host.u,
        low[1] + (high[1] - low[1]) * piece.host.v, piece.offset || 0], level: null, room: room.id };
    }
    const auto = device.auto, building = plan?.buildings.find(b => b.id === auto?.building);
    if (auto?.yard && auto.at && plan?.site?.yard_rooms?.some(r => r.id === auto.room))
      return { building: null, point: [...auto.at, auto.z || 0], level: null, room: auto.room };
    return building && auto ? { building, point: [...auto.at, auto.z], level: auto.level, room: auto.room } : null;
  }
  function draw() {
    if (stopped) return;
    fixtures.draw();
    const selected = tools.selection(), camera = view.camera, rect = canvas.getBoundingClientRect();
    camera.updateMatrixWorld(true);
    for (const { at, sprite } of sprites.values()) {
      sprite.visible = !view.isPieceHidden?.({pieceId:at?.pieceId || sprite.userData.deviceId,kind:'device'}) && !!at && (!at.building || view.groups?.levels[`${at.building.id}:${at.level}`]?.visible !== false);
      if (!at || !sprite.visible) continue;
      const pixel = camera.isOrthographicCamera ? (camera.top - camera.bottom) / camera.zoom / Math.max(1, rect.height)
        : 2 * Math.max(.1, -sprite.position.clone().applyMatrix4(camera.matrixWorldInverse).z)
          * Math.tan(camera.fov * Math.PI / 360) / camera.zoom / Math.max(1, rect.height);
      sprite.scale.setScalar(pixel * 22);
      const selectedRoom = selected.kind === 'yard_rooms' ? selected.id : selected.focusKind === 'level' ? null : selected.room;
      const inRoom = !selectedRoom || (selected.building ?? null) === (at.building?.id ?? null) && at.room === selectedRoom;
      sprite.material.opacity = inRoom || view.gameView?.() ? 1 : .2;
    }
  }
  const saved = device => getPlan()?.buildings.some(b => b.anchors?.some(a => a.device === device.device_id)
    || b.devices?.some(d => d.device === device.device_id))
    || getPlan()?.site?.devices?.some(d => d.device === device.device_id);
  // Like the wall: a device in a Home Assistant area draws; with no room linked to its area
  // only a saved placement says where (the building card flags it to move or remove).
  function refresh() {
    if (stopped) return;
    fixtures.refresh();
    const state = link.state(), shown = new Set();
    for (const device of state?.available ? state.devices || [] : []) {
      if (!state.areas?.some(a => a.area_id === device.area_id) && !saved(device)) continue;
      if (!state.rooms?.some(r => r.ha_area === device.area_id && !r.gone) && !saved(device)) continue;
      shown.add(device.device_id);
      let row = sprites.get(device.device_id);
      if (!row) {
        if (!textures.has(device.kind)) textures.set(device.kind, markerTexture(device.kind, 'off'));
        const sprite = markerSprite(textures.get(device.kind)); root.add(sprite);
        sprite.userData.deviceId = device.device_id;
        Object.assign(sprite.userData, {kind:'device', pieceId:device.device_id});
        row = { sprite }; sprites.set(device.device_id, row);
      }
      row.at = spot(device);
      row.sprite.userData.pieceId = row.at?.pieceId || device.device_id;
      if (row.at) {
        const { building, point } = row.at;
        if (!building) {
          row.sprite.position.set(point[0] * FT, (groundAt(getPlan(), point[0], point[1]) + point[2]) * FT, -point[1] * FT);
          continue;
        }
        const a = (building.rotation || 0) * Math.PI / 180, p = building.position || [0, 0];
        row.sprite.position.set((Math.cos(a) * point[0] - Math.sin(a) * point[1] + p[0]) * FT,
          (point[2] + (building.base || 0) + buildingGround(getPlan(), building)) * FT,
          -(Math.sin(a) * point[0] + Math.cos(a) * point[1] + p[1]) * FT);
      }
    }
    for (const [id, row] of sprites) if (!shown.has(id)) { row.sprite.removeFromParent(); row.sprite.material.dispose(); sprites.delete(id); }
    draw();
  }
  function stop() {
    if (stopped) return;
    stopped = true;
    cancel(); link.setPlacement(null); root.removeFromParent();
    sprites.forEach(row => row.sprite.material.dispose()); textures.forEach(texture => texture.dispose());
    sprites.clear(); textures.clear();
  }
  const controller = { anchors, doors, arm, startDrag, pointerDown,
    dragging: () => !!(drag?.moved || fixtures.dragging()),
    pointerArmedDown: event => !!(armed || fixtures.active()) && pointerDown(event),
    pointerMove: fixtures.pointerMove, pointerUp, cancel, refresh, draw, stop,
    fixtureHits: (x, y) => fixtures.hits?.(x, y) || [],
    fixtureHandles: fixtures, selectFixturePick: fixtures.selectPick,
    selectScene(row) {
      if (row.kind !== 'device') return false;
      const id = row.piece?.device, device = tools.haLink.state()?.devices?.find(d => d.device_id === id);
      fixtures.showDevice(device || { device_id: id, name: row.name, entities: [] }); return true;
    },
    drawFixtures: fixtures.deviceLink, addEffect: fixtures.addEffect, showEffect: fixtures.showEffect,
    pointerBrowse: event => !armed && !fixtures.active() && fixtures.pointerDown(event) };
  link.setPlacement(controller);
  signal.addEventListener('abort', stop, { once: true });
  return controller;
}
