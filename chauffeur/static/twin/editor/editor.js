import { confirmDraftReset } from './dialog.js';
import { isSceneSearchTarget } from './scene_search_target.js';
import { mountTwin } from '../twin_view.js';
import { mountSlowFrameGuard } from './slow_frame_guard.js';
import { mountViewMode } from './view_mode.js';
import { mountLighting } from './lighting.js';
import { mountLightPreview } from './light_preview.js';
import { mountGameView } from './game_view.js';
import { runDirector } from '../twin_director.js';
import { request, createPolling, idleInterval, buildInterval, checkpoint, plain, report, active, session } from './api.js';
import * as api from './api.js';
import { createPanel } from './panel.js';
import { parseBedPlantRefId } from '../bed_plants.js';
import { rememberBedPlantNote } from './bed_card.js';
import { createSceneTools } from './scene_tools.js';
import { createDraw } from './draw.js';
import { createHistory } from './history.js';
import { mountHouses } from './houses.js';
import { createPauses, applyRegistration, invertRegistration } from './pauses.js';
import { createTimeline } from './timeline.js';
import { createPlace } from './place.js';
import { createRoofTools } from './roof_tools.js';
import { createLotTools, streetView, streetSegment } from './lot_tools.js';
import { createTerrainTools } from './terrain_tools.js';
import { createLibrary } from './library.js';
import { createFlags } from './flags.js';
import { createDevicePlacement } from './device_placement.js';
import { createBuildGhosts } from './build_ghosts.js';
import { createStatusChip } from './status_chip.js';
import { createBakeQueue, startEditorBake, startFinishedLightBake } from './bake_queue.js';
import { createLookQueue } from './look_queue.js';
import { createSteps } from './steps.js';
import { createChecks } from './checks.js';
import { createEditQueue } from './edit_queue.js';
import { applyLocal, LocalMissing, mirrorSwitchRepair } from './local_ops.js';
import { mountIcons } from './icons.js';
import { createDock } from './dock.js';
import { mountDialogs } from './dialog.js';
import { createContextMenu } from './context_menu.js';
import { houseMaterialsShelf } from './house_materials.js';
import { createVisibility, existingPostIds, postParentId } from './visibility.js';
import { editorBakeText, PARITY_PROVEN, parityOpKey, parityOpKeys, planContentKey, planRenderKey, planText } from '../scene_parity.js';

const el = id => document.getElementById(id);
const notSaved = label => `${label} ${label === 'The selected pieces' ? 'were' : 'was'} not saved`;
const STREAM_ONLY = new Set(['piece', 'stage', 'stream_reset', 'log']);
const emptyPlan = () => ({ schema: 'chauffeur.twin.plan/2', units: 'ft', buildings: [], site: {}, materials: {} });

export async function boot() {
  const hooks = window.__editor = { ready: false };
  let street;
  try { street = await api.openStreetHouse(); }
  catch (error) { report(error); return; }
  // Household-only controllers are never constructed in a street workspace.
  const idleController = { setRound() {}, update() {}, request() {}, dispose() {}, render() {},
    open() {}, close() {}, sync() {}, message() {}, readOnly() {}, reset() {} };
  let view = null, snapshot = { plan: null, rounds: [], cost: {}, build: null };
  let sheets = { sources: [], page_roles: [] };
  let currentBuild = null, ghostBuild = null, renderedGhosts = 0;
  // The plan the scene last settled or took over, and its render key. view.plan cannot say this: a preview and its
  // cancel write there too.
  let drawnPlan = null, lastScene = '';
  const drew = plan => { drawnPlan = plan; lastScene = planRenderKey(plan); };
  let mirrorRepairAttempted = false;
  let resuming = false, stopping = false;
  let menuBusy = false, directing = false, downloading = false, advancedBase = null, lastStepKey = '';
  let tools = null, draw = null, history = null, pauses = null, timeline = null, place = null, library = null, previewing = false, lastSummary = '';
  let roofTools = null, lot = null, flags = null, devices = null, terrain = null, aimed = false;
  const gestureActive = () => !!(tools?.dragging?.() || lot?.dragging?.() || devices?.dragging?.()
    || terrain?.dragging?.() || library?.dragging?.());
  let buildGhosts = null, checks = null, houses = null, drawingStarted = false;
  const bakeQueue = street ? idleController : createBakeQueue({keyParts: () => view?.bake?.keyParts?.()});
  const backgroundBake = {...bakeQueue, round: () => snapshot.current_round,
    bakeFinishedLight: runtime => startFinishedLightBake(bakeQueue, runtime, () => snapshot.current_round),
    bake: (runtime, force) => startEditorBake(bakeQueue, runtime, () => snapshot.current_round, force, start => statusChip.publishInTab(start))};
  const statusChip = street ? idleController : createStatusChip(el('editor-chip'), {
    queue: bakeQueue,
    getSnapshot: () => snapshot, getRuntime: () => view?.bake,
    post: (path, body) => path === 'draft/reset' ? (history?.perform ?? (fn => fn()))(async () => {
      const result = await request(path, 'POST', body, 'twin');
      await polling.refreshState(); return result;
    }, { onError: null }) : request(path, 'POST', body, 'twin'),
    refresh: () => polling.refreshState(), confirmReset: confirmDraftReset,
    reset: async () => {
      draw?.cancel(); await loadSheets();
      if (timeline?.preview()) await timeline.now(); else await renderScene();
      history?.sync();
    },
  }), seenBuildRounds = new Set();
  const lifecycle = new AbortController();
  const lookQueue = street ? idleController : createLookQueue({
    view: () => hooks.ready && !previewing && !resuming && !active(currentBuild) && !session.signedOut ? view : null,
    busy: () => gestureActive() || checkPointers.size || queue.pending() || answersPending || optimistic ||
      !view?.ready || view.houseSettling || view.yardSettling || view.hasPendingPreview?.({release:true}),
    baking: () => {
      const job = bakeQueue.active?.();
      return view?.bake?.state?.().baking || job?.state === 'running' && job.kind !== 'cooked' && !job.for_cook;
    },
    onChange: state => statusChip.updateLooks?.(state),
  });
  let publishedRound;
  function notePublished(round) {
    if (round === undefined || round === publishedRound) return;
    publishedRound = round;
    lookQueue.request('published');
  }
  async function checkPublished() {
    if (street || !hooks.ready || document.hidden || session.signedOut) return;
    try {
      const response = await fetch((window.chfBase ?? '../') + 'api/house/twin/revision',
        {cache:'no-cache',signal:lifecycle.signal});
      if (response.ok && !lifecycle.signal.aborted) notePublished((await response.json()).round);
    } catch { /* The next update or editor poll reads the published round. */ }
  }
  const checkEditsToggle = el('editor-check-edits');
  let checkEdits = false, checkTimer = null, checkPending = false, checkRevision = 0, lastEditLabel = '';
  let checkAttempts = 0;
  const checkPointers = new Set();
  const refreshPending = new Set();
  let refreshTopLevel = false, refreshAttempts = 0, refreshInLane = 0;
  // A late answer may regenerate the same building. Failed requests release
  // this guard during retry backoff, so offline previews still get repaired.
  let answersPending = 0;
  const provenOp = (op, plan = null) => {
    const keys = parityOpKeys(op, plan);
    return keys.length > 0 && keys.every(key => PARITY_PROVEN.has(key));
  };
  const operationNames = (operation, plan = null) => operation.op === 'batch'
    ? parityOpKeys(operation, plan) : parityOpKey(operation, plan);
  function scheduleBuildingRefresh(ids, topLevel = false) {
    for (const id of ids || []) if (id != null) refreshPending.add(id);
    refreshTopLevel ||= topLevel;
    refreshAttempts = 0;
    if (refreshPending.size || refreshTopLevel) scheduleEditCheck();
  }
  try { checkEdits = localStorage.getItem('twin-check-edits') === 'true'; } catch { /* Keep the opt-in in memory. */ }
  checkEditsToggle.checked = checkEdits;
  function cancelEditCheck() {
    ++checkRevision; clearTimeout(checkTimer); checkTimer = null; checkPending = false;
    checkAttempts = 0; refreshAttempts = 0;
  }
  function scheduleEditCheck(attempts = 0) {
    clearTimeout(checkTimer);
    if ((!checkEdits && !refreshPending.size && !refreshTopLevel) || lifecycle.signal.aborted) return;
    checkAttempts = attempts;
    checkPending = true;
    const version = ++checkRevision;
    checkTimer = setTimeout(async () => {
      checkTimer = null;
      if (version !== checkRevision || lifecycle.signal.aborted) return;
      // Include queued steps waiting for their history turn, before send starts.
      // A hung fetch defers refresh until the browser gives up; backoff releases it.
      if (answersPending || queue.state().saving || checkPointers.size || gestureActive()) { scheduleEditCheck(checkAttempts); return; }
      const label = lastEditLabel || 'The last change';
      try {
        if (refreshPending.size || refreshTopLevel) {
          ++refreshInLane;
          sceneWork = sceneWork.catch(report).then(async () => {
            if (version !== checkRevision || lifecycle.signal.aborted || answersPending || queue.state().saving || checkPointers.size || gestureActive()) return;
            if (!refreshPending.size && !refreshTopLevel) return;
            const ids = [...refreshPending], topLevel = refreshTopLevel;
            refreshPending.clear(); refreshTopLevel = false;
            try {
              const plan = shownPlan(), result = await view.refreshBuildings(ids, plan);
              refreshAttempts = 0;
              if (result?.adopted !== false) drew(plan);
              tools?.refresh(); library?.refresh(); devices?.refresh();
            } catch (error) {
              console.warn('Building refresh failed', error);
              for (const id of ids) refreshPending.add(id);
              refreshTopLevel ||= topLevel;
              ++refreshAttempts;
            }
          }).finally(() => { --refreshInLane; });
          await sceneWork;
        } else await sceneWork;
        if (version !== checkRevision || lifecycle.signal.aborted) return;
        if (refreshPending.size || refreshTopLevel) {
          if (refreshAttempts <= 10) scheduleEditCheck(checkAttempts);
          else checkPending = false;
          return;
        }
        if (!checkEdits) { checkPending = false; return; }
        const result = await view?.verifyParity();
        if (version !== checkRevision || !checkEdits || lifecycle.signal.aborted) return;
        if (result?.ok === null) {
          if (++checkAttempts < 10) { scheduleEditCheck(checkAttempts); return; }
          checkPending = false;
          el('editor-status').textContent = 'Edit check skipped: the scene did not settle';
          return;
        }
        checkPending = false;
        if (result?.ok === false) {
          const count = new Set(result.diffs.map(d => d.owner)).size;
          el('editor-status').textContent = `Edit check: ${label} left ${count} ${count === 1 ? 'piece' : 'pieces'} out of date`;
          console.table(result.diffs);
        }
      } catch (error) { if (version === checkRevision) checkPending = false; console.warn('Edit check failed', error); }
    }, 600);
  }
  checkEditsToggle.addEventListener('change', () => {
    checkEdits = checkEditsToggle.checked;
    try { localStorage.setItem('twin-check-edits', String(checkEdits)); } catch { /* Keep in memory. */ }
    cancelEditCheck();
    if (refreshPending.size || refreshTopLevel) scheduleEditCheck();
  }, { signal: lifecycle.signal });
  const checkActivity = event => {
    if (event.type === 'pointerdown') checkPointers.add(event.pointerId);
    if (event.type === 'pointerup' || event.type === 'pointercancel') checkPointers.delete(event.pointerId);
    if (checkPending) scheduleEditCheck(checkAttempts);
    // Library rows and pad ordering can own a pointer outside the scene
    // arbiter. Pay for answers under them after their release handlers have run too.
    if (owed && ['pointerup', 'pointercancel', 'keyup'].includes(event.type)) gestureEnded().catch(report);
  };
  for (const type of ['pointerdown', 'pointermove', 'pointerup', 'pointercancel', 'keydown', 'keyup', 'input'])
    document.addEventListener(type, checkActivity, { capture: true, signal: lifecycle.signal });
  window.addEventListener('blur', () => { checkPointers.clear(); if (checkPending) scheduleEditCheck(checkAttempts); }, { signal: lifecycle.signal });
  let visibilityHouse = street?.visibilityHouse || 'current', visibilityLoaded = false;
  const visibilityKey = street?.visibilityKey || 'chauffeur.editor.visibility.house';
  try { visibilityHouse = localStorage.getItem(visibilityKey) || visibilityHouse; } catch { /* Storage can be unavailable. */ }
  const visibility = createVisibility({ houseId: visibilityHouse });
  const existingPieceIds = plan => {
    const ids = [];
    function visit(value) {
      if (!value || typeof value !== 'object') return;
      if (typeof value.id === 'string') ids.push(value.id);
      for (const child of Object.values(value)) if (typeof child === 'object') visit(child);
    }
    visit(plan);
    ids.push(...existingPostIds(plan));
    return ids;
  };
  function loadVisibility(houseId, plan) {
    visibilityHouse = houseId || 'current'; visibilityLoaded = true;
    try { localStorage.setItem(visibilityKey, visibilityHouse); } catch { /* Keep in memory. */ }
    visibility.forHouse(visibilityHouse, existingPieceIds(plan));
  }
  const isPickable = candidate => {
    const id = candidate?.id ?? candidate?.pieceId;
    if (candidate?.kind === 'bed_plant') {
      const bedId = candidate.bedId || parseBedPlantRefId(id)?.bedId;
      return visibility.isPickable({ ...candidate, parentPieceId: bedId, visibilityKind: 'planting' });
    }
    const building = candidate?.building ?? candidate?.buildingId;
    const owner = shownPlan()?.buildings?.find(b => b.id === building);
    const piece = [...(owner?.anchors || []), ...(owner?.items || []), ...(shownPlan()?.site?.furniture || []), ...(shownPlan()?.site?.planting || [])].find(p => p.id === id);
    const postParent = ['porch_post','porch_stair','porch_door','porch_fireplace','room_fireplace','run'].includes(candidate?.kind) && !candidate.parentPieceId && !candidate.porchId ? postParentId(owner, id) : null;
    const enriched = postParent ? { ...candidate, parentPieceId: postParent } : candidate;
    return visibility.isPickable(piece?.device ? { ...enriched, visibilityKind: 'device' }
      : piece?.object_kind === 'lamp' ? { ...enriched, visibilityKind: 'fixture' } : enriched);
  };
  const unsubscribeVisibility = visibility.subscribe(({ hidden, hiddenKinds }) => {
    view?.setHiddenPieces?.(hidden, hiddenKinds);
    tools?.visibilityChanged?.(); devices?.draw(); terrain?.refresh();
  });
  lifecycle.signal.addEventListener('abort', unsubscribeVisibility, { once: true });
  const dialogs = mountDialogs({ signal: lifecycle.signal });
  let welcomeShown = false, setupShown = false, materialBuilding = null;
  const dock = createDock({ host: el('editor-dock') });
  lifecycle.signal.addEventListener('abort', () => dock.dispose(), { once: true });
  const listen = (node, type, handler, options = {}) => { if (!street || !node.closest?.('[inert]')) node.addEventListener(type, handler, { ...options, signal: lifecycle.signal }); };
  const ghosts = new Map(), prompted = new Set();
  const panel = street ? street.panel(setStatus) : createPanel({ dock, afterSay: async () => { await polling.pollNow(true); },
    acceptPause: async () => {
      if (currentBuild?.state !== 'paused' || !currentBuild.pause) return false;
      if (currentBuild.pause.kind === 'draft') { pauses?.show(); return true; }
      await pauses?.accept(); return true;
    } });
  const canEdit = () => !previewing && !session.signedOut && !menuBusy && !directing;
  const stepState = () => ({ model: snapshot.model, sheets, build: currentBuild });
  const steps = street ? idleController : createSteps(el('editor-steps'), { state: stepState(), onOpen(name) {
    if (name === 'Check it') { place?.close(false); checks?.show(); }
    else { checks?.dismiss(false); place?.open(name); }
  } });
  // The generation strip is absent in manual editing. Keep every setup step
  // reachable from Your place using the same builder and opening path.
  const placeSteps = street ? idleController : createSteps(el('place-steps'), { state: stepState(), tabs: true, onOpen: name => steps.open(name) });
  // Keep the panel's check queue and its handler; only its display home moves.
  const checkCount = el('editor-flag-count');
  if (checkCount) el('editor-statusbar').append(checkCount);
  mountIcons(el('editor-toolbar'));
  const header = el('editor-top'), toolbar = el('editor-toolbar'), statusbar = el('editor-statusbar');
  function sizeShell() {
    const style = document.querySelector('.editor-shell').style;
    style.setProperty('--editor-header-bottom', `${header.getBoundingClientRect().bottom + 8}px`);
    style.setProperty('--editor-toolbar-bottom', `${toolbar.getBoundingClientRect().bottom}px`);
    style.setProperty('--editor-status-height', `${statusbar.getBoundingClientRect().height}px`);
    style.setProperty('--editor-rail-right', '16px');
  }
  // Menu panels are fixed so horizontal toolbar scrolling never clips them.
  for (const menu of document.querySelectorAll('.editor-toolbar-menu')) {
    listen(menu, 'toggle', () => {
      if (!menu.open) return;
      for (const other of document.querySelectorAll('.editor-toolbar-menu')) if (other !== menu) other.open = false;
      const box = menu.getBoundingClientRect();
      const panel = menu.querySelector('div, nav');
      if (panel) panel.style.left = `${Math.max(8, Math.min(box.left, window.innerWidth - 290))}px`;
    });
    listen(menu, 'click', event => {
      const action = event.target.closest?.('button, a');
      if (action && !action.disabled) menu.open = false;
    }, { capture: true });
  }
  listen(document, 'pointerdown', event => {
    for (const menu of document.querySelectorAll('.editor-toolbar-menu')) if (menu.open && !menu.contains(event.target)) menu.open = false;
  });
  listen(document, 'keydown', event => {
    if (isSceneSearchTarget(event.target) || event.key !== 'Escape' || event.defaultPrevented) return;
    const menu = [...document.querySelectorAll('.editor-toolbar-menu')].find(menu => menu.open);
    if (!menu) return;
    menu.open = false; menu.querySelector('summary')?.focus(); event.preventDefault(); event.stopImmediatePropagation();
  }, { capture: true });
  listen(el('editor-floor-add'), 'click', () => el('rail-add-level').click());
  listen(el('properties-your-place'), 'click', () => steps.open('Your files'));
  const materialSlots = [];
  const disposeMaterialSlots = () => { for (const row of materialSlots.splice(0)) row.dispose(); };
  lifecycle.signal.addEventListener('abort', disposeMaterialSlots, { once: true });
  const slotLibrary = { selected: () => library?.selected() || null,
    onSelect: fn => library?.onSelect(fn) || (() => {}), reveal: (...args) => library?.reveal(...args) };
  function cancelPropertyTools() {
    terrain?.cancel(); devices?.cancel(); roofTools?.cancel(); draw?.cancel();
  }
  function closeHouseMaterials() {
    const host = el('house-materials');
    disposeMaterialSlots(); host.replaceChildren(); materialBuilding = null;
    host.hidden = true; dock.properties.clear(host);
  }
  function openHouseMaterials(id, { lawn = false } = {}) {
    const building = shownPlan()?.buildings?.find(b => b.id === id) || tools?.floor()?.building || shownPlan()?.buildings?.[0];
    if (!building) { steps.open('Your files'); return; }
    cancelPropertyTools();
    lot?.cancel();
    const host = el('house-materials');
    // Reuse the shelf and preserve its inputs while the page is showing; a reopen
    // rebuilds so undo or Argyle edits made meanwhile are never shown stale.
    const showing = !host.hidden && host.parentElement?.classList.contains('properties-page') && !host.parentElement.hidden;
    if (!showing || materialBuilding !== building.id) {
      disposeMaterialSlots(); host.replaceChildren(); materialBuilding = building.id;
      houseMaterialsShelf(host, building, { houseOnly: !!street, library: slotLibrary, ownSlot: row => materialSlots.push(row), getPlan: shownPlan, getKit: () => houseKit, canEdit,
        op: applyOp, report, previewYardLook: plan => view?.previewYardLook?.(plan),
        getTier: () => view?.tier, grassDensityBudget: () => view?.grassDensityBudget?.(), grassStats: () => view?.grassStats?.(), plantStats: () => view?.plantStats?.() });
    }
    for (const row of materialSlots) row.refresh?.();
    dock.properties.render(host, { crumbs: [building.name || building.id, 'House materials'], back: () => dock.properties.clear(host),
      onLeave: closeHouseMaterials, reveal: !showing });
    if (lawn) host.querySelector('[data-yard-look="lawn"]')?.scrollIntoView({ block: 'nearest' });
  }
  let houseKit = {};
  for (const id of ['properties-house-materials', 'menu-house-materials']) listen(el(id), 'click', () => openHouseMaterials());
  listen(el('menu-settings'), 'click', () => { el('editor-menu').open = false; dialogs.openDialog('editor-settings', { title: 'Settings' }); });
  // Existing controls remain the owners of these two layer actions.
  listen(el('layer-sheet'), 'click', () => el('rail-sheet').click());
  dock.onResize(sizeShell);
  if (typeof ResizeObserver !== 'undefined') {
    const observer = new ResizeObserver(sizeShell);
    observer.observe(header);
    observer.observe(statusbar);
    lifecycle.signal.addEventListener('abort', () => observer.disconnect(), { once: true });
  }
  const currentRound = () => [...snapshot.rounds].reverse().find(row => !row.stale)?.id ?? null;
  const roundOf = state => state.current_round ?? state.round ?? [...(state.rounds || [])].reverse().find(row => !row.stale)?.id ?? null;
  const opInfo = new WeakMap();
  let pushing = false, optimistic = 0, sceneWork = Promise.resolve(), refusedSelection = null, refusedMembers = null, queueSignedOut = false, rollback = false;
  // An answer came under a gesture, or a settle gave way to one. The gesture's end pays, whoever owned the pointer.
  let owed = false;
  // A released preview needs the server's topology before it can be generated: its save pays, not a gesture's end.
  let awaitsSave = false;
  const queueOptions = {
    async send(operation) {
      const info = opInfo.get(operation);
      await info.ready;
      info.before = currentRound();
      let result;
      ++answersPending;
      try { result = await api.sendOp(operation, info.timing, street?.generation ?? null); }
      catch (error) {
        error.shown = true;
        if ([400, 409, 422].includes(error.status)) {
          if (!rollback && refusedSelection === null) refusedSelection = info.selection;
          if (info.members) refusedMembers = info.members;
          rollback = true;
        }
        throw error;
      }
      finally { --answersPending; }
      info.answer = performance.now();
      info.haveRound = result.round;
      const round = roundOf(result);
      // A poll may already have delivered a newer foreign round.
      if (round >= currentRound() || currentRound() == null) {
        snapshot = { ...snapshot, current_round: round, plan: result.plan, model: result.model, lighting: result.lighting ?? null,
          published: { ...snapshot.published, matches: round === snapshot.current_round && snapshot.published?.matches } };
        bakeQueue.setRound(snapshot.current_round);
        if (!snapshot.rounds.some(row => row.id === round)) snapshot.rounds = [...snapshot.rounds, { id: round }].slice(-50);
      }
      info.after = round;
      return { ...result, round };
    },
    onChange(change) {
      syncSaveState();
      // A refusal can land before the plan it refused is drawn: only the scene's own lane can compare then. Before the first house there is no plan to go back to.
      const undone = rollback || change.refused.length || change.dropped.length;
      rollback = false;
      if (change.plan && (undone || !pushing && optimistic && (planText(change.plan) !== planText(drawnPlan)
          || change.state.saved && awaitsSave))) reconcile();
      if (change.refused.length || change.dropped.length) {
        const first = change.refused[0];
        let text = first ? `${notSaved(first.label)}: ${first.reason}` : '';
        if (change.dropped.length) text += `${text ? '\n' : ''}Also undone because it needed that change: ${change.dropped.join(', ')}.`;
        window.showGlobalAlert(text);
        el('editor-status').textContent = text;
        if (refusedMembers) tools?.selectionStore?.set(refusedMembers);
        else tools?.select(refusedSelection);
        refusedSelection = null; refusedMembers = null;
      }
    },
    onSignedOut() { queueSignedOut = true; api.noticeSignedOut(); },
  };
  let queue = createEditQueue(queueOptions);
  const shownPlan = () => queue.shown() || snapshot.plan;
  // The one step that brings the scene to the plan on show, after an answer, a release or a cancel. It settles what
  // draws otherwise, a preview still owed and a lamp off its seat. The keys round to 0.001 ft and a bake signs its
  // lights to the last digit, so any other plan is still taken over, the bake with it. Under a gesture nothing moves.
  // A closed page owes nothing: its view is disposed, and work already in the lane ends without touching it.
  function reconcile() {
    sceneWork = sceneWork.catch(report).then(async () => {
      await view.openingsSettled?.();
      if (lifecycle.signal.aborted) return;
      if (gestureActive()) { owed = true; return; }
      owed = false;
      const plan = shownPlan();
      if (planRenderKey(plan) === lastScene && !view.hasPendingPreview?.({ release: !queue.state().saved })
          && view.acceptPlan(plan) !== false) {
        drew(plan); view.lightPreview?.refresh(); return;
      }
      const result = await settleView(plan, { op: null, correction: true });
      if (result.path !== 'superseded') { tools?.refresh(); library?.refresh(); devices?.refresh(); }
    });
    return sceneWork;
  }
  async function gestureEnded() {
    if (!owed) return;
    // A release can commit through promise lanes. Let it enqueue its local
    // settle before paying against the current shown plan.
    await new Promise(resolve => setTimeout(resolve, 0));
    if (!owed || gestureActive() || lifecycle.signal.aborted) return;
    const work = reconcile();
    sceneWork = work.catch(() => {});
    return work;
  }
  function syncSaveState() {
    const state = queue.state(), count = state.unsaved || state.saving;
    el('editor-save-state').textContent = state.saved ? 'Saved'
      : `${state.unsaved ? '' : 'Saving '}${count} ${count === 1 ? 'change' : 'changes'}${state.unsaved ? ' not saved' : ''}`;
    el('editor-toolbar-save-state').textContent = el('editor-save-state').textContent;
    if (view) { view.round = currentRound(); view.lighting = snapshot.lighting ?? null; }
    view?.bake?.syncBlocked?.();
  }
  async function settleView(plan, info) {
    if (lifecycle.signal.aborted) return { path: 'superseded', selection: null, buildings: [] };
    // A preview or a cancel may have written records into view.plan that it did not draw.
    const overwritten = planRenderKey(view.plan) !== lastScene, before = info.correction ? drawnPlan || view.plan : view.plan;
    const selection = info.selection ?? tools?.selected?.() ?? null;
    const buildingId = info.buildingId ?? selection?.buildingId ?? selection?.building ?? null;
    const building = view.plan?.buildings?.find(b => b.id === buildingId);
    const id = selection?.pieceId ?? selection?.id;
    const piece = ['walls', 'rooms', 'openings', 'joints', 'anchors', 'items']
      .flatMap(list => building?.[list] || []).find(p => p.id === id);
    const result = await view.settle(plan, { buildingId, levelId: info.levelId ?? piece?.level ?? null,
      touched: info.touched ?? null, selection, timing: info.timing ?? null, op: info.op ?? null });
    if (result.path === 'superseded') {
      if (lifecycle.signal.aborted) return result;
      if (info.correction || gestureActive() || view.hasPendingPreview?.({release: true})) {
        owed = true;
        // A click/Escape can end before the cancelled generator unwinds.
        // Recheck here as well as at the gesture-end event.
        if (!gestureActive()) setTimeout(() => gestureEnded().catch(report), 0);
      }
      return result;
    }
    drew(plan); awaitsSave &&= !!view.hasPendingPreview?.();
    if (result.path === 'rebuild') {
      refreshPending.clear(); refreshTopLevel = false;
      cancelEditCheck();
    }
    if ((result.path === 'deform' || result.path === 'patch' && (!info.correction || result.siteOnly || overwritten)) && !provenOp(info.op ?? null)) {
      // Top-level effects/yard edits can also leave generated geometry stale.
      // With no level owner, rebuild against the current plan to refresh those domains.
      if (info.correction) {
        // Corrections remain unproven. Only render changes need the net:
        // settle already accepts authorship provenance on deformable records.
        const previous = new Map((before?.buildings || []).map(b => [b.id, b]));
        const ids = (plan.buildings || []).filter(b => planRenderKey(previous.get(b.id)) !== planRenderKey(b)).map(b => b.id);
        const outside = ({ buildings, ...rest }) => rest;
        scheduleBuildingRefresh(ids, planRenderKey(outside(before)) !== planRenderKey(outside(plan)));
      } else {
        const ids = result.buildings?.length ? result.buildings
          : (plan.buildings || []).filter(b => planContentKey(before?.buildings?.find(old => old.id === b.id)) !== planContentKey(b)).map(b => b.id);
        const planChanged = planContentKey(before) !== planContentKey(plan);
        scheduleBuildingRefresh(ids, !ids.length && planChanged);
      }
    }
    if (result.selection !== selection) tools?.select(result.selection);
    view.lightPreview?.refresh();
    scheduleEditCheck();
    return result;
  }
  function summary(text) {
    lastSummary = text;
    panel.message(text);
  }
  const edit = change => history.perform(() => editNow(change));
  const applyOp = (operation, { drag = false, local = null, label = '', selection = null } = {}) => {
    let release;
    const ready = new Promise(resolve => { release = resolve; });
    const step = {};
    const saved = applyOpNow(operation, { drag, local, label, selection, ready, step });
    saved.catch(() => {});
    return history.perform(() => { release(); return saved; }, { step: () => step });
  };
  const applyBatch = (ops, options = {}) => applyOp({ op: 'batch', ops }, { label: 'The selected pieces', ...options });
  async function editNow(change) {
    cancelEditCheck(); lastEditLabel = '';
    if (refreshPending.size || refreshTopLevel) scheduleEditCheck();
    if (!canEdit()) throw new Error('Use Back to now before changing your house.');
    let result;
    for (const op of Array.isArray(change) ? change : [change]) {
      result = await request('edit', 'POST', { edit: op, ...(street?.generation != null ? { generation: street.generation } : {}) });
      const line = document.createElement('li'); line.textContent = plain(result.summary); el('editor-log').append(line);
    }
    await polling.refreshState(); if (!street) sheets = await request('sheets');
    await renderScene(); timeline?.sync(currentBuild);
    lastSummary = result.summary;
    return result;
  }
  // `saved` runs as soon as the round is saved, before the scene rebuild (the
  // roof tools select the new piece then). `settle: false` returns once the
  // round is saved and read back; the scene rebuild follows. The lot tools
  // already show the building where it landed.
  async function applyOpNow(operation, { saved, settle = true, drag = false, local = null, label = '', selection = null, ready = null, step = {} } = {}) {
    if (!canEdit()) throw new Error('Use Back to now before changing your house.');
    const timing = api.beginEdit(operation);
    timing.drag_frame = drag ? tools?.lastDragFrameMs ?? null : null;
    if (drag) tools?.clearDragFrame?.();
    const beforeEdit = shownPlan();
    const info = { ready, timing, op: operationNames(operation, beforeEdit) };
    operation = { ...operation }; opInfo.set(operation, info);
    const labels = { move_wall: 'Moving the wall', move_joint: 'Moving the corner', move_room: 'Moving the room',
      move_site_item: operation.list === 'planting' ? 'Moving the plant' : 'Moving the item',
      move_opening: 'Moving the opening', move_anchor: 'Moving the anchor', move_item: 'Moving the item' };
    label ||= labels[operation.op] || 'That change';
    cancelEditCheck(); lastEditLabel = label;
    if (refreshPending.size || refreshTopLevel) scheduleEditCheck();
    selection ||= tools?.selected?.() || null;
    info.selection = selection;
    if (operation.op === 'batch') info.members = tools?.selectedMembers?.();
    // Missing local targets are judged by the queue, which drops dependencies.
    if (!local) {
      try { local = applyLocal(shownPlan(), operation)?.plan || null; }
      catch (error) { if (!(error instanceof LocalMissing)) console.warn('Local preview failed', error); }
    }
    if (local) ++optimistic;
    pushing = true;
    // Drawing/lot operations already own history; their rounds still use the
    // same preview, refusal and answer path as an ordinary queued release.
    const queued = queue.push({ op: operation, label, selection, local, ready, inLane: !ready });
    pushing = false;
    let frame = null;
    if (local) {
      // Drawable previews already installed the plan. Outline-only gestures
      // still need a settle; both paths need the unproven-operation safety net.
      const localPlan = queue.shown();
      const localWork = sceneWork.catch(report).then(() => {
        if (gestureActive()) { owed = true; return null; }
        // The gesture drew this very plan. If an earlier answer waited through
        // it (the edit began from a plan that is not drawn, or an earlier
        // release is now saved), settle that here.
        if (planRenderKey(beforeEdit) === lastScene && planRenderKey(view.plan) === planRenderKey(localPlan)
            && !(owed && awaitsSave) && !view.hasPendingPreview?.({release: true}) && view.lampsSeated?.(localPlan) !== false) {
          awaitsSave = !!view.hasPendingPreview?.();
          drew(localPlan); reconcile();
          return null;
        }
        return settleView(localPlan, { selection, op: info.op });
      });
      // The caller owns reporting this failure. Keep the shared lane resolved
      // so a later edit cannot report the same error again.
      sceneWork = localWork.catch(() => {});
      const settled = await localWork;
      if (settled?.path !== 'rebuild' && !provenOp(info.op) && planRenderKey(beforeEdit) !== planRenderKey(localPlan)) {
        const building = operation.building ?? null;
        scheduleBuildingRefresh([...new Set([...(building != null ? [building] : []), ...(localPlan.buildings || [])
          .filter(b => planContentKey(beforeEdit?.buildings?.find(old => old.id === b.id)) !== planContentKey(b)).map(b => b.id)])]);
      }
      view?.syncBake?.();
      scheduleEditCheck();
      frame = api.observeEditFrame(view, timing);
      frame.catch(report);
      tools?.refreshCard();
      // Fixture and effect markers are drawn by the device tools, not the scene.
      devices?.refresh();
      view.lightPreview?.refresh();
    }
    let result;
    try { result = await queued.saved; }
    catch (error) {
      error.shown = true;
      if (operation.op === 'batch' && error.refused) error.editorStatus = `${notSaved(label)}: ${error.message}`;
      await sceneWork;
      if (local) --optimistic;
      throw error;
    }
    // Freeze the answer's lane before idle work can append a later refresh.
    const answerSceneWork = sceneWork;
    timing.refresh_in_settle = refreshInLane > 0;
    Object.assign(step, { before: info.before, after: info.after });
    saved?.(result);
    const dropNote = result?.bed_note || '';
    if (operation.op === 'update_site_shape' && operation.list === 'beds') {
      const bedId = operation.id || shownPlan()?.site?.beds?.[operation.index]?.id;
      if (bedId) rememberBedPlantNote(bedId, dropNote);
    } else if (operation.op === 'batch' && dropNote) {
      for (const member of operation.ops || []) {
        if (member.op === 'update_site_shape' && member.list === 'beds') {
          const bedId = member.id || shownPlan()?.site?.beds?.[member.index]?.id;
          if (bedId) rememberBedPlantNote(bedId, dropNote);
        }
      }
    }
    // The card shows the saved change at once (a device reads Placed); the
    // scene rebuild below can take seconds on a large house.
    tools?.refreshCard();
    const line = document.createElement('li'); line.textContent = plain(result.words); el('editor-log').append(line);
    lastSummary = result.words;
    const refresh = async () => {
      const stop = api.span(timing, 'refresh_state');
      try { await polling.refreshState(info.haveRound); timeline?.sync(currentBuild); }
      finally { stop(); }
    };
    const rebuild = async () => {
      const stop = api.span(timing, 'rebuild');
      try { await sceneWork; await renderScene(timing, info.op); }
      finally { stop(); }
      return { frame: api.observeEditFrame(view, timing) };
    };
    if (local) {
      // An equal authoritative answer keeps the release frame. Task 6 can
      // settle differing pieces without a whole-house rebuild.
      (async () => {
        try {
          await answerSceneWork;
          const settled = view.afterNextRender ? view.afterNextRender() : new Promise(resolve => requestAnimationFrame(resolve));
          await Promise.all([frame, settled]);
          timing.settle = performance.now() - info.answer;
          await refresh();
          api.keepEdit(timing);
        } finally { --optimistic; }
      })().catch(report);
      return result;
    }
    if (!settle) {
      await refresh();
      rebuild().then(({ frame }) => frame).then(() => api.keepEdit(timing)).catch(report);
      return result;
    }
    // Observe the frame without holding up state refresh or the history queue.
    // refresh_state can overlap first_frame, or finish after it.
    ({ frame } = await rebuild());
    try { await refresh(); }
    finally { frame.then(() => api.keepEdit(timing)).catch(report); }
    return result;
  }

  function setStatus(text) { el('editor-status').textContent = plain(text); }
  function syncBuildButton() {
    syncSaveState();
    syncChip();
    if (street) {
      el('editor-house-name').textContent = street.name;
      history?.sync(); return;
    }
    steps.render(stepState());
    placeSteps.render(stepState());
    el('editor-genbar').hidden = !directing && !['running', 'paused', 'stopped', 'checkpoint'].includes(currentBuild?.state);
    el('editor-house-name').textContent = snapshot.plan?.name || snapshot.plan?.buildings?.[0]?.name || 'House editor';
    el('editor-house-name').title = el('editor-house-name').textContent;
    const empty = !drawingStarted && !sheets.place?.buildings?.length && !sheets.sources?.length
      && !snapshot.model?.buildings?.length && !sheets.place?.lot?.read && !snapshot.plan?.site?.lot?.length;
    if (hooks.ready && empty && !welcomeShown && !dialogs.current()) {
      welcomeShown = true; dialogs.openDialog('editor-front-door', { title: "Let's make your house" });
    } else if (!empty && dialogs.current() === 'editor-front-door') dialogs.closeDialog('editor-front-door');
    if (hooks.ready && !empty && !setupShown) {
      setupShown = true;
      if (!drawingStarted && !dialogs.current() && !snapshot.model?.buildings?.some(b => b.walls?.length || b.rooms?.length || b.roofs?.length)) steps.open('Your files');
    }
    history?.sync();
    houses?.sync();
    // Reaching ready requires successful parent-only editor API requests.
    el('menu-record').hidden = !hooks.ready || session.signedOut;
    el('menu-record').disabled = !hooks.ready || session.signedOut || downloading;
    place?.sync(sheets, { ...snapshot, buildState: currentBuild });
    el('editor-check-step').hidden = previewing || currentBuild?.state !== 'paused' || !pauses?.dismissed();
    el('editor-resume').hidden = previewing || !['stopped', 'checkpoint'].includes(currentBuild?.state);
    el('editor-resume').disabled = !canEdit() || !hooks.ready || resuming;
    el('editor-stop').hidden = !active(currentBuild);
    el('editor-stop').disabled = session.signedOut || stopping;
    const busy = !canEdit() || !hooks.ready || resuming || active(currentBuild);
    el('rail-add-effect').disabled = busy;
    for (const id of ['menu-director', 'menu-advanced', 'menu-start-over', 'menu-reset-spend']) el(id).disabled = busy;
    el('menu-start-over').disabled = !canEdit() || !hooks.ready || resuming
      || currentBuild?.state === 'running';
    el('menu-director').disabled ||= !snapshot.plan?.buildings?.length;
    el('advanced-save').disabled = busy;
    panel.readOnly(!canEdit());
  }
  function syncChip() {
    statusChip.update({ state: currentBuild?.state, pause: currentBuild?.pause, directing,
      cost: snapshot.cost?.total || 0, bake: snapshot.bake,
      estimate: ['running', 'stopped', 'checkpoint'].includes(currentBuild?.state) ? snapshot.cost?.estimate ?? null : null });
  }
  function countGhosts(plan) {
    if (!plan || typeof plan !== 'object') return 0;
    return (plan.state === 'ghost' ? 1 : 0) + Object.values(plan).reduce((n, value) =>
      n + (value && typeof value === 'object' ? countGhosts(value) : 0), 0);
  }
  function previewPlan() {
    const plan = structuredClone(shownPlan() || emptyPlan());
    const savedPause = currentBuild?.pause;
    const pause = savedPause && pauses?.current()?.step === savedPause.step ? pauses.current() : savedPause;
    if (pause?.kind === 'lot_placement' && pause.transform && currentBuild.part !== 'lot') {
      const step = currentBuild.steps.find(s => s.id === pause.step);
      const owner = step?.id === 'fit' ? currentBuild.part
        : sheets.page_roles.find(row => row.source === step?.source && row.page === step?.page)?.building || currentBuild.part || 'house';
      const house = plan.buildings.find(b => b.id === owner);
      if (house) Object.assign(house, structuredClone(pause.transform));
    }
    // Outlines awaiting a person's approval live in events, never in saved
    // rounds. Give each one a temporary floor using the existing scene builder.
    for (const [stepId, event] of ghosts) {
      let outline = event.piece?.outline || event.piece?.lot;
      if (!outline?.length) continue;
      if (pause?.step === stepId && pause.registration && savedPause?.registration)
        outline = outline.map(p => applyRegistration(pause.registration, invertRegistration(savedPause.registration, p)));
      if (event.piece.lot) plan.site.lot = outline;
      const step = currentBuild?.steps.find(item => item.id === stepId);
      const owner = sheets.page_roles.find(row => row.source === step?.source && row.page === step?.page);
      const house = plan.buildings.find(item => item.id === (owner?.building || currentBuild?.part || 'house'));
      const level = house?.levels.find(item => item.id === step?.level);
      const elevation = level?.elevation ?? Math.max(0, Number((step?.level || 'L1').slice(1)) - 1) * 9;
      plan.buildings.push({
        id: `editor-preview:${stepId}`, name: step?.label || 'Floor outline',
        position: event.piece.lot ? [0, 0] : house?.position || [0, 0],
        rotation: event.piece.lot ? 0 : house?.rotation || 0, base: event.piece.lot ? 0 : house?.base || 0,
        levels: [{ id: 'preview', name: 'Outline', elevation: elevation + .04, ceiling: 9, state: 'ghost' }],
        walls: [], openings: [], rooms: [{ id: 'outline', level: 'preview', polygon: outline }],
        roof: { sections: [] },
      });
    }
    return plan;
  }
  async function renderScene(timing = null, op = null) {
    if (view) { view.round = currentRound(); view.lighting = snapshot.lighting ?? null; }
    view?.bake?.syncBlocked?.();
    view?.setSite?.(snapshot.site);
    if (gestureActive()) return;
    await view?.setStage?.(snapshot.stage);
    const plan = timeline?.preview() || previewPlan(), changed = planRenderKey(plan) !== lastScene;
    if (view && changed) {
      await settleView(plan, { timing, op });
      view.scene.background?.set?.('#171e27');
      drew(plan);
      // The first view of the house: from the street, past the yard's plants (M3).
      const eye = !aimed && streetView(plan, streetSegment(sheets.place, plan));
      if (eye) { aimed = true; view.aim(eye.position, eye.target); }
    } else if (view && !optimistic && !view.hasPendingPreview?.() && planText(plan) !== planText(view.plan)) {
      if (view.acceptPlan(plan) !== false) drew(plan);
      else await settleView(plan, { timing, op: null, correction: true });
    }
    view?.syncBake?.();
    renderedGhosts = countGhosts(plan);
    buildGhosts?.sync();
    for (const round of snapshot.rounds || []) {
      if (seenBuildRounds.has(round.id)) continue;
      seenBuildRounds.add(round.id);
      buildGhosts?.settle(round);
    }
    drawFloors();
    tools?.refresh();
    for (const row of materialSlots) row.refresh?.();
    library?.refresh();
    devices?.refresh();
    view?.lightPreview?.refresh();
    flags?.refresh();
    pauses?.sync();
    checks?.sync();
    timeline?.sync(currentBuild);
    // Read the Home Assistant link beside the scene, never before it: a slow or
    // unreachable Home Assistant must not hold the editor's start, a poll or a save.
    if (!street) tools?.refreshLink(changed).then(async () => {
      devices?.refresh();place?.refreshLink?.().catch(report);
      if(mirrorRepairAttempted||!snapshot.plan||!canEdit()||queue.pending()||gestureActive()||active(currentBuild)||tools?.haLink.state()?.available!==true)return;
      mirrorRepairAttempted=true;
      const repair=mirrorSwitchRepair(shownPlan(),tools.haLink.state());
      if(repair){await applyOp(repair);panel.message('Split vanity lights that were shared between bathrooms.');}
    }).catch(report);
    if (changed) scheduleEditCheck();
  }
  async function refreshModels() {
    // Model revisions participate in the building/yard keys even when the
    // house plan is unchanged. Retain every unaffected group and part.
    const plan = timeline?.preview() || previewPlan();
    await view.rebuild(plan);
    drew(plan);
    await renderScene();
    lookQueue.request('library');
  }
  function drawFloors() {
    tools?.drawFloors();
  }
  function drawTimeline(build) {
    timeline?.sync(build);
  }
  async function loadSheets() {
    if (street) return;
    sheets = await request('sheets');
    const photos = sheets.sources.filter(source => source.kind === 'photo').length;
    el('editor-source-count').textContent = `${sheets.sources.filter(source => source.kind === 'drawing').reduce((n, source) => n + source.pages, 0)} sheets \u00b7 ${photos} ${photos === 1 ? 'photo' : 'photos'}`;
    syncBuildButton();
  }
  const polling = createPolling({ manual: !!street,
    async onState(state) {
      if (street && state.generation != null && street.generation != null && state.generation !== street.generation) {
        throw Object.assign(new Error('This street house was reset. Open it again.'), { status: 409 });
      }
      const round = roundOf(state);
      pushing = true;
      const accepted = queue.base({ round, plan: 'plan' in state ? state.plan : snapshot.plan, model: 'model' in state ? state.model : snapshot.model });
      if (accepted && queueSignedOut) { queueSignedOut = false; queue.resume(); }
      pushing = false;
      if (!accepted) return;
      if (!state.build && currentBuild) {
        currentBuild = null; ghostBuild = null; ghosts.clear(); buildGhosts?.clear(); panel.reset(); drawTimeline(null);
        await loadSheets();
      }
      snapshot = { ...snapshot, ...state };
      notePublished(snapshot.published?.round);
      bakeQueue.setRound(snapshot.current_round);
      if (!visibilityLoaded && snapshot.plan) loadVisibility(visibilityHouse, snapshot.plan);
      syncBuildButton();
      // A house with pieces and no drawings to build from is not waiting for drawings.
      const built = (snapshot.model?.buildings || []).some(b => b.walls?.length || b.rooms?.length || b.roofs?.length);
      if (!currentBuild) setStatus(sheets.page_roles.some(row => ['floor', 'plot'].includes(row.role)) ? 'Ready to build'
        : built ? 'House ready' : drawingStarted ? 'Drawing by hand' : 'Add drawings to begin');
    },
    async onBuild(build) {
      // Build polls read only build/{id}; the remaining estimate lives in /state
      // and moves when a step starts, finishes or prices its read. Re-read /state
      // when the steps change, so the chip's `about $x.xx` stays current between
      // cost events (a handful of reads per build, never one per streamed batch).
      const stepKey = `${build.id}|${JSON.stringify((build.steps || []).map(s => [s.id, s.status, s.estimate ?? null]))}`;
      const stepsMoved = stepKey !== lastStepKey;
      lastStepKey = stepKey;
      if (ghostBuild !== build.id) {
        ghosts.clear(); buildGhosts?.clear(); ghostBuild = build.id;
        seenBuildRounds.clear();
        for (const round of snapshot.rounds || []) seenBuildRounds.add(round.id);
      }
      // Yield once per new question, while allowing uploads if the person
      // reopens Your place during the same pause.
      if (['paused', 'checkpoint'].includes(build.state) && place?.isOpen()
        && (currentBuild?.id !== build.id || currentBuild?.state !== build.state
          || currentBuild?.pause?.step !== build.pause?.step)) place.close();
      const showPieces = build.state === 'running' || currentBuild?.state === 'running' || buildGhosts?.count() > 0;
      currentBuild = build;
      for (const event of build.events || []) {
        if (event.type === 'stream_reset') buildGhosts?.clear(event.step, event.after);
        if (event.type === 'stage' && event.frame) buildGhosts?.add(event);
        if (event.type === 'piece' && showPieces && build.steps.find(s => s.id === event.step)?.status !== 'done')
          buildGhosts?.add({ ...event, building: event.building || build.part || 'house' });
        if (event.type === 'ghost') ghosts.set(event.step, event);
        if (event.type === 'settled') ghosts.delete(event.step);
      }
      if (['paused', 'stopped', 'failed'].includes(build.state)) {
        for (const [step, event] of ghosts) {
          if (event.why === 'First look at the outline while the drawings are read.') ghosts.delete(step);
        }
      }
      panel.events(build); drawTimeline(build); syncBuildButton();
      const step = build.steps.find(step => step.status === 'running' || step.status === 'paused');
      setStatus(build.state === 'running' ? `Argyle is building${step ? ' · ' + step.label : ''}`
        : build.state === 'paused' ? 'Argyle is waiting for you'
          : build.state === 'done' ? 'House ready' : build.state === 'checkpoint' ? 'Spending checkpoint' : 'Build stopped');
      // A batch can carry saved pieces, temporary outlines or new costs: read their owning state
      // before rebuilding the scene. Streamed pieces, stages, resets and log lines change nothing
      // /state or /sheets return, so a streaming read does not reload the house twice a second.
      // A cost event still reloads, so the chip keeps matching the ledger.
      if ((build.events || []).some(event => !STREAM_ONLY.has(event.type))) {
        await polling.refreshState();
        await loadSheets();
      } else if (stepsMoved && build.state === 'running') {
        await polling.refreshState();
      }
      if (build.state === 'checkpoint') {
        const detail = [...(build.events || [])].reverse().find(event => event.type === 'checkpoint')
          || { checkpoint: build.checkpoint || snapshot.cost?.blocking, total: build.total ?? snapshot.cost?.total };
        const key = `${build.id}:${detail.checkpoint}`;
        if (detail.checkpoint && !prompted.has(key)) {
          if (await checkpoint(detail)) {
            await request(`build/${build.id}/resume`, 'POST', {});
            prompted.add(key);
            build.state = 'running';
            setStatus('Argyle is building');
          } else {
            await request(`build/${build.id}/stop`, 'POST', {});
            build.state = 'stopped';
            setStatus('Build stopped');
          }
          syncBuildButton();
        }
      }
    },
    onTick: renderScene,
    onError(error) {
      if (error.signedOut) setStatus('Home Assistant signed the tab out');
      else if (!error.shown && !error.cancelled) setStatus(error.message || 'Connection paused. Trying again…');
    },
  });

  place = street ? null : createPlace({ request, getSheets: () => sheets,
    reload: async () => { await polling.pollNow(true); await loadSheets(); },
    follow: id => polling.follow(id), canEdit: () => canEdit() && !resuming && !stopping, panel, lotTools: () => lot,
    onClose: () => { steps.close(); placeSteps.close(); }, getLink: () => tools?.haLink, getPlan: shownPlan, dialogs, steps: placeSteps });

  listen(el('editor-resume'), 'click', async () => {
    if (!canEdit() || resuming || !['stopped', 'checkpoint'].includes(currentBuild?.state)) return;
    const id = currentBuild.id;
    resuming = true; syncBuildButton();
    try {
      // Recheck spending before resuming cached work, including a build
      // stopped at a checkpoint in an earlier tab or add-on session.
      await polling.refreshState();
      if (snapshot.cost?.blocking && !await checkpoint({ checkpoint: snapshot.cost.blocking, total: snapshot.cost.total })) return;
      await request(`build/${encodeURIComponent(id)}/resume`, 'POST', {});
      await polling.follow(id);
    } catch (error) { report(error); }
    finally { resuming = false; syncBuildButton(); }
  });
  listen(el('editor-stop'), 'click', async () => {
    if (session.signedOut || stopping || !active(currentBuild)) return;
    stopping = true; syncBuildButton();
    try {
      await request(`build/${encodeURIComponent(currentBuild.id)}/stop`, 'POST', {});
      await polling.follow(currentBuild.id);
    } catch (error) { report(error); }
    finally { stopping = false; syncBuildButton(); }
  });
  listen(el('editor-manage-sources'), 'click', () => steps.open('Your files'));
  if (!street) api.mountEditTiming({ toggle: el('menu-edit-timing'), overlay: el('editor-edit-timing'), send: el('menu-send-timing'),
    signal: lifecycle.signal, post: body => request('perf', 'POST', body, 'twin'), report,
    force: new URLSearchParams(location.search).get('timing') === '1' });
  listen(el('menu-upload'), 'click', () => steps.open('Your files'));
  listen(el('editor-add-files'), 'click', () => steps.open('Your files'));
  listen(el('editor-draw-myself'), 'click', async () => {
    if (!canEdit() || !hooks.ready) return;
    el('editor-draw-myself').disabled = true;
    try {
      if (!snapshot.plan?.buildings?.length) {
        const part = sheets.place?.buildings?.[0] || (await request('place/buildings', 'POST', { name: 'My house', kind: 'main_house' })).building;
        const plan = structuredClone(snapshot.plan || emptyPlan());
        plan.buildings.push({ id: part.id, name: part.name, position: [0, 0], rotation: 0, base: 0,
          levels: [{ id: 'L1', name: 'Main floor', elevation: 0, ceiling: 9 }],
          walls: [], openings: [], rooms: [], roof: { sections: [] } });
        await request('plan', 'PUT', { plan, reason: 'Start drawing my house.', base: currentRound() }, 'twin');
        await polling.pollNow(true); await loadSheets();
      }
      drawingStarted = true; syncBuildButton();
      if (!currentBuild && !sheets.page_roles?.some(row => ['floor', 'plot'].includes(row.role))) setStatus('Drawing by hand');
      place.close(); tools.chooseFloor(tools.floor().key); tools.select(null);
      el('rail-draw-wall').click();
    } catch (error) { report(error); }
    finally { el('editor-draw-myself').disabled = false; }
  });
  listen(el('menu-record'), 'click', async () => {
    if (!hooks.ready || session.signedOut || downloading) return;
    downloading = true; syncBuildButton();
    try {
      const record = await request('record');
      const url = URL.createObjectURL(new Blob([JSON.stringify(record, null, 2)], { type: 'application/json' }));
      const link = document.createElement('a');
      link.href = url; link.download = `house-build-record-${new Date().toISOString().slice(0, 10)}.json`;
      try { document.body.append(link); link.click(); }
      finally { link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
      el('editor-menu').open = false;
    } catch (error) { report(error); }
    finally { downloading = false; syncBuildButton(); }
  });
  listen(el('menu-director'), 'click', async () => {
    if (!canEdit() || active(currentBuild) || !view || !snapshot.plan?.buildings?.length) return;
    directing = true; syncBuildButton(); timeline?.sync(); el('editor-menu').open = false;
    panel.message('Starting art director. Comparing four views with your photos, up to five rounds.');
    try {
      await polling.pollNow(true);
      await runDirector(view, {
        base: currentRound(), signal: lifecycle.signal,
        critique: body => request('critique', 'POST', body, 'twin'),
        log: text => panel.message(text),
        onRound: async () => { await polling.pollNow(true); },
      });
    } catch (error) {
      panel.message(error.cancelled ? 'Art director stopped at the spending checkpoint.' : error.message);
      report(error);
    } finally {
      directing = false;
      await polling.pollNow(true).catch(report);
      syncBuildButton(); timeline?.sync();
    }
  });
  listen(el('menu-advanced'), 'click', async () => {
    if (!canEdit() || active(currentBuild)) return;
    menuBusy = true; syncBuildButton(); el('editor-menu').open = false;
    try {
      await polling.pollNow(true);
      el('advanced-plan').value = JSON.stringify(snapshot.plan || emptyPlan(), null, 2);
      el('advanced-reason').value = ''; advancedBase = currentRound();
      dialogs.openDialog('editor-advanced', { title: 'Advanced: edit the plan file' });
      el('advanced-plan').focus();
    } catch (error) { report(error); }
    finally { menuBusy = false; syncBuildButton(); }
  });
  listen(el('advanced-close'), 'click', () => {
    dialogs.closeDialog('editor-advanced');
  });
  listen(el('advanced-form'), 'submit', async event => {
    event.preventDefault();
    if (!canEdit() || active(currentBuild)) return;
    const reason = el('advanced-reason').value.trim();
    if (!reason) { report(new Error('Give a reason for this hand edit before saving.')); return; }
    let plan;
    try { plan = JSON.parse(el('advanced-plan').value); }
    catch { report(new Error('The plan must be valid JSON.')); return; }
    menuBusy = true; syncBuildButton();
    try {
      await request('plan', 'PUT', { plan, reason, base: advancedBase }, 'twin');
      await polling.pollNow(true);
      advancedBase = currentRound();
      el('advanced-plan').value = JSON.stringify(snapshot.plan, null, 2);
      el('advanced-reason').value = '';
      summary('Plan saved. Your reason was recorded with each fix.');
    } catch (error) {
      if (error.status === 409) {
        try {
          if (await window.promptConfirm('Plan changed elsewhere',
            'Reload it? Your unsaved text will be replaced.', 'Reload', 'Keep editing')) {
            await polling.pollNow(true);
            advancedBase = currentRound();
            el('advanced-plan').value = JSON.stringify(snapshot.plan || emptyPlan(), null, 2);
          }
        } catch (failure) { report(failure); }
      } else report(error);
    } finally { menuBusy = false; syncBuildButton(); }
  });
  listen(el('menu-reset-spend'), 'click', async () => {
    if (!canEdit() || active(currentBuild)) return;
    menuBusy = true; syncBuildButton(); el('editor-menu').open = false;
    try {
      await polling.pollNow(true);
      const confirm = await window.promptInput('Reset spend total?',
        `The current total is $${Number(snapshot.cost?.total || 0).toFixed(2)}. Type reset to clear it. This cannot be undone.`,
        { placeholder: 'reset', okText: 'Reset' });
      if (confirm === null) return;
      if (confirm !== 'reset') { report(new Error('Type reset to reset the spend total.')); return; }
      await request('cost/reset', 'POST', { confirm });
      await polling.pollNow(true);
      summary('Spend total reset.');
    } catch (error) { report(error); }
    finally { menuBusy = false; syncBuildButton(); }
  });
  listen(el('menu-start-over'), 'click', async () => {
    if (!canEdit() || currentBuild?.state === 'running') return;
    menuBusy = true; syncBuildButton(); el('editor-menu').open = false;
    try {
      if (!await window.promptConfirm('Start over?',
        'This clears the house, its history and the uploaded drawings and photos. The spend total stays.',
        'Start over', 'Keep it')) return;
      await history.perform(() => request('start-over', 'POST', {}));
      tools?.clipboard?.clear();
      queue = createEditQueue(queueOptions);
      snapshot = { plan: null, rounds: [], cost: snapshot.cost, build: null };
      bakeQueue.setRound(snapshot.current_round);
      loadVisibility('current', emptyPlan());
      currentBuild = null; ghostBuild = null; ghosts.clear(); prompted.clear();
      panel.reset(); tools?.select(null); pauses?.dismiss(); draw?.cancel(); history?.clear();
      closeHouseMaterials(); dialogs.closeDialog(); advancedBase = null; welcomeShown = false; setupShown = false;
      await polling.pollNow(true);
      await loadSheets();
      drawingStarted = false; steps.close();
      await timeline?.now();
      summary('House cleared. The spend total stays.');
      setStatus('Add drawings to begin');
    } catch (error) { report(error); }
    finally { menuBusy = false; syncBuildButton(); }
  });
  listen(el('editor-check-step'), 'click', () => {
    tools?.select(null); draw?.cancel(); steps.open('Check it');
  });

  if (new URLSearchParams(location.search).get('test') === '1') Object.assign(hooks, {
    ghostCount: () => renderedGhosts, build: () => currentBuild,
    pollNow: () => polling.pollNow(true).catch(report), idleInterval, buildInterval,
    followBuild: id => { polling.follow(id).catch(report); },
    currentInterval: polling.currentInterval, signOutNotices: () => session.notices, polling: polling.polling,
    isEmpty: () => !snapshot.plan?.buildings?.length && sheets.sources.length === 0,
  });
  const signedOut = () => { polling.stop(); syncBuildButton(); setStatus('Home Assistant signed the tab out'); };
  const foreground = event => {
    if (street) return;
    if (!document.hidden) {
      polling.resume().catch(report);
      if (event?.type === 'visibilitychange') lookQueue.request('visible');
    } else polling.stop();
  };
  // Look manifests emit the same twin event as Publish. Check only the
  // published revision here so a manifest cannot restart work or reload a draft.
  listen(document,'chf-twin-update',checkPublished);
  for (const type of ['chf-server-update','chf-materials-changed','chf-plant-mixes-changed','chf-plant-species-changed'])
    listen(document,type,() => lookQueue.request(type));
  window.addEventListener('editor-signed-out', signedOut);
  document.addEventListener('visibilitychange', foreground);
  window.addEventListener('focus', foreground);
  listen(window, 'beforeunload', event => {
    if (!queue.pending()) return;
    event.preventDefault(); event.returnValue = '';
  });
  // A successful answer in this tab should be reflected immediately, even
  // when the paused build is on its one-minute idle cadence.
  const originalFetch = window.fetch;
  const watchAnswers = async (input, init) => {
    const response = await originalFetch(input, init);
    const url = typeof input === 'string' ? input : input.url;
    const method = (init?.method || input?.method || 'GET').toUpperCase();
    if (response.ok && /\/api\/house\/editor\/build\/[^/]+\/(answer|reread)$/.test(url)
        && method === 'POST' && currentBuild) {
      polling.follow(currentBuild.id).catch(report);
    }
    if (response.ok && ['POST','PATCH','PUT','DELETE'].includes(method) &&
        /\/api\/house\/(models\/[^/?]+(?:\/(?:undo|redo|reset))?|materials(?:\/[^?]+)?)$/.test(url))
      lookQueue.request('library');
    return response;
  };
  window.fetch = watchAnswers;
  window.addEventListener('pagehide', () => {
    cancelEditCheck();
    refreshPending.clear();
    refreshTopLevel = false;
    polling.stop(); lookQueue.dispose(); statusChip.dispose(); bakeQueue.dispose(); buildGhosts?.clear(); lifecycle.abort(); view?.dispose(); panel.dispose();
    window.removeEventListener('editor-signed-out', signedOut);
    document.removeEventListener('visibilitychange', foreground);
    window.removeEventListener('focus', foreground);
    if (window.fetch === watchAnswers) window.fetch = originalFetch;
  }, { once: true });
  const restore = event => {
    if (event.persisted) { window.removeEventListener('pageshow', restore); boot(); }
  };
  window.addEventListener('pageshow', restore);
  try {
    await loadSheets();
    const kit = await request('kit/modern_farmhouse', 'GET', undefined, 'twin');
    houseKit = kit;
    view = await mountTwin(el('editor-scene'), { plan: emptyPlan(), kit, preserveCamera: true,
      houseOnly: !!street, streetHouse: !!street, liveUpdates: !street,
      bake: street ? false : { host: statusChip.bakeHost, background: backgroundBake, blocked: () => previewing ? 'Back to now to bake'
        : queue.pending() ? 'Saving edits; bake when they land'
        : JSON.stringify(previewPlan()) !== planText(shownPlan() || emptyPlan())
          ? 'Finish or cancel the preview to bake'
        : view?.bakePlan && editorBakeText(view.bakePlan) !== editorBakeText(snapshot.plan || emptyPlan())
          ? 'Saving edits; bake when they land' : '' }, stage:snapshot.stage });
    view.isPiecePickable = isPickable;
    mountSlowFrameGuard({ view, getPlan: shownPlan, op: applyOp, canEdit, signal: lifecycle.signal,
      select: refs => refs === 'lawn' ? openHouseMaterials(undefined, {lawn:true}) : tools?.selectionStore?.set(refs.map(ref => tools.toSelectionRef(ref)).filter(Boolean)),
      openLawnCard: () => openHouseMaterials(undefined, { lawn: true }) });
    view.isGestureActive = gestureActive;
    const hiddenState = visibility.snapshot(); view.setHiddenPieces?.(hiddenState.hidden, hiddenState.hiddenKinds);
    mountViewMode(view, el('editor-mode'), { signal: lifecycle.signal });
    const fixturePlan = () => timeline?.preview() || shownPlan();
    view.lightPreview = mountLightPreview(view, { getPlan: fixturePlan, getLayout: fixturePlan, signal: lifecycle.signal });
    mountLighting(view, el('editor-lighting'), { signal: lifecycle.signal, preview: view.lightPreview, choices: street ? ['day', 'night'] : undefined });
    mountGameView(view, el('editor-view-menu'), { signal: lifecycle.signal });
    buildGhosts = createBuildGhosts(view);
    if (new URLSearchParams(location.search).get('test') === '1') hooks.buildGhosts = buildGhosts;
    view.showAnchors = true;
    const onInteract = () => { checks?.dismiss(); pauses?.dismiss(); syncBuildButton(); };
    history = createHistory({ getRound: currentRound, getGeneration: street ? () => street.generation : null,
      getBuild: () => currentBuild,
      canEdit, signal: lifecycle.signal, latest: () => polling.refreshState(),
      onError: error => {
        if ((error.refused || error.dropped) && !queue.pending()) return;
        setStatus(error.editorStatus || error.message || 'Could not save this change. Try again.');
      },
      refresh: async options => {
        draw?.cancel(); await polling.refreshState(); await loadSheets();
        if (options?.modelRecord) await refreshModels(); else await renderScene();
      } });
    houses = street ? null : mountHouses({ history, signal: lifecycle.signal, dialogs, createMenu: createContextMenu, onClose: syncBuildButton,
      canLoad: () => canEdit() && !active(currentBuild),
      async capture() {
        view.render();
        const canvas = document.createElement('canvas'); canvas.width = 240; canvas.height = 160;
        canvas.getContext('2d').drawImage(view.renderer3.domElement, 0, 0, 240, 160);
        return canvas.toDataURL('image/png');
      },
      async afterLoad(result) {
        closeHouseMaterials();
        tools?.clipboard?.clear();
        tools?.select(null); draw?.cancel(); pauses?.dismiss();
        // The write succeeded: preserve its Undo step even if a read or redraw fails.
        if (!snapshot.rounds.some(row => row.id === result.round)) snapshot.rounds.push({ id: result.round, kind: 'load' });
        await polling.refreshState(); await loadSheets(); await renderScene();
        loadVisibility(result.houseId, snapshot.plan);
      },
    });
    tools = createSceneTools({ houseOnly: !!street, dock, view, visibility, isPickable, openHouseMaterials, getPlan: () => timeline?.preview() || shownPlan(),
      onGestureEnd: gestureEnded,
      onSettle() {
        // Read the model inside the lane: a queued correction may replace it
        // after Escape restores its synchronous preview.
        const work = sceneWork.catch(report).then(() => settleView(timeline?.preview() || shownPlan(), {correction: true}));
        sceneWork = work.catch(() => {});
        return work;
      }, getModel: () => snapshot.model, getKit: () => kit, getSheets: () => sheets,
      surfaceAt: (event, target) => library?.contextSurfaceAt(event, target),
      groundPoint: event => library?.ground(event),
      siteHits: (x, y) => library?.siteHits(x, y) || [],
      padHits: (x, y) => terrain?.padHits?.(x, y) || [], fixtureHits: (x, y) => devices?.fixtureHits?.(x, y) || [],
      library: slotLibrary, onDrawFeature: kind => terrain?.startDrawing(kind),
      edit, op: applyOp, applyBatch, panel, canEdit, signal: lifecycle.signal, onInteract, api, addDormer: () => roofTools?.addDormer() });
    library = createLibrary({ houseOnly: !!street, dock, dialogs, createMenu: createContextMenu, view, kit, getPlan: () => timeline?.preview() || shownPlan(), tools,
      op: applyOp, canEdit, signal: lifecycle.signal, onInteract, history, refreshModels });
    library.materialMenu = (...args) => slotLibrary.materialMenu?.(...args);
    // Adding objects/devices still targets the wall or floor beneath a model.
    // Part surfaces belong only to the material-drop path.
    const placementLibrary = { ...library, surfaceAt:(event, options) => library.surfaceAt(event, { ...options, modelParts:false, pieceSurfaces:true }) };
    flags = createFlags({ view, getModel: () => snapshot.model, getPlan: shownPlan,
      tools, panel, op: applyOp, canEdit, signal: lifecycle.signal, onInteract, managed: true,
      onReview: item => checks?.show(item) });
    draw = createDraw({ dock, visibility, cancelOtherDrawing: () => { terrain?.cancel(); lot?.cancel(); }, view, tools, getPlan: shownPlan, op: operation => applyOpNow(operation),
      gesture: history.perform, canEdit, panel, signal: lifecycle.signal, onInteract, surfaceAt: placementLibrary.surfaceAt, groundPoint: event => library.ground(event) });
    roofTools = createRoofTools({ dock, view, tools, getPlan: shownPlan,
      op: (operation, options) => history.perform(() => applyOpNow(operation, options)),
      canEdit, panel, signal: lifecycle.signal, onInteract, cancelDrawing: draw.cancel });
    pauses = createPauses({ dock, view, getBuild: () => currentBuild, getGhost: step => ghosts.get(step),
      getSheets: () => sheets, refresh: () => polling.pollNow(true), preview: () => renderScene().catch(report),
      visibilityChanged: syncBuildButton, canEdit, signal: lifecycle.signal, guided: true });
    checks = createChecks(view, { dock, api, getBuild: () => currentBuild, getModel: () => snapshot.model,
      getPlan: shownPlan, tools, panel, canEdit, signal: lifecycle.signal, op: applyOp, flags, pauses,
      onClose: () => steps.close() });
    lot = createLotTools({ dock, view, getPlan: () => timeline?.preview() || shownPlan(), getSheets: () => sheets,
      getSelection: tools.selection, select: tools.select, pauses, signal: lifecycle.signal, houseOnly: !!street,
      canEdit: () => !street && canEdit() && (!active(currentBuild) || !!pauses.lotPlacement()),
      op: operations => history.perform(async () => { for (const operation of operations) await applyOpNow(operation, { settle: false }); }),
      // The lot card frees itself once the place rows are fresh; the scene
      // rebuild (seconds for a refitted house) follows on the poll's tick.
      reload: async () => { await loadSheets(); polling.pollNow(true).catch(report); } });
    devices = createDevicePlacement({ dock, view, tools, library:placementLibrary, getPlan: () => timeline?.preview() || shownPlan(),
      op: applyOp, canEdit: () => !street && canEdit(), signal: lifecycle.signal,
      prepare() { onInteract(); roofTools.cancel(); draw.cancel(); } });
    el('rail-add-effect').addEventListener('click', () => {
      if (canEdit()) devices.addEffect().catch(report);
    }, {signal: lifecycle.signal});
    terrain = createTerrainTools({ dock, view, tools, library, getPlan: () => timeline?.preview() || shownPlan(),
      op: applyOp, canEdit: () => !street && canEdit(), signal: lifecycle.signal,
      getKit: () => kit,
      prepare() { onInteract(); devices.cancel(); roofTools.cancel(); draw.cancel(); lot.cancel(); } });
    view.live = { draw: devices.draw, stop: devices.stop };
    tools.delegate({
      visibilityChanged: () => library.refresh(),
      visibilitySelection: () => terrain.visibilitySelection?.() || devices.fixtureHandles.visibilitySelection?.(),
      preview: plan => library.preview(plan), key: event => library.key(event), typedValue: () => library.typedValue(), commit: value => library.commit(value),
      handleSources: [tools.gizmo, terrain, lot, devices.fixtureHandles],
      selectPick: hit => hit?.kind === 'terraces' && (terrain.choose('terraces', hit.id, { edge: hit.edge }), true) || devices.selectFixturePick(hit),
      selectTree: devices.selectScene,
      selectionChanged: state => { if (state.id && state.id !== '__cleared__' && !state.refreshing) closeHouseMaterials(); terrain.selectionChanged(state); library.refresh(); },
      pick: flags.pick, pointerBrowse: event => devices.pointerBrowse(event),
      pointerArmedDown: event => tools.pointerArmedDown(event) || terrain.pointerArmedDown(event) || devices.pointerArmedDown(event) || lot.pointerArmedDown(event) || pauses.pointerDown(event) || roofTools.pointerDown(event) || draw.pointerDown(event),
      pointerDown: event => devices.pointerDown(event) || lot.pointerDown(event) || library.pointerDown(event),
      pointerMove: event => terrain.pointerMove(event) || devices.pointerMove(event) || lot.pointerMove(event) || pauses.pointerMove(event) || roofTools.pointerMove(event) || draw.pointerMove(event) || library.pointerMove(event),
      pointerUp: (event, cancel) => terrain.pointerUp(event, cancel) || devices.pointerUp(event, cancel) || lot.pointerUp(event, cancel) || pauses.pointerUp(event, cancel) || roofTools.pointerUp(event, cancel) || draw.pointerUp(event, cancel) || library.pointerUp(event, cancel),
      floorChanged() { terrain.cancel(); devices.cancel(); roofTools.cancel(); draw.floorChanged(); }, cancel: cancelPropertyTools,
    });
    timeline = createTimeline({ dock, getState: () => snapshot, render: renderScene, signal: lifecycle.signal,
      canScrub: () => !menuBusy && !directing,
      log(summary) { const line = document.createElement('li'); line.textContent = summary; el('editor-log').append(line); lastSummary = summary; },
      onPreview(value) {
        previewing = value; view?.bake?.syncBlocked?.();
        terrain.cancel(); devices.cancel(); roofTools.cancel(); draw.cancel(); tools.select(null); pauses.dismiss(); panel.readOnly(value);
        tools.refreshCard(); syncBuildButton();
        for (const id of ['move', 'rotate', 'scale', 'draw-room', 'draw-wall', 'split-room', 'add-door', 'add-window', 'add-fireplace', 'add-run', 'add-built-in', 'add-bath', 'add-anchor', 'add-level', 'delete', 'roof']) el(`rail-${id}`).disabled = value;
        if (!value) pauses.resume();
      },
    });
    if (new URLSearchParams(location.search).get('test') === '1') Object.assign(hooks, {
      clickPiece: (pieceId, buildingId) => { onInteract(); tools.select({ pieceId, buildingId }); },
      selected: tools.selected, lastSummary: () => lastSummary,
      editRefreshIdle: () => !checkPending && !refreshPending.size && !refreshTopLevel
        && !view?.houseSettling && !view?.exposureSettling && !view?.yardSettling && !view?.hasPendingPreview?.({release: true}),
      dragPiece: tools.dragPiece, rotateBuilding: tools.rotateBuilding,
      cameraKind: view.cameraKind, screenOfFloor: view.screenOfFloor,
      screenOfGhostUV: pauses.screenOfGhostUV, screenOfSheetUV: pauses.screenOfSheetUV,
      lastAnswer: pauses.lastAnswer, scrubTo: timeline.scrubTo, roundCount: timeline.roundCount,
      pause: pauses.current, sheetMaster: pauses.sheetMaster, pinCheck: pauses.pinCheck,
      buildingCentre: tools.buildingCentre, clearLastAnswer: pauses.clearLastAnswer, dragPauseGhost: pauses.dragPauseGhost,
    });
    if (new URLSearchParams(location.search).get('test') === '1') window.__twinEditor = {
      haLink: tools.haLink,
      fixtures: devices.fixtureHandles,
      selection: tools.selection, selectionStore: tools.selectionStore, members: tools.selectedMembers,
      handles: () => [...tools.handles(), ...lot.handles()], op: applyOp, applyBatch,
      terrain,
      underlay: lot.underlay, lotHandles: lot.lotHandles, lotSuggestions: lot.lotSuggestions,
      flags: flags.flags, proposals: flags.proposals,
      get lastDragFrameMs() { return tools.lastDragFrameMs; },
    };
    // The editor uses the mockup's dark work surface; the shared preview keeps
    // its own daylight sky, with the same renderer and lighting.
    view.scene.background?.set?.('#171e27');
    await polling.resume();
    if (street) await api.mountStreetActions({ street, signal: lifecycle.signal,
      blocked: () => !hooks.ready || !canEdit() || queue.pending() || history?.pending?.() || answersPending || optimistic || gestureActive() || checkPointers.size || !!draw?.active?.() || !!roofTools?.active?.(),
      busy: value => { menuBusy = value; syncBuildButton(); },
      state: () => ({ plan: shownPlan(), round: currentRound(), generation: street.generation, view }),
      clear: () => {
        cancelEditCheck(); history.clear(); queue = createEditQueue(queueOptions);
        visibilityLoaded = false; tools?.clipboard?.clear(); tools?.select(null); draw?.cancel();
      },
      reload: async () => { await polling.refreshState(); await renderScene(); history.sync(); },
    });
    try {
      const session = await request('session', 'POST');
      if (session.cleaned) {
        await polling.refreshState(); await renderScene();
        if (session.saved) window.showGlobalAlert(`Older history was cleared. A copy of the house was saved as ${session.saved.name}.`);
      }
    } catch (error) { report(error); }
    view.scene.background?.set?.('#171e27');
    hooks.ready = true;
    lookQueue.request('opened');
    syncBuildButton();
  } catch (error) {
    setStatus(error.signedOut ? 'Home Assistant signed the tab out'
      : error.status === 401 || error.status === 403 ? 'Sign in to edit your house' : 'Could not open the house. Reload to try again.');
    if (error.status !== 401 && error.status !== 403) report(error);
  }
}
