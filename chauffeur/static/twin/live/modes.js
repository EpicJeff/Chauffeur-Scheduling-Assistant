import { markLiveOverlay } from '../baked/scene_membership.js';
import { roomFloor } from '../twin_floors.js';
import * as THREE from 'three';
import { FT, polygon, contains, stairHoles } from '../twin_generator.js';
import { objectLightAt } from '../objects.js';
import { lampRecordAt } from '../lamp_records.js';
import { litLampPosition } from '../bake/lamp_placement.js';
export { lightRange, LAMP_HEIGHT } from '../twin_light_math.js';
import { buildingGround, groundAt } from '../twin_ground.js';
import { lightColor, createRealLights, paletteLineEntities } from './real_lights.js';
import { resolveEmitters, createEmitterPlacement, emission, fireEffectEmitters } from './emitters.js';
import { createFixtureGlow } from './fixture_glow.js';
import { screenColour } from '../own_glow.js';
import { fireFlicker, firePhase } from '../effects/fire_flicker.js';
import { bakeEmitterCounts, lampBakeId, pickBakeTint } from '../bake/lamp_tints.js';
import { registerClimate, resolveClimateZones, climateRoomKey, climateColors } from './climate.js';
import { registerEnergy } from './energy.js';
import { registerSecurity } from './security.js';
import { registerCleaning, hasCleaners } from './cleaners.js';
import { registerMowing } from './mow_zones.js';
import { svgIcon } from './glance_icons.js';
import { garageLink, garageTarget, garageDriver } from '../garage_door.js';
import { worldToLot } from '../model_anchors.js';
import { modeShows, modeName, readModes, saveModes, isAllModes } from './mode_state.js';
import { mountModeKey } from './mode_key.js';
import { atlasMesh } from '../bake/atlas.js';
import { createPoolWarmup } from './viewer_lighting.js';
export { modeShows } from './mode_state.js';

const registry = new Map();
export function registerMode(mode) { registry.set(mode.id, mode); return mode; }
export function modes() { return [...registry.values()]; }
const MODE_ICONS = {all: 'layers', lights: 'lightbulb', climate: 'thermometer', energy: 'zap', security: 'shield', mowing: 'grass'};

// Device controls share the strip and Legend, never the visualization registry
// or its storage. Per-view ownership survives live-layer retries/remounts.
const controlStates = new WeakMap();
function controlState(view) {
  if (!controlStates.has(view)) controlStates.set(view, {controls: new Map(), key: null, visualSections: null, ownsStrip: false});
  return controlStates.get(view);
}
export function modeControlSections(view) {
  return [...controlState(view).controls.values()].filter(control => control.pressed()).map(control => ({
    id: control.id, icon: control.icon, name: control.label, key: control.key?.(),
  }));
}
function controlKey(view, strip) {
  const state = controlState(view);
  // Sound is usable before (or without) HA. The live layer adds its sections
  // later, without replacing the open card or the controls inside it.
  state.key ||= mountModeKey(strip, {getSections: () => [
    ...(state.visualSections?.() || []), ...modeControlSections(view),
  ]});
  return state.key;
}
export function registerModeControl(view, control) {
  const strip = document.getElementById('twin-modes');
  if (!strip) return null;
  const state = controlState(view), button = document.createElement('button');
  button.type = 'button'; button.dataset.mode = control.id; button.dataset.modeControl = '';
  button.setAttribute('aria-label', control.label); button.title = control.label;
  button.append(svgIcon(control.icon, 'currentColor', 'mode-' + control.id));
  const tip = document.createElement('span'); tip.className = 'twin-mode-tip'; tip.textContent = control.label; tip.hidden = true;
  button.append(tip);
  button.addEventListener('click', control.toggle);
  strip.insertBefore(button, state.key?.button || null);
  state.controls.set(control.id, control);
  controlKey(view, strip);
  function update() {
    button.setAttribute('aria-pressed', String(control.pressed()));
    state.key?.update();
  }
  update();
  return {button, update, showKey() {
    state.key?.show(true, false);
    state.key?.card.querySelector(`[data-mode-key="${control.id}"]`)?.scrollIntoView?.({block: 'nearest'});
  },
    stop() {
      button.removeEventListener('click', control.toggle); button.remove();
      state.controls.delete(control.id); state.key?.update();
      if (!state.controls.size && !state.visualSections) {
        state.key?.stop(); state.key = null;
        if (state.ownsStrip) { strip.remove(); state.ownsStrip = false; }
      }
    }};
}

// All is every visualization at once: lit rooms, active HVAC, energy ribbons, security
// emphasis and camera cones (user, 2026-11-12). It is registered first so its icon leads.
registerMode({id: 'all', label: 'All', icon: 'layers'});
registerMode({id: 'lights', label: 'Lights', icon: 'lightbulb',
  foreground: row => row.kind === 'light',
  enter: ({lighting}) => lighting(true), update() {}, leave: ({lighting}) => lighting(false)});
registerClimate(registerMode);
registerEnergy(registerMode);
registerSecurity(registerMode);
registerMowing(registerMode);
registerCleaning(registerMode);

export function roomStates(rooms, states) {
  return rooms.filter(room => room.area_id).map(room => {
    const on = [...new Set(room.lights)].map(id => states[id]).filter(state => state?.state === 'on');
    return { building: room.building, room: room.room,
      glow: on.length ? on.reduce((sum, state) => sum + Math.max(0, Math.min(255, state.attributes?.brightness ?? 255)) / 255, 0) / on.length : 0,
      rgb: on.find(state => Array.isArray(state.attributes?.rgb_color))?.attributes.rgb_color || null };
  });
}

export function mountModes(view, live) {
  // Mode icons, centred at the top: the viewer's only controls besides the path chip (spec).
  const availableModes = modes().filter(mode => !mode.available || mode.available(view.plan));
  const ids = availableModes.map(mode => mode.id).filter(id => id !== 'all');
  let enabled = readModes(ids);
  const timers = new Set();
  const existingStrip = document.getElementById('twin-modes');
  const strip = existingStrip || document.createElement('fieldset'); strip.id = 'twin-modes';
  if (!strip.querySelector('legend')) {
    const legend = document.createElement('legend'); legend.textContent = 'Show'; strip.insertBefore(legend, strip.firstChild || null);
  }
  const buttons = new Map();
  for (const mode of availableModes) {
    const button = document.createElement('button'); button.type = 'button';
    button.setAttribute('aria-label', mode.label); button.dataset.mode = mode.id;
    const description = mode.id === 'all' ? 'Toggle all modes on or off.'
      : 'Tap to toggle. Hold, right-click, Shift+click or Shift+Enter to show only this mode.';
    button.title = `${mode.label}: ${description}`;
    button.setAttribute('aria-description', description);
    const shape = mode.icon || MODE_ICONS[mode.id];
    if (shape && typeof document.createElementNS === 'function') {
      button.append(svgIcon(shape, 'currentColor', 'mode-' + mode.id));
      const tip = document.createElement('span'); tip.className = 'twin-mode-tip'; tip.textContent = button.title; tip.hidden = true;
      button.append(tip);
    } else button.textContent = mode.label;
    let hold = null, suppressClick = false;
    const cancel = () => { clearTimeout(hold); timers.delete(hold); hold = null; };
    if (mode.id !== 'all') {
      button.addEventListener('pointerdown', event => {
        cancel(); suppressClick = false;
        if (event.button !== 0 || event.isPrimary === false) return;
        hold = setTimeout(() => {
          timers.delete(hold); hold = null; suppressClick = true; live.setMode(mode.id);
        }, 500);
        timers.add(hold);
      });
      for (const name of ['pointerup', 'pointerleave', 'pointercancel', 'lostpointercapture', 'blur']) button.addEventListener(name, cancel);
      button.addEventListener('contextmenu', event => { event.preventDefault(); cancel(); suppressClick = true; live.setMode(mode.id); });
      button.addEventListener('keydown', event => {
        suppressClick = false;
        if (event.shiftKey && event.key === 'Enter') {
          event.preventDefault(); cancel(); live.setMode(mode.id);
        }
      });
    }
    button.addEventListener('click', event => {
      if (suppressClick) { suppressClick = false; event.preventDefault(); return; }
      if (event.shiftKey && mode.id !== 'all') live.setMode(mode.id);
      else live.toggleMode(mode.id);
    });
    strip.insertBefore(button, strip.querySelector('[data-mode-control]')); buttons.set(mode.id, button);
  }
  const stripHost = document.getElementById('twin-mode-bar') || document.getElementById('twin-controls');
  if (strip.parentElement !== stripHost) stripHost.append(strip);
  const climateLabels = document.createElement('div'); climateLabels.className = 'twin-mode-labels twin-climate-labels';
  document.body.append(climateLabels);
  let lastKey = '', revision = 0, effectLampKey = '', bakedRevision = 0;
  const floors = [], lamps = [];
  // Older embeds do not expose a render tier. Keep their room overview until
  // they mount the current view, whose tier supplies the real-light budget.
  const realLighting = !!view.tier;
  const behind = realLighting && view.bakedLighting && view.compileBehind;
  let poolWarmup = null;
  let legacyRooms = [];
  let placement = createEmitterPlacement(), placementPlan = view.plan;
  const layout = live.layout(), emitters = resolveEmitters(layout, {}, view.plan, {placement});
  const renderTier = view.renderTier ?? view.tier;
  const fixtures = emitters.some(e => !e.legacy && !e.fire_pit), rig = createRealLights(view, {tier: renderTier || 'low', fixtures, deferCaster:!!behind});
  const effects = new Map();
  const overlays = new THREE.Group(); overlays.userData.twinMode = 'modes'; view.scene.add(markLiveOverlay(overlays));
  const context = {view, live, warm, placement:() => placement, overlays, modeIds: ids, lighting(on) { view.setLiveLamps?.(on); if (!behind) rig.show(on); }};
  for (const definition of availableModes) if (definition.mount) effects.set(definition.id, definition.mount(context));
  const controls = controlState(view);
  controls.ownsStrip ||= !existingStrip;
  const visualSections = () => availableModes.filter(mode => enabled.has(mode.id)).map(mode => ({
    id: mode.id, icon: mode.icon || MODE_ICONS[mode.id], name: mode.label,
    key: mode.id === 'lights' ? {items: [], note: rig.overflow() ? 'Some lights are shown as glow only on this tier' : ''}
      : effects.get(mode.id)?.key?.() || mode.key?.(),
  }));
  controls.visualSections = visualSections;
  const modeKey = controlKey(view, strip); modeKey.update();
  for (const id of enabled) registry.get(id)?.enter?.(context);
  context.lighting(enabled.has('lights'));
  const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)');
  const lowTier = renderTier?.id === 'low' || renderTier === 'low';
  const washOpacity = () => lowTier || reducedMotion?.matches
    ? .72 : .65 + .15 * Math.sin(performance.now() * 2 * Math.PI / 3000);
  const breathing = [];
  // Placement, vertical references and mounting offsets have one owner.
  // A small shared low-poly bulb adds no shadow draw calls.
  const bulbGeometry = new THREE.SphereGeometry(.1, 8, 6);
  // Above 1 only where the view glows what is brighter than white.
  const gain = view.emitterGain ?? 1;
  for (const emitter of emitters) {
    const position = new THREE.Vector3(...emitter.position);
    const marker = emitter.legacy ? emitter.marker : {...emitter, at: [position.x / FT, -position.z / FT, position.y / FT]};
    const glow = !emitter.fire_pit && ['line', 'area'].includes(emitter.shape) ? createFixtureGlow(view.scene, emitter, gain) : null;
    const bulb = glow ? glow.mesh : (emitter.model_fixture_id ? null : new THREE.Mesh(bulbGeometry, new THREE.MeshBasicMaterial({ color: '#fff1c9', toneMapped: false })));
    if (bulb && !glow) { bulb.position.copy(position); bulb.userData.bulb = marker.device_id; view.scene.add(markLiveOverlay(bulb)); }
    if (bulb) bulb.visible = false;
    lamps.push({ marker, emitter, placementOwner:placement, key: emitter.legacy ? marker.device_id : emitter.fixture_id,
      bulb, glow, position, distance: emitter.range * FT, intensity: 0, rgb: lightColor(), real: false });
  }
  // Object lamps join the same fixed-budget real-light pool as HA lamps.
  // Material instances survive batching and are changed in place on pushes.
  view.scene.updateMatrixWorld(true);
  const objectLamps = new Map();
  const fixtureMaterials = new Map();
  const flames = [], smoke = [];
  const emberMaterials = new Set();
  const garageDoors = [];
  const garageSoundRows = [], garageBox = new THREE.Box3(), garageCentre = new THREE.Vector3();
  const garageSoundPoints = () => garageSoundRows;
  view.garageSoundPoints = garageSoundPoints;
  function collectGarageDoors() {
    garageDoors.length = 0;
    garageSoundRows.length = 0;
    const currentLayout = live.layout();
    view.scene.traverse(mesh => {
      if (mesh.userData.garageOpening) {
        const { building, opening } = mesh.userData.garageOpening;
        const raw = view.plan.buildings?.find(b => b.id === building)?.openings?.find(o => o.id === opening);
        mesh.updateWorldMatrix(true, true);
        garageBox.setFromObject(mesh).getCenter(garageCentre);
        const at = worldToLot(garageCentre), sound = {id: `garage:${building}:${opening}`, type: 'garage_door', at,
          indoor: false, size_ft: raw?.width ?? 1, t: 0};
        garageSoundRows.push(sound);
        garageDoors.push({ group: mesh, sound, entity: garageLink(currentLayout, view.plan, building, opening).entity, driver: garageDriver(mesh) });
      }
    });
  }
  collectGarageDoors();
  view.scene.traverse(mesh => {
    if (mesh.userData.fireFlame) flames.push(mesh);
    if (mesh.userData.fireSmoke) smoke.push(mesh);
    for (const material of mesh.material ? [].concat(mesh.material) : []) {
      const object = material.userData?.objectLight;
      if (!object) continue;
      if (!objectLamps.has(object.id)) objectLamps.set(object.id, { object, record: null, materials: new Set(), box: new THREE.Box3(), position: null });
      const row = objectLamps.get(object.id); row.materials.add(material); row.box.expandByObject(mesh);
      row.record ||= lampRecordAt(mesh, object.id)?.record || null;
      row.position ||= objectLightAt(mesh, object);
    }
  });
  function bindFixtureMaterials() {
    fixtureMaterials.clear();
    emberMaterials.clear();
    const geometries = new Map();
    view.scene.traverse(mesh => {
      for (const material of [].concat(mesh.material || [])) {
        if (material.userData?.fireEmbers) emberMaterials.add(material);
        if (material.userData?.ownGlow) {
          if (!geometries.has(material)) geometries.set(material, new Set());
          geometries.get(material).add(mesh.geometry);
        }
        const fixtures = material.userData?.fixtureModelGlowIds || [material.userData?.fixtureModelGlow];
        for (const fixture of fixtures) if (fixture) {
          if (!fixtureMaterials.has(fixture)) fixtureMaterials.set(fixture, new Set());
          fixtureMaterials.get(fixture).add(material);
        }
      }
    });
    for (const lamp of lamps) if (lamp.emitter) {
      lamp.objectMaterials = [...(fixtureMaterials.get(lamp.emitter.fixture_id) || []),
        ...(fixtureMaterials.get(lamp.emitter.model_fixture_id) || []), ...(lamp.objectLampMaterials || [])];
      lamp.screenMaterial = lamp.objectMaterials.find(material => material.userData?.ownGlow);
      lamp.screenGeometry = [...(geometries.get(lamp.screenMaterial) || [])];
    }
  }
  bindFixtureMaterials();
  for (const { object, record, materials, box, position: lightPosition } of objectLamps.values()) {
    const derived = object.fire && lamps.find(lamp => lamp.emitter?.fire_pit && lamp.emitter.device_id === 'object:' + object.id);
    if (derived) {derived.objectMaterials = [...materials];continue;}
    const position = litLampPosition(view.plan, object.id, record, lightPosition, box);
    const at = [position.x / FT, -position.z / FT, position.y / FT];
    // A fire only takes over a legacy marker lamp; authored fixtures keep theirs.
    const existing = object.entity && lamps.find(lamp => lamp.marker.entity_id === object.entity &&
      (!object.fire || (!lamp.objectSource && (!lamp.emitter || lamp.emitter.legacy))));
    if (existing) {
      existing.objectLampMaterials = [...(existing.objectLampMaterials || []), ...materials];
      existing.objectMaterials = [...(existing.objectMaterials || []), ...materials];
      if (object.fire) {
        // A light-domain pit can also have an auto-placed room marker. Its
        // physical fire owns the light position, and never an indoor bake.
        existing.objectSource = object; existing.position.copy(position); existing.distance = 18 * FT;
        existing.marker = { device_id: 'object:' + object.id, entity_id: object.entity, at };
        existing.key = existing.marker.device_id; existing.emitter = null;
        existing.bulb?.position.copy(position);
      }
      continue;
    }
    const bulb = record?.lightAt ? null : new THREE.Mesh(bulbGeometry, new THREE.MeshBasicMaterial({ color: object.color, toneMapped: false }));
    if (bulb) { bulb.position.copy(position); bulb.visible = false; view.scene.add(markLiveOverlay(bulb)); }
    const rgb = new THREE.Color(object.color).getRGB(new THREE.Color(), THREE.SRGBColorSpace);
    const owner = view.plan.buildings.find(b => object.id.startsWith(b.id + ':'));
    const piece = owner && [...(owner.items || []), ...(owner.anchors || [])].find(p => object.id === `${owner.id}:${p.id}`);
    const level = owner?.walls?.find(w => w.id === piece?.host?.wall)?.level
      || owner?.rooms?.find(r => r.id === (piece?.host?.floor || piece?.host?.ceiling))?.level;
    lamps.push({ marker: { device_id: 'object:' + object.id, entity_id: object.entity, at, building: owner?.id, level },
      key: 'object:' + object.id,
      bulb, position, distance: 18 * FT, intensity: 0, rgb: [rgb.r * 255, rgb.g * 255, rgb.b * 255], real: false,
      objectSource: object, objectMaterials: [...materials] });
  }
  // Use the generator's slab shape, stair holes and building transform. Overlaying the
  // floor keeps shared/merged house materials intact and costs one draw per room.
  const floorRooms = layout.available === false && hasCleaners(view.plan)
    ? (view.plan.buildings || []).flatMap(b => (b.rooms || []).map(r => ({building:b.id,room:r.id,level:r.level,name:r.name,state:r.state,lights:[]}))) : layout.rooms;
  for (const room of floorRooms.filter(room => room.state !== 'ghost')) {
    const building = view.plan.buildings.find(b => b.id === room.building);
    const planRoom = room.yard ? view.plan.site?.yard_rooms?.find(r => r.id === room.room) : building?.rooms?.find(r => r.id === room.room);
    const level = room.yard ? {elevation: 0} : building?.levels.find(l => l.id === room.level);
    const parent = room.yard ? view.groups.site : view.groups.levels[`${room.building}:${room.level}`];
    if (!planRoom?.polygon?.length || planRoom.state === 'ghost' || !level || !parent) continue;
    const cuts = room.yard ? [] : stairHoles(building, level).filter(h => h.every(p => contains(planRoom.polygon, p)));
    const material = new THREE.MeshBasicMaterial({ color: '#fff1c9', transparent: true, opacity: 0,
      depthWrite: false, toneMapped: false, side: THREE.DoubleSide });
    const mesh = new THREE.Mesh(polygon(planRoom.polygon, roomFloor(level, planRoom) + .035, roomFloor(level, planRoom) + .035, cuts), material);
    if (room.yard) {
      const points = mesh.geometry.attributes.position;
      for (let i = 0; i < points.count; i++) points.setY(i, points.getY(i) + groundAt(view.plan, points.getX(i), -points.getZ(i)));
    }
    mesh.userData.lightWash = { building: room.building, room: room.room };
    // The merged floor under it sorts as transparent, and by distance it can draw
    // after the wash and cover it. A later order keeps the wash on top of its floor.
    mesh.renderOrder = 2;
    const group = new THREE.Group(); group.scale.setScalar(FT);
    const position = building?.position || [0, 0];
    group.position.set(position[0] * FT, (building ? (building.base || 0) + buildingGround(view.plan, building) : 0) * FT, -position[1] * FT);
    group.rotation.y = (building?.rotation || 0) * Math.PI / 180;
    group.visible = false;
    const label = document.createElement('span'); label.hidden = true; climateLabels.append(label);
    const centre = planRoom.polygon.reduce((sum, p) => [sum[0] + p[0], sum[1] + p[1]], [0, 0]).map(v => v / planRoom.polygon.length);
    const point = new THREE.Vector3(centre[0], roomFloor(level, planRoom) + .1, -centre[1]);
    if (room.yard) point.y += groundAt(view.plan, ...centre);
    group.add(mesh); view.scene.add(markLiveOverlay(group)); floors.push({ room, mesh, group, parent, label, point,
      cardKey: JSON.stringify([room.building, room.room]) });
  }
  // Compile Lights mode's shader programs now, with the pool, bulbs and washes
  // shown, so the first tap on Lights does
  // not stall while every material compiles (three.js keeps both variants per
  // material). compile() reads the scene synchronously; only the wait for the
  // GPU runs after, so the scene is put back at once. Real renderers only.
  // The time look (Day/Night) changes the light set every program is keyed on,
  // so the warm-up runs again for the new look (view.onTimeLook), restoring
  // exactly what was shown, whether Lights mode is on or not.
  function warm(compile = null, restartModels = false) {
    if (!realLighting || typeof view.renderer3?.compileAsync !== 'function' || !view.camera) return;
    const pending = [];
    if (!compile) { const models = view.bake?.models?.warm?.({restart:restartModels}); if (models) pending.push(models); }
    // A mode can ask while it mounts. The queue made at the end of the mount
    // covers it; the holding path below would link every light set at once.
    if (!compile && behind && !poolWarmup) return Promise.all(pending);
    if (!compile && poolWarmup) {
      const lights = poolWarmup.invalidate();
      if (lights) pending.push(lights);
      return Promise.all(pending);
    }
    const originalSet = rig.set();
    const enqueue = () => {
      const ready = compile ? compile({alternate:rig.set() !== originalSet})
        : view.renderer3.compileAsync(view.scene, view.camera).catch(() => {});
      if (ready) pending.push(ready);
    };
    const extras = [...flames, ...(renderTier === 'low' ? [] : smoke), ...lamps.map(lamp => lamp.bulb).filter(Boolean), ...floors.map(floor => floor.group),
      ...garageDoors.map(door => door.group),
      ...[...effects.values()].flatMap(effect => effect.warmObjects?.() || [])];
    const shown = extras.map(object => object.visible), poolShown = rig.shown?.();
    rig.show(true); for (const object of extras) object.visible = true;
    try {
      rig.warm(enqueue);
      // Programs are keyed on the light set too. All shows the pool and the effects at
      // once (slice 2c-2), so compile the overlays a second time with the pool hidden,
      // the light set Climate, Energy and Security draw them under.
      rig.show(false);
      enqueue();
      if (!compile) for (const effect of effects.values()) effect.warm?.();
    }
    catch (error) { if (compile) pending.push(Promise.reject(error)); }
    finally { rig.show(!!poolShown); extras.forEach((object, i) => { object.visible = shown[i]; }); }
    return Promise.all(pending);
  }
  if (!behind) warm();
  const timeLookWarm = () => warm(null, true);
  view.onTimeLook = timeLookWarm;
  let garageMounted = false;
  function stepGarageDoors(dt) {
    let moving = false;
    for (const door of garageDoors) {
      const moved = door.driver.step(dt);
      door.sound.t = moved ? 1 : 0;
      if (moved) moving = true;
    }
    if (moving) view.scene.dispatchEvent({type:'twinocclusionchange'});
    if (!moving) view.frameSteps?.delete(stepGarageDoors);
  }
  function onTwinRebuilt() {
    placement = createEmitterPlacement();
    view.frameSteps?.delete(stepGarageDoors);
    view.scene.updateMatrixWorld(true);
    collectGarageDoors();
    const states = live.peek(), stale = live.stale();
    for (const door of garageDoors) {
      const open = !stale && garageTarget(door.entity, states[door.entity]).open;
      door.driver.set(open, { animate: false });
    }
    garageMounted = !stale;
    bindFixtureMaterials();
    update();
    if (!view.warmViewerObjects) poolWarmup?.invalidate();
  }
  const host = view.renderer3?.domElement?.parentElement;
  function onYardRebuilt() {
    placement = createEmitterPlacement();
    bindFixtureMaterials();
    update();
    if (!view.warmViewerObjects) poolWarmup?.invalidate();
  }
  host?.addEventListener?.('twinrebuilt', onTwinRebuilt);
  host?.addEventListener?.('twinyardrebuilt', onYardRebuilt);
  host?.addEventListener?.('twinlevelrebuilt', onYardRebuilt);
  let panelLamp = null, lastLampInputs = null, lastLampPlacement = null;
  function update() {
    // Read without copying the house: this runs on every push (review M3).
    if (placementPlan !== view.plan) { placementPlan = view.plan; placement = createEmitterPlacement(); }
    const states = live.peek(), stale = live.stale();
    const animateDoors = garageMounted && !stale && !!view.frameSteps;
    let anyGarageMoving = false;
    for (const door of garageDoors) {
      const open = !stale && garageTarget(door.entity, states[door.entity]).open;
      const previous = door.driver.t;
      door.driver.set(open, { animate: animateDoors });
      if (previous !== door.driver.t) view.scene.dispatchEvent({type:'twinocclusionchange'});
      if (!animateDoors || door.driver.t === (open ? 1 : 0)) door.sound.t = 0;
      if (animateDoors && door.driver.t !== (open ? 1 : 0)) anyGarageMoving = true;
    }
    garageMounted = !stale;
    if (anyGarageMoving) view.frameSteps.add(stepGarageDoors);
    else view.frameSteps?.delete(stepGarageDoors);
    // Screen image colours and eased effect sensors have independent clocks.
    // Other lamp inputs are small and explicit: unrelated sensor pushes do not
    // resolve emitters, photometry or rewrite lamp materials.
    const lampInputs = lamps.some(l => l.screenMaterial || l.emitter?.fire_effect) ? null : JSON.stringify([
      stale, live.looks?.(), panelLamp?.intensity,
      lamps.map(l => [states[l.marker.entity_id], l.objectSource?.on, l.objectSource?.color, l.objectSource?.intensityScale]),
    ]);
    const updateLamps = lampInputs === null || lampInputs !== lastLampInputs || placement !== lastLampPlacement;
    const resolved = new Map((updateLamps ? resolveEmitters(layout, stale ? {} : states, view.plan, {looks: live.looks?.() || {}, placement}) : []).map(e => [e.fixture_id, e]));
    for (const flame of flames) flame.visible = !stale && states[flame.material.userData.objectLight.entity]?.state === 'on';
    for (const mesh of smoke) mesh.visible = (view.renderTier ?? view.tier) !== 'low' && !stale && states[mesh.userData.entity]?.state === 'on';
    for (const material of emberMaterials) {
      const data = material.userData.fireEmbers;
      data.entities.forEach((entity,i) => { data.levels.value[i] = !stale && states[entity]?.state === 'on' ? 1 : 0; });
      if (!data.levels.value.some(Boolean)) material.emissiveIntensity = 0;
    }
    legacyRooms = !realLighting && !stale ? live.rooms() : [];
    let bakedChanged = false;
    if (updateLamps) for (const lamp of lamps) {
      const oldIntensity = lamp.steadyFire?.intensity ?? lamp.intensity;
      const oldBrightness = (lamp.steadyFire?.emitter ?? lamp.emitter)?.brightness;
      const oldRGB = lamp.rgb;
      const state = states[lamp.marker.entity_id];
      const object = lamp.objectSource;
      const emitted = emission(stale ? null : state, lamp.marker.entity_id?.split('.')[0], live.looks?.()[lamp.marker.entity_id]);
      lamp.intensity = object && !object.entity ? (object.on ? 1 : 0) : emitted.brightness;
      if (lamp.emitter && !lamp.objectSource && lamp.placementOwner !== placement) {
        const next = resolved.get(lamp.emitter.fixture_id);
        if (next) {
          lamp.position.fromArray(next.position); lamp.distance = next.range * FT;
          lamp.marker = {...lamp.marker, at:[next.position[0]/FT,-next.position[2]/FT,next.position[1]/FT]};
          if (lamp.glow) {
            lamp.glow.stop(); lamp.glow = createFixtureGlow(view.scene,next,gain); lamp.bulb = lamp.glow.mesh;
          } else lamp.bulb?.position.copy(lamp.position);
        }
        lamp.placementOwner = placement;
      }
      if (lamp.emitter && !lamp.emitter.legacy) {
        lamp.emitter = resolved.get(lamp.emitter.fixture_id);
        lamp.intensity = lamp.emitter?.on ? lamp.emitter.brightness * (lamp.emitter.intensityScale ?? 1) : 0;
        if (lamp.emitter?.fire_effect) lamp.steadyFire = {emitter: lamp.emitter, intensity: lamp.intensity};
      }
      if (object?.fire) lamp.intensity *= object.intensityScale ?? .5;
      if (object && (!object.entity || object.fire)) {
        const color = new THREE.Color(object.color).getRGB(new THREE.Color(), THREE.SRGBColorSpace);
        lamp.rgb = [color.r * 255, color.g * 255, color.b * 255];
      } else lamp.rgb = lamp.emitter?.fire_pit ? lamp.emitter.rgb : emitted.rgb;
      if (lamp.emitter?.glow_part && !emitted.explicitColour) {
        if (lamp.screenMaterial) lamp.rgb = screenColour(lamp.screenMaterial, lamp.screenGeometry);
      }
      lamp.palette = (object && (!object.entity || object.fire)) || lamp.emitter?.fire_pit ? undefined : emitted.palette;
      if (panelLamp?.lamp === lamp) {
        lamp.intensity = panelLamp.intensity; lamp.rgb = [255, 180, 100];
      }
      bakedChanged ||= oldIntensity !== lamp.intensity || oldBrightness !== lamp.emitter?.brightness ||
        oldRGB.some((channel, i) => channel !== lamp.rgb[i]);
      for (const material of lamp.objectMaterials || []) {
        if (!material.emissive) continue; // Flame shaders carry the lamp tag too.
        const rgb = material.userData.ownGlow && !emitted.explicitColour ? [255, 255, 255] : lamp.rgb;
        material.emissive.setRGB(...rgb.map(value => value / 255), THREE.SRGBColorSpace);
        // A screen shows its own image: full brightness is its albedo, never over-white.
        material.emissiveIntensity = lamp.intensity * (material.userData.ownGlow ? 1 : gain);
      }
    }
    lastLampInputs = lampInputs; lastLampPlacement = placement;
    revision++;
    if (bakedChanged) bakedRevision++;
    const zones = resolveClimateZones(layout, states, stale);
    for (const floor of floors) floor.climate = zones.get(climateRoomKey(floor.room));
    for (const effect of effects.values()) effect.update?.(enabled);
    for (const [value, button] of buttons) button.setAttribute('aria-pressed', String(value === 'all' ? enabled.size === ids.length : enabled.has(value)));
    for (const id of enabled) registry.get(id)?.update?.(context);
    draw();
  }
  const fireLights = [], fireTints = new Map();
  const fireId = lamp => lamp.emitter?.fire_effect || lamp.objectSource?.id
    || lamp.emitter?.device_id?.replace(/^object:/,'');
  const lampPlaced = lamp => view.groups.levels[`${lamp.marker.building}:${lamp.marker.level}`]?.visible !== false;
  const lampShown = lamp => (enabled.has('lights') || panelLamp?.lamp === lamp) && lamp.intensity > 0 && lampPlaced(lamp);
  const fireFactor = (lamp, seconds) => {
    const time = lamp.fireEffect?.group?.children?.[0]?.material?.uniforms?.time?.value ?? seconds;
    return fireFlicker(time, lamp.firePhase);
  };
  const bakedLamps = lamps.slice();
  let lastBakedViewer, lastBakedRevision, lastBakedVisibility;
  function syncBaked(visibility) {
    const baked = view.bakedViewer;
    if (!baked || (baked === lastBakedViewer && bakedRevision === lastBakedRevision && visibility === lastBakedVisibility)) return;
    lastBakedViewer = baked;
    if (bakedRevision !== lastBakedRevision) {
      for (let i = 0; i < lamps.length; i++) {
        const lamp = lamps[i];
        if (lamp.steadyFire) bakedLamps[i] = {...lamp, ...lamp.steadyFire};
      }
    }
    lastBakedRevision = bakedRevision;
    lastBakedVisibility = visibility;
    baked.lamps(bakedLamps, lampShown, {placed: lampPlaced, gain});
  }
  function flickerFires(seconds) {
    // Low retains the resolved steady light and baked tint from selection.
    if (lowTier || !enabled.has('lights') || live.stale() || !fireLights.length) return;
    const factor = lamp => fireFactor(lamp, seconds);
    for (const lamp of fireLights) if (lamp.real && lamp.intensity > 0) rig.scale(lamp.key,factor(lamp));
    // Current membership still gates stale channels before the next selection.
    const fresh = view.bake?.isFresh ? null : view.bake?.fresh() || [];
    for (const [id,tint] of fireTints) if ((fresh ? fresh.includes(id) : view.bake.isFresh(id)) && tint.intensity > 0)
      view.bake.light(id,tint.rgb,tint.intensity*factor(tint.lamp),{frame:true});
    view.bake?.flushFrame?.();
  }
  function draw(rect) {
    const hideLabels = !enabled.has('climate') && !enabled.has('cleaning');
    if (!rect) {
      rect = view.renderer3.domElement.getBoundingClientRect();
      view.camera.updateMatrixWorld(true);
    }
    if (lamps.some(lamp => lamp.emitter?.fire_effect)) {
      const rows = fireEffectEmitters(view.plan, live.peek(), live.stale(), view.effects?.fixtures, placement);
      const key = rows.map(e => `${e.fixture_id}:${e.brightness}`).join('|');
      if (key !== effectLampKey) {
        effectLampKey = key; revision++;
      }
      for (const lamp of lamps) if (lamp.emitter?.fire_effect) {
        lamp.emitter = rows.find(e => e.fixture_id === lamp.emitter.fixture_id);
        lamp.intensity = lamp.emitter?.on ? lamp.emitter.brightness * lamp.emitter.intensityScale : 0;
        lamp.rgb = lamp.emitter?.rgb || [255,154,60];
      }
    }
    const seconds = (performance.now() / 1000) % 3600;
    for (const flame of flames) flame.material.uniforms.time.value = seconds;
    for (const mesh of smoke) mesh.material.uniforms.time.value = seconds;
    for (const material of emberMaterials) material.userData.fireEmbers.time.value = seconds;
    if (climateLabels.hidden !== hideLabels) climateLabels.hidden = hideLabels;
    for (const effect of effects.values()) effect.draw?.(enabled, rect);
    const target = view.controls?.target;
    const bakedFresh = view.bakedViewer?.fresh();
    const lampVisibility = lamps.map(lamp => view.groups.levels[`${lamp.marker.building}:${lamp.marker.level}`]?.visible !== false).join('|');
    const key = [revision, view.bakedViewer?.presentationRevision(), effects.get('cleaning')?.revision, target?.x, target?.y, target?.z,
      ...floors.map(floor => floor.parent.visible), lampVisibility].join('|');
    syncBaked(`${enabled.has('lights')}|${lampVisibility}`);
    // The parent live draw can share its canvas measurement and camera update.
    // Standalone mode updates still sample the current layout at entry.
    const allModes = isAllModes(enabled, ids);
    for (const floor of floors) {
      floor.cleaning = enabled.has('cleaning') ? effects.get('cleaning')?.room(floor.room) : null;
      const climateLabel = enabled.has('climate') && floor.climate?.label;
      const cleaningLabel = floor.cleaning?.label;
      const label = allModes ? climateLabel || cleaningLabel : cleaningLabel || climateLabel;
      const node = floor.label;
      if (!floor.parent.visible || !label) {
        if (!node.hidden) node.hidden = true;
        continue;
      }
      const p = floor.group.localToWorld(floor.point.clone()).project(view.camera);
      const card = label === cleaningLabel && live.roomCardPlacement?.(floor.cardKey);
      const hidden = !card && (p.z < -1 || p.z > 1);
      const left = `${card ? card.x : rect.left + (p.x + 1) * rect.width / 2}px`;
      const top = `${card ? card.bottom + 8 : rect.top + (1 - p.y) * rect.height / 2}px`;
      const transform = card ? 'translate(-50%, 0)' : 'translate(-50%, -50%)';
      if (node.hidden !== hidden) node.hidden = hidden;
      if (node.textContent !== label) node.textContent = label;
      // CSSOM can round coordinates on read, so compare with the strings we wrote.
      if (floor.labelLeft !== left) node.style.left = floor.labelLeft = left;
      if (floor.labelTop !== top) node.style.top = floor.labelTop = top;
      if (floor.labelTransform !== transform) node.style.transform = floor.labelTransform = transform;
    }
    // Breathing only changes shown wash materials; lamp selection and bake stay cached.
    if (!lowTier && breathing.length) {
      const opacity = washOpacity();
      for (const floor of breathing) if (floor.group.visible && floor.parent.visible) floor.mesh.material.opacity = opacity;
    }
    if (key === lastKey) { flickerFires(seconds); return; }
    lastKey = key;
    const candidates = lamps.filter(lampShown)
      .map(lamp => ({ device: lamp.key, at: lamp.marker.at, ...lamp }));
    const lowFresh = new Set(view.bake?.fresh() || []);
    for (const id of paletteLineEntities(lamps)) lowFresh.delete(id);
    const fresh = new Set(bakedFresh ?? lowFresh);
    const rigFresh = view.bakedViewer?.needsLowLight ? lowFresh : fresh;
    const selected = rig.update(realLighting ? candidates : [], target ? [target.x / FT, -target.z / FT, target.y / FT] : [0, 0, 0], rigFresh);
    poolWarmup?.intent(enabled.has('lights') && live.lightingReady?.() !== false);
    modeKey.update();
    const bakeTints = new Map();
    const counts = bakeEmitterCounts(lamps);
    const fireEffects = new Map((view.effects?.fixtures || []).map(row => [row.fixture.id,row]));
    fireLights.length = 0; fireTints.clear();
    for (const lamp of lamps) {
      const bakeId = lampBakeId(lamp);
      const baked = lowFresh.has(bakeId);
      const shown = candidates.some(row => row.device === lamp.key);
      // Clear a former bake too: losing freshness must never leave its tint on.
      if (baked || lamp.baked) {
        pickBakeTint(bakeTints, bakeId, lamp, baked && shown, counts);
      }
      lamp.baked = baked;
      lamp.real = selected.has(lamp.key);
      if (shown && (lamp.objectSource?.fire || lamp.emitter?.fire_pit || lamp.emitter?.fire_effect)) {
        lamp.firePhase = firePhase(fireId(lamp));
        lamp.fireEffect = fireEffects.get(lamp.emitter?.fire_effect);
        fireLights.push(lamp);
      }
      if (lamp.glow) lamp.glow.update(lamp.rgb, lamp.intensity, shown, lamp.palette);
      else if (lamp.bulb) {
        lamp.bulb.visible = shown && !lamp.objectSource?.fire && !lamp.emitter?.fire_pit;
        lamp.bulb.material.color.setRGB(...lamp.rgb.map(value => value / 255), THREE.SRGBColorSpace).multiplyScalar(gain);
      }
    }
    for (const [id, tint] of bakeTints) {
      view.bake?.light(id, tint.rgb, tint.intensity);
      if (fresh.has(id) && fireLights.includes(tint.lamp)) fireTints.set(id,tint);
    }
    flickerFires(seconds);
    breathing.length = 0;
    for (const floor of floors) {
      const { room, mesh, group, parent } = floor;
      const overflow = candidates.filter(lamp => (!lamp.emitter || lamp.emitter.legacy) && !selected.has(lamp.device) && !fresh.has(lamp.device) &&
        lamp.marker.building === room.building && lamp.marker.room === room.room);
      const legacy = legacyRooms.find(row => row.building === room.building && row.room === room.room);
      const glow = realLighting ? (overflow.length ? overflow.reduce((sum, lamp) => sum + lamp.intensity, 0) / overflow.length : 0) : legacy?.glow || 0;
      const active = ['heat', 'cool'].includes(floor.climate?.action);
      const tint = enabled.has('climate') && (active || enabled.size === 1 && floor.climate?.action === 'idle');
      const cleaningTint = isAllModes(enabled, ids) && tint ? null : floor.cleaning?.tint;
      group.visible = parent.visible && (!!cleaningTint || tint || enabled.has('lights') && glow > 0);
      mesh.material.opacity = cleaningTint ? .22 : tint ? active ? washOpacity() : .35 : glow * .85;
      if (!cleaningTint && tint && active && group.visible) breathing.push(floor);
      const rgb = tint ? climateColors[floor.climate.action] : (realLighting ? overflow[0]?.rgb : legacy?.rgb) || [255, 241, 201];
      if (cleaningTint) mesh.material.color.set(cleaningTint);
      else mesh.material.color.setRGB(...rgb.map(value => value / 255), THREE.SRGBColorSpace);
    }
  }
  const fixtureRebuilt = () => { placement = createEmitterPlacement(); bindFixtureMaterials(); update(); view.render?.(); };
  view.scene.addEventListener('twinfixturemodelsrebuilt', fixtureRebuilt);
  const unsubscribe = live.subscribe(update); update();
  if (behind) {
    poolWarmup = createPoolWarmup({bake:view.bakedLighting, caster:rig.caster, current:rig.set,
      show(set) { rig.useSet(set); view.shaderLookChanged?.(); },
      alternate:rig.warmSets, withSet:rig.withSet,
      afterFrames:view.afterDrawnFrames, queued:!!view.warmViewerObjects,
      programLook:() => rig.withSet('hidden', view.programLook || (() => null)),
      initialHiddenReady:view.initialHiddenReady,
      covered(object) {
        if (!atlasMesh(object)) return false;
        for (let parent = object; parent; parent = parent.parent) if (parent === view.houseRoot) return true;
        return false;
      },
      compile:(set, options) => rig.withSet(set, () => view.compileBehind(options)),
    });
    poolWarmup.intent(enabled.has('lights') && live.lightingReady?.() !== false);
  }
  function setModes(values) {
    const next = new Set(ids.filter(id => values.includes(id)));
    for (const id of enabled) if (!next.has(id)) registry.get(id)?.leave?.(context);
    for (const id of next) if (!enabled.has(id)) registry.get(id)?.enter?.(context);
    enabled = next; saveModes(enabled); update();
    return [...enabled];
  }
  return {
    panelTestLamp(room) {
      if (panelLamp) return null;
      const fresh = new Set(view.bakedViewer?.fresh() || view.bake?.fresh() || []);
      const baked = lamps.filter(l => !l.emitter?.fire_effect && !l.emitter?.fire_pit && fresh.has(lampBakeId(l)));
      // The switch itself is measured: a room without a baked lamp borrows one from the rest of the house.
      const lamp = baked.find(l => l.marker.building === room.building && l.marker.room === room.room)
        || baked.find(l => l.marker.building === room.building) || baked[0];
      if (!lamp) return null;
      const bakedUndo = view.bakedViewer?.panelTestLamp(lampBakeId(lamp));
      if (view.bakedViewer && !bakedUndo) return null;
      const intensity = lamp.intensity, rgb = lamp.rgb;
      const glows = (lamp.objectMaterials || []).filter(material => material.emissive)
        .map(material => ({material, colour:material.emissive.clone(), intensity:material.emissiveIntensity}));
      panelLamp = {lamp, intensity:intensity > .5 ? .25 : 1};
      const restore = () => {
        panelLamp = null; lamp.intensity = intensity; lamp.rgb = rgb;
        for (const glow of glows) {
          glow.material.emissive.copy(glow.colour); glow.material.emissiveIntensity = glow.intensity;
        }
        try { bakedUndo?.(); } finally { revision++; bakedRevision++; lastKey = null; draw(); }
      };
      try { update(); }
      catch (error) { try { restore(); } catch { /* Keep the activation error. */ } throw error; }
      return restore;
    },
    setMode(value) {
      setModes(ids.includes(value) ? [value] : ids);
      return modeName(enabled, ids);
    },
    setModes,
    toggleMode(id) {
      return setModes(id === 'all' ? enabled.size === ids.length ? [] : ids
        : enabled.has(id) ? [...enabled].filter(value => value !== id) : [...enabled, id]);
    },
    modes: () => [...enabled],
    get mode() { return modeName(enabled, ids); },
    draw, update, warm,
    paletteLines: () => [...paletteLineEntities(lamps)],
    energy: () => effects.get('energy')?.snapshot(),
    lights: () => lamps.map(lamp => ({ device: lamp.marker.device_id, fixture_id: lamp.emitter?.fixture_id, at: [...lamp.marker.at],
      rgb: [...lamp.rgb], intensity: lamp.intensity, real: lamp.real, baked: !!lamp.baked })),
    stop() {
      poolWarmup?.stop();
      for (const timer of timers) clearTimeout(timer);
      host?.removeEventListener?.('twinrebuilt', onTwinRebuilt);
      host?.removeEventListener?.('twinyardrebuilt', onYardRebuilt);
      host?.removeEventListener?.('twinlevelrebuilt', onYardRebuilt);
      view.frameSteps?.delete(stepGarageDoors);
      for (const row of garageSoundRows) row.t = 0;
      garageSoundRows.length = 0;
      if (view.garageSoundPoints === garageSoundPoints) delete view.garageSoundPoints;
      for (const door of garageDoors) door.driver.set(false, { animate: false });
      for (const flame of flames) flame.visible = false;
      for (const mesh of smoke) mesh.visible = false;
      for (const material of emberMaterials) {
        material.userData.fireEmbers.levels.value.fill(0); material.emissiveIntensity = 0;
      }
      for (const lamp of lamps) if (lamp.baked) view.bake?.light(lamp.emitter && !lamp.emitter.legacy ? lamp.emitter.entity_id : lamp.marker.device_id, lamp.rgb, 0);
      view.bakedViewer?.lamps([], () => false);
      unsubscribe();
      if (controls.visualSections === visualSections) controls.visualSections = null;
      if (controls.controls.size) modeKey.update();
      else { modeKey.stop(); if (controls.key === modeKey) controls.key = null; }
      for (const button of buttons.values()) button.remove();
      if (controls.ownsStrip && !controls.controls.size && !controls.visualSections) {
        strip.remove(); controls.ownsStrip = false;
      }
      climateLabels.remove();
      view.scene.removeEventListener('twinfixturemodelsrebuilt', fixtureRebuilt);
      for (const id of enabled) registry.get(id)?.leave?.(context);
      rig.stop();
      for (const effect of effects.values()) effect.stop?.();
      overlays.removeFromParent();
      if (view.onTimeLook === timeLookWarm) view.onTimeLook = null;
      for (const { bulb, glow, objectMaterials } of lamps) {
        for (const material of objectMaterials || []) if (material.userData.fixtureModelGlow) material.emissiveIntensity = 0;
        if (glow) glow.stop(); else if (bulb) { bulb.removeFromParent(); bulb.material.dispose(); }
      }
      bulbGeometry.dispose();
      for (const { group, mesh } of floors) { group.removeFromParent(); mesh.geometry.dispose(); mesh.material.dispose(); }
    },
  };
}
