import * as THREE from 'three';
import {
  libUrl, materialUrl, rememberImport, forgetImport, loadModel,
  applyPartMaterials, modelMaterialKit, kitMaterial, disposeObject, originalModelPlacement,
} from '../twin_library.js';
import { uploadFiles, buildLevels, pendingLevels, thumbnail as modelThumbnail } from '../model_levels.js';
import { findPieces, exportPiece, safePieceFilename } from '../model_pieces.js';
import { DEFAULT_LOD_PERCENT, lodReduce, sameLodReduce, needsFullLevel, resolvePart } from '../model_parts.js';
import { modelPoint, modelDir, validateAnchors, fitsFirebox, copyBackMount } from '../model_anchors.js';
import { modelBudget, suggestKind } from '../objects.js';
import { createThumbnailRenderer } from '../model_thumbnails.js';
import { createSlotRow, slotDragTarget, sendSlotDrag } from '../editor/slot_row.js';
import { createPreview } from './preview.js';
import { LEVEL_NAMES, mountDetailLevels } from './detail_levels.js';
import { prepareLook } from '../prepare_look.js';
import { drawCount, LOOK_REASONS } from '../low_look_controls.js';
import { mergedModelPlan, mountMergedModel } from './merged_model.js';
import { compareCaption } from './model_comparison.js';
import { pickPieces } from './piece_grid.js';
import { DIRECTIONS, newAnchorId, withAnchor, movedAnchor } from './anchors.js';
import { mountAnchorsSection, snapMountNormal } from './anchors_section.js';
import { mountAnchorGizmo } from './anchor_gizmo.js';
import { node, button } from './properties.js';
import { mountOnlineModels, addOnline, onlineImportOptions, onlineImportDetails, sourceLine } from '../online_models.js';

const KINDS = [
  ['furniture', 'Furniture'], ['decor', 'Decor'], ['plant', 'Plant'],
  ['door', 'Door'], ['window', 'Window'], ['car', 'Car'], ['lamp', 'Lamp'], ['other', 'Other'],
];
const MODEL_FILES = /\.(glb|gltf|dae|zip|kmz)$/i;
const METRES_PER_INCH = 0.0254;

const MERGED = 3;
const CHANGE_PART = 'Choose Full, Mid or Far to change a part.';
const LOD_FILES = ['lod0.glb', 'lod1.glb', 'lod2.glb'];

function orderedJson(value) {
  return JSON.stringify(value, (_, item) => item && Object.getPrototypeOf(item) === Object.prototype
    ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item);
}

function onlyLodsUploaded(before, after) {
  if (!after || after.revision <= before.revision || orderedJson(before.lods) === orderedJson(after.lods)) return false;
  const withoutLevels = ({ lods, revision, files, ...record }) => ({
    ...Object.fromEntries(Object.entries(record).filter(([key]) => !key.startsWith('_'))),
    files: Object.fromEntries(Object.entries(files || {}).filter(([name]) =>
      name === record.model || !lods?.some(lod => lod.name === name))),
  });
  return orderedJson(withoutLevels(before)) === orderedJson(withoutLevels(after));
}

function levelFile(record, level) {
  return (level > 0 || needsFullLevel(record)) ? LOD_FILES[level] : null;
}

function sizeFixChanged(before, after) {
  return before.fix?.height_m !== after.fix?.height_m || before.fix?.width_m !== after.fix?.width_m;
}

function sameLevelSettings(a, b) {
  return LEVEL_NAMES.every((_, i) => (a.lod_percent?.[i] ?? DEFAULT_LOD_PERCENT[i]) === (b.lod_percent?.[i] ?? DEFAULT_LOD_PERCENT[i])
    && sameLodReduce(lodReduce(a, i), lodReduce(b, i)));
}

function formatBytes(bytes) {
  if (!(bytes >= 0)) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10240 ? 1 : 0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatTriangles(triangles) {
  if (!(triangles >= 0)) return '';
  return `${Math.round(triangles).toLocaleString()} tris`;
}

function metresToFeetInches(metres) {
  if (!(metres > 0)) return { feet: '', inches: '' };
  const totalInches = Math.round((metres / METRES_PER_INCH) * 100) / 100;
  const feet = Math.floor(totalInches / 12);
  const inches = Math.round((totalInches - feet * 12) * 100) / 100;
  return { feet: String(feet), inches: String(inches) };
}

function feetInchesToMetres(feetRaw, inchesRaw) {
  const fText = String(feetRaw ?? '').trim(), iText = String(inchesRaw ?? '').trim();
  if (!fText && !iText) return null;
  const feet = fText ? Number(fText) : 0, inches = iText ? Number(iText) : 0;
  if (!Number.isFinite(feet) || !Number.isFinite(inches) || feet < 0 || inches < 0) return NaN;
  const totalInches = feet * 12 + inches;
  if (totalInches <= 0) return null;
  return Math.round(totalInches * METRES_PER_INCH * 1e6) / 1e6;
}

function materialThumb(row) {
  if (!row) return null;
  if (row.thumbnail_url) return window.chfAuthUrl ? window.chfAuthUrl(row.thumbnail_url) : row.thumbnail_url;
  const path = row.maps?.base_color || window.twinManifest?.[row.id]?.maps?.base_color;
  if (path) return materialUrl(path.startsWith('materials/') ? path : `materials/${row.id}/${path}`);
  const asset = window.twinManifest?.[row.id];
  const file = Object.keys(asset?.files || {}).find(name => name.includes('_diff_'));
  return file ? libUrl(row.id, file) : null;
}

function visualKey(row, matGen = 0) {
  return JSON.stringify([row?.revision || 0, row?.fix || null, row?.materials || null, Object.keys(row?.materials || {}).length ? matGen : 0]);
}

function modelThumb(row, localEntry, matGen) {
  if (localEntry?.url && localEntry.key === visualKey(row, matGen)) return localEntry.url;
  if (!row?.thumbnail) return null;
  const url = libUrl(row.id, row.thumbnail);
  return row.revision ? `${url}${url.includes('?') ? '&' : '?'}v=${row.revision}` : url;
}

function countTriangles(object) {
  let triangles = 0;
  object?.traverse(o => {
    if (o.isMesh && o.geometry) triangles += (o.geometry.index?.count || o.geometry.attributes.position?.count || 0) / 3;
  });
  return Math.round(triangles);
}

export function mountModels(root, {
  api,
  initialModelId = null,
  materials: initialMaterials = [],
  onOpenMaterial = null,
  buildLevels: buildLevelsFn = buildLevels,
  uploadFiles: uploadFilesFn = uploadFiles,
  loadModel: loadModelFn = loadModel,
  createPreview: createPreviewFn = createPreview,
  pickPieces: pickPiecesFn = pickPieces,
  makeLook,
} = {}) {
  const abort = new AbortController(), { signal } = abort;
  let stopped = false, importing = false, rows = [], materialRows = [...(initialMaterials || [])];
  let materialsLoaded = (initialMaterials || []).length > 0;
  let current = null, currentLevel = 0, currentObject = null, currentObjectRecord = null, currentObjectLease = null, displayedFrame = null, displayedLevel = null, loadedTriangles = null;
  let selectTurn = 0, selectionPending = false, previewTurn = 0, previewPending = false, materialGen = 0, cacheGen = 0;
  let selectionRequest = 0;
  let mergedResult = null, mergedWork = null, mergedTimer, lastLevel = 0, syncMergedModel, cachedMergePlan;
  let displayedLod = null, deferredThumbnail = null;
  let gridAbort = null, paletteAbort = null, propAbort = null;
  let selectedMaterial = null, dragState = null;
  let placingAnchorKind = null, selectedAnchorId = null, placePointer = null, lastPlacePointerUp = 0;
  let anchorsSection = null;
  let writeChain = Promise.resolve(), thumbQueue = Promise.resolve();
  let propsSignature = null, propSyncFns = [], syncDetailLevels = null;
  const slotRows = [], slotSubscribers = new Set();
  const buildState = new Map(); // id -> { record, controller, source }
  const buildQueue = [];
  let buildRunning = false;
  const pieceCounts = new Map(); // id -> number
  const pieceProbes = new Map(); // id -> Promise<number>
  const originalBytes = new Map(); // id -> number
  const localThumbs = new Map(); // id -> { url, key }
  const gridImages = new Map(); // id -> img element
  const thumbInFlight = new Map(); // key -> Promise<string|null>
  const ownedGeometries = new WeakMap(); // Object3D -> Set<BufferGeometry>
  const detailDrafts = new WeakSet();

  const createCache = () => ({ id: ++cacheGen, map: new Map(), users: 0, retired: false });
  let activeCache = createCache();
  const retiredCaches = new Set();

  const report = error => {
    if (!stopped && !error?.cancelled) window.showGlobalAlert(error?.message || String(error));
  };
  const sendEditor = (path, method, body) => api('editor/' + path, method, body);
  const latestRecord = id => rows.find(r => r.id === id) || (current?.id === id ? current : null);
  const isSelected = (id, turn) => !stopped && current?.id === id && selectTurn === turn;
  const activeBuild = id => {
    const job = buildState.get(id);
    return !!job && !job.controller.signal.aborted;
  };

  function drainCache(cache) {
    if (!cache) return;
    const materials = new Set(cache.map.values()), textures = new Set();
    for (const m of materials) {
      if (!m || typeof m.dispose !== 'function') continue;
      for (const [key, value] of Object.entries(m)) {
        if (value?.isTexture && key !== 'envMap') textures.add(value);
      }
      m.dispose();
    }
    textures.forEach(t => t.dispose());
    cache.map.clear();
    retiredCaches.delete(cache);
  }

  function keepCacheMaterials() {
    const keep = new Set(activeCache.map.values());
    for (const cache of retiredCaches) for (const m of cache.map.values()) keep.add(m);
    return keep;
  }

  function trackGeometries(object) {
    if (!object) return;
    let set = ownedGeometries.get(object);
    if (!set) { set = new Set(); ownedGeometries.set(object, set); }
    object.traverse(o => { if (o.geometry) set.add(o.geometry); });
  }

  function releaseModelObject(object, record, kit) {
    if (!object) return;
    trackGeometries(object);
    const tracked = ownedGeometries.get(object) || new Set();
    // Restore original copyModel-owned geometries and materials so UV variants and
    // originals are both released while cache-owned materials remain managed by drainCache.
    if (record) applyPartMaterials(object, { id: record.id, parts: record.parts || [], materials: {} }, {}, kit || {});
    trackGeometries(object);
    const keepMaterials = keepCacheMaterials();
    const disposed = new Set();
    object.traverse(o => { if (o.geometry) disposed.add(o.geometry); });
    disposeObject(object, { keepMaterials });
    for (const g of tracked) {
      if (!disposed.has(g)) g.dispose();
    }
    ownedGeometries.delete(object);
  }

  function buildKitForCache(cacheMap) {
    const manifest = { ...(window.twinManifest || {}) };
    // page_manifest() includes archived household materials without an archived flag.
    // Mark any household material absent from the active catalogue as archived so
    // applyPartMaterials falls back to the original and logs once (Review Focus 1).
    if (materialsLoaded) {
      const activeIds = new Set(materialRows.filter(r => !r.archived).map(r => r.id));
      for (const [id, entry] of Object.entries(manifest)) {
        if (entry?.kind === 'material' && entry.household && !activeIds.has(id)) {
          manifest[id] = { ...entry, archived: true };
        }
      }
    }
    for (const row of materialRows) {
      if (row.source === 'builtin' || row.builtin) continue;
      if (row.params && row.maps) {
        manifest[row.id] = {
          kind: 'material', household: true, revision: row.revision, params: row.params,
          ...(row.archived ? { archived: true } : {}),
          maps: Object.fromEntries(Object.entries(row.maps).filter(([, p]) => p)
            .map(([slot, path]) => [slot, path.startsWith('materials/') ? path : `materials/${row.id}/${path}`])),
        };
      }
    }
    const baseKit = { ...(window.twinKit || { materials: {} }), manifest };
    const roleMaterial = role => {
      if (!cacheMap.has('role:' + role)) cacheMap.set('role:' + role, kitMaterial(role, baseKit, 'high'));
      return cacheMap.get('role:' + role);
    };
    return modelMaterialKit(baseKit, 'high', cacheMap, roleMaterial);
  }

  function acquireKit() {
    const cache = activeCache;
    cache.users++;
    const kit = buildKitForCache(cache.map);
    let released = false;
    return {
      kit,
      cache,
      release() {
        if (released) return;
        released = true;
        cache.users--;
        if (cache.retired && cache.users <= 0) drainCache(cache);
      },
    };
  }

  const thumbRenderer = createThumbnailRenderer({ width: 112, height: 96, fallbackBox: false });

  function renderMissingThumbnail(record) {
    const expectedKey = visualKey(record, materialGen);
    const flightKey = `${record.id}:${expectedKey}`;
    if (thumbInFlight.has(flightKey)) return thumbInFlight.get(flightKey);
    const job = thumbQueue.then(async () => {
      if (stopped || thumbRenderer.disposed) return null;
      const lease = acquireKit();
      let object = null;
      try {
        object = await loadModelFn(record.id, lease.kit, undefined, { editor: true });
        if (!object) return null;
        trackGeometries(object);
        if (stopped || thumbRenderer.disposed || lease.cache.retired) {
          releaseModelObject(object, record, lease.kit);
          object = null;
          return null;
        }
        applyPartMaterials(object, record, {}, lease.kit);
        trackGeometries(object);
        const handed = object;
        object = null;
        return thumbRenderer.render(handed, { release: o => releaseModelObject(o, record, lease.kit) });
      } catch {
        return null;
      } finally {
        if (object) releaseModelObject(object, record, lease.kit);
        lease.release();
        thumbInFlight.delete(flightKey);
      }
    });
    thumbQueue = job.then(() => {}, () => {});
    thumbInFlight.set(flightKey, job);
    return job;
  }

  function materialEntry(id) {
    const row = materialRows.find(m => m.id === id && !m.archived);
    if (!row) return id ? { id, kind: 'material', name: id } : null;
    return { id: row.id, kind: 'material', name: row.name, color: row.color || row.params?.tint || '#b8b0a4', thumb: materialThumb(row) };
  }

  const slotLibrary = {
    selected: () => selectedMaterial,
    onSelect: fn => { slotSubscribers.add(fn); return () => slotSubscribers.delete(fn); },
    reveal: async (kind, id) => { if (kind === 'material' && id) onOpenMaterial?.(id); },
  };
  function setSelectedMaterial(entry) {
    selectedMaterial = entry;
    paletteGrid.querySelectorAll('[data-palette-material]').forEach(btn => {
      btn.setAttribute('aria-pressed', String(btn.dataset.paletteMaterial === entry?.id));
    });
    for (const fn of slotSubscribers) fn(entry);
  }

  root.replaceChildren();
  const status = node('output', 'Opening Models…', 'place-muted'); status.setAttribute('role', 'status');
  root.append(
    node('p', 'Changes here apply to every copy of this model unless overridden on a placed copy.', 'place-muted'),
    status,
  );
  const layout = node('div', null, 'library-layout');
  const left = node('section', null, 'library-browser'); left.setAttribute('aria-label', 'Model catalogue');
  const centre = node('section', null, 'library-preview'); centre.setAttribute('aria-label', 'Live model preview');
  const right = node('aside', null, 'library-properties'); right.setAttribute('aria-label', 'Model properties');
  layout.append(left, centre, right);
  root.append(layout);

  // Left column: import, filters, model grid, and materials palette for dragging / Use selected.
  const importInput = node('input'); importInput.type = 'file'; importInput.multiple = true; importInput.hidden = true;
  importInput.dataset.modelFiles = '';
  importInput.accept = '.glb,.gltf,.dae,.zip,.kmz,.bin,.png,.jpg,.jpeg,.webp';
  importInput.setAttribute('aria-label', 'Import model files');
  const importButton = button('Import model', 'import-model', () => { if (!importing) importInput.click(); }, signal);
  importInput.addEventListener('change', async () => {
    try { await importModel(Array.from(importInput.files || [])); }
    finally { importInput.value = ''; }
  }, { signal });
  const search = node('input'); search.type = 'search'; search.placeholder = 'Search models';
  search.dataset.modelSearch = ''; search.setAttribute('aria-label', 'Search models');
  const sourceFilter = node('select'); sourceFilter.dataset.modelSource = ''; sourceFilter.setAttribute('aria-label', 'Model source');
  for (const [value, label] of [['all', 'All'], ['builtin', 'Built-in'], ['mine', 'Mine']]) {
    const opt = node('option', label); opt.value = value; sourceFilter.append(opt);
  }
  sourceFilter.value = 'all';
  const kindFilter = node('select'); kindFilter.dataset.modelKind = ''; kindFilter.setAttribute('aria-label', 'Model kind');
  const allKindsOpt = node('option', 'All kinds'); allKindsOpt.value = 'all'; kindFilter.append(allKindsOpt);
  for (const [value, label] of KINDS) {
    const opt = node('option', label); opt.value = value; kindFilter.append(opt);
  }
  kindFilter.value = 'all';
  const grid = node('div', null, 'library-grid'); grid.dataset.modelGrid = '';

  const palette = node('section', null, 'library-palette'); palette.setAttribute('aria-label', 'Materials to apply');
  palette.append(node('h3', 'Materials'), node('p', 'Drag onto a part or select and click Use selected.', 'place-muted'));
  const paletteSearch = node('input'); paletteSearch.type = 'search'; paletteSearch.placeholder = 'Search materials';
  paletteSearch.dataset.paletteSearch = ''; paletteSearch.setAttribute('aria-label', 'Search materials to apply');
  const paletteGrid = node('div', null, 'library-grid library-palette-grid'); paletteGrid.dataset.paletteGrid = '';
  palette.append(paletteSearch, paletteGrid);

  const onlineSection = node('details'); onlineSection.dataset.modelsOnline = '';
  const onlineHost = node('section'), onlineSummary = node('summary', 'Online');
  onlineSection.append(onlineSummary, onlineHost);
  const onlinePanel = mountOnlineModels(onlineHost, { signal,
    onAdd: (row, context) => importModel(download => addOnline(row, { ...context, ...download }), onlineImportOptions(row, context)),
  });
  onlineSection.addEventListener('toggle', () => { if (onlineSection.open) onlinePanel.show(); }, { signal });
  onlineSection.className = 'library-browse'; root.insertBefore(onlineSection, layout);
  left.append(importButton, importInput, search, sourceFilter, kindFilter, grid, palette);
  search.addEventListener('input', drawGrid, { signal });
  sourceFilter.addEventListener('change', drawGrid, { signal });
  kindFilter.addEventListener('change', drawGrid, { signal });
  paletteSearch.addEventListener('input', drawPalette, { signal });

  // Centre column: level switcher, wireframe toggle, lighting, 3D preview canvas, progress.
  const levelBar = node('div', null, 'editor-actions library-level-row');
  levelBar.setAttribute('role', 'group'); levelBar.setAttribute('aria-label', 'Detail level');
  const levelButtons = LEVEL_NAMES.map((label, level) => {
    const btn = button(label, `level-${level}`, () => setLevel(level), signal);
    btn.dataset.modelLevel = String(level);
    btn.setAttribute('aria-pressed', String(level === 0));
    levelBar.append(btn);
    return btn;
  });
  const mergedButton = button('Merged', 'level-merged', () => setLevel(MERGED), signal);
  mergedButton.dataset.modelLevel = 'merged';
  levelBar.append(mergedButton);
  const wireframeButton = button('Wireframe', 'wireframe', () => {
    const next = !preview.isWireframe();
    preview.setWireframe(next);
    wireframeButton.setAttribute('aria-pressed', String(next));
  }, signal);
  wireframeButton.setAttribute('aria-pressed', 'false');
  levelBar.append(wireframeButton);

  let compare = null;
  const compareButton = button('Compare', 'compare', toggleCompare, signal);
  compareButton.hidden = true;
  compareButton.setAttribute('aria-pressed', 'false');
  levelBar.append(compareButton);
  const distances = node('div', null, 'editor-actions');
  distances.setAttribute('role', 'group'); distances.setAttribute('aria-label', 'Compare distance');
  const distanceButtons = ['Close', 'In use'].map((label, i) => {
    const control = button(label, i ? 'compare-in-use' : 'compare-close', () => {
      if (!compare?.object) return;
      compare.distance = i ? 'use' : 'close';
      paintLevelBar();
    }, signal);
    distances.append(control);
    return control;
  });
  distances.hidden = true;
  const compareRule = node('p', '', 'place-muted');
  compareRule.hidden = true;
  const levelStats = node('p', '', 'place-muted library-level-meta'); levelStats.dataset.levelStats = '';
  const canvas = node('canvas'); canvas.setAttribute('aria-label', 'Orbit model preview with 6 ft scale figure');
  const canvasWrap = node('div', null, 'library-compare-canvas');
  const labels = node('div', null, 'library-compare-labels');
  labels.hidden = true;
  const originalLabel = node('span'), levelLabel = node('span');
  labels.append(originalLabel, levelLabel);
  canvasWrap.append(canvas, labels);
  const progressOut = node('output', '', 'place-muted'); progressOut.dataset.modelProgress = ''; progressOut.setAttribute('aria-live', 'polite');
  const lighting = node('div', null, 'editor-actions');
  lighting.setAttribute('role', 'group'); lighting.setAttribute('aria-label', 'Preview lighting');
  const previewHint = node('p', '', 'place-muted');
  centre.append(
    levelBar, levelStats, distances, compareRule, canvasWrap, previewHint, lighting, progressOut,
  );
  const preview = createPreviewFn(canvas, { onPartDrop: (partKey, materialId) => currentLevel === MERGED
    ? report(new Error(CHANGE_PART)) : applyPartMaterial(partKey, materialId),
    onPartBlocked: () => report(new Error(CHANGE_PART)),
    canPickPart: () => currentLevel !== MERGED });
  let anchorDraft=null, modelsActive=true;
  const anchorRecord=()=>anchorDraft&&current?.id===anchorDraft.modelId
    ? {...current,anchors:movedAnchor(current.anchors,anchorDraft.id,anchorDraft.change)} : current;
  const anchorGizmo=preview.gizmoView ? mountAnchorGizmo({view:preview.gizmoView,layer:centre,signal,report,isActive:()=>modelsActive && !compare && currentLevel !== MERGED,
    getAnchor:()=>!compare&&!placingAnchorKind&&loadedCurrentObject()&&current?.anchors?.find(a=>a.id===selectedAnchorId),
    getFrame:()=>currentDisplayedFrame(),
    onPreview:(id,change)=>{anchorDraft={modelId:current?.id,id,change};anchorsSection?.sync();syncAnchorMarkers();},
    onCommit:async(id,change,targetId)=>{
      try {await patchModel(latest=>latest.id===targetId&&latest.anchors?.some(a=>a.id===id)
        ? {anchors:movedAnchor(latest.anchors,id,change)} : null,{targetId});}
      finally{anchorDraft=null;anchorsSection?.sync();syncAnchorMarkers();}
    }}) : null;
  for (const [value, title] of [['studio', 'Neutral studio'], ['sun', 'House day sun']]) {
    const control = button(title, value, () => {
      preview.setLight(value);
      lighting.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b === control)));
    }, signal);
    control.setAttribute('aria-pressed', String(value === 'studio')); lighting.append(control);
  }

  // Right column: actions + properties.
  const actionsBar = node('div', null, 'editor-actions'); actionsBar.dataset.modelActions = '';
  const propsHost = node('div');
  right.append(actionsBar, propsHost);

  // File drop imports a model on the Models tab (right panel or left panel).
  for (const dropZone of [right, left]) {
    dropZone.addEventListener('dragover', event => {
      if (Array.from(event.dataTransfer?.types || []).includes('Files')) {
        event.preventDefault();
        event.dataTransfer.dropEffect = importing ? 'none' : 'copy';
      }
    }, { signal });
    dropZone.addEventListener('drop', event => {
      const files = Array.from(event.dataTransfer?.files || []);
      if (!files.length) return;
      event.preventDefault();
      importModel(files);
    }, { signal });
  }

  // Pointer drag from palette onto 3D preview or slot rows (touch + mouse).
  let hoveredSlotRow = null;
  document.addEventListener('pointermove', event => {
    if (!dragState || dragState.pointer !== event.pointerId) return;
    if (!dragState.moved && Math.hypot(event.clientX - dragState.x, event.clientY - dragState.y) < 4) return;
    dragState.moved = true;
    const hitEl = typeof document.elementFromPoint === 'function' ? document.elementFromPoint(event.clientX, event.clientY) : null;
    const row = slotDragTarget(hitEl);
    if (hoveredSlotRow && hoveredSlotRow !== row) sendSlotDrag(hoveredSlotRow, 'leave', dragState.entry);
    hoveredSlotRow = row;
    if (row) {
      preview.highlightPart(null);
      sendSlotDrag(row, 'over', dragState.entry);
      return;
    }
    const key = currentLevel === MERGED ? null : preview.partAt(event.clientX, event.clientY);
    preview.highlightPart(key);
  }, { signal });
  document.addEventListener('pointerup', event => {
    if (placePointer && (placePointer.id == null || event.pointerId == null || placePointer.id === event.pointerId) && event.target !== canvas) {
      placePointer = null;
    }
    if (!dragState || dragState.pointer !== event.pointerId) return;
    const state = dragState; dragState = null;
    const prevRow = hoveredSlotRow; hoveredSlotRow = null;
    if (!state.moved) return;
    state.suppressClick = true;
    if (prevRow) { sendSlotDrag(prevRow, 'drop', state.entry); return; }
    if (currentLevel === MERGED) {
      if (canvas.contains(event.target)) report(new Error(CHANGE_PART));
      return;
    }
    const key = preview.partAt(event.clientX, event.clientY);
    preview.highlightPart(null);
    if (key) applyPartMaterial(key, state.entry.id);
  }, { signal });

  function snapshotFrame(record) {
    if (!record) return null;
    return {
      id: record.id,
      fix: record.fix ? structuredClone(record.fix) : null,
      size: Array.isArray(record.size) ? [...record.size] : null,
    };
  }

  const currentDisplayedFrame = () => (
    currentObject && displayedFrame && current && displayedFrame.id === current.id
      ? displayedFrame
      : null
  );
  const loadedCurrentObject = () => (currentDisplayedFrame() ? currentObject : null);
  // Merged can be ready while the ordinary level was never shown.
  const comparable = () => !!loadedCurrentObject() || (currentLevel === MERGED && !!mergedResult);

  function syncAnchorMarkers() {
    const model = loadedCurrentObject();
    const frame = currentDisplayedFrame();
    if (currentLevel === MERGED || compare || !current || !model || !frame) {
      preview.setAnchors?.([], { frame: null, dimmed: false, selectedId: null });
      anchorGizmo?.sync();
      return;
    }
    const record = anchorRecord(), anchors = record?.anchors || [];
    if (selectedAnchorId && !anchors.some(a => a.id === selectedAnchorId)) selectedAnchorId = null;
    const markers = anchors.length ? [...anchors] : [...(anchorsSection?.getSuggested() || [])];
    if (anchors.length && fitsFirebox(record) && !anchors.some(a => a.kind === 'mount')) {
      markers.push({ ...copyBackMount(frame), id: 'default-mount', previewOnly: true });
    }
    preview.setAnchors?.(markers, { frame, dimmed: !anchors.length, selectedId: selectedAnchorId });
    anchorGizmo?.sync();
  }

  function setPlacingAnchor(kind) {
    const next = ['light','mount','fire'].includes(kind) || (typeof kind==='string' && kind.startsWith('glow:')) ? kind : null;
    if (currentLevel === MERGED && next?.startsWith('glow:')) {
      report(new Error(CHANGE_PART));
      return;
    }
    if (next && compare) {
      status.textContent = 'Turn off Compare to place an anchor.';
      return;
    }
    if (next && !currentDisplayedFrame()) {
      status.textContent = 'Wait for the model to load';
      if (placingAnchorKind !== null) {
        placingAnchorKind = null;
        placePointer = null;
        canvas.classList.remove('library-canvas-placing');
        anchorsSection?.sync();
      }
      return;
    }
    if (next === placingAnchorKind) return;
    placingAnchorKind = next;
    anchorDraft=null;anchorGizmo?.setEnabled(!next);
    placePointer = null;
    canvas.classList.toggle('library-canvas-placing', !!placingAnchorKind);
    anchorsSection?.sync();
  }

  function setSelectedAnchor(id) {
    const next = id || null;
    if (next === selectedAnchorId) return;
    selectedAnchorId = next;
    anchorDraft=null;
    anchorsSection?.sync();
    syncAnchorMarkers();
  }

  function nextLightName(anchors) {
    const used = new Set((anchors || []).map(a => a.name));
    if (!used.has('Light')) return 'Light';
    let n = 2;
    while (used.has(`Light ${n}`)) n++;
    return `Light ${n}`;
  }

  async function placeAnchorAt(kind, clientX, clientY) {
    if (!current || stopped) return;
    const frame = currentDisplayedFrame();
    if (!frame) {
      status.textContent = 'Wait for the model to load';
      return;
    }
    const hit = preview.hitAt?.(clientX, clientY);
    if (!hit || !hit.point) return;
    if (kind.startsWith('glow:')) {
      if (!hit.partKey || !current.parts?.some(p=>p.key===hit.partKey)) return;
      const anchorId=kind.slice(5),targetId=frame.id;setPlacingAnchor(null);
      await patchModel(latest=>latest.id===targetId && latest.anchors?.some(a=>a.id===anchorId && a.shape==='area')
        ? {anchors:movedAnchor(latest.anchors,anchorId,{glow_part:hit.partKey})}:null,{targetId});
      return;
    }
    const copyDirVec = kind === 'mount'
      ? snapMountNormal(hit.normal)
      : new THREE.Vector3(...DIRECTIONS.down);
    const targetId = frame.id;
    const at = modelPoint(frame, hit.point);
    const dir = modelDir(frame, copyDirVec);
    setPlacingAnchor(null);
    let placedId = null;
    await patchModel(latest => {
      if (latest.id !== targetId) {
        if (current?.id === latest.id) status.textContent = 'Model changed before anchor was saved';
        return null;
      }
      const existing = latest.anchors || [];
      const hasMount = existing.some(a => a.kind === 'mount');
      if (existing.length >= 32 && !(kind === 'mount' && hasMount)) return null;
      const id = kind === 'mount'
        ? newAnchorId('mount', existing.filter(a => a.kind !== 'mount'))
        : newAnchorId(kind, existing);
      placedId = id;
      const anchor = {
        id,
        kind: kind==='fire'?'effect':kind,
        ...(kind==='fire'?{effect:'fire'}:{}),
        name: kind === 'mount' ? 'Mount' : kind==='fire'?'Fire':nextLightName(existing),
        at,
        dir,
        ...(kind === 'light' ? { share: 1 } : {}),
      };
      return { anchors: withAnchor(existing, anchor) };
    }, { targetId });
    if (placedId && current?.id === targetId && current?.anchors?.some(a => a.id === placedId)) {
      setSelectedAnchor(placedId);
    }
  }

  canvas.addEventListener('pointerdown', event => {
    if (!placingAnchorKind || dragState) return;
    if (event.button != null && event.button !== 0) return;
    placePointer = { id: event.pointerId ?? null, x: event.clientX, y: event.clientY };
  }, { signal });
  canvas.addEventListener('pointerup', event => {
    if (!placePointer) return;
    const start = placePointer;
    if (start.id != null && event.pointerId != null && start.id !== event.pointerId) return;
    placePointer = null;
    lastPlacePointerUp = Date.now();
    if (!placingAnchorKind || dragState) return;
    const dist = Math.hypot((event.clientX ?? 0) - (start.x ?? 0), (event.clientY ?? 0) - (start.y ?? 0));
    if (dist >= 5) return;
    placeAnchorAt(placingAnchorKind, event.clientX, event.clientY);
  }, { signal });
  canvas.addEventListener('pointercancel', () => { placePointer = null; }, { signal });
  canvas.addEventListener('click', event => {
    if (Date.now() - lastPlacePointerUp < 400) return;
    if (!placingAnchorKind || dragState) return;
    if (event.clientX == null || event.clientY == null) return;
    placeAnchorAt(placingAnchorKind, event.clientX, event.clientY);
  }, { signal });

  function updateRow(record) {
    const idx = rows.findIndex(r => r.id === record.id);
    if (idx === -1) rows.push(record); else rows[idx] = record;
    drawGrid();
  }

  function closeCompare({ leavingModel = false } = {}) {
    if (!compare) return;
    const old = compare;
    compare = null;
    preview.setComparison(null);
    if (old.object) {
      releaseModelObject(old.object, old.record, old.lease.kit);
      old.lease.release();
    }
    anchorGizmo?.setEnabled(true);
    if (!stopped) {
      if (!leavingModel && !previewMatchesLevel()) return showPreview().then(queueDeferredThumbnail);
      syncAnchorMarkers();
      paintLevelBar();
    }
  }

  async function toggleCompare() {
    if (compare) {
      return closeCompare();
    }
    if (!current || (current.builtin && currentLevel !== MERGED) || stopped || !modelsActive || selectionPending || !comparable()) return;
    const state = { record: current, distance: 'close' };
    const selTurn = selectTurn, lease = acquireKit();
    let object;
    compare = state;
    setPlacingAnchor(null);
    anchorDraft = null;
    anchorGizmo?.setEnabled(false);
    syncAnchorMarkers();
    paintLevelBar();
    try {
      const disposeLate = late => releaseModelObject(late, state.record, lease.kit);
      object = await loadModelFn(state.record.id, lease.kit, disposeLate, { editor: true, source: true });
      if (compare !== state || !isSelected(state.record.id, selTurn)) return;
      if (!object) throw new Error('The original model could not be loaded for Compare.');
      const placement = originalModelPlacement(object);
      object = placement.model;
      state.place = placement.place;
      trackGeometries(object);
      state.object = object;
      state.lease = lease;
      state.triangles = countTriangles(object);
      refreshCompareOriginal();
      paintLevelBar();
    } catch (error) {
      if (compare === state) {
        closeCompare();
        report(error);
      }
    } finally {
      if (object && !state.lease) releaseModelObject(object, state.record, lease.kit);
      if (state.lease !== lease) lease.release();
    }
  }

  function refreshCompareOriginal() {
    if (!compare?.object || compare.record.id !== current?.id) return;
    const fixKey = JSON.stringify(current.fix ?? null);
    if (fixKey !== compare.fixKey) {
      compare.place(current.fix);
      compare.fixKey = fixKey;
      compare.transformChanged = true;
    }
    const oldLease = compare.lease;
    const lease = oldLease.cache.retired ? acquireKit() : oldLease;
    try {
      applyPartMaterials(compare.object, current, {}, lease.kit);
      trackGeometries(compare.object);
      compare.record = current;
      compare.lease = lease;
    } finally {
      if (lease !== oldLease) (compare.lease === lease ? oldLease : lease).release();
    }
  }

  function paintCompare() {
    compareButton.hidden = !current || (current.builtin && currentLevel !== MERGED && !compare);
    compareButton.disabled = selectionPending || (!compare && !comparable());
    compareButton.setAttribute('aria-pressed', String(!!compare));
    compareButton.textContent = compare && !compare.object ? 'Loading original…' : 'Compare';
    distances.hidden = labels.hidden = !compare?.object;
    compareRule.hidden = !compare?.object || compare.distance !== 'use';
    previewHint.textContent = '6 ft scale figure · Drag to orbit'
      + (compareRule.hidden ? ' · Scroll or pinch to zoom' : '') + (currentLevel === MERGED ? ' · ' + CHANGE_PART : ' · Drop a material onto a part');
    if (!compare?.object) return;
    distanceButtons.forEach((control, i) => control.setAttribute('aria-pressed', String(compare.distance === (i ? 'use' : 'close'))));
    originalLabel.textContent = `Original · ${formatTriangles(compare.triangles)}`;
    const info = currentLevel === MERGED ? {} : levelInfo(current, currentLevel);
    const showRight = previewMatchesLevel();
    const count = info.building ? 'Making this level…'
      : info.missing ? 'This level could not be made.'
      : showRight ? formatTriangles(loadedTriangles)
      : 'Loading this level…';
    const merged = currentLevel === MERGED;
    const mergedLabel = mergedResult && showRight
      ? `Merged · ${mergedResult.info.triangles.toLocaleString()} triangles · ${drawCount(mergedResult.info.draws)}`
      : 'Making the merged model…';
    levelLabel.textContent = merged ? mergedLabel : `${LEVEL_NAMES[currentLevel]} · ${count}`;
    preview.setComparison(compare.object, {
      level: currentLevel, distance: compare.distance, transformChanged: compare.transformChanged, showRight,
      refit: compare.refit,
      onLayout(stacked, radius) {
        labels.classList.toggle('stacked', stacked);
        compareRule.textContent = compareCaption(currentLevel, radius);
      },
    });
    compare.transformChanged = false;
    compare.refit = false;
  }

  function originalTriangles(record) {
    return record.triangles ?? (record.parts?.length
      ? record.parts.reduce((sum, part) => sum + (part.triangles || 0), 0)
      : currentLevel === 0 && !needsFullLevel(record) ? loadedTriangles : null);
  }

  function levelInfo(record, level) {
    if (!record) return { triangles: null, bytes: null, percent: DEFAULT_LOD_PERCENT[level], available: false };
    const percent = record.lod_percent?.[level] ?? DEFAULT_LOD_PERCENT[level];
    const file = levelFile(record, level);
    const lod = file && record.lods?.find(l => l.name === file);
    const building = activeBuild(record.id) && !record.builtin
      && pendingLevels(record).some(item => item.level === level);
    if (lod) return { triangles: lod.triangles, bytes: lod.bytes, percent, goal: lod.reduce_result?.goal, available: true, file, building };
    if (!level) return { triangles: file ? null : originalTriangles(record), bytes: record.bytes ?? originalBytes.get(record.id),
      percent, available: true, missing: !!file, building };
    return { triangles: null, bytes: null, percent, available: false, missing: true, building };
  }

  function previewLod(record, level) {
    const lod = record.lods?.find(item => item.name === levelFile(record, level));
    return lod ? `${lod.name}:${lod.revision || 0}` : null;
  }

  function previewMatchesLevel() {
    if (currentLevel === MERGED) return !!mergedResult && mergedResult.key === mergedPlan().key;
    if (!current || displayedLevel !== currentLevel || !loadedCurrentObject()) return false;
    const lod = previewLod(current, currentLevel);
    return (!compare || !levelFile(current, currentLevel) || lod !== null) && displayedLod === lod
      && orderedJson(displayedFrame.fix) === orderedJson(current.fix ?? null);
  }

  function paintLevelBar() {
    if (current) syncMergedPreview();
    paintCompare();
    if (!current) { levelStats.textContent = ''; return; }
    syncDetailLevels?.();
    syncMergedModel?.();
    mergedButton.setAttribute('aria-pressed', String(currentLevel === MERGED));
    for (let i = 0; i < 3; i++) {
      const btn = levelButtons[i];
      if (current.builtin && i > 0) { btn.hidden = true; continue; }
      btn.hidden = false;
      const info = levelInfo(current, i);
      const bits = [LEVEL_NAMES[i]];
      if (info.triangles != null) bits.push(formatTriangles(info.triangles));
      if (info.bytes != null) bits.push(formatBytes(info.bytes));
      btn.textContent = bits.join(' · ');
      btn.disabled = i > 0 && !info.available;
      btn.setAttribute('aria-pressed', String(currentLevel === i));
    }
    if (currentLevel === MERGED) {
      levelStats.textContent = mergedResult
        ? `Merged · ${mergedResult.info.triangles.toLocaleString()} triangles · ${drawCount(mergedResult.info.draws)}`
        : '';
      return;
    }
    const active = levelInfo(current, currentLevel);
    const parts = [`${LEVEL_NAMES[currentLevel]} (${active.percent}%)`];
    if (!active.building && active.triangles != null) parts.push(`${Math.round(active.triangles).toLocaleString()} triangles`);
    if (!active.building && active.bytes != null) parts.push(formatBytes(active.bytes));
    if (active.building) parts.push('Building…');
    levelStats.textContent = parts.join(' · ');
  }

  async function ensureOriginalBytes(record) {
    if (!record || record.builtin || record.bytes != null || originalBytes.has(record.id) || !record.model) return;
    try {
      const res = await fetch(libUrl(record.id, record.model));
      if (!res.ok) return;
      const headerLen = Number(res.headers.get('content-length'));
      const size = Number.isFinite(headerLen) && headerLen > 0 ? headerLen : (await res.arrayBuffer()).byteLength;
      if (size > 0) { originalBytes.set(record.id, size); if (current?.id === record.id) paintLevelBar(); }
    } catch { /* Offline or unreadable size leaves bytes blank. */ }
  }

  async function showPreview({ refit = false, reapplyOnly = false, skipAutoThumb = false } = {}) {
    if (!current || stopped) return;
    refreshCompareOriginal();
    if (compare?.object && refit) compare.refit = true;
    if (currentLevel === MERGED) { paintLevelBar(); return; }
    if (reapplyOnly && currentObject) {
      const lease = acquireKit();
      try {
        applyPartMaterials(currentObject, current, {}, lease.kit);
        trackGeometries(currentObject);
        currentObjectRecord = current;
        const oldLease = currentObjectLease;
        currentObjectLease = lease;
        oldLease?.release();
        paintLevelBar();
      } catch (error) {
        lease.release();
        throw error;
      }
      return;
    }
    const turn = ++previewTurn;
    const selTurn = selectTurn;
    const record = current;
    const loadedFrame = snapshotFrame(record);
    const { missing } = levelInfo(record, currentLevel);
    if (compare && missing) {
      previewPending = false;
      paintLevelBar();
      return;
    }
    if (currentLevel > 0 && missing) {
      currentLevel = 0;
      paintLevelBar();
    }
    const level = currentLevel;
    const requestedLod = level ? LOD_FILES[level] : null;
    rememberImport(record);
    const lease = acquireKit();
    let pendingObject = null;
    let leaseTransferred = false;
    previewPending = true;
    if (compare) paintLevelBar();
    try {
      const loaded = await loadModelFn(record.id, lease.kit, undefined, { editor: true, lodName: requestedLod });
      if (!loaded) {
        if (!stopped && turn === previewTurn && !lease.cache.retired && isSelected(record.id, selTurn)) paintLevelBar();
        return;
      }
      pendingObject = loaded;
      trackGeometries(loaded);
      if (stopped || turn !== previewTurn || lease.cache.retired || !isSelected(record.id, selTurn)) {
        return;
      }
      applyPartMaterials(loaded, record, {}, lease.kit);
      trackGeometries(loaded);
      loadedTriangles = countTriangles(loaded);
      const oldObject = currentObject, oldRecord = currentObjectRecord, oldLease = currentObjectLease;
      currentObject = loaded;
      currentObjectRecord = record;
      currentObjectLease = lease;
      displayedFrame = loadedFrame;
      displayedLevel = level;
      displayedLod = previewLod(record, level);
      pendingObject = null;
      leaseTransferred = true;
      preview.setModel(loaded, { refit: refit && !compare?.object });
      releaseModelObject(oldObject, oldRecord, oldLease?.kit || lease.kit);
      oldLease?.release();
      anchorsSection?.sync();
      syncAnchorMarkers();
      paintLevelBar();
      // If this model has no cached/saved thumbnail for its current visuals, populate its card from the live preview.
      const expectedKey = visualKey(record, materialGen);
      const cachedThumb = localThumbs.get(record.id);
      if (!skipAutoThumb && !deferredThumbnail && !record.thumbnail && (!cachedThumb || cachedThumb.key !== expectedKey)) {
        const url = preview.captureThumbnail();
        if (url && typeof canvas.toDataURL === 'function') {
          localThumbs.set(record.id, { url, key: expectedKey });
          const img = gridImages.get(record.id);
          if (img) img.src = url;
        }
      }
    } catch (error) {
      if (!stopped && turn === previewTurn && !lease.cache.retired && isSelected(record.id, selTurn)) report(error);
    } finally {
      if (pendingObject) releaseModelObject(pendingObject, record, lease.kit);
      if (turn === previewTurn) {
        previewPending = false;
        if (leaseTransferred) queueDeferredThumbnail();
      }
      if (!leaseTransferred) lease.release();
    }
  }

  function mergedPlan() {
    if (cachedMergePlan?.record !== current || cachedMergePlan?.materialGen !== materialGen)
      cachedMergePlan = {record:current, materialGen, plan:mergedModelPlan(current, buildKitForCache(activeCache.map))};
    return cachedMergePlan.plan;
  }

  function cancelMerged(dropResult) {
    if (mergedWork) {
      clearTimeout(mergedTimer);
      mergedWork.controller.abort();
      mergedWork = null;
      if (progressOut.textContent === 'Making the merged model…') progressOut.textContent = '';
    }
    if (dropResult && mergedResult) {
      if (currentLevel === MERGED) preview.setModel(currentObject);
      disposeObject(mergedResult.root);
      mergedResult = null;
    }
  }

  function syncMergedPreview(delay = 600) {
    const planned = mergedPlan();
    if (mergedResult && mergedResult.key !== planned.key) cancelMerged(true);
    if (currentLevel !== MERGED || stopped || !modelsActive || selectionPending) return;
    if (mergedResult) {
      if (!mergedResult.displayed) {
        preview.setModel(mergedResult.root, { refit: !loadedCurrentObject() });
        mergedResult.displayed = true;
      }
      return;
    }
    if (mergedWork?.key === planned.key) return;
    cancelMerged(false);
    const work = {key:planned.key, controller:new AbortController()};
    mergedWork = work;
    const record = current;
    const run = async () => {
      const {signal} = work.controller;
      progressOut.textContent = 'Making the merged model…';
      try {
        if (!planned.look) throw new Error(LOOK_REASONS[planned.reason]);
        const result = await prepareLook(planned.look, {record, signal,
          kit:buildKitForCache(activeCache.map), load:loadModelFn, make:makeLook,
          maxTextureSize:preview.maxTextureSize});
        if (signal.aborted) { disposeObject(result.root); return; }
        mergedResult = {...result, key:work.key};
      } catch (error) {
        if (signal.aborted) return;
        const message = error.message || 'The merged model could not be made.';
        report(new Error(message));
        mergedWork = null;
        const fallback = current.lods?.some(lod => lod.name === LOD_FILES[lastLevel]) ? lastLevel : 0;
        await setLevel(fallback);
        if (current?.id === record.id && currentLevel === fallback) progressOut.textContent = message;
        return;
      }
      mergedWork = null;
      progressOut.textContent = '';
      paintLevelBar();
    };
    // Always start after the level button has finished painting.
    mergedTimer = setTimeout(run, delay);
  }

  async function setLevel(level) {
    if (!current || level === currentLevel) return;
    if (level === MERGED) {
      lastLevel = currentLevel;
      currentLevel = MERGED;
      ++previewTurn;
      previewPending = false;
      setPlacingAnchor(null);
      syncAnchorMarkers();
      syncMergedPreview(0);
      paintLevelBar();
      return;
    }
    if (current.builtin && level > 0) return;
    if (level > 0 && !current.lods?.some(l => l.name === LOD_FILES[level])) return;
    if (currentLevel === MERGED) {
      cancelMerged(false);
      if (mergedResult) mergedResult.displayed = false;
      preview.setModel(currentObject);
    }
    currentLevel = level;
    paintLevelBar();
    await showPreview({ refit: false });
  }

  function queueWrite(fn) {
    const task = writeChain.then(fn, fn);
    writeChain = task.then(() => {}, () => {});
    return task;
  }

  async function refreshThumbnail(record, targetTurn) {
    if (currentLevel === MERGED || !record || !isSelected(record.id, targetTurn) || !previewMatchesLevel() || previewPending) return;
    const dataUrl = preview.captureThumbnail();
    if (!dataUrl || !dataUrl.startsWith('data:image/png;base64,')) return;
    localThumbs.set(record.id, { url: dataUrl, key: visualKey(record, materialGen) });
    const img = gridImages.get(record.id);
    if (img) img.src = dataUrl;
    // Built-ins keep their generated thumbnails client-side; never PATCH imports for them.
    if (record.builtin) return;
    try {
      const latest = latestRecord(record.id) || record;
      const payload = { name: latest.name, thumbnail: dataUrl };
      if (/\.(dae|kmz)$/i.test(latest.model || '') && latest.triangles != null) payload.triangles = Math.round(latest.triangles);
      const updated = await api('editor/imports/' + encodeURIComponent(record.id), 'PATCH', payload);
      if (stopped) return;
      const merged = { ...(latestRecord(record.id) || record), ...updated, builtin: false };
      localThumbs.set(merged.id, { url: dataUrl, key: visualKey(merged, materialGen) });
      rememberImport(merged);
      if (isSelected(record.id, targetTurn)) current = merged;
      updateRow(merged);
    } catch { /* Thumbnail save is best-effort; model changes remain saved. */ }
  }

  function queueDeferredThumbnail() {
    const pending = deferredThumbnail;
    if (currentLevel === MERGED || !pending || activeBuild(pending.id)) return;
    // Build callbacks run outside the write queue. Serialize the eventual
    // thumbnail save with model edits, and recheck after waiting in line.
    queueWrite(async () => {
      if (deferredThumbnail !== pending || activeBuild(pending.id)
          || !isSelected(pending.id, pending.turn) || !previewMatchesLevel() || previewPending) return;
      deferredThumbnail = null;
      await refreshThumbnail(current, pending.turn);
    });
  }

  async function updateThumbnail(record, turn) {
    if (currentLevel === MERGED || !previewMatchesLevel() || previewPending) {
      deferredThumbnail = { id: record.id, turn };
      return;
    }
    deferredThumbnail = null;
    await refreshThumbnail(record, turn);
  }

  function resumeBuild(id) {
    const record = latestRecord(id);
    if (record && !record.builtin && pendingLevels(record).length
        && (!activeBuild(id) || !sameLevelSettings(buildState.get(id).record, record))) startBuildLevels(record);
  }

  async function writeModel(before, turn, send) {
    try {
      return await send(before.revision || 0);
    } catch (error) {
      if (error.status !== 409 || !onlyLodsUploaded(before, error.record) || stopped) throw error;
      const fresh = error.record;
      rememberImport(fresh);
      updateRow(fresh);
      if (isSelected(fresh.id, turn)) current = fresh;
      try { return await send(fresh.revision); }
      catch (retryError) {
        if (retryError.status !== 409 && isSelected(fresh.id, turn)) await showPreview();
        throw retryError;
      }
    }
  }

  async function handleConflict(targetId, targetTurn, error) {
    window.showGlobalAlert(error.message || 'This model changed in another tab. Reload its current record.');
    let fresh = error.record;
    if (!fresh) {
      try { fresh = await api('models/' + encodeURIComponent(targetId)); } catch { return; }
    }
    if (stopped || !fresh) return;
    rememberImport(fresh);
    updateRow(fresh);
    if (isSelected(targetId, targetTurn)) {
      const refit = !!compare && sizeFixChanged(current, fresh);
      current = fresh;
      syncOrRenderProperties();
      await showPreview({ refit });
      if (isSelected(targetId, targetTurn)) status.textContent = 'Reloaded latest model record';
    }
  }

  async function patchModel(makeChanges, { rebuildLevels = false, rerenderThumb = false, refitPreview = false, targetId: forcedTargetId = null } = {}) {
    if (!current || stopped) return null;
    const targetId = forcedTargetId || current.id, targetTurn = selectTurn;
    return queueWrite(async () => {
      if (stopped) return null;
      const latest = latestRecord(targetId);
      if (!latest) return null;
      const changes = typeof makeChanges === 'function' ? makeChanges(latest) : makeChanges;
      if (!changes || !Object.keys(changes).length) return null;
      if (rebuildLevels) cancelBuild(targetId);
      if (isSelected(targetId, targetTurn)) status.textContent = 'Saving…';
      try {
        if (changes.anchors) {
          const parts = new Set((latest.parts || []).map(p => p.key));
          changes.anchors = changes.anchors.map(a => {
            if (a.kind !== 'light' || a.shape !== 'area' || typeof a.glow_part !== 'string' || parts.has(a.glow_part)) return a;
            const clean = {...a}; delete clean.glow_part; return clean;
          });
          validateAnchors(changes.anchors,latest.parts || []);
        }
        const updated = await writeModel(latest, targetTurn, revision =>
          api('models/' + encodeURIComponent(targetId), 'PATCH', { revision, ...changes }));
        if (stopped) return null;
        rememberImport(updated);
        updateRow(updated);
        if (isSelected(targetId, targetTurn)) {
          current = updated;
          syncOrRenderProperties();
          if (changes.lod_percent || changes.lod_reduce) {
            ++previewTurn;
            if (!compare && currentLevel > 0 && currentLevel !== MERGED && !updated.lods?.some(l => l.name === LOD_FILES[currentLevel])) currentLevel = 0;
            await showPreview({ refit: false });
          } else if (changes.fix) {
            await showPreview({ refit: refitPreview, skipAutoThumb: rerenderThumb });
          } else if (changes.materials) {
            await showPreview({ reapplyOnly: true, skipAutoThumb: rerenderThumb });
          } else {
            paintLevelBar();
          }
          if (rerenderThumb && isSelected(targetId, targetTurn)) await updateThumbnail(updated, targetTurn);
          if (isSelected(targetId, targetTurn)) status.textContent = 'Saved';
        }
        if (rebuildLevels && !updated.builtin && pendingLevels(updated).length) {
          startBuildLevels(updated);
        }
        return updated;
      } catch (error) {
        if (error.status === 409) {
          await handleConflict(targetId, targetTurn, error);
        } else {
          report(error);
          if (isSelected(targetId, targetTurn)) {
            syncOrRenderProperties();
            status.textContent = 'Save failed';
          }
        }
        if (rebuildLevels) resumeBuild(targetId);
        return null;
      }
    });
  }

  async function runHistoryAction(op) {
    if (!current || stopped) return;
    const targetId = current.id, targetTurn = selectTurn;
    return queueWrite(async () => {
      if (stopped) return;
      const before = latestRecord(targetId);
      if (!before) return;
      if (isSelected(targetId, targetTurn)) status.textContent = 'Saving…';
      try {
        cancelBuild(targetId);
        const updated = await writeModel(before, targetTurn, revision =>
          api(`models/${encodeURIComponent(targetId)}/${op}`, 'POST', { revision }));
        if (stopped) return;
        rememberImport(updated);
        updateRow(updated);
        if (isSelected(targetId, targetTurn)) {
          current = updated;
          if (!compare && currentLevel > 0 && currentLevel !== MERGED && !updated.lods?.some(l => l.name === LOD_FILES[currentLevel])) currentLevel = 0;
          syncOrRenderProperties();
          const visualsChanged = JSON.stringify(before.fix) !== JSON.stringify(updated.fix)
            || JSON.stringify(before.materials) !== JSON.stringify(updated.materials);
          await showPreview({ refit: !!compare && sizeFixChanged(before, updated), skipAutoThumb: visualsChanged });
          if (visualsChanged && isSelected(targetId, targetTurn)) await updateThumbnail(updated, targetTurn);
          if (isSelected(targetId, targetTurn)) status.textContent = 'Saved';
        }
        if (!updated.builtin && pendingLevels(updated).length) startBuildLevels(updated);
      } catch (error) {
        if (error.status === 409) await handleConflict(targetId, targetTurn, error);
        else {
          report(error);
          if (isSelected(targetId, targetTurn)) status.textContent = 'Action failed';
        }
        resumeBuild(targetId);
      }
    });
  }

  async function applyPartMaterial(partKey, materialId) {
    if (!current || !partKey || !materialId) return;
    await patchModel(latest => {
      const part = latest.parts?.find(p => p.key === partKey);
      if (!part) return null;
      const prev = latest.materials?.[partKey];
      const nextEntry = prev?.texture === 'model' && part.has_uv
        ? { material: materialId, texture: 'model', ...(prev.tiles ? { tiles: prev.tiles } : {}) }
        : { material: materialId, texture: 'real' };
      return { materials: { ...(latest.materials || {}), [partKey]: nextEntry } };
    }, { rerenderThumb: true });
  }

  async function setPartTexture(partKey, texture, tiles) {
    if (!current || !partKey) return;
    await patchModel(latest => {
      const part = latest.parts?.find(p => p.key === partKey);
      const prev = latest.materials?.[partKey];
      if (!part || !prev) return null;
      if (texture === 'model' && !part.has_uv) return null;
      const nextEntry = texture === 'model'
        ? { material: prev.material, texture: 'model', tiles: tiles > 0 ? tiles : (prev.tiles || 1) }
        : { material: prev.material, texture: 'real' };
      return { materials: { ...(latest.materials || {}), [partKey]: nextEntry } };
    }, { rerenderThumb: true });
  }

  async function clearPartMaterial(partKey) {
    if (!current) return;
    await patchModel(latest => {
      if (!latest.materials?.[partKey]) return null;
      const nextMaterials = { ...(latest.materials || {}) };
      delete nextMaterials[partKey];
      return { materials: nextMaterials };
    }, { rerenderThumb: true });
  }

  async function setPartGlow(partKey, on) {
    if (!current || !partKey) return;
    await patchModel(latest => {
      const parts = latest.parts || [];
      if (!parts.some(p => p.key === partKey)) return null;
      const prevSet = new Set(latest.glow || []);
      if (prevSet.has(partKey) === !!on) return null;
      const nextSet = new Set(prevSet);
      if (on) nextSet.add(partKey);
      else nextSet.delete(partKey);
      return { glow: parts.map(p => p.key).filter(k => nextSet.has(k)) };
    });
  }

  function cancelBuild(id) {
    const existing = buildState.get(id);
    if (!existing) return;
    existing.controller.abort();
    if (current?.id === id && !mergedWork) progressOut.textContent = '';
    const qIdx = buildQueue.indexOf(existing);
    if (qIdx !== -1) {
      buildQueue.splice(qIdx, 1);
      if (existing.source) { disposeObject(existing.source); existing.source = null; }
      buildState.delete(id);
    }
  }

  function acceptBuildRecord(record) {
    const latest = latestRecord(record.id);
    if ((latest?.revision || 0) > (record.revision || 0)) return latest;
    rememberImport(record);
    updateRow(record);
    return record;
  }

  async function drainBuilds() {
    if (buildRunning) return;
    buildRunning = true;
    try {
      while (buildQueue.length && !stopped) {
        const job = buildQueue.shift();
        const { record, controller } = job;
        const isCurrent = () => !stopped && !controller.signal.aborted && buildState.get(record.id) === job;
        if (controller.signal.aborted || !isCurrent()) {
          if (job.source) { disposeObject(job.source); job.source = null; }
          continue;
        }
        const onAbort = () => controller.abort();
        signal.addEventListener('abort', onAbort, { once: true });
        let source = job.source;
        job.source = null;
        const lease = acquireKit();
        try {
          if (current?.id === record.id && !mergedWork) progressOut.textContent = 'Preparing lighter versions…';
          source ||= await loadModelFn(record.id, lease.kit, undefined, { editor: true, source: true });
          if (!source || !isCurrent()) continue;
          const result = await buildLevelsFn(record, source, {
            signal: controller.signal,
            progress: text => {
              if (isCurrent() && current?.id === record.id && !mergedWork) progressOut.textContent = text;
            },
            patch: changes => queueWrite(async () => {
              if (!isCurrent()) throw Object.assign(new Error('Build cancelled.'), { cancelled: true });
              const latest = latestRecord(record.id) || record;
              const res = await api('models/' + encodeURIComponent(record.id), 'PATCH', { revision: latest.revision || 0, ...changes });
              if (!isCurrent()) return res;
              rememberImport(res);
              updateRow(res);
              if (current?.id === record.id) { current = res; syncOrRenderProperties(); }
              return res;
            }),
            upload: (files, prog, sig, derived) => {
              if (!isCurrent()) throw Object.assign(new Error('Build cancelled.'), { cancelled: true });
              return uploadFilesFn(files, prog, sig, sendEditor, derived);
            },
            levelReady: async (_model, level, updated) => {
              if (!isCurrent()) return;
              const latest = acceptBuildRecord(updated);
              if (current?.id === record.id) {
                current = latest;
                paintLevelBar();
                if (level === currentLevel) await showPreview({ refit: false });
              }
            },
          });
          if (!isCurrent()) continue;
          if (result) {
            const latest = acceptBuildRecord(result);
            if (current?.id === record.id) {
              current = latest;
              syncOrRenderProperties();
              await showPreview({ refit: false });
            }
          }
          if (current?.id === record.id && !mergedWork) progressOut.textContent = '';
        } catch (error) {
          if (!isCurrent() || error?.cancelled) continue;
          if (error?.status === 409) {
            const latest = latestRecord(record.id);
            if (latest && !sameLevelSettings(latest, record)) continue;
            await handleConflict(record.id, selectTurn, error);
            continue;
          }
          if (current?.id === record.id && !mergedWork) progressOut.textContent = error.message || 'Lighter versions could not be made.';
          if (!error?.lodSkipped) report(error);
        } finally {
          signal.removeEventListener('abort', onAbort);
          if (source) disposeObject(source);
          lease.release();
          if (buildState.get(record.id) === job) {
            buildState.delete(record.id);
            if (current?.id === record.id) {
              paintLevelBar();
              queueDeferredThumbnail();
            }
          }
        }
      }
    } finally {
      buildRunning = false;
    }
  }

  function startBuildLevels(record, preloadedSource = null) {
    if (stopped || !record) {
      if (preloadedSource) disposeObject(preloadedSource);
      return;
    }
    const prev = buildState.get(record.id);
    if (prev) {
      prev.controller.abort();
      const qIdx = buildQueue.indexOf(prev);
      if (qIdx !== -1) {
        buildQueue.splice(qIdx, 1);
        if (prev.source) { disposeObject(prev.source); prev.source = null; }
      }
    }
    const controller = new AbortController();
    const state = { record, controller, source: preloadedSource };
    buildState.set(record.id, state);
    buildQueue.push(state);
    if (current?.id === record.id) paintLevelBar();
    drainBuilds();
  }

  function probePieceCount(record, selTurn) {
    if (!record || record.builtin || stopped || pieceCounts.has(record.id)) return;
    if (pieceProbes.has(record.id)) return;
    const probe = (async () => {
      const lease = acquireKit();
      let source = null;
      try {
        source = await loadModelFn(record.id, lease.kit, undefined, { editor: true, source: true });
        const count = source ? findPieces(source).length : 0;
        pieceCounts.set(record.id, count);
        if (isSelected(record.id, selTurn)) syncOrRenderProperties();
        return count;
      } catch {
        return 0;
      } finally {
        if (source) disposeObject(source);
        lease.release();
        pieceProbes.delete(record.id);
      }
    })();
    pieceProbes.set(record.id, probe);
  }

  function partialPieceMessage(addedCount, totalCount, failed) {
    const reason = failed.error?.message || String(failed.error);
    return `${addedCount} of ${totalCount} pieces added; ${failed.name} failed: ${reason}`;
  }

  async function importSelectedPieces(picked, lease) {
    const created = [];
    let failed = null;
    try {
      for (let i = 0; i < picked.length; i++) {
        if (stopped) break;
        const { piece, name, kind } = picked[i];
        let pieceEntry = null, pieceSource = null, pieceAccepted = false;
        try {
          status.textContent = `Exporting piece ${i + 1} of ${picked.length}: ${name}…`;
          const buffer = await exportPiece(piece.node);
          if (stopped) break;
          const pieceFile = new File([buffer], safePieceFilename(name, i), { type: 'model/gltf-binary' });
          pieceEntry = await uploadFilesFn([pieceFile], text => {
            if (!stopped) status.textContent = `Piece ${i + 1} of ${picked.length}: ${text}`;
          }, signal, sendEditor);
          if (stopped) break;
          rememberImport(pieceEntry);
          pieceSource = await loadModelFn(pieceEntry.id, lease.kit, undefined, { editor: true, source: true });
          if (stopped) break;
          if (!pieceSource) throw new Error(`Could not load exported piece "${name}".`);
          const budget = modelBudget(pieceSource, { resizeTextures: false });
          const size = new THREE.Box3().setFromObject(pieceSource).getSize(new THREE.Vector3()).toArray();
          let thumbUrl = null;
          try {
            const rendered = modelThumbnail(pieceSource);
            if (typeof rendered === 'string' && rendered.startsWith('data:image/png;base64,')) thumbUrl = rendered;
          } catch { /* Canvas-less test environments skip inline thumbnail. */ }
          const patched = await api('editor/imports/' + encodeURIComponent(pieceEntry.id), 'PATCH', {
            name, kind, size, triangles: Math.round(budget.triangles),
            ...(thumbUrl ? { thumbnail: thumbUrl } : {}),
          });
          if (stopped) break;
          const fullEntry = { ...pieceEntry, ...patched, builtin: false };
          pieceCounts.set(fullEntry.id, findPieces(pieceSource).length);
          rememberImport(fullEntry);
          updateRow(fullEntry);
          pieceAccepted = true;
          created.push(fullEntry);
          disposeObject(pieceSource);
          pieceSource = null;
        } catch (error) {
          failed = { name, error };
          throw error;
        } finally {
          if (pieceSource) disposeObject(pieceSource);
          if (pieceEntry && !pieceAccepted) {
            await api('editor/imports/' + encodeURIComponent(pieceEntry.id), 'DELETE').catch(() => {});
            forgetImport(pieceEntry.id);
          }
        }
      }
    } catch (error) {
      if (!created.length) throw error;
    } finally {
      // Queue lighter-version builds after all piece uploads finish so derived LOD
      // uploads never compete with piece uploads against the server's 2-upload cap.
      if (!stopped) {
        for (const entry of created) startBuildLevels(entry, null);
      }
    }
    return { created, failed };
  }

  async function splitCurrent() {
    if (!current || current.builtin || stopped || importing) return;
    const record = current;
    importing = true;
    importButton.disabled = true;
    syncOrRenderProperties();
    let source = null;
    const lease = acquireKit();
    try {
      status.textContent = 'Reading model pieces…';
      source = await loadModelFn(record.id, lease.kit, undefined, { editor: true, source: true });
      if (stopped) return;
      if (!source) throw new Error('Could not load this model.');
      const pieces = findPieces(source);
      pieceCounts.set(record.id, pieces.length);
      if (pieces.length <= 1) {
        if (!stopped) status.textContent = 'This model has only one piece.';
        return;
      }
      const picked = await pickPiecesFn(root, pieces, {
        signal,
        title: `Split ${record.name} (${pieces.length} pieces)`,
        allowWhole: false,
      });
      if (stopped) return;
      if (!picked || picked === 'whole') {
        status.textContent = 'Split cancelled';
        return;
      }
      if (!picked.length) {
        status.textContent = 'No pieces selected';
        return;
      }
      const { created, failed } = await importSelectedPieces(picked, lease);
      if (stopped) return;
      if (created.length) {
        search.value = ''; sourceFilter.value = 'all'; kindFilter.value = 'all';
        drawGrid();
        await select(created[0].id, created[0], { skipAutoBuild: true });
        if (stopped) return;
        if (!created[0].thumbnail) await refreshThumbnail(current, selectTurn);
        if (failed) {
          const message = partialPieceMessage(created.length, picked.length, failed);
          if (!stopped) status.textContent = message;
          if (!failed.error?.cancelled) report(new Error(message));
        } else if (!stopped) {
          status.textContent = `Split into ${created.length} ${created.length === 1 ? 'model' : 'models'}`;
        }
      }
    } catch (error) {
      if (!stopped) status.textContent = 'Model split failed';
      report(error);
    } finally {
      if (source) disposeObject(source);
      lease.release();
      importing = false;
      importButton.disabled = false;
      syncOrRenderProperties();
    }
  }

  async function importModel(files, options = {}) {
    const online = options.online || options.onlineJob;
    if (stopped || importing || (typeof files !== 'function' && !files.length)) {
      if (online) throw new Error(stopped ? 'This page has closed. Open the Library to import a model.'
        : importing ? 'An import is already running. Try again in a moment.' : 'No model files were provided.');
      return;
    }
    importing = true;
    const controller = new AbortController(), importSignal = controller.signal;
    const abortImport = () => controller.abort(); signal.addEventListener('abort', abortImport, { once: true });
    const card = online ? onlineImportDetails(root, options, controller) : null;
    let entry = null, source = null, handedOff = false, accepted = false;
    let lease = null;
    try {
      if (typeof files === 'function') {
        const result = await files({ signal: importSignal, progress: text => { card?.update(text); status.textContent = text; } });
        files = result.files; options.onlineJob = result.job;
      }
      if (importSignal.aborted) throw new DOMException('Import cancelled.', 'AbortError');
      if (!files.length) throw new Error('No model files were provided.');
      const names = files.map(f => (f.name || '').toLowerCase());
      if (names.some(n => n.endsWith('.skp'))) throw new Error('SketchUp .skp is not supported; export Collada or glTF from SketchUp.');
      if (!names.some(n => MODEL_FILES.test(n))) throw new Error('Choose a .glb, .gltf, .dae, .zip or .kmz model file.');
      importButton.disabled = true;
      syncOrRenderProperties();
      lease = acquireKit();
      status.textContent = 'Uploading model…';
      entry = await uploadFilesFn(files, text => { if (!stopped) { status.textContent = text; card?.update(text); } }, importSignal, sendEditor);
      if (stopped) return;
      rememberImport(entry);
      status.textContent = 'Reading model…';
      source = await loadModelFn(entry.id, lease.kit, undefined, { editor: true, source: true });
      if (stopped) return;
      if (!source) throw new Error('Could not load this model. Check that its buffers and textures are included.');
      const pieces = findPieces(source);
      if (!online && pieces.length > 1) {
        const picked = await pickPiecesFn(root, pieces, { signal });
        if (stopped) return;
        if (picked === null) {
          status.textContent = 'Model import cancelled';
          return;
        }
        if (picked !== 'whole') {
          if (!picked.length) {
            status.textContent = 'No pieces selected';
            return;
          }
          const { created, failed } = await importSelectedPieces(picked, lease);
          if (stopped) return;
          if (created.length) {
            search.value = ''; sourceFilter.value = 'all'; kindFilter.value = 'all';
            drawGrid();
            await select(created[0].id, created[0], { skipAutoBuild: true });
            if (stopped) return;
            if (!created[0].thumbnail) await refreshThumbnail(current, selectTurn);
            if (failed) {
              const message = partialPieceMessage(created.length, picked.length, failed);
              if (!stopped) status.textContent = message;
              if (!failed.error?.cancelled) report(new Error(message));
            } else if (!stopped) {
              status.textContent = created.length === 1 ? 'Model imported' : `${created.length} models imported`;
            }
          }
          return;
        }
      }
      const budget = modelBudget(source, { resizeTextures: false });
      const size = new THREE.Box3().setFromObject(source).getSize(new THREE.Vector3()).toArray();
      let answer = { name: options.name || entry.name, kind: options.kind || suggestKind(size) };
      if (card) { card.loaded(size, null, budget.triangles); card.update('Model ready. Add to make lighter versions.'); answer = await card.promise; }
      if (!answer || stopped) { if (online) throw new DOMException('Import cancelled.', 'AbortError'); return; }
      const patched = await api('editor/imports/' + encodeURIComponent(entry.id), 'PATCH', {
        name: answer.name, kind: answer.kind, size, triangles: Math.round(budget.triangles),
        ...(options.onlineJob ? { online_job: options.onlineJob } : {}),
      });
      accepted = true;
      if (stopped) return;
      const fullEntry = { ...entry, ...patched, builtin: false };
      pieceCounts.set(fullEntry.id, pieces.length);
      rememberImport(fullEntry);
      updateRow(fullEntry);
      search.value = ''; sourceFilter.value = 'all'; kindFilter.value = 'all';
      drawGrid();
      await select(fullEntry.id, fullEntry, { skipAutoBuild: true });
      if (stopped) return;
      let fixError = null;
      if (answer.fix) {
        try {
          if (!await patchModel({ fix: answer.fix }, { targetId: fullEntry.id, refitPreview: true }))
            throw new Error('Size fix failed.');
        } catch {
          fixError = new Error('Model added, but the size fix could not be saved. Set its height in Properties.');
        }
      }
      const turn = selectTurn;
      await refreshThumbnail(current, turn);
      if (stopped) return;
      handedOff = true;
      startBuildLevels(latestRecord(fullEntry.id) || current, source);
      if (fixError) throw fixError;
      status.textContent = 'Model imported';
    } catch (error) {
      if (!stopped) status.textContent = error.message || 'Model import failed';
      if (online) throw error;
      report(error);
    } finally {
      card?.close(); signal.removeEventListener('abort', abortImport);
      if (online && options.onlineJob && !accepted) await api('models/online/jobs/' + encodeURIComponent(options.onlineJob), 'DELETE').catch(() => {});
      if (source && !handedOff) disposeObject(source);
      if (entry && !accepted) {
        await api('editor/imports/' + encodeURIComponent(entry.id), 'DELETE').catch(() => {});
        forgetImport(entry.id);
      }
      lease?.release();
      importing = false;
      importButton.disabled = false;
      syncOrRenderProperties();
    }
  }

  async function deleteCurrent() {
    if (!current || current.builtin || stopped) return;
    const record = current, turn = selectTurn;
    const ok = await window.promptConfirm(
      `Delete ${record.name}?`,
      'Models placed in the house cannot be deleted until removed. Earlier house history keeps its files.',
      'Delete', 'Cancel',
    );
    if (!ok || stopped) return;
    cancelBuild(record.id);
    try {
      await api('editor/imports/' + encodeURIComponent(record.id), 'DELETE');
      if (stopped) return;
      forgetImport(record.id);
      localThumbs.delete(record.id);
      pieceCounts.delete(record.id);
      rows = rows.filter(r => r.id !== record.id);
      if (isSelected(record.id, turn)) {
        closeCompare({ leavingModel: true });
        cancelMerged(true);
        ++previewTurn;
        previewPending = false;
        placingAnchorKind = null; selectedAnchorId = null; placePointer = null;
        canvas.classList.remove('library-canvas-placing');
        anchorsSection?.dispose(); anchorsSection = null;
        const oldObj = currentObject, oldRec = currentObjectRecord, oldLease = currentObjectLease;
        current = null; currentObject = null; currentObjectRecord = null; currentObjectLease = null; displayedFrame = null; propsSignature = null;
        preview.setModel(null);
        releaseModelObject(oldObj, oldRec, oldLease?.kit);
        oldLease?.release();
        propsHost.replaceChildren(); actionsBar.replaceChildren();
        drawGrid();
        status.textContent = 'Model deleted';
        if (rows.length && !selectionPending) await select(rows[0].id, null, { fallbackOnFailure: false });
      } else {
        drawGrid();
      }
    } catch (error) { report(error); }
  }

  function propertiesShapeKey(record) {
    if (!record) return null;
    const isOpening = record.kind === 'door' || record.kind === 'window';
    const partKeys = (record.parts || []).map(p => `${p.key}:${p.has_uv ? 1 : 0}`).join('|');
    return JSON.stringify([record.id, !!record.builtin, isOpening, partKeys, !!record.parts_version]);
  }

  // Sync in place when the model's structure has not changed, so focus and
  // rapid consecutive edits on inputs/part controls are never dropped.
  function syncOrRenderProperties() {
    const key = propertiesShapeKey(current);
    if (key && key === propsSignature && propSyncFns.length) {
      for (const fn of propSyncFns) fn();
      return;
    }
    const sameModel = propsSignature && JSON.parse(propsSignature)[0] === current?.id;
    const focused = document.activeElement;
    const field = sameModel && propsHost.contains(focused)
      ? ['lod-percent', 'lod-method', 'lod-drift', 'lod-doubled'].find(name => focused.hasAttribute(`data-${name}`))
      : null;
    const fieldValue = field && focused.getAttribute(`data-${field}`);
    const scrollTop = right.scrollTop;
    renderProperties();
    if (sameModel) right.scrollTop = scrollTop;
    if (field) {
      const replacement = propsHost.querySelector(`[data-${field}="${fieldValue}"]`);
      if (replacement) {
        if (detailDrafts.has(focused) && replacement.value !== focused.value) {
          replacement.value = focused.value;
          detailDrafts.add(replacement);
          replacement.addEventListener('blur', () => {
            if (detailDrafts.has(replacement)) replacement.dispatchEvent(new Event('change'));
          }, { once: true, signal: propAbort.signal });
        }
        replacement.focus({ preventScroll: true });
      }
    }
  }

  function renderProperties() {
    for (const row of slotRows.splice(0)) row.dispose();
    anchorsSection?.dispose(); anchorsSection = null;
    propAbort?.abort(); propAbort = new AbortController();
    propSyncFns = [];
    syncDetailLevels = null;
    syncMergedModel = null;
    propsSignature = propertiesShapeKey(current);
    const ps = propAbort.signal;
    actionsBar.replaceChildren();
    propsHost.replaceChildren();
    if (!current) return;
    const record = current;

    // Top action buttons: Undo, Redo, Reset, plus Delete for imports.
    actionsBar.append(
      button('Undo', 'undo', () => runHistoryAction('undo'), ps),
      button('Redo', 'redo', () => runHistoryAction('redo'), ps),
      button('Reset', 'reset', () => runHistoryAction('reset'), ps),
    );
    if (!record.builtin) {
      const splitBtn = button('Split into pieces', 'split-pieces', () => splitCurrent(), ps);
      const syncSplit = () => {
        splitBtn.hidden = !(pieceCounts.get(current?.id) > 1);
        splitBtn.disabled = importing;
      };
      syncSplit();
      propSyncFns.push(syncSplit);
      actionsBar.append(splitBtn, button('Delete', 'delete', () => deleteCurrent(), ps));
    }

    propsHost.append(node('h2', 'Properties'));
    if (record.source && typeof record.source === 'object') propsHost.append(sourceLine(record.source));
    if (record.builtin) {
      propsHost.append(
        node('p', `Name: ${record.name}`),
        node('p', `Kind: ${record.kind || 'furniture'}`),
        node('p', 'Built-in model. Parts and size fixes apply everywhere it is used.', 'place-muted'),
      );
    } else {
      const nameLabel = node('label', 'Name'), nameInput = node('input');
      nameInput.type = 'text'; nameInput.value = record.name || ''; nameInput.maxLength = 100;
      nameInput.dataset.modelField = 'name';
      nameInput.addEventListener('change', async () => {
        const targetId = current?.id, targetTurn = selectTurn;
        if (!targetId) return;
        const nextName = nameInput.value.trim();
        if (!nextName) { nameInput.value = latestRecord(targetId)?.name || ''; return; }
        await queueWrite(async () => {
          const latest = latestRecord(targetId);
          if (!latest || stopped) return;
          try {
            const payload = { name: nextName, kind: latest.kind };
            if (/\.(dae|kmz)$/i.test(latest.model || '') && latest.triangles != null) payload.triangles = Math.round(latest.triangles);
            const updated = await api('editor/imports/' + encodeURIComponent(targetId), 'PATCH', payload);
            if (stopped) return;
            const merged = { ...latest, ...updated, builtin: false };
            rememberImport(merged);
            if (isSelected(targetId, targetTurn)) { current = merged; status.textContent = 'Saved'; }
            updateRow(merged);
          } catch (error) {
            if (isSelected(targetId, targetTurn)) nameInput.value = latest.name || '';
            report(error);
          }
        });
      }, { signal: ps });
      propSyncFns.push(() => { if (document.activeElement !== nameInput) nameInput.value = current.name || ''; });
      nameLabel.append(nameInput); propsHost.append(nameLabel);

      const kindLabel = node('label', 'Kind'), kindSelect = node('select');
      kindSelect.dataset.modelField = 'kind';
      for (const [value, label] of KINDS) {
        const opt = node('option', label); opt.value = value; kindSelect.append(opt);
      }
      kindSelect.value = record.kind || 'furniture';
      kindSelect.addEventListener('change', async () => {
        const targetId = current?.id, targetTurn = selectTurn, nextKind = kindSelect.value;
        if (!targetId) return;
        await queueWrite(async () => {
          const latest = latestRecord(targetId);
          if (!latest || stopped) return;
          try {
            const payload = { name: latest.name, kind: nextKind };
            if (/\.(dae|kmz)$/i.test(latest.model || '') && latest.triangles != null) payload.triangles = Math.round(latest.triangles);
            const updated = await api('editor/imports/' + encodeURIComponent(targetId), 'PATCH', payload);
            if (stopped) return;
            const merged = { ...latest, ...updated, builtin: false };
            rememberImport(merged);
            updateRow(merged);
            if (isSelected(targetId, targetTurn)) { current = merged; syncOrRenderProperties(); status.textContent = 'Saved'; }
          } catch (error) {
            if (isSelected(targetId, targetTurn)) kindSelect.value = latest.kind || 'furniture';
            report(error);
          }
        });
      }, { signal: ps });
      propSyncFns.push(() => { kindSelect.value = current.kind || 'furniture'; });
      kindLabel.append(kindSelect); propsHost.append(kindLabel);
    }

    // Size & orientation section.
    const fixSection = node('section', null, 'library-map'); fixSection.dataset.modelFix = '';
    fixSection.append(node('h3', 'Size & orientation'));
    const isOpening = record.kind === 'door' || record.kind === 'window';
    if (isOpening) {
      fixSection.append(node('p', 'Door and window models stretch to fit each opening; only the turn fix applies.', 'place-muted'));
    } else {
      const axisLabel = node('label', 'Real dimension'), axisSelect = node('select');
      axisSelect.dataset.fixAxis = ''; axisSelect.setAttribute('aria-label', 'Real dimension');
      for (const [value, label] of [['height_m', 'Real height'], ['width_m', 'Real width']]) {
        const opt = node('option', label); opt.value = value; axisSelect.append(opt);
      }
      axisLabel.append(axisSelect);

      const dimRow = node('div', null, 'library-fix-row');
      const ftLabel = node('label', 'Feet'), ftInput = node('input');
      ftInput.type = 'number'; ftInput.min = '0'; ftInput.max = '98'; ftInput.step = '1';
      ftInput.dataset.fixFeet = ''; ftInput.setAttribute('aria-label', 'Real size feet');
      ftLabel.append(ftInput);
      const inLabel = node('label', 'Inches'), inInput = node('input');
      inInput.type = 'number'; inInput.min = '0'; inInput.max = '11.99'; inInput.step = '0.5';
      inInput.dataset.fixInches = ''; inInput.setAttribute('aria-label', 'Real size inches');
      inLabel.append(inInput);
      dimRow.append(ftLabel, inLabel);

      const clearSizeBtn = button('Clear size', 'clear-size', () => {
        patchModel(latest => ({ fix: { turn: latest.fix?.turn || 0 } }), { rerenderThumb: true, refitPreview: true });
      }, ps);

      const syncSize = () => {
        const axis = current.fix?.width_m ? 'width_m' : 'height_m';
        const activeMetres = current.fix?.[axis] || 0;
        const { feet, inches } = metresToFeetInches(activeMetres);
        axisSelect.value = axis;
        if (document.activeElement !== ftInput) ftInput.value = feet;
        if (document.activeElement !== inInput) inInput.value = inches;
        clearSizeBtn.hidden = !(activeMetres > 0);
      };
      syncSize();
      propSyncFns.push(syncSize);

      const commitSize = () => {
        const metres = feetInchesToMetres(ftInput.value, inInput.value);
        if (Number.isNaN(metres)) { report(new Error('Enter non-negative feet and inches.')); syncSize(); return; }
        if (metres !== null && metres > 30) { report(new Error('The real size must be at most 30 m.')); syncSize(); return; }
        const chosenAxis = axisSelect.value;
        patchModel(latest => ({
          fix: { turn: latest.fix?.turn || 0, ...(metres !== null ? { [chosenAxis]: metres } : {}) },
        }), { rerenderThumb: true, refitPreview: true });
      };
      ftInput.addEventListener('change', commitSize, { signal: ps });
      inInput.addEventListener('change', commitSize, { signal: ps });
      axisSelect.addEventListener('change', () => {
        if (ftInput.value.trim() || inInput.value.trim()) commitSize();
      }, { signal: ps });
      fixSection.append(axisLabel, dimRow, clearSizeBtn);
    }

    const turnRow = node('div', null, 'editor-actions'); turnRow.dataset.fixTurn = '';
    turnRow.append(button('Turn 90°', 'turn-90', () => {
      patchModel(latest => ({
        fix: { ...(latest.fix || {}), turn: ((latest.fix?.turn || 0) + 90) % 360 },
      }), { rerenderThumb: true });
    }, ps));
    const turnButtons = [0, 90, 180, 270].map(deg => {
      const btn = button(`${deg}°`, `turn-${deg}`, () => {
        patchModel(latest => ({ fix: { ...(latest.fix || {}), turn: deg } }), { rerenderThumb: true });
      }, ps);
      btn.dataset.turn = String(deg);
      turnRow.append(btn);
      return [deg, btn];
    });
    const syncTurn = () => {
      const turn = current.fix?.turn || 0;
      for (const [deg, btn] of turnButtons) btn.setAttribute('aria-pressed', String(turn === deg));
    };
    syncTurn();
    propSyncFns.push(syncTurn);
    fixSection.append(node('p', 'Quarter turns', 'place-muted'), turnRow);
    propsHost.append(fixSection);

    if (!record.builtin) {
      const { section, sync } = mountDetailLevels({
        record: () => current, info: levelInfo, original: originalTriangles,
        save: changes => patchModel(changes, { rebuildLevels: true }), report, signal: ps,
      });
      syncDetailLevels = sync;
      propSyncFns.push(sync);
      for (const input of section.querySelectorAll('[data-lod-percent], [data-lod-drift]')) {
        input.addEventListener('input', () => detailDrafts.add(input), { signal: ps });
        input.addEventListener('change', () => detailDrafts.delete(input), { signal: ps });
      }
      propsHost.append(section);
    }

    const merged = mountMergedModel({
      record: () => current, plan: mergedPlan, result: key => mergedResult?.key === key ? mergedResult : null,
      save: changes => patchModel(changes), report, signal: ps,
    });
    syncMergedModel = merged.sync;
    propSyncFns.push(merged.sync);
    propsHost.append(merged.section);

    // Parts section: one createSlotRow per part, plus Real size / Model's own + Tiles.
    const partsSection = node('section', null, 'library-map'); partsSection.dataset.modelParts = '';
    partsSection.append(node('h3', 'Parts'));
    const parts = record.parts || [];
    if (!parts.length) {
      partsSection.append(node('p', record.parts_version ? 'No parts found.' : 'Reading model parts…', 'place-muted'));
    } else {
      for (const part of parts) {
        const wrap = node('div', null, 'library-part'); wrap.dataset.modelPart = part.key;
        const label = part.key.includes('~') ? part.key : (part.name || part.key);
        const getResolved = () => resolvePart(part, current?.materials || {}, {});
        const slot = createSlotRow({
          label,
          subject: `${part.key} part material`,
          accepts: entry => entry?.kind === 'material',
          current: () => {
            const matId = getResolved().material;
            return matId ? materialEntry(matId) : null;
          },
          detail: () => {
            const matId = getResolved().material;
            return matId ? (materialEntry(matId)?.name || matId) : 'from the original';
          },
          inherited: () => !current?.materials?.[part.key],
          apply: entry => applyPartMaterial(part.key, entry.id),
          clear: { enabled: () => !!current?.materials?.[part.key], run: () => clearPartMaterial(part.key) },
          library: slotLibrary,
        });
        slotRows.push(slot);
        slot.element.addEventListener('dragover', event => {
          const types = Array.from(event.dataTransfer?.types || []);
          if (!types.includes('application/x-chauffeur-material') && !window.__chfDragMaterial) return;
          event.preventDefault();
          slot.element.classList.add('editor-slot-dragover');
          if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
        }, { signal: ps });
        slot.element.addEventListener('dragleave', () => slot.element.classList.remove('editor-slot-dragover'), { signal: ps });
        slot.element.addEventListener('drop', event => {
          const matId = event.dataTransfer?.getData?.('application/x-chauffeur-material') || window.__chfDragMaterial;
          if (!matId) return;
          event.preventDefault();
          slot.element.classList.remove('editor-slot-dragover');
          applyPartMaterial(part.key, matId);
        }, { signal: ps });

        const texBar = node('div', null, 'library-part-texture');
        const realBtn = button('Real size', 'texture-real', () => setPartTexture(part.key, 'real'), ps);
        realBtn.dataset.partTexture = 'real';
        const ownBtn = button("Model's own", 'texture-model', () => setPartTexture(part.key, 'model', getResolved().tiles || 1), ps);
        ownBtn.dataset.partTexture = 'model';
        ownBtn.disabled = !part.has_uv;
        if (!part.has_uv) ownBtn.title = 'This part has no UVs';

        const tilesWrap = node('label', 'Tiles', 'library-part-tiles');
        const tilesInput = node('input');
        tilesInput.type = 'number'; tilesInput.min = '0.1'; tilesInput.max = '100'; tilesInput.step = '0.5';
        tilesInput.dataset.partTiles = '';
        tilesInput.setAttribute('aria-label', `${label} tiles`);
        tilesInput.addEventListener('change', () => {
          const val = Number(tilesInput.value);
          if (!Number.isFinite(val) || val <= 0 || val > 100) {
            report(new Error('Tiles must be above 0 and at most 100.'));
            tilesInput.value = String(getResolved().tiles || 1);
            return;
          }
          setPartTexture(part.key, 'model', val);
        }, { signal: ps });
        tilesWrap.append(tilesInput);
        texBar.append(realBtn, ownBtn, tilesWrap);
        const glowLabel = node('label', 'Glows when on');
        const glowInput = node('input');
        glowInput.type = 'checkbox';
        glowInput.dataset.partGlow = part.key;
        glowInput.setAttribute('aria-label', `${label} glows when on`);
        glowInput.addEventListener('change', () => setPartGlow(part.key, glowInput.checked), { signal: ps });
        glowLabel.prepend(glowInput);
        wrap.append(slot.element, texBar, glowLabel);
        partsSection.append(wrap);

        const syncPart = () => {
          const r = getResolved();
          slot.refresh();
          realBtn.setAttribute('aria-pressed', String(r.texture === 'real'));
          ownBtn.setAttribute('aria-pressed', String(r.texture === 'model'));
          ownBtn.disabled = !part.has_uv;
          tilesWrap.hidden = r.texture !== 'model';
          if (document.activeElement !== tilesInput) tilesInput.value = String(r.tiles || 1);
          glowInput.checked = !!(current?.glow || []).includes(part.key);
        };
        syncPart();
        propSyncFns.push(syncPart);
      }
    }
    propsHost.append(partsSection);

    // Anchors section (built-in and imported models alike), synced in place via propSyncFns.
    anchorsSection = mountAnchorsSection(propsHost, {
      getRecord: anchorRecord,
      setGizmoTool:tool=>anchorGizmo?.setTool(tool),
      getModel: loadedCurrentObject,
      getFrame: currentDisplayedFrame,
      patchModel: (makeChanges, opts) => patchModel(makeChanges, opts),
      getPlacing: () => placingAnchorKind,
      setPlacing: setPlacingAnchor,
      getSelectedId: () => selectedAnchorId,
      setSelectedId: setSelectedAnchor,
      setStatus: text => { if (!stopped) status.textContent = text; },
      report,
      signal: ps,
    });
    const syncAnchors = () => {
      anchorsSection?.sync();
      syncAnchorMarkers();
    };
    syncAnchors();
    propSyncFns.push(syncAnchors);
  }

  function drawGrid() {
    if (stopped) return;
    gridAbort?.abort(); gridAbort = new AbortController();
    grid.replaceChildren();
    gridImages.clear();
    const query = search.value.trim().toLowerCase();
    const filtered = rows.filter(row => {
      if (row.archived) return false;
      if (query && !(row.name || row.id).toLowerCase().includes(query)) return false;
      if (sourceFilter.value === 'builtin' && !row.builtin) return false;
      if (sourceFilter.value === 'mine' && row.builtin) return false;
      if (kindFilter.value !== 'all' && (row.kind || 'furniture') !== kindFilter.value) return false;
      return true;
    });
    for (const row of filtered) {
      const btn = button('', 'select-model', () => select(row.id).catch(report), gridAbort.signal);
      btn.dataset.model = row.id;
      btn.setAttribute('aria-pressed', String(current?.id === row.id));
      const img = node('img'); img.alt = ''; img.width = 112; img.height = 96;
      img.style.backgroundColor = '#242933';
      img.addEventListener('error', () => img.removeAttribute('src'), { once: true });
      const url = modelThumb(row, localThumbs.get(row.id), materialGen);
      if (url) img.src = url;
      else if (row.id !== current?.id) {
        const expectedKey = visualKey(row, materialGen);
        renderMissingThumbnail(row).then(generated => {
          if (stopped || !generated) return;
          const latest = latestRecord(row.id);
          if (latest && visualKey(latest, materialGen) !== expectedKey) return;
          localThumbs.set(row.id, { url: generated, key: expectedKey });
          const targetImg = gridImages.get(row.id);
          if (targetImg) targetImg.src = generated;
        });
      }
      gridImages.set(row.id, img);
      const meta = row.builtin ? `Built-in · ${row.kind || 'model'}` : (row.kind || 'furniture');
      btn.append(img, node('span', row.name || row.id), node('small', meta));
      if (row.source && typeof row.source === 'object') btn.append(node('small',
        `From ${row.source.site === 'sketchfab' ? 'Sketchfab' : 'Poly Haven'}, by ${row.source.author || 'Unknown author'}${row.source.licence?.label ? `, ${row.source.licence.label}` : ''}`));
      grid.append(btn);
    }
    if (!grid.children.length) grid.append(node('p', 'No matching models.', 'place-muted'));
  }

  function drawPalette() {
    if (stopped) return;
    paletteAbort?.abort(); paletteAbort = new AbortController();
    paletteGrid.replaceChildren();
    const query = paletteSearch.value.trim().toLowerCase();
    const visible = materialRows.filter(row => !row.archived && (row.name || row.id).toLowerCase().includes(query));
    for (const row of visible) {
      const entry = materialEntry(row.id);
      const btn = node('button'); btn.type = 'button';
      btn.dataset.paletteMaterial = row.id;
      btn.setAttribute('aria-pressed', String(selectedMaterial?.id === row.id));
      btn.draggable = true;
      const img = node('img'); img.alt = ''; img.draggable = false; img.width = 64; img.height = 48;
      img.style.backgroundColor = entry.color || '#b8b0a4';
      img.addEventListener('error', () => img.removeAttribute('src'), { once: true });
      if (entry.thumb) img.src = entry.thumb;
      btn.append(img, node('span', row.name || row.id));
      btn.addEventListener('click', () => {
        if (dragState?.suppressClick) { dragState.suppressClick = false; return; }
        setSelectedMaterial(selectedMaterial?.id === entry.id ? null : entry);
      }, { signal: paletteAbort.signal });
      btn.addEventListener('dragstart', event => {
        window.__chfDragMaterial = entry.id;
        if (event.dataTransfer) {
          event.dataTransfer.setData('application/x-chauffeur-material', entry.id);
          event.dataTransfer.setData('text/plain', entry.id);
          event.dataTransfer.effectAllowed = 'copy';
        }
      }, { signal: paletteAbort.signal });
      btn.addEventListener('dragend', () => {
        if (window.__chfDragMaterial === entry.id) window.__chfDragMaterial = null;
        preview.highlightPart(null);
      }, { signal: paletteAbort.signal });
      btn.addEventListener('pointerdown', event => {
        if (event.button !== 0 || event.pointerType === 'mouse' && btn.draggable) return;
        dragState = { entry, pointer: event.pointerId, x: event.clientX, y: event.clientY, moved: false };
      }, { signal: paletteAbort.signal });
      paletteGrid.append(btn);
    }
    if (!paletteGrid.children.length) paletteGrid.append(node('p', 'No matching materials.', 'place-muted'));
  }

  async function refreshModels() {
    const data = await api('models');
    rows = (data.models || []).map(row => { rememberImport(row); return row; });
    drawGrid();
  }

  async function select(id, entry = null, { skipAutoBuild = false, fallbackOnFailure = true } = {}) {
    // Keep edits and thumbnails attached to the displayed model until the
    // request succeeds and a different selection can take over.
    const request = ++selectionRequest;
    selectionPending = true;
    cancelMerged(true);
    closeCompare({ leavingModel: true });
    paintCompare();
    placingAnchorKind = null;
    placePointer = null;
    canvas.classList.remove('library-canvas-placing');
    let record;
    try { record = entry || await api('models/' + encodeURIComponent(id)); }
    finally {
      if (request === selectionRequest) {
        selectionPending = false;
        if (!record && !stopped) {
          if (current) {
            current = latestRecord(current.id);
            syncOrRenderProperties();
            if (!previewMatchesLevel()) await showPreview({ refit: !loadedCurrentObject() });
            else paintLevelBar();
            queueDeferredThumbnail();
          } else if (rows.length && fallbackOnFailure) {
            await select(rows[0].id, null, { fallbackOnFailure: false }).catch(report);
          } else paintCompare();
        }
      }
    }
    if (stopped || request !== selectionRequest) return;
    const turn = ++selectTurn;
    deferredThumbnail = null;
    rememberImport(record);
    current = record;
    currentLevel = 0;
    loadedTriangles = null;
    displayedLevel = null;
    placingAnchorKind = null;
    selectedAnchorId = null;
    placePointer = null;
    canvas.classList.remove('library-canvas-placing');
    updateRow(record);
    syncOrRenderProperties();
    paintLevelBar();
    status.textContent = 'Saved';
    ensureOriginalBytes(record);
    await showPreview({ refit: true });
    if (stopped || turn !== selectTurn) return;
    probePieceCount(record, turn);
    if (!skipAutoBuild && (!record.parts_version || (!record.builtin && pendingLevels(record).length))) {
      if (!activeBuild(record.id)) startBuildLevels(record);
    }
  }

  const ready = (async () => {
    if (!materialRows.length) {
      try {
        const res = await api('materials');
        materialRows = res.materials || [];
        materialsLoaded = true;
      } catch { /* Palette stays empty offline. */ }
    }
    drawPalette();
    await refreshModels();
    if (stopped) return;
    const pick = (initialModelId && rows.some(r => r.id === initialModelId) ? initialModelId : null) || rows[0]?.id;
    if (pick) await select(pick);
    else status.textContent = 'Import a model to begin.';
  })().catch(error => {
    if (!stopped && !current) status.textContent = 'Models could not open. Reload to try again.';
    report(error);
  });

  window.addEventListener('pagehide', () => cancelMerged(true), {signal});
  const refreshSelectedRecord = () => {
    if (!current || !modelsActive || document.hidden || selectionPending) return;
    const id = current.id, turn = selectTurn;
    queueWrite(async () => {
      if (!isSelected(id, turn) || selectionPending) return;
      const fresh = await api('models/' + encodeURIComponent(id));
      if (!isSelected(id, turn) || fresh.revision <= current.revision) return;
      const refit = sizeFixChanged(current, fresh);
      rememberImport(fresh);
      updateRow(fresh);
      current = fresh;
      syncOrRenderProperties();
      await showPreview({refit});
    }).catch(() => {});
  };
  document.addEventListener('chf-twin-update', refreshSelectedRecord, {signal});
  document.addEventListener('visibilitychange', refreshSelectedRecord, {signal});

  return {
    ready,
    select,
    preview,
    setMaterials(nextRows) {
      materialRows = [...(nextRows || [])];
      materialsLoaded = true;
      materialGen++;
      const oldCache = activeCache;
      oldCache.retired = true;
      retiredCaches.add(oldCache);
      activeCache = createCache();
      const hadPendingPreview = previewPending;
      ++previewTurn;
      previewPending = false;
      drawPalette();
      drawGrid();
      if (current) {
        syncOrRenderProperties();
        if (hadPendingPreview || !currentObject) showPreview({ refit: false });
        else showPreview({ reapplyOnly: true });
      }
      // Dispose the retired cache right away when idle; otherwise its last active user drains it on release.
      if (oldCache.users <= 0) drainCache(oldCache);
    },
    setActive(on) {
      modelsActive = !!on;
      if (!on) { cancelMerged(true); closeCompare(); }
      else if (currentLevel === MERGED) paintLevelBar();
      preview.setActive(on);
    },
    stop() {
      if (stopped) return;
      stopped = true;
      closeCompare();
      cancelMerged(true);
      ++previewTurn;
      ++materialGen;
      previewPending = false;
      for (const state of buildState.values()) {
        state.controller.abort();
        if (state.source) { disposeObject(state.source); state.source = null; }
      }
      buildState.clear();
      buildQueue.length = 0;
      for (const row of slotRows.splice(0)) row.dispose();
      placingAnchorKind = null; selectedAnchorId = null; placePointer = null;
      anchorsSection?.dispose(); anchorsSection = null;
      abort.abort(); gridAbort?.abort(); paletteAbort?.abort(); propAbort?.abort();
      preview.setModel(null);
      const oldObj = currentObject, oldRec = currentObjectRecord, oldLease = currentObjectLease;
      currentObject = null; currentObjectRecord = null; currentObjectLease = null; displayedFrame = null;
      releaseModelObject(oldObj, oldRec, oldLease?.kit);
      oldLease?.release();
      thumbRenderer.dispose();
      activeCache.retired = true;
      retiredCaches.add(activeCache);
      for (const cache of [...retiredCaches]) {
        if (cache.users <= 0) drainCache(cache);
      }
      preview.dispose();
    },
  };
}
