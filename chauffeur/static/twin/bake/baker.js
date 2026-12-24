import { assignChannels, packAssignedBanks, CHANNEL_FALLBACK, CHART_STATS, fingerprint, atlasMesh } from './atlas.js';
import { createLampShadows, renderPage, roomFills, dilateCharts, encodeSumPages, filterCharts } from './bake_pass.js';
import { withBakeLease, bakeHTTPError } from './bake_lock.js';
import { reachLights, reachMaterials, bakedLightSource } from './reach.js';
import { placedCopies, copyInputs, modelRecords } from './model_occluders.js';
import { encodeSlots, decodeSlots, sameSlots } from './slots.js';
import { matchesEntry, cheapSignatures, lightFreshness, lightOccluders, pageDamage } from './freshness.js';
import { keyInputs, sameKeyInputs, receiverMaterialInputs, receiverKitRoles, viewerKeyInputsMatch } from './key_inputs.js';
import { samePlantRevisions } from './geometry_key.js';
import { BAKE_LIGHT_MATH_VERSION } from '../twin_light_math.js';
import { gridLayout, gridPoints, pointsInRange, maskGridIndices, GRID_INVALID, GRID_MASK_RULE } from './grid_layout.js';
import { createGridAccumulator } from './grid_pass.js';
import { encodeGridChunk, decodeGridChunk, MAX_CHUNK_BYTES } from './grid_chunk.js';
import { encodeRawLamp, decodeRawLamp, inflatePatch } from './raw_lamp.js';
import { encoderCount } from './worker_codec.js';
import * as THREE from '../../vendor/three-r187/three.module.js';
import { collectStaticOccluders, buildOccluderBVH } from '../live/cone_occluder.js';
import { emitterTable, chooseEmitters } from './model_bricks.js';

export { encodePage, decodePage } from './codec.js';

// A manifest PUT can be refused after this tab uploaded a page that preserves
// finished channels. On Resume, trust only that exact upload and old receipt;
// an unrelated/mutated page still fails integrity. Cancelled runs keep receipts
// until the view is disposed. This WeakMap lets them be collected with the view.
const unpublishedPages = new WeakMap();
class CancelledWrite extends Error {}

async function composePages(pages, work) {
  const queue = pages.values();
  let failure;
  await Promise.all(Array.from({length: Math.min(pages.length, encoderCount())}, async () => {
    for (const page of queue) {
      if (failure) break;
      try { await work(page); }
      catch (error) { failure ||= error; }
    }
  }));
  if (failure) throw failure;
}

function mergeCharts(channels, charts, pixels, size, stride) {
  for (const {rect: r, channel} of charts) {
    for (let y = Math.max(0, r.y - 2); y < Math.min(size, r.y + r.h + 2); y++)
      for (let x = Math.max(0, r.x - 2); x < Math.min(size, r.x + r.w + 2); x++) {
        const sx = Math.max(r.x, Math.min(r.x + r.w - 1, x)), sy = Math.max(r.y, Math.min(r.y + r.h - 1, y));
        channels[channel][y * size + x] = pixels[(sy * size + sx) * stride];
      }
  }
}

export function lightKey(atlas, light, slot, bank) {
  return lampKey(atlas, light, slot, true);
}

export function gridKey(atlas, light, slot, bank) {
  return lampKey(atlas, light, slot, false);
}

const POINT_SLOT_RULE = 'light-slots-8', FIXTURE_SLOT_RULE = 'light-slots-9';
const FIXTURE_RULE = 'fixtures-2', GRID_KEY_RULE = 'grid-mask-2';
const lampRules = [POINT_SLOT_RULE, FIXTURE_SLOT_RULE, FIXTURE_RULE, GRID_KEY_RULE, GRID_MASK_RULE, BAKE_LIGHT_MATH_VERSION];
// Receipts written before lampRules existed were made with these rules.
const LEGACY_LAMP_RULES = '["light-slots-8","light-slots-9","fixtures-2","grid-mask-2","backface-3-close-2-0.5",1]';
function lampRuleStamp(view) {
  const colours = Object.keys(view.kitMaterials || {}).sort().map(role => {
    const {id, asset, color, tint, pattern} = view.kitMaterials[role] || {};
    return [role,id,asset,color,tint,pattern];
  });
  const hash = fingerprint();
  hash.add(JSON.stringify([lampRules,colours]));
  return hash.key();
}

function lampRulesMatch(manifest, view) {
  if (manifest.lampKitRoles !== undefined) {
    const proof = manifest.lampKitRoles;
    const roleStamp = kitRoleStamps(view);
    return proof?.rules === lampSlotStamp && proof.roles && typeof proof.roles === 'object' &&
      !Array.isArray(proof.roles) && Object.entries(proof.roles).every(([role, stamp]) => roleStamp(role) === stamp);
  }
  return manifest.lampRules === undefined
    ? JSON.stringify(lampRules) === LEGACY_LAMP_RULES : manifest.lampRules === lampRuleStamp(view);
}

const stamp = value => { const hash = fingerprint(); hash.add(JSON.stringify(value)); return hash.key(); };
const lampSlotStamp = stamp(lampRules);
function kitRoleStamps(view) {
  const roles = view.kitMaterials || {};
  const entries = new Map(), aliases = new Map();
  for (const role of Object.keys(roles).sort()) {
    const ref = roles[role];
    const input = ref == null ? null : Object.keys(ref).sort().map(key => [key, ref[key]]);
    entries.set(role, input);
    // An unused role can become relevant by gaining an alias for an authored
    // asset. Include the current reverse lookup in that asset's receipt stamp.
    for (const id of new Set([ref?.id, ref?.asset])) if (id && id !== role) {
      if (!aliases.has(id)) aliases.set(id, []);
      aliases.get(id).push([role, input]);
    }
  }
  return role => entries.has(role) || aliases.has(role)
    ? stamp([entries.get(role), aliases.get(role)]) : 'missing';
}

export function viewerBakeInputsMatch(manifest, view) {
  return viewerKeyInputsMatch(manifest, view) && lampRulesMatch(manifest, view);
}

function lampKey(atlas, light, slot, models) {
  const hash=fingerprint();
  // The grid sees receiving geometry only; pages also see placed occluders.
  hash.add(JSON.stringify([light.signature ? FIXTURE_SLOT_RULE : POINT_SLOT_RULE,light.reach || atlas.key,light.device,light.at,
    ...(models ? [light.occluders || ''] : [GRID_KEY_RULE, GRID_MASK_RULE]),
    ...(light.signature ? [FIXTURE_RULE, light.signature, ...(light.kind === 3 ? [] : [null])] : []),
    ...(BAKE_LIGHT_MATH_VERSION === 1 ? [] : [BAKE_LIGHT_MATH_VERSION])]));
  if (slot.assignments) {
    const ranking=[...slot.assignments].sort((a,b)=>a.chartKey<b.chartKey?-1:a.chartKey>b.chartKey?1:0), rank=new Uint8Array(2);
    for (const a of ranking) {
      hash.add(a.chartKey);rank[0]=a.bank;rank[1]=a.channel;hash.add(rank);
    }
  } else hash.add(JSON.stringify([slot.bank,slot.channel]));
  return hash.key();
}

// Scales are rendered output. Layout only adopts a previously published scale;
// an unbaked sum has none and cannot become fresh.
export function bakeLayout(atlas, layout, lights, history, published = {}, records = {}, materialsById = {}) {
  let prior, ownershipReset = false;
  try { prior = decodeSlots(history, atlas.room.charts.length); }
  catch (error) {
    if (error.message !== 'Invalid lightmap ownership history.') throw error;
    // History is an optimization, never a prerequisite for displaying a house.
    // A different chart set or damaged manifest needs a fresh assignment and
    // a rebuild of every light; none of its published channels can be trusted.
    prior = new Map(); ownershipReset = true; published = {};
  }
  const copies = placedCopies(atlas.room.plan, records);
  const modelInputs = copyInputs(records, materialsById);
  const shadows = new Map(lights.map(l => [l.device, lightOccluders(atlas.room.plan, l, copies, modelInputs).current]));
  lights = reachLights(atlas.room, lights).map(l => ({...l,
    occluders: shadows.get(l.device),
    ...(l.kind === 3 ? {scale: Number.isFinite(published[l.device]?.scale) && published[l.device].scale > 0
      ? published[l.device].scale : undefined} : {})}));
  const slots = assignChannels(atlas.room.rooms, lights, prior), banks = atlas.room.packBanks(lights, slots);
  const packed = packLightLayout(layout, lights, slots, banks, (light, slot) => ({
    grid: gridKey(atlas, light, slot, banks[slot.bank]),
    gridRule: GRID_MASK_RULE,
    occluders: light.occluders,
    key: lightKey(atlas, light, slot, banks[slot.bank])
  }));
  return {...packed, ...(ownershipReset ? {ownershipReset:true} : {}), fallback: slots[CHANNEL_FALLBACK],
    ownership:encodeSlots(slots,atlas.room.charts.length),
    ranking:slots[CHART_STATS] || {worstDroppedFraction:0,worstChart:null,droppedCharts:0} };
}

// A complete receipt can supply the physical chart assignments for display.
// The manifest URL supplies the atlas key for receipts with no embedded key.
export function manifestBakeLayout(atlas, layout, lights, manifest, manifestKey, view, records) {
  if (!manifest || manifestKey !== atlas.key || (manifest.key ?? manifestKey) !== atlas.key ||
      manifest.complete !== true || manifest.forceRound || !view.lighting || manifest.lighting !== view.lighting ||
      !manifest.ownership || !viewerBakeInputsMatch(manifest, view)) return null;
  const { charts, plan } = atlas.room;
  let decoded;
  try { decoded = decodeSlots(manifest.ownership, charts.length); }
  catch (error) {
    if (error.message !== 'Invalid lightmap ownership history.') throw error;
    return null;
  }
  const owned = manifest.ownership.lights, realtime = manifest.realtime || {};
  const ids = new Set(lights.map(l => l.device));
  if (ids.size !== lights.length || Object.keys(owned).length + Object.keys(realtime).length !== ids.size ||
      lights.some(({device}) => Object.hasOwn(owned, device) === Object.hasOwn(realtime, device))) return null;
  const slots = Object.fromEntries(Object.keys(owned).map(id => [id, {assignments: []}]));
  const fallback = Object.keys(realtime).sort();
  if (fallback.some(id => !['fallback', 'no reach'].includes(realtime[id]?.reason))) return null;
  for (const [chart, row] of decoded) for (const [id, slot] of row) {
    if (!Object.hasOwn(slots, id)) return null;
    slots[id].assignments.push({chart, bank: Math.floor(slot / 2), channel: slot % 2});
  }
  for (const slot of Object.values(slots)) {
    if (!slot.assignments.length) return null;
    slot.assignments.sort((a, b) => a.chart - b.chart);
    const {bank, channel} = slot.assignments[0];
    slot.bank = bank;
    slot.channel = channel;
    slot.receivingCharts = slot.assignments.map(a => a.chart);
  }
  const cheap = cheapSignatures(lights, manifest.ownership, manifest.lights);
  const copies = placedCopies(plan, records), inputs = copyInputs(records, view.materialManifest);
  lights = lights.map(light => {
    const stored = manifest.lights[light.device];
    return {...light, occluders: lightOccluders(plan, light, copies, inputs).current,
      ...(light.kind === 3 ? {scale: Number.isFinite(stored?.scale) && stored.scale > 0 ? stored.scale : undefined} : {})};
  });
  const banks = packAssignedBanks(atlas.room, layout.room, slots, lights.length > 0);
  const packed = packLightLayout(layout, lights, slots, banks, (light, slot, address) => {
    const stored = manifest.lights[light.device];
    const proved = typeof stored?.key === 'string' && stored.cheap === cheap[light.device] &&
      stored.occluders === light.occluders && stored.page === address.page &&
      stored.location === address.location && stored.channel === address.channel &&
      JSON.stringify(stored.pages) === JSON.stringify(address.pages);
    return proved ? {key: stored.key, grid: stored.grid, gridRule: stored.gridRule, occluders: light.occluders} : {};
  });
  return {...packed, fromManifest: true, fallback, realtime, cheap, ownership: manifest.ownership, ranking: null};
}

function packLightLayout(layout, lights, slots, banks, entryFields) {
  let offset = 0;
  // Geometry reserves a fixed address stride, even when its trailing pages are
  // unlit. A lamp reaching a new page must not shift another bank's stored bytes.
  const offsets = banks.map(b => { const n = offset; offset += b.addressPages ?? b.pages; return n; });
  const entries = {};
  const byChart=banks.map(b=>new Map(b.charts.map(c=>[c.id,c])));
  const address=new Int32Array(12), addressBytes=new Uint8Array(address.buffer);
  for (const light of lights) {
    const s = slots[light.device]; if (!s) continue;
    const location=fingerprint(), usedPages=new Set();
    const visit=(c,bank)=>{
      if (!c) return;
      usedPages.add(offsets[bank]+c.page);
      const r=c.rect,s=c.sourceRegion;
      address[0]=c.id;address[1]=bank;address[2]=c.page;
      address[3]=r.x;address[4]=r.y;address[5]=r.w;address[6]=r.h;
      address[7]=s?.page ?? -1;address[8]=s?.x ?? -1;address[9]=s?.y ?? -1;
      address[10]=s?.w ?? -1;address[11]=s?.h ?? -1;
      location.add(addressBytes);
    };
    if (s.assignments) for (const a of s.assignments) visit(byChart[a.bank].get(a.chart),a.bank);
    else for (const c of banks[s.bank].charts) if ((s.receivers || [s.room]).includes(c.room)) visit(c,s.bank);
    const pages=[...usedPages].sort((a,b)=>a-b);
    if (!pages.length) continue;
    const entry = { page: pages[0], pages, channel: s.channel,
      ...(light.kind === 3 ? {scale: light.scale} : {}),
      location: location.key() };
    entries[light.device] = {...entry, ...entryFields(light, s, entry)};
  }
  return { lights, slots, banks, offsets, entries, pages: offset, densities: { room: layout.room.density } };
}

export function reuseBakeLayout() {
  let source, layouts = [];
  return (atlas, layout, lights, history, published = {}, records = {}, materials = {}) => {
    if (atlas !== source) { source = atlas; layouts = []; }
    // The mounted runner's atlas owns its applied geometry. Finishes can
    // settle later, even when the catalogue still has the same revision.
    const input = JSON.stringify([atlas.key, atlas.room.plan, layout, lights, history,
      lights.filter(light => light.kind === 3).map(light => published[light.device]?.scale),
      records, materials, reachMaterials(atlas.room)]);
    const found = layouts.findIndex(entry => entry.input === input);
    const cached = found < 0 ? {input, packed: bakeLayout(atlas, layout, lights, history, published, records, materials)}
      : layouts.splice(found, 1)[0];
    // Startup alternates between published ownership and its proposed replacement.
    layouts.unshift(cached);
    if (layouts.length > 2) layouts.pop();
    const packed = cached.packed;
    // Rendering owns light/entry scales and may clear the reset flag. Bank
    // charts keep the atlas's face identities for receiver bindings.
    return {...packed, lights: packed.lights.map(light => ({...light})),
      entries: structuredClone(packed.entries),
      ownership: {...packed.ownership, lights: Object.assign(Object.create(null), packed.ownership.lights)},
      offsets: [...packed.offsets], banks: [...packed.banks]};
  };
}

export function realtimeReason(packed, id) {
  if (packed.entries[id]) return null;
  if (Object.hasOwn(packed.realtime || {}, id)) return packed.realtime[id].reason;
  const light = packed.lights.find(l => l.device === id);
  return light ? light.receivingCharts?.length ? 'fallback' : 'no reach' : null;
}

// Whether a stored page exists, without downloading it (M5): If-None-Match: * answers
// 304 for any stored page. Only a 404 is "missing"; any other failure throws (I7).
async function exists(api, url) {
  const r = await api(url, { headers: { 'If-None-Match': '*' } });
  if (r.status === 304 || r.ok) return true;
  if (r.status === 404) return false;
  throw new Error(`Could not read the lightmap (HTTP ${r.status}).`);
}

export function createBaker(view, { renderer, atlas, layout, lights, api: request, codec, force = false, forceRound = null,
  round = view.round ?? null, lighting = view.lighting ?? null, owner = null, damaged = [], inspectLegacy = false,
  onGrid = () => {}, damagedGrids = [], records = null, unattended = false, jobId = null, onPhase = () => {},
  beginCommit, startupDamage = [], layoutFor = bakeLayout }) {
  const plan = view.bakePlan || view.plan, enabled = ['high', 'max'].includes(view.tier);
  const inputLights = lights; // reachLights adds derived, metre-valued ranges.
  const inputs = enabled ? keyInputs(view) : null;
  const yardProof = view.bakeStage ? {canonicalYard:true} : {};
  let viewerProof;
  const bakeView = Object.create(view); bakeView.plan = plan;
  let packed, assignmentHistory;
  const path = `api/house/bakes/${atlas.key}`;
  if (!unpublishedPages.has(view)) unpublishedPages.set(view, new Map());
  const pendingPages = unpublishedPages.get(view);
  const pendingKey = page => `${atlas.key}/${page}`;
  const who = owner || [...globalThis.crypto.getRandomValues(new Uint32Array(4))].map(x => x.toString(16)).join('');
  let cancelled = false, manifest = null, busy = false, storedManifest = null;
  const held = new Map(), size = layout.room.page;
  let checkpoint = async () => {};
  let runGridLayout = null, grid = {points: 0, bytes: 0, ms: 0, maskMs: 0, foldedOrDropped: 0};
  const gridCache = new Map();
  const gridReceipts = new Map();
  const presentGridKeys = new Set();
  let shadowEvidence = new Map();
  const missingGrids = new Set(damagedGrids);
  const runChunks = new Map();
  const runGrids = new Map();
  let statsWarned = false;
  // Geometry alone defines the layout; validity is cached lazily per light.
  function gridData() {
    runGridLayout ||= gridLayout(plan);
    const cached = gridCache.get(runGridLayout.hash);
    if (cached) return cached;
    const start = performance.now(), points = gridPoints(runGridLayout);
    const root = view.bake?.occlusionRoot?.() || view.scene;
    const meshes = collectStaticOccluders(root, bakeView).filter(o =>
      atlasMesh(o) && o.material.name !== 'glass' && !o.geometry?.userData.bakeHeightfield);
    const bvh = buildOccluderBVH(meshes, null, {facing:true});
    const bvhMs = performance.now() - start;
    const data = {layout: runGridLayout, points, bvh, mask: new Uint8Array(runGridLayout.count), bvhMs};
    gridCache.set(runGridLayout.hash, data);
    return data;
  }
  const api = async (url, init) => {
    await checkpoint();
    const writing = ['POST', 'PUT'].includes(init?.method);
    if (writing) {
      if (!valid()) throw new CancelledWrite('The bake round changed.');
      const headers = new Headers(init.headers); headers.set('X-Bake-Owner', who);
      init = { ...init, headers };
    }
    const r = await request(url, init);
    if (r.status === 401) throw bakeHTTPError('Could not access the bake', 401);
    if (writing && r.status === 409) throw bakeHTTPError('Lost the bake lease', 409);
    await checkpoint();
    return r;
  };
  const unavailable = new Set();
  const damagedPages = new Set(damaged);
  const presentPages = new Set();
  const legacyPages = new Map();
  const signatures = m => cheapSignatures(inputLights, m.ownership, m.lights);
  const realtime = m => {
    const cheap = signatures(m);
    return Object.fromEntries(packed.lights.filter(l => !packed.entries[l.device]).map(l =>
      [l.device, {cheap: cheap[l.device], reason: realtimeReason(packed, l.device)}]));
  };
  const signed = m => {
    m = {...m, lights: Object.fromEntries(Object.entries(m.lights).filter(([id]) => !realtimeReason(packed, id)))};
    delete m.bakeJob;
    if (jobId) m.bakeJob = jobId;
    const cheap = signatures(m);
    return { ...m, ...viewerProof, ...yardProof, lighting, keyInputs: inputs, plantRevisions: atlas.plantRevisions || {}, realtime: realtime(m), lights: Object.fromEntries(Object.entries(m.lights).map(([id, e]) =>
      [id, matchesEntry(packed.entries[id], e) ? { ...e, cheap: cheap[id] } : e])) };
  };
  const unsigned = m => {
    const cheap = signatures(m);
    return m.lighting !== lighting || !sameKeyInputs(m.keyInputs, inputs) || m.lampRules !== viewerProof.lampRules ||
      (yardProof.canonicalYard && m.canonicalYard !== true) || !samePlantRevisions(m.plantRevisions, atlas.plantRevisions || {}) ||
      JSON.stringify(m.lampKitRoles) !== JSON.stringify(viewerProof.lampKitRoles) ||
      JSON.stringify(m.realtime || {}) !== JSON.stringify(realtime(m)) ||
      lights.some(l => packed.entries[l.device] && m.lights[l.device]?.cheap !== cheap[l.device]);
  };
  // Legacy bytes were read before the lease. Only migrate the exact version
  // inspected then; a newer desk's page/receipt always wins under this lease.
  async function legacyUpload(page, legacy, latest) {
    if (latest?.pageIntegrity?.[page] || !legacy.etag) return false;
    const r = await api(`${path}/${page}.png`, {headers: {'If-None-Match': legacy.etag}});
    if (r.status === 304) return true;
    if (r.ok || r.status === 404) return false;
    throw new Error(`Could not read the lightmap (HTTP ${r.status}).`);
  }
  // Re-bake all lighting re-bakes every light, but each keeps its stored entry
  // (same key) until its new bake lands, so panels never drop to real-time mid-run (M6).
  const requestedForce = forceRound || (force ? [...globalThis.crypto.getRandomValues(new Uint32Array(4))].map(x => x.toString(16)).join('') : null);
  let activeForce = requestedForce;
  let forcePending = !!activeForce;
  let committing = null, saving = false;
  const valid = () => saving || !cancelled && (view.bakePlan || view.plan) === plan;
  async function publishWithCommit(uploads, write) {
    if (!valid()) return false;
    if (!uploads.size || !beginCommit) return write();
    // Encoding is finished. Once the queue grants the save, these bytes and
    // their manifest can be written even if the view has already rebuilt.
    committing = (async () => {
      if (!await beginCommit()) return false;
      saving = true;
      try { return await write(); }
      finally { saving = false; }
    })();
    try { return await committing; }
    finally { committing = null; }
  }
  const readManifest = async () => {
    const response = await api(path);
    if (response.status === 404) return null;
    if (!response.ok) throw new Error(`Could not read the bake manifest (HTTP ${response.status}).`);
    const stored = await response.json();
    // Another stale light's page entry can be pruned while this run advances;
    // its previously published grid still exists and remains reusable.
    for (const e of Object.values(stored.lights || {})) if (e.grid && e.gridLayout && e.gridRule === GRID_MASK_RULE && !missingGrids.has(e.grid)) {
      gridReceipts.set(e.grid, e.gridLayout); presentGridKeys.add(e.grid);
    }
    return stored;
  };
  const freshness = device => {
    const light = lights.find(l => l.device === device), expected = packed.entries[device];
    return lightFreshness({light, expected, entry: manifest.lights[device], manifest,
      forceRound: activeForce, occluders: shadowEvidence.get(device),
      present: presentPages, pageErrors: damagedPages,
      gridLayout: (runGridLayout ||= gridLayout(plan)).hash,
      presentGrids: presentGridKeys});
  };
  const pagesStale = device => !!packed.entries[device] && !freshness(device).fresh;
  const isStale = device => !!packed.entries[device] && !freshness(device).gridFresh;
  const needsWork = device => !held.has(device) && isStale(device);
  async function probePage(m, page) {
    const r = await api(`${path}/${page}.png`, {headers: {'If-None-Match': '*'}});
    if (r.status === 404) { presentPages.delete(page); return false; }
    if (r.status !== 304 && !r.ok) throw new Error(`Could not read the lightmap (HTTP ${r.status}).`);
    const size = r.headers.get('X-Bake-Size');
    const digest = r.headers.get('X-Bake-Digest') || r.headers.get('etag'), length = size == null ? null : Number(size);
    const pending = pendingPages.get(pendingKey(page));
    const ownUpload = pending && pending.before === JSON.stringify(m.pageIntegrity?.[page]) &&
      !pageDamage({pageIntegrity: {[page]: pending.after}}, page, digest, length);
    if (pageDamage(m, page, digest, length)) {
      if (ownUpload) damagedPages.delete(page); else damagedPages.add(page);
    }
    if (damagedPages.has(page)) presentPages.delete(page);
    else presentPages.add(page);
    return true;
  }
  const ready = enabled ? (async () => {
    records ??= await modelRecords(api);
    if (records === null) throw new Error('Could not read the model catalog.');
    const m = storedManifest = await readManifest();
    // A newer receipt supersedes damage found when the runtime opened the pages.
    for (const [page, receipt] of startupDamage)
      if (receipt === JSON.stringify(m?.pageIntegrity?.[page])) damagedPages.add(page);
    await view.bake?.idle?.();
    if (!valid()) return;
    assignmentHistory=m?.ownership;
    const copies = placedCopies(atlas.room.plan, records), modelInputs = copyInputs(records, view.materialManifest);
    shadowEvidence = new Map(inputLights.map(l => [l.device, lightOccluders(atlas.room.plan, l, copies, modelInputs)]));
    packed=layoutFor(atlas,layout,lights,assignmentHistory,m?.lights,records,view.materialManifest);
    lights=packed.lights;
    // Capture the viewer proof from the same prepared round as the exact keys.
    const roles = receiverKitRoles(view, atlas, copies, records);
    const roleStamp = kitRoleStamps(view);
    viewerProof = {receiverMaterials: receiverMaterialInputs(view, atlas.room), lampRules: lampRuleStamp(view),
      lampKitRoles: {rules: lampSlotStamp, roles: Object.fromEntries(roles.map(role => [role, roleStamp(role)]))}};
    if (m?.forceRound === activeForce) forcePending = false;
    if (!forcePending) activeForce = m?.forceRound || null;
    manifest = m && !packed.ownershipReset ? m : { pages: packed.pages, lights: {} };
    if (m && !packed.ownershipReset) {
      const ids = new Set(Object.values(m.lights).flatMap(e => e.pages || [e.page]));
      const missing = new Set();
      // Probe integrity so the runner repairs the same damaged pages the strip flags.
      for (const p of ids) if (!await probePage(m, p)) missing.add(p);
      // Only a pressed baker validates unsigned legacy bytes. A valid page can
      // be republished under the lease to record stat-backed integrity, without
      // re-rendering its lights; damaged legacy pages need their channels back.
      for (const p of ids) if (inspectLegacy && !missing.has(p) && !m.pageIntegrity?.[p]) {
        const r = await api(`${path}/${p}.png`);
        if (!r.ok) throw new Error(`Could not read the lightmap (HTTP ${r.status}).`);
        const bytes = new Uint8Array(await r.arrayBuffer());
        try {
          const decoded = await codec.decode(bytes);
          if (decoded.width !== layout.room.page || decoded.height !== layout.room.page) throw new Error('A lightmap page does not fit its array.');
          legacyPages.set(p, {bytes, etag: r.headers.get('etag')});
        } catch { damagedPages.add(p); missing.add(p); }
      }
      manifest = { ...manifest, lights: { ...manifest.lights } };
      for (const [id, e] of Object.entries(manifest.lights)) if ((e.pages || [e.page]).some(p => damagedPages.has(p) || missing.has(p))) {
        unavailable.add(id); delete manifest.lights[id];
      }
    }
  })() : Promise.resolve();
  async function staleLights() {
    await ready;
    return enabled && valid() ? lights.filter(l => needsWork(l.device)).map(l => l.device) : [];
  }
  // A missing page starts blank. An unreadable moved source cannot be replaced
  // with blank channels, since it also carries untouched lamps.
  async function pageData(page, moved) {
    let bytes = moved;
    if (!bytes) {
      const r = await api(`${path}/${page}.png`);
      if (r.ok) bytes = new Uint8Array(await r.arrayBuffer());
      else if (r.status !== 404) throw new Error(`Could not read the lightmap (HTTP ${r.status}).`);
    }
    if (bytes) {
      try {
        // A previous attempt may have uploaded a valid page before its manifest
        // PUT failed. Decode those channels and preserve finished-light work.
        const decoded = await codec.decode(bytes);
        if (decoded.width === size && decoded.height === size) return decoded.channels;
        if (moved) throw new Error('A moved lightmap page does not fit its array.');
      } catch (error) { if (moved || !activeForce && !damagedPages.has(page)) throw error; }
    }
    return [new Uint8Array(size * size), new Uint8Array(size * size)];
  }
  async function bakeStep() {
    if (!valid()) return null;
    // Another desk may have baked lights since this one last looked.
    const latest = await readManifest();
    if((unattended || latest?.ownership) && !sameSlots(latest?.ownership,assignmentHistory)) {
      assignmentHistory=latest?.ownership;
      packed=layoutFor(atlas,layout,inputLights,assignmentHistory,latest?.lights,records,view.materialManifest);
      lights=packed.lights;
    }
    // A reload or another desk can have advanced this same force while we waited.
    if (unattended) activeForce = requestedForce || latest?.forceRound || null;
    else if (!forcePending) activeForce = latest?.forceRound || null;
    if (unattended) {
      manifest = {...(latest || {pages: packed.pages}), lights: {}};
      const pages = new Set(Object.values(latest?.lights || {}).flatMap(e => e.pages || [e.page]));
      for (const page of pages) {
        if (JSON.stringify(latest.pageIntegrity?.[page]) === JSON.stringify(storedManifest?.pageIntegrity?.[page]) && storedManifest) continue;
        damagedPages.delete(page);
        await probePage(latest, page);
      }
      unavailable.clear();
      for (const [id, entry] of Object.entries(latest?.lights || {}))
        if ((entry.pages || [entry.page]).some(page => !presentPages.has(page))) unavailable.add(id);
      storedManifest = latest;
    }
    if (packed.ownershipReset) manifest = { ...manifest, lights: {} };
    if (latest && !packed.ownershipReset) {
      for (const [id, entry] of Object.entries(packed.entries)) if (lights.find(l => l.device === id)?.kind === 3)
        entry.scale = Number.isFinite(latest.lights[id]?.scale) && latest.lights[id].scale > 0
          ? latest.lights[id].scale : undefined;
      for (const [device, e] of Object.entries(latest.lights))
        if (!unavailable.has(device)) manifest.lights[device] = e;
    }
    if (activeForce) manifest.forceRound = activeForce;
    else delete manifest.forceRound;
    if (!unattended && forcePending && latest?.forceRound !== activeForce && lights.some(l => isStale(l.device))) {
      // Persist intent under the lease BEFORE GPU work, including the first light.
      const start = { ...(latest || manifest), lights: { ...manifest.lights },
        ...(packed.ownershipReset ? { ownership: packed.ownership } : {}), forceRound: activeForce, complete: false };
      delete start.bakeJob;
      const r = await api(path, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(start) });
      if (!r.ok) throw new Error('Could not save the bake manifest.');
      manifest = start;
    }
    forcePending = false;
    for (const [id, lamp] of held) {
      const expected = packed.entries[id];
      if (!expected || lamp.entry.key !== expected.key || lamp.entry.location !== expected.location ||
          (lamp.entry.forceRound ?? null) !== activeForce || !lamp.members.size && pagesStale(id)) held.delete(id);
    }
    const light = lights.find(l => needsWork(l.device));
    if (!light) {
      if (held.size) await publishHeld(latest);
      return null;
    }
    const id = light.device;
    if (unattended) {
      const saved = await restoreLamp(light);
      if (!valid()) return null;
      if (saved) { held.set(id, saved); return id; }
    }
    return renderLamp(light, latest);
  }
  function chartsFor(id) {
    const s = packed.slots[id];
    const owned=new Map(s.assignments?.map(a=>[a.chart,a]));
    return packed.banks.flatMap(bank=>bank.charts.flatMap(c=>{
      const a=owned.get(c.id);
      return a?.bank===bank.bank || !s.assignments && bank.bank===s.bank && (s.receivers || [s.room]).includes(c.room)
        ? [{...c,page:c.page+packed.offsets[bank.bank],channel:a?.channel ?? s.channel}] : [];
    }));
  }
  const rawURL = id => {
    const hash = fingerprint(); hash.add(id);
    return `${path}/raw/${hash.key()}.bin`;
  };
  async function restoreLamp(light) {
    const id = light.device, expected = packed.entries[id];
    try {
      const r = await api(rawURL(id), {cache: 'no-store'});
      if (r.status === 409) throw bakeHTTPError('Could not read the raw lamp', 409);
      if (!r.ok) return null;
      const saved = await decodeRawLamp(await r.blob(), id, size, checkpoint);
      const {entry, members} = saved;
      if (entry.page !== expected.page || (entry.forceRound ?? null) !== activeForce ||
          (light.kind === 3 && !Number.isFinite(entry.scale)) ||
          (members.size ? expected.pages.length !== members.size || expected.pages.some(p => !members.has(p)) : pagesStale(id))) return null;
      const evidence = lightFreshness({light, entry, expected: {...expected, ...(light.kind === 3 ? {scale: entry.scale} : {})},
        forceRound: activeForce, occluders: shadowEvidence.get(id), gridLayout: (runGridLayout ||= gridLayout(plan)).hash});
      if (!evidence.gridFresh) return null;
      const grid = await api(`${path}/grid/${entry.grid}.bin`, {headers: {'If-None-Match': '*'}});
      if (grid.status === 409) throw bakeHTTPError('Could not read the lighting grid', 409);
      if (grid.ok || grid.status === 304) return saved;
      missingGrids.add(entry.grid);
      presentGridKeys.delete(entry.grid);
      gridReceipts.delete(entry.grid);
      return null;
    } catch (error) {
      if ([401, 409].includes(error.status)) throw error;
      return null;
    }
  }
  async function renderLamp(light, latest) {
    const id = light.device, gridOnly = !pagesStale(id), charts = chartsFor(id);
    const pages = [...new Set(charts.map(c => c.page))];
    const rendered = [];
    const entry = packed.entries[id];
    runGridLayout ||= gridLayout(plan);
    const existingGrid = !activeForce && gridReceipts.get(entry.grid) === runGridLayout.hash;
    let gridUpload = null, accumulator = null, data = null, indices = null, shadows = null;
    let lightGrid = {points: 0, bytes: 0, ms: 0, maskMs: 0, foldedOrDropped: 0};
    try {
      if (entry.grid && !existingGrid) {
        await view.bake?.idle?.();
        if (!valid()) return null;
        data = gridData();
        const {source, range} = bakedLightSource(plan, light);
        indices = pointsInRange(data.layout, data.points, source, range);
        const measured = await maskGridIndices(data.points, data.bvh, data.layout, indices, data.mask, async () => {
          await checkpoint();
          if (view.bake?.state?.().paused || view.ready === false || view.yardSettling) await view.bake?.idle?.();
          if (!valid()) throw new Error('The bake round changed.');
        });
        lightGrid = {points: indices.length, bytes: 0, ms: 0, foldedOrDropped: 0, ...measured, bvhMs: data.bvhMs};
        data.bvhMs = 0;
        const start = performance.now();
        accumulator = createGridAccumulator(renderer, data.points, indices, light.emitters?.length || 1);
        lightGrid.ms += performance.now() - start;
      }
      if (lightGrid.points) grid = {...lightGrid};
      onGrid({...grid});
      for (const [pageIndex, p] of pages.entries()) {
        if (gridOnly && !accumulator) break;
        if (gridOnly && pageIndex > 0) break;
        const page = p;
        const mine = charts.filter(c => c.page === p);
        // A live/manifest read can span the start of an editor gesture. Check
        // again before even clearing a render target, as well as between samples.
        await view.bake?.idle?.();
        if (!valid()) return null;
        const onSample = accumulator && pageIndex === 0 ? (texture, sample, far) => {
          const start = performance.now();
          accumulator.sample(texture, sample.source, far, sample.emitter ?? 0, sample.visibilityWeight ?? sample.weight);
          lightGrid.ms += performance.now() - start;
        } : null;
        shadows ||= await createLampShadows(bakeView, light, checkpoint);
        const pixels = await renderPage(bakeView, renderer, mine, size, light, layout, atlas,
          {deferBounce:true, deferSumEncoding:true, checkpoint, onSample, shadows});
        await checkpoint();
        if (!valid()) return null;
        if (!gridOnly) rendered.push({page, charts:mine, ...(light.kind === 3 ? pixels : {bytes:pixels})});
      }
      if (accumulator) {
        const start = performance.now(), values = accumulator.read(), emitters = light.emitters?.length || 1;
        for (let i = 0; i < indices.length; i++) if (data.mask[indices[i]] === 2) values.fill(GRID_INVALID, i * emitters, (i + 1) * emitters);
        lightGrid.ms += performance.now() - start;
        gridUpload = await encodeGridChunk({layoutHash: data.layout.hash, device: id, emitters, indices, values});
        if (gridUpload.length > MAX_CHUNK_BYTES) throw new Error('Grid chunk exceeds 8 MiB.');
        if (gridUpload[0] !== 0x1f || gridUpload[1] !== 0x8b) throw new Error('Grid compression is unavailable.');
        lightGrid.bytes = gridUpload.length;
        runChunks.set(id, {indices, values, emitters});
        entry.gridLayout = data.layout.hash;
      } else if (existingGrid) entry.gridLayout = runGridLayout.hash;
      if (lightGrid.points) grid = {...lightGrid};
      onGrid({...grid});
    } finally { shadows?.dispose(); accumulator?.dispose(); }
    if (light.kind === 3 && !gridOnly) {
      const scale = await encodeSumPages(rendered, size);
      if (!valid()) return null;
      light.scale = scale;
      for (const r of rendered) { filterCharts(r.bytes, r.charts, size); delete r.irradiance; }
      packed.entries[id].scale = light.scale;
    }
    // The room fill travels in the manifest entry; the pages hold visibility only.
    const fill = gridOnly ? manifest.lights[id].fill : roomFills(rendered, size, light);
    for (const r of rendered) dilateCharts(r.bytes, r.charts, size);
    const result = {...entry, fill, ...(activeForce ? {forceRound: activeForce} : {})};
    async function saveGrid() {
      if (!gridUpload) return;
      const r = await api(`${path}/grid/${entry.grid}.bin`, {method: 'POST', headers: {'Content-Type': 'application/octet-stream'}, body: gridUpload});
      if (!r.ok) throw new Error('Could not save the light-visibility grid.');
      missingGrids.delete(entry.grid);
      runGrids.set(id, {...lightGrid});
    }
    if (!valid()) return null;
    if (unattended) {
      await saveGrid();
      try {
        const {body, members} = await encodeRawLamp(id, result, size, rendered, checkpoint);
        if (!valid()) return null;
        const r = await api(rawURL(id), {method: 'POST', body});
        if (!r.ok) throw new Error(`Could not save the raw lamp (HTTP ${r.status}).`);
        if (!valid()) return null;
        held.set(id, {entry: result, members});
      } catch (error) {
        if ([401, 409].includes(error.status)) throw error;
        if (!valid()) return null;
        // A finished lamp whose raw save failed must land before any more rendering.
        return await publishHeld(latest, [id, {entry: result, rendered}]) ? id : null;
      }
    } else if (!await publish(latest, [[id, {entry: result, rendered}]], saveGrid)) return null;
    return id;
  }
  async function publishHeld(latest, extra) {
    try {
      await onPhase('Saving');
      const lamps = [...held];
      if (extra) lamps.push(extra);
      if (!await publish(latest, lamps)) return false;
      held.clear();
      return true;
    } finally {
      codec.stopEncoders?.();
      await onPhase('bake');
    }
  }
  async function publish(latest, lamps, saveGrid) {
    if (!valid()) return false;
    const next = {...manifest, pages: packed.pages, densities: packed.densities, ownership: packed.ownership,
      formats: Array(packed.pages).fill('ktx2'), lights: {...manifest.lights}};
    for (const [device, entry] of Object.entries(next.lights))
      if (entry.key !== packed.entries[device]?.key || entry.location !== packed.entries[device]?.location || unavailable.has(device)) delete next.lights[device];

    // Read all moved sources before any upload. A merged destination uses
    // these bytes as its base so the move cannot overwrite the new channel.
    const moves = new Map();
    for (const [device, entry] of Object.entries(next.lights)) {
      const expected = packed.entries[device];
      for (let i = 0; i < expected.pages.length; i++) {
        const page = expected.pages[i], before = (entry.pages || [entry.page])[i];
        if (before === page || moves.has(page)) continue;
        const r = await api(`${path}/${before}.png`);
        if (!r.ok) throw new Error('Could not preserve the later light bank.');
        moves.set(page, new Uint8Array(await r.arrayBuffer()));
      }
      // A layout change does not renew evidence for a grid or model shadows.
      next.lights[device] = {...expected, occluders: entry.occluders,
        ...(expected.grid && expected.grid === entry.grid && entry.gridLayout ? {gridLayout: entry.gridLayout, gridRule: entry.gridRule} : {}),
        ...(entry.forceRound ? {forceRound: entry.forceRound} : {}), ...(entry.fill ? {fill: entry.fill} : {})};
    }

    const patches = new Map();
    for (const [id, lamp] of lamps) {
      const expected = packed.entries[id];
      const charts = lamp.members?.size ? chartsFor(id) : [];
      const rendered = lamp.rendered || [...lamp.members].map(([oldPage, member]) => {
        const page = expected.pages[lamp.entry.pages.indexOf(oldPage)];
        return {page, member, charts: charts.filter(c => c.page === page)};
      });
      for (const patch of rendered) {
        if (!patches.has(patch.page)) patches.set(patch.page, []);
        patches.get(patch.page).push(patch);
      }
      next.lights[id] = {...lamp.entry, pages: expected.pages, page: expected.page};
      if (next.lights[id].scale !== undefined) expected.scale = next.lights[id].scale;
    }
    delete next.sky;
    next.round = round;
    next.complete = lights.every(light => {
      const expected = packed.entries[light.device], entry = next.lights[light.device];
      if (!expected) return true;
      const evidence = lightFreshness({light, entry, expected, manifest: next, forceRound: activeForce,
        occluders: shadowEvidence.get(light.device), ...(unattended ? {gridLayout: runGridLayout?.hash} : {})});
      return unattended ? evidence.gridFresh && !missingGrids.has(entry.grid) : evidence.fresh;
    });
    if (next.complete) delete next.forceRound;

    const uploads = new Map(), uploaded = new Set();
    next.pageIntegrity = Object.fromEntries(Object.entries({...manifest.pageIntegrity, ...latest?.pageIntegrity})
      .filter(([page]) => Number(page) < next.pages));
    const beforeIntegrity = {...next.pageIntegrity};
    async function upload(page, bytes) {
      if (!valid()) return;
      const r = await api(`${path}/${page}.png`, {method: 'POST', headers: {'Content-Type': 'image/ktx2'}, body: bytes});
      if (!r.ok) throw new Error('Could not save the lightmap.');
      const saved = await r.json();
      next.pageIntegrity[page] = {size: bytes.length, digest: saved.digest || saved.etag,
        ...(saved.version ? {version: saved.version} : {})};
      pendingPages.set(pendingKey(page), {before: JSON.stringify(beforeIntegrity[page]), after: next.pageIntegrity[page]});
      uploaded.add(page);
    }
    await composePages([...patches.keys()], async page => {
      if (!valid()) return;
      const channels = await pageData(page, moves.get(page));
      for (const {charts, bytes, member} of patches.get(page)) {
        const pixels = member ? await inflatePatch(member, size) : bytes;
        mergeCharts(channels, charts, pixels, size, member ? 1 : 4);
      }
      if (!valid()) return;
      uploads.set(page, await codec.encode({width: size, height: size, channels}));
    });
    if (!valid()) return false;
    for (const [page, bytes] of moves) if (!patches.has(page)) uploads.set(page, bytes);
    let empty;
    for (let page = 0; page < packed.pages; page++) {
      if (!valid()) return false;
      if (patches.has(page) || uploads.has(page) || await exists(api, `${path}/${page}.png`)) continue;
      empty ||= await codec.encode({width: size, height: size,
        channels: [new Uint8Array(size * size), new Uint8Array(size * size)]});
      uploads.set(page, empty);
    }
    for (const [page, legacy] of legacyPages)
      if (!patches.has(page) && !uploads.has(page) && await legacyUpload(page, legacy, latest)) uploads.set(page, legacy.bytes);
    // Prepare every replacement before changing any stored page. Only encoded
    // bytes survive composition, and these independent writes share one lease.
    if (uploads.size && beginCommit) await checkpoint();
    return publishWithCommit(uploads, async () => {
      if (unattended) await composePages([...uploads.keys()], page => upload(page, uploads.get(page)));
      else for (const [page, bytes] of uploads) await upload(page, bytes);
      if (!valid()) return false;
      await saveGrid?.();
      if (!valid()) return false;
      const published = signed(next);
      const r = await api(path, {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(published)});
      if (!r.ok) throw new Error('Could not save the bake manifest.');
      manifest = storedManifest = published;
      assignmentHistory = packed.ownership; packed.ownershipReset = false; legacyPages.clear();
      for (const page of uploaded) {
        pendingPages.delete(pendingKey(page)); presentPages.add(page); damagedPages.delete(page);
      }
      for (const [id, {entry}] of lamps) {
        if (entry.gridLayout && entry.gridRule === GRID_MASK_RULE) {
          gridReceipts.set(entry.grid, entry.gridLayout); presentGridKeys.add(entry.grid);
        }
        unavailable.delete(id);
      }
      return true;
    });
  }
  async function bakeNext() {
    await ready;
    if (!enabled || !valid() || busy) return null;
    if (!held.size && !lights.some(l => needsWork(l.device))) return null;
    busy = true;
    try {
      return await withBakeLease(request, path, who, valid, async check => {
        checkpoint = check;
        try { return await bakeStep(); } finally { checkpoint = async () => {}; }
      });
    } catch (error) {
      if (error instanceof CancelledWrite) return null;
      throw error;
    } finally { busy = false; }
  }
  // Record that this round's bake is whole when nothing was left to bake (B15).
  async function settleManifest() {
    await ready;
    if (!enabled || !valid() || held.size || lights.some(l => isStale(l.device))) return false;
    if (manifest.round === round && manifest.complete === true && !unsigned(manifest) && !legacyPages.size) return false;
    return withBakeLease(request, path, who, valid, async check => {
      await check();
      // A lightless house has no allocated banks, but the manifest contract
      // still reserves one page; no light references it and no upload is needed.
      const pages = Math.max(1, packed.pages);
      const latest = await readManifest() || {pages, lights: {}, ownership: packed.ownership,
        densities: packed.densities, formats: Array(pages).fill('ktx2')};
      if (!valid() || (latest.round === round && latest.complete === true && !unsigned(latest) && !legacyPages.size)) return false;
      const whole = lights.every(l => !packed.entries[l.device] || lightFreshness({
        light: l, entry: latest.lights[l.device], expected: packed.entries[l.device], manifest: latest,
        occluders: shadowEvidence.get(l.device), present: presentPages, pageErrors: damagedPages,
        gridLayout: (runGridLayout ||= gridLayout(plan)).hash, presentGrids: presentGridKeys}).gridFresh);
      if (!whole) {
        // A competing write made this bake incomplete. Keep subsequent stale-light checks current.
        manifest = latest;
        return false;
      }
      const next = signed({ ...latest, round, complete: true }); delete next.forceRound;
      next.pageIntegrity = { ...latest.pageIntegrity };
      const uploads = new Map();
      for (const [page, legacy] of legacyPages)
        if (await legacyUpload(page, legacy, latest)) uploads.set(page, legacy.bytes);
      if (uploads.size && beginCommit) await check();
      return publishWithCommit(uploads, async () => {
        for (const [page, bytes] of uploads) {
          const r = await api(`${path}/${page}.png`, { method: 'POST', headers: { 'Content-Type': 'image/ktx2' }, body: bytes });
          if (!r.ok) throw new Error('Could not save the lightmap.');
          const saved = await r.json();
          next.pageIntegrity[page] = {size: bytes.length, digest: saved.digest || saved.etag,
            ...(saved.version ? {version: saved.version} : {})};
        }
        await check();
        const r = await api(path, { method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(next) });
        if (!r.ok) throw new Error('Could not save the bake manifest.');
        manifest = next;
        legacyPages.clear();
        return true;
      });
    });
  }
  async function settle() {
    try {
      const result = await settleManifest();
      if (enabled && manifest && packed && valid()) {
        try {
          const copies = placedCopies(plan, records || {});
          if (runGrids.size || copies.length) {
            runGridLayout ||= gridLayout(plan);
            const totals = {points:0, bytes:0, ms:0, maskMs:0, foldedOrDropped:0};
            for (const g of runGrids.values()) for (const k of ['points', 'bytes', 'ms', 'maskMs']) totals[k] += g[k] || 0;
            // Stats use plan placement centres (metres); loaded viewer mesh bounds
            // are unavailable in the editor's display:false bake.
            // A partial rebake can still fold against lamps reused from storage.
            for (const l of copies.length ? lights : []) {
              const e = manifest.lights[l.device];
              if (runChunks.has(l.device) || !e?.grid || isStale(l.device)) continue;
              const r = await api(`${path}/grid/${e.grid}.bin`);
              if (!r.ok) throw new Error('Could not read the light-visibility grid for model stats.');
              const bytes = new Uint8Array(await r.arrayBuffer());
              const chunk = await decodeGridChunk(bytes);
              if (!valid()) return result;
              if (chunk.device !== l.device || chunk.layoutHash !== runGridLayout.hash) throw new Error('Grid stats layout mismatch.');
              runChunks.set(l.device, chunk);
              if (!runGrids.size) { totals.points += chunk.indices.length; totals.bytes += bytes.length; }
            }
            const table = emitterTable(lights, new Set(runChunks.keys()), manifest, {plan});
            for (const copy of copies) {
              const centre = new THREE.Vector3(...copy.at);
              const half = new THREE.Vector3(...copy.scale.map(v => Math.max(.01, Math.abs(v) * .1524)));
              centre.y += half.y;
              const box = new THREE.Box3(centre.clone().sub(half), centre.clone().add(half));
              const chosen = chooseEmitters(box, table, {layout:runGridLayout, chunks:runChunks});
              if (chosen.folded || chosen.dropped) totals.foldedOrDropped++;
            }
            grid = {...grid, ...totals};
            onGrid({...grid});
          }
        } catch (error) {
          if (!statsWarned) { statsWarned = true; console.warn('Model lighting stats unavailable:', error); }
          if (valid()) { grid = {...grid, foldedOrDropped:0}; onGrid({...grid}); }
        }
      }
      return result;
    } finally { gridCache.clear(); gridReceipts.clear(); runChunks.clear(); runGrids.clear(); runGridLayout = null; }
  }
  return { staleLights, bakeNext, settle, saving: () => committing, forcePending: () => forcePending, cancel() { cancelled = true; held.clear(); gridCache.clear(); gridReceipts.clear(); runChunks.clear(); runGrids.clear(); runGridLayout = null; }, progress: () => ({
    done: packed && manifest ? lights.length - lights.filter(l => needsWork(l.device)).length : 0,
    total: enabled ? lights.length : 0,
    grid: {...grid},
  }) };
}
