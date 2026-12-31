import { withDraft } from '../draft_mode.js';
import { cancelStatus, finishedLightUpgradeNote } from '../editor/bake_queue.js';
import { loadingBakeStatus } from './progress.js';
import * as THREE from 'three';
import { base, copyMaterialParams, currentMaterial, applyMaterialParams } from '../twin_library.js';
import { objectLightAt, objectLightOf, resolveObjectLightPosition, sitePieces } from '../objects.js';
import { lampRecordAt } from '../lamp_records.js';
import { contains, FT } from '../twin_generator.js';
import { groundAt, buildingGround } from '../twin_ground.js';
import { loadAtlas, lightmapUniforms, applyChartIndices, chartLightmapUniforms, patchLightmaps, setLightTintColor, tintSum, pickTranscode,
  setLightSource, setChartFill, setRoomFill, clearFills, roomRegions, patchWindowGlow, needsFixtureShader, bankLayerBases } from './lightmap_material.js';
import { bakedLightSource, invalidateMaterialReach } from './reach.js';
import { placedLamp } from './lamp_placement.js';
import { resolveEmitters, emitterSignature, lightMarkers } from '../live/emitters.js';
import { kindOf, exactRects } from './fixture_terms.js';
import { createBaker, bakeLayout, manifestBakeLayout, reuseBakeLayout, realtimeReason, viewerBakeInputsMatch } from './baker.js';
import { mayBake, bakeHTTPError } from './bake_lock.js';
import { workerCodec } from './worker_codec.js';
import { covered } from './atlas_transport.js';
import { sameSlots } from './slots.js';
import { releaseBakeSource, bakeReceiverRoots, bakeModelRoot, prepareBakeModels, rememberLightingMaterial } from './source.js';
import { matchesEntry, pageDamage, cheapSignatures, realtimeCurrent, lightFreshness, lightOccluders } from './freshness.js';
import { SHARED_PREFIX, sharedLightMembers } from './lamp_tints.js';
import { keyInputs, sameKeyInputs } from './key_inputs.js';
import { plantRevisions, samePlantRevisions, usesPlantCatalogue } from './geometry_key.js';
import { gridLayout, GRID_MASK_RULE } from './grid_layout.js';
import { mountModelLighting } from './model_lighting.js';
import { placedCopies, copyInputs, modelRecords } from './model_occluders.js';
import { sleep, yieldTask } from './bake_clock.js';
import {ProgramPriority} from '../program_queue.js';

// Every tier lays its atlas out at the desk's 8 texels/ft, so a wall that opens before
// any bake polls the very key the desk will bake (I1).
const options = density => ({ room: { density, page: 2048, gutter: 2 } });

function arrayTexture(results, count, format, size) {
  const example = results.find(Boolean);
  if (!example) return null;
  const mipmaps = example.mipmaps.map((m, level) => {
    const data = new Uint8Array(m.data.length * count);
    for (let page = 0; page < count; page++) if (results[page]) data.set(results[page].mipmaps[level].data, m.data.length * page);
    return { data, width: m.width, height: m.height };
  });
  // r187's CompressedArrayTexture also uploads RGBA32's explicit mip chain.
  // DataArrayTexture only uploads level zero, ignoring supplied mipmaps.
  const t = new THREE.CompressedArrayTexture(mipmaps, size, size, count, format);
  t.minFilter = THREE.LinearMipmapLinearFilter; t.magFilter = THREE.LinearFilter;
  t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping; t.generateMipmaps = false; t.needsUpdate = true;
  return t;
}
function blankArray(count, format, size) {
  const block = format === THREE.RGBAFormat ? 0 :
    [THREE.RED_RGTC1_Format, THREE.R11_EAC_Format].includes(format) ? 8 : 16;
  const mipmaps = [];
  for (let n = size; n >= 1; n = Math.floor(n / 2)) mipmaps.push({ width: n, height: n,
    data: new Uint8Array(block ? Math.ceil(n / 4) ** 2 * block : n * n * 4) });
  return arrayTexture([{ mipmaps }], Math.max(1, count), format, size);
}
// One page into its layer of an array texture, in place: only that layer uploads (I2).
// The texture's own mip arrays are the one CPU copy; no transcoded page is kept.
function writeLayer(texture, layer, page) {
  const depth = texture.image.depth;
  texture.mipmaps.forEach((mip, level) => {
    const per = mip.data.length / depth, src = page?.mipmaps[level];
    if (src && src.data.length !== per) throw new Error('A lightmap page does not fit its array.');
    if (src) mip.data.set(src.data, per * layer); else mip.data.fill(0, per * layer, per * (layer + 1));
  });
  texture.addLayerUpdate(layer); texture.needsUpdate = true;
}
// Every placed light bakes, on or off, indoors or in a yard room (user, 2026-11-13: "It seems
// silly to have some lights baked and some not"), including a light entity on another kind of
// device, such as a camera's spotlight (lightMarkers, 2026-11-20). A yard-room light has no
// building; its z is height above the ground.
export const lightsOf = layout => lightMarkers(layout).filter(m => m.placed && m.at && m.room && (m.building || m.yard))
  .map(m => ({ device: m.device_id, building: m.building || null, level: m.level || null, room: m.room, at: [...m.at],
    ...(m.building ? {} : { yard: true }) }));

// Object lamps (fire pits, lamp furniture) as live modes.js makes them: 'object:<id>', at the
// fire's light point or the lamp's top, 18 ft reach. A light-domain pit also owns its marker's
// light (modes.js moves that lamp to the fire); a lamp object with a marker is that marker.
// The scene says which lamps are drawn; the plan says where a placed one's light is, because the
// editor, the bake runner and a viewer draw the same lamp to different last digits.
export function objectLightsOf(root, layout, plan = null) {
  const markers = lightMarkers(layout);
  const rows = new Map();
  root.updateMatrixWorld(true);
  root.traverse(mesh => {
    for (const material of mesh.material ? [].concat(mesh.material) : []) {
      const object = objectLightOf(material);
      if (!object) continue;
      if (!rows.has(object.id)) rows.set(object.id, { object, record: null, box: new THREE.Box3(), position: null });
      const row = rows.get(object.id); row.box.expandByObject(mesh);
      row.record ||= lampRecordAt(mesh, object.id)?.record || null;
      row.position ||= objectLightAt(mesh, object);
    }
  });
  const lights = [], replaced = new Set();
  for (const { object, record, box, position } of rows.values()) {
    const owner = object.entity && markers.find(m => m.entity_id === object.entity);
    if (owner && !object.fire) continue;
    if (owner) replaced.add(owner.device_id);
    const { position: at, box: bounds } = placedLamp(plan, object.id, record) || { position, box };
    const p = resolveObjectLightPosition(at, bounds, record);
    lights.push({ device: 'object:' + object.id, building: null, level: null, room: null,
      at: [p.x / FT, -p.z / FT, p.y / FT], absolute: true, range: 18 });
  }
  return { lights, replaced };
}
// Plain marker lights at one spot (a recessed main and its trim ring, a camera spotlight and a
// stale twin entity) see exactly the same geometry: a channel stores visibility only, falloff
// and colour are per pixel. They share one channel and the slot's tint is their sum (owner
// 2026-11-21), so a trim ring no longer takes channels from its main. A lone light keeps its
// own id, so a house without co-located lights keeps every manifest entry it has.
export { SHARED_PREFIX } from './lamp_tints.js';
export function shareColocated(lights) {
  const spot = l => !l.emitters && !l.absolute && Array.isArray(l.at)
    ? JSON.stringify([l.building, l.level, l.room, !!l.yard, ...l.at.map(v => Math.round(v * 1000))]) : null;
  const groups = new Map(), out = [];
  for (const l of lights) {
    const key = spot(l);
    if (key === null) { out.push(l); continue; }
    if (!groups.has(key)) { groups.set(key, []); out.push(key); }
    groups.get(key).push(l);
  }
  return out.map(item => {
    if (typeof item !== 'string') return item;
    const list = groups.get(item);
    if (list.length === 1) return list[0];
    const members = list.map(l => l.device).sort();
    return {...list[0], device: SHARED_PREFIX + members.join('+'), members};
  });
}
export function bakeLights(layout, root, plan = {}) {
  return shareColocated(separateLights(layout, root, plan));
}
function separateLights(layout, root, plan = {}) {
  const groups = new Map();
  for (const e of resolveEmitters(layout || {}, {}, plan)) {
    if (e.legacy) continue;
    if (!groups.has(e.entity_id)) groups.set(e.entity_id, []);
    groups.get(e.entity_id).push(e);
  }
  for (const emitters of groups.values()) emitters.sort((a,b) => a.fixture_id < b.fixture_id ? -1 : a.fixture_id > b.fixture_id ? 1 : 0);
  const fixtures = [...groups].map(([entity, emitters]) => ({device: entity, entity, emitters,
    kind: kindOf(emitters), signature: emitterSignature(emitters), at: [...(emitters[0].at || emitters[0].path[0])],
    building: emitters[0].building || null, level: emitters[0].level || null, room: emitters[0].room || null}));
  const objects = root ? objectLightsOf(root, layout, plan) : { lights: [], replaced: new Set() };
  const replaced = new Set(lightMarkers(layout).filter(m => groups.has(m.entity_id)).map(m => m.device_id));
  const pitIds = new Set([...groups.values()].flat().filter(e => e.fire_pit).map(e => e.device_id));
  return [...lightsOf(layout).filter(l => !objects.replaced.has(l.device) && !replaced.has(l.device)),
    ...objects.lights.filter(l => !pitIds.has(l.device)), ...fixtures];
}

export function formatBakeGridStatus(grid, modelStats = null) {
  if (!grid?.points) return '';
  const kb = Math.ceil((grid.bytes || 0) / 1024);
  const k = modelStats
    ? (modelStats.foldedOrDropped ?? ((modelStats.folded || 0) + (modelStats.dropped || 0)))
    : (grid.foldedOrDropped || 0);
  return `Grid ${grid.points} points, ${kb} KB${k > 0 ? ` · ${k} models folded or dropped lamps` : ''}`;
}

export function staleLightStatus(ids, names, reasons, grid = false) {
  if (!ids.length) return {text: 'Lighting out of date', title: ''};
  const labels = ids.map(id => `${names.get(id) || id} (${reasons.get(id) || 'inputs changed'})`);
  return {text: `${grid ? 'Lighting grid' : 'Lighting'} out of date: ${ids.length > 2
    ? `${ids.length} lights` : labels.join(', ')}`, title: ids.length > 2 ? labels.join('\n') : ''};
}

// Only app-authored phrases are safe to put in a photographed diagnostic.
// Driver and server messages can include unquoted identifiers as well as URLs.
function meterFailure(message) {
  const known = /^(?:Baked lamp shaders could not be prepared|Could not access the bake|Could not read the bake manifest|A lightmap page does not fit its array|Baked lighting needs \d+ array layers; this GPU supports \d+|Lightmap page \d+: damaged stored page|Lightmap page \d+: missing stored page)/i;
  return message?.match(known)?.[0] || 'Could not load baked lighting';
}

export function mountBake(view, root, { host, mode = 'manual', parent = false, display = true, disabledReason = '', blocked = () => '', controls = view.controls, layout: requestedLayout, poll: pollMs = 10000,
  expectedKey = null, allowEmpty = false, onLight = null, background = null, forceRound = null, unattended = false, jobId = null, beginCommit, modelSource = null,
  api: request = (path, init) => fetch(base() + path, init) } = {}) {
  let retained = view.bake?.snapshot?.();
  const lightingVisible = {value: !view.bakedViewer?.displayed || !!view.bakedViewer.needsLowLight};
  // A fetch that rejects is the network being away, which the poll rides out in silence.
  const offline = new WeakSet();
  let networkOffline = false;
  const api = async (path, init) => {
    try {
      const r = await request(path, init);
      networkOffline = false;
      if (r.status === 401) throw bakeHTTPError('Could not access the bake', 401);
      return r;
    }
    catch (error) {
      if (error instanceof TypeError) { offline.add(error); networkOffline = true; }
      throw error;
    }
  };
  async function readWithDeadline(ms, parent, read) {
    const abort = new AbortController(), signal = AbortSignal.any([parent, abort.signal]);
    let timer;
    const progress = () => {
      if (signal.aborted) return;
      clearTimeout(timer);
      timer = setTimeout(() => abort.abort(Object.assign(new TypeError('The bake read stalled.'), {name:'TimeoutError'})), ms);
    };
    if (signal.aborted) throw signal.reason;
    let stopped;
    const cancelled = new Promise((_, reject) => {
      stopped = () => reject(signal.reason);
      signal.addEventListener('abort', stopped, {once:true});
    });
    progress();
    try { return await Promise.race([cancelled, read(signal, progress)]); }
    catch (error) {
      if (abort.signal.aborted) error = abort.signal.reason;
      if (error instanceof TypeError) { offline.add(error); networkOffline = true; }
      throw error;
    } finally {
      clearTimeout(timer);
      signal.removeEventListener('abort', stopped);
    }
  }
  async function readDownload(response, signal, progress) {
    progress();
    if (!response.body) return response.arrayBuffer();
    const body = response.body.pipeThrough(new TransformStream({transform(chunk, output) {
      if (chunk.byteLength) progress();
      output.enqueue(chunk);
    }}), {signal});
    return new Response(body).arrayBuffer();
  }
  let round = view.bakePlan || view.plan;
  const halt = new AbortController(), baked = [], fresh = new Set(), tints = new Map();
  const query = new URLSearchParams(location.search);
  // Only a parent's High or Max desk bakes (the lease is PARENTS: a child is refused, M4).
  const interactive = !query.has('panel') && !query.has('kiosk');
  const canBake = mode !== 'readonly' && !disabledReason && ['high', 'max'].includes(view.tier) && interactive;
  const automatic = mode === 'auto'; // PC runner and GPU harness; the editor remains manual.
  const inspectOnly = mode === 'manual' && !display;
  const displayOnly = mode === 'readonly' && !unattended && display;
  const viewerLighting = displayOnly ? view.bakedLighting : null;
  const plantAccessDenied = () => displayOnly && (view.plantSpeciesDenied || view.plantMixesDenied) && usesPlantCatalogue(round);
  const plantAccessPending = () => displayOnly && (view.yardSettling || plantAccessDenied());
  let requested = automatic;
  const owner = [...globalThis.crypto.getRandomValues(new Uint32Array(4))].map(x => x.toString(16)).join('');
  let parentProbed = false;
  let stopped = false, allowed = false, permissionChecked = false, atlas = null, pending = null, layout = requestedLayout || options(8);
  let saveOnStop = null;
  let preparedAtlas = null;
  let keyAtlas = null;
  let mismatch = null;
  const atlasDownload = {};
  const loadBakeAtlas = (atlasLayout = layout) => loadAtlas(root, round, atlasLayout, {signal:halt.signal, apply:false, checkLocal:!unattended,
    downloadRetry:atlasDownload,
    download:displayOnly ? fetchAtlas => readWithDeadline(60000, halt.signal, async (signal, progress) => {
      const response = await fetchAtlas(signal);
      return {response, buffer:response.ok ? await readDownload(response, signal, progress) : null};
    }) : undefined});
  const prepareAtlas = () => atlas || pending ? Promise.resolve(atlas || pending)
    : (preparedAtlas ||= loadBakeAtlas()
      .catch(error => { preparedAtlas = null; throw error; }));
  let lights = [], lightsKey = '', packed = null, uniforms = null, pages = null;
  const layoutFor = unattended ? reuseBakeLayout() : bakeLayout;
  let layoutReceipt = null;
  let lightsConfirmed = false, lightsReason = '';
  let models = null;
  let records = {}, recordsConfirmed = false;
  const readModels = () => displayOnly
    ? readWithDeadline(30000, halt.signal, signal => modelRecords(api, signal)) : modelRecords(api);
  const requireModelRecords = async () => {
    const snapshot = await readModels();
    if (snapshot === null) throw new Error('Could not read the model catalog.');
    return snapshot;
  };
  let layers = [], bankBase = [], layerOverflow = false, baker = null, codec = null, running = false, pendingForce = false, pendingRun = false;
  let dragging = false, stillAt = performance.now(), generation = 0, runningGeneration = null, settledGeneration = null;
  let progress = { done: 0, total: 0 }, stale = [], timer = null, patched = false;
  let failure = '', failureSource = null, errorReason = null, manifestText = null, initialized = false, mounting = null, manifestRead = false;
  let editorKey = null, editorManifest = null, editedRound = false, materialDirty = false;
  let checkingPlants = false, plantReason = '', serverPlantsCurrent;
  const legacyYard = () => !!view.bakeStage && editorManifest?.complete === true && editorManifest.canonicalYard !== true;
  let staleGrids = [];
  const lightNames = new Map(), staleReasons = new Map(), gridReasons = new Map();
  let missingManifest = false, missingKey, pageProgress = null;
  const missingLogged = new Set();
  function noManifest(key) {
    missingManifest = true;
    missingKey = key;
    viewerLighting?.fallback();
    if (mode === 'readonly' && !missingLogged.has(key)) {
      missingLogged.add(key); console.info(`House lighting: no bake at ${key}`);
    }
  }
  const presentGrids = new Set();
  let blockReason = blocked();
  let authPaused = false, manualWait = false, retryAt = null, retryTimer = null, retryAttempts = 0, lapseStreak = 0;
  let forceIntent = forceRound, resumePending = false;
  let localPress = null, abandoned = 0;
  const signOutMessage = 'Home Assistant signed this tab out. Open Chauffeur in Home Assistant (or use your usual app address), then press Resume.';
  const needsResume = () => allowed || canBake && !permissionChecked;
  function clearRetry() { retryTimer = null; retryAt = null; }
  function scheduleRetryTick() {
    const token = {};
    retryTimer = token;
    sleep(1000).then(() => {
      if (retryTimer !== token) return;
      retryTimer = null;
      retryTick();
    });
  }
  function clearFailure(source = null) {
    if (authPaused || layerOverflow || source && failureSource !== source) return;
    failure = ''; failureSource = null; errorReason = null; mismatch = null;
    if (!allowed) { clearRetry(); retryAttempts = 0; manualWait = false; }
    showProgress();
  }
  function retryTick() {
    if (!valid()) { clearRetry(); return; }
    if (Date.now() >= retryAt) {
      clearRetry();
      const retryBake = requested && (allowed && failureSource === 'bake' || localPress);
      (retryBake ? run(false) : refresh()).catch(error => reportError(error, retryBake ? 'bake' : 'refresh'));
      return;
    }
    showProgress(); scheduleRetryTick();
  }
  function reportError(error, source = 'refresh') {
    if (!valid()) return;
    viewerLighting?.fallback();
    // A poll must not replace a failed step's reason or restart its backoff.
    if (source === 'refresh' && failureSource === 'bake' && error?.status !== 401) return;
    // A step that lapses every time (timers throttled past the lease) falls back to the
    // counted budget after three in a row, so it cannot loop unseen.
    const lapsed = source === 'bake' && error?.lapsed === true && lapseStreak++ < 3;
    failureSource = source;
    errorReason = error?.message || String(error);
    mismatch = errorReason.startsWith('key-mismatch: ') && Array.isArray(error.parts)
      ? {key: error.key, parts: error.parts} : null;
    authPaused ||= !lapsed && needsResume() && error?.status === 401;
    clearRetry();
    failure = authPaused ? signOutMessage : lapsed ? 'Lighting bake paused while this tab was asleep; resuming.' : source === 'refresh' || !needsResume()
      ? `Could not read baked lighting (${errorReason}).` : `Could not bake lighting (${errorReason}).`;
    if (authPaused) { manualWait = true; baker?.cancel(); pendingForce = pendingRun = false; }
    else if (!needsResume() || mode === 'manual' && source === 'refresh') { manualWait = false; }
    else if (lapsed) { retryAt = Date.now() + 5000; scheduleRetryTick(); }
    else if (!manualWait && retryAttempts < 8) {
      const delay = [5000, 15000, 60000][retryAttempts] || 120000;
      retryAttempts++; retryAt = Date.now() + delay;
      scheduleRetryTick();
    } else manualWait = true;
    if (!lapsed) console.error('House lighting bake failed:', error);
    showControls(); showProgress();
  }
  const onVisibility = () => {
    if (retryAt !== null) { retryTimer = null; retryTick(); }
  };
  document.addEventListener?.('visibilitychange', onVisibility, { signal: halt.signal });
  const pageErrors = new Map(), etags = new Map(), present = new Set(), clones = [], textures = new Set();
  const preservePages = new Set();
  // page -> the manifest text and stored digest of a newer page not yet named
  // by a manifest (a publication in flight on another desk).
  const unpublished = new Map();
  let pageManifest = null;
  const pageSignature = (m,p) => JSON.stringify(Object.entries(m?.lights || {}).filter(([,e])=>(e.pages || [e.page]).includes(p))
    .map(([id,e])=>[id,e.key,e.location,e.channel,e.scale]).sort((a,b)=>a[0].localeCompare(b[0])));
  const pageReason = () => pageErrors.values().next().value || null;
  const valid = () => !stopped && (view.bakePlan || view.plan) === round;
  const paused = () => dragging || performance.now() - stillAt < 2000;
  const moved = () => { stillAt = performance.now(); };
  const pointers = new Set();
  const down = event => { pointers.add(event.pointerId); dragging = true; moved(); };
  const up = event => { pointers.delete(event.pointerId); dragging = pointers.size > 0; moved(); };
  // Capture sees gestures even when a handle/marquee owns and stops the event.
  view.renderer3.domElement.addEventListener('pointerdown', down, { signal: halt.signal, capture: true });
  if (mode === 'manual') {
    document.addEventListener('pointerdown', down, { signal: halt.signal, capture: true });
    document.addEventListener('pointerup', up, { signal: halt.signal, capture: true });
    document.addEventListener('pointercancel', up, { signal: halt.signal, capture: true });
  }
  const onBlur = () => { pointers.clear(); dragging = false; moved(); };
  window.addEventListener('pointerup', up, { signal: halt.signal, capture: true });
  window.addEventListener('pointercancel', up, { signal: halt.signal, capture: true });
  window.addEventListener('blur', onBlur, { signal: halt.signal });
  controls.addEventListener('start', moved); controls.addEventListener('change', moved); controls.addEventListener('end', moved);
  let strip = null, status = null, button = null, resumeButton = null, legend = null, startButton = null, meter = null;
  let remoteCancel = null, remoteNote = null, fallbackNote = null, queuePosting = false;
  let finishedLightButton = null, finishedLightNote = null;
  // The PC builds its own Low house, so a parent may ask for it from any quality.
  let finishedLightAllowed = false;
  let storedFinishedLight = null, finishedLightMatches = false, finishedLightCheck = 0;
  let finishedLightSources = new Map();
  async function checkFinishedLight() {
    if (!finishedLightAllowed || !valid()) return;
    const check = ++finishedLightCheck;
    // This is the same source comparison as the Baked viewer. It does not
    // export a scene, change the house or start a job on an editor read.
    try {
      const response = await api('api/house/baked', {signal:halt.signal});
      const stored = response.ok ? await response.json() : null;
      let matches = false;
      if (stored && !Object.hasOwn(stored, 'fillRule')) {
        const [{readBakedLayoutSource}, {viewSourceKey}] = await Promise.all([
          import('../baked/stored_layout.js'), import('../baked/source_key.js')]);
        const source = viewSourceKey(view);
        const sources = finishedLightSources;
        if (!sources.has(stored.layout)) sources.set(stored.layout,
          readBakedLayoutSource(stored.layout, api, {signal:halt.signal}).catch(() => { sources.delete(stored.layout); return undefined; }));
        matches = source === await sources.get(stored.layout);
      }
      if (check !== finishedLightCheck || !valid()) return;
      storedFinishedLight = stored; finishedLightMatches = matches;
    } catch {
      if (check !== finishedLightCheck || !valid()) return;
      storedFinishedLight = null; finishedLightMatches = false;
    }
    showProgress();
  }
  let stopQueue = null, stopFinished = null, drawnRound = null;
  async function manualBake(force = false, finishedLight = false) {
    if (queuePosting) return;
    if (!background) return force ? controller.now() : controller.start();
    queuePosting = true; showProgress();
    try {
      if (finishedLight) await background.bakeFinishedLight(controller);
      else await background.bake(controller, force);
    }
    catch { /* The editor queue has reported the failed press. */ }
    finally { queuePosting = false; if (valid()) showProgress(); }
  }
  function showControls() {
    if (mode === 'readonly') {
      if (view.bakedViewer?.displayed) { strip?.remove(); strip = null; return; }
      if (viewerLighting?.pending()) return;
      const message = layerOverflow ? failure : pageReason() ? `Could not read baked lighting (${pageReason()}).` : '';
      if (!host || !parent || !interactive || !manifestRead || !missingManifest && !stale.length && !message) { strip?.remove(); strip = null; return; }
      if (!strip) {
        strip = document.createElement('span'); strip.id = 'twin-bake-status'; strip.setAttribute('role', 'status');
        host.append(strip);
      }
      strip.replaceChildren();
      if (missingManifest || stale.length) {
        const link = document.createElement('a'); link.href = base() + 'house/editor';
        link.textContent = missingManifest ? 'This house has no baked lighting yet. Bake and publish in the house editor.'
          : 'Lighting is out of date. Bake it in the house editor.'; strip.append(link);
      }
      if (message) { const note = document.createElement('span'); note.textContent = ' ' + message; strip.append(note); }
      return;
    }
    if (mode === 'manual') {
      if (!host || !interactive) return;
      if (!strip) {
        strip = document.createElement('span'); strip.id = 'twin-bake-controls';
        status = document.createElement('output'); status.setAttribute('role', 'status');
        meter = document.createElement('progress'); meter.setAttribute('aria-label', 'Baking lights');
        startButton = document.createElement('button'); startButton.type = 'button'; startButton.textContent = 'Bake lighting';
        startButton.addEventListener('click', () => manualBake());
        resumeButton = document.createElement('button'); resumeButton.type = 'button'; resumeButton.textContent = 'Resume';
        resumeButton.id = 'twin-bake-resume'; resumeButton.addEventListener('click', () => controller.resume());
        button = document.createElement('button'); button.type = 'button'; button.textContent = 'Re-bake all lighting';
        button.addEventListener('click', () => manualBake(true));
        strip.append(status, meter, startButton, resumeButton, button); host.append(strip);
        if (background) {
          if (background.bakeFinishedLight) {
            finishedLightButton = document.createElement('button');
            finishedLightButton.type = 'button';
            finishedLightButton.textContent = 'Bake finished light';
            finishedLightButton.addEventListener('click', () => manualBake(false, true));
            finishedLightNote = document.createElement('span');
            finishedLightNote.setAttribute('role', 'status');
            finishedLightNote.className = 'editor-bake-fallback';
            strip.append(finishedLightButton, finishedLightNote);
          }
          remoteCancel = document.createElement('button'); remoteCancel.type = 'button'; remoteCancel.textContent = 'Cancel';
          remoteCancel.addEventListener('click', async () => {
            const activeJob = background.active();
            const job = background.lightingJob ? background.lightingJob() : (activeJob?.kind === 'cooked' || activeJob?.for_cook ? null : activeJob);
            if (!job) return;
            try { await background.cancel(job.id); } catch { /* The queue has reported the failed cancel. */ }
          });
          remoteNote = document.createElement('span'); fallbackNote = document.createElement('span');
          remoteNote.setAttribute('role', 'status');
          fallbackNote.className = 'editor-bake-fallback';
          fallbackNote.textContent = 'No background runner connected; baking in this tab.';
          strip.append(remoteCancel, remoteNote, fallbackNote);
        }
      }
      return;
    }
    const actions = allowed || canBake && !permissionChecked && authPaused;
    if (!host || !canBake || permissionChecked && !allowed || !actions && !failure) {
      strip?.remove(); strip = status = button = resumeButton = legend = null;
      return;
    }
    if (!strip) {
      strip = document.createElement('fieldset'); strip.id = 'twin-bake-controls';
      legend = document.createElement('legend'); legend.textContent = 'Lighting';
      status = document.createElement('output'); status.setAttribute('role', 'status'); status.hidden = true;
      strip.append(legend, status); host.append(strip);
    }
    if (!actions) {
      button?.remove(); resumeButton?.remove(); button = resumeButton = null;
      return;
    }
    if (button) return;
    button = document.createElement('button'); button.type = 'button'; button.textContent = 'Re-bake all lighting';
    button.disabled = true; button.addEventListener('click', () => controller.now());
    resumeButton = document.createElement('button'); resumeButton.type = 'button'; resumeButton.textContent = 'Resume';
    resumeButton.id = 'twin-bake-resume'; resumeButton.addEventListener('click', () => controller.resume());
    strip.replaceChildren(legend, button, resumeButton, status);
  }
  function bakeProgress() {
    const next = baker.progress();
    return {...next, grid: next.grid.points ? next.grid : progress.grid};
  }
  function showProgress() {
    for (const l of lights) if (l.members) lightNames.set(l.device,
      l.members.map(id => lightNames.get(id) || id).join(' + '));
    showControls();
    if (!status) return;
    status.title = '';
    const message = failure || lightsReason || (pageReason() ? `Could not read baked lighting (${pageReason()}).` : '');
    status.hidden = mode !== 'manual' && !(running && progress.total) && !message;
    status.textContent = message ? message + (retryAt !== null ? ` Retrying in ${Math.max(0, Math.ceil((retryAt - Date.now()) / 1000))} s` : (!authPaused && manualWait ? ' Press Resume to continue.' : ''))
      : (running && progress.total ? `Baking lights ${progress.done} of ${progress.total}${progress.grid?.points ? ` · Grid ${progress.grid.points} points` : ''}` : '');
    if (mode === 'manual') {
      if (!message && !running) {
        const gridNote = formatBakeGridStatus(progress.grid);
        const upToDate = gridNote ? `Lighting is up to date · ${gridNote}` : 'Lighting is up to date';
        status.textContent = !['high', 'max'].includes(view.tier) ? `${finishedLightAllowed ? 'Bake lighting' : 'Baking'} needs High or Max quality`
          : disabledReason ? disabledReason
          : !permissionChecked ? 'Checking baked lighting…' : !allowed ? 'Only a parent can bake lighting'
          : !manifestRead || checkingPlants ? 'Checking baked lighting…'
          : plantReason ? `Lighting out of date · ${plantReason}`
          : legacyYard() ? 'This lighting was saved by an older version. One bake checks it.'
          : !lights.length ? 'Lighting is up to date'
          : stale.length || inspectOnly && editorManifest?.complete !== true ? editedRound ? 'Lighting out of date since your edits' : staleLightStatus(stale, lightNames, staleReasons).text
          : staleGrids.length ? staleLightStatus(staleGrids, lightNames, gridReasons, true).text : upToDate;
        if (!editedRound && (stale.length || staleGrids.length)) status.title = staleLightStatus(
          stale.length ? stale : staleGrids, lightNames, stale.length ? staleReasons : gridReasons).title;
      }
      if (blockReason) status.textContent = blockReason;
      meter.hidden = !running || !progress.total; meter.max = progress.total || 1; meter.value = progress.done;
      startButton.hidden = !allowed || !(legacyYard() || stale.length || staleGrids.length || inspectOnly && lights.length && editorManifest?.complete !== true) || running || !!failure || resumePending;
      startButton.disabled = !manifestRead || checkingPlants || authPaused || layerOverflow || !!blockReason;
      button.hidden = !allowed;
    }
    if (button) button.disabled = !allowed || !(atlas || inspectOnly && manifestRead) || running || authPaused || !!blockReason;
    if (resumeButton) { resumeButton.hidden = !(failure && (failureSource === 'bake' || authPaused)) && !resumePending || layerOverflow; resumeButton.disabled = running || !!blockReason; }
    if (mode === 'manual' && background && remoteCancel) {
      const activeJob = background.active();
      const job = background.lightingJob ? background.lightingJob() : (activeJob?.kind === 'cooked' || activeJob?.for_cook ? null : activeJob);
      drawnRound = background.round();
      if (job && !running) {
        status.textContent = job.cancel_requested ? cancelStatus(job)
          : job.state === 'queued' ? background.connected() ? job.kind === 'baked' ? 'Finished light queued on the PC' : 'Queued on the PC' : 'PC runner offline'
          : loadingBakeStatus(job.progress?.phase, job.progress) || (!job.progress?.total ? 'Starting on the PC'
          : `${job.progress.phase === 'Saving' ? 'Saving lighting on the PC' : 'Baking on the PC'}: ${job.progress.done || 0} of ${job.progress.total || 0}`);
        meter.hidden = job.state !== 'running' || !job.progress?.total;
        meter.max = job.progress?.total || 1; meter.value = job.progress?.done || 0;
        resumeButton.hidden = true;
      }
      remoteCancel.hidden = !job; remoteCancel.disabled = !!job?.cancel_requested;
      const result = background.result?.();
      remoteNote.textContent = job && job.round !== drawnRound
        ? 'Edit made: the PC bake will be replaced on the next Bake'
        : result?.kind !== 'cooked' && result?.round === drawnRound ? result?.text || '' : '';
      remoteNote.hidden = !remoteNote.textContent;
      fallbackNote.hidden = background.known?.() === false || background.connected() || !!job || !allowed || !!blockReason
        || !(stale.length || staleGrids.length || inspectOnly && lights.length && editorManifest?.complete !== true);
      if (finishedLightButton) {
        // The page falls silent while it works out the layout; its running job says enough.
        const reason = job?.kind === 'baked' && job.state === 'running' ? '' : background.finishedLightReason();
        finishedLightButton.hidden = !finishedLightAllowed;
        finishedLightButton.disabled = !!reason || running || queuePosting || !!blockReason ||
          (job?.kind === 'baked' && job.round === drawnRound);
        finishedLightNote.textContent = finishedLightUpgradeNote(reason, storedFinishedLight, finishedLightMatches);
        finishedLightNote.hidden = !finishedLightAllowed || !finishedLightNote.textContent;
      }
      startButton.disabled ||= queuePosting; button.disabled ||= queuePosting;
    }
  }
  async function idle() {
    while (valid() && (paused() || !view.ready || view.yardSettling || blockReason)) {
      if (running && blockReason) throw new Error(blockReason);
      await sleep(50);
    }
    if (!valid()) throw new Error('The bake round changed.');
    if (view.yardError) throw view.yardError;
    if (!unattended && !document.hidden && globalThis.requestIdleCallback) {
      await new Promise(resolve => requestIdleCallback(resolve, { timeout: 100 }));
    } else await yieldTask();
    if (!valid()) throw new Error('The bake round changed.');
    if (paused()) return idle();
  }
  // A member of a shared channel (shareColocated) is driven by its own id; its slot is the group's.
  const groupOf = id => lights.find(l => l.members && sharedLightMembers(l.device).includes(id));
  // Animation writes only the existing tint/fill metadata texels. Keep persisted
  // steady tints and reflection capture scheduling out of the per-frame path.
  const frameTints = new Map();
  function light(device, rgb, intensity, {frame = false} = {}) {
    // A shared slot's own id (the runtime clearing or replaying a slot) recomputes from its
    // members; it never stores a tint that would later overwrite their sum.
    const own = lights.find(l => l.device === device && l.members);
    if (frame) frameTints.set(device, {rgb, intensity});
    else frameTints.delete(device);
    if (!own && !frame) {
      const previous = tints.get(device);
      if (!previous || previous.intensity !== intensity || previous.rgb.some((v,i) => v !== rgb[i])) view.reflectionsChanged?.('lamp');
      tints.set(device, { rgb: [...rgb], intensity });
    }
    const group = own || groupOf(device), slotId = group ? group.device : device;
    const s = packed?.slots[slotId];
    if (!s || !uniforms) return;
    const on = fresh.has(slotId);
    // The slot carries the sum of its members' linear colours.
    const tint = group ? tintSum(sharedLightMembers(group.device).map(id => frameTints.get(id) || tints.get(id)).filter(Boolean), on)
      : tintSum([{ rgb, intensity }], on);
    models?.setTint(slotId, tint, {frame});
    if (uniforms.lmChartMode) setLightTintColor(uniforms, 0, lights.findIndex(l => l.device === slotId), tint);
    else for (const room of s.receivers || [s.room]) setLightTintColor(uniforms, room, s.bank * 2 + s.channel, tint);
  }
  function regions() {
    // A column per bank, a row per room; the fills sit below the rooms (lightmap_material.js).
    const width = Math.max(1, packed.banks.length), t = roomRegions(packed.banks.length, atlas.room.rooms.length);
    packed.banks.forEach((bank, b) => bank.rooms.forEach(({ room, sourceRegion, region }) => {
      t.image.data.set([(region.x - sourceRegion.x) / layout.room.page,
        (region.y - sourceRegion.y) / layout.room.page, bankBase[b] + Math.max(0, layers[b].indexOf(region.page)), 0], (room * width + b) * 4);
    }));
    t.needsUpdate = true; return t;
  }
  let patchRound = 0;
  let patchInstalling = false;
  let patchAbort = null, settleStagedPages = null;
  async function patch(pagesReady) {
    // The editor keeps its own Day/Night/Now/Unlit and selection materials.
    // Its bake publishes to viewers without replacing those edit-time materials.
    if (!display) return;
    if (patched) return;
    patched = true;
    const mine = ++patchRound, materials = new Set();
    // Atlas attributes exist only on covered meshes. Give those meshes their own
    // materials; props sharing a kit material must not sample uninitialised UVs.
    for (const m of covered(root)) {
      const original = m.material, material = original.clone();
      rememberLightingMaterial(material, original);
      if (original.userData.fireEmbers) {
        material.userData.fireEmbers = original.userData.fireEmbers;
        material.onBeforeCompile = original.onBeforeCompile;
        material.customProgramCacheKey = original.customProgramCacheKey;
        material.onBeforeRender = original.onBeforeRender;
      }
      view.prepareViewingMaterial?.(original, material);
      m.material = material; clones.push({ mesh: m, original, material }); materials.add(material);
    }
    patchLightmaps([...materials], pages, uniforms);
    patchWindows();
    const shown = clones.slice();
    if (viewerLighting) {
      const apply = useBake => {
        for (const {mesh, original, material} of shown) mesh.material = useBake ? material : original;
      };
      const receivers = new Map(shown.map(({mesh, material}) => [mesh, material]));
      apply(false); patchInstalling = true;
      const abort = patchAbort = new AbortController();
      try {
        await viewerLighting.install((_set, {signal}) => {
          if (!valid() || mine !== patchRound) return;
          if (view.warmViewerObjects) return view.compileBehind({signal, materials:receivers,
            include:mesh => receivers.has(mesh), priority:ProgramPriority.bake});
          apply(true);
          try { return view.compileBehind({signal, include:mesh => receivers.has(mesh)}); }
          finally { apply(false); }
        }, () => {
          if (!valid() || mine !== patchRound) return false;
          patchInstalling = false;
          apply(true);
          view.live?.syncLighting?.();
        }, {signal:AbortSignal.any([halt.signal, abort.signal]), pagesReady});
      } catch (error) {
        if (mine === patchRound) { unpatch(); manifestText = null; }
        throw error;
      } finally {
        if (patchAbort === abort) patchAbort = null;
        if (mine === patchRound) patchInstalling = false;
      }
      return;
    }
    // The lightmapped programs compile off the main thread before a frame draws
    // them; the unlit materials stay on screen meanwhile. A first draw compiles
    // synchronously, which froze the page for seconds on a full house.
    const ready = view.compileBehind ? view.compileBehind() : view.renderer3.compileAsync?.(view.scene, view.camera);
    if (!ready) return;
    for (const { mesh, original } of shown) mesh.material = original;
    await ready.catch(() => {});
    if (mine !== patchRound || !patched) return;
    for (const { mesh, material } of shown) mesh.material = material;
  }
  function unpatch() {
    const drawn = viewerLighting && clones.some(({mesh, material}) => mesh.material === material);
    if (drawn) viewerLighting.restoreOriginals?.();
    ++patchRound;
    patchAbort?.abort(); patchAbort = null;
    settleStagedPages?.(false); settleStagedPages = null;
    for (const { mesh, original, material } of clones) { if (mesh.material === material) mesh.material = original; material.dispose(); }
    clones.length = 0; patched = patchInstalling = false;
    return drawn;
  }
  function patchWindows() {
    // Charts by room, and each chart mesh's inverse matrix once (M2).
    const byRoom = new Map(), inverse = new Map();
    for (const chart of atlas.room.charts) {
      if (!byRoom.has(chart.room)) byRoom.set(chart.room, []);
      byRoom.get(chart.room).push(chart);
    }
    const invert = mesh => {
      let m = inverse.get(mesh);
      if (!m) { m = mesh.matrixWorld.clone().invert(); inverse.set(mesh, m); }
      return m;
    };
    const triangle = new THREE.Triangle(), point = new THREE.Vector3(), bary = new THREE.Vector3();
    const normal = new THREE.Vector3(), local = new THREE.Vector3();
    function windowSample(centre, room, paneNormal) {
      if (room < 0) return null;
      let closest = Infinity, uv = null, chartId = -1;
      for (const chart of byRoom.get(room) || []) {
        const g = chart.mesh.geometry, pos = g.attributes.position, tex = g.attributes.uv3;
        local.copy(centre).applyMatrix4(invert(chart.mesh));
        for (const face of chart.faces) {
          const index = face * 3;
          triangle.a.fromBufferAttribute(pos, index); triangle.b.fromBufferAttribute(pos, index + 1); triangle.c.fromBufferAttribute(pos, index + 2);
          // Prefer the inside wall around the pane over its thin side reveal.
          triangle.getNormal(normal).transformDirection(chart.mesh.matrixWorld);
          if (Math.abs(normal.dot(paneNormal)) < .7) continue;
          triangle.closestPointToPoint(local, point);
          const distance = point.distanceToSquared(local);
          if (distance >= closest) continue;
          closest = distance; triangle.getBarycoord(point, bary);
          chartId = chart.id;
          uv = [0, 1].map(k => bary.x * tex.array[index * 2 + k] +
            bary.y * tex.array[(index + 1) * 2 + k] + bary.z * tex.array[(index + 2) * 2 + k]);
        }
      }
      return uv ? {uv, chartId} : null;
    }
    root.updateMatrixWorld(true);
    root.traverse(mesh => {
      if (!mesh.isMesh || mesh.material?.name !== 'glass' || mesh.layers.isEnabled(31)) return;
      let buildingId;
      for (let p = mesh; p && !buildingId; p = p.parent) buildingId = p.userData.buildingId;
      const building = round.buildings.find(b => b.id === buildingId); if (!building) return;
      if (mesh.geometry.index) mesh.geometry = mesh.geometry.toNonIndexed();
      const pos = mesh.geometry.attributes.position, owners = new Float32Array(pos.count).fill(-1), p = new THREE.Vector3();
      const glowUV = new Float32Array(pos.count * 2);
      const angle = -(building.rotation || 0) * Math.PI / 180;
      const centre = new THREE.Vector3(), paneNormal = new THREE.Vector3(), pane = new THREE.Triangle();
      for (let i = 0; i < pos.count; i += 3) {
        centre.set(0, 0, 0);
        for (let k = 0; k < 3; k++) centre.add(p.fromBufferAttribute(pos, i + k));
        centre.multiplyScalar(1 / 3).applyMatrix4(mesh.matrixWorld);
        const dx = centre.x / FT - (building.position?.[0] || 0), dy = -centre.z / FT - (building.position?.[1] || 0);
        const x = Math.cos(angle) * dx - Math.sin(angle) * dy, y = Math.sin(angle) * dx + Math.cos(angle) * dy;
        const height = centre.y / FT - (building.base || 0) - buildingGround(round, building);
        const room = building.rooms.find(r => {
          const level = building.levels.find(l => l.id === r.level);
          return level && height >= level.elevation + (r.floor_offset_ft || 0) && height <= level.elevation + level.ceiling &&
            [[0, 0], [.5, 0], [-.5, 0], [0, .5], [0, -.5]].some(([a, b]) => contains(r.polygon, [x + a, y + b]));
        });
        const owner = atlas.room.rooms.findIndex(r => r.building === buildingId && r.id === room?.id);
        pane.a.fromBufferAttribute(pos, i); pane.b.fromBufferAttribute(pos, i + 1); pane.c.fromBufferAttribute(pos, i + 2);
        pane.getNormal(paneNormal).transformDirection(mesh.matrixWorld);
        const sample = windowSample(centre, owner, paneNormal);
        if (sample) {
          owners.fill(uniforms.lmChartMode ? sample.chartId : owner, i, i + 3);
          for (let k = 0; k < 3; k++) glowUV.set(sample.uv, (i + k) * 2);
        }
      }
      mesh.geometry.setAttribute('glowRoom', new THREE.BufferAttribute(owners, 1));
      mesh.geometry.setAttribute('glowUV', new THREE.BufferAttribute(glowUV, 2));
      const original = mesh.material, material = original.clone(); mesh.material = material;
      rememberLightingMaterial(material, original);
      view.prepareViewingMaterial?.(original, material);
      clones.push({ mesh, original, material });
      patchWindowGlow(material, pages, uniforms);
    });
  }
  function setSources(manifest = null) {
    // Each slot's light, where its shadowmask was rendered from (the shader's falloff and N.L).
    const exact = exactRects(lights, view.renderTier ?? view.tier);
    lights.forEach((input, index) => {
      const l = packed.lights[index], s = packed.slots[l.device]; if (!s) return;
      const { source, range } = bakedLightSource(view.plan, input);
      // Only the baker's published scale can decode a sum channel.
      const slotLight = l.kind === 3 ? {...l, scale: manifest?.lights[l.device]?.scale ?? 1} : l;
      if (uniforms.lmChartMode) setLightSource(uniforms, 0, index, source, range, l.kind || 0, slotLight, exact.has(l.device));
      else for (const room of s.receivers || [s.room]) setLightSource(uniforms, room, s.bank * 2 + s.channel, source, range, l.kind || 0, slotLight, exact.has(l.device));
    });
  }
  function layoutFromReceipt(list, manifest, receipt) {
    if (!displayOnly || !manifest || !lightsConfirmed || !recordsConfirmed) return null;
    const saved = manifestBakeLayout(atlas, layout, list, manifest, receipt.key, view, records);
    layoutReceipt = {text: receipt.text, lighting: view.lighting,
      inputsMatch: !!saved || viewerBakeInputsMatch(manifest, view)};
    return saved;
  }
  // The light list's layout: banks, layers, tints and the blank arrays it draws from.
  function prepare(list, history = packed?.ownership, manifest = null, next = null) {
    models?.update([]).catch(reportError);
    unpatch();
    for (const t of textures) t.dispose();
    textures.clear();
    if (uniforms) for (const name of ['lmTints', 'lmRegions']) uniforms[name]?.value.dispose();
    pages = uniforms = null;
    etags.clear(); present.clear(); pageErrors.clear(); manifestText = null; fresh.clear();
    lights = list; lightsKey = JSON.stringify(list);
    packed = next || layoutFor(atlas, layout, lights, history, manifest?.lights, records, view.materialManifest);
    if (packed.banks.some(b => b.chartPacking)) applyChartIndices(atlas);
    // A bank page no placed light writes to (bank zero reserves unlit rooms,
    // Ruling B12) is never fetched or held on the GPU. All lit pages share one
    // array, ordered by bank then page; lmRegions carries the merged layer.
    layers = packed.banks.map((b, i) => [...new Set(Object.values(packed.entries).flatMap(e => e.pages || [e.page]).map(p => p - packed.offsets[i])
      .filter(p => p >= 0 && p < b.pages))].sort((a, c) => a - c));
    bankBase = bankLayerBases(layers);
    const layerCount = layers.reduce((n, list) => n + list.length, 0);
    const gl = view.renderer3.getContext?.();
    const maxLayers = gl?.getParameter?.(gl.MAX_ARRAY_TEXTURE_LAYERS) ?? 256;
    if (layerOverflow && layerCount <= maxLayers) { failure = ''; errorReason = null; }
    layerOverflow = layerCount > maxLayers;
    stale = lights.map(l => l.device);
    if (layerOverflow) {
      // Never split into more samplers or draw a partial bake. The live rig
      // already handles stale lights on every tier, including read-only panels.
      errorReason = `Baked lighting needs ${layerCount} array layers; this GPU supports ${maxLayers}. Using real-time lighting.`;
      failure = errorReason; retained = null;
      viewerLighting?.fallback();
      Promise.resolve(view.live?.refresh?.()).catch(reportError);
      view.reflectionsChanged?.(); view.render(); showProgress();
      return;
    }
    if (inspectOnly) return; // The editor never draws or transcodes stored pages.
    uniforms = packed.banks.some(b => b.chartPacking)
      ? chartLightmapUniforms(atlas.room.charts.length, packed, lights, layout.room.page, layers)
      : lightmapUniforms(atlas.room.rooms.length, Math.max(2, packed.banks.length * 2), {fixtures: needsFixtureShader(lights)});
    if (!uniforms.lmRegions) uniforms.lmRegions = { value: regions() };
    uniforms.lmEnabled = lightingVisible;
    const roomFormat = pickTranscode(view.renderer3.extensions, 2);
    // Keep the texture-list hook shape, now with exactly one physical array.
    // Empty banks cost no layers; an entirely empty bake needs one tiny placeholder.
    pages = { banks: [blankArray(layerCount, roomFormat, layerCount ? layout.room.page : 4)],
      bankBase, bankLayers: layers.map(list => list.length) };
    pages.banks.forEach(t => textures.add(t));
    setSources();
    if(retained?.key===atlas.key && JSON.stringify(retained.layers)===JSON.stringify(layers) &&
        retained.banks.length===pages.banks.length && retained.banks.every((t,i)=>t.format===pages.banks[i].format &&
          t.image.width===pages.banks[i].image.width && t.image.depth===pages.banks[i].image.depth)) {
      retained.banks.forEach((t,i)=>{t.mipmaps.forEach((m,j)=>pages.banks[i].mipmaps[j].data.set(m.data));pages.banks[i].needsUpdate=true;});
      for(const p of retained.present){present.add(p);preservePages.add(p);}
      for(const [p,e] of retained.etags)etags.set(p,e);
      pageManifest=retained.manifest;
    }
    retained=null; // The new arrays now own the bytes; release the stopped controller's copy.
    stale = lights.map(l => l.device);
    for (const [id, tint] of tints) light(id, tint.rgb, tint.intensity);
  }
  // The room fill each baked light published with its pages (baker.js), onto the slots
  // that light owns. A light with no fill (none reached its room) adds none.
  function fills(m) {
    clearFills(uniforms);
    const banks = Math.max(1, packed.banks.length);
    for (const l of lights) {
      const fill = m.lights[l.device]?.fill, s = packed.slots[l.device];
      if (!fill || !s) continue;
      if (uniforms.lmChartMode) for (const a of s.assignments || []) {
        const value = fill[atlas.room.charts[a.chart]?.room];
        if (value) setChartFill(uniforms, a.chart, a.bank, banks, a.channel, value);
      } else for (const room of s.receivers || [s.room]) if (fill[room]) setRoomFill(uniforms, room, s.bank * 2 + s.channel, fill[room]);
    }
  }
  function locate(p) {
    for (let i = 0; i < layers.length; i++) {
      const layer = layers[i].indexOf(p - packed.offsets[i]);
      if (layer >= 0) return { texture: pages.banks[0], layer: bankBase[i] + layer };
    }
    return null;
  }
  // null: no bake for this key (404); undefined: the server could not say (keep what is drawn).
  async function readManifest(key) {
    if (plantAccessPending()) return undefined;
    const read = async signal => {
      const r = await api(`api/house/bakes/${key}`, signal ? {signal} : undefined);
      if (r.status === 404) return null;
      if (!r.ok) throw bakeHTTPError('Could not read the bake manifest', r.status);
      return r.text();
    };
    return displayOnly ? readWithDeadline(30000, halt.signal, read) : read();
  }
  async function loadEditorPages() {
    let latest;
    if (atlas) {
      // A pressed run has already discovered this plan's exact key. Another
      // desk publishing an older key must not hide its completed manifest.
      const text = await readManifest(atlas.key);
      latest = typeof text === 'string' ? {key: atlas.key, manifest: JSON.parse(text)} : null;
    } else {
      const response = await api('api/house/bakes');
      if (!response.ok) throw bakeHTTPError('Could not read the bake manifest', response.status);
      latest = await response.json();
    }
    if (!valid()) return;
    const mine = generation;
    const m = latest?.manifest, text = JSON.stringify(latest);
    const layoutHash = gridLayout(round).hash;
    editorKey = latest?.key || null; editorManifest = m;
    serverPlantsCurrent = latest?.plantRevisionsCurrent;
    if (text !== manifestText || !manifestRead) {
      present.clear(); pageErrors.clear();
      presentGrids.clear();
      for (const e of Object.values(m?.lights || {})) {
        if (!e.grid || e.gridLayout !== layoutHash || e.gridRule !== GRID_MASK_RULE) continue;
        const r = await api(`api/house/bakes/${editorKey}/grid/${e.grid}.bin`, {headers:{'If-None-Match':'*'}});
        if (!valid() || mine !== generation) return;
        if (r.status === 304 || r.ok) presentGrids.add(e.grid);
        else if (r.status !== 404) throw bakeHTTPError('Could not check the lighting grid', r.status);
      }
      for (const p of new Set(Object.values(m?.lights || {}).flatMap(e => e.pages || [e.page]))) {
        const saved = m?.pageIntegrity?.[p];
        // Unsigned legacy pages remain conservatively stale until a press.
        // Even those checks never download/decode/transcode page bytes here.
        if (!saved) continue;
        const r = await api(`api/house/bakes/${editorKey}/${p}.png`, { headers: { 'If-None-Match': '*' } });
        if (!valid() || mine !== generation) return;
        if (r.status !== 304 && !r.ok && r.status !== 404) throw bakeHTTPError('Could not read the lightmap page', r.status);
        if (r.status === 404) continue;
        const header = r.headers.get('X-Bake-Size');
        const damage = pageDamage(m, p, r.headers.get('X-Bake-Digest') || r.headers.get('etag'), header == null ? null : Number(header));
        if (damage) pageErrors.set(p, damage); else present.add(p);
      }
    }
    editorFreshness(m, layoutHash);
    manifestText = text; manifestRead = true; showProgress();
  }
  // Old rounds/manifests retain round-based freshness until a pressed bake.
  const lightingChanged = m => !!m && (m.lighting && view.lighting
    ? m.lighting !== view.lighting : m.round !== (view.round ?? null));
  function editorFreshness(m, layoutHash = gridLayout(round).hash) {
    const cheap = cheapSignatures(lights, m?.ownership, m?.lights);
    const copies = placedCopies(round, records), modelInputs = copyInputs(records, view.materialManifest);
    editedRound = lightingChanged(m);
    checkingPlants = view.plantSpeciesLoaded === false || view.plantMixesLoaded === false;
    plantReason = !m || checkingPlants ? '' : m.plantRevisions === undefined
      ? usesPlantCatalogue(round) ? 'Plants may have changed since this bake' : ''
      : serverPlantsCurrent === false || !samePlantRevisions(m.plantRevisions, plantRevisions(round)) ? 'A plant or bed mix changed' : '';
    const currentInputs = !editedRound && !materialDirty && !plantReason && !checkingPlants && sameKeyInputs(m?.keyInputs, keyInputs(view));
    fresh.clear(); stale = []; staleGrids = []; staleReasons.clear(); gridReasons.clear();
    for (const l of lights) {
      const e = m?.lights?.[l.device];
      const result = lightFreshness({light: l, entry: e, manifest: m, cheap: cheap[l.device], currentInputs,
        occluders: lightOccluders(round, l, copies, modelInputs), present, pageErrors,
        gridLayout: layoutHash, presentGrids});
      if (result.fresh && e) fresh.add(l.device);
      if (!result.fresh || plantReason) {
        stale.push(l.device); staleReasons.set(l.device, plantReason || result.reason);
      }
      else if (!result.gridFresh) { staleGrids.push(l.device); gridReasons.set(l.device, result.reason); }
    }
    resumePending = !!m?.forceRound;
    if (!running) progress = { done: lights.length - stale.length, total: lights.length, grid: progress.grid };
    showProgress();
  }
  let readingPages = null;
  function loadPages(verify = false) {
    if (!displayOnly || verify) return readPages(verify);
    return readingPages ||= readPages(false).finally(() => {
      if (settleStagedPages) unpatch();
      readingPages = pageProgress = null;
    });
  }
  async function readPages(verify) {
    if (inspectOnly) return loadEditorPages();
    if (!valid() || !pages) return;
    const key = atlas.key;
    const text = await readManifest(key); if (!valid() || text === undefined) return;
    manifestRead = true;
    if (text === null) {
      layoutReceipt = null;
      noManifest(atlas.key);
      if (manifestText === null && !present.size && !fresh.size) { showProgress(); return; }
      for (const id of fresh) light(id, [0, 0, 0], 0);
      for (const p of present) { const at = locate(p); if (at) writeLayer(at.texture, at.layer, null); }
      fresh.clear(); present.clear(); etags.clear(); pageErrors.clear(); unpublished.clear(); manifestText = null; resumePending = false;
      models?.update(fresh, {key:atlas.key, lights:{}}).catch(reportError);
      stale = lights.map(l => l.device); view.reflectionsChanged?.(); view.render();
      showProgress();
      return;
    }
    missingManifest = false;
    let m = JSON.parse(text);
    // A reopened panel or another desk's publication adopts the persisted
    // channels. Never reset survivors to a fresh assignment on reload/poll.
    const retryReceipt = displayOnly && lightsConfirmed && recordsConfirmed &&
      (layoutReceipt?.text !== text || layoutReceipt.lighting !== view.lighting ||
        layoutReceipt.inputsMatch !== viewerBakeInputsMatch(m, view));
    const saved = retryReceipt ? layoutFromReceipt(lights, m, {key, text}) : null;
    if (packed.fromManifest && retryReceipt && !saved) invalidateMaterialReach(atlas.room);
    if(saved || packed.fromManifest && retryReceipt ||
      !packed.fromManifest && text!==manifestText && (packed.ownershipReset || m.ownership && !sameSlots(m.ownership,packed.ownership) ||
      packed.lights.some(l=>l.kind===3 && l.scale!==m.lights[l.device]?.scale))) {
      // Held bytes were encoded with the previous scale. Do not mark them
      // fresh under a new scale if its replacement page is offline or damaged.
      for (const l of packed.lights) if (l.kind === 3 && l.scale !== m.lights[l.device]?.scale)
        for (const p of packed.entries[l.device]?.pages || []) { present.delete(p); etags.delete(p); }
      const history = m.ownership || packed.ownership;
      const next = saved || layoutFor(atlas,layout,lights,history,m.lights,records,view.materialManifest);
      if(!sameSlots(next.ownership,packed.ownership)) prepare(lights,m.ownership,m,next);
      else {
        packed=next;
        if (retryReceipt) manifestText = null;
      }
    }
    if (!pages) return; // A new ownership layout may exceed the GPU's layer limit.
    if(packed.ownershipReset)m={...m,lights:{}};
    let changed = text !== manifestText;
    manifestText = text;
    const wanted = new Set();
    layers.forEach((list, i) => list.forEach(p => wanted.add(packed.offsets[i] + p)));
    const ordered = [...wanted].sort((a, c) => a - c).filter(p =>
      verify || !preservePages.has(p) || !present.has(p) || pageSignature(pageManifest,p)!==pageSignature(m,p));
    if (displayOnly) pageProgress = {done:0, total:ordered.length};
    let staged = null, releaseStage = null;
    if (viewerLighting && view.warmViewerObjects && !verify && !patched && wanted.size) {
      const ready = new Promise(resolve => { releaseStage = settleStagedPages = resolve; });
      staged = patch(ready).then(() => ({}), error => ({error}));
    }
    const width = displayOnly && !verify ? 4 : 1;
    const pageReads = width > 1 ? new AbortController() : null;
    const stopReads = () => pageReads?.abort();
    if (pageReads) halt.signal.addEventListener('abort', stopReads, {once:true, signal:pageReads.signal});
    const read = async p => {
      const etag = etags.get(p), at = locate(p);
      const headers = etag ? {'If-None-Match': etag} : {};
      const request = signal => api(`api/house/bakes/${key}/${p}.png`, signal ? {headers, signal} : {headers});
      const load = async (signal, progress) => {
        const r = await request(signal);
        if (!r.ok || !valid()) return {r};
        return {r, buffer:await readDownload(r, signal, progress)};
      };
      const {r, buffer} = displayOnly ? await readWithDeadline(60000, pageReads?.signal || halt.signal, load)
        : {r:await request(pageReads?.signal)};
      if (!r.ok || !valid()) return {r, at};
      let matched = false;
      try {
        const bytes = new Uint8Array(buffer ?? await r.arrayBuffer());
        const digest = r.headers.get('X-Bake-Digest') || r.headers.get('etag');
        const damage = pageDamage(m, p, digest, bytes.length);
        matched = !damage;
        const data = damage || !valid() || pageReads?.signal.aborted ? null : await codec.transcode(bytes, at.texture.format);
        return {r, at, size:bytes.length, digest, damage, data};
      } catch (error) { return {r, at, error, matched}; }
    };
    const reads = new Map();
    let next = 0;
    for (let index = 0; index < ordered.length; index++) {
      while (next < ordered.length && next < index + width) {
        const p = ordered[next++];
        // A later fetch can reject first. Observe it now, then handle it only
        // when its page reaches the same position as in a serial read.
        reads.set(p, read(p).catch(error => ({fetchError:error})));
      }
      const p = ordered[index];
      const {r, at, size, digest, damage, data, error, matched, fetchError} = await reads.get(p);
      if (displayOnly) pageProgress.done = index + 1;
      reads.delete(p);
      if (!valid()) { stopReads(); return; }
      if (staged && releaseStage !== settleStagedPages) {
        stopReads();
        const {error} = await staged;
        if (error) throw error;
        return;
      }
      if (fetchError) {
        stopReads();
        if (offline.has(fetchError)) {
          networkOffline = true;
          manifestText = null; // The retry must finish adopting any pages already received.
        }
        throw fetchError;
      }
      if (r.status === 304) {
        const size = r.headers.get('X-Bake-Size');
        const damage = pageDamage(m, p, r.headers.get('X-Bake-Digest') || r.headers.get('etag'), size == null ? null : Number(size));
        if (damage) {
          pageErrors.set(p, damage); etags.delete(p);
          if (present.delete(p)) writeLayer(at.texture, at.layer, null);
          changed = true;
        }
        continue;
      }
      if (verify && m.complete && !r.ok) {
        if (r.status === 404) throw new Error(`Lightmap page ${p}: missing stored page`);
        throw bakeHTTPError(`Could not verify lightmap page ${p}`, r.status);
      }
      if (r.status === 404) {
        if (present.has(p)) { writeLayer(at.texture, at.layer, null); present.delete(p); changed = true; }
        etags.delete(p); unpublished.delete(p); continue;
      }
      if (!r.ok) continue;     // offline: keep the last complete page
      try {
        if (error) { if (matched) unpublished.delete(p); throw error; }
        if (damage) {
          // A desk stores its pages before the manifest that names them. A newer
          // page under the manifest this desk holds is a publication in flight:
          // keep the last complete page, which matches this manifest, and ask
          // again on the next poll. The same mismatch under the same manifest is damage.
          const prior = unpublished.get(p);
          if (!verify && present.has(p) && !(prior && prior.text === text && prior.digest === digest && prior.size === size)) {
            unpublished.set(p, { text, digest, size });
            continue;
          }
          throw new Error('damaged stored page');
        }
        unpublished.delete(p);
        writeLayer(at.texture, at.layer, data); present.add(p); etags.set(p, r.headers.get('etag')); changed = true;
        viewerLighting?.found();
        if (pageErrors.delete(p)) showProgress();
      } catch (error) {
        // A damaged page keeps its lights real-time; a broken build stays visible.
        if (!pageErrors.has(p)) {
          pageErrors.set(p, `Lightmap page ${p}: ${error.message || error}`);
          console.error('House lighting bake failed:', error); showProgress();
        }
        if (present.has(p)) { writeLayer(at.texture, at.layer, null); present.delete(p); changed = true; }
        etags.delete(p);
      }
    }
    stopReads();
    pageProgress = null;
    // An unchanged manifest and every page 304: nothing to rebuild, upload or redraw (I2).
    if (!valid()) return;
    if (!changed) { models?.update(fresh).catch(reportError); return; }
    const previous = [...fresh]; fresh.clear();
    // The receipt path already checked cheap stamps and only assigned keys to
    // proved channels. The exact path checks actual keys independently of stamps.
    const cheap = packed.cheap || cheapSignatures(lights, m.ownership, m.lights);
    for (const l of lights) {
      const e = packed.entries[l.device], stored = m.lights[l.device];
      if (e?.key && (l.kind !== 3 || e.scale > 0) && matchesEntry(e, stored) && e.pages.every(p => present.has(p))) fresh.add(l.device);
    }
    resumePending = !!m.forceRound;
    stale = lights.filter(l => !(!packed.entries[l.device] && realtimeCurrent(m, l.device, cheap[l.device], realtimeReason(packed, l.device))) &&
      (!fresh.has(l.device) || resumePending && m.lights[l.device]?.forceRound !== m.forceRound)).map(l => l.device);
    if (mode === 'manual' && !running) progress = { done: lights.length - stale.length, total: lights.length, grid: progress.grid };
    showProgress();
    pageManifest=m;
    if(!stale.length)preservePages.clear();
    setSources(m);fills(m);
    if (staged) {
      if (!present.size) unpatch();
      else {
        viewerLighting.arrived();
        releaseStage(true);
        settleStagedPages = null;
        const {error} = await staged;
        if (error) throw error;
      }
    } else if (present.size) await patch();
    if (!valid()) return;
    if (!present.size) viewerLighting?.fallback();
    showControls();
    if (display) {
      const manifest = {...m, key:atlas.key};
      if (!models) {
        models = mountModelLighting(view, {manifest, layout:gridLayout(round), fresh, tints, api, lights, enabled: lightingVisible});
        view.gridDebug?.attach?.(models);
      }
      models.update(fresh, manifest, lights).catch(reportError);
    }
    for (const id of previous) if (!fresh.has(id)) light(id, [0, 0, 0], 0);
    for (const [id, tint] of tints) light(id, tint.rgb, tint.intensity);

    // Refresh the pool selection as soon as a light becomes fresh.
    await view.live?.refresh?.();
    view.reflectionsChanged?.();
    view.render();
  }
  function confirmLights(liveLayout) {
    if (liveLayout) {
      lightNames.clear();
      for (const marker of [...lightMarkers(liveLayout), ...(liveLayout.devices || [])]) {
        const name = marker.name || marker.friendly_name;
        if (!name) continue;
        lightNames.set(marker.device_id, name);
        for (const id of [marker.entity_id, ...(marker.entities || [])]) if (id) lightNames.set(id, name);
      }
      for (const b of round?.buildings || []) for (const item of [
        ...(b.items || []), ...(b.fixtures || []), ...(b.lights || []), ...(b.anchors || [])])
        if (item.name) lightNames.set(`object:${b.id}:${item.id}`, item.name);
      const site = round?.site || {};
      for (const rows of Object.values(site)) if (Array.isArray(rows))
        for (const item of rows) if (item?.id && item.name) lightNames.set(`object:${item.id}`, item.name);
      // twin_yard.js tags furniture/imported planting lamps as site:<id> and fire-pit lamps as fire_pit:<id>.
      for (const item of [...(site.furniture || []), ...(site.planting || []).filter(p => p.asset?.startsWith('import-'))])
        if (item?.id && item.name) lightNames.set(`object:site:${item.id}`, item.name);
      for (const [index, pit] of sitePieces(site.fire_pit).entries())
        if (pit.name) lightNames.set(`object:fire_pit:${pit.id || index}`, pit.name);
      root.traverse(mesh => {
        for (const mat of [].concat(mesh.material || [])) {
          const object = mat.userData?.objectLight;
          if (object?.name) lightNames.set('object:' + object.id, object.name);
        }
      });
    }
    // Zero lamps is meaningful only when the live layout is authoritative.
    const confirmed = !!liveLayout && liveLayout.available !== false;
    if (confirmed && !lightsConfirmed) layoutReceipt = null;
    lightsConfirmed = confirmed;
    lightsReason = lightsConfirmed ? '' : 'Home Assistant is not connected; lamps unknown';
    return liveLayout;
  }
  async function readLightLayout() {
    try {
      const read = async signal => {
        const response = await api(withDraft('api/house/live'), signal ? {signal} : undefined);
        return response.ok ? response.json() : null;
      };
      return confirmLights(await (displayOnly ? readWithDeadline(30000, halt.signal, read) : read()));
    } catch (error) { confirmLights(null); throw error; }
  }
  // Whoever withdraws a request withdraws its re-bake too, or the next ordinary press would force every lamp.
  // A re-bake already recorded in the saved manifest still resumes from there.
  function abandonRequest() {
    ++abandoned; requested = pendingForce = pendingRun = false; forceIntent = forceRound; clearRetry();
  }
  function failLocalPress(error) {
    const press = localPress; localPress = null;
    if (press?.generation === generation) press.report({state: 'failed', error});
  }
  // M3: a light placed or moved while the view is open follows the live layer's layout.
  async function relight() {
    if (mode === 'manual' && paused()) return;
    const liveLayout = view.live?.layout?.();
    let layoutNow = liveLayout ? confirmLights(liveLayout) : null;
    if (!layoutNow && (mode === 'manual' || displayOnly && !lightsConfirmed)) layoutNow = await readLightLayout();
    if (mode === 'manual') await idle();
    if (!lightsConfirmed) { showProgress(); return; }
    if (!layoutNow || !(atlas || pending || inspectOnly)) return;
    const next = bakeLights(layoutNow, root, round);
    if (JSON.stringify(next) === lightsKey) return;
    failLocalPress('A lamp changed during the bake. Press Bake lighting again.');
    ++generation;
    if (running) { pendingRun = automatic; baker?.cancel(); }
    if (!automatic) abandonRequest();
    if (inspectOnly) { lights = next; lightsKey = JSON.stringify(next); return; }
    const text=await readManifest(atlas.key);if(!valid())return;
    const manifest=typeof text==='string'?JSON.parse(text):null;
    layoutReceipt = null;
    prepare(next,manifest?.ownership || packed?.ownership,manifest);
    await loadPages();
    showProgress();
    if (automatic && allowed && !running) run();
  }
  async function run(force = false, snapshot = null) {
    const asked = abandoned;
    let settled;
    try { settled = await runBake(force, snapshot); }
    catch (error) { reportError(error, 'bake'); }
    if (running) return;
    if (localPress && (!valid() || localPress.generation !== generation)) localPress = null;
    // A withdrawn run has no say over a press made since.
    if (asked !== abandoned || retryAt !== null || manualWait || authPaused) return;
    if (!automatic) forceIntent = forceRound;
    if (!localPress) return;
    const {report, first} = localPress;
    localPress = null;
    if (settled) report({state: 'done', baked: new Set(baked.slice(first)).size});
    else report({state: 'failed', error: errorReason || controller.state().blocked || 'Lighting bake did not complete.'});
  }
  function start(force, report) {
    if (typeof report === 'function') {
      const first = localPress?.generation === generation ? localPress.first : baked.length;
      localPress = {report, first, generation};
    }
    requested = true; manualWait = false; retryAttempts = lapseStreak = 0;
    return run(force);
  }
  async function runBake(force, snapshot) {
    controller.syncBlocked();
    if (blockReason) { requested = false; return; }
    if (!valid() || !requested) return;
    if (!initialized) {
      const asked = abandoned;
      await initialize();
      if (asked !== abandoned) return;
      if (recordsConfirmed) snapshot ??= records;
    }
    if (mode === 'manual' && !inspectOnly && allowed && valid() && lightsConfirmed && !lights.length
      && !authPaused && !manualWait && requested && !blockReason) {
      requested = false; return true;
    }
    // Publish still needs a complete receipt for a drawn house with no lamps.
    // An empty editor keeps its existing no-atlas, no-write fast path.
    if (!allowed || !valid() || !lightsConfirmed || (!lights.length && (!(inspectOnly || allowEmpty) || !covered(root).length)) || !(atlas || pending || inspectOnly) || layerOverflow || authPaused || manualWait || !requested || blockReason) return;
    if (running) { pendingForce ||= force; pendingRun ||= runningGeneration !== generation; return; }
    clearRetry();
    if (force) forceIntent = [...globalThis.crypto.getRandomValues(new Uint32Array(4))].map(x => x.toString(16)).join('');
    failure = ''; failureSource = null; errorReason = null; mismatch = null;
    progress = {...(inspectOnly ? {done: force ? 0 : progress.done, total: lights.length} : {done: 0, total: 0}), grid: progress.grid};
    baker = null;
    running = true; runningGeneration = generation; settledGeneration = null; showProgress();
    const mine = generation, input = lightsKey;
    try {
      if (inspectOnly) {
        await idle();
        if (!valid() || !requested || blockReason || mine !== generation) return;
      }
      // A mount may use legacy keys for display while the catalog is away.
      // That fallback is never sufficient evidence for a bake.
      if (!recordsConfirmed) snapshot = null;
      snapshot ??= await requireModelRecords();
      if (!valid() || mine !== generation) return;
      records = snapshot; recordsConfirmed = true;
      if (inspectOnly && !atlas) {
        pending ||= await prepareAtlas();
        await idle();
        if (!valid() || !requested || blockReason || mine !== generation) return;
        atlas = pending.apply(); pending = null;
      }
      let damaged = [], damagedGrids = [];
      if (inspectOnly) {
        if (materialDirty) {
          controller.refreshMaterials(Object.keys(view.materialManifest || {}));
          invalidateMaterialReach(atlas.room);
        }
        const text = await readManifest(atlas.key);
        await idle();
        if (!valid() || !requested || blockReason || mine !== generation) return;
        const manifest = typeof text === 'string' ? JSON.parse(text) : null;
        // A different desk may have repaired a page since the chip inspected
        // it. Only carry damage forward for the same published page version.
        if (editorKey === atlas.key) damaged = [...pageErrors.keys()].filter(p =>
          JSON.stringify(editorManifest?.pageIntegrity?.[p]) === JSON.stringify(manifest?.pageIntegrity?.[p]));
        // Grid files belong to an atlas key. The idle chip may have inspected
        // another desk's key, or a missing chunk may have been repaired since.
        // Check the pressed key rather than carrying its cached 404s forward.
        for (const grid of new Set(Object.values(manifest?.lights || {}).map(e => e.grid).filter(Boolean))) {
          const r = await api(`api/house/bakes/${atlas.key}/grid/${grid}.bin`, {headers: {'If-None-Match': '*'}});
          await idle();
          if (!valid() || !requested || blockReason || mine !== generation) return;
          if (r.status === 404) damagedGrids.push(grid);
          else if (r.status !== 304 && !r.ok) throw bakeHTTPError('Could not check the lighting grid', r.status);
        }
        prepare(lights, manifest?.ownership, manifest);
        if (layerOverflow) return;
        codec ||= workerCodec();
      }
      if (!inspectOnly) packed = layoutFor(atlas, layout, lights, packed?.ownership, packed?.entries, records, view.materialManifest);
      baker = createBaker(view, { renderer: view.renderer3, atlas, layout, lights, api, codec, forceRound: forceIntent, owner, damaged, inspectLegacy: inspectOnly, records,
        damagedGrids, unattended, jobId, beginCommit, layoutFor,
        startupDamage: unattended ? [...pageErrors.keys()].map(page =>
          [page, JSON.stringify(pageManifest?.pageIntegrity?.[page])]) : [],
        async onPhase(phase) {
          if (!unattended) return;
          progress = {...bakeProgress(), phase};
          showProgress();
          if (phase === 'Saving') await onLight?.(controller.state());
        },
        onGrid(grid) {
          if (grid.points) progress = {...progress, grid};
          else progress = {...progress, grid:{...progress.grid, foldedOrDropped:grid.foldedOrDropped || 0}};
          showProgress();
        } });
      const initialStale = await baker.staleLights();
      if (!valid() || mine !== generation || input !== lightsKey) return;
      stale = initialStale; progress = bakeProgress(); showProgress();
      while (valid() && mine === generation && input === lightsKey && !layerOverflow) {
        await idle();
        const id = await baker.bakeNext();
        if (!id || !valid() || mine !== generation || input !== lightsKey) break;
        retryAttempts = 0; lapseStreak = 0;
        baked.push(id); progress = bakeProgress(); stale = await baker.staleLights(); showProgress();
        if (onLight) {
          await onLight(controller.state());
          if (!valid() || mine !== generation || input !== lightsKey) break;
        }
        // A repaired missing chunk can leave the manifest byte-for-byte equal.
        // Recheck existence after this person's step rather than keeping 404s.
        if (inspectOnly) manifestText = null;
        if (!unattended) await loadPages();
      }
      // A competing publication can change the lights while settle takes the lease.
      const current = () => valid() && mine === generation && input === lightsKey;
      if (!current() || (await baker.staleLights()).length || !current()) return;
      await baker.settle();
      if (!current()) return;
      const settled = !(await baker.staleLights()).length;
      if (!current()) return;
      if (settled) {
        forceIntent = null; retryAttempts = 0;
        if (inspectOnly) materialDirty = false;
      }
      if (inspectOnly) await loadPages();
      if (unattended) {
        const verify = async () => {
          await loadPages(true);
          if (!current()) return;
          if (pageReason()) throw new Error(pageReason());
          if (settled && (missingManifest || pageManifest?.complete !== true))
            throw new Error('Could not verify the complete bake manifest.');
        };
        try { await verify(); }
        catch (error) {
          if (error.status === 401) throw error;
          // Another desk can start uploading as soon as this bake releases its lease.
          await sleep(500);
          if (current()) {
            // A failed read can leave cached pages ahead of the applied manifest.
            manifestText = null;
            await verify();
          }
        }
      }
      if (!current()) return;
      if (!settled) {
        if (!automatic && !pendingForce) requested = false;
        return false;
      }
      settledGeneration = mine;
      // A re-bake asked for while this run was finishing still has to start.
      if (!automatic && !pendingForce) requested = false;
      if (!authPaused) { clearRetry(); manualWait = false; clearFailure(); }
      return settled;
    } catch (error) {
      if (!unattended && baker && !baker.forcePending()) forceIntent = null;
      if (baker) progress = bakeProgress();
      if (valid() && mine === generation && input === lightsKey) reportError(error, 'bake');
    } finally {
      codec?.stopEncoders();
      running = false; runningGeneration = null; showProgress();
      if (valid() && (pendingForce || pendingRun)) { const f = pendingForce; pendingForce = pendingRun = false; run(f); }
    }
  }
  async function begin(text, key) {
    initialized = false;
    // A retry after a later mount step failed resumes the already applied atlas.
    if (pending) { atlas = pending.apply(); pending = null; }
    codec?.stop(); codec = workerCodec({pageReaders:displayOnly ? 4 : 1});
    const manifest=typeof text==='string'?JSON.parse(text):null;
    prepare(lights,manifest?.ownership,manifest,layoutFromReceipt(lights,manifest,{text,key}));
    await loadPages(); if (!valid()) return;
    showProgress();
    initialized = true;
    if (automatic && allowed) run(false, recordsConfirmed ? records : null);
  }
  async function refresh() {
    if (finishedLightAllowed) checkFinishedLight();
    controller.syncBlocked();
    if (!valid() || plantAccessPending() || needsResume() && (authPaused || manualWait)) return;
    if (mode === 'manual' && blockReason) return;
    if (!initialized) { await initialize(); clearFailure('refresh'); return; }
    const snapshot = await readModels();
    if (!valid()) return;
    const projection = snapshot => {
      const inputs = copyInputs(snapshot, view.materialManifest);
      return JSON.stringify(placedCopies(round, snapshot).map(c => [c.at, c.rot, inputs(c)]));
    };
    const changed = snapshot !== null && projection(snapshot) !== projection(records);
    if (snapshot !== null) {
      if (changed || !recordsConfirmed) layoutReceipt = null;
      records = snapshot; recordsConfirmed = true;
    }
    if (changed && atlas && !inspectOnly) {
      settledGeneration = null;
      packed = bakeLayout(atlas, layout, lights, packed?.ownership, packed?.entries, records, view.materialManifest);
      // Re-evaluate exact keys even when the published manifest is unchanged.
      manifestText = null;
    }
    if (inspectOnly) { await idle(); await relight(); if (!running) await loadPages(); clearFailure('refresh'); return; }
    if (pending) {
      // A wall that opened before any bake applies the atlas when one lands (I1, M1).
      const key = pending.key, text = await readManifest(key);
      if (typeof text === 'string' && valid() && pending) { await begin(text, key); clearFailure('refresh'); }
      return;
    }
    if (!atlas) { clearFailure('refresh'); return; }
    await relight();
    if (!running) await loadPages();
    clearFailure('refresh');
  }
  const controller = {
    status() {
      if (plantAccessDenied()) return {state:'waiting for sign-in'};
      if (networkOffline) return {state:'offline'};
      if (pageProgress?.total && !viewerLighting?.baked()) return {state:'loading', step:'pages', ...pageProgress};
      if (patchInstalling) return {state:'loading', step:'shaders'};
      if (missingManifest) return {state:'missing', key:missingKey.slice(0, 8)};
      if (viewerLighting?.baked() && fresh.size) {
        const count = list => list.reduce((sum, lamp) => sum + (lamp.members?.length || 1), 0);
        return {state:'baked', lamps:count(lights.filter(lamp => fresh.has(lamp.device))), total:count(lights),
          stale:count(lights.filter(lamp => stale.includes(lamp.device) && !fresh.has(lamp.device)))};
      }
      if (errorReason || pageReason()) return {state:'failed', reason:meterFailure(errorReason || pageReason())};
      if (lightsReason) return {state:'offline'};
      if (initialized && !readingPages) return {state:'failed', reason:'No usable baked lighting'};
      return {state:'loading', step:pending || atlas ? 'bake list' : 'layout'};
    },
    async key() {
      const check = () => {
        const reason = blocked() || controller.state().blocked;
        if (reason) throw new Error(reason);
        if (!valid()) throw new Error('Edit made: press Bake again when the edits are saved.');
        if (!covered(root).length) throw new Error('No house to bake');
      };
      if (blocked()) throw new Error(blocked());
      if (!initialized) await initialize();
      check();
      await idle(); check();
      if (!recordsConfirmed) await requireModelRecords();
      const prepared = await prepareAtlas();
      check();
      keyAtlas = prepared;
      return prepared.key;
    },
    keyParts: () => keyAtlas || atlas || pending,
    get models() { return models; },
    setLightingVisible(visible) { lightingVisible.value = visible; },
    heldTextureBytes() {
      return (pages?.banks || []).reduce((bytes, texture) =>
        bytes + texture.mipmaps.reduce((total, mip) => total + mip.data.byteLength, 0), 0)
        + (uniforms?.lmTints.value.image.data.byteLength ?? 0) + (uniforms?.lmRegions.value.image.data.byteLength ?? 0)
        + (models?.stats().bytes ?? 0);
    },
    flushFrame: () => models?.flushFrame(),
    isFresh: device => valid() && !patchInstalling && (fresh.has(device) || fresh.has(groupOf(device)?.device)),
    showStatus: () => { if (valid()) showControls(); },
    syncBlocked() {
      if (inspectOnly && manifestRead && editorManifest && editedRound !== lightingChanged(editorManifest))
        editorFreshness(editorManifest);
      const next = blocked();
      if (next === blockReason) { if (background && background.round() !== drawnRound) showProgress(); return; }
      blockReason = next;
      if (next) { ++generation; baker?.cancel(); abandonRequest(); }
      showProgress();
    },
    active: valid,
    plantsChanged(recovered = false) {
      if (inspectOnly && valid() && manifestRead) editorFreshness(editorManifest);
      if (recovered && displayOnly) refresh().catch(reportError);
    },
    // Take over a plan that bakes alike without starting again: only the object it is known by changes. A bake at
    // work holds the old plan throughout, so it is not handed another one.
    adopt(next) {
      if (running || !valid()) return false;
      if (round !== next) settledGeneration = null;
      round = view.bakePlan = next;
      ++finishedLightCheck; finishedLightSources = new Map();
      storedFinishedLight = null; finishedLightMatches = false;
      checkFinishedLight();
      return true;
    },
    // Publish uses the same persisted completeness and freshness as the bake control.
    // Denied permission settles startup without needing a manifest read.
    state: () => ({ stopped, checking: !stopped && (!permissionChecked || allowed && (!manifestRead || checkingPlants) || automatic && !initialized),
      settled: !running && valid() && settledGeneration === generation,
      complete: valid() && (!unattended || !running && settledGeneration === generation)
        && (inspectOnly ? editorManifest : pageManifest)?.complete === true
        && !editedRound && !materialDirty && !checkingPlants && !plantReason && !legacyYard() && !lightsReason && manifestText !== null
        && (!inspectOnly || (atlas?.key || pending?.key || keyAtlas?.key) === editorKey),
      blocked: blockReason || disabledReason || (!['high', 'max'].includes(view.tier) ? 'Baking needs High or Max quality'
        : !permissionChecked ? (stopped ? '' : 'Checking baked lighting...') : !allowed ? 'Only a parent can bake lighting' : lightsReason),
      editing: blockReason,
      staleGrids: [...staleGrids], key: atlas?.key || pending?.key || editorKey, baking: running, paused: authPaused || manualWait || running && paused(), retryAt, retryAttempts,
      ...progress, grid: {...(progress.grid || {points: 0, bytes: 0, ms: 0, maskMs: 0})}, baked: [...baked], stale: [...stale], error: errorReason || (!unattended ? pageReason() : null),
      ...(mismatch ? {mismatch} : {}) }),
    // Members of a fresh shared channel are fresh: the live layer asks by its own lamp ids.
    fresh: () => valid() && !patchInstalling ? [...fresh].flatMap(id => [...new Set([id, ...sharedLightMembers(id)])]) : [], light, idle, refresh,
    occlusionRoot: () => atlas?.sourceRoot || root,
    modelRoot: () => bakeModelRoot(root) || modelSource?.root() || null,
    modelReady: modelSource ? async () => {
      await prepareBakeModels(root);
      await modelSource.ready?.();
    } : () => prepareBakeModels(root),
    // The caller's drawn scene supplies depth casters only.
    receiverModelRoot: () => bakeModelRoot(root),
    snapshot: () => atlas && pages ? {key:atlas.key,layers,bankBase,banks:pages.banks,present:[...present],etags:[...etags],manifest:pageManifest} : null,
    refreshMaterials(ids) {
      if (inspectOnly && (!running || !atlas)) return;
      const known = view.materialManifest;
      if (known) for (const receivers of bakeReceiverRoots(root)) if (receivers !== root) receivers.traverse(mesh => {
        for (const material of [].concat(mesh.material || [])) {
          const id = material.userData.materialId;
          if (ids.includes(id) && known[id] && !currentMaterial(material, known))
            applyMaterialParams(material, known[id], material.userData.materialRef, material.userData.materialRole || material.name, view.renderTier ?? view.tier);
        }
      });
      for (const { original, material } of clones) if (ids.includes(original.userData.materialId || original.userData.sourceMaterialId)) copyMaterialParams(original, material);
    },
    materialsChanged(ids = null) {
      const error = 'A material changed during the bake. Press Bake lighting again.';
      if (inspectOnly) {
        failLocalPress(error);
        ++generation; baker?.cancel(); abandonRequest();
        materialDirty = true; fresh.clear(); stale = lights.map(l => l.device); showProgress();
        controller.refresh().catch(reportError); return true;
      }
      if (!valid() || !atlas || layerOverflow) return false;
      if(ids)controller.refreshMaterials(ids);
      if (!invalidateMaterialReach(atlas.room, ids) &&
          !(packed.fromManifest && !viewerBakeInputsMatch(pageManifest, view))) return false;
      failLocalPress(error);
      ++generation;
      baker?.cancel();
      pendingRun ||= automatic && running;
      if (!automatic) abandonRequest();
      // Material edits do not move charts or change their channel assignment.
      // Retain the arrays, shader bindings and unrelated lights' fresh masks.
      const previous = packed;
      packed = bakeLayout(atlas, layout, lights, packed.ownership, packed.entries, records, view.materialManifest);
      if(packed.ownershipReset) {
        fresh.clear(); present.clear(); etags.clear(); preservePages.clear();
        prepare(lights, packed.ownership);
      }
      setSources({lights:packed.entries});
      for (const id of [...fresh]) if (previous.entries[id]?.key !== packed.entries[id]?.key) {
        fresh.delete(id); light(id, [0, 0, 0], 0);
      }
      stale = lights.filter(l => !fresh.has(l.device)).map(l => l.device);
      models?.update(fresh).catch(reportError);
      for(const p of present)preservePages.add(p);
      manifestText = null;
      layoutReceipt = null;
      Promise.resolve(view.live?.refresh?.()).catch(reportError);
      view.render();
      showProgress();
      if(automatic && allowed && !running)run();
      return true;
    },
    // Logical banks retain their lit-page metadata; the texture/version/update
    // lists describe the single physical array and its merged layer indices.
    held: () => pages ? {
      banks: packed.banks.map((b, i) => ({ size: pages.banks[0].image.width, layers: layers[i].length, base: bankBase[i], pages: b.pages, lit: [...layers[i]] })),
      versions: { banks: pages.banks.map(t => t.version) },
      ids: { banks: pages.banks.map(t => t.uuid) },
      updates: { banks: pages.banks.map(t => [...t.layerUpdates]) },
      textures: { banks: [...pages.banks] } } : null,
    // Which charts each light was given and where (test hook, as held()).
    packing: () => packed && atlas ? { entries: packed.entries, fallback: packed.fallback || [], realtime: packed.realtime,
      offsets: [...packed.offsets],
      slots: Object.fromEntries(Object.entries(packed.slots).map(([id, s]) => [id, (s.assignments || []).map(a => [a.chart, a.bank, a.channel])])),
      charts: atlas.room.charts.map(c => ({ id: c.id, room: c.room, page: c.page, rect: c.rect, heightfield: !!c.heightfield, outdoor: !!c.outdoor })),
      banks: packed.banks.map(b => ({ pages: b.pages, charts: b.charts.map(c => [c.id, c.page, c.rect]) })), layers: layers.map(l => [...l]) } : null,
    cancel() {
      const press = localPress; localPress = null;
      if (press && valid() && press.generation === generation) press.report({state: 'cancelled'});
      ++generation; abandonRequest();
      baker?.cancel(); showProgress();
    },
    start: report => start(false, report),
    now: report => start(true, report),
    resume: async () => {
      clearRetry(); authPaused = manualWait = false; retryAttempts = lapseStreak = 0;
      requested = true;
      try { if (!initialized || !allowed) await refresh(); await run(false); }
      catch (error) { reportError(error, 'bake'); }
    },
    stop({replacing = false} = {}) {
      if (stopped) return saveOnStop;
      saveOnStop = baker?.saving() ?? null;
      failLocalPress(errorReason || 'The view was rebuilt. Press Bake lighting again.');
      stopped = true; stopQueue?.(); stopFinished?.(); clearRetry(); baker?.cancel(); halt.abort(); clearTimeout(timer); codec?.stop(); strip?.remove();
      if (!replacing) viewerLighting?.fallback();
      document.removeEventListener?.('visibilitychange', onVisibility);
      view.renderer3.domElement.removeEventListener?.('pointerdown', down, { capture: true });
      if (mode === 'manual') {
        document.removeEventListener?.('pointerdown', down, { capture: true });
        document.removeEventListener?.('pointerup', up, { capture: true });
        document.removeEventListener?.('pointercancel', up, { capture: true });
      }
      window.removeEventListener?.('pointerup', up, { capture: true });
      window.removeEventListener?.('pointercancel', up, { capture: true });
      window.removeEventListener?.('blur', onBlur);
      models?.stop();
      controls.removeEventListener('start', moved); controls.removeEventListener('change', moved); controls.removeEventListener('end', moved);
      if (unpatch() && replacing) view.live?.syncLighting?.();
      releaseBakeSource(root);
      for (const t of textures) t.dispose();
      if (uniforms) for (const name of ['lmTints', 'lmRegions']) uniforms[name]?.value.dispose();
      return saveOnStop;
    },
  };
  view.bake = controller;
  if (mode === 'manual' && background) {
    stopQueue = background.subscribe(() => { if (valid()) showProgress(); });
    stopFinished = background.onFinished(job => {
      if (!valid()) return;
      if (job.state === 'done') controller.refresh().catch(reportError);
    });
  }
  function initialize() {
    if (mounting) return mounting;
    if (plantAccessPending()) return;
    mounting = (async () => {
      if (mode === 'manual') {
        // Permission does not depend on geometry. Check before any atlas work;
        // the real key's lease is acquired only by the explicitly started run.
        const onPC = interactive && !!background?.bakeFinishedLight;
        const parentHere = (canBake || onPC) && await mayBake(api, 'api/house/bakes/0000000000000000', owner);
        allowed = canBake && parentHere;
        finishedLightAllowed = onPC && parentHere;
        checkFinishedLight();
        permissionChecked = true;
        if (!allowed) { initialized = true; showProgress(); return; }
        showProgress();
        await idle();
      }
      if (disabledReason || !covered(root).length) { viewerLighting?.fallback(); initialized = permissionChecked = manifestRead = true; showProgress(); return; }
      let liveLayout, snapshot;
      if (unattended) {
        [liveLayout, snapshot] = await Promise.all([readLightLayout(), readModels()]);
        if (!valid()) return;
        lights = bakeLights(liveLayout, root, round);
      } else {
        liveLayout = await readLightLayout();
        if (mode === 'manual') await idle();
        if (!valid()) return;
        lights = bakeLights(liveLayout, root, round);
        snapshot = await readModels();
      }
      if (!valid()) return;
      // Unknown records must not hide unrelated baked lamps or turn a
      // catalog-only offline blip into a mount error. Keys remain exact for
      // legacy lamps; stored new model inputs conservatively read stale.
      records = snapshot ?? {}; recordsConfirmed = snapshot !== null;
      lightsKey = JSON.stringify(lights);
      stale = lights.map(l => l.device);
      if (inspectOnly) {
        await loadEditorPages();
        if (valid()) { initialized = true; showProgress(); }
        return;
      }
      // The worker lays the atlas out; it is applied to the meshes only once a bake
      // exists or this desk will make one (M1).
      if (!atlas && !pending) {
        const prepared = await loadBakeAtlas();
        if (!valid() || plantAccessPending()) return;
        pending = prepared;
      }
      let key = pending?.key || atlas.key;
      let text = await readManifest(key);
      if (!valid() || plantAccessPending()) return;
      const manifest = typeof text === 'string' ? JSON.parse(text) : null;
      if (manifest) viewerLighting?.found();
      if (manifest?.densities && (manifest.densities.room !== layout.room.density)) {
        const nextLayout = { room: { ...layout.room, density: manifest.densities.room } };
        if (mode === 'manual') await idle();
        const prepared = await loadBakeAtlas(nextLayout);
        if (!valid() || plantAccessPending()) return;
        layout = nextLayout;
        pending = prepared;
        key = pending.key;
        text = await readManifest(key);
        if (!valid() || plantAccessPending()) return;
      }
      if (text === null) noManifest(pending?.key || atlas.key);
      else missingManifest = false;
      if (expectedKey && (pending?.key || atlas?.key) !== expectedKey) {
        const built = pending || atlas;
        throw Object.assign(new Error(`key-mismatch: ${built.key}`), {key: built.key, parts: built.parts});
      }
      if (mode !== 'manual') allowed = canBake && await mayBake(api, `api/house/bakes/${pending?.key || atlas.key}`, owner);
      permissionChecked = true;
      if (!valid()) return;
      failure = ''; errorReason = null; mismatch = null;
      if (typeof text === 'string' || allowed) { manifestRead = true; await begin(text, key); }
      else manifestRead = true;
      if (!valid()) return;
      if (mode === 'readonly' && host && interactive && !parent && !parentProbed) {
        // The page HTML carries no member token (it lives in localStorage), so the
        // server-rendered flag cannot see a signed-in parent. Ask once through the
        // page's authenticated fetch: latest bake metadata is PARENTS-only and
        // touches no lease. Panels and kiosks never ask.
        parentProbed = true;
        try {
          const response = displayOnly
            ? await readWithDeadline(30000, halt.signal, signal => api('api/house/bakes', {signal}))
            : await api('api/house/bakes');
          parent = response.ok;
        } catch { parent = false; }
        if (!valid()) return;
      }
      initialized = true; showProgress();
    })().finally(() => { mounting = null; });
    return mounting;
  }
  // The same poll retries incomplete mounts as well as finding later publications.
  const tick = async () => {
    if (!valid() || disabledReason) return;
    // Offline: keep the last complete page and say nothing; the next poll tries again.
    try { if (!needsResume() || !(authPaused || manualWait)) await refresh(); }
    catch (error) { if (!offline.has(error)) reportError(error); else viewerLighting?.fallback(); }
    finally { if (valid() && pollMs > 0) timer = setTimeout(tick, pollMs); }
  };
  (async () => {
    showProgress();
    try { await initialize(); }
    catch (error) { if (!displayOnly || !offline.has(error)) reportError(error); else viewerLighting?.fallback(); }
    finally { if (valid() && covered(root).length && pollMs > 0) timer = setTimeout(tick, pollMs); }
  })();
  return controller;
}
